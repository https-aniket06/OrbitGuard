# OrbitGuard — Scientific Validation & Benchmarks

Consolidated from Phases 2–8 verification and benchmark suites.

---

## 1. Scientific Reference Comparisons

| Component | Method | Reference Source | Measured Result | Tolerance |
|---|---|---|---|---|
| **2D B-Plane $P_c$** | `compute_b_plane_pc` (32×64 Gauss-Legendre) | Analytical isotropic $1 - e^{-R^2 / 2\sigma^2}$ | `rel_err = 4.01e-14` | `< 1e-4` |
| **2D B-Plane $P_c$ (Anisotropic/Ill-Conditioned/Sharp-Peak)** | `compute_b_plane_pc` (`R/sigma_min > 10` clipped `dblquad` + `12*sigma_max` fast-path) | Independent `scipy.integrate.dblquad` | Match within `rel < 1e-4` across `10^6:1` anisotropy, rotated, `10-sigma` tail (`2.485e-25`), & `sigma=1e-6 km` | `1e-4` |
| **Sub-Step TCA Refinement** | `GOLDEN_SECTION_MULTI_MINIMA_SGP4` (120 s grid) | Independent 0.1 s brute-force SGP4 scan | `4.5677 km @ 1454.33 s` vs `4.5703 km @ 1454.30 s` (coarse was `85.57 km`) | `< 0.1 km` |
| **Multi-Regime SGP4 Consistency** | `propagate_at_offset` (`-1h, 0h, +6h`) | Direct `sgp4.api.Satrec` (LEO, MEO, GEO, HEO, SSO) | `< 1e-12 km`, `< 1e-14 km/s` | `1e-12 km` |
| **SGP4 Short-Arc vs Independent ODE** | `propagate_at_offset` (10 min LEO) | Independent SciPy `DOP853` (two-body+$J_2$) | `< 15.0 km` (reflects $J_3/J_4/B^*$ drag) | `< 15 km` |
| **6×6 $J_2$ STM Linearization** | `_compute_j2_stm` (`Phi @ C0 @ Phi.T`) | Independent SciPy `DOP853` perturbations | `< 1e-4 km` at 10 m; nonlinear breakdown demonstrated at 50 km | `< 1e-4 km` |
| **EOP & Frame Rotations** | `frames.py` (IAU-76/FK5, polar motion, GMST) | Orthogonality ($R^T R = I$), $\det(R)=1$, round-trip | `err < 1e-12`, `< 1e-9 km` round-trip | `1e-9 km` |

---

## 2. Large-Catalog Scalability Benchmarks (`active.tle`, 12 h @ 60 s, with TCA Refinement)

| `N` Objects | Phase 5 Total (s) | Phase 6 Total (s) | Phase 8 Total (s) | Phase 8 Prop (s) | Phase 8 Screen+Refine (s) | Events | Peak Mem (MB) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **60** | `7.744` | `1.865` | `1.623` | `0.314` | `1.310` | `2` | `3.64` |
| **120** | `25.852` | `3.763` | `2.789` | `0.611` | `2.177` | `3` | `4.93` |
| **250** | `97.376` | `12.686` | `7.514` | `1.137` | `6.378` | `5` | `10.20` |
| **500** | — | `49.732` | `32.505` | `2.380` | `30.126` | `30` | `20.35` |
| **1000** | — | `393.936` | `147.282` | `4.331` | `142.951` | `204` | `40.79` |

- `N=2000..14000`: **NOT VERIFIED** (`active.tle` contains `16,010` objects; full-catalog screening has not been benchmarked).
- Final hardening benchmark (`active.tle`, 12 h @ 60 s, `tracemalloc`): `N=60` (`0.704s` AABB / `0.119s` hash, `2` events), `N=150` (`2.146s` / `0.720s`, `3` events), `N=250` (`5.019s` / `1.316s`, `5` events), `N=500` (`23.309s` / `4.662s`, `30` events), `N=1000` (`111.997s` / `18.880s`, `204` identical events, `42.67 MB`).
- Live CelesTrak (`HTTP 403` in offline sandbox), ESA DISCOS (`ORBITGUARD_DISCOS_TOKEN` unset), and `astropy`/`pyerfa` external frame vectors (not installed offline): **BLOCKED / UNVERIFIED** (`87 passed, 2 skipped` in `pytest`).
