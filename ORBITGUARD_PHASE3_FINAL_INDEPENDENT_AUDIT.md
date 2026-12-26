# OrbitGuard Phase 3 — Final Independent Verification & Scientific Audit

**Audit Date:** 2026-12-26  
**Auditor Role:** Independent Verification & Scientific Audit (no source code modified during audit).

---

## A. Executive Summary

OrbitGuard Phase 3 has been independently audited across source code, mathematical logic, concurrency safety, backend tests, frontend production build, and live headless Chromium (Playwright) end-to-end execution.

**Audit Verdict:** **Scientifically strengthened prototype**.  
- All **36 offline backend tests pass** (with 2 live external API tests cleanly **skipped** due to offline sandbox / missing `ORBITGUARD_DISCOS_TOKEN`).
- The **Vite production build** passes (`vite build`, 2287 modules, 3.71 s).
- **Live headless Playwright verification** against `uvicorn` + `vite` confirmed dashboard startup (`SYSTEM NOMINAL`), sample-mode screening, real 2D TEME radar disclaimer, `FlightDrawer`, CDM validation error display, and 6-candidate maneuver analysis.
- **Unresolved scientific/engineering limitations remain** (documented in Sections C, D, F, and G), so OrbitGuard is **not** flight-ready or operationally validated.

---

## B. Report vs. Code Comparison

| Claim in `ORBITGUARD_PHASE3_VERIFICATION_REPORT.md` | Independent Audit Status | Evidence |
|---|---|---|
| `cdm_parser.py` inspects `COV_REF_FRAME` and rejects `ITRF` | **VERIFIED** | `cdm_parser.py`: `_SUPPORTED_INERTIAL_FRAMES = {"EME2000", "GCRF", "TEME", "J2000"}`; explicit `ITRF` rejection in `REF_FRAME` & `COV_REF_FRAME`; `RTN` vs inertial Cartesian validation |
| `_find_local_minima_indices` & `GOLDEN_SECTION_MULTI_MINIMA_SGP4` handle multiple local minima | **VERIFIED WITH LIMITATIONS** | `conjunction.py`: detects interior & boundary minima, collapses flat plateaus, refines up to 12 brackets within `reach_margin_km` |
| Thread-safe `_JOBS` snapshots & `_VALID_JOB_TRANSITIONS` | **VERIFIED WITH LIMITATIONS** | `main.py`: `_JOBS_LOCK`, `_transition_job_locked`, `model_copy(deep=True)` on `start/get/cancel`; `_JOBS` still unbounded in memory |
| `RadarView` displays 2D Z-axis disclaimer & Z coordinates | **VERIFIED** | `Projection.jsx`: `.radar-disclaimer` banner, `Z=...` tooltips, `3D MISS` / `Z_A` / `ΔZ` callout |
| 36 backend tests pass, 2 skipped, `vite build` passes | **VERIFIED** | Re-executed `pytest -v` (**36 passed, 2 skipped**) and `npm run build` (**3.71 s**) |
| Browser smoke tests not executed | **SUPERSEDED (NOW VERIFIED VIA PLAYWRIGHT)** | Executed live headless Chromium Playwright E2E against `uvicorn` + `vite` |

---

## C. Scientific Correctness

1. **CDM Covariance Handling (`cdm_parser.py`, `maneuver.py`, `probability.py`)**:
   - `COV_REF_FRAME` is mandatory whenever covariance keys are present; `ITRF` is rejected in both `REF_FRAME` and `COV_REF_FRAME`.
   - `rtn_to_teme_matrix(r, v)` produces a right-handed orthonormal basis ($\max|R^T R - I| = 0.0$, $\det(R) = 1.0$) with $R = \hat{r}$, $N = \widehat{r \times v}$, $T = N \times R$, and rotates RTN covariance via $C_{inertial} = R C_{RTN} R^T$ before positive-definite validation and 2D B-plane Gauss-Legendre $P_c$ integration.
   - **Limitation**: If a CDM declares `EME2000`/`GCRF`/`J2000` (not `TEME`), OrbitGuard treats it as a consistent inertial frame within the CDM itself, which is valid for standalone `POST /api/cdm/evaluate` (both objects in the same frame) but would require frame-epoch precession/nutation conversion if mixed directly with SGP4 `TEME` states.
2. **Multi-Local-Minima TCA Refinement (`conjunction.py`, `propagator.py`)**:
   - `_find_local_minima_indices` handles flat plateaus (`flat: [0, 2]`), boundary minima (`boundary: [0, 3]`), and multiple valleys.
   - Refines up to 12 brackets within `max(50.0, 16.0 * dt_step)` km of the global discrete minimum using 28 Golden-Section SGP4 steps (`propagate_at_offset`).
   - **Limitation**: Assumes unimodality within each 2-step bracket `[t_{i-1}, t_{i+1}]` and does not guarantee global optimality if >12 candidate brackets exist or if an entire crossing occurs between two samples outside `reach_margin_km`.
