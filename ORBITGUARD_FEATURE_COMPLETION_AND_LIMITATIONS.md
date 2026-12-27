# OrbitGuard — Feature Completion Audit & Limitations

**Date:** 2026-12-27  
**Repository:** `https://github.com/https-aniket06/OrbitGuard.git` (`main`)  
**Note on Source Document:** `OrbitGuard_Partial_Features_Implementation_Plan.md` is not present in the current repository tree; this permanent document audits all six previously partial/illustrative feature areas directly against the live codebase, tests, and verified outputs.

---

## 1. Executive Summary
All six previously partial or illustrative feature areas (Historical Tracking; $P_c$/Covariance/Confidence; Maneuver Evaluation; TLE Age & Provenance; Combined Hard-Body Radius; and Confidence Level) have been **genuinely implemented in backend and frontend code** with **zero synthetic history, zero fabricated $P_c$, and zero hardcoded `+1.20 m/s` / `+45.2 km` maneuver values**. All offline scientific, persistence, adversarial, and UI integration checks pass (**87 passed, 2 skipped** in `pytest`; **Vite build** & **Playwright E2E** passed with `0` console/page errors). External live feeds (`celestrak.org`, ESA DISCOSweb, IERS EOP, external LLM providers) and `N=14,000+` catalog screening remain unverified in this offline environment.

---

## 2. Feature-by-Feature Audit (Previous vs. Verified Current Status)

### Feature 1: Historical Conjunction Tracking
- **Previous Documented Status:** Partially illustrative / synthetic history (`Math.sin` / fabricated trends).
- **Current Verified Status:** **COMPLETE AND TESTED**
- **Relevant Source Modules:** `backend/app/history.py`, `backend/app/main.py` (`/api/history/*`), `frontend/src/components/HistoryPanel.jsx`, `frontend/src/exportUtils.js`.
- **Actual Implementation:** SQLite database (`orbitguard_history.db`) with `screening_runs`, `tle_snapshots`, `conjunction_events`, and `maneuver_analyses` tables (`PRAGMA foreign_keys = ON`, 10-second run deduplication). Stores `mode` (`LIVE` vs `SAMPLE`), `data_source`, TLE epochs, screening parameters, miss distance, relative velocity, TCA, risk score, and $P_c$ assessment. Pair evolution (`/api/history/compare`) compares real persisted runs and classifies `NEWLY_DETECTED`, `RECURRING`, `IMPROVING`, or `WORSENING`. Empty state shown when no runs exist.
- **Tests & Evidence:** `test_scientific_extensions.py::test_historical_persistence_and_api_end_to_end`, `test_trend_classification_and_deduplication`; Playwright E2E `HISTORY` tab verification; regex scan confirmed zero `Math.sin` or synthetic history generators in `frontend/src` or `backend/app`.
- **Scientific Assumptions:** Trends compare deterministic SGP4 screening outputs across runs (not operational CDM histories).
- **Remaining Limitations:** High-concurrency multi-writer SQLite locking under heavy parallel load is not stress-tested.
- **Additional Work Necessary:** None for research prototype scope.

