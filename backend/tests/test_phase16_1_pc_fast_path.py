"""
Phase 16.1 Targeted Sharp-Peak & Anisotropic Collision Probability Verification.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.integrate import dblquad

from app import probability


def _independent_dblquad_pc(r_rel: np.ndarray, v_rel: np.ndarray, cov: np.ndarray, hbr: float) -> float:
    """Independent 2D adaptive quadrature in rotated B-plane principal coordinates."""
    v_hat = v_rel / np.linalg.norm(v_rel)
    ref = r_rel if np.linalg.norm(np.cross(v_hat, r_rel)) > 1e-8 else np.array([0.0, 0.0, 1.0])
    u = np.cross(v_hat, ref)
    u /= np.linalg.norm(u)
    w = np.cross(v_hat, u)
    w /= np.linalg.norm(w)
    proj = np.vstack([u, w])
    mu = proj @ r_rel
    c2 = 0.5 * (proj @ cov @ proj.T + (proj @ cov @ proj.T).T)
    eigvals, eigvecs = np.linalg.eigh(c2)
    sx, sy = math.sqrt(eigvals[0]), math.sqrt(eigvals[1])
    xm, ym = eigvecs.T @ mu

    x_lo = max(-hbr, xm - 12.0 * sx)
    x_hi = min(hbr, xm + 12.0 * sx)
    if x_hi <= x_lo:
        return 0.0
    norm = 2.0 * math.pi * sx * sy

    def y_lo(xv: float) -> float:
        lim = math.sqrt(max(0.0, hbr * hbr - xv * xv))
        return max(-lim, ym - 12.0 * sy)

    def y_hi(xv: float) -> float:
        lim = math.sqrt(max(0.0, hbr * hbr - xv * xv))
        return max(y_lo(xv), min(lim, ym + 12.0 * sy))

    val, _ = dblquad(
        lambda yv, xv: math.exp(-0.5 * (((xv - xm) / sx) ** 2 + ((yv - ym) / sy) ** 2)) / norm,
        x_lo,
        x_hi,
        y_lo,
        y_hi,
        epsabs=1e-13,
        epsrel=1e-10,
    )
    return max(0.0, min(1.0, float(val)))


@pytest.mark.parametrize(
    "name,r_rel,cov_3x3,hbr",
    [
        ("1_isotropic_tiny_sigma", np.zeros(3), np.diag([1e-12, 1e-12, 1e-12]), 0.02),
        ("2_anisotropic_sx_lt_sy", np.array([0.005, 0.0, 0.0]), np.diag([1e-10, 1.0, 0.1]), 0.02),
        ("3_anisotropic_sy_lt_sx", np.array([0.0, 0.005, 0.0]), np.diag([1.0, 1e-10, 0.1]), 0.02),
        (
            "4_rotated_anisotropic",
            np.array([0.01, 0.01, 0.0]),
            (
                np.array([[math.cos(0.7), -math.sin(0.7), 0.0], [math.sin(0.7), math.cos(0.7), 0.0], [0.0, 0.0, 1.0]])
                @ np.diag([1e-8, 0.04, 0.01])
                @ np.array([[math.cos(0.7), -math.sin(0.7), 0.0], [math.sin(0.7), math.cos(0.7), 0.0], [0.0, 0.0, 1.0]]).T
            ),
            0.02,
        ),
        ("5_zero_miss_aniso", np.zeros(3), np.diag([1e-8, 0.04, 0.01]), 0.02),
        ("6_boundary_miss_sharp", np.array([0.02, 0.0, 0.0]), np.diag([1e-8, 1e-8, 1e-8]), 0.02),
        ("7_hbr_smaller_than_both_sigmas", np.array([0.05, 0.03, 0.0]), np.diag([0.04, 0.09, 0.05]), 0.02),
        ("8_hbr_much_larger_than_both_sigmas", np.array([0.001, 0.001, 0.0]), np.diag([1e-10, 1e-10, 1e-10]), 0.05),
        ("9a_regime_boundary_below_20", np.array([0.015, 0.0, 0.0]), np.diag([0.00105**2, 0.00105**2, 0.01]), 0.02),
        ("9b_regime_boundary_above_20", np.array([0.015, 0.0, 0.0]), np.diag([0.00095**2, 0.00095**2, 0.01]), 0.02),
        ("10_extreme_conditioning_1e12", np.array([0.005, 0.005, 0.0]), np.diag([1.0, 1e-12, 0.5]), 0.02),
        ("11_hbr_gt_sx_lt_sy_no_false_1", np.zeros(3), np.diag([0.0005**2, 0.01**2, 0.01**2]), 0.02),
    ],
)
def test_sharp_peak_and_anisotropic_pc_cases(name: str, r_rel: np.ndarray, cov_3x3: np.ndarray, hbr: float):
    v_rel = np.array([0.0, 10.0, 0.0])
    pc_og, _, err = probability.compute_b_plane_pc(r_rel, v_rel, cov_3x3, hbr)
    assert err is None, f"{name} returned error: {err}"
    assert pc_og is not None and 0.0 <= pc_og <= 1.0

    pc_ref = _independent_dblquad_pc(r_rel, v_rel, cov_3x3, hbr)
    assert pc_og == pytest.approx(pc_ref, abs=1e-7, rel=1e-4), f"{name}: OG={pc_og:.8e} vs ref={pc_ref:.8e}"
