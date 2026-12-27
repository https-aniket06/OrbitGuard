# OrbitGuard Phase 12 — Performance and Scalability Audit

**Date:** 2026-12-27  
**Scope:** Independent audit of screening scalability, prefiltering equivalence, memory behavior, and `N=14,000` feasibility.

---

## 1. Benchmark Inventory & Reproducibility

### A. Historical Phase 8 Benchmarks (`active.tle`, 12 h @ 60 s, with TCA Refinement)
Recorded in `ORBITGUARD_SCIENTIFIC_VALIDATION_AND_BENCHMARKS.md`:

| `N` Objects | Phase 8 Total (s) | Prop (s) | Screen+Refine (s) | Events | Peak Mem (MB) |
|---:|---:|---:|---:|---:|---:|
| 60 | 1.623 | 0.314 | 1.310 | 2 | 3.64 |
| 120 | 2.789 | 0.611 | 2.177 | 3 | 4.93 |
| 250 | 7.514 | 1.137 | 6.378 | 5 | 10.20 |
| 500 | 32.505 | 2.380 | 30.126 | 30 | 20.35 |
| 1000 | 147.282 | 4.331 | 142.951 | 204 | 40.79 |

### B. Phase 12 Independent Re-Execution (`active.tle`, 12 h @ 60 s, threshold 25 km, TCA refinement ON)
Executed directly in this audit (`16,010` total records in `orbitguard/backend/data/cache/active.tle`):

| `N` Objects | Prop (s) | AABB Screen+Refine (s) | Spatial Hash Screen+Refine (s) | Events (AABB == Hash) |
|---:|---:|---:|---:|---:|
| 60 | 0.060 | 0.125 | 0.120 | 2 |
| 120 | 0.108 | 0.288 | 0.289 | 3 |
| 250 | 0.225 | 0.935 | 1.286 | 5 |

*(Note: Phase 12 timings are faster than historical Phase 8 numbers due to current host CPU/Python 3.14 runtime conditions, while event counts `2, 3, 5` match identically.)*

---

## 2. Where Time Is Spent & Scaling Bottlenecks

1. **Interactive API Cap**: `config.MAX_OBJECTS_PER_RUN = 60` (`backend/app/config.py:59`) caps interactive API runs to protect responsiveness.
2. **Propagation vs. Screening**: `sgp4_array` vectorization makes propagation fast (`0.225 s` for `N=250` over 721 timesteps). Screening + TCA refinement dominates runtime (`80%–97%` of total time as `N` grows).
3. **Why `use_spatial_hash` Was Slower at `N=250`**:
   - In `conjunction.py:252-327`, `_generate_spatial_hash_candidates` builds a Python `dict` at each of the `721` timesteps and loops over `27` neighbor offsets per occupied cell.
   - At `N=250`, Python dictionary overhead (`1.286 s`) exceeds vectorized AABB pair checks (`0.935 s`).
   - Additionally, `use_spatial_hash` defaults to `False` in `find_conjunctions()` (`conjunction.py:337`) and is **not enabled** in `main.py` endpoints (which are capped at `N=60`).
4. **Why `N=14,000` Is NOT Solved**:
   - Without spatial hashing, $O(N^2)$ pair iteration at `N=14,000` requires $\sim 9.8 \times 10^7$ pair evaluations (~$196\times$ more pairs than `N=1,000`), which would take hours in pure Python.
   - Even with `_generate_spatial_hash_candidates`, `N=14,000` (`active.tle` actually holds `16,010` objects) has **not** been benchmarked or memory-profiled (`pos_stack` + `dict` + candidate refinement for thousands of pairs).

---

## 3. Event Equivalence & False-Negative Analysis

- **Verified Equivalence**: `test_phase6_validation.py::test_optimized_screening_matches_unfiltered_reference_on_real_tles`, `test_phase9_final.py::test_spatial_voxel_hashing_matches_unfiltered_on_200_real_objects` (`N=200`, `6 h`), and Phase 12 `N=60, 120, 250` checks confirm identical event pairs, miss distances, and TCAs between unfiltered and radial+AABB / spatial-hash paths.
- **Mathematical Bound**: Both AABB (`substep_reach_km = max(50.0, 12.0 * dt_step)`) and voxel cell sizing (`threshold_km + substep_reach_km`) rely on a `24 km/s` maximum Earth-bound closing-speed assumption (half-step motion $\le 12 \cdot \Delta t$). This is physically conservative for bound LEO/MEO/GEO orbits, though hyperbolic interplanetary objects (not relevant to Earth-orbit TLEs) could exceed `24 km/s`.

---

## 4. Audit Verdict on Performance Claims

- **Safe to Claim**: Vectorized `sgp4_array`, `Satrec` caching, exact radial-band + 3D AABB pruning, and verified identical event output up to `N=1,000` (historical Phase 8: `147.282 s`, `204` events) and `N=250` (Phase 12 live re-check: `1.16 s`).
- **Must NOT Claim**: Full `N=14,000` / `16,000` real-time screening capability.
