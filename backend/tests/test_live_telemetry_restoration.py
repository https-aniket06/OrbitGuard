from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi.testclient import TestClient

from app import config, main, migrations, scheduler, tle_fetcher

VALID_ISS_BLOCK = (
    "ISS (ZARYA)\n"
    "1 25544U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996\n"
    "2 25544  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634\n"
)
BAD_CHECKSUM_BLOCK = (
    "BAD-SAT\n"
    "1 99999U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9990\n"
    "2 99999  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634\n"
)


@pytest.fixture()
def isolated_telemetry(tmp_path: Path, monkeypatch):
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "telemetry_test.db"
    monkeypatch.setattr(config, "CACHE_DIR", cache_dir)
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_path)
    monkeypatch.setattr(config, "TELEMETRY_COOLDOWN_SECONDS", 60)
    migrations.run_migrations(db_path)
    return cache_dir, db_path


def _mock_resp(status_code: int = 200, text: str = VALID_ISS_BLOCK):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    if status_code >= 400:
        err = requests.HTTPError(f"HTTP {status_code}")
        err.response = resp
        resp.raise_for_status.side_effect = err
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_tle_checksum_and_malformed_rejection():
    assert tle_fetcher.validate_tle_checksum(VALID_ISS_BLOCK.splitlines()[1])
    assert not tle_fetcher.validate_tle_checksum(BAD_CHECKSUM_BLOCK.splitlines()[1])
    parsed = tle_fetcher._parse_tle_text("GARBAGE LINE\n" + BAD_CHECKSUM_BLOCK + VALID_ISS_BLOCK)
    assert len(parsed) == 1
    assert parsed[0].norad_id == "25544"


def test_successful_fetch_cache_fallback_stale_and_recovery(isolated_telemetry):
    cache_dir, _ = isolated_telemetry

    # 1. Successful fetch -> LIVE
    with patch("app.tle_fetcher.requests.get", return_value=_mock_resp(200, VALID_ISS_BLOCK)):
        recs, status = tle_fetcher.refresh_telemetry(group="testgrp", force_refresh=True)
    assert len(recs) == 1
    assert status.status == "LIVE"
    assert status.source == "celestrak_live"
    assert status.record_count == 1
    assert (cache_dir / "testgrp.tle").exists()

    # 2. Fresh cache -> CACHED without upstream call
    with patch("app.tle_fetcher.requests.get", side_effect=AssertionError("should use fresh cache")):
        st_cached = tle_fetcher.get_telemetry_status(group="testgrp")
    assert st_cached.status in ("LIVE", "CACHED")
    assert st_cached.record_count == 1

    # 3. Expire cache & simulate HTTP 403 -> STALE cache preserved + cooldown set
    old = time.time() - (config.CACHE_TTL_SECONDS + 120)
    os.utime(cache_dir / "testgrp.tle", (old, old))
    with patch("app.tle_fetcher.requests.get", return_value=_mock_resp(403, "Forbidden")):
        recs, prov = tle_fetcher.get_tles_with_provenance(group="testgrp", force_refresh=False)
    assert len(recs) == 1
    assert prov.data_source == "celestrak_stale_cache"
    st_stale = tle_fetcher.get_telemetry_status(group="testgrp")
    assert st_stale.status == "STALE"
    assert st_stale.error_code == "HTTP_403"
    assert st_stale.cooldown_remaining_seconds is not None and st_stale.cooldown_remaining_seconds > 0

    # 4. Recovery on explicit force_refresh -> LIVE again & error cleared
    with patch("app.tle_fetcher.requests.get", return_value=_mock_resp(200, VALID_ISS_BLOCK)):
        recs, st_rec = tle_fetcher.refresh_telemetry(group="testgrp", force_refresh=True)
    assert len(recs) == 1
    assert st_rec.status == "LIVE"
    assert st_rec.error_code is None


@pytest.mark.parametrize(
    "status_code,body,expected_code",
    [
        (403, "Forbidden", "HTTP_403"),
        (429, "Too Many Requests", "HTTP_429"),
        (500, "Server Error", "HTTP_500"),
        (200, "<html><body>Error</body></html>", "INVALID_PAYLOAD"),
    ],
)
def test_upstream_errors_no_cache_yields_offline_or_error(isolated_telemetry, status_code, body, expected_code):
    with patch("app.tle_fetcher.time.sleep", return_value=None):
        with patch("app.tle_fetcher.requests.get", return_value=_mock_resp(status_code, body)):
            recs, st = tle_fetcher.refresh_telemetry(group="nocachegrp", force_refresh=True)
    assert recs == []
    assert st.error_code == expected_code
    assert st.status in ("OFFLINE", "ERROR")
    assert st.source == "none"


def test_network_timeout_retries_and_preserves_clean_error(isolated_telemetry):
    with patch("app.tle_fetcher.time.sleep", return_value=None):
        with patch("app.tle_fetcher.requests.get", side_effect=requests.Timeout("read timed out")) as mget:
            recs, st = tle_fetcher.refresh_telemetry(group="timeoutgrp", force_refresh=True)
    assert mget.call_count == 3
    assert recs == []
    assert st.status == "OFFLINE"
    assert st.error_code == "TIMEOUT"


def test_concurrent_refresh_protection_deduplicates_upstream_calls(isolated_telemetry):
    calls = 0
    calls_lock = threading.Lock()

    def slow_fetch(*args, **kwargs):
        nonlocal calls
        with calls_lock:
            calls += 1
        time.sleep(0.05)
        return _mock_resp(200, VALID_ISS_BLOCK)

    results = []
    with patch("app.tle_fetcher.requests.get", side_effect=slow_fetch):
        threads = [
            threading.Thread(
                target=lambda: results.append(
                    tle_fetcher.get_tles_with_provenance(group="concgrp", force_refresh=False)
                )
            )
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    assert len(results) == 4
    assert calls == 1


def test_scheduler_background_telemetry_refresh(isolated_telemetry):
    sched = scheduler.WatchlistScheduler(poll_seconds=1.0)
    with patch("app.tle_fetcher.refresh_telemetry") as mref:
        sched._maybe_refresh_telemetry()
        sched._maybe_refresh_telemetry()  # within refresh interval -> skipped
    assert mref.call_count == 1


def test_telemetry_api_endpoints_sample_and_live_and_cors(isolated_telemetry):
    assert "http://localhost:5174" in config.FRONTEND_ORIGINS
    assert "http://127.0.0.1:5174" in config.FRONTEND_ORIGINS

    client = TestClient(main.app)
    r_sample = client.get("/api/telemetry/status?group=stations&use_sample_data=true")
    assert r_sample.status_code == 200
    assert r_sample.json()["status"] == "SAMPLE"
    assert r_sample.json()["record_count"] == 3

    with patch("app.tle_fetcher.requests.get", return_value=_mock_resp(200, VALID_ISS_BLOCK)):
        r_ref = client.post("/api/telemetry/refresh?group=apigrp&use_sample_data=false&force_refresh=true")
    assert r_ref.status_code == 200
    payload = r_ref.json()
    assert payload["telemetry"]["status"] == "LIVE"
    assert len(payload["records"]) == 1

    r_cat = client.get("/api/telemetry/catalog?group=apigrp&use_sample_data=false")
    assert r_cat.status_code == 200
    assert len(r_cat.json()["records"]) == 1
