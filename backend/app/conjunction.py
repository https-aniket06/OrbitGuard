"""
Given propagated trajectories for every tracked object, find every pair
whose closest approach over the forecast window comes within the safety
threshold.

Approach: for each pair of objects, compute the Euclidean distance
between their positions at every shared timestep, find the minimum
(the closest approach), and check it against the threshold. This is an
O(n^2 * n_steps) brute-force scan - perfectly fine for the "stations"
group or a few dozen objects in a hackathon demo. For a full catalog of
thousands of objects you'd want a coarse spatial filter first (e.g. only
compare objects with similar orbital altitude bands), but that's an
optimization for a v2, not a correctness requirement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import config
from .propagator import PropagatedObject, build_satrec, propagate_at_offset


@dataclass
class RawConjunction:
    """Closest-approach result for a single object pair, pre-scoring."""

    norad_id_a: str
    norad_id_b: str
    name_a: str
    name_b: str
    miss_distance_km: float
    relative_velocity_kmps: float
    t_offset_seconds: float  # seconds from propagation start
    tca_refined: bool = False
    refinement_method: str = "DISCRETE_GRID"
    position_a_km: Optional[List[float]] = None
    velocity_a_kmps: Optional[List[float]] = None
    position_b_km: Optional[List[float]] = None
    velocity_b_kmps: Optional[List[float]] = None


_PHI = (np.sqrt(5.0) - 1.0) / 2.0  # Golden ratio conjugate (~0.6180339887)


def _refine_tca_golden_section(
    a: PropagatedObject,
    b: PropagatedObject,
    start: datetime,
    t_low: float,
    t_high: float,
    discrete_miss_km: float,
    iterations: int = 28,
    sat_a=None,
    sat_b=None,
) -> Optional[Tuple[float, float, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """
    Refine TCA and miss distance on [t_low, t_high] using Golden-Section
    minimization over actual SGP4 evaluations.

    Returns (t_best, miss_km, rel_vel_kmps, r_a, v_a, r_b, v_b) or None if
    SGP4 evaluation is unavailable (e.g. synthetic dummy TLEs).
    """
    def eval_dist(t_off: float):
        sa = propagate_at_offset(a.record, start, t_off, satrec=sat_a)
        sb = propagate_at_offset(b.record, start, t_off, satrec=sat_b)
        if sa is None or sb is None:
            return None
        ra, va = sa
        rb, vb = sb
        dist = float(np.linalg.norm(ra - rb))
        return dist, ra, va, rb, vb

    # Quick probe to confirm both TLEs are valid SGP4 records
    mid = 0.5 * (t_low + t_high)
    probe = eval_dist(mid)
    if probe is None:
        return None

    lo = float(t_low)
    hi = float(t_high)
    c = hi - _PHI * (hi - lo)
    d = lo + _PHI * (hi - lo)
    fc = eval_dist(c)
    fd = eval_dist(d)
    if fc is None or fd is None:
        return None

    for _ in range(iterations):
        if fc[0] < fd[0]:
            hi = d
            d = c
            fd = fc
            c = hi - _PHI * (hi - lo)
            fc = eval_dist(c)
            if fc is None:
                return None
        else:
            lo = c
            c = d
            fc = fd
            d = lo + _PHI * (hi - lo)
            fd = eval_dist(d)
            if fd is None:
                return None

    best_t, best_res = (c, fc) if fc[0] < fd[0] else (d, fd)
    dist, ra, va, rb, vb = best_res
    if dist > discrete_miss_km:
        return None
    rel_vel = float(np.linalg.norm(va - vb))
    return best_t, dist, rel_vel, ra, va, rb, vb


def _find_local_minima_indices(distances: np.ndarray) -> List[int]:
    """
    Identify all local-minimum indices (interior and boundaries) in a 1D
    distance array, sorted by ascending distance.
    """
    n = len(distances)
    if n == 0 or np.all(np.isnan(distances)):
        return []
    if n == 1:
        return [0]

    candidates: List[int] = []
    if np.isfinite(distances[0]) and (not np.isfinite(distances[1]) or distances[0] <= distances[1]):
        candidates.append(0)
    for i in range(1, n - 1):
        if not np.isfinite(distances[i]):
            continue
        left_ok = not np.isfinite(distances[i - 1]) or distances[i] <= distances[i - 1]
        right_ok = not np.isfinite(distances[i + 1]) or distances[i] <= distances[i + 1]
        if left_ok and right_ok:
            # Collapse flat plateaus to avoid redundant duplicate brackets
            if not candidates or candidates[-1] != i - 1 or distances[i] < distances[candidates[-1]]:
                candidates.append(i)
    if np.isfinite(distances[n - 1]) and (
        not np.isfinite(distances[n - 2]) or distances[n - 1] <= distances[n - 2]
    ):
        if not candidates or candidates[-1] != n - 2:
            candidates.append(n - 1)

    global_min = int(np.nanargmin(distances))
    if global_min not in candidates:
        candidates.append(global_min)

    candidates.sort(key=lambda idx: float(distances[idx]))
    return candidates


def _closest_approach(
    a: PropagatedObject,
    b: PropagatedObject,
    propagation_start: Optional[datetime] = None,
    refine: bool = True,
    threshold_km: Optional[float] = None,
    sat_a=None,
    sat_b=None,
) -> RawConjunction | None:
    """
    Find the closest approach between two propagated objects, refining all
    plausible local minima on the discrete grid via Golden-Section SGP4.

    When `threshold_km` is provided, SGP4 sub-step refinement is skipped for pairs
    whose coarse-grid minimum exceeds `threshold_km + substep_reach_km` (where
    `substep_reach_km = max(50.0, 25.0 * dt_step)` bounds maximum Earth-orbit
    closing motion between samples).
    """
    if len(a.t_offsets) != len(b.t_offsets):
        return None

    delta_pos = a.positions_km - b.positions_km  # (n, 3)
    sq_distances = np.einsum("ij,ij->i", delta_pos, delta_pos)

    if np.all(np.isnan(sq_distances)):
        return None

    min_idx = int(np.nanargmin(sq_distances))
    miss_distance = float(np.sqrt(sq_distances[min_idx]))
    t_best = float(a.t_offsets[min_idx])

    r_a = a.positions_km[min_idx]
    v_a = a.velocities_kmps[min_idx]
    r_b = b.positions_km[min_idx]
    v_b = b.velocities_kmps[min_idx]
    relative_velocity = float(np.linalg.norm(v_a - v_b))
    tca_refined = False
    method = "DISCRETE_GRID"

    dt_step = float(np.median(np.diff(a.t_offsets))) if len(a.t_offsets) > 1 else 60.0
    # Half-step triangle-inequality bound: max Earth-bound closing speed <= 24 km/s -> 0.5 * 24 * dt = 12 * dt
    substep_reach_km = max(50.0, 12.0 * dt_step)
    needs_refinement = (
        refine
        and propagation_start is not None
        and len(a.t_offsets) >= 2
        and (threshold_km is None or miss_distance <= threshold_km + substep_reach_km)
    )

    if needs_refinement:
        distances = np.sqrt(sq_distances)
        local_indices = _find_local_minima_indices(distances)
        reach_margin_km = max(50.0, 12.0 * dt_step)
        plausible = [
            idx for idx in local_indices if float(distances[idx]) <= miss_distance + reach_margin_km
        ][:12]

        for idx in plausible:
            t_low = float(a.t_offsets[max(0, idx - 1)])
            t_high = float(a.t_offsets[min(len(a.t_offsets) - 1, idx + 1)])
            if t_high <= t_low:
                continue
            refined = _refine_tca_golden_section(
                a, b, propagation_start, t_low, t_high, miss_distance, sat_a=sat_a, sat_b=sat_b
            )
            if refined is not None:
                cand_t, cand_dist, cand_vel, cand_ra, cand_va, cand_rb, cand_vb = refined
                if cand_dist <= miss_distance:
                    t_best = cand_t
                    miss_distance = cand_dist
                    relative_velocity = cand_vel
                    r_a, v_a, r_b, v_b = cand_ra, cand_va, cand_rb, cand_vb
                    tca_refined = True
                    method = "GOLDEN_SECTION_MULTI_MINIMA_SGP4"

    return RawConjunction(
        norad_id_a=a.record.norad_id,
        norad_id_b=b.record.norad_id,
        name_a=a.record.name,
        name_b=b.record.name,
        miss_distance_km=miss_distance,
        relative_velocity_kmps=relative_velocity,
        t_offset_seconds=t_best,
        tca_refined=tca_refined,
        refinement_method=method,
        position_a_km=r_a.tolist(),
        velocity_a_kmps=v_a.tolist(),
        position_b_km=r_b.tolist(),
        velocity_b_kmps=v_b.tolist(),
    )


MIN_MEANINGFUL_DISTANCE_KM = config.MIN_MEANINGFUL_DISTANCE_KM  # below this, treat as "same physical object" not a real conjunction


def _generate_spatial_hash_candidates(
    obj_list: List[PropagatedObject],
    threshold_km: float,
    refine_tca: bool,
    cancel_event=None,
) -> List[Tuple[int, int]]:
    """
    Exact padded 3D spatial-temporal voxel hashing for large catalogs (N >= 150).

    Divides 3D TEME space at each timestep into cubic voxels of side
    `cell_size = threshold_km + substep_reach_km`. By the triangle inequality,
    any pair whose true (possibly sub-step) miss distance is <= `threshold_km`
    must occupy the same or an adjacent (|dx|,|dy|,|dz| <= 1) voxel at the
    nearest discrete sample, guaranteeing zero false negatives under the
    `substep_reach_km` closing-speed bound.
    """
    n_objs = len(obj_list)
    if n_objs < 2:
        return []
    t_offsets = obj_list[0].t_offsets
    n_steps = len(t_offsets)
    dt_step = float(np.median(np.diff(t_offsets))) if n_steps > 1 else 60.0
    substep_reach_km = max(50.0, 12.0 * dt_step) if refine_tca else 0.0
    cell_size = max(1.0, float(threshold_km) + substep_reach_km)

    # Stack valid positions into (N, n_steps, 3)
    pos_stack = np.stack([o.positions_km for o in obj_list], axis=0)
    candidate_pairs: set[Tuple[int, int]] = set()
    neighbor_offsets = [
        (dx, dy, dz)
        for dx in (-1, 0, 1)
        for dy in (-1, 0, 1)
        for dz in (-1, 0, 1)
    ]

    for t_idx in range(n_steps):
        if cancel_event is not None and (t_idx & 31) == 0 and cancel_event.is_set():
            raise RuntimeError("Screening job cancelled during spatial voxel hashing.")
        pts = pos_stack[:, t_idx, :]
        valid_mask = np.all(np.isfinite(pts), axis=1)
        valid_indices = np.flatnonzero(valid_mask)
        if len(valid_indices) < 2:
            continue

        cells = np.floor(pts[valid_indices] / cell_size).astype(np.int64)
        grid: Dict[Tuple[int, int, int], List[int]] = {}
        for pos_i, obj_idx in enumerate(valid_indices):
            key = (int(cells[pos_i, 0]), int(cells[pos_i, 1]), int(cells[pos_i, 2]))
            bucket = grid.get(key)
            if bucket is None:
                grid[key] = [int(obj_idx)]
            else:
                bucket.append(int(obj_idx))

        for (cx, cy, cz), members in grid.items():
            # Pairs within the same cell
            m_len = len(members)
            if m_len > 1:
                for a_pos in range(m_len):
                    ia = members[a_pos]
                    for b_pos in range(a_pos + 1, m_len):
                        ib = members[b_pos]
                        candidate_pairs.add((ia, ib) if ia < ib else (ib, ia))
            # Pairs with neighboring cells (only check half-space or deduplicate via ordered pair)
            for dx, dy, dz in neighbor_offsets:
                if dx == 0 and dy == 0 and dz == 0:
                    continue
                nb = grid.get((cx + dx, cy + dy, cz + dz))
                if not nb:
                    continue
                for ia in members:
                    for ib in nb:
                        if ia < ib:
                            candidate_pairs.add((ia, ib))

    return sorted(candidate_pairs)


def find_conjunctions(
    propagated: Dict[str, PropagatedObject],
    threshold_km: float,
    propagation_start: Optional[datetime] = None,
    refine_tca: bool = True,
    use_radial_prefilter: bool = True,
    cancel_event=None,
    use_spatial_hash: bool = False,
) -> List[RawConjunction]:
    """
    Screen every object pair and return the ones whose closest approach
    is within `threshold_km` and at or above `MIN_MEANINGFUL_DISTANCE_KM`,
    sorted by miss distance (closest first).

    Uses an exact radial-band (perigee/apogee envelope) pre-filter plus 3D
    AABB bounding-box pruning, spatial-temporal voxel hashing for N >= 150,
    and candidate-only SGP4 sub-step refinement.
    """
    obj_list = list(propagated.values())
    radial_bounds: Dict[str, Tuple[float, float]] = {}
    aabb_bounds: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    if use_radial_prefilter:
        for obj in obj_list:
            nid = obj.record.norad_id
            radii = np.linalg.norm(obj.positions_km, axis=1)
            if np.all(np.isnan(radii)):
                radial_bounds[nid] = (np.nan, np.nan)
                aabb_bounds[nid] = (np.full(3, np.nan), np.full(3, np.nan))
            else:
                radial_bounds[nid] = (float(np.nanmin(radii)), float(np.nanmax(radii)))
                aabb_bounds[nid] = (np.nanmin(obj.positions_km, axis=0), np.nanmax(obj.positions_km, axis=0))

    satrec_cache: Dict[tuple, object] = {}
    if refine_tca and propagation_start is not None:
        for obj in obj_list:
            key = (obj.record.norad_id, obj.record.line1, obj.record.line2)
            if key not in satrec_cache:
                try:
                    satrec_cache[key] = build_satrec(obj.record)
                except Exception:
                    satrec_cache[key] = None

    if use_radial_prefilter and use_spatial_hash and len(obj_list) >= 150:
        pair_iter = (
            (obj_list[i], obj_list[j])
            for i, j in _generate_spatial_hash_candidates(
                obj_list, threshold_km=threshold_km, refine_tca=refine_tca, cancel_event=cancel_event
            )
        )
    else:
        pair_iter = combinations(obj_list, 2)

    flagged: List[RawConjunction] = []

    for pair_idx, (obj_a, obj_b) in enumerate(pair_iter):
        if cancel_event is not None and (pair_idx & 255) == 0 and cancel_event.is_set():
            raise RuntimeError("Screening job cancelled during conjunction screening.")

        # Skip self-pairs from duplicate NORAD IDs, if any slipped through.
        if obj_a.record.norad_id == obj_b.record.norad_id:
            continue

        if use_radial_prefilter:
            rmin_a, rmax_a = radial_bounds[obj_a.record.norad_id]
            rmin_b, rmax_b = radial_bounds[obj_b.record.norad_id]
            if np.isnan(rmin_a) or np.isnan(rmin_b):
                continue
            if (rmin_a - rmax_b > threshold_km) or (rmin_b - rmax_a > threshold_km):
                continue
            amin, amax = aabb_bounds[obj_a.record.norad_id]
            bmin, bmax = aabb_bounds[obj_b.record.norad_id]
            if np.any(amin - bmax > threshold_km) or np.any(bmin - amax > threshold_km):
                continue

        sat_a = satrec_cache.get((obj_a.record.norad_id, obj_a.record.line1, obj_a.record.line2))
        sat_b = satrec_cache.get((obj_b.record.norad_id, obj_b.record.line1, obj_b.record.line2))

        result = _closest_approach(
            obj_a,
            obj_b,
            propagation_start=propagation_start,
            refine=refine_tca,
            threshold_km=threshold_km,
            sat_a=sat_a,
            sat_b=sat_b,
        )
        if (
            result is not None
            and MIN_MEANINGFUL_DISTANCE_KM <= result.miss_distance_km <= threshold_km
        ):
            flagged.append(result)

    flagged.sort(key=lambda c: c.miss_distance_km)
    return flagged
