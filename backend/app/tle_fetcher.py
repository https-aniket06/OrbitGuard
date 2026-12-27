"""
Pulls Two-Line Element (TLE) sets from CelesTrak, with a local disk cache
so repeated runs don't hammer the API, and a bundled sample file so the
whole pipeline can be demoed offline (e.g. on a hackathon show floor with
no reliable wifi).

CelesTrak's TLE text format repeats in 3-line blocks:
    <object name>
    <line 1>
    <line 2>
"""

from __future__ import annotations

import random
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

from . import config, migrations
from .models import DataProvenance, TLERecord, TelemetryStatusResponse


class TLEFetchError(RuntimeError):
    """Raised when TLE data can't be obtained from any source."""


class TLEUpstreamError(TLEFetchError):
    """Structured, sanitized upstream ingestion error."""

    def __init__(
        self,
        error_code: str,
        user_message: str,
        *,
        cooldown: bool = False,
    ) -> None:
        super().__init__(user_message)
        self.error_code = error_code
        self.user_message = user_message
        self.cooldown = cooldown


_GROUP_LOCKS_GUARD = threading.Lock()
_GROUP_LOCKS: Dict[str, threading.Lock] = {}


def _get_group_lock(group: str) -> threading.Lock:
    with _GROUP_LOCKS_GUARD:
        lock = _GROUP_LOCKS.get(group)
        if lock is None:
            lock = threading.Lock()
            _GROUP_LOCKS[group] = lock
        return lock


#: Real CelesTrak group slugs for the two largest LEO debris clouds. Used to give
#: the "stations" screening run independent objects to be screened against.
DEBRIS_GROUPS = ("cosmos-2251-debris", "fengyun-1c-debris")


def parse_tle_epoch(line1: str) -> Optional[datetime]:
    """
    Parse the UTC epoch timestamp from TLE Line 1 (columns 19-32: YYDDD.DDDDDDDD).
    Returns None if the line is malformed or dummy (e.g. unit test fixtures).
    """
    try:
        if len(line1) < 32 or not line1.startswith("1 "):
            return None
        epoch_field = line1[18:32].strip()
        if len(epoch_field) < 5:
            return None
        yy = int(epoch_field[:2])
        day_of_year = float(epoch_field[2:])
        year = 1900 + yy if yy >= 57 else 2000 + yy
        return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=day_of_year - 1.0)
    except (ValueError, OverflowError):
        return None


def tle_age_hours(epoch: Optional[datetime], reference: datetime) -> Optional[float]:
    """Compute TLE age in hours at the assessment reference time."""
    if epoch is None:
        return None
    return round((reference - epoch).total_seconds() / 3600.0, 2)


def validate_tle_checksum(line: str) -> bool:
    """Verify standard 69-character TLE line mod-10 checksum."""
    if len(line) < 69 or not line[68].isdigit():
        return False
    total = 0
    for ch in line[:68]:
        if ch.isdigit():
            total += int(ch)
        elif ch == "-":
            total += 1
    return (total % 10) == int(line[68])


def validate_tle_pair(line1: str, line2: str, *, validate_checksum: bool = True) -> bool:
    """Validate TLE 2-line structure, matching NORAD ID, epoch, and checksums."""
    if len(line1) < 69 or len(line2) < 69:
        return False
    if not (line1.startswith("1 ") and line2.startswith("2 ")):
        return False
    if line1[2:7].strip() != line2[2:7].strip():
        return False
    if parse_tle_epoch(line1) is None:
        return False
    if validate_checksum and not (validate_tle_checksum(line1) and validate_tle_checksum(line2)):
        return False
    return True


def _parse_tle_text(
    text: str,
    retrieved_at_iso: Optional[str] = None,
    source: Optional[str] = None,
    validate_checksum: bool = True,
) -> List[TLERecord]:
    lines = [ln.rstrip("\r\n") for ln in text.strip().splitlines() if ln.strip()]
    records: List[TLERecord] = []

    i = 0
    while i + 2 < len(lines):
        name = lines[i].strip()
        line1 = lines[i + 1].strip()
        line2 = lines[i + 2].strip()
        if not (line1.startswith("1 ") and line2.startswith("2 ")):
            # Malformed block - skip forward one line and try to resync.
            i += 1
            continue
        if not validate_tle_pair(line1, line2, validate_checksum=validate_checksum):
            i += 3
            continue
        norad_id = line1[2:7].strip()
        epoch = parse_tle_epoch(line1)
        records.append(
            TLERecord(
                name=name,
                norad_id=norad_id,
                line1=line1,
                line2=line2,
                epoch_iso=epoch.isoformat() if epoch else None,
                retrieved_at_iso=retrieved_at_iso,
                source=source,
            )
        )
        i += 3

    return records


