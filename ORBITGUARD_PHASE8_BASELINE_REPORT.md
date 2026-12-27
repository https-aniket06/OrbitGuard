# OrbitGuard Phase 8 — Baseline Inspection Report (Stage 0)

**Date:** 2026-12-26  
**Scope:** Pre-modification baseline capture of repository state, tests, build, and performance.

---

## 1. Repository & Git State
- `git status --short` inside `orbitguard/` showed zero modified tracked files and 6 untracked Phase 6–7 Markdown reports. All existing source code and tests are intact.

## 2. Baseline Verification Results
- **Backend `pytest -v`**: **57 passed, 2 skipped, 0 failed** (`31.35 s`).
  - Skipped: `test_live_celestrak_ingestion_when_online` (offline sandbox HTTP `403`), `test_live_esa_discos_lookup_when_configured` (`ORBITGUARD_DISCOS_TOKEN` unset).
- **Frontend `npm run build`**: **Passed** (`vite build`, `1.48 s`, `2287` modules).
- **Baseline Performance (`active.tle`, `N=250`, 12 h @ 60 s)**:
  - `screen_only` (`refine_tca=False`): `0.325 s` (`0` events)
  - `screen+refine` (`refine_tca=True`): `2.104 s` (`5` events; `84.5%` spent in Golden-Section SGP4 refinement)
  - Phase 6 `N=1000` benchmark: `393.936 s` (`39.61 MB`, `204` events)

## 3. Baseline Gaps Targeted in Phase 8
1. `frames.py`: `ut1_utc_s * 0.0` placeholder, no EOP interpolation, no polar motion/UT1 Earth-rotation chain, and `cdm_parser.py` does not surface `eop_status`.
2. `conjunction.py` / `propagator.py`: `Satrec.twoline2rv` re-parsed ~336 times per candidate pair during Golden-Section TCA refinement.
3. Large-catalog screening (`N >= 1000`): Evaluate `SatrecArray` + spatial-temporal cell hashing and benchmark up to safe catalog sizes.
4. Round-2 UI: Interactive collision-avoidance simulation view connected to real `maneuver.py` trajectories.
5. Documentation consolidation: Merge redundant phase-specific Markdown files into permanent technical documentation.
