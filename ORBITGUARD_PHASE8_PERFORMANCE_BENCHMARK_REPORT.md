# OrbitGuard Phase 8 — Performance Benchmark Report

**Date:** 2026-12-26  
**Dataset:** Real cached CelesTrak `active.tle` (`backend/data/cache/active.tle`), 12 h @ 60 s (`721` timesteps/object), `threshold_km = 25.0`, multi-minima Golden-Section SGP4 TCA refinement enabled.  
**Environment:** Windows, Python 3.14.5, `time.perf_counter()`, `tracemalloc`.

---

## 1. Measured Scalability Results

| `N` Objects | Phase 6 Total (s) | Phase 8 Prop (s) | Phase 8 Screen+Refine (s) | Phase 8 Total (s) | Speedup vs Ph6 | Events Found | Peak Mem (MB) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **60** | `1.865` | `0.314` | `1.310` | `1.623` | **1.15×** | `2` | `3.64` |
| **120** | `3.763` | `0.611` | `2.177` | `2.789` | **1.35×** | `3` | `4.93` |
| **250** | `12.686` | `1.137` | `6.378` | `7.514` | **1.69×** | `5` | `10.20` |
| **500** | `49.732` | `2.380` | `30.126` | `32.505` | **1.53×** | `30` | `20.35` |
| **1000** | `393.936` | `4.331` | `142.951` | `147.282` | **2.67×** | `204` | `40.79` |

- **Refinement-only benchmark (`N=250`)**: `Satrec` caching alone reduced `N=250` `screen+refine` from `2.104 s` (baseline) to `1.528 s` (`1.38×`) and combined with `sgp4_array` + half-step bound reduced `N=1000` from `393.936 s` to `147.282 s` (**2.67×**) with identical event counts (`2`, `3`, `5`, `30`, `204`).
- **`N=2000..14000`**: **NOT VERIFIED** (`N=2000` cancelled after exceeding interactive benchmark budget; 14,000-object screening is **not solved** without spatial-temporal cell hashing).
