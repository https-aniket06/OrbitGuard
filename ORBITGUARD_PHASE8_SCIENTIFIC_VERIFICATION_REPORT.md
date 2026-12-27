# OrbitGuard Phase 8 — Scientific Verification Report

**Date:** 2026-12-26

---

## 1. Scientific Hardening Verified
- **EOP Frame Transformations (`frames.py`, `cdm_parser.py`)**:
  - Linear EOP interpolation between adjacent MJD records (`EOP_VALID_INTERP`) and strict out-of-range rejection (`EOP_OUT_OF_RANGE`) verified by `test_eop_interpolation_and_terrestrial_rotation`.
  - Polar motion matrix $W(x_p, y_p)$ and `itrf_to_teme_matrix` verified orthogonal ($R^T R = I$ to `1e-12`, $\det(R) = 1.0$), with `ut1_utc_s` shifting GMST.
  - `CDMEvaluationResponse.eop_status` verified in `test_cdm_exposes_eop_status`.
  - *Limitation*: `TEME <-> J2000 <-> GCRF` precession/nutation uses `TT = UTC + 69.184s`; sub-meter accuracy is NOT claimed without external IERS validation.
- **SGP4 Cache & `sgp4_array` Equivalence (`propagator.py`, `conjunction.py`)**:
  - `sgp4_array` matched scalar `Satrec.sgp4` to `0.0` km / `0.0` km/s.
  - `test_satrec_cache_matches_uncached_propagation_and_refinement` verified cached vs uncached `miss_distance_km` (`1e-12 km`) and `t_offset_seconds` (`1e-9 s`).
- **Full Regression (`pytest -v`)**: **61 passed, 2 skipped, 0 failed** (`34.88 s`). Live CelesTrak (`HTTP 403` in offline sandbox) and ESA DISCOS (`ORBITGUARD_DISCOS_TOKEN` unset) remain **SKIPPED / BLOCKED**.
