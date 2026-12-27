# OrbitGuard Phase 9 — Scientific Audit, Performance & AI Assistant Report

**Date:** 2026-12-27

---

## 1. Scientific Audit
- **Units & Frames**: TEME km and km/s in SGP4/conjunction/radar; IAU-76/FK5 + optional EOP (`ORBITGUARD_EOP_PATH`) in `frames.py`; strict `COV_REF_FRAME` and `ITRF` rejection in `cdm_parser.py`; 6×6 linearized $J_2$ STM (`Q=0`) for off-TCA CDMs.
- **Pc vs Risk Score**: Strictly separated (`UNAVAILABLE` `Pc` in TLE-only runs; 0–100 geometric risk score clearly labeled as a proximity/velocity heuristic).

## 2. Performance Findings
- **Phase 8 Radial + AABB + `Satrec` Cache (`active.tle`, 12 h @ 60 s)**: `N=60: 1.623 s`, `N=120: 2.789 s`, `N=250: 7.514 s`, `N=500: 32.505 s`, `N=1000: 147.282 s` (`2.67×` faster than Phase 6).
- **Phase 9 Spatial Voxel Hashing (`_generate_spatial_hash_candidates`)**: Verified zero false negatives on `N=200` (`active.tle`), but pure-Python dict hashing across 721 timesteps with `cell_size = 745 km` was slower (`47.5 s` at `N=250`) than radial+AABB (`7.5 s`), so `use_spatial_hash` defaults to `False`.

## 3. Aerospace AI Assistant Grounding
- Grounded strictly in `ConjunctionEvent`, `DataProvenance`, `ManeuverAnalysisResponse`, and `ManeuverSimulationResponse`. Verified via `test_grounded_aerospace_ai_assistant_never_fabricates_pc` that missing `Pc` is explicitly explained as `UNAVAILABLE`.
