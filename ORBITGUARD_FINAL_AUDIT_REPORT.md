# OrbitGuard — Final Technical Audit Report

**Audit Date:** 2026-12-26  
**Scope:** Full source-code inspection and runtime verification of `orbitguard/` (React + Vite frontend, FastAPI backend, SGP4 orbital pipeline, SQLite history store, probability & maneuver engines, and test suite).  
**Audit Policy:** Source-code inspection is explicitly distinguished from runtime execution. No code modifications or fixes were made during this audit.

---

## A. Executive Summary

OrbitGuard has been extended from a stateless hackathon conjunction-screening demo into a persistent, scientifically transparent orbital conjunction assessment prototype.

**Key Findings:**
1. **Core Orbital Pipeline Works End-to-End:** CelesTrak TLE ingestion (`tle_fetcher.py`), SGP4 propagation (`propagator.py`), pairwise Euclidean closest-approach screening (`conjunction.py`), and 0–100 geometric risk scoring (`risk_scoring.py`) are real, well-structured, and verified by unit/integration tests and live FastAPI runtime checks.
2. **Strict Live vs. Sample Isolation Enforced:** `get_tles_with_provenance()` in `tle_fetcher.py` no longer silently falls back to `sample_tles.txt` when a live CelesTrak fetch fails; it raises `TLEFetchError` (HTTP 502) or explicitly flags stale disk cache with `api_fetch_error`.
3. **Persistent Historical Tracking Is Real:** `history.py` persists screening runs, immutable TLE snapshots, conjunction events, probability/provenance JSON, and maneuver analyses in SQLite (`orbitguard_history.db`), with pair-evolution trend classification (`NEWLY_DETECTED`, `IMPROVING`, `WORSENING`, `RECURRING_STABLE`) and 10-second duplicate-request deduplication.
4. **Scientific Collision Probability ($P_c$) Is Honest & Validated When Inputs Exist:** `probability.py` implements 2D encounter-plane (B-plane) Gaussian integration (Foster/Alfano 32×64 Gauss-Legendre quadrature). Because CelesTrak TLEs lack covariance matrices and spacecraft dimensions, $P_c$ and combined HBR default to `UNAVAILABLE` (`None`) unless validated 3×3 covariances/radii or explicit opt-in parametric flags are supplied.
5. **Maneuver Analysis Is a Mathematical Prototype, Not Flight-Ready:** `maneuver.py` computes RTN impulsive burns and propagates perturbed trajectories using Encke-style differential Cowell RK4 (two-body + $J_2$) with secondary conjunction screening, explicitly labeled `MATHEMATICALLY_EVALUATED_ONLY` because spacecraft mass, thrust, $I_{sp}$, fuel budget, and attitude constraints are not modeled.
6. **Remaining Visual/Coarse-Sampling Limitations:** `RadarView` in `Projection.jsx` uses stylized SVG orbit rings and fixed node coordinates (only its text callouts are data-driven), conjunction screening uses fixed-step discrete sampling (10–60 s) without sub-step parabolic/root-finding TCA refinement, and `smoke.mjs` / browser PDF-CSV clicks were not executed in this audit pass.

---

