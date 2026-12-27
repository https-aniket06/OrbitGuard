"""
SQLite-backed durable screening job store & restart recovery.

Persists job metadata, lifecycle transitions, errors, and completed results so
job status survives backend restarts. Non-resumable QUEUED/RUNNING jobs from a
prior process are honestly marked INTERRUPTED on startup rather than COMPLETED.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from . import config, migrations
from .models import ConjunctionResponse, ScreeningJobStatus


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or config.HISTORY_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_ready(db_path: Optional[Path] = None) -> None:
    migrations.run_migrations(db_path)


def save_job(job: ScreeningJobStatus, db_path: Optional[Path] = None) -> None:
    _ensure_ready(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    fin_iso = now_iso if job.status in ("COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED") else None
    result_json = job.result.model_dump_json() if job.result is not None else None
    with closing(_connect(db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO screening_jobs (
                job_id, status, stage, completed_items, total_items,
                progress_percent, error, result_json,
                created_at_iso, updated_at_iso, finished_at_iso
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                status = excluded.status,
                stage = excluded.stage,
                completed_items = excluded.completed_items,
                total_items = excluded.total_items,
                progress_percent = excluded.progress_percent,
                error = excluded.error,
                result_json = COALESCE(excluded.result_json, screening_jobs.result_json),
                updated_at_iso = excluded.updated_at_iso,
                finished_at_iso = COALESCE(screening_jobs.finished_at_iso, excluded.finished_at_iso)
            """,
            (
                job.job_id,
                job.status,
                job.stage,
                job.completed_items,
                job.total_items,
                job.progress_percent,
                job.error,
                result_json,
                now_iso,
                now_iso,
                fin_iso,
            ),
        )


def get_job(job_id: str, db_path: Optional[Path] = None) -> Optional[ScreeningJobStatus]:
    _ensure_ready(db_path)
    with closing(_connect(db_path)) as conn, conn:
        row = conn.execute(
            "SELECT * FROM screening_jobs WHERE job_id = ?",
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    result_obj = (
        ConjunctionResponse.model_validate_json(row["result_json"])
        if row["result_json"]
        else None
    )
    return ScreeningJobStatus(
        job_id=row["job_id"],
        status=row["status"],
        stage=row["stage"],
        completed_items=row["completed_items"],
        total_items=row["total_items"],
        progress_percent=row["progress_percent"],
        error=row["error"],
        result=result_obj,
    )


def recover_interrupted_jobs(db_path: Optional[Path] = None) -> int:
    """
    Mark any QUEUED or RUNNING jobs left over from a previous process as
    INTERRUPTED so clients never see stale active jobs or false COMPLETED state.
    """
    _ensure_ready(db_path)
    now_iso = datetime.now(timezone.utc).isoformat()
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute(
            """
            UPDATE screening_jobs
               SET status = 'INTERRUPTED',
                   stage = 'INTERRUPTED_BY_RESTART',
                   error = COALESCE(error, 'Backend restarted before job completed; please resubmit.'),
                   updated_at_iso = ?,
                   finished_at_iso = COALESCE(finished_at_iso, ?)
             WHERE status IN ('QUEUED', 'RUNNING')
            """,
            (now_iso, now_iso),
        )
        return int(cur.rowcount or 0)


def cleanup_expired_jobs(ttl_seconds: float, max_retained: int, db_path: Optional[Path] = None) -> int:
    _ensure_ready(db_path)
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(seconds=ttl_seconds)).isoformat()
    with closing(_connect(db_path)) as conn, conn:
        cur = conn.execute(
            """
            DELETE FROM screening_jobs
             WHERE status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED')
               AND finished_at_iso IS NOT NULL
               AND finished_at_iso <= ?
            """,
            (cutoff_iso,),
        )
        removed = int(cur.rowcount or 0)
        rows = conn.execute(
            """
            SELECT job_id FROM screening_jobs
             WHERE status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED')
             ORDER BY COALESCE(finished_at_iso, updated_at_iso) DESC
            """
        ).fetchall()
        if len(rows) > max_retained:
            excess_ids = [r["job_id"] for r in rows[max_retained:]]
            conn.executemany("DELETE FROM screening_jobs WHERE job_id = ?", [(jid,) for jid in excess_ids])
            removed += len(excess_ids)
        return removed
