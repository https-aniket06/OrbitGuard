# OrbitGuard Phase 2 — Independent Verification & Scientific Correctness Report

**Verification Date:** 2026-12-26  
**Scope:** Independent source-code inspection, mathematical cross-checks, and runtime verification of all Phase 2 claims. No source code was modified during this verification.

---

## 1. Executive Summary

All 29 backend tests pass (`pytest -v`), the frontend production build compiles cleanly (`vite build`), and a live `uvicorn` runtime probe confirmed `/api/conjunctions/jobs`, `/api/orbits/positions`, and `/api/dimensions` work end-to-end in `SAMPLE` mode.

Independent mathematical and code inspection confirms that the Phase 2 algorithms are **genuinely implemented** (not mocked), **with specific scientific and edge-case limitations** that must be understood before relying on the system beyond a prototype/demonstration context:
- **Sub-step TCA refinement** reduced a 120 s coarse-grid crossing miss distance from `85.5683 km` (`t = 1440.00 s`) to `4.5677 km` (`t = 1454.3259 s`), matching an independent 0.1 s brute-force SGP4 scan (`4.5703 km` at `t = 1454.3000 s`). However, it only refines around the *single* global discrete `nanargmin` bracket.
- **CDM parser** correctly parses KVN/XML state vectors and RTN 3×3 covariances and rotates them into the inertial frame, but **does not check `COV_REF_FRAME`** (assuming RTN) and lists `ITRF` alongside inertial frames.
- **ESA DISCOSweb dimension lookup** is implemented in code (`lookup_discos` in `dimensions.py`) but **NOT TESTED** against the live ESA DISCOS API (no token / no outbound network in sandbox).
- **Frontend interactive UI flows** (`smoke.mjs`, browser CDM upload, radar time-scrubbing click behavior, CSV/PDF download) were **NOT TESTED** in a live browser during this verification pass.

---

## 2. Independent Verification Status

| Phase 2 Feature | Verification Status | Primary Evidence |
|---|---|---|
| **1. Sub-step TCA Refinement (Golden-Section SGP4)** | **VERIFIED WITH LIMITATIONS** | `conjunction.py` (`_refine_tca_golden_section`), `propagator.py` (`propagate_at_offset`), independent 0.1 s brute-force SGP4 comparison |
| **2. Real Orbital Radar Visualization (TEME X-Y)** | **VERIFIED WITH LIMITATIONS** | `Projection.jsx` (`RadarView`), `main.py` (`/api/orbits/positions`), `App.jsx`, live `uvicorn` `/api/orbits/positions` probe |
| **3. CCSDS CDM KVN/XML Parser & B-Plane $P_c$** | **VERIFIED WITH LIMITATIONS** | `cdm_parser.py` (`parse_and_evaluate_cdm`), `probability.py` (`compute_b_plane_pc`), `test_cdm_kvn_and_xml_evaluation`, `test_cdm_rejects_mismatched_frames_and_malformed_input` |
| **4. Spacecraft Dimension Lookup (SQLite + DISCOS)** | **PARTIALLY WORKING / DISCOS NOT TESTED** | `dimensions.py` (`save_operator_dimension`, `lookup_object_radius`, `lookup_discos`), live `uvicorn` `POST /api/dimensions` probe; live DISCOS untested |
| **5. Maneuver Feasibility Constraints & Tsiolkovsky** | **VERIFIED WITH LIMITATIONS** | `maneuver.py` (`analyze_avoidance_maneuvers`), `models.py` (`SpacecraftConstraints`), `test_maneuver_constraints_propellant_and_delta_v` |
| **6. Radial-Band Screening Prefilter** | **VERIFIED** | `conjunction.py` (`find_conjunctions`, `use_radial_prefilter=True`), `test_radial_prefilter_matches_unfiltered_results` |
| **7. Real Backend Job Progress & Cancellation** | **VERIFIED WITH LIMITATIONS** | `main.py` (`_JOBS`, `start_screening_job`, `get_screening_job`, `cancel_screening_job`), `test_screening_job_progress_lifecycle`, live `uvicorn` job probe |

---

## 3. Feature-by-Feature Findings

