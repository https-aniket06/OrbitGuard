"""
Lightweight single-process background scheduler for recurring watchlist screening.

Policy:
- Polls SQLite for enabled watchlists whose `next_run_at_iso <= now`.
- Missed schedules run ONCE (advancing `next_run_at_iso` to `now + interval_minutes`),
  preventing unlimited catch-up bursts after restarts.
- Per-watchlist lock prevents overlapping runs for the same watchlist.
- Failed runs log errors and advance `next_run_at_iso` without disabling the watchlist.
"""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Optional

from . import config, jobs_store, migrations, monitoring, tle_fetcher
from .logging_utils import get_logger
from .models import ScreeningJobStatus

logger = get_logger("orbitguard.scheduler")


class WatchlistScheduler:
    def __init__(self, poll_seconds: float = 15.0) -> None:
        self._poll_seconds = poll_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._run_lock = threading.Lock()
        self._active_watchlists: set[str] = set()
        # -inf so the first check always runs, even just after the computer boots
        # (time.monotonic() counts from boot on most systems).
        self._last_telemetry_check_mono: float = float("-inf")

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="orbitguard-scheduler", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _maybe_refresh_telemetry(self) -> None:
        now_mono = time.monotonic()
        if (now_mono - self._last_telemetry_check_mono) < config.TELEMETRY_REFRESH_SECONDS:
            return
        self._last_telemetry_check_mono = now_mono
        try:
            tle_fetcher.refresh_telemetry(
                group=config.DEFAULT_GROUP,
                use_sample_data=False,
                force_refresh=False,
            )
        except Exception as exc:
            logger.warning("Background telemetry refresh failed", extra={"error_type": type(exc).__name__})

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._maybe_refresh_telemetry()
                self.run_due_once()
            except Exception as exc:
                logger.error("Scheduler tick failed", extra={"error_type": type(exc).__name__})
            self._stop_event.wait(self._poll_seconds)

    def run_due_once(
        self,
        now_fn: Optional[Callable[[], datetime]] = None,
        db_path: Optional[Path] = None,
    ) -> int:
        """Execute one pass for all due enabled watchlists; returns count executed."""
        migrations.run_migrations(db_path)
        now = (now_fn() if now_fn else datetime.now(timezone.utc)).astimezone(timezone.utc)
        now_iso = now.isoformat()

        with closing(monitoring._connect(db_path)) as conn:
            rows = conn.execute(
                """
                SELECT * FROM watchlists
                 WHERE enabled = 1 AND deleted_at_iso IS NULL
                   AND next_run_at_iso IS NOT NULL AND next_run_at_iso <= ?
                 ORDER BY next_run_at_iso ASC
                """,
                (now_iso,),
            ).fetchall()

        executed = 0
        for row in rows:
            wl = monitoring._row_to_watchlist(row)
            with self._run_lock:
                if wl.watchlist_id in self._active_watchlists:
                    continue
                self._active_watchlists.add(wl.watchlist_id)

            job_id = str(uuid.uuid4())
            try:
                jobs_store.save_job(
                    ScreeningJobStatus(job_id=job_id, status="RUNNING", stage="WATCHLIST_SCREENING"),
                    db_path=db_path,
                )
                monitoring.run_watchlist_screening(wl, job_id=job_id, now=now, db_path=db_path)
                jobs_store.save_job(
                    ScreeningJobStatus(
                        job_id=job_id,
                        status="COMPLETED",
                        stage="COMPLETE",
                        progress_percent=100.0,
                    ),
                    db_path=db_path,
                )
                executed += 1
            except Exception as exc:
                jobs_store.save_job(
                    ScreeningJobStatus(
                        job_id=job_id,
                        status="FAILED",
                        stage="FAILED",
                        error=f"{type(exc).__name__}: {exc}",
                    ),
                    db_path=db_path,
                )
            finally:
                with self._run_lock:
                    self._active_watchlists.discard(wl.watchlist_id)
        return executed

    def status(self) -> Dict[str, object]:
        return {
            "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()),
            "poll_seconds": self._poll_seconds,
            "active_watchlists": sorted(self._active_watchlists),
        }


scheduler = WatchlistScheduler()