### Feature 2: Collision Probability ($P_c$), Covariance, and Confidence
- **Previous Documented Status:** Missing $P_c$ / risk score conflation / unverified sharp-peak quadrature.
- **Current Verified Status:** **IMPLEMENTED WITH DOCUMENTED LIMITATIONS**
- **Relevant Source Modules:** `backend/app/probability.py`, `backend/app/risk_scoring.py`, `backend/app/cdm_parser.py`, `frontend/src/components/FlightDrawer.jsx`.
- **Actual Implementation:** Strictly separates 0–100 geometric `risk_score` (`70%` proximity + `30%` closing velocity) from statistical `collision_probability` (`Pc`). `compute_b_plane_pc` projects relative state and combined 3×3 covariance onto the encounter B-plane and integrates via 32×64 Gauss-Legendre polar quadrature, switching to a `12 * max(sigma_x, sigma_y)` interior-disk fast path (`Pc = 1.0`, tail $< 5.38 \times 10^{-32}$) or clipped `scipy.integrate.dblquad` when `R / min(sigma_x, sigma_y) > 10.0`. Rejects asymmetric, non-PD, singular, or `v_rel < 1e-6 km/s` inputs. Default TLE-only mode returns `Pc = None` (`UNAVAILABLE_COVARIANCE`). Optional parametric sensitivity (`allow_assumed_sigma=True`) is labeled `ASSUMED_PARAMETRIC_ONLY`. CCSDS CDM KVN/XML subset parser validates `COV_REF_FRAME`, rejects `ITRF`, and propagates 6×6 covariance via $J_2$ STM (`Q=0`).
- **Tests & Evidence:** `test_phase5_validation.py`, `test_phase6_validation.py`, `test_phase15_independent_validation.py`, `test_phase16_adversarial.py`, `test_phase16_1_pc_fast_path.py` (`11 passed` across isotropic, $10^6$:1 anisotropic, rotated, sharp-peak, `10-sigma` tail, and `cond=1e12`).
- **Scientific Assumptions:** Gaussian uncorrelated state errors, rectilinear encounter motion, spherical HBR, and `Q=0` in 6×6 STM.
- **Remaining Limitations:** TLEs lack covariance so live/sample TLE runs return `Pc = UNAVAILABLE` unless a CDM or opt-in sigma is provided; external `astropy`/`pyerfa` frame verification is unavailable offline.
- **Additional Work Necessary:** Optional future $Q \neq 0$ process noise and external SOFA/ERFA frame vector validation when networked.

### Feature 3: Collision Avoidance Maneuver Evaluation
- **Previous Documented Status:** Illustrative/static UI values (`+1.20 m/s`, `+45.2 km`, `Pc -> 0`).
- **Current Verified Status:** **IMPLEMENTED WITH DOCUMENTED LIMITATIONS**
- **Relevant Source Modules:** `backend/app/maneuver.py`, `backend/app/main.py` (`/api/maneuvers/analyze`, `/api/maneuvers/simulate`), `frontend/src/components/FlightDrawer.jsx`.
- **Actual Implementation:** Evaluates 6 RTN directions using Encke differential two-body+$J_2$ RK4 propagation (impulsive and finite-burn thrust integration) anchored to SGP4 at burn epoch. Computes $\Delta V$, lead time, post-maneuver TCA, miss distance, relative velocity, risk score, secondary catalog conjunctions, and optional Tsiolkovsky propellant (`SpacecraftConstraints`). `post_maneuver_pc` is computed **only** when valid covariance or explicit opt-in sigma exists. Trajectory simulation reports `DETERMINISTIC_SEPARATION_*` and labels every candidate `MATHEMATICALLY_EVALUATED_ONLY` or `CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY`. Source scan confirmed zero `+1.20` or `+45.2` hardcoded strings.
- **Tests & Evidence:** `test_scientific_extensions.py`, `test_phase2_features.py`, `test_phase4_validation.py`, `test_phase8_validation.py`, `test_phase10_readiness.py`, `test_phase15_independent_validation.py` (`4.427e-06 km` vs `DOP853` for 6 h impulsive burn; `2.179e-02 km` vs continuous `DOP853` for 2 h finite burn), `test_phase16_adversarial.py`, Playwright E2E.
- **Scientific Assumptions:** Two-body + $J_2$ differential dynamics; impulsive or constant-thrust RTN burn.
- **Remaining Limitations:** Omits atmospheric drag, solar radiation pressure, third-body gravity, attitude slewing latency, eclipse/power, and mission-ops constraints.
- **Additional Work Necessary:** None for research prototype; Special Perturbations force models needed for operational use.

