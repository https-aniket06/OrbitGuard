# OrbitGuard — Final Scalability Benchmark Report

## 1. Environment & Dataset
- **Environment**: Python `3.14.5` | SciPy `1.18.0` | `sgp4 2.27` | `Windows-11-10.0.26300-SP0`
- **Dataset**: `orbitguard/backend/data/cache/active.tle` (`16,010` real CelesTrak records)
- **Settings**: `step_seconds=60.0`, `threshold_km=25.0`, `refine_tca=True`, `use_spatial_hash=True`

## 2. Wall-Clock Results (1.0h Forecast Window)
| `N` | Valid | Prop (`s`) | Screen+Refine (`s`) | Total (`s`) | RSS (`MB`) | Events |
|---:|---:|---:|---:|---:|---:|---:|
| 60 | 60 | 0.011 | 0.025 | 0.036 | 88.7 | 0 |
| 100 | 100 | 0.010 | 0.032 | 0.041 | 89.0 | 0 |
| 500 | 500 | 0.046 | 0.354 | 0.400 | 114.5 | 2 |
| 1,000 | 1,000 | 0.099 | 0.107 | 0.206 | 117.2 | 24 |
| 2,000 | 2,000 | 0.190 | 0.346 | 0.536 | 122.0 | 141 |
| 5,000 | 5,000 | 0.491 | 4.352 | 4.843 | 141.7 | 3,313 |
| 10,000 | 10,000 | 0.957 | 24.180 | 25.137 | 182.7 | 17,331 |
| 14,000 | 14,000 | 1.326 | 66.234 | 67.561 | 230.0 | 42,331 |
| 16,010 | 16,010 | 1.510 | 98.237 | 99.747 | 255.4 | 60,989 |

## 3. Wall-Clock Results (6.0h Forecast Window)
| `N` | Valid | Prop (`s`) | Screen+Refine (`s`) | Total (`s`) | RSS (`MB`) | Events |
|---:|---:|---:|---:|---:|---:|---:|
| 60 | 60 | 0.054 | 0.117 | 0.170 | 123.8 | 2 |
| 100 | 100 | 0.057 | 0.177 | 0.233 | 123.9 | 2 |
| 500 | 500 | 0.390 | 0.332 | 0.721 | 134.6 | 13 |
| 1,000 | 1,000 | 0.702 | 1.113 | 1.815 | 150.8 | 99 |
| 2,000 | 2,000 | 1.349 | 4.421 | 5.770 | 169.1 | 564 |

## 4. Baseline Comparison (`N=1,000`, `1.0h`)
- Phase 6: `393.936s` → Phase 8/9: `147.282s` → Phase 16: `18.88s` → **Ultimate Finalization: `0.206s`** (`~1,912×` faster than Phase 6).
- `N=16,010` (`1.0h`): `845.328s` (with `tracemalloc`) → **`99.747s`** wall-clock.