def _cache_path(group: str) -> Path:
    return config.CACHE_DIR / f"{group}.tle"


def _cache_is_fresh(path: Path) -> bool:
    if not path.exists():
        return False
    age = time.time() - path.stat().st_mtime
    return age < config.CACHE_TTL_SECONDS


def fetch_live(group: str) -> List[TLERecord]:
    """
    Fetch fresh TLE data from CelesTrak for the given group with bounded
    connect/read timeouts, exponential backoff + jitter on transient errors,
    and strict payload/checksum validation.
    """
    url = config.CELESTRAK_URL_TEMPLATE.format(group=group)
    headers = {"User-Agent": "OrbitGuard/0.2 (Space Safety Research Prototype)"}
    timeout = (config.TELEMETRY_CONNECT_TIMEOUT, config.TELEMETRY_READ_TIMEOUT)
    max_attempts = 3

    for attempt in range(max_attempts):
        try:
            response = requests.get(url, timeout=timeout, headers=headers)
            status = response.status_code
            if status == 403:
                raise TLEUpstreamError(
                    "HTTP_403",
                    f"Upstream TLE provider denied access (HTTP 403) for '{group}'.",
                    cooldown=True,
                )
            if status == 429:
                raise TLEUpstreamError(
                    "HTTP_429",
                    f"Upstream TLE provider rate limit reached (HTTP 429) for '{group}'.",
                    cooldown=True,
                )
            if 500 <= status < 600:
                if attempt < max_attempts - 1:
                    time.sleep(0.5 * (2**attempt) + random.uniform(0.0, 0.25))
                    continue
                raise TLEUpstreamError(
                    f"HTTP_{status}",
                    f"Upstream TLE provider returned server error (HTTP {status}) for '{group}'.",
                )
            response.raise_for_status()

            body = response.text or ""
            head = body.lstrip()[:200].lower()
            if not body.strip() or "<html" in head or head.startswith("{"):
                raise TLEUpstreamError(
                    "INVALID_PAYLOAD",
                    f"Upstream TLE provider returned an invalid payload for '{group}'.",
                )

            retrieved_iso = datetime.now(timezone.utc).isoformat()
            records = _parse_tle_text(
                body, retrieved_at_iso=retrieved_iso, source="celestrak_live", validate_checksum=True
            )
            if not records:
                raise TLEUpstreamError(
                    "NO_VALID_RECORDS",
                    f"Upstream TLE response contained no valid TLE records for '{group}'.",
                )
            return records
        except TLEUpstreamError:
            raise
        except requests.Timeout as exc:
            if attempt < max_attempts - 1:
                time.sleep(0.5 * (2**attempt) + random.uniform(0.0, 0.25))
                continue
            raise TLEUpstreamError(
                "TIMEOUT",
                f"Upstream TLE request timed out for '{group}'.",
            ) from exc
        except requests.RequestException as exc:
            raise TLEUpstreamError(
                "NETWORK_ERROR",
                f"Upstream TLE network request failed for '{group}'.",
            ) from exc

    raise TLEUpstreamError("UPSTREAM_ERROR", f"Upstream TLE fetch failed for '{group}'.")


def load_sample() -> List[TLERecord]:
    """Load the bundled sample TLE set for offline demos/tests."""
    if not config.SAMPLE_TLE_FILE.exists():
        raise TLEFetchError(f"Sample TLE file not found at {config.SAMPLE_TLE_FILE}")
    mtime_iso = datetime.fromtimestamp(
        config.SAMPLE_TLE_FILE.stat().st_mtime, tz=timezone.utc
    ).isoformat()
    text = config.SAMPLE_TLE_FILE.read_text()
    return _parse_tle_text(text, retrieved_at_iso=mtime_iso, source="sample_file")


