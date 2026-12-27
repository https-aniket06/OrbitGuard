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

import math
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
    if sat_a is not None and sat_b is not None:
        from sgp4.api import jday

        jd0, fr0 = jday(
            start.year,
            start.month,
            start.day,
            start.hour,
            start.minute,
            start.second + start.microsecond / 1e6,
        )

        def eval_dist(t_off: float):
            fr = fr0 + float(t_off) / 86400.0
            ea, ra, va = sat_a.sgp4(jd0, fr)
            if ea != 0:
                return None
            eb, rb, vb = sat_b.sgp4(jd0, fr)
            if eb != 0:
                return None
            dx = ra[0] - rb[0]
            dy = ra[1] - rb[1]
            dz = ra[2] - rb[2]
            return math.sqrt(dx * dx + dy * dy + dz * dz), ra, va, rb, vb
    else:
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
    ra_arr = np.asarray(ra, dtype=np.float64)
    va_arr = np.asarray(va, dtype=np.float64)
    rb_arr = np.asarray(rb, dtype=np.float64)
    vb_arr = np.asarray(vb, dtype=np.float64)
    rel_vel = float(np.linalg.norm(va_arr - vb_arr))
    return best_t, dist, rel_vel, ra_arr, va_arr, rb_arr, vb_arr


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


