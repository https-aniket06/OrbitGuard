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

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

import requests

from . import config
from .models import DataProvenance, TLERecord


class TLEFetchError(RuntimeError):
    """Raised when TLE data can't be obtained from any source."""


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


def _parse_tle_text(
    text: str,
    retrieved_at_iso: Optional[str] = None,
    source: Optional[str] = None,
) -> List[TLERecord]:
    lines = [ln.rstrip("\n") for ln in text.strip().splitlines() if ln.strip()]
    records: List[TLERecord] = []

    i = 0
    while i + 2 < len(lines) + 1 and i + 2 <= len(lines):
        name = lines[i].strip()
        line1 = lines[i + 1].strip()
        line2 = lines[i + 2].strip()
        if not (line1.startswith("1 ") and line2.startswith("2 ")):
            # Malformed block - skip forward one line and try to resync.
            i += 1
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
    """Fetch fresh TLE data from CelesTrak for the given group with transient retry."""
    url = config.CELESTRAK_URL_TEMPLATE.format(group=group)
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            response = requests.get(url, timeout=15)
            if response.status_code == 429:
                raise TLEFetchError(f"CelesTrak rate limit (HTTP 429) for '{group}'.")
            response.raise_for_status()
            retrieved_iso = datetime.now(timezone.utc).isoformat()
            records = _parse_tle_text(
                response.text, retrieved_at_iso=retrieved_iso, source="celestrak_live"
            )
            if not records:
                raise TLEFetchError(
                    f"CelesTrak returned no usable TLE records for '{group}'"
                )
            return records
        except requests.Timeout as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.5)
                continue
        except requests.RequestException as exc:
            raise TLEFetchError(f"CelesTrak request failed for '{group}': {exc}") from exc
    raise TLEFetchError(f"CelesTrak request timed out for '{group}': {last_exc}")


def load_sample() -> List[TLERecord]:
    """Load the bundled sample TLE set for offline demos/tests."""
    if not config.SAMPLE_TLE_FILE.exists():
        raise TLEFetchError(f"Sample TLE file not found at {config.SAMPLE_TLE_FILE}")
    mtime_iso = datetime.fromtimestamp(
        config.SAMPLE_TLE_FILE.stat().st_mtime, tz=timezone.utc
    ).isoformat()
    text = config.SAMPLE_TLE_FILE.read_text()
    return _parse_tle_text(text, retrieved_at_iso=mtime_iso, source="sample_file")


def get_tles_with_provenance(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = False,
) -> Tuple[List[TLERecord], DataProvenance]:
    """
    Main entry point used by the API layer, returning both TLE records and
    strict data provenance metadata.

    Strict LIVE vs SAMPLE isolation:
      - use_sample_data=True  -> bundled sample file ONLY (mode="SAMPLE")
      - use_sample_data=False -> fresh cache or live CelesTrak fetch (mode="LIVE").
        NEVER silently falls back to sample data if a live fetch fails.
    """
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

    if not force_refresh and _cache_is_fresh(cache_file):
        stat = cache_file.stat()
        cache_age = round(time.time() - stat.st_mtime, 1)
        retrieved_iso = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        records = _parse_tle_text(
            cache_file.read_text(),
            retrieved_at_iso=retrieved_iso,
            source="celestrak_cache",
        )
        return records, DataProvenance(
            mode="LIVE",
            data_source="celestrak_cache",
            retrieved_at_iso=retrieved_iso,
            cache_age_seconds=cache_age,
            notes=[f"Loaded from local CelesTrak disk cache (age {round(cache_age / 60, 1)} min)."],
        )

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
            records: List[TLERecord] = []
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

        cache_file.write_text(
            "\n".join(f"{r.name}\n{r.line1}\n{r.line2}" for r in records)
        )
        return records, DataProvenance(
            mode="LIVE",
            data_source="celestrak_live",
            retrieved_at_iso=retrieved_iso,
            cache_age_seconds=0.0,
            notes=notes,
        )
    except (requests.RequestException, TLEFetchError) as exc:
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
            return records, DataProvenance(
                mode="LIVE",
                data_source="celestrak_stale_cache",
                retrieved_at_iso=retrieved_iso,
                cache_age_seconds=cache_age,
                api_fetch_error=str(exc),
                notes=[
                    f"Live CelesTrak fetch failed ({exc}); using stale disk cache from {retrieved_iso}."
                ],
            )
        raise TLEFetchError(
            f"Live CelesTrak fetch failed for group '{group}' and no valid cache is available: {exc}"
        ) from exc


def get_tles(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = False,
) -> List[TLERecord]:
    """Backward-compatible wrapper returning only the TLE records."""
    records, _ = get_tles_with_provenance(
        group=group,
        use_sample_data=use_sample_data,
        force_refresh=force_refresh,
    )
    return records