### Feature 4: TLE Age and Data Provenance
- **Previous Documented Status:** Missing TLE age / silent sample fallback risk.
- **Current Verified Status:** **COMPLETE AND TESTED**
- **Relevant Source Modules:** `backend/app/tle_fetcher.py`, `backend/app/main.py` (`_enrich_events`), `backend/app/models.py` (`DataProvenance`, `EventProvenance`), `frontend/src/exportUtils.js`.
- **Actual Implementation:** Separately retains `epoch_iso` (parsed from TLE Line 1 columns 19–32 in UTC) and `retrieved_at_iso`. Calculates `tle_age_hours` from screening reference time to TLE epoch and flags `is_stale_tle` when `> 48.0 h` (`STALE_TLE_THRESHOLD_HOURS`). Strictly isolates `LIVE` (`celestrak_live` / `celestrak_cache`) from `SAMPLE` (`sample_tles.txt`): network/HTTP errors (`403`/`429`/timeout) raise `TLEFetchError` (HTTP 502) and never silently switch to `SAMPLE` data. Provenance and warnings appear in UI, JSON, CSV, and printable PDF exports.
- **Tests & Evidence:** `test_scientific_extensions.py` (`test_parse_tle_epoch_and_age`, `test_live_mode_never_falls_back_to_sample_on_network_error`, `test_sample_mode_is_explicitly_labeled`), `test_phase9_final.py::test_celestrak_rate_limit_and_timeout_raise_without_sample_fallback`; live CelesTrak test skipped offline (`HTTP 403`).
- **Scientific Assumptions:** Uses TLE Line 1 UTC epoch convention (`yy >= 57 -> 1900+yy`).
- **Remaining Limitations:** Live `celestrak.org` retrieval is unverified in the offline sandbox (`SKIPPED`).
- **Additional Work Necessary:** Run live CelesTrak test in a networked environment.

### Feature 5: Combined Hard-Body Radius (HBR)
- **Previous Documented Status:** Assumed/untracked spacecraft size.
- **Current Verified Status:** **IMPLEMENTED WITH DOCUMENTED LIMITATIONS**
- **Relevant Source Modules:** `backend/app/probability.py` (`resolve_combined_hard_body_radius`), `backend/app/dimensions.py`, `backend/app/cdm_parser.py`.
- **Actual Implementation:** Resolves HBR from SQLite operator-supplied dimensions (`spacecraft_dimensions`), optional ESA DISCOSweb lookup (`ORBITGUARD_DISCOS_TOKEN`), or CDM `HARD_BODY_RADIUS` via `SUM_OF_RADII` or `RSS`. Unknown dimensions remain `None` (`UNAVAILABLE`) unless `allow_assumed_hbr=True` (explicitly marked `hard_body_radius_is_assumed=True` at `10.0 m`). Never invents dimensions from satellite names.
- **Tests & Evidence:** `test_scientific_extensions.py::test_combined_hard_body_radius_conventions`, `test_phase2_features.py::test_spacecraft_dimension_registration_and_lookup`; `test_live_esa_discos_lookup_when_configured` skipped (`ORBITGUARD_DISCOS_TOKEN` unset).
- **Scientific Assumptions:** Spherical combined HBR (`R_A + R_B` or `sqrt(R_A^2 + R_B^2)`).
- **Remaining Limitations:** Live ESA DISCOSweb API is **UNVERIFIED** without token; attitude-dependent cross-section is not modeled.
- **Additional Work Necessary:** Verify ESA DISCOSweb with a valid token when available.

### Feature 6: Confidence Level
- **Previous Documented Status:** Risk of decorative high-confidence badges or arbitrary percentages.
- **Current Verified Status:** **COMPLETE AND TESTED**
- **Relevant Source Modules:** `backend/app/probability.py`, `backend/app/models.py` (`ProbabilityAssessment.confidence_level`, `confidence_methodology`), `frontend/src/components/FlightDrawer.jsx`.
- **Actual Implementation:** Confidence is a reproducible qualitative classification (`UNAVAILABLE`, `LOW — Geometric TLE screening only`, `LOW — Parametric sensitivity only`, `MODERATE-HIGH — Derived from supplied 3x3 position covariances`) accompanied by `confidence_methodology` and `limitations`—never an arbitrary percentage. Kept distinct from `data_quality_status` (`GOOD` vs `STALE_TLE_DATA`) and `uncertainty_status`.
- **Tests & Evidence:** Verified in `test_scientific_extensions.py`, `test_phase10_readiness.py`, and Playwright E2E `FlightDrawer` inspection.
- **Scientific Assumptions:** Qualitative tiering tied to presence/validity of covariance and HBR.
- **Remaining Limitations:** Does not compute a quantitative epistemic confidence interval on $P_c$.
- **Additional Work Necessary:** None.

