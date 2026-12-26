# OrbitGuard Phase 2 — Implementation Report

**Date:** 2026-12-26  
**Scope:** Implementation and verification of all 7 prioritized Phase 2 improvements (P0–P3) on top of the existing OrbitGuard architecture without rebuilding or duplicating existing features.

---

## 1. Summary of Features Implemented

1. **P0 — Sub-step TCA Refinement (`propagator.py`, `conjunction.py`, `risk_scoring.py`, `main.py`)**:
   - Added continuous SGP4 evaluation (`propagate_at_offset`) and 28-iteration Golden-Section minimization (`_refine_tca_golden_section`) over the local bracket `[t_{min-1}, t_{min+1}]` around the discrete grid minimum.
   - Recalculates miss distance, TCA, and relative velocity at the refined TCA using actual SGP4 state vectors; falls back cleanly to discrete grid results for invalid TLEs or synthetic unit-test fixtures.
2. **P1 — Real Orbital Radar Visualization (`Projection.jsx`, `main.py`, `api.js`, `App.jsx`)**:
   - Replaced the stylized SVG ellipses and fixed coordinates in `RadarView` with a real 2D TEME equatorial-plane ($X_{TEME}, Y_{TEME}$) projection centered on Earth ($R_E = 6378.137\text{ km}$ scaled to fit all tracked objects).
   - Plots every SGP4-propagated object (`object_positions`) and every conjunction TCA marker (`position_a_km`), and adds a forecast epoch time scrubber (`T+0.0H..window_hours`) backed by `GET /api/orbits/positions`.
3. **P1 — CCSDS CDM Covariance Input Workflow (`cdm_parser.py`, `main.py`, `api.js`, `FlightDrawer.jsx`)**:
   - Implemented a subset CCSDS Conjunction Data Message (CDM) parser supporting both KVN and XML formats (`POST /api/cdm/evaluate`), extracting object IDs, TCA, state vectors, `REF_FRAME`, RTN 3×3 position covariance (`CR_R..CN_N`, rotated from RTN to the inertial frame), and `HARD_BODY_RADIUS`.
   - Enforces strict frame/unit/covariance validation (rejecting mismatched frames, unsupported units, and non-PD matrices) and connects directly to `assess_conjunction_probability`.
   - Added an expandable **CCSDS CDM Covariance Input** panel in `FlightDrawer.jsx` supporting file upload and paste.
4. **P2 — Spacecraft Dimension Lookup (`dimensions.py`, `main.py`)**:
   - Implemented a modular dimension provider with SQLite operator registration (`GET /api/dimensions`, `POST /api/dimensions`) and optional ESA DISCOSweb API lookup (when `ORBITGUARD_DISCOS_TOKEN` is configured), feeding `resolve_combined_hard_body_radius` while preserving `UNAVAILABLE` for unknown objects.
5. **P2 — Maneuver Feasibility Constraints (`models.py`, `maneuver.py`, `api.js`, `FlightDrawer.jsx`)**:
   - Added optional `SpacecraftConstraints` (wet mass, available propellant, thruster $I_{sp}$, max $\Delta v$, min/max lead time, burn-exclusion windows).
   - Computes approximate propellant consumption via the Tsiolkovsky rocket equation and flags constraint violations (`INFEASIBLE_UNDER_CONSTRAINTS` vs `CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY` vs `UNCONSTRAINED_MATHEMATICAL_ONLY`).
6. **P3 — Screening Performance Optimization (`conjunction.py`)**:
   - Added an exact triangle-inequality radial-band (perigee/apogee envelope) pre-filter (`use_radial_prefilter=True`) in `find_conjunctions` while keeping `MAX_OBJECTS_PER_RUN` configurable.
7. **P3 — Real Backend Progress Reporting (`models.py`, `main.py`, `api.js`, `App.jsx`, `ControlDeck.jsx`)**:
   - Replaced the simulated `setTimeout` progress ramp with real background job polling (`POST /api/conjunctions/jobs`, `GET /api/conjunctions/jobs/{job_id}`, `DELETE /api/conjunctions/jobs/{job_id}`) reporting actual pipeline stages, real `completed_items / total_items` during SGP4 propagation, and cancellation support.