3. **Distinction of Outputs**:
   - Geometric screening (`conjunction.py`), statistical collision probability (`probability.py`, `None` when covariance/HBR absent), heuristic 0–100 risk score (`risk_scoring.py`), and mathematical maneuver evaluation (`maneuver.py`) remain strictly separated.

---

## D. Engineering Reliability

- **Background Jobs (`main.py`)**: `_VALID_JOB_TRANSITIONS` enforces `QUEUED -> {RUNNING, CANCELLED}` and `RUNNING -> {COMPLETED, FAILED, CANCELLED}` under `_JOBS_LOCK`. Returned `ScreeningJobStatus` objects are deep-copied (`model_copy(deep=True)`).
- **Limitations**: `_JOBS` and `_JOB_CANCEL_FLAGS` are in-memory dicts without TTL eviction (unbounded growth over long uptimes) and do not survive server restarts; cancellation is checked between SGP4 object propagations, not inside `find_conjunctions`.

---

## E. Test Results

| Suite / Check | Result | Runtime / Details |
|---|---|---|
| **Backend `pytest -v`** | **36 passed, 2 skipped, 0 failed** (1 warning) | 37.67 s (`anyio` pytest 10 deprecation warning). Live CelesTrak & ESA DISCOS tests skipped cleanly (offline sandbox / no `ORBITGUARD_DISCOS_TOKEN`). |
| **Frontend `npm run build`** | **Passed** | 3.71 s (`vite build`, 2287 modules). |
| **Scientific Math Probe** | **Passed** | Verified `_find_local_minima_indices` flat/boundary cases and `rtn_to_teme_matrix` orthonormality (`err=0.0, det=1.0`). |
| **Playwright Headless Chromium E2E** | **Passed** | Live `uvicorn :8000` + `vite :5173`: `status=SYSTEM NOMINAL`, `rows=1`, `man_cards=6`, `disclaimer=True`, `cdm_err='Malformed CDM XML: no element found: line 1, column 13'`, `console_errors=1` (expected HTTP 400 from invalid CDM test). |
| **Live External APIs (CelesTrak / DISCOS)** | **SKIPPED** | Sandbox blocks outbound network; `ORBITGUARD_DISCOS_TOKEN` unset. |

---

## F. Remaining Limitations

1. Live CelesTrak ingestion and ESA DISCOSweb API parsing remain unverified against live external servers in this offline environment.
2. In-memory `_JOBS` lacks TTL cleanup/eviction and persistence across restarts.
3. No sub-step root-finding across >12 local minima or cross-frame `TEME <-> GCRF` transformation when mixing TLEs with `EME2000` CDMs.
4. Maneuver engine does not model finite burn duration, attitude slewing, or differential drag.

---

## G. Severity Classification

- **P0 (Critical):** None identified in offline/verified scope.
- **P1 (Major):** Live external API verification (`celestrak.org`, ESA DISCOSweb) remains unexecuted due to offline sandbox.
- **P2 (Important):** `_JOBS` in-memory dict has no TTL eviction; `cdm_parser.py` assumes `State` & `Covariance` are already at `TCA` and in the same inertial frame without `TEME <-> GCRF` conversion.
- **P3 (Minor):** `frontend/smoke.mjs` relies on `jsdom` which is not listed in `frontend/package.json` (Playwright Python was used instead).

---

## H. Recommended Next Phase

1. Execute `test_live_celestrak_ingestion_when_online` and `test_live_esa_discos_lookup_when_configured` in a networked environment with a DISCOS token.
2. Add bounded TTL eviction for completed `_JOBS` entries in `main.py`.
3. Add optional `TEME <-> GCRF` frame transformation (e.g., via `astropy` or IAU-76/FK5) if CDM inertial states are later combined directly with SGP4 TLE trajectories.

---

## I. Readiness Assessment

**Classification:** **Scientifically strengthened prototype**

OrbitGuard preserves strict scientific honesty (`UNAVAILABLE` $P_c$/HBR when inputs are missing, explicit `SAMPLE` vs `LIVE` provenance, validated RTN/inertial CDM covariance frames, multi-minima SGP4 TCA refinement, thread-safe job progress, and 2D radar Z-axis disclosure). It is suitable for technical demonstration and research prototyping, and is **not** operationally certified or flight-ready for real spacecraft collision avoidance decisions.
