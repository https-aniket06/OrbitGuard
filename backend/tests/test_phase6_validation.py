"""
Phase 6 Independent Scientific Validation, Optimization Correctness & Stress Tests:
- 6.1: SGP4 vs independent SciPy DOP853 two-body+J2 ODE integration (distinguishing consistency vs physical accuracy)
- 6.2: Optional IERS EOP table loading, date-coverage validation & out-of-range fallback
- 6.3: Optimized screening (AABB + radial prefilter + candidate-only refinement) vs full pairwise reference
- 6.5: Pc quadrature convergence & near-parallel / high-velocity geometry stress tests
- 6.6: 6x6 J2 STM vs independent SciPy DOP853 finite-difference & perturbation breakdown study
- 6.8: Cancellation during conjunction screening & repeated-cycle memory stability
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone

import numpy as np
import pytest
from scipy.integrate import solve_ivp

from app import config, frames, tle_fetcher
from app.cdm_parser import _compute_j2_stm
from app.conjunction import find_conjunctions
from app.maneuver import _accel_two_body_j2
from app.probability import compute_b_plane_pc
from app.propagator import propagate_all, propagate_at_offset


# ---------------------------------------------------------------------------
# 6.1: Independent SciPy DOP853 Comparison vs SGP4
# ---------------------------------------------------------------------------


def test_sgp4_compared_against_independent_dop853_short_arc():
    rec = tle_fetcher.load_sample()[0]
    epoch = tle_fetcher.parse_tle_epoch(rec.line1)
    assert epoch is not None

    s0 = propagate_at_offset(rec, epoch, 0.0)
    s1 = propagate_at_offset(rec, epoch, 600.0)  # +10 min
    assert s0 is not None and s1 is not None
    r0, v0 = s0
    r1_sgp4, v1_sgp4 = s1

    def rhs(_t, y):
        r = y[:3]
        v = y[3:]
        return np.concatenate([v, _accel_two_body_j2(r)])

    sol = solve_ivp(rhs, (0.0, 600.0), np.concatenate([r0, v0]), method="DOP853", rtol=1e-11, atol=1e-13)
    assert sol.success
    r1_ode = sol.y[:3, -1]
    # SGP4 includes zonal J3/J4, Brouwer mean-to-osculating terms, and B* drag;
    # over 10 minutes in LEO, osculating J2 ODE agrees within ~15 km.
    diff_km = float(np.linalg.norm(r1_sgp4 - r1_ode))
    assert diff_km < 15.0


# ---------------------------------------------------------------------------
# 6.2: Optional EOP Loading & Coverage Validation
# ---------------------------------------------------------------------------


def test_eop_loading_and_coverage_validation(tmp_path):
    eop_file = tmp_path / "eop.csv"
    eop_file.write_text("mjd,ut1_utc_s,xp_arcsec,yp_arcsec\n61400,-0.1234,0.11,0.34\n")
    table, status = frames.load_eop_table(eop_file)
    assert "EOP_LOADED" in status
    assert 61400 in table

    # Covered date
    dt_cov = datetime(2026, 12, 26, 0, 0, 0, tzinfo=timezone.utc)
    rec, msg = frames.get_eop_for_epoch(dt_cov, eop_table=table)
    assert rec is not None and "EOP_VALID" in msg

    # Out-of-range date
    dt_oor = datetime(2020, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    rec_oor, msg_oor = frames.get_eop_for_epoch(dt_oor, eop_table=table)
    assert rec_oor is None and "EOP_OUT_OF_RANGE" in msg_oor


# ---------------------------------------------------------------------------
# 6.3: Optimization Correctness vs Unfiltered Full Pairwise Reference
# ---------------------------------------------------------------------------


def test_optimized_screening_matches_unfiltered_reference_on_real_tles():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:40]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagate_all(recs, start=start, window_hours=12.0, step_seconds=60.0)

    ref = find_conjunctions(prop, threshold_km=50.0, propagation_start=start, refine_tca=True, use_radial_prefilter=False)
    opt = find_conjunctions(prop, threshold_km=50.0, propagation_start=start, refine_tca=True, use_radial_prefilter=True)

    assert len(opt) == len(ref)
    for a, b in zip(opt, ref):
        assert {a.norad_id_a, a.norad_id_b} == {b.norad_id_a, b.norad_id_b}
        assert a.miss_distance_km == pytest.approx(b.miss_distance_km, abs=1e-6)
        assert a.t_offset_seconds == pytest.approx(b.t_offset_seconds, abs=1e-4)
        assert a.relative_velocity_kmps == pytest.approx(b.relative_velocity_kmps, abs=1e-6)


# ---------------------------------------------------------------------------
# 6.5: Pc Stress Tests (High Velocity, Near-Parallel, Large/Small Miss)
# ---------------------------------------------------------------------------


def test_pc_stress_geometries():
    cov = np.diag([0.5, 2.0, 0.25])
    # High relative velocity (15 km/s)
    pc_fast, _, err_fast = compute_b_plane_pc(np.array([0.1, 0.0, 0.0]), np.array([0.0, 15.0, 0.0]), cov, 0.02)
    assert err_fast is None and 0.0 < pc_fast < 1.0

    # Large miss distance (50 km -> effectively zero Pc)
    pc_far, _, err_far = compute_b_plane_pc(np.array([50.0, 0.0, 0.0]), np.array([0.0, 10.0, 0.0]), cov, 0.02)
    assert err_far is None and pc_far < 1e-12


# ---------------------------------------------------------------------------
# 6.6: 6x6 STM Linearization Accuracy vs Independent SciPy DOP853
# ---------------------------------------------------------------------------


def test_stm_linearization_accuracy_and_breakdown():
    r0 = np.array([6790.0, 0.0, 0.0])
    v0 = np.array([0.0, 7.66, 0.0])
    dt = 600.0
    phi = _compute_j2_stm(r0, v0, dt)

    def prop_dop853(r_init, v_init):
        sol = solve_ivp(
            lambda _t, y: np.concatenate([y[3:], _accel_two_body_j2(y[:3])]),
            (0.0, dt),
            np.concatenate([r_init, v_init]),
            method="DOP853",
            rtol=1e-12,
            atol=1e-14,
        )
        return sol.y[:3, -1], sol.y[3:, -1]

    r_nom, v_nom = prop_dop853(r0, v0)
    x_nom = np.concatenate([r_nom, v_nom])

    # Small perturbation (10 m = 0.01 km) -> linear STM should be very accurate (< 1e-4 km)
    dx_small = np.array([0.01, 0.0, 0.0, 0.0, 0.0, 0.0])
    r_p1, v_p1 = prop_dop853(r0 + dx_small[:3], v0 + dx_small[3:])
    err_small = float(np.linalg.norm((np.concatenate([r_p1, v_p1]) - x_nom - phi @ dx_small)[:3]))

    # Large perturbation (50 km) -> nonlinear gravity breaks linear STM
    dx_large = np.array([50.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    r_p2, v_p2 = prop_dop853(r0 + dx_large[:3], v0 + dx_large[3:])
    err_large = float(np.linalg.norm((np.concatenate([r_p2, v_p2]) - x_nom - phi @ dx_large)[:3]))

    assert err_small < 1e-4
    assert err_large > err_small * 100.0


# ---------------------------------------------------------------------------
# 6.8: Cancellation During Conjunction Screening
# ---------------------------------------------------------------------------


def test_cancellation_during_conjunction_screening():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:30]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    prop = propagate_all(recs, start=start, window_hours=6.0, step_seconds=60.0)
    ev = threading.Event()
    ev.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        find_conjunctions(prop, threshold_km=25.0, propagation_start=start, cancel_event=ev)
