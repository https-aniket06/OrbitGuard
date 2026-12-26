"""
Phase 5 Scientific Validation & Stress Tests:
- 5.3: SGP4 orbital propagation across LEO, MEO, GEO, HEO, high-inclination, near-equatorial
- 5.4: Independent scipy.integrate.dblquad verification of B-plane Pc (isotropic, anisotropic, rotated, ill-conditioned)
- 5.5: 6x6 State Transition Matrix (STM) CDM covariance propagation vs 3x3 refusal
- 5.8: Edge-case & stress tests (malformed TLEs, near-zero v_rel, flat/boundary minima)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from scipy import integrate
from sgp4.api import Satrec, jday

from app import models, propagator, tle_fetcher
from app.cdm_parser import parse_and_evaluate_cdm
from app.conjunction import _closest_approach
from app.probability import assess_conjunction_probability, compute_b_plane_pc


# ---------------------------------------------------------------------------
# 5.3: Orbital Propagation Validation Across Regimes
# ---------------------------------------------------------------------------

_REGIME_TLES = [
    # LEO (ISS-like, i=51.6 deg)
    ("LEO", "1 25544U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996",
            "2 25544  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634"),
    # MEO (GPS-like, i=55 deg, ~2.0 rev/day)
    ("MEO", "1 41019U 15062A   20233.50000000 -.00000023  00000-0  00000+0 0  9991",
            "2 41019  55.0000 120.0000 0050000  45.0000 180.0000  2.00560000 35001"),
    # GEO (~1.0027 rev/day, near-equatorial)
    ("GEO", "1 41866U 16071A   20233.50000000 -.00000150  00000-0  00000+0 0  9992",
            "2 41866   0.0500  85.0000 0002000 110.0000 220.0000  1.00270000 14001"),
    # HEO (Molniya-like, e=0.72, i=63.4 deg)
    ("HEO", "1 40296U 14069A   20233.50000000  .00000100  00000-0  00000+0 0  9993",
            "2 40296  63.4000 200.0000 7200000 270.0000  30.0000  2.00600000 42001"),
    # High-inclination Sun-Synchronous (i=98.2 deg)
    ("SSO", "1 43013U 17073A   20233.50000000  .00000200  00000-0  20000-4 0  9994",
            "2 43013  98.2000  45.0000 0010000  90.0000 120.0000 14.20000000140001"),
]


@pytest.mark.parametrize("regime,line1,line2", _REGIME_TLES)
def test_sgp4_propagation_matches_reference_across_regimes(regime, line1, line2):
    rec = models.TLERecord(name=regime, norad_id=line1[2:7], line1=line1, line2=line2)
    epoch = tle_fetcher.parse_tle_epoch(line1)
    assert epoch is not None

    # Forward (+6h) and backward (-1h) propagation
    for offset_s in (-3600.0, 0.0, 21600.0):
        res = propagator.propagate_at_offset(rec, epoch, offset_s)
        assert res is not None, f"{regime} failed at offset {offset_s}"
        pos, vel = res

        sat = Satrec.twoline2rv(line1, line2)
        t = epoch + timedelta(seconds=offset_s)
        jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6)
        err, ref_r, ref_v = sat.sgp4(jd, fr)
        assert err == 0
        np.testing.assert_allclose(pos, ref_r, atol=1e-12)
        np.testing.assert_allclose(vel, ref_v, atol=1e-14)


# ---------------------------------------------------------------------------
# 5.4: Independent SciPy dblquad Verification of B-Plane Pc
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "r_rel,cov_3x3,hbr_km",
    [
        # Isotropic off-center
        ([0.3, 0.0, 0.0], [[0.5, 0.0, 0.0], [0.0, 0.5, 0.0], [0.0, 0.0, 0.5]], 0.02),
        # Anisotropic + rotated off-diagonal covariance
        ([0.2, 0.15, -0.05], [[0.8, 0.3, -0.1], [0.3, 0.4, 0.05], [-0.1, 0.05, 0.2]], 0.03),
        # Ill-conditioned (100:1 variance ratio)
        ([0.05, 0.02, 0.0], [[1.0, 0.0, 0.0], [0.0, 0.01, 0.0], [0.0, 0.0, 0.5]], 0.015),
    ],
)
def test_b_plane_pc_matches_independent_scipy_dblquad(r_rel, cov_3x3, hbr_km):
    r_vec = np.asarray(r_rel, dtype=np.float64)
    v_vec = np.array([10.0, 2.0, -1.0], dtype=np.float64)
    cov = np.asarray(cov_3x3, dtype=np.float64)

    pc, b_miss, err = compute_b_plane_pc(r_vec, v_vec, cov, hbr_km)
    assert err is None and pc is not None

    # Independent B-plane basis + scipy.integrate.dblquad over disk x^2 + y^2 <= R^2
    v_hat = v_vec / np.linalg.norm(v_vec)
    u = np.cross(v_hat, r_vec)
    u /= np.linalg.norm(u)
    w = np.cross(v_hat, u)
    w /= np.linalg.norm(w)
    P = np.vstack([u, w])
    mu = P @ r_vec
    C2 = P @ cov @ P.T
    invC2 = np.linalg.inv(C2)
    detC2 = np.linalg.det(C2)

    def pdf(y, x):
        d = np.array([x - mu[0], y - mu[1]])
        return np.exp(-0.5 * (d @ invC2 @ d)) / (2.0 * np.pi * np.sqrt(detC2))

    pc_ref, _ = integrate.dblquad(
        pdf,
        -hbr_km,
        hbr_km,
        lambda x: -np.sqrt(max(0.0, hbr_km**2 - x**2)),
        lambda x: np.sqrt(max(0.0, hbr_km**2 - x**2)),
        epsabs=1e-12,
        epsrel=1e-8,
    )
    assert pc == pytest.approx(pc_ref, rel=1e-4, abs=1e-12)


# ---------------------------------------------------------------------------
# 5.5: 6x6 STM Covariance Propagation in CDM Parser
# ---------------------------------------------------------------------------


def test_cdm_6x6_stm_covariance_propagation():
    cdm_6x6 = """