def load_snapshot() -> List[TLERecord]:
    """Load the bundled real CelesTrak TLE snapshot for offline demos."""
    if not config.SNAPSHOT_TLE_FILE.exists():
        raise TLEFetchError(f"Snapshot TLE file not found at {config.SNAPSHOT_TLE_FILE}")
    mtime_iso = datetime.fromtimestamp(
        config.SNAPSHOT_TLE_FILE.stat().st_mtime, tz=timezone.utc
    ).isoformat()
    text = config.SNAPSHOT_TLE_FILE.read_text(encoding="utf-8", errors="replace")
    return _parse_tle_text(
        text,
        retrieved_at_iso=mtime_iso,
        source=f"celestrak_snapshot_{config.SNAPSHOT_DATE}",
    )


def get_tles_with_provenance(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = False,
    use_snapshot_data: bool = False,
) -> Tuple[List[TLERecord], DataProvenance]:
    """
    Main entry point used by the API layer, returning both TLE records and
    strict data provenance metadata.

    Strict LIVE vs SNAPSHOT vs SAMPLE isolation:
      - use_snapshot_data=True -> bundled real CelesTrak snapshot ONLY (mode="SNAPSHOT")
      - use_sample_data=True   -> bundled sample file ONLY (mode="SAMPLE")
      - both False             -> fresh cache or live CelesTrak fetch (mode="LIVE").
        NEVER silently falls back to sample/snapshot data if a live fetch fails.
    """
    if use_snapshot_data:
        records = load_snapshot()
        retrieved_iso = records[0].retrieved_at_iso if records else datetime.now(timezone.utc).isoformat()
        return records, DataProvenance(
            mode="SNAPSHOT",
            data_source=f"celestrak_snapshot_{config.SNAPSHOT_DATE}",
            retrieved_at_iso=retrieved_iso or datetime.now(timezone.utc).isoformat(),
            notes=[
                f"SNAPSHOT MODE ACTIVE: Using bundled real CelesTrak TLE snapshot from {config.SNAPSHOT_DATE} (stations + COSMOS 2251 debris, 60 objects) for offline demonstration."
            ],
        )

    if use_sample_data:
        records = load_sample()
        retrieved_iso = records[0].retrieved_at_iso if records else datetime.now(timezone.utc).isoformat()
        return records, DataProvenance(
            mode="SAMPLE",
            data_source="sample_file",
            retrieved_at_iso=retrieved_iso or datetime.now(timezone.utc).isoformat(),
            notes=[
                "SAMPLE MODE ACTIVE: Using bundled offline sample_tles.txt for testing/demonstration. Not a live operational assessment."
            ],
        )

    cache_file = _cache_path(group)
    lock = _get_group_lock(group)
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()

    with lock:
        if not force_refresh and _cache_is_fresh(cache_file):
            stat = cache_file.stat()
            cache_age = round(time.time() - stat.st_mtime, 1)
            retrieved_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            records = _parse_tle_text(
                cache_file.read_text(),
                retrieved_at_iso=retrieved_iso,
                source="celestrak_cache",
            )
            if records:
                _save_telemetry_state(
                    group=group,
                    status="CACHED",
                    source="celestrak_cache",
                    fetched_at_iso=retrieved_iso,
                    last_successful_fetch_iso=retrieved_iso,
                    record_count=len(records),
                    freshness_seconds=cache_age,
                )
                return records, DataProvenance(
                    mode="LIVE",
                    data_source="celestrak_cache",
                    retrieved_at_iso=retrieved_iso,
                    cache_age_seconds=cache_age,
                    notes=[f"Loaded from local CelesTrak disk cache (age {round(cache_age / 60, 1)} min)."],
                )

        # Respect active 403/429 cooldown unless the caller explicitly forces a retry.
        state_row = _load_telemetry_row(group)
        if not force_refresh and state_row and state_row.get("cooldown_until_iso"):
            try:
                cd_dt = datetime.fromisoformat(state_row["cooldown_until_iso"])
                if cd_dt > now_dt:
                    rem = round((cd_dt - now_dt).total_seconds(), 1)
                    err_code = state_row.get("error_code") or "UPSTREAM_COOLDOWN"
                    err_msg = state_row.get("error_message") or "Upstream telemetry is in backoff cooldown."
                    if cache_file.exists():
                        stat = cache_file.stat()
                        cache_age = round(time.time() - stat.st_mtime, 1)
                        retrieved_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                        records = _parse_tle_text(
                            cache_file.read_text(),
                            retrieved_at_iso=retrieved_iso,
                            source="celestrak_stale_cache",
                        )
                        if records:
                            return records, DataProvenance(
                                mode="LIVE",
                                data_source="celestrak_stale_cache",
                                retrieved_at_iso=retrieved_iso,
                                cache_age_seconds=cache_age,
                                api_fetch_error=f"{err_msg} (cooldown {rem}s remaining)",
                                notes=[f"Using cached TLEs while upstream backoff is active ({rem}s remaining)."],
                            )
                    raise TLEUpstreamError(err_code, f"{err_msg} (cooldown {rem}s remaining)")
            except ValueError:
                pass

        try:
            if group == "stations":
                station_records = fetch_live("stations")
                debris_records: List[TLERecord] = []
                debris_errors: List[str] = []
                for debris_group in DEBRIS_GROUPS:
                    try:
                        debris_records.extend(fetch_live(debris_group))
                    except Exception as exc:
                        debris_errors.append(f"{debris_group}: {exc}")
                seen_ids = set()
                records = []
                for r in station_records + debris_records:
                    if r.norad_id not in seen_ids:
                        seen_ids.add(r.norad_id)
                        records.append(r)
                notes = ["Fetched live TLE catalog from CelesTrak."]
                if debris_errors:
                    notes.append(f"Partial debris fetch failures: {'; '.join(debris_errors)}")
            else:
                records = fetch_live(group)
                notes = [f"Fetched live TLE catalog '{group}' from CelesTrak."]

            retrieved_iso = datetime.now(timezone.utc).isoformat()
            for r in records:
                r.retrieved_at_iso = retrieved_iso
                r.source = "celestrak_live"

            tmp_file = cache_file.with_suffix(".tle.tmp")
            tmp_file.write_text("\n".join(f"{r.name}\n{r.line1}\n{r.line2}" for r in records))
            tmp_file.replace(cache_file)

            _save_telemetry_state(
                group=group,
                status="LIVE",
                source="celestrak_live",
                fetched_at_iso=retrieved_iso,
                last_successful_fetch_iso=retrieved_iso,
                record_count=len(records),
                freshness_seconds=0.0,
                error_code=None,
                error_message=None,
                cooldown_until_iso=None,
            )
            return records, DataProvenance(
                mode="LIVE",
                data_source="celestrak_live",
                retrieved_at_iso=retrieved_iso,
                cache_age_seconds=0.0,
                notes=notes,
            )
        except (requests.RequestException, TLEFetchError) as exc:
            err_code = exc.error_code if isinstance(exc, TLEUpstreamError) else "UPSTREAM_ERROR"
            err_msg = exc.user_message if isinstance(exc, TLEUpstreamError) else f"Upstream TLE fetch failed for '{group}'."
            cooldown_iso = (
                (datetime.now(timezone.utc) + timedelta(seconds=config.TELEMETRY_COOLDOWN_SECONDS)).isoformat()
                if isinstance(exc, TLEUpstreamError) and exc.cooldown
                else None
            )

            # Strict policy: NEVER silently fall back to sample data in LIVE mode.
            if not force_refresh and cache_file.exists():
                stat = cache_file.stat()
                cache_age = round(time.time() - stat.st_mtime, 1)
                retrieved_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                records = _parse_tle_text(
                    cache_file.read_text(),
                    retrieved_at_iso=retrieved_iso,
                    source="celestrak_stale_cache",
                )
                if records:
                    _save_telemetry_state(
                        group=group,
                        status="STALE",
                        source="celestrak_stale_cache",
                        fetched_at_iso=now_iso,
                        last_successful_fetch_iso=retrieved_iso,
                        record_count=len(records),
                        freshness_seconds=cache_age,
                        error_code=err_code,
                        error_message=err_msg,
                        cooldown_until_iso=cooldown_iso,
                    )
                    return records, DataProvenance(
                        mode="LIVE",
                        data_source="celestrak_stale_cache",
                        retrieved_at_iso=retrieved_iso,
                        cache_age_seconds=cache_age,
                        api_fetch_error=err_msg,
                        notes=[
                            f"Live CelesTrak fetch failed ({err_msg}); using stale disk cache from {retrieved_iso}."
                        ],
                    )

            _save_telemetry_state(
                group=group,
                status="OFFLINE" if err_code in ("NETWORK_ERROR", "TIMEOUT", "HTTP_403", "HTTP_429") else "ERROR",
                source="none",
                fetched_at_iso=now_iso,
                last_successful_fetch_iso=state_row.get("last_successful_fetch_iso") if state_row else None,
                record_count=0,
                freshness_seconds=None,
                error_code=err_code,
                error_message=err_msg,
                cooldown_until_iso=cooldown_iso,
            )
            raise TLEFetchError(
                f"Live CelesTrak fetch failed for group '{group}' and no valid cache is available: {err_msg}"
            ) from exc