### 3.1 Sub-Step TCA Refinement (`propagator.py`, `conjunction.py`)
- **Verified**: `_closest_approach` finds `min_idx = int(np.nanargmin(distances))`, brackets `[t_{max(0, min_idx-1)}, t_{min(n-1, min_idx+1)}]`, and runs 28 Golden-Section iterations calling `propagate_at_offset` (real `sgp4` evaluation) for both objects. Relative velocity is recomputed at the refined TCA (`np.linalg.norm(va - vb)`).
- **Independent Reference Comparison** (TLEs `81001` vs `81002`, 120 s step):
  - Coarse grid: `t = 1440.00 s`, `miss = 85.5683 km`, `v_rel = 5.9639 km/s`
  - Refined Golden-Section: `t = 1454.3259 s`, `miss = 4.5677 km`, `v_rel = 5.9647 km/s`
  - Independent 0.1 s brute-force SGP4 scan: `t = 1454.3000 s`, `miss = 4.5703 km`
- **Limitation**: Only the single global discrete minimum bracket is refined. In a multi-day window with multiple crossings, a deeper sub-step minimum in a *different* 120 s bracket whose grid points happened to be slightly higher would not be refined.

### 3.2 Real Orbital Radar Visualization (`Projection.jsx`, `main.py`, `App.jsx`)
- **Verified**: `ConjunctionResponse.object_positions` is populated from `propagated[nid].positions_km[0]` (`main.py`), and `GET /api/orbits/positions` re-propagates archived TLEs at `t_offset_hours` via `propagate_at_offset`. `RadarView` scales Earth (`EARTH_RADIUS_KM = 6378.137`) and plots TEME $(x, y)$ positions (`toX`, `toY`) and event TCA coordinates (`position_a_km`), with `SAMPLE` vs `LIVE` explicitly shown.
- **Limitation**: The 2D equatorial ($X_{TEME}, Y_{TEME}$) projection collapses the $Z_{TEME}$ axis; two objects at high inclination can appear visually close in $(X, Y)$ while separated by thousands of kilometers in $Z$. `RadarView` does not display a Z-axis projection or an explicit "2D X-Y projection (Z collapsed)" disclaimer.

### 3.3 CCSDS CDM Parsing & Collision Probability (`cdm_parser.py`, `probability.py`)
- **Verified**: KVN and XML parsers extract `OBJECT1`/`OBJECT2` identifiers, `TCA`, `REF_FRAME`, state vectors, and RTN 3×3 covariance (`CR_R..CN_N`). Unit conversion (`m**2 -> km**2` by $10^{-6}$, `m -> km` by $10^{-3}$) is applied. Mismatched frames (`EME2000` vs `TEME`), malformed XML, non-PD covariances, and missing HBR (when `allow_assumed_hbr=False`) are rejected or return `UNAVAILABLE` $P_c$. RTN covariances are rotated via `rtn_to_teme_matrix(r, v)` before `compute_b_plane_pc` (32×64 Gauss-Legendre).
- **Findings / Limitations**:
  1. `cdm_parser.py` does **not** inspect `COV_REF_FRAME`; if a CDM provides covariance in `EME2000` instead of `RTN`, it would still apply `rtn_to_teme_matrix`.
  2. `_SUPPORTED_INERTIAL_FRAMES` includes `"ITRF"` (an Earth-fixed rotating frame) alongside inertial frames (`EME2000`, `GCRF`, `TEME`, `J2000`).
  3. Covariance is not propagated from a non-TCA epoch; the parser assumes CDM state & covariance are at `TCA` per standard CDM convention.

### 3.4 Spacecraft Dimension Lookup (`dimensions.py`, `main.py`)
- **Verified**: SQLite `spacecraft_dimensions` table registration (`POST /api/dimensions`), listing (`GET /api/dimensions`), and `lookup_object_radius` work at runtime and return `None` (`UNAVAILABLE`) for unknown NORAD IDs.
- **Not Tested**: `lookup_discos` (ESA DISCOSweb API) was inspected in code but **NOT TESTED** at runtime due to missing `ORBITGUARD_DISCOS_TOKEN` and offline sandbox. Also `lookup_discos` divides `maxSpan` by 2 as a spherical-equivalent radius approximation without checking `shape`/`xSectAvg`.

