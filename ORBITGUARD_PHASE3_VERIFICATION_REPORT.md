# OrbitGuard Phase 3 — Scientific Corrections & Reliability Report

**Date:** 2026-12-26  
**Scope:** Implementation and verification of the four Phase 3 scientific corrections and reliability improvements, preserving all existing OrbitGuard features and API compatibility.

---

## 1. Implemented Changes

1. **P0 — CDM Covariance Reference Frame Handling (`backend/app/cdm_parser.py`)**:
   - Removed `ITRF` from `_SUPPORTED_INERTIAL_FRAMES` (now `{"EME2000", "GCRF", "TEME", "J2000"}`) and explicitly reject `ITRF` in both `REF_FRAME` and `COV_REF_FRAME` with a clear error explaining that `ITRF` is Earth-fixed and rotating.
   - Added explicit `COV_REF_FRAME` (and `COVARIANCE_REF_FRAME`) inspection for all covariance blocks.
   - Supports `COV_REF_FRAME = RTN` (using `CR_R..CN_N` rotated via `rtn_to_teme_matrix`) and matching inertial Cartesian frames (`COV_REF_FRAME == REF_FRAME` using `CX_X..CZ_Z`).
   - Rejects missing `COV_REF_FRAME`, unsupported frames (e.g., `LVLH`), mismatched `COV_REF_FRAME != REF_FRAME`, and mismatched key sets with actionable `CDMParseError` (HTTP 400).

2. **P1 — Multi-Local-Minima TCA Refinement (`backend/app/conjunction.py`)**:
   - Added `_find_local_minima_indices(distances)` to identify all interior and boundary local minima on the discrete screening grid, sorted ascending by distance.
   - Refines up to 12 plausible local-minimum brackets within `max(50.0, 16.0 * dt_step)` km of the global discrete minimum using `_refine_tca_golden_section`, selecting the deepest refined SGP4 minimum and recomputing relative velocity at the refined TCA (`GOLDEN_SECTION_MULTI_MINIMA_SGP4`).

3. **P1 — Thread-Safe Background Job Status & Lifecycle (`backend/app/models.py`, `backend/app/main.py`, `frontend/src/App.jsx`)**:
   - Added explicit lifecycle state machine `_VALID_JOB_TRANSITIONS` (`QUEUED -> {RUNNING, CANCELLED}`, `RUNNING -> {COMPLETED, FAILED, CANCELLED}`, terminal states immutable) enforced by `_transition_job_locked`.
   - `start_screening_job`, `get_screening_job`, and `cancel_screening_job` now return `job.model_copy(deep=True)` under `_JOBS_LOCK` so API reads and caller mutations cannot race with or corrupt `_JOBS`.
   - Updated `App.jsx` polling loop to handle both `QUEUED` and `RUNNING` states.
   - Documented in `main.py` that `_JOBS` is in-memory and non-persistent across backend restarts (completed runs are persisted separately in SQLite).

4. **P2 — 2D Orbital Radar Z-Axis Clarification (`frontend/src/components/Projection.jsx`, `frontend/src/index.css`)**:
   - Added a visible disclaimer banner below `RadarView`: *"2D TEME projection: vertical separation (Z-axis) is not displayed. Visual proximity does not necessarily indicate a physical conjunction."*
   - Added Z-coordinate (`Z=... km (out-of-plane Z not plotted)`) to object tooltips and `3D MISS` + `Z_A` + `ΔZ` to TCA markers and the focused conjunction callout.

5. **P2 — Live-Data & Browser Integration Verification (`backend/tests/test_phase3_corrections.py`)**:
   - Added automated tests for CDM `COV_REF_FRAME`/ITRF/Cartesian covariance, multi-minima SGP4 refinement vs 1 s scan, thread-safe job lifecycle/cancellation, and live CelesTrak / ESA DISCOS tests that cleanly `pytest.skip` when offline or unconfigured.

---

## 2. Files Modified / Created

- **Modified**:
  - `orbitguard/backend/app/cdm_parser.py`
  - `orbitguard/backend/app/conjunction.py`
  - `orbitguard/backend/app/models.py`
  - `orbitguard/backend/app/main.py`
  - `orbitguard/backend/tests/test_phase2_features.py`
  - `orbitguard/frontend/src/App.jsx`
  - `orbitguard/frontend/src/components/Projection.jsx`
  - `orbitguard/frontend/src/index.css`
- **Created**:
  - `orbitguard/backend/tests/test_phase3_corrections.py`
  - `orbitguard/ORBITGUARD_PHASE3_VERIFICATION_REPORT.md`

---

## 3. Scientific Correctness

- **CDM Frame Integrity**: Eliminates silent misinterpretation of non-RTN covariances and rotating `ITRF` states/covariances.
- **Multi-Minima TCA Refinement**: Verified against a 1-second SGP4 scan over a 6-hour multi-orbit crossing (`test_multi_minima_sgp4_refinement_matches_high_res_scan`). Note: Golden-Section assumes unimodality within each 2-step bracket `[t_{i-1}, t_{i+1}]` and does not guarantee global optimality if an entire crossing occurs between two high-altitude samples outside `reach_margin_km`.

---

## 4. Test Results

- **Backend Unit & Integration Tests (`C:\Users\netca\AppData\Local\Python\bin\python.exe -m pytest orbitguard\backend -v`)**:
  - **36 passed, 2 skipped, 0 failed** in 26.04 s.
  - Passed: `test_conjunction.py` (5), `test_risk_scoring.py` (4), `test_scientific_extensions.py` (12), `test_phase2_features.py` (8), `test_phase3_corrections.py` (7 passed).
- **Live External API Tests (`test_phase3_corrections.py`)**:
  - `test_live_celestrak_ingestion_when_online`: **SKIPPED** (sandbox blocks outbound network to `celestrak.org`).
  - `test_live_esa_discos_lookup_when_configured`: **SKIPPED** (`ORBITGUARD_DISCOS_TOKEN` not configured).
- **Frontend Production Build (`cd orbitguard\frontend; npm run build`)**:
  - **Passed** in 2.97 s (`vite build`, 2287 modules transformed).
- **Browser Smoke Tests (`frontend/smoke.mjs`)**:
  - **NOT EXECUTED** (`jsdom` is not installed in `orbitguard/frontend/node_modules`; `import('jsdom')` returned `ERR_MODULE_NOT_FOUND`).

---

## 5. Remaining Limitations & Regression Assessment

- **Remaining Limitations**:
  - `smoke.mjs` requires `jsdom` or a browser automation runner (e.g., Playwright) to execute in CI/local environments.
  - Live `celestrak.org` and ESA DISCOSweb APIs require an online environment and DISCOS token for live verification.
  - In-memory `_JOBS` state is cleared on backend restart (completed screening runs remain in SQLite).
- **Regression Assessment**:
  - All Phase 1 and Phase 2 endpoints, risk scoring, historical persistence, maneuver evaluation, and frontend build remain fully compatible with zero regressions.

---

## 6. Overall Status

**Implemented but partially verified** (all code changes and 36 backend tests + Vite production build pass; live external APIs and `jsdom` browser smoke tests could not run in the offline/no-`jsdom` environment).
