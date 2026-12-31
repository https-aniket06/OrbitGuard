"""
Astrodynamic Avoidance Maneuver Analysis Engine.

Evaluates candidate impulsive maneuvers in the spacecraft's local RTN
(Radial, Transverse/Along-Track, Normal/Cross-Track) orbital frame:
  - Propagates perturbed trajectories using Encke-style differential Cowell RK4
    (two-body + J2) anchored to the SGP4 baseline state at burn epoch.
  - Recalculates closest approach, miss distance, risk score, and (when
    validated covariance or opt-in parametric sigma is available) Pc.
  - Screens the post-maneuver trajectory against the rest of the catalog for
    secondary conjunctions.

Distinguishes mathematically evaluated candidate maneuvers from flight-ready
operational instructions (propulsion, mass, attitude, and mission constraints
are not modeled).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import config
from .conjunction import MIN_MEANINGFUL_DISTANCE_KM, RawConjunction, _PHI, _closest_approach
from .models import (
    ManeuverAnalysisRequest,
    ManeuverAnalysisResponse,
    ManeuverCandidate,
    ManeuverSimulationRequest,
    ManeuverSimulationResponse,
    SecondaryConjunction,
)
from .probability import assess_conjunction_probability
from .propagator import PropagatedObject
from .risk_scoring import score_conjunction


def rtn_to_teme_matrix(r_km: np.ndarray, v_kmps: np.ndarray) -> np.ndarray:
    """
    Construct the 3x3 rotation matrix whose columns are the RTN unit vectors
    [R_hat, T_hat, N_hat] expressed in the TEME frame.
    """
    r_norm = float(np.linalg.norm(r_km))
    if r_norm < 1e-9:
        return np.eye(3, dtype=np.float64)
    r_hat = r_km / r_norm

    h_vec = np.cross(r_km, v_kmps)
    h_norm = float(np.linalg.norm(h_vec))
    if h_norm < 1e-9:
        return np.eye(3, dtype=np.float64)
    n_hat = h_vec / h_norm
    t_hat = np.cross(n_hat, r_hat)
    t_hat = t_hat / float(np.linalg.norm(t_hat))

    return np.column_stack([r_hat, t_hat, n_hat])


def _accel_two_body_j2(r_km: np.ndarray) -> np.ndarray:
    """Two-body + J2 zonal harmonic gravitational acceleration in km/s^2."""
    x, y, z = float(r_km[0]), float(r_km[1]), float(r_km[2])
    r2 = x * x + y * y + z * z
    r = np.sqrt(r2)
    if r < 1.0:
        return np.zeros(3, dtype=np.float64)

    mu = config.EARTH_MU_KM3_S2
    re = config.EARTH_RADIUS_KM
    j2 = config.EARTH_J2

    r3 = r2 * r
    a_2b = -mu / r3 * r_km

    z2_r2 = (z * z) / r2
    factor = 1.5 * j2 * mu * (re * re) / (r2 * r3)
    a_j2 = factor * np.array(
        [
            x * (5.0 * z2_r2 - 1.0),
            y * (5.0 * z2_r2 - 1.0),
            z * (5.0 * z2_r2 - 3.0),
        ],
        dtype=np.float64,
    )
    return a_2b + a_j2


def _rk4_step(r: np.ndarray, v: np.ndarray, dt: float) -> Tuple[np.ndarray, np.ndarray]:
    """Single 4th-order Runge-Kutta step for orbital state (r, v)."""
    k1_r = v
    k1_v = _accel_two_body_j2(r)

    k2_r = v + 0.5 * dt * k1_v
    k2_v = _accel_two_body_j2(r + 0.5 * dt * k1_r)

    k3_r = v + 0.5 * dt * k2_v
    k3_v = _accel_two_body_j2(r + 0.5 * dt * k2_r)

    k4_r = v + dt * k3_v
    k4_v = _accel_two_body_j2(r + dt * k3_r)

    r_next = r + (dt / 6.0) * (k1_r + 2.0 * k2_r + 2.0 * k3_r + k4_r)
    v_next = v + (dt / 6.0) * (k1_v + 2.0 * k2_v + 2.0 * k3_v + k4_v)
    return r_next, v_next


def _hermite_states(
    obj: PropagatedObject, i0: np.ndarray, s: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Cubic Hermite position/velocity inside grid intervals [i0, i0 + 1] at
    fractions `s` (0..1), built from the propagated positions and velocities.
    """
    h = (obj.t_offsets[i0 + 1] - obj.t_offsets[i0])[:, None]
    s = s[:, None]
    p0, p1 = obj.positions_km[i0], obj.positions_km[i0 + 1]
    m0, m1 = obj.velocities_kmps[i0] * h, obj.velocities_kmps[i0 + 1] * h
    s2, s3 = s * s, s * s * s
    pos = (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * m0 + (3 * s2 - 2 * s3) * p1 + (s3 - s2) * m1
    vel = (
        (6 * s2 - 6 * s) * p0 + (3 * s2 - 4 * s + 1) * m0 + (6 * s - 6 * s2) * p1 + (3 * s2 - 2 * s) * m1
    ) / h
    return pos, vel


def _refined_closest_approach(a: PropagatedObject, b: PropagatedObject) -> Optional[RawConjunction]:
    """
    Closest approach between two trajectories, refined between grid samples.

    A crossing pair can close at ~15 km/s, so the nearest 60 s sample may be
    hundreds of km from the true minimum. The SGP4 refinement used for screening
    cannot be applied after a burn (the TLE does not know about it), so the
    trajectories are interpolated instead. Use this for BOTH the baseline and the
    post-maneuver distance so that the two are directly comparable.
    """
    coarse = _closest_approach(a, b)
    if coarse is None or len(a.t_offsets) < 2:
        return coarse

    dist = np.linalg.norm(a.positions_km - b.positions_km, axis=1)
    d = np.where(np.isfinite(dist), dist, np.inf)
    padded = np.concatenate(([np.inf], d, [np.inf]))
    is_min = np.isfinite(d) & (d <= padded[:-2]) & (d <= padded[2:])
    # A sample within half a step of the true minimum is at most 12 km/s * dt further
    # away (closing speed <= 24 km/s), so no other local minimum can hold the answer.
    step_s = float(np.max(np.diff(a.t_offsets)))
    is_min &= d <= coarse.miss_distance_km + max(50.0, 12.0 * step_s)

    idx = np.flatnonzero(is_min)
    i0 = np.unique(np.concatenate((idx - 1, idx)))
    i0 = i0[(i0 >= 0) & (i0 < len(d) - 1)]
    i0 = i0[np.isfinite(d[i0]) & np.isfinite(d[i0 + 1])]
    if len(i0) == 0:
        return coarse

    def separation(s: np.ndarray) -> np.ndarray:
        return np.linalg.norm(_hermite_states(a, i0, s)[0] - _hermite_states(b, i0, s)[0], axis=1)

    # Golden-section search on every candidate interval at once.
    lo, hi = np.zeros(len(i0)), np.ones(len(i0))
    for _ in range(40):
        c = hi - _PHI * (hi - lo)
        e = lo + _PHI * (hi - lo)
        left = separation(c) < separation(e)
        hi = np.where(left, e, hi)
        lo = np.where(left, lo, c)
    s_best = 0.5 * (lo + hi)
    sep = separation(s_best)
    k = int(np.argmin(sep))
    if float(sep[k]) >= coarse.miss_distance_km:
        return coarse

    pa, va = _hermite_states(a, i0[k : k + 1], s_best[k : k + 1])
    pb, vb = _hermite_states(b, i0[k : k + 1], s_best[k : k + 1])
    t0, t1 = float(a.t_offsets[i0[k]]), float(a.t_offsets[i0[k] + 1])
    return RawConjunction(
        norad_id_a=a.record.norad_id,
        norad_id_b=b.record.norad_id,
        name_a=a.record.name,
        name_b=b.record.name,
        miss_distance_km=float(sep[k]),
        relative_velocity_kmps=float(np.linalg.norm(va[0] - vb[0])),
        t_offset_seconds=t0 + float(s_best[k]) * (t1 - t0),
        tca_refined=True,
        refinement_method="GOLDEN_SECTION_HERMITE",
        position_a_km=pa[0].tolist(),
        velocity_a_kmps=va[0].tolist(),
        position_b_km=pb[0].tolist(),
        velocity_b_kmps=vb[0].tolist(),
    )


def propagate_post_maneuver(
    baseline: PropagatedObject,
    burn_idx: int,
    delta_v_teme_kmps: np.ndarray,
) -> PropagatedObject:
    """
    Propagate an impulsive burn applied at `burn_idx` using Encke differential
    two-body + J2 RK4 integration anchored to the SGP4 baseline trajectory.
    """
    n = len(baseline.t_offsets)
    pos_out = baseline.positions_km.copy()
    vel_out = baseline.velocities_kmps.copy()

    r_ref = baseline.positions_km[burn_idx].copy()
    v_ref = baseline.velocities_kmps[burn_idx].copy()
    if np.any(np.isnan(r_ref)) or np.any(np.isnan(v_ref)):
        return baseline

    r_pert = r_ref.copy()
    v_pert = v_ref + delta_v_teme_kmps
    vel_out[burn_idx] = v_pert

    max_substep = 15.0  # seconds for RK4 accuracy in LEO
    for i in range(burn_idx + 1, n):
        dt_total = float(baseline.t_offsets[i] - baseline.t_offsets[i - 1])
        if dt_total <= 0:
            continue
        n_sub = max(1, int(np.ceil(dt_total / max_substep)))
        h = dt_total / n_sub
        for _ in range(n_sub):
            r_ref, v_ref = _rk4_step(r_ref, v_ref, h)
            r_pert, v_pert = _rk4_step(r_pert, v_pert, h)

        if not np.any(np.isnan(pos_out[i])):
            pos_out[i] = pos_out[i] + (r_pert - r_ref)
            vel_out[i] = vel_out[i] + (v_pert - v_ref)

    return PropagatedObject(
        record=baseline.record,
        t_offsets=baseline.t_offsets,
        positions_km=pos_out,
        velocities_kmps=vel_out,
    )


def propagate_post_maneuver_finite(
    baseline: PropagatedObject,
    burn_idx: int,
    rtn_dir: np.ndarray,
    delta_v_mps: float,
    spacecraft_mass_kg: float,
    thruster_isp_s: float,
    thrust_n: float,
) -> Tuple[PropagatedObject, float]:
    """
    Propagate a finite-duration burn starting at `burn_idx` using Encke
    differential two-body + J2 RK4 with continuous thrust acceleration
    a_thrust(t) = (F / m(t)) * u_teme(r, v).

    Returns (PropagatedObject, burn_duration_seconds).
    """
    g0 = 9.80665
    ve_mps = thruster_isp_s * g0
    m0 = spacecraft_mass_kg
    mdot = thrust_n / ve_mps  # kg/s
    prop_needed = m0 * (1.0 - float(np.exp(-delta_v_mps / ve_mps)))
    burn_dur_s = prop_needed / mdot if mdot > 0 else 0.0

    n = len(baseline.t_offsets)
    pos_out = baseline.positions_km.copy()
    vel_out = baseline.velocities_kmps.copy()

    r_ref = baseline.positions_km[burn_idx].copy()
    v_ref = baseline.velocities_kmps[burn_idx].copy()
    if np.any(np.isnan(r_ref)) or np.any(np.isnan(v_ref)):
        return baseline, burn_dur_s

    r_pert = r_ref.copy()
    v_pert = v_ref.copy()
    t_burn_start = float(baseline.t_offsets[burn_idx])
    t_burn_end = t_burn_start + burn_dur_s
    max_substep = 10.0

    for i in range(burn_idx + 1, n):
        t0 = float(baseline.t_offsets[i - 1])
        t1 = float(baseline.t_offsets[i])
        dt_total = t1 - t0
        if dt_total <= 0:
            continue
        n_sub = max(1, int(np.ceil(dt_total / max_substep)))
        h = dt_total / n_sub
        t_cur = t0
        for _ in range(n_sub):
            r_ref, v_ref = _rk4_step(r_ref, v_ref, h)
            r_pert, v_pert = _rk4_step(r_pert, v_pert, h)

            # Apply finite thrust over overlap with [t_burn_start, t_burn_end]
            ov_start = max(t_cur, t_burn_start)
            ov_end = min(t_cur + h, t_burn_end)
            if ov_end > ov_start:
                dt_burn = ov_end - ov_start
                t_mid = 0.5 * (ov_start + ov_end) - t_burn_start
                m_cur = max(1e-3, m0 - mdot * t_mid)
                a_mag_kmps2 = (thrust_n / m_cur) / 1000.0
                rot = rtn_to_teme_matrix(r_pert, v_pert)
                u_teme = rot @ rtn_dir
                v_pert = v_pert + u_teme * (a_mag_kmps2 * dt_burn)

            t_cur += h

        if not np.any(np.isnan(pos_out[i])):
            pos_out[i] = pos_out[i] + (r_pert - r_ref)
            vel_out[i] = vel_out[i] + (v_pert - v_ref)

    return (
        PropagatedObject(
            record=baseline.record,
            t_offsets=baseline.t_offsets,
            positions_km=pos_out,
            velocities_kmps=vel_out,
        ),
        round(burn_dur_s, 2),
    )


def _screen_secondary_conjunctions(
    maneuvered_obj: PropagatedObject,
    threat_norad_id: str,
    catalog: Dict[str, PropagatedObject],
    baseline_docked_ids: set[str],
    threshold_km: float,
    propagation_start: datetime,
) -> List[SecondaryConjunction]:
    """Screen the post-maneuver trajectory against all other catalog objects."""
    secondaries: List[SecondaryConjunction] = []
    for norad_id, other in catalog.items():
        if norad_id in (maneuvered_obj.record.norad_id, threat_norad_id):
            continue
        if norad_id in baseline_docked_ids:
            continue
        ca = _refined_closest_approach(maneuvered_obj, other)
        # Docked objects were excluded above, so a very small distance here is a real threat.
        if ca is not None and ca.miss_distance_km <= threshold_km:
            tca_iso = (propagation_start + timedelta(seconds=ca.t_offset_seconds)).isoformat()
            secondaries.append(
                SecondaryConjunction(
                    object_name=other.record.name,
                    norad_id=other.record.norad_id,
                    miss_distance_km=round(ca.miss_distance_km, 3),
                    relative_velocity_kmps=round(ca.relative_velocity_kmps, 3),
                    closest_approach_iso=tca_iso,
                    time_to_closest_approach_hours=round(ca.t_offset_seconds / 3600.0, 2),
                )
            )
    secondaries.sort(key=lambda s: s.miss_distance_km)
    return secondaries


def _evaluate_single_burn(
    maneuvered_base: PropagatedObject,
    threat_obj: PropagatedObject,
    burn_idx: int,
    rtn_dir: np.ndarray,
    delta_v_mps: float,
    threshold_km: float,
    propagation_start: datetime,
    allow_assumed_sigma: bool,
    assumed_sigma_km: Optional[float],
    hard_body_radius_m: Optional[float],
    spacecraft_mass_kg: Optional[float] = None,
    thruster_isp_s: Optional[float] = None,
    thrust_n: Optional[float] = None,
) -> Tuple[PropagatedObject, float, float, float, Optional[float], Optional[float], str]:
    """Apply a candidate burn (finite if mass+Isp+thrust provided, else impulsive) and return metrics."""
    if spacecraft_mass_kg and thruster_isp_s and thrust_n:
        post_obj, burn_dur_s = propagate_post_maneuver_finite(
            baseline=maneuvered_base,
            burn_idx=burn_idx,
            rtn_dir=rtn_dir,
            delta_v_mps=delta_v_mps,
            spacecraft_mass_kg=spacecraft_mass_kg,
            thruster_isp_s=thruster_isp_s,
            thrust_n=thrust_n,
        )
        burn_model = "FINITE_BURN_RK4"
    else:
        r_burn = maneuvered_base.positions_km[burn_idx]
        v_burn = maneuvered_base.velocities_kmps[burn_idx]
        rot = rtn_to_teme_matrix(r_burn, v_burn)
        dv_teme_kmps = rot @ (rtn_dir * (delta_v_mps / 1000.0))
        post_obj = propagate_post_maneuver(maneuvered_base, burn_idx, dv_teme_kmps)
        burn_dur_s = None
        burn_model = "IMPULSIVE"

    post_slice = PropagatedObject(
        record=post_obj.record,
        t_offsets=post_obj.t_offsets[burn_idx:],
        positions_km=post_obj.positions_km[burn_idx:],
        velocities_kmps=post_obj.velocities_kmps[burn_idx:],
    )
    threat_slice = PropagatedObject(
        record=threat_obj.record,
        t_offsets=threat_obj.t_offsets[burn_idx:],
        positions_km=threat_obj.positions_km[burn_idx:],
        velocities_kmps=threat_obj.velocities_kmps[burn_idx:],
    )
    ca = _refined_closest_approach(post_slice, threat_slice)
    if ca is None:
        return post_obj, 0.0, 0.0, 100.0, None, burn_dur_s, burn_model

    scored = score_conjunction(ca, threshold_km=threshold_km, propagation_start=propagation_start)
    pc_val: Optional[float] = None
    if allow_assumed_sigma and assumed_sigma_km is not None:
        prob = assess_conjunction_probability(
            r_a_km=np.asarray(ca.position_a_km),
            v_a_kmps=np.asarray(ca.velocity_a_kmps),
            r_b_km=np.asarray(ca.position_b_km),
            v_b_kmps=np.asarray(ca.velocity_b_kmps),
            hard_body_radius_m=hard_body_radius_m,
            allow_assumed_sigma=True,
            assumed_sigma_km=assumed_sigma_km,
        )
        pc_val = prob.collision_probability

    return post_obj, scored.miss_distance_km, ca.t_offset_seconds, scored.risk_score, pc_val, burn_dur_s, burn_model


def analyze_avoidance_maneuvers(
    req: ManeuverAnalysisRequest,
    propagated: Dict[str, PropagatedObject],
    propagation_start: datetime,
    mode: str,
    data_source: str,
) -> ManeuverAnalysisResponse:
    """
    Analyze feasible candidate avoidance maneuvers for a flagged conjunction pair.
    """
    if req.norad_id_a not in propagated or req.norad_id_b not in propagated:
        raise ValueError("One or both NORAD IDs not found in the propagated catalog.")

    if req.maneuver_object.upper() == "B":
        maneuver_obj = propagated[req.norad_id_b]
        threat_obj = propagated[req.norad_id_a]
    else:
        maneuver_obj = propagated[req.norad_id_a]
        threat_obj = propagated[req.norad_id_b]

    baseline_ca = _refined_closest_approach(maneuver_obj, threat_obj)
    if baseline_ca is None:
        raise ValueError("Could not determine baseline closest approach for the selected pair.")

    baseline_scored = score_conjunction(
        baseline_ca, threshold_km=req.threshold_km, propagation_start=propagation_start
    )
    baseline_pc: Optional[float] = None
    if req.allow_assumed_sigma and req.assumed_sigma_km is not None:
        prob = assess_conjunction_probability(
            r_a_km=np.asarray(baseline_ca.position_a_km),
            v_a_kmps=np.asarray(baseline_ca.velocity_a_kmps),
            r_b_km=np.asarray(baseline_ca.position_b_km),
            v_b_kmps=np.asarray(baseline_ca.velocity_b_kmps),
            hard_body_radius_m=req.hard_body_radius_m,
            allow_assumed_sigma=True,
            assumed_sigma_km=req.assumed_sigma_km,
        )
        baseline_pc = prob.collision_probability

    # Identify objects already docked (< MIN_MEANINGFUL_DISTANCE_KM) so they are
    # not falsely reported as new secondary conjunctions.
    baseline_docked_ids: set[str] = set()
    for nid, other in propagated.items():
        if nid in (maneuver_obj.record.norad_id, threat_obj.record.norad_id):
            continue
        ca_other = _closest_approach(maneuver_obj, other)
        if ca_other is not None and ca_other.miss_distance_km < MIN_MEANINGFUL_DISTANCE_KM:
            baseline_docked_ids.add(nid)

    tca_offset_s = baseline_ca.t_offset_seconds
    notes: List[str] = [
        "All candidates are mathematically evaluated only and do NOT represent flight-ready operational instructions.",
        "Spacecraft-specific propulsion, fuel budget, mass, attitude, and mission constraints are not modeled.",
    ]

    if tca_offset_s <= 120.0:
        notes.append(
            "Baseline TCA is less than 2 minutes from assessment start; insufficient lead time for impulsive maneuver evaluation."
        )
        return ManeuverAnalysisResponse(
            analysis_id=str(uuid.uuid4()),
            run_id=req.run_id,
            analyzed_at_iso=datetime.now(timezone.utc).isoformat(),
            maneuvering_object_name=maneuver_obj.record.name,
            maneuvering_norad_id=maneuver_obj.record.norad_id,
            threat_object_name=threat_obj.record.name,
            threat_norad_id=threat_obj.record.norad_id,
            baseline_miss_distance_km=baseline_scored.miss_distance_km,
            baseline_tca_iso=baseline_scored.closest_approach_iso,
            baseline_risk_score=baseline_scored.risk_score,
            baseline_pc=baseline_pc,
            mode=mode,
            data_source=data_source,
            candidates=[],
            notes=notes,
        )

    target_miss_km = req.target_miss_distance_km or max(
        req.threshold_km, baseline_scored.miss_distance_km + 5.0
    )

    # Candidate directions in RTN frame
    # Along-track burns benefit from longer lead times; radial/cross-track from shorter (~1 orbit or 50% remaining).
    lead_along_s = min(0.75 * tca_offset_s, 12.0 * 3600.0)
    lead_short_s = min(0.50 * tca_offset_s, 1.5 * 3600.0)

    specs = [
        ("Along-Track Prograde", "+T (Along-Track Prograde)", np.array([0.0, 1.0, 0.0]), lead_along_s),
        ("Along-Track Retrograde", "-T (Along-Track Retrograde)", np.array([0.0, -1.0, 0.0]), lead_along_s),
        ("Radial Outward", "+R (Radial Outward)", np.array([1.0, 0.0, 0.0]), lead_short_s),
        ("Radial Inward", "-R (Radial Inward)", np.array([-1.0, 0.0, 0.0]), lead_short_s),
        ("Cross-Track Normal", "+N (Orbit Normal)", np.array([0.0, 0.0, 1.0]), lead_short_s),
        ("Cross-Track Anti-Normal", "-N (Orbit Anti-Normal)", np.array([0.0, 0.0, -1.0]), lead_short_s),
    ]

    dv_levels_mps = [0.1, 0.25, 0.5, 1.0, 2.0, 5.0]
    constraints = req.constraints
    has_constraints = constraints is not None and any(
        [
            constraints.spacecraft_mass_kg is not None,
            constraints.available_propellant_kg is not None,
            constraints.thruster_isp_s is not None,
            constraints.max_delta_v_mps is not None,
            constraints.min_lead_time_hours is not None,
            constraints.max_lead_time_hours is not None,
            bool(constraints.burn_exclusion_windows),
        ]
    )
    if constraints and constraints.max_delta_v_mps is not None:
        capped = [dv for dv in dv_levels_mps if dv <= constraints.max_delta_v_mps]
        if not capped:
            capped = [float(constraints.max_delta_v_mps)]
        dv_levels_mps = capped

    candidates: List[ManeuverCandidate] = []

    for m_type, rec_dir, rtn_vec, desired_lead_s in specs:
        burn_offset_s = max(0.0, tca_offset_s - desired_lead_s)
        burn_idx = int(np.argmin(np.abs(maneuver_obj.t_offsets - burn_offset_s)))
        actual_burn_offset_s = float(maneuver_obj.t_offsets[burn_idx])
        if actual_burn_offset_s >= tca_offset_s:
            burn_idx = max(0, burn_idx - 1)
            actual_burn_offset_s = float(maneuver_obj.t_offsets[burn_idx])

        actual_lead_h = round((tca_offset_s - actual_burn_offset_s) / 3600.0, 2)
        exec_iso = (propagation_start + timedelta(seconds=actual_burn_offset_s)).isoformat()

        # Find smallest Delta-V in dv_levels_mps that reaches target_miss_km,
        # or pick the one giving maximum miss distance if none reaches target.
        chosen = None
        best_fallback = None
        for dv in dv_levels_mps:
            post_obj, pred_miss, _, post_risk, post_pc, burn_dur_s, burn_model = _evaluate_single_burn(
                maneuvered_base=maneuver_obj,
                threat_obj=threat_obj,
                burn_idx=burn_idx,
                rtn_dir=rtn_vec,
                delta_v_mps=dv,
                threshold_km=req.threshold_km,
                propagation_start=propagation_start,
                allow_assumed_sigma=req.allow_assumed_sigma,
                assumed_sigma_km=req.assumed_sigma_km,
                hard_body_radius_m=req.hard_body_radius_m,
                spacecraft_mass_kg=constraints.spacecraft_mass_kg if constraints else None,
                thruster_isp_s=constraints.thruster_isp_s if constraints else None,
                thrust_n=constraints.thrust_n if constraints else None,
            )
            entry = (dv, post_obj, pred_miss, post_risk, post_pc, burn_dur_s, burn_model)
            if best_fallback is None or pred_miss > best_fallback[2]:
                best_fallback = entry
            if pred_miss >= target_miss_km:
                chosen = entry
                break

        dv_mps, post_obj, pred_miss, post_risk, post_pc, burn_dur_s, burn_model = (
            chosen if chosen is not None else best_fallback
        )

        secondaries = _screen_secondary_conjunctions(
            maneuvered_obj=post_obj,
            threat_norad_id=threat_obj.record.norad_id,
            catalog=propagated,
            baseline_docked_ids=baseline_docked_ids,
            threshold_km=req.threshold_km,
            propagation_start=propagation_start,
        )

        miss_change = round(pred_miss - baseline_scored.miss_distance_km, 3)
        risk_red = round(baseline_scored.risk_score - post_risk, 1)

        if miss_change <= 0:
            feasibility = "INEFFECTIVE_DIRECTION"
        elif secondaries:
            feasibility = "CANDIDATE_WITH_SECONDARY_CONJUNCTION"
        elif pred_miss < target_miss_km:
            feasibility = "PARTIAL_MITIGATION_ONLY"
        else:
            feasibility = "MATHEMATICALLY_EVALUATED_ONLY"

        # Evaluate optional spacecraft propulsion & operational constraints
        est_prop_kg: Optional[float] = None
        violations: List[str] = []
        if has_constraints and constraints is not None:
            if constraints.spacecraft_mass_kg is not None and constraints.thruster_isp_s is not None:
                g0 = 9.80665
                est_prop_kg = round(
                    constraints.spacecraft_mass_kg
                    * (1.0 - float(np.exp(-dv_mps / (constraints.thruster_isp_s * g0)))),
                    4,
                )
                if (
                    constraints.available_propellant_kg is not None
                    and est_prop_kg > constraints.available_propellant_kg
                ):
                    violations.append(
                        f"Estimated propellant {est_prop_kg} kg exceeds available {constraints.available_propellant_kg} kg."
                    )
            if constraints.max_delta_v_mps is not None and dv_mps > constraints.max_delta_v_mps:
                violations.append(
                    f"Required Delta-V {dv_mps} m/s exceeds max allowable {constraints.max_delta_v_mps} m/s."
                )
            if constraints.min_lead_time_hours is not None and actual_lead_h < constraints.min_lead_time_hours:
                violations.append(
                    f"Lead time {actual_lead_h} h is below minimum {constraints.min_lead_time_hours} h."
                )
            if constraints.max_lead_time_hours is not None and actual_lead_h > constraints.max_lead_time_hours:
                violations.append(
                    f"Lead time {actual_lead_h} h exceeds maximum {constraints.max_lead_time_hours} h."
                )
            if constraints.burn_duration_limit_s is not None and burn_dur_s is not None and burn_dur_s > constraints.burn_duration_limit_s:
                violations.append(
                    f"Finite burn duration {burn_dur_s} s exceeds limit {constraints.burn_duration_limit_s} s."
                )
            exec_dt = datetime.fromisoformat(exec_iso)
            for win in constraints.burn_exclusion_windows:
                if len(win) == 2:
                    try:
                        w_start = datetime.fromisoformat(win[0])
                        w_end = datetime.fromisoformat(win[1])
                        if w_start <= exec_dt <= w_end:
                            violations.append(f"Execution time falls inside burn-exclusion window {win[0]}..{win[1]}.")
                    except ValueError:
                        pass

            op_feasibility = (
                "INFEASIBLE_UNDER_CONSTRAINTS" if violations else "CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY"
            )
            if violations:
                feasibility = "INFEASIBLE_UNDER_CONSTRAINTS"
        else:
            op_feasibility = "UNCONSTRAINED_MATHEMATICAL_ONLY"

        limitations = [
            "Attitude slewing, thruster duty cycle, and ground-commanding latency are not modeled.",
            "Secondary object is assumed non-maneuvering.",
            "Encke J2 differential propagation assumes negligible differential atmospheric drag over the burn-to-TCA interval.",
        ]
        if not has_constraints:
            limitations.insert(0, "No spacecraft propulsion/mass constraints supplied; unconstrained mathematical evaluation only.")
        if baseline_pc is None:
            limitations.append("Post-maneuver Pc is unavailable because validated covariance was not supplied.")

        candidates.append(
            ManeuverCandidate(
                candidate_id=str(uuid.uuid4())[:8],
                maneuver_type=m_type,
                recommended_direction=rec_dir,
                rtn_unit_vector=[float(x) for x in rtn_vec],
                execution_time_iso=exec_iso,
                lead_time_hours=actual_lead_h,
                delta_v_mps=dv_mps,
                burn_duration_seconds=burn_dur_s,
                burn_model=burn_model,
                estimated_propellant_kg=est_prop_kg,
                original_miss_distance_km=baseline_scored.miss_distance_km,
                predicted_miss_distance_km=round(pred_miss, 3),
                miss_distance_change_km=miss_change,
                original_pc=baseline_pc,
                post_maneuver_pc=post_pc,
                original_risk_score=baseline_scored.risk_score,
                post_maneuver_risk_score=post_risk,
                risk_reduction=risk_red,
                secondary_conjunctions=secondaries,
                feasibility_status=feasibility,
                operational_feasibility=op_feasibility,
                constraint_violations=violations,
                calculation_method="Encke differential Cowell RK4 (two-body + J2) anchored to SGP4 baseline state at burn epoch",
                supporting_assumptions=[
                    f"Impulsive burn of {dv_mps} m/s along {rec_dir} at {actual_lead_h} h before TCA.",
                    f"Target miss distance >= {round(target_miss_km, 2)} km.",
                    "WGS-84 / EGM-96 Earth gravity (mu = 398600.4418 km^3/s^2, J2 = 1.0826e-3).",
                ],
                limitations=limitations,
            )
        )

    # Sort effective candidates first: highest miss improvement / lowest delta-v, penalizing secondary conjunctions
    candidates.sort(
        key=lambda c: (
            c.miss_distance_change_km <= 0,
            len(c.secondary_conjunctions) > 0,
            c.delta_v_mps,
            -c.miss_distance_change_km,
        )
    )

    return ManeuverAnalysisResponse(
        analysis_id=str(uuid.uuid4()),
        run_id=req.run_id,
        analyzed_at_iso=datetime.now(timezone.utc).isoformat(),
        maneuvering_object_name=maneuver_obj.record.name,
        maneuvering_norad_id=maneuver_obj.record.norad_id,
        threat_object_name=threat_obj.record.name,
        threat_norad_id=threat_obj.record.norad_id,
        baseline_miss_distance_km=baseline_scored.miss_distance_km,
        baseline_tca_iso=baseline_scored.closest_approach_iso,
        baseline_risk_score=baseline_scored.risk_score,
        baseline_pc=baseline_pc,
        mode=mode,
        data_source=data_source,
        candidates=candidates,
        notes=notes,
    )


def simulate_maneuver_trajectory(
    req: ManeuverSimulationRequest,
    propagated: Dict[str, PropagatedObject],
    propagation_start: datetime,
) -> ManeuverSimulationResponse:
    """
    Propagate and return real baseline (SGP4) vs. post-maneuver (Encke J2 RK4)
    trajectories and separation curves for interactive simulation.
    """
    if req.norad_id_a not in propagated or req.norad_id_b not in propagated:
        raise ValueError("One or both NORAD IDs not found in the propagated catalog.")

    if req.maneuver_object.upper() == "B":
        maneuver_obj = propagated[req.norad_id_b]
        threat_obj = propagated[req.norad_id_a]
    else:
        maneuver_obj = propagated[req.norad_id_a]
        threat_obj = propagated[req.norad_id_b]

    baseline_ca = _refined_closest_approach(maneuver_obj, threat_obj)
    if baseline_ca is None:
        raise ValueError("Could not determine baseline closest approach.")

    tca_offset_s = baseline_ca.t_offset_seconds
    clamped_to_start = req.lead_time_hours * 3600.0 > tca_offset_s
    burn_offset_s = max(0.0, tca_offset_s - req.lead_time_hours * 3600.0)
    burn_idx = int(np.argmin(np.abs(maneuver_obj.t_offsets - burn_offset_s)))
    actual_burn_s = float(maneuver_obj.t_offsets[burn_idx])

    rtn_vec = np.asarray(req.rtn_unit_vector, dtype=np.float64)
    norm_rtn = float(np.linalg.norm(rtn_vec))
    if norm_rtn < 1e-9:
        raise ValueError("rtn_unit_vector must be non-zero.")
    rtn_vec = rtn_vec / norm_rtn

    c = req.constraints
    post_obj, pred_miss, post_tca_s, _, post_pc, burn_dur_s, burn_model = _evaluate_single_burn(
        maneuvered_base=maneuver_obj,
        threat_obj=threat_obj,
        burn_idx=burn_idx,
        rtn_dir=rtn_vec,
        delta_v_mps=req.delta_v_mps,
        threshold_km=req.threshold_km,
        propagation_start=propagation_start,
        allow_assumed_sigma=req.allow_assumed_sigma,
        assumed_sigma_km=req.assumed_sigma_km,
        hard_body_radius_m=req.hard_body_radius_m,
        spacecraft_mass_kg=c.spacecraft_mass_kg if c else None,
        thruster_isp_s=c.thruster_isp_s if c else None,
        thrust_n=c.thrust_n if c else None,
    )

    est_prop_kg: Optional[float] = None
    if c and c.spacecraft_mass_kg and c.thruster_isp_s:
        est_prop_kg = round(
            c.spacecraft_mass_kg * (1.0 - float(np.exp(-req.delta_v_mps / (c.thruster_isp_s * 9.80665)))),
            4,
        )

    baseline_pc: Optional[float] = None
    if req.allow_assumed_sigma and req.assumed_sigma_km is not None:
        prob = assess_conjunction_probability(
            r_a_km=np.asarray(baseline_ca.position_a_km),
            v_a_kmps=np.asarray(baseline_ca.velocity_a_kmps),
            r_b_km=np.asarray(baseline_ca.position_b_km),
            v_b_kmps=np.asarray(baseline_ca.velocity_b_kmps),
            hard_body_radius_m=req.hard_body_radius_m,
            allow_assumed_sigma=True,
            assumed_sigma_km=req.assumed_sigma_km,
        )
        baseline_pc = prob.collision_probability

    # Extract window from burn_idx to min(len-1, tca_idx + 120 steps) and downsample to <= 160 points
    end_s = max(tca_offset_s, post_tca_s) + 2.0 * 3600.0
    end_idx = int(np.searchsorted(maneuver_obj.t_offsets, end_s, side="right"))
    end_idx = min(len(maneuver_obj.t_offsets), max(burn_idx + 2, end_idx))
    indices = np.linspace(burn_idx, end_idx - 1, num=min(160, end_idx - burn_idx), dtype=int)
    indices = np.unique(indices)

    t_hours = [round(float(maneuver_obj.t_offsets[i] / 3600.0), 4) for i in indices]
    ts_iso = [(propagation_start + timedelta(seconds=float(maneuver_obj.t_offsets[i]))).isoformat() for i in indices]
    base_pos = [[round(float(x), 3) for x in maneuver_obj.positions_km[i]] for i in indices]
    post_pos = [[round(float(x), 3) for x in post_obj.positions_km[i]] for i in indices]
    thr_pos = [[round(float(x), 3) for x in threat_obj.positions_km[i]] for i in indices]
    base_sep = [round(float(np.linalg.norm(maneuver_obj.positions_km[i] - threat_obj.positions_km[i])), 3) for i in indices]
    post_sep = [round(float(np.linalg.norm(post_obj.positions_km[i] - threat_obj.positions_km[i])), 3) for i in indices]

    orig_miss_r = round(baseline_ca.miss_distance_km, 3)
    pred_miss_r = round(pred_miss, 3)
    if pred_miss_r > orig_miss_r + 1e-3:
        det_outcome = "DETERMINISTIC_SEPARATION_INCREASED (Not a probabilistic success guarantee)"
    elif pred_miss_r < orig_miss_r - 1e-3:
        det_outcome = "DETERMINISTIC_SEPARATION_WORSENED (Maneuver reduced miss distance)"
    else:
        det_outcome = "DETERMINISTIC_SEPARATION_NEGLIGIBLE_CHANGE"

    sim_limitations = [
        "Deterministic trajectory simulation only; Pc is UNAVAILABLE unless validated covariance or opt-in parametric sigma is supplied.",
        "Differential atmospheric drag, attitude slewing, and secondary object maneuvering are not modeled.",
    ]
    if clamped_to_start:
        sim_limitations.append(
            f"Requested lead time ({req.lead_time_hours} h) exceeded time-to-TCA ({tca_offset_s/3600.0:.2f} h); burn epoch was clamped to assessment start (T+0.0 h)."
        )

    return ManeuverSimulationResponse(
        maneuvering_object_name=maneuver_obj.record.name,
        maneuvering_norad_id=maneuver_obj.record.norad_id,
        threat_object_name=threat_obj.record.name,
        threat_norad_id=threat_obj.record.norad_id,
        delta_v_mps=req.delta_v_mps,
        burn_model=burn_model,
        burn_duration_seconds=burn_dur_s,
        estimated_propellant_kg=est_prop_kg,
        execution_time_iso=(propagation_start + timedelta(seconds=actual_burn_s)).isoformat(),
        execution_offset_hours=round(actual_burn_s / 3600.0, 3),
        original_miss_distance_km=orig_miss_r,
        predicted_miss_distance_km=pred_miss_r,
        original_tca_iso=(propagation_start + timedelta(seconds=tca_offset_s)).isoformat(),
        post_tca_iso=(propagation_start + timedelta(seconds=post_tca_s)).isoformat(),
        original_pc=baseline_pc,
        post_maneuver_pc=post_pc,
        deterministic_outcome=det_outcome,
        t_offsets_hours=t_hours,
        timestamps_iso=ts_iso,
        baseline_positions_km=base_pos,
        post_maneuver_positions_km=post_pos,
        threat_positions_km=thr_pos,
        baseline_separations_km=base_sep,
        post_separations_km=post_sep,
        propagation_model="SGP4 baseline + Encke differential Cowell RK4 (two-body + J2)",
        limitations=sim_limitations,
    )