---

## 3. Real vs. Synthetic vs. Assumed vs. Unavailable Outputs

| Output | Classification | Condition |
|---|---|---|
| Miss distance, TCA, relative velocity, TEME positions | **REAL** (SGP4 on `LIVE` CelesTrak or `SAMPLE` fixture) | Clearly badged `LIVE` or `SAMPLE` |
| 0–100 Risk Score & Urgency | **REAL HEURISTIC** | Deterministic 70/30 proximity/velocity index (`≠ Pc`) |
| Collision Probability ($P_c$) in TLE-only runs | **UNAVAILABLE** (`None`) | Returned when covariance/HBR absent |
| Collision Probability ($P_c$) from CDM / valid 3×3 cov | **REAL CALCULATION** | 2D B-plane Gauss-Legendre / `dblquad` |
| Parametric $P_c$ (`allow_assumed_sigma=True`) | **ASSUMED** | Explicitly labeled `ASSUMED_PARAMETRIC_ONLY` |
| Maneuver $\Delta V$, separation, secondary screening | **DETERMINISTIC SIMULATION** | Encke $J_2$ RK4 (`NOT_FLIGHT_READY`) |
| Historical trends (`IMPROVING` / `WORSENING`) | **REAL** | Computed solely from SQLite-persisted runs |

---

## 4. Verification Summary (Executed in This Audit)
- **Backend `pytest orbitguard\backend -v`:** **87 passed, 2 skipped, 1 warning in 56.83s** (skipped: `test_live_celestrak_ingestion_when_online`, `test_live_esa_discos_lookup_when_configured`).
- **Frontend `npm run build`:** **Passed** (`807ms`, `2288` modules).
- **Playwright E2E (`e2e_phase13.py`):** **Passed** (`PHASE13_E2E_PASS: health=ok, rows=1, console_errors=0, page_errors=0`).

---

## 5. External Dependencies & Remaining Work
- **Unverified External Integrations:** Live CelesTrak (`HTTP 403` offline), ESA DISCOSweb (`ORBITGUARD_DISCOS_TOKEN` unset), live IERS EOP (`ORBITGUARD_EOP_PATH` unset), external LLM provider (`ORBITGUARD_LLM_API_KEY` unset), `astropy`/`pyerfa` external frame vectors (not installed offline).
- **Remaining Engineering Work:** Vectorize/parallelize spatial hashing if `N=14,000+` real-time screening is required; run live integration tests in a networked environment with credentials.
- **Remaining Research Work:** Special Perturbations (drag + SRP) propagation, $Q \neq 0$ process-noise covariance propagation, and Space-Track operational CDM benchmarking.

---

## 6. Operational Readiness Classification & Completion Checklist
- **Classification:** **Benchmark-Validated Research Prototype — RELEASE READY WITH DOCUMENTED LIMITATIONS** (NOT operationally certified, NOT flight-ready).
- [x] Real SQLite historical persistence; zero synthetic history
- [x] Strict `Risk Score ≠ Pc` and `UNAVAILABLE` disclosure without covariance
- [x] Sharp-peak & anisotropic B-plane $P_c$ verified against `scipy.integrate.dblquad`
- [x] Real Encke $J_2$ maneuver analysis & trajectory simulation (zero hardcoded values)
- [x] Strict `LIVE` vs `SAMPLE` provenance, UTC TLE age, and `> 48 h` stale warnings
- [x] Traceable HBR and qualitative confidence disclosures
- [x] Full regression suite (`87 passed, 2 skipped`), Vite build, and Playwright E2E verified
