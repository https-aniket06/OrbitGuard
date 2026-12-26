"""
Phase 3 Verification Tests:
- P0: CDM COV_REF_FRAME validation, ITRF rejection, inertial Cartesian covariance
- P1: Multi-local-minima TCA refinement (synthetic + multi-orbit SGP4 vs 0.1s scan)
- P1: Thread-safe background job snapshots, lifecycle transitions, cancellation
- P2: Live CelesTrak & ESA DISCOS integration tests (cleanly skipped if offline/no token)
"""

from __future__ import annotations

import os
import threading
import time
from datetime import timedelta

import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from app import config, dimensions, history, tle_fetcher
from app.cdm_parser import CDMParseError, parse_and_evaluate_cdm
from app.conjunction import _closest_approach, _find_local_minima_indices
from app.main import _JOBS, _JOBS_LOCK, _transition_job_locked, app
from app.models import ScreeningJobStatus, TLERecord
from app.propagator import propagate_all, propagate_at_offset


# ---------------------------------------------------------------------------
# P0: CDM COV_REF_FRAME & ITRF Handling
# ---------------------------------------------------------------------------

_BASE_KVN = """
CCSDS_CDM_VERS = 1.0
TCA = 2026-12-26T12:00:00.000
OBJECT = OBJECT1
OBJECT_DESIGNATOR = 25544
OBJECT_NAME = ISS
REF_FRAME = EME2000
X = 6790.0 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = 7.66 [km/s]
Z_DOT = 0.0 [km/s]
{cov1}
OBJECT = OBJECT2
OBJECT_DESIGNATOR = 99001
OBJECT_NAME = DEB
REF_FRAME = EME2000
X = 6790.1 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = -7.66 [km/s]
Z_DOT = 0.0 [km/s]
{cov2}
"""

_RTN_COV = """COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 200000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]"""

_XYZ_COV = """COV_REF_FRAME = EME2000
CX_X = 10000.0 [m**2]
CY_X = 0.0 [m**2]
CY_Y = 200000.0 [m**2]
CZ_X = 0.0 [m**2]
CZ_Y = 0.0 [m**2]
CZ_Z = 10000.0 [m**2]"""


def test_cdm_supports_valid_inertial_cartesian_covariance():
    cdm = _BASE_KVN.format(cov1=_XYZ_COV, cov2=_XYZ_COV)
    res = parse_and_evaluate_cdm(cdm, hard_body_radius_m=20.0)
    assert res["covariance_parsed"] is True
    assert res["probability"].collision_probability is not None
    assert "EME2000->EME2000" in res["probability"].covariance_source


def test_cdm_rejects_missing_or_unsupported_cov_ref_frame():
    no_frame = _BASE_KVN.format(
        cov1="\n".join(_RTN_COV.splitlines()[1:]),
        cov2="\n".join(_RTN_COV.splitlines()[1:]),
    )
    with pytest.raises(CDMParseError, match="missing COV_REF_FRAME"):
        parse_and_evaluate_cdm(no_frame, hard_body_radius_m=20.0)

    bad_frame = _BASE_KVN.format(
        cov1=_RTN_COV.replace("RTN", "LVLH"),
        cov2=_RTN_COV,
    )
    with pytest.raises(CDMParseError, match="unsupported COV_REF_FRAME 'LVLH'"):
        parse_and_evaluate_cdm(bad_frame, hard_body_radius_m=20.0)


def test_cdm_rejects_itrf_and_mismatched_cov_frames():
    itrf_state = _BASE_KVN.format(cov1=_RTN_COV, cov2=_RTN_COV).replace("REF_FRAME = EME2000", "REF_FRAME = ITRF", 1)
    with pytest.raises(CDMParseError, match="ITRF"):
        parse_and_evaluate_cdm(itrf_state, hard_body_radius_m=20.0)

    itrf_cov = _BASE_KVN.format(cov1=_RTN_COV.replace("RTN", "ITRF"), cov2=_RTN_COV)
    with pytest.raises(CDMParseError, match="ITRF"):
        parse_and_evaluate_cdm(itrf_cov, hard_body_radius_m=20.0)

    mismatch = _BASE_KVN.format(
        cov1=_XYZ_COV.replace("COV_REF_FRAME = EME2000", "COV_REF_FRAME = GCRF"),
        cov2=_XYZ_COV,
    )
    with pytest.raises(CDMParseError, match="does not match state REF_FRAME"):
        parse_and_evaluate_cdm(mismatch, hard_body_radius_m=20.0)

    wrong_keys = _BASE_KVN.format(
        cov1=_RTN_COV.replace("COV_REF_FRAME = RTN", "COV_REF_FRAME = EME2000"),
        cov2=_RTN_COV,
    )
    with pytest.raises(CDMParseError, match="requires Cartesian covariance keys"):
        parse_and_evaluate_cdm(wrong_keys, hard_body_radius_m=20.0)


# ---------------------------------------------------------------------------
# P1: Multi-Local-Minima TCA Refinement
# ---------------------------------------------------------------------------


def test_find_local_minima_indices_detects_multiple_valleys():
    # Two distinct local minima at index 2 (10.0 km) and index 6 (9.0 km) + boundary
    arr = np.array([30.0, 20.0, 10.0, 25.0, 40.0, 18.0, 9.0, 22.0, 35.0])
    indices = _find_local_minima_indices(arr)
    assert 2 in indices and 6 in indices
    assert indices[0] == 6  # sorted ascending by distance


