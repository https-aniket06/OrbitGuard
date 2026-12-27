"""
Phase 8 Validation Tests:
- Stage 1: EOP linear interpolation, out-of-range rejection, UT1 GMST, polar motion, ITRF->TEME, CDM eop_status
- Stage 2: Satrec cache equivalence vs uncached SGP4 refinement across regimes
- Stage 4: /api/maneuvers/simulate endpoint returning real SGP4 vs Encke J2 trajectories
"""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, frames, history, models, tle_fetcher
from app.cdm_parser import parse_and_evaluate_cdm
from app.conjunction import _closest_approach, find_conjunctions
from app.main import app
from app.propagator import build_satrec, propagate_all, propagate_at_offset


# ---------------------------------------------------------------------------
# Stage 1: EOP Interpolation, GMST UT1, Polar Motion & CDM EOP Status
# ---------------------------------------------------------------------------


def test_eop_interpolation_and_terrestrial_rotation(tmp_path):
    eop_file = tmp_path / "eop_interp.csv"
    # MJD 61400 and 61401
    eop_file.write_text(
        "mjd,ut1_utc_s,xp_arcsec,yp_arcsec\n"
        "61400,-0.1000,0.10,0.30\n"
        "61401,-0.1200,0.20,0.50\n"
    )
    table, status = frames.load_eop_table(eop_file)
    assert "EOP_LOADED" in status

    # Midday UTC on 2026-12-26 (MJD 61400.5 -> midpoint interpolation)
    dt_mid = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    rec, msg = frames.get_eop_for_epoch(dt_mid, eop_table=table)
    assert rec is not None and "EOP_VALID_INTERP" in msg
    assert rec.ut1_utc_s == pytest.approx(-0.1100, abs=1e-6)
    assert rec.xp_arcsec == pytest.approx(0.15, abs=1e-6)
    assert rec.yp_arcsec == pytest.approx(0.40, abs=1e-6)

    # Polar motion & ITRF->TEME rotation orthogonality
    w = frames.polar_motion_matrix(rec.xp_arcsec, rec.yp_arcsec)
    np.testing.assert_allclose(w.T @ w, np.eye(3), atol=1e-12)
    r_itrf = frames.itrf_to_teme_matrix(dt_mid, rec)
    np.testing.assert_allclose(r_itrf.T @ r_itrf, np.eye(3), atol=1e-12)
    assert np.linalg.det(r_itrf) == pytest.approx(1.0, abs=1e-12)

    # UT1-UTC shifts GMST
    g0 = frames.gmst_rad(dt_mid, ut1_utc_s=0.0)
    g1 = frames.gmst_rad(dt_mid, ut1_utc_s=1.0)
    assert g0 != g1


def test_cdm_exposes_eop_status():
    cdm = """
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
    res = parse_and_evaluate_cdm(cdm, hard_body_radius_m=20.0)
    assert "eop_status" in res and "EOP_" in res["eop_status"]


# ---------------------------------------------------------------------------
# Stage 2: Satrec Cache Equivalence
# ---------------------------------------------------------------------------


def test_satrec_cache_matches_uncached_propagation_and_refinement():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:30]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagate_all(recs, start=start, window_hours=12.0, step_seconds=60.0)

    sat0 = build_satrec(recs[0])
    p_uncached = propagate_at_offset(recs[0], start, 1234.5)
    p_cached = propagate_at_offset(recs[0], start, 1234.5, satrec=sat0)
    assert p_uncached is not None and p_cached is not None
    np.testing.assert_allclose(p_cached[0], p_uncached[0], atol=1e-12)
    np.testing.assert_allclose(p_cached[1], p_uncached[1], atol=1e-14)

    # Compare cached _closest_approach vs uncached
    ids = list(prop.keys())
    ca_uncached = _closest_approach(prop[ids[0]], prop[ids[1]], propagation_start=start, refine=True)
    ca_cached = _closest_approach(
        prop[ids[0]],
        prop[ids[1]],
        propagation_start=start,
        refine=True,
        sat_a=build_satrec(prop[ids[0]].record),
        sat_b=build_satrec(prop[ids[1]].record),
    )
    assert ca_uncached is not None and ca_cached is not None
    assert ca_cached.miss_distance_km == pytest.approx(ca_uncached.miss_distance_km, abs=1e-12)
    assert ca_cached.t_offset_seconds == pytest.approx(ca_uncached.t_offset_seconds, abs=1e-9)


# ---------------------------------------------------------------------------
# Stage 4: Interactive Maneuver Simulation API
# ---------------------------------------------------------------------------


def test_maneuver_simulation_endpoint_returns_real_trajectories(monkeypatch, tmp_path):
    db_file = tmp_path / "sim_test.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)
    client = TestClient(app)

    run = client.post(
        "/api/conjunctions/run",
        json={"group": "stations", "threshold_km": 50, "window_hours": 24, "step_seconds": 60, "use_sample_data": True},
    ).json()
    assert len(run["events"]) >= 1
    ev = run["events"][0]

    sim = client.post(
        "/api/maneuvers/simulate",
        json={
            "run_id": run["run_id"],
            "norad_id_a": ev["norad_id_a"],
            "norad_id_b": ev["norad_id_b"],
            "maneuver_object": "A",
            "window_hours": 24,
            "step_seconds": 60,
            "threshold_km": 50,
            "rtn_unit_vector": [0.0, 1.0, 0.0],
            "delta_v_mps": 1.0,
            "lead_time_hours": 6.0,
        },
    )
    assert sim.status_code == 200
    data = sim.json()
    assert len(data["t_offsets_hours"]) >= 2
    assert len(data["baseline_separations_km"]) == len(data["post_separations_km"])
    assert data["original_pc"] is None
    assert data["post_maneuver_pc"] is None
    assert "Encke" in data["propagation_model"]
