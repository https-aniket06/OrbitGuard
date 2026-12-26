"""
Phase 4 Validation Tests:
- 4.2: TEME / J2000 / EME2000 / GCRF frame transformations & mixed-frame CDM
- 4.3: CDM state/covariance epoch consistency & non-TCA covariance rejection
- 4.4: Finite-burn maneuver RK4 integration & burn duration constraints
- 4.5: Background job TTL eviction & bounded retention
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from app import frames, main, models, tle_fetcher
from app.cdm_parser import CDMParseError, parse_and_evaluate_cdm
from app.maneuver import analyze_avoidance_maneuvers
from app.propagator import PropagatedObject, propagate_all


# ---------------------------------------------------------------------------
# Phase 4.2: Inertial Frame Transformations
# ---------------------------------------------------------------------------


def test_frame_rotation_orthogonality_and_roundtrip():
    epoch = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    r = np.array([5100.0, -4200.0, 1800.0])
    v = np.array([4.1, 5.2, -3.3])
    cov = np.diag([0.5, 1.2, 0.3])

    for src, dst in [("TEME", "J2000"), ("TEME", "GCRF"), ("J2000", "GCRF")]:
        rot = frames.frame_rotation_matrix(src, dst, epoch)
        np.testing.assert_allclose(rot.T @ rot, np.eye(3), atol=1e-12)
        assert np.linalg.det(rot) == pytest.approx(1.0, abs=1e-12)

        r1, v1, c1 = frames.transform_state_and_covariance(r, v, cov, src, dst, epoch)
        r2, v2, c2 = frames.transform_state_and_covariance(r1, v1, c1, dst, src, epoch)
        np.testing.assert_allclose(r2, r, atol=1e-9)
        np.testing.assert_allclose(v2, v, atol=1e-11)
        np.testing.assert_allclose(c2, cov, atol=1e-11)


def test_mixed_inertial_frame_cdm_converts_safely():
    cdm_mixed = """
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
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 200000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
OBJECT = OBJECT2
OBJECT_DESIGNATOR = 99001
OBJECT_NAME = DEB
REF_FRAME = TEME
X = 6790.1 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = -7.66 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 200000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
"""
    res = parse_and_evaluate_cdm(cdm_mixed, hard_body_radius_m=20.0)
    assert res["frame_conversion_applied"] is True
    assert res["reference_frame"] == "J2000"
    assert res["probability"].collision_probability is not None


# ---------------------------------------------------------------------------
# Phase 4.3: CDM Epoch & Covariance Consistency
# ---------------------------------------------------------------------------


def test_cdm_epoch_mismatch_refuses_unjustified_cov_propagation():
    cdm_cov_old = """
CCSDS_CDM_VERS = 1.0
TCA = 2026-12-26T12:00:00.000
OBJECT = OBJECT1
OBJECT_DESIGNATOR = 25544
OBJECT_NAME = ISS
REF_FRAME = EME2000
STATE_EPOCH = 2026-12-26T11:50:00.000
COV_EPOCH = 2026-12-26T11:50:00.000
X = 6790.0 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = 7.66 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 200000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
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
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 200000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
"""
    res = parse_and_evaluate_cdm(cdm_cov_old, hard_body_radius_m=20.0)
    assert res["covariance_parsed"] is False
    assert res["probability"].collision_probability is None
    assert res["probability"].uncertainty_status == "UNSUPPORTED_COVARIANCE_EPOCH"


# ---------------------------------------------------------------------------
# Phase 4.4: Finite-Burn Maneuver Integration
# ---------------------------------------------------------------------------


def test_finite_burn_maneuver_and_duration_constraint():
    records = tle_fetcher.load_sample()
    epoch = tle_fetcher.parse_tle_epoch(records[0].line1)
    assert epoch is not None
    iss_rec = records[0]
    crossing_rec = models.TLERecord(
        name="CROSSING-DEBRIS",
        norad_id="99001",
        line1="1 99001U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9998",
        line2="2 99001  98.2000 180.0000 0001428  93.5566  38.9430 15.49386052241634",
    )
    prop = propagate_all([iss_rec, crossing_rec], start=epoch, window_hours=24.0, step_seconds=60.0)
    iss_obj = prop[iss_rec.norad_id]
    cross_obj = prop[crossing_rec.norad_id]
    offset = iss_obj.positions_km[720] - cross_obj.positions_km[720] + np.array([0.5, 0.0, 0.0])
    prop[crossing_rec.norad_id] = PropagatedObject(
        record=cross_obj.record,
        t_offsets=cross_obj.t_offsets,
        positions_km=cross_obj.positions_km + offset,
        velocities_kmps=cross_obj.velocities_kmps,
    )

    req = models.ManeuverAnalysisRequest(
        norad_id_a=iss_rec.norad_id,
        norad_id_b=crossing_rec.norad_id,
        window_hours=24.0,
        step_seconds=60.0,
        threshold_km=25.0,
        constraints=models.SpacecraftConstraints(
            spacecraft_mass_kg=1000.0,
            available_propellant_kg=50.0,
            thruster_isp_s=300.0,
            thrust_n=5.0,
            burn_duration_limit_s=10.0,
        ),
    )
    res = analyze_avoidance_maneuvers(req, prop, epoch, "SAMPLE", "sample_file")
    assert all(c.burn_model == "FINITE_BURN_RK4" for c in res.candidates)
    assert all(c.burn_duration_seconds is not None and c.burn_duration_seconds > 0 for c in res.candidates)
    assert any(c.predicted_miss_distance_km > c.original_miss_distance_km for c in res.candidates)


# ---------------------------------------------------------------------------
# Phase 4.5: Job TTL Eviction & Bounded Retention
# ---------------------------------------------------------------------------


def test_job_ttl_and_max_retention_preserves_active_jobs():
    with main._JOBS_LOCK:
        saved_jobs = dict(main._JOBS)
        saved_flags = dict(main._JOB_CANCEL_FLAGS)
        saved_fin = dict(main._JOB_FINISHED_AT)
        main._JOBS.clear()
        main._JOB_CANCEL_FLAGS.clear()
        main._JOB_FINISHED_AT.clear()

    try:
        now = time.monotonic()
        with main._JOBS_LOCK:
            # 1 active job
            main._JOBS["active-1"] = models.ScreeningJobStatus(job_id="active-1", status="RUNNING", stage="PROPAGATING_SGP4")
            # 1 expired completed job
            main._JOBS["expired-1"] = models.ScreeningJobStatus(job_id="expired-1", status="COMPLETED", stage="COMPLETE")
            main._JOB_FINISHED_AT["expired-1"] = now - (main.JOB_TTL_SECONDS + 10.0)
            # 1 fresh completed job
            main._JOBS["fresh-1"] = models.ScreeningJobStatus(job_id="fresh-1", status="COMPLETED", stage="COMPLETE")
            main._JOB_FINISHED_AT["fresh-1"] = now - 5.0

            removed = main._cleanup_expired_jobs_locked(now_mono=now)
            assert removed == 1
            assert "expired-1" not in main._JOBS
            assert "active-1" in main._JOBS
            assert "fresh-1" in main._JOBS
    finally:
        with main._JOBS_LOCK:
            main._JOBS.clear()
            main._JOB_CANCEL_FLAGS.clear()
            main._JOB_FINISHED_AT.clear()
            main._JOBS.update(saved_jobs)
            main._JOB_CANCEL_FLAGS.update(saved_flags)
            main._JOB_FINISHED_AT.update(saved_fin)