---

## 2. Modified & Newly Created Files

- **Created**:
  - `orbitguard/backend/app/cdm_parser.py`
  - `orbitguard/backend/app/dimensions.py`
  - `orbitguard/backend/tests/test_phase2_features.py`
  - `orbitguard/ORBITGUARD_PHASE2_IMPLEMENTATION_REPORT.md`
- **Modified**:
  - `orbitguard/backend/app/propagator.py`
  - `orbitguard/backend/app/conjunction.py`
  - `orbitguard/backend/app/risk_scoring.py`
  - `orbitguard/backend/app/models.py`
  - `orbitguard/backend/app/maneuver.py`
  - `orbitguard/backend/app/main.py`
  - `orbitguard/frontend/src/api.js`
  - `orbitguard/frontend/src/App.jsx`
  - `orbitguard/frontend/src/components/Projection.jsx`
  - `orbitguard/frontend/src/components/FlightDrawer.jsx`
  - `orbitguard/frontend/src/components/ControlDeck.jsx`
  - `orbitguard/frontend/src/index.css`

---

## 3. Scientific & Mathematical Improvements

- **Golden-Section SGP4 TCA Refinement**: Narrows the 2-step discrete bracket $[t_{k-1}, t_{k+1}]$ by $0.618^{28} \approx 1.4 \times 10^{-6}$ (sub-millisecond precision on a 120 s bracket) using real SGP4 evaluations, eliminating discrete-grid miss-distance overestimation.
- **CDM RTN-to-Inertial Covariance Rotation**: Rotates CDM RTN position covariances via $C_{inertial} = R_{RTN \to inertial} C_{RTN} R_{RTN \to inertial}^T$ before B-plane projection.
- **Tsiolkovsky Propellant Sizing**: $\Delta m = m_0 (1 - e^{-\Delta v / (I_{sp} g_0)})$ with $g_0 = 9.80665\text{ m/s}^2$.
- **Exact Radial-Band Pre-Filter**: Skips pairs where $r_{\min, A} - r_{\max, B} > \text{threshold}$ or $r_{\min, B} - r_{\max, A} > \text{threshold}$, guaranteeing zero false negatives by the triangle inequality.

---

## 4. Tests Executed and Actual Results

- **Backend (`C:\Users\netca\AppData\Local\Python\bin\python.exe -m pytest orbitguard\backend -v`)**:
  - **29 passed, 0 failed** in 14.18 s (`test_conjunction.py`: 5, `test_risk_scoring.py`: 4, `test_scientific_extensions.py`: 12, `test_phase2_features.py`: 8).
- **Frontend (`cd orbitguard\frontend; npm run build`)**:
  - **Passed** in 772 ms (`vite build` transformed 2287 modules; produced `dist/assets/index-*.js` and `.css`).

---

## 5. Untested Functionality & Remaining Limitations

- **Untested in Offline Sandbox**: Live `celestrak.org` HTTP ingestion, live ESA DISCOSweb API calls (`ORBITGUARD_DISCOS_TOKEN`), and interactive browser/jsdom execution of `smoke.mjs` with the new job-polling and CDM UI controls.
- **Limitations**:
  - Subset CCSDS CDM parser covers state vectors, RTN 3×3 position covariance, and HBR; it is not a full CCSDS 508.0-B-1 schema validator.
  - `RadarView` projects 2D equatorial ($X, Y$) TEME coordinates rather than a full 3D WebGL globe.
  - `MAX_OBJECTS_PER_RUN = 60` remains active as a configurable safety cap (`ORBITGUARD_MAX_OBJECTS`).
  - Maneuver analysis remains a mathematical/preliminary constraint check, not a flight-ready operational planner.

---

## 6. No-Mock Confirmation

Confirmed: no fake conjunction events, fabricated historical records, fake collision probabilities, invented spacecraft dimensions, or simulated progress percentages were introduced.