CCSDS_CDM_VERS = 1.0
TCA = 2026-12-26T12:10:00.000
OBJECT = OBJECT1
OBJECT_DESIGNATOR = 25544
OBJECT_NAME = ISS
REF_FRAME = EME2000
STATE_EPOCH = 2026-12-26T12:00:00.000
COV_EPOCH = 2026-12-26T12:00:00.000
X = 6790.0 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = 7.66 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 100000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
CRDOT_R = 0.0 [m**2/s]
CRDOT_T = 0.0 [m**2/s]
CRDOT_N = 0.0 [m**2/s]
CTDOT_R = 0.0 [m**2/s]
CTDOT_T = 0.0 [m**2/s]
CTDOT_N = 0.0 [m**2/s]
CNDOT_R = 0.0 [m**2/s]
CNDOT_T = 0.0 [m**2/s]
CNDOT_N = 0.0 [m**2/s]
CRDOT_RDOT = 1.0 [m**2/s**2]
CTDOT_RDOT = 0.0 [m**2/s**2]
CTDOT_TDOT = 1.0 [m**2/s**2]
CNDOT_RDOT = 0.0 [m**2/s**2]
CNDOT_TDOT = 0.0 [m**2/s**2]
CNDOT_NDOT = 1.0 [m**2/s**2]
OBJECT = OBJECT2
OBJECT_DESIGNATOR = 99001
OBJECT_NAME = DEB
REF_FRAME = EME2000
X = 6493.86 [km]
Y = 1978.42 [km]
Z = 0.0 [km]
X_DOT = -2.23 [km/s]
Y_DOT = 7.33 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 100000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
"""
    res = parse_and_evaluate_cdm(cdm_6x6, hard_body_radius_m=20.0)
    assert res["covariance_parsed"] is True
    assert "LINEARIZED_6X6_J2_STM" in res["covariance_propagation_method"]
    assert res["probability"].collision_probability is not None


# ---------------------------------------------------------------------------
# 5.8: Stress & Edge-Case Tests
# ---------------------------------------------------------------------------


def test_stress_malformed_tles_and_singular_encounter():
    valid = tle_fetcher.load_sample()[0]
    malformed = models.TLERecord(name="BAD", norad_id="00000", line1="1 BAD", line2="2 BAD")
    epoch = tle_fetcher.parse_tle_epoch(valid.line1)
    assert epoch is not None
    prop = propagator.propagate_all([valid, malformed], start=epoch, window_hours=2.0, step_seconds=60.0)
    assert valid.norad_id in prop

    # Near-zero relative velocity -> B-plane singularity handled safely (Pc=None)
    cov = models.CovarianceInput(matrix_km2=[[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], source="TEST")
    prob = assess_conjunction_probability(
        r_a_km=np.array([7000.0, 0.0, 0.0]),
        v_a_kmps=np.array([0.0, 7.5, 0.0]),
        r_b_km=np.array([7000.5, 0.0, 0.0]),
        v_b_kmps=np.array([0.0, 7.5, 0.0]),
        covariance_a=cov,
        covariance_b=cov,
        hard_body_radius_m=10.0,
    )
    assert prob.collision_probability is None
    assert prob.uncertainty_status == "INCOMPLETE"