def _generate_spatial_hash_candidates_array(
    obj_list: List[PropagatedObject],
    threshold_km: float,
    refine_tca: bool,
    cancel_event=None,
) -> np.ndarray:
    """
    Exact padded 3D spatial-temporal candidate generation for large catalogs.

    Uses `scipy.spatial.cKDTree.query_pairs(r=threshold_km + substep_reach_km)`
    at each shared timestep, deduplicated via packed int64 keys. By the triangle
    inequality, any pair whose true (possibly sub-step) miss distance is
    <= `threshold_km` must lie within `r` at the nearest discrete sample,
    guaranteeing zero false negatives under the `substep_reach_km` closing-speed bound.
    """
    from scipy.spatial import cKDTree

    n_objs = len(obj_list)
    if n_objs < 2:
        return np.empty((0, 2), dtype=np.int64)
    t_offsets = obj_list[0].t_offsets
    n_steps = len(t_offsets)
    dt_step = float(np.median(np.diff(t_offsets))) if n_steps > 1 else 60.0
    substep_reach_km = max(50.0, 12.0 * dt_step) if refine_tca else 0.0
    radius_km = max(1.0, float(threshold_km) + substep_reach_km)

    pos_stack = np.stack([o.positions_km for o in obj_list], axis=0)
    chunks: List[np.ndarray] = []

    for t_idx in range(n_steps):
        if cancel_event is not None and (t_idx & 15) == 0 and cancel_event.is_set():
            raise RuntimeError("Screening job cancelled during spatial candidate generation.")
        pts = pos_stack[:, t_idx, :]
        valid_indices = np.flatnonzero(np.all(np.isfinite(pts), axis=1))
        if len(valid_indices) < 2:
            continue

        pairs = cKDTree(pts[valid_indices]).query_pairs(r=radius_km, output_type="ndarray")
        if len(pairs):
            ia = valid_indices[pairs[:, 0]].astype(np.int64)
            ib = valid_indices[pairs[:, 1]].astype(np.int64)
            lo = np.minimum(ia, ib)
            hi = np.maximum(ia, ib)
            chunks.append(lo * n_objs + hi)

    if not chunks:
        return np.empty((0, 2), dtype=np.int64)
    uniq = np.unique(np.concatenate(chunks))
    return np.column_stack((uniq // n_objs, uniq % n_objs))


def _generate_spatial_hash_candidates(
    obj_list: List[PropagatedObject],
    threshold_km: float,
    refine_tca: bool,
    cancel_event=None,
) -> List[Tuple[int, int]]:
    arr = _generate_spatial_hash_candidates_array(
        obj_list, threshold_km=threshold_km, refine_tca=refine_tca, cancel_event=cancel_event
    )
    return [(int(r[0]), int(r[1])) for r in arr]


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
        cand_arr = _generate_spatial_hash_candidates_array(
            obj_list, threshold_km=threshold_km, refine_tca=refine_tca, cancel_event=cancel_event
        )
        # Vectorized radial-band, 3D AABB, and chunked coarse-distance pre-screening
        # to avoid per-pair Python overhead on dense LEO/Starlink shells while
        # preserving exact refinement completeness.
        if len(cand_arr):
            rmin_arr = np.array([radial_bounds[o.record.norad_id][0] for o in obj_list], dtype=np.float64)
            rmax_arr = np.array([radial_bounds[o.record.norad_id][1] for o in obj_list], dtype=np.float64)
            amin_arr = np.stack([aabb_bounds[o.record.norad_id][0] for o in obj_list], axis=0)
            amax_arr = np.stack([aabb_bounds[o.record.norad_id][1] for o in obj_list], axis=0)

            ia_all, ib_all = cand_arr[:, 0], cand_arr[:, 1]
            valid_rb = (~np.isnan(rmin_arr[ia_all])) & (~np.isnan(rmin_arr[ib_all]))
            rb_ok = (rmin_arr[ia_all] - rmax_arr[ib_all] <= threshold_km) & (
                rmin_arr[ib_all] - rmax_arr[ia_all] <= threshold_km
            )
            aabb_ok = np.all(amin_arr[ia_all] - amax_arr[ib_all] <= threshold_km, axis=1) & np.all(
                amin_arr[ib_all] - amax_arr[ia_all] <= threshold_km, axis=1
            )
            cand_arr = cand_arr[valid_rb & rb_ok & aabb_ok]

        if len(cand_arr):
            pos_stack = np.stack([o.positions_km for o in obj_list], axis=0)
            vel_stack = np.stack([o.velocities_kmps for o in obj_list], axis=0)
            t_offsets = obj_list[0].t_offsets
            dt_step = float(np.median(np.diff(t_offsets))) if len(t_offsets) > 1 else 60.0
            kept_chunks: List[np.ndarray] = []
            chunk_size = 4096
            for start_i in range(0, len(cand_arr), chunk_size):
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("Screening job cancelled during conjunction screening.")
                batch = cand_arr[start_i : start_i + chunk_size]
                ia_b, ib_b = batch[:, 0], batch[:, 1]
                diff = pos_stack[ia_b] - pos_stack[ib_b]
                sq_d = np.einsum("ijk,ijk->ij", diff, diff)
                valid_row = ~np.all(np.isnan(sq_d), axis=1)
                if not np.any(valid_row):
                    continue
                batch = batch[valid_row]
                sq_d = sq_d[valid_row]
                ia_b, ib_b = batch[:, 0], batch[:, 1]
                if refine_tca:
                    v_rel = vel_stack[ia_b] - vel_stack[ib_b]
                    r_dot_v = np.einsum("ijk,ijk->ij", diff, v_rel)
                    v2 = np.einsum("ijk,ijk->ij", v_rel, v_rel)
                    dt_star = np.clip(
                        np.where(v2 > 1e-12, -r_dot_v / np.maximum(v2, 1e-12), 0.0),
                        -dt_step,
                        dt_step,
                    )
                    d_lin_sq = np.maximum(sq_d + 2.0 * r_dot_v * dt_star + v2 * (dt_star ** 2), 0.0)
                    min_d_lin = np.sqrt(np.nanmin(d_lin_sq, axis=1))
                    accel_margin_km = max(15.0, 0.5 * 0.015 * (dt_step ** 2))
                    keep_mask = min_d_lin <= (threshold_km + accel_margin_km)
                else:
                    min_dist = np.sqrt(np.nanmin(sq_d, axis=1))
                    keep_mask = min_dist <= threshold_km
                if np.any(keep_mask):
                    kept_chunks.append(batch[keep_mask])
            if kept_chunks:
                kept_arr = np.vstack(kept_chunks)
                pair_iter = ((obj_list[i], obj_list[j]) for i, j in kept_arr.tolist())
            else:
                pair_iter = iter(())
        else:
            pair_iter = iter(())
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
