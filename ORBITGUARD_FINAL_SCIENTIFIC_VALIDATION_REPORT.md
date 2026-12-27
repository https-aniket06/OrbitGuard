# OrbitGuard — Final Scientific Validation Report

## 1. Validation Summary
Backend regression suite: **`97 passed, 2 skipped, 1 warning in 65.00s`** (`99` collected tests).

## 2. Validated Orbital & Statistical Modules
| Domain | Modules | Validation Evidence | Documented Limitations |
|---|---|---|---|
| **SGP4 Propagation** | `backend/app/propagator.py` | Validated against Vallado reference (`00005`) and `scipy.integrate.solve_ivp` (`DOP853`) short-arc across LEO, MEO, GEO, HEO, and SSO (`test_vallado_00005_sgp4_and_iss_dop853_short_arc`, `test_sgp4_propagation_matches_reference_across_regimes`). | TLE/SGP4 accuracy degrades over multi-day horizons; no force-model drag/SRP tuning beyond BSTAR in TLEs. |
| **Conjunction Screening & TCA Refinement** | `backend/app/conjunction.py` | `cKDTree` + radial/AABB + vectorized `(B, T)` linearized sub-step bound + fast-path `jd0/fr0` Golden-Section SGP4 refinement matched brute-force across `N=60, 100, 250, 500, 1,000` (`max_miss_diff = 0.00e+00`) and Brent minimization (`test_screening_pruning_and_tca_vs_brent`). | Assumes bound-orbit closing speed (`<= 24 km/s`), relative acceleration bound (`0.015 km/s^2`), and unimodality within local refinement brackets. |
| **2D B-Plane Collision Probability (`Pc`)** | `backend/app/probability.py` | Verified against analytical isotropic center solution and independent `scipy.integrate.dblquad` across anisotropic, rotated, sharp-peak, and `1e12`-conditioned covariances (`test_b_plane_pc_matches_independent_scipy_dblquad`, `test_sharp_peak_and_anisotropic_pc_cases`, `test_pc_adversarial_extreme_sharp_peak_and_pathologies`). | Linear relative-motion encounter assumption; unavailable for TLE-only runs without validated covariance or explicit opt-in. |
| **Covariance, CDM & Frames** | `backend/app/cdm_parser.py`, `backend/app/frames.py` | CCSDS CDM KVN/XML subset parsing, `COV_REF_FRAME` validation, RTN-to-inertial transformation, EOP interpolation, and `6x6` J2 STM (`Q=0`) verified against finite differences (`test_cdm_6x6_stm_covariance_propagation`, `test_stm_and_impulsive_encke_vs_dop853`). | `Q=0` omits process noise (not an operational covariance prediction model); `2` external `astropy`/`pyerfa` frame comparison tests are `SKIPPED` offline. |
| **Maneuver Evaluation** | `backend/app/maneuver.py` | RTN Encke J2 impulsive & finite-burn propagation + Tsiolkovsky propellant checks verified against `DOP853` (`test_maneuver_propagation_and_secondary_screening`, `test_stm_heo_48h_and_maneuver_boundary`). | Omits drag, SRP, attitude/power constraints, and execution uncertainty; single-burn research model only. |
| **Geometric Risk Scoring** | `backend/app/risk_scoring.py` | `[0, 100]` bounds, monotonicity, and urgency classification verified (`test_closer_and_faster_pair_scores_higher`, `test_risk_score_is_bounded_0_to_100`). | Heuristic screening index, **never** labeled or substituted as statistical `Pc`. |

## 3. Readiness Classification
**`RESEARCH PROTOTYPE — VALIDATED FOR CONTROLLED DEMONSTRATION`** — not operationally certified or flight-ready.
