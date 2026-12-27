# OrbitGuard Phase 22 — Scalability Benchmark Report

## 1. Benchmark Configuration
- **Environment**: Python `3.14.5` on `Windows-11-10.0.26300-SP0`
- **Dataset**: `orbitguard/backend/data/cache/active.tle` (`16,010` real CelesTrak TLE records)
- **Screening Parameters**: `step_seconds = 60.0`, `threshold_km = 25.0`, `refine_tca = True`, `use_radial_prefilter = True`, `use_spatial_hash = True`
- **Memory Measurement**: Python `tracemalloc` peak traced memory

## 2. Algorithmic Optimizations Implemented in Phase 22 (`backend/app/conjunction.py`)
1. **cKDTree Candidate Generation (`_generate_spatial_hash_candidates_array`)**: Replaced pure-Python dictionary voxel hashing and Python tuple list comprehensions with `scipy.spatial.cKDTree.query_pairs(r=threshold_km + substep_reach_km, output_type="ndarray")` and packed `np.int64` deduplication, returning an `(M, 2)` NumPy array directly.
2. **Vectorized Radial-Band & 3D AABB Pre-filtering**: Applied `radial_bounds` and `aabb_bounds` vectorized across `cand_arr` before computing 3D trajectory differences.
3. **Vectorized `(B, T)` Linearized Sub-Step Bound**: Computed `min_t d_lin(t)` across all discrete timesteps `T` in batches of `4,096` pairs (`dt_star` clamped to `[-dt_step, dt_step]`), pruning only pairs where `min_t d_lin(t) > threshold_km + max(15.0, 0.5 * 0.015 * dt_step^2)` (`52.0 km` total bound at `dt_step = 60s` for `threshold_km = 25.0 km`).

## 3. Observed Benchmark Results

### 3.1 Forecast Window = 1.0 Hour (`60s` step)
| Catalog Size (`N`) | Valid Objects | Propagation (`s`) | Screen + Refine (`s`) | Total (`s`) | Peak Memory (`MB`) | Flagged Events |
|---:|---:|---:|---:|---:|---:|---:|
| 60 | 60 | 0.051 | 0.248 | 0.300 | 1.56 | 0 |
| 100 | 100 | 0.043 | 0.476 | 0.519 | 0.57 | 0 |
| 500 | 500 | 0.216 | 1.356 | 1.572 | 20.80 | 2 |
| 1,000 | 1,000 | 0.461 | 0.755 | 1.216 | 21.17 | 24 |
| 2,000 | 2,000 | 0.725 | 2.744 | 3.468 | 58.26 | 141 |
| 5,000 | 5,000 | 2.848 | 46.920 | 49.768 | 93.10 | 3,313 |
| 10,000 | 10,000 | 4.501 | 264.279 | 268.780 | 259.31 | 17,331 |
| 14,000 | 14,000 | 5.397 | 507.531 | 512.928 | 496.12 | 42,331 |
| 16,010 | 16,010 | 6.396 | 838.932 | 845.328 | 638.24 | 60,989 |

### 3.2 Forecast Window = 6.0 Hours (`60s` step)
| Catalog Size (`N`) | Valid Objects | Propagation (`s`) | Screen + Refine (`s`) | Total (`s`) | Peak Memory (`MB`) | Flagged Events |
|---:|---:|---:|---:|---:|---:|---:|
| 60 | 60 | 0.292 | 0.561 | 0.853 | 1.36 | 2 |
| 100 | 100 | 0.292 | 1.170 | 1.462 | 2.26 | 2 |
| 500 | 500 | 1.273 | 1.621 | 2.893 | 46.04 | 13 |
| 1,000 | 1,000 | 2.670 | 8.102 | 10.772 | 169.76 | 99 |
| 2,000 | 2,000 | 5.302 | 37.515 | 42.818 | 319.08 | 564 |

## 4. Historical Progression at `N = 1,000` (1.0h)
- **Phase 6**: `393.936s`
- **Phase 8/9**: `147.282s`
- **Phase 16**: `18.88s`
- **Phase 22**: `1.216s` (`~324×` faster than Phase 6)

## 5. Completeness & Remaining Scalability Limits
- Brute-force equivalence verified at `N=200` (`test_spatial_voxel_hashing_matches_unfiltered_on_200_real_objects`) and `N=250` (`test_ckdtree_spatial_screening_matches_bruteforce_at_n250`).
- `N=2,000` (`141` events) and `N=5,000` (`3,313` events) matched pre-linearized-filter event counts exactly.
- `6.0h` windows at `N=5,000..16,010` were not benchmarked in this run; dense mega-constellation shells at `N >= 14,000` remain refinement-bound (`~839s` at `16,010` for `60,989` events) due to per-pair Python Golden-Section SGP4 refinement.
- Interactive synchronous screening remains capped at `N=60` (`MAX_INTERACTIVE_OBJECTS`); larger catalogs use asynchronous background jobs.