### 3.5 Maneuver Feasibility Constraints (`maneuver.py`, `models.py`)
- **Verified**: Candidates are evaluated across 6 RTN directions and discrete $\Delta v$ levels (`0.1..5.0 m/s`, capped by `max_delta_v_mps` if provided) using Encke differential two-body+$J_2$ RK4 propagation. Tsiolkovsky propellant consumption $\Delta m = m_0 (1 - e^{-\Delta v / (I_{sp} g_0)})$ is computed accurately when `spacecraft_mass_kg` and `thruster_isp_s` are supplied. Violations (`available_propellant_kg`, `max_delta_v_mps`, `min_lead_time_hours`, `max_lead_time_hours`, `burn_exclusion_windows`) mark `operational_feasibility = "INFEASIBLE_UNDER_CONSTRAINTS"`. Secondary conjunctions are screened against the catalog.
- **Limitation**: Discrete $\Delta v$ grid (`[0.1, 0.25, 0.5, 1.0, 2.0, 5.0]`) rather than continuous root-solving; if `max_delta_v_mps = 0.05`, it evaluates `0.05`, whereas if `max_delta_v_mps = 0.3`, it caps at `[0.1, 0.25]`.

### 3.6 Radial-Band Screening Prefilter (`conjunction.py`)
- **Verified**: Computes `(nanmin(||r||), nanmax(||r||))` per object and skips pairs where `rmin_a - rmax_b > threshold_km` or `rmin_b - rmax_a > threshold_km`. By the triangle inequality, $\|\mathbf{r}_a(t) - \mathbf{r}_b(t)\| \ge |\|\mathbf{r}_a(t)\| - \|\mathbf{r}_b(t)\||$, so no pair within `threshold_km` can be discarded. `test_radial_prefilter_matches_unfiltered_results` confirmed identical outputs on 21 multi-altitude objects.

### 3.7 Background Jobs & Real Progress (`main.py`, `App.jsx`, `ControlDeck.jsx`)
- **Verified**: `POST /api/conjunctions/jobs` spawns a daemon thread updating `_JOBS[job_id]` under `_JOBS_LOCK` with real stages (`FETCHING_TLES`, `PROPAGATING_SGP4` with `completed_items/total_items`, `SCREENING_AND_REFINING`, `RISK_AND_PROVENANCE`, `PERSISTING`, `COMPLETE`) and `DELETE /api/conjunctions/jobs/{job_id}` sets `threading.Event` to cancel between object propagations. Simulated `setTimeout` progress in `App.jsx` was completely removed.
- **Findings / Limitations**:
  1. `get_screening_job` returns the shared `ScreeningJobStatus` instance while `_run_job_thread` mutates it; returning `job.model_copy(deep=True)` under `_JOBS_LOCK` would eliminate any theoretical serialization race.
  2. `_JOBS` is in-memory only (not persisted across server restarts).
  3. Cancellation is checked during `PROPAGATING_SGP4`, not inside `find_conjunctions`.

---

## 4. Runtime Test Results & Regressions

- **Backend `pytest -v`**: **29 passed, 0 failed** in 12.79 s. No regressions in `test_conjunction.py` (5), `test_risk_scoring.py` (4), `test_scientific_extensions.py` (12), or `test_phase2_features.py` (8).
- **Frontend `npm run build`**: **Passed** in 1.09 s (`vite build`).
- **Live `uvicorn` Phase 2 Probe**: **Passed** (`JOB: COMPLETED PCT=100.0 EVENTS=2 POS=3`, `ORBIT_POS_T1: 3`, `DIM_REG: 25544=54.5`).
- **Not Executed**: Live `celestrak.org` fetch, live ESA DISCOSweb API, and `smoke.mjs` / interactive browser UI tests.

---

## 5. Critical Bugs, Risks & Prioritized Next-Step Roadmap

1. **P0 — `cdm_parser.py` `COV_REF_FRAME` Check & `ITRF` Handling**: Validate `COV_REF_FRAME == RTN` (or support inertial covariance directly without RTN rotation) and remove `ITRF` from `_SUPPORTED_INERTIAL_FRAMES` (or handle rotating-frame velocity properly).
2. **P1 — Multi-Crossing TCA Refinement**: Refine all local discrete minima below `2 * threshold_km` (or `max_step_travel_km`) rather than only the single global `nanargmin` bracket.
3. **P1 — Thread-Safe Job Snapshot Copy**: Return `job.model_copy(deep=True)` in `get_screening_job` and `cancel_screening_job`.
4. **P2 — `RadarView` Z-Axis Disclaimer / 3D View**: Add an explicit "2D TEME X-Y equatorial projection (Z-axis not shown)" note or dual X-Z view in `Projection.jsx`.
5. **P2 — Live Network E2E Verification**: Run `smoke.mjs` and live CelesTrak + DISCOSweb tests in a networked environment.