def _load_telemetry_row(group: str) -> Optional[Dict[str, object]]:
    try:
        migrations.run_migrations()
        with closing(migrations._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM telemetry_state WHERE group_name = ?", (group,)
            ).fetchone()
            return dict(row) if row else None
    except Exception:
        return None


def _save_telemetry_state(
    *,
    group: str,
    status: str,
    source: str,
    fetched_at_iso: Optional[str],
    last_successful_fetch_iso: Optional[str],
    record_count: int,
    freshness_seconds: Optional[float],
    error_code: Optional[str] = None,
    error_message: Optional[str] = None,
    cooldown_until_iso: Optional[str] = None,
) -> None:
    try:
        migrations.run_migrations()
        now_iso = datetime.now(timezone.utc).isoformat()
        with closing(migrations._connect()) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO telemetry_state (
                        group_name, status, source, fetched_at_iso, last_successful_fetch_iso,
                        record_count, freshness_seconds, error_code, error_message,
                        cooldown_until_iso, updated_at_iso
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(group_name) DO UPDATE SET
                        status = excluded.status,
                        source = excluded.source,
                        fetched_at_iso = excluded.fetched_at_iso,
                        last_successful_fetch_iso = COALESCE(excluded.last_successful_fetch_iso, telemetry_state.last_successful_fetch_iso),
                        record_count = excluded.record_count,
                        freshness_seconds = excluded.freshness_seconds,
                        error_code = excluded.error_code,
                        error_message = excluded.error_message,
                        cooldown_until_iso = excluded.cooldown_until_iso,
                        updated_at_iso = excluded.updated_at_iso
                    """,
                    (
                        group,
                        status,
                        source,
                        fetched_at_iso,
                        last_successful_fetch_iso,
                        int(record_count),
                        freshness_seconds,
                        error_code,
                        error_message,
                        cooldown_until_iso,
                        now_iso,
                    ),
                )
    except Exception:
        pass


def get_telemetry_status(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    use_snapshot_data: bool = False,
) -> TelemetryStatusResponse:
    """Return current telemetry connection, freshness, and error state without forcing network I/O."""
    sample_ok = config.SAMPLE_TLE_FILE.exists()
    snapshot_ok = config.SNAPSHOT_TLE_FILE.exists()
    if use_snapshot_data:
        try:
            recs = load_snapshot()
            fetched = recs[0].retrieved_at_iso if recs else None
            return TelemetryStatusResponse(
                group=group,
                source=f"celestrak_snapshot_{config.SNAPSHOT_DATE}",
                status="SNAPSHOT",
                fetched_at=fetched,
                last_successful_fetch=fetched,
                record_count=len(recs),
                freshness_seconds=0.0,
                sample_data_available=sample_ok,
                snapshot_data_available=snapshot_ok,
                snapshot_date=config.SNAPSHOT_DATE,
            )
        except TLEFetchError as exc:
            return TelemetryStatusResponse(
                group=group,
                source=f"celestrak_snapshot_{config.SNAPSHOT_DATE}",
                status="ERROR",
                record_count=0,
                error_code="SNAPSHOT_UNAVAILABLE",
                error_message=str(exc),
                sample_data_available=sample_ok,
                snapshot_data_available=False,
                snapshot_date=config.SNAPSHOT_DATE,
            )
    if use_sample_data:
        try:
            recs = load_sample()
            fetched = recs[0].retrieved_at_iso if recs else None
            return TelemetryStatusResponse(
                group=group,
                source="sample_file",
                status="SAMPLE",
                fetched_at=fetched,
                last_successful_fetch=fetched,
                record_count=len(recs),
                freshness_seconds=0.0,
                sample_data_available=sample_ok,
                snapshot_data_available=snapshot_ok,
                snapshot_date=config.SNAPSHOT_DATE,
            )
        except TLEFetchError as exc:
            return TelemetryStatusResponse(
                group=group,
                source="sample_file",
                status="ERROR",
                record_count=0,
                error_code="SAMPLE_UNAVAILABLE",
                error_message=str(exc),
                sample_data_available=False,
            )

    cache_file = _cache_path(group)
    row = _load_telemetry_row(group)
    now_dt = datetime.now(timezone.utc)
    cd_rem: Optional[float] = None
    if row and row.get("cooldown_until_iso"):
        try:
            cd_dt = datetime.fromisoformat(str(row["cooldown_until_iso"]))
            if cd_dt > now_dt:
                cd_rem = round((cd_dt - now_dt).total_seconds(), 1)
        except ValueError:
            pass

    if cache_file.exists():
        stat = cache_file.stat()
        age = round(time.time() - stat.st_mtime, 1)
        mtime_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        recs = _parse_tle_text(cache_file.read_text(), retrieved_at_iso=mtime_iso, source="celestrak_cache")
        if recs:
            if row and row.get("status") == "LIVE" and age <= config.TELEMETRY_REFRESH_SECONDS and not row.get("error_code"):
                st = "LIVE"
                src = "celestrak_live"
            elif age < config.CACHE_TTL_SECONDS and not (row and row.get("error_code")):
                st = "CACHED"
                src = "celestrak_cache"
            else:
                st = "STALE"
                src = "celestrak_stale_cache" if age >= config.CACHE_TTL_SECONDS or (row and row.get("error_code")) else "celestrak_cache"
            return TelemetryStatusResponse(
                group=group,
                source=src,
                status=st,
                fetched_at=str(row["fetched_at_iso"]) if row and row.get("fetched_at_iso") else mtime_iso,
                last_successful_fetch=mtime_iso,
                record_count=len(recs),
                freshness_seconds=age,
                error_code=str(row["error_code"]) if row and row.get("error_code") else None,
                error_message=str(row["error_message"]) if row and row.get("error_message") else None,
                sample_data_available=sample_ok,
                cooldown_remaining_seconds=cd_rem,
            )

    if row and row.get("error_code"):
        return TelemetryStatusResponse(
            group=group,
            source=str(row.get("source") or "none"),
            status=str(row.get("status") or "OFFLINE"),
            fetched_at=str(row["fetched_at_iso"]) if row.get("fetched_at_iso") else None,
            last_successful_fetch=str(row["last_successful_fetch_iso"]) if row.get("last_successful_fetch_iso") else None,
            record_count=0,
            freshness_seconds=None,
            error_code=str(row["error_code"]),
            error_message=str(row.get("error_message") or "Upstream telemetry unavailable."),
            sample_data_available=sample_ok,
            cooldown_remaining_seconds=cd_rem,
        )

    return TelemetryStatusResponse(
        group=group,
        source="none",
        status="OFFLINE",
        record_count=0,
        error_code="NO_CACHE",
        error_message="No cached TLE dataset available yet. Trigger a refresh to fetch from CelesTrak.",
        sample_data_available=sample_ok,
    )


def refresh_telemetry(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = True,
    use_snapshot_data: bool = False,
) -> Tuple[List[TLERecord], TelemetryStatusResponse]:
    """Attempt a telemetry refresh and return records + structured TelemetryStatusResponse."""
    try:
        records, prov = get_tles_with_provenance(
            group=group,
            use_sample_data=use_sample_data,
            force_refresh=force_refresh,
            use_snapshot_data=use_snapshot_data,
        )
        status_resp = get_telemetry_status(
            group=group,
            use_sample_data=use_sample_data,
            use_snapshot_data=use_snapshot_data,
        )
        if prov.data_source == "celestrak_live":
            status_resp.status = "LIVE"
            status_resp.source = "celestrak_live"
            status_resp.freshness_seconds = 0.0
        return records, status_resp
    except TLEFetchError:
        status_resp = get_telemetry_status(group=group, use_sample_data=use_sample_data)
        return [], status_resp


def get_tles(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = False,
    use_snapshot_data: bool = False,
) -> List[TLERecord]:
    """Backward-compatible wrapper returning only the TLE records."""
    records, _ = get_tles_with_provenance(
        group=group,
        use_sample_data=use_sample_data,
        force_refresh=force_refresh,
        use_snapshot_data=use_snapshot_data,
    )
    return records
