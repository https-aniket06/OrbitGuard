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
from .conjunction import MIN_MEANINGFUL_DISTANCE_KM, _closest_approach
from .models import (
    ManeuverAnalysisRequest,
    ManeuverAnalysisResponse,
    ManeuverCandidate,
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
        ca = _closest_approach(maneuvered_obj, other)
        if ca is not None and MIN_MEANINGFUL_DISTANCE_KM <= ca.miss_distance_km <= threshold_km:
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
) -> Tuple[PropagatedObject, float, float, float, Optional[float]]:
    """Apply a candidate burn and return (post_obj, miss_km, tca_s, risk_score, pc)."""
    r_burn = maneuvered_base.positions_km[burn_idx]
    v_burn = maneuvered_base.velocities_kmps[burn_idx]
    rot = rtn_to_teme_matrix(r_burn, v_burn)
    dv_teme_kmps = rot @ (rtn_dir * (delta_v_mps / 1000.0))

    post_obj = propagate_post_maneuver(maneuvered_base, burn_idx, dv_teme_kmps)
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
    ca = _closest_approach(post_slice, threat_slice)
    if ca is None:
        return post_obj, 0.0, 0.0, 100.0, None

    scored = score_conjunction(ca, threshold_km=threshold_km, propagation_start=propagation_start)
    idx_ca = int(np.argmin(np.abs(post_obj.t_offsets - ca.t_offset_seconds)))
    pc_val: Optional[float] = None
    if allow_assumed_sigma and assumed_sigma_km is not None:
        prob = assess_conjunction_probability(
            r_a_km=post_obj.positions_km[idx_ca],
            v_a_kmps=post_obj.velocities_kmps[idx_ca],
            r_b_km=threat_obj.positions_km[idx_ca],
            v_b_kmps=threat_obj.velocities_kmps[idx_ca],
            hard_body_radius_m=hard_body_radius_m,
            allow_assumed_sigma=True,
            assumed_sigma_km=assumed_sigma_km,
        )
        pc_val = prob.collision_probability

    return post_obj, scored.miss_distance_km, ca.t_offset_seconds, scored.risk_score, pc_val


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

    baseline_ca = _closest_approach(maneuver_obj, threat_obj)
    if baseline_ca is None:
        raise ValueError("Could not determine baseline closest approach for the selected pair.")

    baseline_scored = score_conjunction(
        baseline_ca, threshold_km=req.threshold_km, propagation_start=propagation_start
    )
    tca_idx = int(np.argmin(np.abs(maneuver_obj.t_offsets - baseline_ca.t_offset_seconds)))

    baseline_pc: Optional[float] = None
    if req.allow_assumed_sigma and req.assumed_sigma_km is not None:
        prob = assess_conjunction_probability(
            r_a_km=maneuver_obj.positions_km[tca_idx],
            v_a_kmps=maneuver_obj.velocities_kmps[tca_idx],
            r_b_km=threat_obj.positions_km[tca_idx],
            v_b_kmps=threat_obj.velocities_kmps[tca_idx],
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
            post_obj, pred_miss, _, post_risk, post_pc = _evaluate_single_burn(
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
            )
            entry = (dv, post_obj, pred_miss, post_risk, post_pc)
            if best_fallback is None or pred_miss > best_fallback[2]:
                best_fallback = entry
            if pred_miss >= target_miss_km:
                chosen = entry
                break

        dv_mps, post_obj, pred_miss, post_risk, post_pc = chosen if chosen is not None else best_fallback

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

        limitations = [
            "Spacecraft propulsion, thruster Isp, fuel mass, and attitude slewing constraints are not modeled.",
            "Secondary object is assumed non-maneuvering.",
            "Encke J2 differential propagation assumes negligible differential atmospheric drag over the burn-to-TCA interval.",
        ]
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