## B. Actual Architecture

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ React 19 + Vite 8 Frontend (orbitguard/frontend/src/)                      │
│  App.jsx ──┬─ ControlDeck.jsx (catalog, window, threshold, step, mode)     │
│            ├─ DeckHeader.jsx & ThreatDock.jsx (health, urgency queue)      │
│            ├─ KpiStrip.jsx & LedgerPanel.jsx (metrics, search, filter)     │
│            ├─ Projection.jsx (RadarView [stylized], RiskMatrix, AltProfile)│
│            ├─ FlightDrawer.jsx (risk breakdown, Pc, provenance, maneuvers) │
│            ├─ HistoryPanel.jsx (runs, conjunction search, pair evolution)  │
│            └─ exportUtils.js (CSV Blob download + printable HTML->PDF)     │
└───────────────────────────────┬────────────────────────────────────────────┘
                                │ HTTP JSON (/api/* via Vite proxy -> :8000)
┌───────────────────────────────▼────────────────────────────────────────────┐
│ FastAPI Backend (orbitguard/backend/app/main.py)                           │
│  GET  /api/health                 -> liveness + sample file check          │
│  GET  /api/tles                   -> TLE list for group/mode               │
│  POST /api/conjunctions/run       -> full pipeline + SQLite persistence    │
│  POST /api/probability/evaluate   -> explicit 2D B-plane Pc evaluation     │
│  POST /api/maneuvers/analyze      -> RTN/Encke J2 maneuver + 2ndary screen │
│  GET  /api/history/runs           -> list saved screening runs             │
│  GET  /api/history/runs/{run_id}  -> run detail, provenance, TLE count     │
│  GET  /api/history/conjunctions   -> search events by satellite / NORAD ID │
│  GET  /api/history/compare        -> pair evolution & maneuver history     │
├───────────────────────────────┬────────────────────────────────────────────┤
│ Orbital & Scientific Modules  │ Persistence (SQLite: orbitguard_history.db)│
│  tle_fetcher.py (CelesTrak)   │  history.py:                               │
│  propagator.py  (sgp4)        │   - screening_runs                         │
│  conjunction.py (pairwise)    │   - tle_snapshots                          │
│  risk_scoring.py (0-100)      │   - conjunction_events                     │
│  probability.py (B-plane Pc)  │   - maneuver_analyses                      │
│  maneuver.py    (Encke J2)    │                                            │
└───────────────────────────────┴────────────────────────────────────────────┘
```

---

## C. Feature Verification Matrix

| Feature | Status | Frontend Evidence | Backend Evidence | Real Data / Calculation? | Testing Performed | Remaining Gaps |
|---|---|---|---|---|---|---|
| **TLE Ingestion & Caching** | **IMPLEMENTED BUT NOT FULLY VERIFIED** | `ControlDeck.jsx` (group, `forceRefresh`, `useSampleData`) | `tle_fetcher.py` (`fetch_live`, `get_tles_with_provenance`) | Real CelesTrak GP URL & disk cache; sample file isolated | Unit tests (`monkeypatch` outage, sample mode); `/api/tles` sample runtime check | Live CelesTrak HTTP fetch not tested in sandbox (network blocked) |
| **SGP4 Orbital Propagation** | **FULLY IMPLEMENTED & VERIFIED** | `App.jsx` (`windowHours`, `stepSeconds`) | `propagator.py` (`Satrec.twoline2rv`, `satellite.sgp4`) | Real `sgp4==2.23` TEME km & km/s arrays | `pytest` integration & maneuver tests; live uvicorn sample run | Coarse discrete grid (10–60 s); no adaptive step |
| **Conjunction Screening** | **FULLY IMPLEMENTED & VERIFIED** | `LedgerPanel.jsx`, `ThreatDock.jsx`, `KpiStrip.jsx` | `conjunction.py` (`find_conjunctions`, `_closest_approach`) | Real Euclidean norm & relative velocity at min index | 5 unit tests in `test_conjunction.py` + API runtime test | No sub-step TCA refinement; $O(n^2)$ brute-force capped at `MAX_OBJECTS_PER_RUN=60` |
| **0–100 Risk Scoring** | **FULLY IMPLEMENTED & VERIFIED** | `FlightDrawer.jsx` (`RiskBreakdown`), `ThreatDock.jsx` | `risk_scoring.py` (`70%` proximity + `30%` velocity) | Real deterministic formula from miss distance & rel vel | 4 unit tests in `test_risk_scoring.py` | Heuristic index (not a probability); urgency purely time-to-TCA |
| **Historical Tracking & Evolution** | **FULLY IMPLEMENTED & VERIFIED** | `HistoryPanel.jsx`, `FlightDrawer.jsx` (`PairHistorySection`) | `history.py` (SQLite 4 tables, `classify_pair_trend`, dedup) | Real SQLite persistence, zero synthetic history | `test_historical_persistence_and_api_end_to_end`, `test_trend_classification_and_deduplication`, live uvicorn check | Deduplication uses a 10s parameter window rather than client idempotency key |
| **TLE Age & Data Provenance** | **FULLY IMPLEMENTED & VERIFIED** | `App.jsx` provenance banner, `FlightDrawer.jsx` (`ProvenanceSection`) | `tle_fetcher.py` (`parse_tle_epoch`, `tle_age_hours`), `main.py` | Real Line 1 epoch parsing & UTC age calculation | `test_parse_tle_epoch_and_age`, `test_parse_tle_epoch_handles_malformed_input` | Assumes UTC and standard 1957–2056 2-digit year pivot |
| **Collision Probability ($P_c$) & Covariance** | **FULLY IMPLEMENTED & VERIFIED** | `FlightDrawer.jsx` (`ProbabilitySection`) | `probability.py` (`validate_covariance_matrix`, `compute_b_plane_pc`) | Real 2D B-plane Gauss-Legendre integral when covariance supplied; `None` otherwise | `test_covariance_validation_rejects_bad_matrices`, `test_b_plane_pc_matches_analytical_isotropic_center`, `test_probability_unavailable...`, `test_probability_computes...` | CelesTrak TLEs lack covariance, so live runs show `UNAVAILABLE`; UI has no custom CDM covariance upload form |
| **Combined Hard-Body Radius (HBR)** | **FULLY IMPLEMENTED & VERIFIED** | `FlightDrawer.jsx`, `exportUtils.js` | `probability.py` (`resolve_combined_hard_body_radius`) | Real `SUM_OF_RADII` / `RSS` or `UNAVAILABLE` / explicit `[ASSUMED]` | `test_combined_hard_body_radius_conventions` | No built-in spacecraft dimension catalog (e.g. SATCAT/DISCOS) |
| **Avoidance Maneuver Engine** | **IMPLEMENTED BUT NOT FULLY VERIFIED** (Mathematical Prototype) | `FlightDrawer.jsx` (`ManeuverSection`) | `maneuver.py` (`rtn_to_teme_matrix`, `propagate_post_maneuver`, `analyze_avoidance_maneuvers`) | Real RTN rotation + Encke differential two-body+$J_2$ RK4 + secondary screening | `test_maneuver_propagation_and_secondary_screening`, API test in `test_historical_persistence_and_api_end_to_end` | Fixed discrete $\Delta v$ grid (`0.1..5.0 m/s`); no propulsion/mass/attitude/fuel constraints |
| **CSV & PDF Report Exports** | **IMPLEMENTED BUT NOT FULLY VERIFIED** | `App.jsx`, `exportUtils.js` (`exportCsvReport`, `exportPdfReport`) | N/A (client-side from `ConjunctionResponse`) | Real response fields, `UNAVAILABLE` preserved | Source-code inspection & `vite build` | Interactive browser click & `window.print()` PDF output not executed in headless audit |
| **Orbital Visualization (`Projection.jsx`)** | **PARTIALLY IMPLEMENTED** (Mixed Real + Stylized) | `Projection.jsx` (`RadarView`, `RiskMatrix`, `AltitudeProfile`) | Uses `ConjunctionResponse.events` | `RiskMatrix` & `AltitudeProfile` are real plots; `RadarView` SVG orbits/nodes are stylized | `vite build`; source-code inspection | `RadarView` positions (`cx`/`cy`) are static SVG coordinates, not 3D/2D propagated coordinates |
| **Progress Bar Ramp (`App.jsx`)** | **MOCK / SIMULATED** (Indicative UI Timer) | `App.jsx` lines 139–147 | Synchronous `POST /api/conjunctions/run` | Timer-driven `8% -> 32% -> 58% -> 78% -> 90%` | Source-code inspection | Not driven by real backend streaming/SSE progress |

---

## D. Fully Implemented Features

1. **SGP4 Propagation & Pairwise Conjunction Screening** (`propagator.py`, `conjunction.py`): Propagates TEME positions/velocities via `sgp4`, skips NaN/decayed timesteps, filters `< 0.5 km` docked/co-located pairs (`MIN_MEANINGFUL_DISTANCE_KM`), and ranks pairs within `threshold_km`. Verified by 5 unit tests and live uvicorn execution.
2. **0–100 Geometric Risk Scoring** (`risk_scoring.py`): Deterministic weighted formula (`0.7 * proximity + 0.3 * velocity_ratio`) with time-to-TCA urgency labels. Verified by 4 unit tests.
3. **Persistent SQLite Historical Tracking** (`history.py`): Saves runs, TLE snapshots, events, and maneuver analyses to `orbitguard_history.db`. Supports run listing, detail retrieval, satellite/NORAD search, pair comparison with `trend_status`, and 10-second duplicate-run deduplication. Verified by `test_historical_persistence_and_api_end_to_end`, `test_trend_classification_and_deduplication`, and live uvicorn API probes.
4. **TLE Epoch Parsing, Age & Provenance** (`tle_fetcher.py`, `main.py`): Extracts epoch from TLE Line 1, computes age in hours at assessment time, flags TLEs `> 48h` as stale, and isolates `LIVE` vs. `SAMPLE` modes. Verified by unit tests.
5. **2D Encounter-Plane $P_c$ & HBR Resolution** (`probability.py`): Validates 3×3 covariances, computes B-plane $P_c$ via 32×64 Gauss-Legendre quadrature (verified to match analytical isotropic formula $1 - e^{-R^2/(2\sigma^2)}$), and enforces `UNAVAILABLE` when covariance/dimensions are missing. Verified by 5 unit tests.

---

## E. Partially Implemented Features

1. **Orbital Visualization (`Projection.jsx`)**
   - **What exists & works:** `RiskMatrix` (scatter plot of TCA vs. miss distance, radius = risk score) and `AltitudeProfile` (ranked bar chart) plot real backend events.
   - **What is stylized:** `RadarView` renders static SVG orbital ellipses and fixed node coordinates (`cx="242" cy="195"`, etc.) with only text callouts populated from the top 3 events.
   - **Recommended completion:** Project actual SGP4 ECI/TEME ground tracks or 3D orbital elements onto the Radar SVG, or label `RadarView` explicitly as a schematic overview.

2. **Collision Probability UI Input**
   - **What exists & works:** Backend `POST /api/probability/evaluate` and `ConjunctionRequest` accept 3×3 covariances and per-object radii; `FlightDrawer.jsx` displays all `ProbabilityAssessment` fields honestly.
   - **What is missing:** The frontend UI does not yet expose an input modal/form for operators to paste CCSDS CDM 3×3 covariance matrices or custom spacecraft radii.
   - **Recommended completion:** Add an optional CDM Covariance & HBR input panel in `FlightDrawer.jsx` wired to `POST /api/probability/evaluate`.

3. **Live CelesTrak Ingestion Verification**
   - **What exists & works:** `fetch_live` and `stations` + debris cloud (`cosmos-2251-debris`, `fengyun-1c-debris`) fetching, caching, and strict error handling.
   - **What is missing:** Runtime verification against `celestrak.org` could not be executed in the offline sandbox.

---

## F. Mock, Hardcoded, or Simulated Features

1. **Bundled Sample TLEs (`backend/data/sample_tles.txt`, `backend/scripts/gen_sample_tles.py`)**: Contains a 2020 ISS TLE (`25544`) plus two synthetic `SIM-DEBRIS-1` (`90001`) and `SIM-DEBRIS-2` (`90002`) records. Isolated strictly behind `use_sample_data=True` and badged `SAMPLE` everywhere.
2. **Stylized Radar View (`frontend/src/components/Projection.jsx` lines 31–191)**: Static SVG orbital paths and node positions; text callouts are data-driven.
3. **Indicative Loading Progress Bar (`frontend/src/App.jsx` lines 139–147)**: Timer-based `setTimeout` stages (`8% → 90%`) while awaiting the synchronous `POST /api/conjunctions/run` HTTP response.

*No fake collision probabilities, fake historical events, arbitrary TLE ages, fake confidence percentages, or dummy maneuver outcomes were found.*

---

## G. Missing Features

1. **Sub-step TCA Refinement**: Closest approach is evaluated on the discrete propagation grid (10 s, 30 s, or 60 s) without parabolic/golden-section interpolation between timesteps.
2. **CCSDS CDM Ingestion / Parser**: No parser for standard CCSDS Conjunction Data Message (CDM) XML/KVN files containing real 6×6 covariances and spacecraft hard-body radii.
3. **Spacecraft Dimension Catalog**: No SATCAT/DISCOS lookup for physical spacecraft radii.
4. **Operational Propulsion & Mission Constraints**: Maneuver analysis does not model wet/dry mass, thruster $I_{sp}$, $\Delta v$ propellant budget, attitude slew time, or eclipse/ground-pass constraints.
5. **Streaming Progress Endpoint**: No SSE/WebSocket progress stream for long screening runs.

---

## H. Scientific and Mathematical Limitations

- **TLE / SGP4 Accuracy**: TLEs are mean Brouwer elements without covariance; errors grow nonlinearly (often kilometers per day, predominantly along-track) with TLE age.
- **Coarse Time-Grid Screening**: At `step_seconds=60` and 14 km/s closing speed, a spacecraft moves 840 km between samples; minimum sampled distance can overestimate true TCA miss distance.
- **Unavailability of Covariance in CelesTrak GP/TLEs**: Without validated covariance, $P_c$ cannot be computed scientifically; OrbitGuard correctly reports `UNAVAILABLE` rather than fabricating $P_c$.
- **Encke Differential $J_2$ Assumptions**: Post-maneuver propagation assumes impulsive burns, non-maneuvering secondary objects, and negligible differential atmospheric drag between burn epoch and TCA.
- **Catalog Cap**: `MAX_OBJECTS_PER_RUN = 60` truncates large catalogs (`active`, `starlink`), so full-catalog screening is not performed.

---

## I. Runtime Test Results

| Check | Exact Command | Outcome | Notes / Environment |
|---|---|---|---|
| **Backend Test Suite** | `C:\Users\netca\AppData\Local\Python\bin\python.exe -m pytest orbitguard\backend -v` | **21 passed, 0 failed** (10.83 s) | Ran `test_conjunction.py` (5), `test_risk_scoring.py` (4), `test_scientific_extensions.py` (12). Live CelesTrak outage simulated via `monkeypatch`. |
| **Frontend Production Build** | `cd orbitguard\frontend; npm run build` | **Passed** (981 ms) | Vite 8.3.0 transformed 2287 modules; built `dist/assets/index-*.js` and `.css` cleanly. |
| **Live FastAPI Server Probe** | `uvicorn app.main:app --host 127.0.0.1 --port 8019` + `Invoke-RestMethod` | **Passed** | `/api/health` -> `ok` (`v0.1.0`); `/api/tles?use_sample_data=true` -> `3`; `POST /api/conjunctions/run` (`SAMPLE`) -> `2` events, `run_id` persisted; `/api/history/runs` -> `1`; missing `run_id` -> HTTP `404`. |
| **Live CelesTrak Fetch** | — | **NOT TESTED** | Sandbox blocks outbound network access to `celestrak.org`. |
| **Frontend `smoke.mjs` & Browser PDF/CSV** | — | **NOT TESTED** | `smoke.mjs` and interactive browser print/download dialogs were not executed in this audit pass. |

---

## J. Regression and Reliability Findings

1. **All 9 Original Backend Tests Pass**: Existing conjunction screening and risk-scoring tests remain green.
2. **Deduplication Edge Case**: `find_recent_duplicate_run` suppresses identical runs within 10 seconds, which prevents accidental double-click duplicates, though an explicit client-generated idempotency key would be cleaner for concurrent users.
3. **Frontend `smoke.mjs` Compatibility**: Existing DOM selectors (`.kpi-card`, `.initialize-button`, `.ledger-row`, `.flight-drawer`, etc.) were preserved in `App.jsx` and `FlightDrawer.jsx`, but `smoke.mjs` itself was not re-run after adding the CSV/PDF export buttons and `HistoryPanel`.

---

## K. Prioritized Next-Step Roadmap

### P0 — Critical Correctness, Reliability, or Data-Integrity Issues
- **Sub-step TCA Refinement**: Add parabolic or Brent/golden-section root-finding around the discrete `nanargmin` index in `conjunction.py` so miss distance and TCA are not limited by the 60 s grid.
- **Live CelesTrak & `smoke.mjs` E2E Verification**: Run `smoke.mjs` against a live backend with internet access and verify `celestrak.org` live ingestion and CSV/PDF browser downloads.

### P1 — Required Features for a Genuinely Functional OrbitGuard
- **CCSDS CDM Covariance Input (UI + Parser)**: Add a CDM JSON/KVN upload or covariance input form in `FlightDrawer.jsx` wired to `POST /api/probability/evaluate`.
- **Replace Stylized `RadarView` Coordinates**: Drive `RadarView` satellite positions from actual propagated TEME coordinates or clearly label it as a schematic.

### P2 — Scientific Validation and Advanced Orbital Analysis
- **SATCAT / DISCOS Spacecraft Dimensions**: Integrate physical cross-section/radius lookup so `combined_hard_body_radius_m` can use real spacecraft dimensions where published.
- **Spacecraft Propulsion & Mission Constraints**: Add optional dry mass, $I_{sp}$, max $\Delta v$, and burn-exclusion windows to `ManeuverAnalysisRequest`.

### P3 — Performance, Usability, and Polish
- **Spatial Pre-Filtering for Large Catalogs**: Add apogee/perigee altitude-band filtering in `conjunction.py` to raise or remove `MAX_OBJECTS_PER_RUN = 60`.
- **SSE / WebSocket Progress Stream**: Replace the timer-based progress bar in `App.jsx` with real backend stage progress.

---

## L. Final Assessment

1. **Which OrbitGuard features genuinely work today?**  
   TLE parsing/caching, SGP4 propagation, pairwise conjunction screening, 0–100 risk scoring, TLE age/provenance tracking, SQLite historical persistence & pair evolution comparison, 2D B-plane $P_c$ math (when covariance is supplied), RTN/Encke $J_2$ candidate maneuver evaluation with secondary screening, and CSV/JSON/printable-PDF report generation.
2. **Which features only appear to work in the UI?**  
   `RadarView`'s orbital geometry (stylized SVG paths/nodes, though callout text is real) and the loading progress bar percentage (indicative timer ramp).
3. **Which features still depend on assumptions?**  
   Opt-in parametric $P_c$ (`allow_assumed_sigma`), opt-in reference HBR (`allow_assumed_hbr`), and impulsive/constraint-free maneuver candidates (`MATHEMATICALLY_EVALUATED_ONLY`).
4. **Which features are scientifically incomplete?**  
   Sub-step TCA refinement, live covariance ingestion (TLEs lack covariance), and spacecraft propulsion/mass modeling.
5. **Is historical tracking genuinely persistent?**  
   Yes — backed by SQLite (`orbitguard_history.db`) across restarts, with zero synthetic history.
6. **Is maneuver analysis mathematically functional?**  
   Yes — it performs real RTN frame transforms, Encke two-body+$J_2$ RK4 propagation, closest-approach recalculation, and secondary conjunction screening, while appropriately disclaiming that it is not flight-ready.
7. **Is collision probability genuinely calculated and defensible?**  
   Yes when validated 3×3 covariances and HBR are provided (2D B-plane Gauss-Legendre integral); in TLE-only mode it is honestly reported as `UNAVAILABLE`.
8. **Is the application safe to demonstrate as a real orbital screening prototype?**  
   Yes — it clearly separates `LIVE`, `CACHE`, and `SAMPLE` modes, discloses stale TLEs, and refuses to fabricate $P_c$ or HBR.
9. **What are the next five highest-priority tasks?**  
   (1) Sub-step TCA refinement, (2) live CelesTrak + `smoke.mjs` runtime verification, (3) CCSDS CDM covariance upload in UI, (4) real coordinate projection in `RadarView`, (5) altitude-band spatial filtering to scale past 60 objects.
10. **What should be implemented next to improve correctness and reliability?**  
    Sub-step TCA interpolation in `conjunction.py` and executing `smoke.mjs` + live CelesTrak screening outside the offline sandbox.
