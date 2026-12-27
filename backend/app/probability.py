"""
Scientific 2D Encounter-Plane (B-plane) Collision Probability Engine.

Implements the standard Foster (1992) / Alfano (2005) 2D encounter-plane
Gaussian integral over a circular combined hard-body disk when validated
3x3 position covariance matrices are supplied.

Strict scientific integrity policy:
- Never fabricates covariance matrices when TLE-only data is used.
- Never silently substitutes an assumed sigma for missing covariance.
- Only computes Pc when either (a) validated 3x3 covariances are provided, or
  (b) the caller explicitly opts into parametric sensitivity analysis with
  `allow_assumed_sigma=True` and an explicit `assumed_sigma_km`.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np

from . import config
from .models import CovarianceInput, ProbabilityAssessment


# Precompute 2D Gauss-Legendre quadrature nodes/weights for [0, 1] x [0, 2*pi]
_N_RADIAL = 32
_N_ANGULAR = 64
_GL_R_NODES, _GL_R_WEIGHTS = np.polynomial.legendre.leggauss(_N_RADIAL)
_GL_T_NODES, _GL_T_WEIGHTS = np.polynomial.legendre.leggauss(_N_ANGULAR)

# Map [-1, 1] -> [0, 1] for radial and [0, 2*pi] for angular
_R_UNIT = 0.5 * (_GL_R_NODES + 1.0)
_R_WEIGHT = 0.5 * _GL_R_WEIGHTS
_THETA = np.pi * (_GL_T_NODES + 1.0)
_THETA_WEIGHT = np.pi * _GL_T_WEIGHTS


def validate_covariance_matrix(matrix: List[List[float]]) -> Tuple[bool, Optional[np.ndarray], Optional[str]]:
    """
    Validate that `matrix` is a 3x3 finite, symmetric, positive-definite
    covariance matrix in km^2.
    """
    try:
        arr = np.asarray(matrix, dtype=np.float64)
    except (TypeError, ValueError):
        return False, None, "Covariance matrix contains non-numeric values."

    if arr.shape != (3, 3):
        return False, None, f"Covariance matrix must be 3x3, got {arr.shape}."

    if not np.all(np.isfinite(arr)):
        return False, None, "Covariance matrix contains NaN or infinite values."

    if not np.allclose(arr, arr.T, rtol=1e-6, atol=1e-9):
        return False, None, "Covariance matrix is not symmetric."

    # Symmetrize within numerical tolerance before eigendecomposition
    arr = 0.5 * (arr + arr.T)
    eigvals = np.linalg.eigvalsh(arr)
    if np.any(eigvals <= 0.0):
        return False, None, f"Covariance matrix is not positive-definite (min eigenvalue {eigvals.min():.3e})."

    return True, arr, None


def compute_b_plane_pc(
    r_rel_km: np.ndarray,
    v_rel_kmps: np.ndarray,
    cov_combined_km2: np.ndarray,
    hard_body_radius_km: float,
) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    """
    Project the 3D relative state and combined 3x3 position covariance onto the
    2D encounter plane (B-plane) perpendicular to v_rel, and integrate the 2D
    Gaussian PDF over the hard-body disk of radius `hard_body_radius_km`.

    Returns (pc, b_plane_miss_km, error_reason).
    """
    v_norm = float(np.linalg.norm(v_rel_kmps))
    if v_norm < 1e-6:
        return None, None, "Relative velocity is near zero (< 1e-6 km/s); encounter-plane projection is singular."

    if hard_body_radius_km <= 0.0:
        return None, None, "Combined hard-body radius must be positive."

    v_hat = v_rel_kmps / v_norm

    # Pick a reference vector not parallel to v_hat
    candidates = [r_rel_km, np.array([0.0, 0.0, 1.0]), np.array([1.0, 0.0, 0.0])]
    u_vec = None
    for ref in candidates:
        cross = np.cross(v_hat, ref)
        c_norm = float(np.linalg.norm(cross))
        if c_norm > 1e-8:
            u_vec = cross / c_norm
            break
    if u_vec is None:
        return None, None, "Failed to construct orthonormal B-plane basis."

    w_vec = np.cross(v_hat, u_vec)
    w_vec = w_vec / float(np.linalg.norm(w_vec))

    proj = np.vstack([u_vec, w_vec])  # (2, 3)
    mu_2d = proj @ r_rel_km  # (2,)
    b_miss_km = float(np.linalg.norm(mu_2d))

    cov_2d = proj @ cov_combined_km2 @ proj.T  # (2, 2)
    cov_2d = 0.5 * (cov_2d + cov_2d.T)

    eigvals, eigvecs = np.linalg.eigh(cov_2d)
    if np.any(eigvals <= 0.0):
        return None, b_miss_km, "Projected 2D B-plane covariance is not positive-definite."

    sigma_x = float(np.sqrt(eigvals[0]))
    sigma_y = float(np.sqrt(eigvals[1]))
    mu_rot = eigvecs.T @ mu_2d
    xm, ym = float(mu_rot[0]), float(mu_rot[1])

    # Sharp-peak regime (R >> sigma): fixed [0, R] quadrature can under-sample the Gaussian peak.
    if hard_body_radius_km / min(sigma_x, sigma_y) > 10.0:
        if b_miss_km + 12.0 * max(sigma_x, sigma_y) <= hard_body_radius_km:
            return 1.0, b_miss_km, None
        from scipy.integrate import dblquad

        x_lo = max(-hard_body_radius_km, xm - 10.0 * sigma_x)
        x_hi = min(hard_body_radius_km, xm + 10.0 * sigma_x)
        if x_hi <= x_lo:
            return 0.0, b_miss_km, None
        norm_const = 2.0 * np.pi * sigma_x * sigma_y

        def _y_lo(x_val: float) -> float:
            lim = float(np.sqrt(max(0.0, hard_body_radius_km**2 - x_val**2)))
            return max(-lim, ym - 10.0 * sigma_y)

        def _y_hi(x_val: float) -> float:
            lim = float(np.sqrt(max(0.0, hard_body_radius_km**2 - x_val**2)))
            return max(_y_lo(x_val), min(lim, ym + 10.0 * sigma_y))

        integral, _ = dblquad(
            lambda y_val, x_val: float(
                np.exp(-0.5 * (((x_val - xm) / sigma_x) ** 2 + ((y_val - ym) / sigma_y) ** 2))
            )
            / norm_const,
            x_lo,
            x_hi,
            _y_lo,
            _y_hi,
            epsabs=1e-13,
            epsrel=1e-10,
        )
        return max(0.0, min(1.0, float(integral))), b_miss_km, None

    # Gauss-Legendre polar quadrature over r in [0, R], theta in [0, 2*pi]
    r_grid = _R_UNIT[:, None] * hard_body_radius_km  # (Nr, 1)
    cos_t = np.cos(_THETA)[None, :]  # (1, Nt)
    sin_t = np.sin(_THETA)[None, :]  # (1, Nt)

    x = r_grid * cos_t
    y = r_grid * sin_t

    exponent = -0.5 * (((x - xm) / sigma_x) ** 2 + ((y - ym) / sigma_y) ** 2)
    integrand = np.exp(exponent) * r_grid  # Jacobian r

    radial_int = np.sum(integrand * _THETA_WEIGHT[None, :], axis=1)
    integral = float(np.sum(radial_int * (_R_WEIGHT * hard_body_radius_km)))
    pc = integral / (2.0 * np.pi * sigma_x * sigma_y)
    pc = max(0.0, min(1.0, pc))

    return pc, b_miss_km, None


def resolve_combined_hard_body_radius(
    radius_a_m: Optional[float] = None,
    radius_b_m: Optional[float] = None,
    hard_body_radius_m: Optional[float] = None,
    hard_body_radius_source: Optional[str] = None,
    allow_assumed_hbr: bool = False,
    hbr_convention: str = "SUM_OF_RADII",
) -> Tuple[Optional[float], str, bool, Optional[str]]:
    """
    Resolve combined hard-body radius (meters) with strict provenance.

    Returns (combined_hbr_m, source_description, is_assumed, convention).
    Never invents spacecraft dimensions when unavailable unless `allow_assumed_hbr=True`.
    """
    conv = (hbr_convention or "SUM_OF_RADII").upper()
    if radius_a_m is not None and radius_b_m is not None and radius_a_m > 0 and radius_b_m > 0:
        if conv == "RSS":
            combined = float(np.sqrt(radius_a_m ** 2 + radius_b_m ** 2))
            conv_label = "RSS (sqrt(R_A^2 + R_B^2))"
        else:
            combined = float(radius_a_m + radius_b_m)
            conv_label = "SUM_OF_RADII (R_A + R_B)"
        return (
            round(combined, 3),
            hard_body_radius_source or f"SUPPLIED_OBJECT_RADII ({radius_a_m}m, {radius_b_m}m)",
            False,
            conv_label,
        )

    if hard_body_radius_m is not None and hard_body_radius_m > 0:
        return (
            round(float(hard_body_radius_m), 3),
            hard_body_radius_source or "USER_SUPPLIED_COMBINED_HBR",
            False,
            "DIRECT_COMBINED_HBR",
        )

    if allow_assumed_hbr:
        return (
            config.DEFAULT_HARD_BODY_RADIUS_M,
            f"ASSUMED_DEFAULT_{config.DEFAULT_HARD_BODY_RADIUS_M:.0f}M (5m + 5m reference; actual spacecraft dimensions unavailable in TLE)",
            True,
            "SUM_OF_RADII (Assumed Reference)",
        )

    return (
        None,
        "UNAVAILABLE (TLEs do not contain spacecraft dimensions)",
        False,
        None,
    )


def assess_conjunction_probability(
    r_a_km: np.ndarray,
    v_a_kmps: np.ndarray,
    r_b_km: np.ndarray,
    v_b_kmps: np.ndarray,
    covariance_a: Optional[CovarianceInput] = None,
    covariance_b: Optional[CovarianceInput] = None,
    hard_body_radius_m: Optional[float] = None,
    hard_body_radius_source: Optional[str] = None,
    radius_a_m: Optional[float] = None,
    radius_b_m: Optional[float] = None,
    allow_assumed_hbr: bool = False,
    hbr_convention: str = "SUM_OF_RADII",
    allow_assumed_sigma: bool = False,
    assumed_sigma_km: Optional[float] = None,
) -> ProbabilityAssessment:
    """
    Evaluate collision probability Pc for a conjunction, enforcing strict
    disclosures when covariance or hard-body radius is unavailable.
    """
    r_rel = np.asarray(r_a_km, dtype=np.float64) - np.asarray(r_b_km, dtype=np.float64)
    v_rel = np.asarray(v_a_kmps, dtype=np.float64) - np.asarray(v_b_kmps, dtype=np.float64)

    hbr_m, hbr_src, hbr_assumed, hbr_conv = resolve_combined_hard_body_radius(
        radius_a_m=radius_a_m,
        radius_b_m=radius_b_m,
        hard_body_radius_m=hard_body_radius_m,
        hard_body_radius_source=hard_body_radius_source,
        allow_assumed_hbr=allow_assumed_hbr,
        hbr_convention=hbr_convention,
    )

    # Case 1: Both 3x3 covariances supplied -> validate and compute real Pc
    if covariance_a is not None and covariance_b is not None:
        ok_a, mat_a, err_a = validate_covariance_matrix(covariance_a.matrix_km2)
        ok_b, mat_b, err_b = validate_covariance_matrix(covariance_b.matrix_km2)
        if not ok_a or not ok_b:
            reasons = [r for r in (err_a, err_b) if r]
            return ProbabilityAssessment(
                collision_probability=None,
                calculation_method="NOT_COMPUTED (invalid covariance input)",
                uncertainty_status="INCOMPLETE",
                covariance_available=False,
                covariance_source=f"{covariance_a.source} / {covariance_b.source}",
                uncertainty_model="None",
                assumed_sigma_km=None,
                combined_hard_body_radius_m=hbr_m,
                hard_body_radius_source=hbr_src,
                hard_body_radius_is_assumed=hbr_assumed,
                hard_body_radius_convention=hbr_conv,
                confidence_level="UNAVAILABLE — Covariance validation failed",
                confidence_methodology="Covariance matrix must be 3x3, finite, symmetric, and positive-definite.",
                limitations=reasons,
            )

        if hbr_m is None:
            return ProbabilityAssessment(
                collision_probability=None,
                calculation_method="NOT_COMPUTED (combined hard-body radius unavailable)",
                uncertainty_status="INCOMPLETE",
                covariance_available=True,
                covariance_source=f"{covariance_a.source} + {covariance_b.source}",
                uncertainty_model="Validated 3x3 Position Covariance (TEME)",
                assumed_sigma_km=None,
                combined_hard_body_radius_m=None,
                hard_body_radius_source=hbr_src,
                hard_body_radius_is_assumed=False,
                hard_body_radius_convention=None,
                confidence_level="LOW — Missing combined hard-body radius",
                confidence_methodology="Encounter-plane Pc requires either object radii or explicit opt-in to assumed HBR.",
                limitations=[
                    "Combined hard-body radius is unavailable and allow_assumed_hbr is False."
                ],
            )

        cov_comb = mat_a + mat_b
        pc, b_miss, err_pc = compute_b_plane_pc(r_rel, v_rel, cov_comb, hbr_m / 1000.0)
        if err_pc is not None:
            return ProbabilityAssessment(
                collision_probability=None,
                calculation_method="NOT_COMPUTED (B-plane projection error)",
                uncertainty_status="INCOMPLETE",
                covariance_available=True,
                covariance_source=f"{covariance_a.source} + {covariance_b.source}",
                uncertainty_model="Validated 3x3 Position Covariance (TEME)",
                assumed_sigma_km=None,
                combined_hard_body_radius_m=hbr_m,
                hard_body_radius_source=hbr_src,
                hard_body_radius_is_assumed=hbr_assumed,
                hard_body_radius_convention=hbr_conv,
                confidence_level="UNAVAILABLE — Encounter-plane geometry singular",
                confidence_methodology="Requires non-zero relative velocity at TCA.",
                b_plane_miss_distance_km=b_miss,
                limitations=[err_pc],
            )

        return ProbabilityAssessment(
            collision_probability=pc,
            calculation_method="2D Encounter-Plane (B-plane) Gaussian Integral (Foster/Alfano, 32x64 Gauss-Legendre)",
            uncertainty_status="VALIDATED_COVARIANCE",
            covariance_available=True,
            covariance_source=f"{covariance_a.source} + {covariance_b.source}",
            uncertainty_model="Supplied 3x3 Position Covariance (assumed uncorrelated between objects)",
            assumed_sigma_km=None,
            combined_hard_body_radius_m=hbr_m,
            hard_body_radius_source=hbr_src,
            hard_body_radius_is_assumed=hbr_assumed,
            hard_body_radius_convention=hbr_conv,
            confidence_level="MODERATE-HIGH — Derived from supplied 3x3 position covariances",
            confidence_methodology="Qualitative assessment based on presence of validated 3x3 covariance; assumes Gaussian linear encounter.",
            b_plane_miss_distance_km=round(b_miss, 4) if b_miss is not None else None,
            limitations=[
                "Assumes rectilinear relative motion and constant covariance across encounter.",
                "Assumes zero cross-correlation between Object A and Object B state errors.",
            ],
        )

    # Case 2: Explicit opt-in parametric sensitivity mode
    if allow_assumed_sigma and assumed_sigma_km is not None and assumed_sigma_km > 0:
        if hbr_m is None:
            # In explicit parametric mode, fall back to assumed reference HBR and mark it clearly as assumed
            hbr_m, hbr_src, hbr_assumed, hbr_conv = resolve_combined_hard_body_radius(
                allow_assumed_hbr=True, hbr_convention=hbr_convention
            )
        cov_comb = 2.0 * (assumed_sigma_km ** 2) * np.eye(3, dtype=np.float64)
        pc, b_miss, err_pc = compute_b_plane_pc(r_rel, v_rel, cov_comb, hbr_m / 1000.0)
        return ProbabilityAssessment(
            collision_probability=pc,
            calculation_method="2D Encounter-Plane (B-plane) Gaussian Integral (Parametric Isotropic Sensitivity)",
            uncertainty_status="ASSUMED_PARAMETRIC_ONLY",
            covariance_available=False,
            covariance_source=f"USER_ASSUMED_ISOTROPIC_SIGMA ({assumed_sigma_km} km 1-sigma per object)",
            uncertainty_model=f"Isotropic 3D Gaussian (sigma_A = sigma_B = {assumed_sigma_km} km; combined = {np.sqrt(2)*assumed_sigma_km:.3f} km)",
            assumed_sigma_km=assumed_sigma_km,
            combined_hard_body_radius_m=hbr_m,
            hard_body_radius_source=hbr_src,
            hard_body_radius_is_assumed=hbr_assumed,
            hard_body_radius_convention=hbr_conv,
            confidence_level="LOW — Parametric sensitivity only; not derived from tracking covariance",
            confidence_methodology="Explicit user-requested parametric assumption; real TLE orbit errors are anisotropic (largest along-track) and time-dependent.",
            b_plane_miss_distance_km=round(b_miss, 4) if b_miss is not None else None,
            limitations=[
                "WARNING: Assumed isotropic sigma is NOT real orbital covariance.",
                "Real TLE errors are strongly anisotropic (along-track dominant) and grow nonlinearly with TLE age.",
                *( [err_pc] if err_pc else [] ),
            ],
        )

    # Case 3: Default TLE-only mode -> honest disclosure, NO fabricated Pc
    return ProbabilityAssessment(
        collision_probability=None,
        calculation_method="NOT_COMPUTED (requires validated 3x3 position covariance for encounter-plane Pc)",
        uncertainty_status="UNAVAILABLE_COVARIANCE",
        covariance_available=False,
        covariance_source="UNAVAILABLE (TLE-only; CelesTrak GP/TLEs do not publish covariance matrices)",
        uncertainty_model="None (no covariance supplied and assumed sigma not substituted)",
        assumed_sigma_km=None,
        combined_hard_body_radius_m=hbr_m,
        hard_body_radius_source=hbr_src,
        hard_body_radius_is_assumed=hbr_assumed,
        hard_body_radius_convention=hbr_conv,
        confidence_level="LOW — Geometric TLE screening only; Pc cannot be computed without covariance",
        confidence_methodology="Qualitative assessment: deterministic SGP4 closest-approach geometry only without state uncertainty.",
        b_plane_miss_distance_km=None,
        limitations=[
            "CelesTrak TLE/GP records do not include state covariance matrices.",
            "Collision probability (Pc) is intentionally not computed to avoid fabricating uncertainty.",
            "Spacecraft physical dimensions (hard-body radius) are not included in TLE data.",
        ],
    )
