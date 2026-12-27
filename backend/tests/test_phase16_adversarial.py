"""
Phase 16 Adversarial Testing & Scientific Failure-Hunting Suite.
"""

from __future__ import annotations

import math
import threading

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import cdm_parser, conjunction, frames, main as app_main, maneuver, probability, propagator, tle_fetcher
from app.models import TLERecord


def test_conjunction_pruning_and_partial_nan_adversarial():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:200]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagator.propagate_all(recs, start=start, window_hours=12.0, step_seconds=60.0)
    ref = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=False, use_spatial_hash=False)
    aabb = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=False)
    sh = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=True)
    assert len(ref) == len(aabb) == len(sh)

    # Partial NaNs in trajectory
    t = np.arange(0, 601, 60, dtype=np.float64)
    pa_pos = np.zeros((len(t), 3)); pa_pos[5:] = np.nan
    pb_pos = np.zeros((len(t), 3)); pb_pos[:, 1] = 10.0; pb_pos[:3, :] = np.nan
    pa = propagator.PropagatedObject(TLERecord(name="A", norad_id="1", line1="1", line2="2"), t, pa_pos, np.zeros((len(t), 3)))
    pb = propagator.PropagatedObject(TLERecord(name="B", norad_id="2", line1="1", line2="2"), t, pb_pos, np.zeros((len(t), 3)))
    res_nan = conjunction.find_conjunctions({"1": pa, "2": pb}, 25.0, start, refine_tca=False, use_radial_prefilter=True)
    assert len(res_nan) == 1


def test_pc_adversarial_extreme_sharp_peak_and_pathologies():
    # Extreme sharp peak: sigma = 1e-6 km (1 mm), hbr = 0.02 km (20 m), r_rel = 0 -> Pc must be ~1.0
    pc_sharp, _, err = probability.compute_b_plane_pc(
        np.zeros(3), np.array([0.0, 10.0, 0.0]), np.diag([1e-12, 1e-12, 1e-12]), 0.02
    )
    assert err is None
    assert pc_sharp == pytest.approx(1.0, abs=1e-12)

    # Huge sigma = 1e4 km
    pc_huge, _, err_h = probability.compute_b_plane_pc(
        np.zeros(3), np.array([0.0, 10.0, 0.0]), np.diag([1e8, 1e8, 1e8]), 0.02
    )
    exact_huge = 1.0 - math.exp(-(0.02**2) / (2.0 * 1e8))
    assert err_h is None and pc_huge == pytest.approx(exact_huge, rel=1e-3)

    # Singular velocity rejected
    pc_z, _, err_z = probability.compute_b_plane_pc(np.array([0.1, 0.0, 0.0]), np.zeros(3), np.eye(3), 0.01)
    assert pc_z is None and err_z is not None


def test_stm_heo_48h_and_maneuver_boundary():
    r_heo = np.array([7000.0, 0.0, 0.0])
    v_heo = np.array([0.0, 9.8, 0.0])
    phi_heo = cdm_parser._compute_j2_stm(r_heo, v_heo, 48.0 * 3600.0)
    c0 = np.diag([0.01, 0.04, 0.01, 1e-7, 1e-7, 1e-7])
    c48 = phi_heo @ c0 @ phi_heo.T
    c48_sym = 0.5 * (c48 + c48.T)
    assert np.all(np.linalg.eigvalsh(c48_sym) > 0.0)

    iss1 = "1 25544U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996"
    iss2 = "2 25544  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634"
    rec = TLERecord(name="ISS", norad_id="25544", line1=iss1, line2=iss2)
    start = tle_fetcher.parse_tle_epoch(iss1)
    assert start is not None
    base = propagator.propagate_object(rec, start, window_hours=2.0, step_seconds=60.0)

    p_last = maneuver.propagate_post_maneuver(base, len(base.t_offsets) - 1, np.array([0.0, 0.001, 0.0]))
    assert np.allclose(p_last.positions_km, base.positions_km)

    p_zfin, dur_z = maneuver.propagate_post_maneuver_finite(base, 0, np.array([0.0, 1.0, 0.0]), 0.0, 500.0, 220.0, 10.0)
    assert dur_z == 0.0 and np.allclose(p_zfin.positions_km, base.positions_km)


def test_concurrent_jobs_and_api_validation():
    client = TestClient(app_main.app)
    results = []

    def submit_job():
        r = client.post(
            "/api/conjunctions/jobs",
            json={"group": "stations", "threshold_km": 50, "window_hours": 12, "step_seconds": 60, "use_sample_data": True},
        )
        results.append((r.status_code, r.json().get("job_id")))

    threads = [threading.Thread(target=submit_job) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert all(code == 200 and jid for code, jid in results)
    for _, jid in results:
        assert client.delete(f"/api/conjunctions/jobs/{jid}").status_code == 200

    # Invalid threshold rejected
    bad = client.post("/api/conjunctions/run", json={"threshold_km": -5, "use_sample_data": True})
    assert bad.status_code == 422
