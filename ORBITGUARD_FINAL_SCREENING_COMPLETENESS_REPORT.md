# OrbitGuard — Final Screening Completeness Report

## 1. Brute-Force vs. Optimized Equivalence (`active.tle`, `1.0h @ 60s`, `threshold=25 km`)
| `N` | Optimized Events | Brute-Force Events | Missing | Extra | Max Miss Diff (`km`) | Opt Time (`s`) | BF Time (`s`) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 60 | 0 | 0 | 0 | 0 | `0.00e+00` | 0.054 | 0.184 |
| 100 | 0 | 0 | 0 | 0 | `0.00e+00` | 0.075 | 0.366 |
| 250 | 0 | 0 | 0 | 0 | `0.00e+00` | 0.660 | 1.949 |
| 500 | 2 | 2 | 0 | 0 | `0.00e+00` | 0.076 | 7.088 |
| 1,000 | 24 | 24 | 0 | 0 | `0.00e+00` | 0.105 | 28.988 |

## 2. Mathematical Justification of Bounds
- **Spatial Query Radius**: `radius_km = threshold_km + max(50.0, 12.0 * dt_step)` (for `dt_step=60s`, `substep_reach_km = 720.0 km`, bounding bound Earth-orbit closing speeds up to `24 km/s` over half-step `dt_step/2 = 30s`).
- **Linearized Sub-Step Margin**: `accel_margin_km = max(15.0, 0.5 * 0.015 * dt_step^2)` (`27.0 km` at `60s`), evaluated across **all** timesteps `(B, T)`. Since LEO gravitational acceleration is `~0.0092 km/s^2` and relative tidal acceleration within `900 km` is `< 0.002 km/s^2`, `0.015 km/s^2` provides a conservative margin for `60s` steps.
- **Documented Limitation**: Completeness is empirically verified up to `N=1,000` against brute-force and relies on bound-orbit closing-speed (`<= 24 km/s`) and local bracket unimodality assumptions; hyperbolic/extreme-eccentricity trajectories exceeding these bounds are outside guaranteed coverage.
