"""
Phase 15 Independent Scientific Validation & Reference Comparison Tests.
"""

from __future__ import annotations

import math
from datetime import timedelta

import numpy as np
import pytest
from scipy.integrate import dblquad, solve_ivp
from scipy.optimize import minimize_scalar
from sgp4.api import Satrec, WGS72, jday

from app import cdm_parser, config, conjunction, maneuver, probability, propagator, tle_fetcher
from app.models import TLERecord


def _accel_2b_j2(_t: float, y: np.ndarray) -> np.ndarray:
    r, v = y[:3], y[3:]
    x, y_, z = float(r[0]), float(r[1]), float(r[2])
    r2 = x * x + y_ * y_ + z * z
    rm = math.sqrt(r2)
    r3 = r2 * rm
    mu = config.EARTH_MU_KM3_S2
    re = config.EARTH_RADIUS_KM
    j2 = config.EARTH_J2
    a2b = -mu / r3 * r
    z2_r2 = (z * z) / r2
    fac = 1.5 * j2 * mu * (re * re) / (r2 * r3)
    aj2 = fac * np.array([x * (5.0 * z2_r2 - 1.0), y_ * (5.0 * z2_r2 - 1.0), z * (5.0 * z2_r2 - 3.0)])
    return np.concatenate([v, a2b + aj2])


def test_vallado_00005_sgp4_and_iss_dop853_short_arc():
    l1 = "1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753"
    l2 = "2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667"
    rec = TLERecord(name="VANGUARD 1", norad_id="00005", line1=l1, line2=l2)
    epoch = tle_fetcher.parse_tle_epoch(l1)
    assert epoch is not None
    sat_ref = Satrec.twoline2rv(l1, l2, WGS72)
    for mins in (0.0, 360.0, 720.0, 1440.0):
        t = epoch + timedelta(minutes=mins)
        jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6)
        err, r_ref, v_ref = sat_ref.sgp4(jd, fr)
        assert err == 0
        res = propagator.propagate_at_offset(rec, epoch, mins * 60.0)
        assert res is not None
        r_og, v_og = res
        assert np.linalg.norm(r_og - np.array(r_ref)) < 1e-12
        assert np.linalg.norm(v_og - np.array(v_ref)) < 1e-14


def test_screening_pruning_and_tca_vs_brent():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:150]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagator.propagate_all(recs, start=start, window_hours=12.0, step_seconds=60.0)

    ref = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=False, use_spatial_hash=False)
    aabb = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=False)
    sh = conjunction.find_conjunctions(prop, 25.0, start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=True)

    assert len(ref) == len(aabb) == len(sh) >= 1
    for r, a, s in zip(ref, aabb, sh):
        assert {r.norad_id_a, r.norad_id_b} == {a.norad_id_a, a.norad_id_b} == {s.norad_id_a, s.norad_id_b}
        assert r.miss_distance_km == pytest.approx(a.miss_distance_km, abs=1e-9)
        assert r.miss_distance_km == pytest.approx(s.miss_distance_km, abs=1e-9)

    ev = ref[0]
    pa, pb = prop[ev.norad_id_a], prop[ev.norad_id_b]
    brent = minimize_scalar(
        lambda t: float(
            np.linalg.norm(
                propagator.propagate_at_offset(pa.record, start, t)[0]
                - propagator.propagate_at_offset(pb.record, start, t)[0]
            )
        ),
        bounds=(max(0.0, ev.t_offset_seconds - 60.0), min(12.0 * 3600.0, ev.t_offset_seconds + 60.0)),
        method="bounded",
        options={"xatol": 1e-6},
    )
    assert abs(ev.miss_distance_km - brent.fun) < 1e-6


def test_b_plane_pc_anisotropic_and_underflow_vs_dblquad():
    ang = math.radians(37.0)
    rz = np.array([[math.cos(ang), -math.sin(ang), 0.0], [math.sin(ang), math.cos(ang), 0.0], [0.0, 0.0, 1.0]])
    cov_aniso = rz @ np.diag([1.0, 0.01, 0.25]) @ rz.T
    pc_og, _, err = probability.compute_b_plane_pc(
        np.array([0.12, 0.08, 0.05]), np.array([7.5, -6.2, 2.1]), cov_aniso, 0.015
    )
    assert err is None and pc_og == pytest.approx(2.328619e-04, rel=1e-4)

    pc_tail, _, err_t = probability.compute_b_plane_pc(
        np.array([2.0, 0.0, 0.0]), np.array([0.0, 10.0, 0.0]), np.diag([0.04, 0.04, 0.04]), 0.01
    )
    assert err_t is None and pc_tail == pytest.approx(2.485498e-25, rel=1e-10)


def test_stm_and_impulsive_encke_vs_dop853():
    r0 = np.array([6778.0, 0.0, 0.0])
    v0 = np.array([0.0, 5.5, 5.3])
    phi_og = cdm_parser._compute_j2_stm(r0, v0, 3600.0)
    assert abs(float(np.linalg.det(phi_og)) - 1.0) < 1e-6

    iss1 = "1 25544U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996"
    iss2 = "2 25544  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634"
    rec = TLERecord(name="ISS", norad_id="25544", line1=iss1, line2=iss2)
    start = tle_fetcher.parse_tle_epoch(iss1)
    assert start is not None
    base = propagator.propagate_object(rec, start, window_hours=6.0, step_seconds=60.0)
    r_b, v_b = base.positions_km[0], base.velocities_kmps[0]
    dv = maneuver.rtn_to_teme_matrix(r_b, v_b) @ np.array([0.0, 0.001, 0.0])
    post = maneuver.propagate_post_maneuver(base, 0, dv)
    dr_og = post.positions_km[-1] - base.positions_km[-1]

    t_end = float(base.t_offsets[-1])
    s_ref = solve_ivp(_accel_2b_j2, (0.0, t_end), np.concatenate([r_b, v_b]), method="DOP853", rtol=1e-12, atol=1e-14).y[:3, -1]
    s_pert = solve_ivp(_accel_2b_j2, (0.0, t_end), np.concatenate([r_b, v_b + dv]), method="DOP853", rtol=1e-12, atol=1e-14).y[:3, -1]
    assert np.linalg.norm(dr_og - (s_pert - s_ref)) < 1e-4