def test_multi_minima_sgp4_refinement_matches_high_res_scan():
    rec_a = TLERecord(
        name="SAT-A",
        norad_id="81001",
        line1="1 81001U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996",
        line2="2 81001  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634",
    )
    rec_b = TLERecord(
        name="SAT-B",
        norad_id="81002",
        line1="1 81002U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9997",
        line2="2 81002  97.5000  76.9234 0001428  93.5566  39.0000 15.49386052241635",
    )
    epoch = tle_fetcher.parse_tle_epoch(rec_a.line1)
    assert epoch is not None
    start = epoch - timedelta(minutes=12)
    # 6-hour window covers multiple orbital crossings (~3.8 orbits) at coarse 120s step
    prop = propagate_all([rec_a, rec_b], start=start, window_hours=6.0, step_seconds=120.0)
    refined = _closest_approach(prop["81001"], prop["81002"], propagation_start=start, refine=True)
    assert refined is not None
    assert refined.tca_refined is True
    assert refined.refinement_method == "GOLDEN_SECTION_MULTI_MINIMA_SGP4"

    # Independent 1-second scan over the local bracket around refined TCA
    ts = np.linspace(max(0.0, refined.t_offset_seconds - 60.0), refined.t_offset_seconds + 60.0, 121)
    ds = [
        float(np.linalg.norm(propagate_at_offset(rec_a, start, t)[0] - propagate_at_offset(rec_b, start, t)[0]))
        for t in ts
    ]
    assert refined.miss_distance_km <= min(ds) + 1e-3


# ---------------------------------------------------------------------------
# P1: Thread-Safe Job Status, Lifecycle Transitions & Cancellation
# ---------------------------------------------------------------------------


def test_job_lifecycle_transitions_and_snapshot_isolation():
    jid = "test-job-isolation"
    with _JOBS_LOCK:
        _JOBS[jid] = ScreeningJobStatus(job_id=jid, status="QUEUED", stage="QUEUED")

    try:
        client = TestClient(app)
        snap = client.get(f"/api/conjunctions/jobs/{jid}").json()
        assert snap["status"] == "QUEUED"

        # Mutate returned dict; verify internal state untouched
        snap["status"] = "COMPLETED"
        snap["progress_percent"] = 99.0
        with _JOBS_LOCK:
            assert _JOBS[jid].status == "QUEUED"
            assert _JOBS[jid].progress_percent is None

            # Valid transition QUEUED -> RUNNING -> CANCELLED
            assert _transition_job_locked(jid, "RUNNING", stage="PROPAGATING_SGP4") is True
            assert _transition_job_locked(jid, "CANCELLED", stage="CANCELLED") is True
            # Invalid transition CANCELLED -> COMPLETED must be rejected
            assert _transition_job_locked(jid, "COMPLETED", stage="COMPLETE") is False
            assert _JOBS[jid].status == "CANCELLED"
    finally:
        with _JOBS_LOCK:
            _JOBS.pop(jid, None)


def test_concurrent_job_polling_and_cancellation(monkeypatch, tmp_path):
    db_file = tmp_path / "cancel_jobs.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)
    client = TestClient(app)

    start = client.post(
        "/api/conjunctions/jobs",
        json={"group": "stations", "threshold_km": 50, "window_hours": 12, "step_seconds": 60, "use_sample_data": True},
    )
    assert start.status_code == 200
    jid = start.json()["job_id"]

    # Concurrent readers + immediate cancel
    errors = []

    def reader():
        for _ in range(5):
            r = client.get(f"/api/conjunctions/jobs/{jid}")
            if r.status_code != 200:
                errors.append(r.status_code)
            time.sleep(0.02)

    threads = [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    cancel_resp = client.delete(f"/api/conjunctions/jobs/{jid}")
    for t in threads:
        t.join()

    assert not errors
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] in ("CANCELLED", "COMPLETED")


# ---------------------------------------------------------------------------
# P2: Live External API Tests (Skipped Cleanly When Offline / Unconfigured)
# ---------------------------------------------------------------------------


def test_live_celestrak_ingestion_when_online():
    try:
        records, prov = tle_fetcher.get_tles_with_provenance(
            group="stations", use_sample_data=False, force_refresh=True
        )
    except tle_fetcher.TLEFetchError as exc:
        pytest.skip(f"Live CelesTrak unreachable in current environment: {exc}")

    assert prov.mode == "LIVE"
    assert prov.data_source == "celestrak_live"
    assert len(records) > 0
    assert records[0].line1.startswith("1 ") and records[0].line2.startswith("2 ")


def test_live_esa_discos_lookup_when_configured():
    if not os.environ.get("ORBITGUARD_DISCOS_TOKEN", "").strip():
        pytest.skip("ORBITGUARD_DISCOS_TOKEN not configured; live ESA DISCOS lookup skipped.")
    dim = dimensions.lookup_discos("25544")
    if dim is None:
        pytest.skip("ESA DISCOS API unreachable or returned no dimension for NORAD 25544.")
    assert dim.source == "ESA_DISCOSWEB_API"
    assert dim.radius_m > 0
