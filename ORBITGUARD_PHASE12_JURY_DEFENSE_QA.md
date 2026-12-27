# OrbitGuard Phase 12 — Skeptical Jury Defense Q&A (30 Questions)

Each entry includes: **(1) Why the jury asks**, **(2) Honest concise answer**, **(3) OrbitGuard evidence**, **(4) What remains unverified**, and **(5) Follow-up challenge**.

---

## Orbital Mechanics & Propagation

### Q1. Why use SGP4 instead of a high-precision Cowell/numerical propagator?
1. **Why**: SGP4 is simplified general perturbations; juries test whether you understand TLE compatibility.
2. **Answer**: TLEs are mean Brouwer/Kozai elements specifically fitted to SGP4/SDP4; propagating a TLE with a numerical Cowell force model without converting mean-to-osculating elements introduces systematic error.
3. **Evidence**: `backend/app/propagator.py` uses `sgp4.api.Satrec` + `sgp4_array`; `test_phase5_validation.py` verifies `< 1e-12 km` consistency across LEO/MEO/GEO/HEO/SSO.
4. **Unverified**: Independent Vallado test-vector suite comparison against a non-`sgp4` SGP4 implementation; `DOP853` short-arc comparison (`< 15 km` over 10 min) reflects unmodeled $J_3/J_4/B^*$ drag.
5. **Follow-up**: *How quickly does SGP4 error grow?* Beyond 48–72 hours, LEO TLE errors can reach kilometers; OrbitGuard flags TLEs >48 h old (`STALE_TLE_THRESHOLD_HOURS`).

### Q2. Can your 60-second time step miss a fast head-on conjunction between samples?
1. **Why**: At 14 km/s closing speed, objects move 840 km in 60 s.
2. **Answer**: Coarse-grid misses are refined using Golden-Section SGP4 over all plausible local minima, and prefilters pad by `substep_reach_km = max(50.0, 12.0 * dt_step)`.
3. **Evidence**: `conjunction.py` (`_find_local_minima_indices`, `_refine_tca_golden_section`), verified in `test_phase3_corrections.py` against a high-res SGP4 scan (`4.5677 km` vs `4.5703 km`, whereas coarse grid was `85.57 km`).
4. **Unverified**: Guaranteeing global minima if `dt_step` is so huge (e.g., >10 min) that multiple orbital revolutions occur inside one step.
5. **Follow-up**: *What if two local minima sit inside one 2-step bracket?* Golden-Section assumes unimodality per bracket, so a narrow double-dip inside `[t_{i-1}, t_{i+1}]` could converge to only one of the two dips.

### Q3. Why does your radial-band + 3D AABB prefilter not drop real conjunctions?
1. **Why**: Prefilters can introduce false negatives.
2. **Answer**: Radial bounds `[r_min, r_max]` and 3D AABB `[min_xyz, max_xyz]` are global envelopes over the propagated trajectory; if two envelopes are separated by `> threshold_km` everywhere, Euclidean distance cannot be `<= threshold_km`.
3. **Evidence**: `conjunction.py:392-402`; equivalence verified in `test_phase2_features.py`, `test_phase6_validation.py`, `test_phase9_final.py`, and Phase 12 `N=60, 120, 250` runs.
4. **Unverified**: Equivalence at `N=14,000` has not been benchmarked.
5. **Follow-up**: *What if `positions_km` contains NaNs from decayed TLEs?* Objects with all-NaN radii are safely skipped (`np.isnan(rmin)`), and partial NaNs use `nanmin`/`nanmax`.

### Q4. Why filter out pairs closer than 0.5 km (`MIN_MEANINGFUL_DISTANCE_KM`)?
1. **Why**: Looks like hiding the closest—and most dangerous—events!
2. **Answer**: In CelesTrak `stations` groups, docked modules (e.g., Crew Dragon / Progress docked to ISS) share near-identical orbits (`< 0.5 km`), flooding the alert board with false alarms.
3. **Evidence**: `config.py:56` (`MIN_MEANINGFUL_DISTANCE_KM = 0.5`), `conjunction.py:418`.
4. **Unverified**: A genuine ultra-close conjunction `< 0.5 km` between two undocked satellites would also be filtered out by this threshold.
5. **Follow-up**: *Should that be configurable or flagged instead of dropped?* Yes—in operational use, docked/co-located vehicles should be filtered by NORAD/mission metadata rather than a blind 0.5 km cutoff.

---

## Collision Probability & Uncertainty

### Q5. Why is Collision Probability (`Pc`) `UNAVAILABLE` for live CelesTrak TLE runs?
1. **Why**: Most hackathon projects show a fake percentage anyway.
2. **Answer**: Public CelesTrak TLEs do not include state covariance matrices or spacecraft dimensions. Computing $P_c$ without covariance requires inventing uncertainty, which is scientifically invalid.
3. **Evidence**: `probability.py` returns `collision_probability=None` (`UNAVAILABLE`) unless validated 3×3 covariances or explicit opt-in `allow_assumed_sigma=True` are provided; verified in `test_scientific_extensions.py`.
4. **Unverified**: Live operator covariance feeds (e.g. Space-Track CDMs) are not automatically ingested without manual upload/paste.
5. **Follow-up**: *Then what is the 0–100 Risk Score?* A deterministic geometric prioritization heuristic (`70%` proximity + `30%` relative speed), explicitly distinguished from $P_c$ in UI, exports, and AI explanations.

### Q6. How is your 2D B-plane $P_c$ computed and validated?
1. **Why**: Numerical quadrature can fail on anisotropic/ill-conditioned covariances.
2. **Answer**: Projects 3D relative position and combined 3×3 covariance onto the encounter plane perpendicular to $\mathbf{v}_{\text{rel}}$, diagonalizes the 2×2 covariance, and integrates via 32×64 Gauss-Legendre polar quadrature.
3. **Evidence**: `probability.py:67-136`; matches analytical isotropic formula (`rel_err = 4.01e-14`) and independent `scipy.integrate.dblquad` (`rel < 1e-4`) in `test_phase5_validation.py` and `test_phase6_validation.py`.
4. **Unverified**: Assumes rectilinear relative motion during encounter (breaks down for very slow, long-duration GEO/co-orbital encounters where relative velocity approaches zero).
5. **Follow-up**: *What happens if `v_rel < 1e-6 km/s`?* `compute_b_plane_pc` explicitly rejects singular encounters with an error message rather than dividing by zero.

### Q7. How do you handle covariance matrices that are asymmetric or non-positive-definite?
1. **Why**: Numerical or malformed CDMs can produce invalid covariances.
2. **Answer**: `validate_covariance_matrix` checks shape `(3, 3)`, finiteness, symmetry (`rtol=1e-6, atol=1e-9`), and positive-definiteness via `np.linalg.eigvalsh`, rejecting invalid matrices.
3. **Evidence**: `probability.py:39-64`, tested in `test_scientific_extensions.py::test_covariance_validation_rejects_bad_matrices`.
4. **Unverified**: Does not repair near-singular PSD matrices (e.g., rank-deficient covariance); it strictly rejects them.
5. **Follow-up**: *Do you assume both objects' covariances are uncorrelated?* Yes—`cov_combined = cov_a + cov_b` assumes statistical independence.

### Q8. How do you compute Combined Hard-Body Radius (HBR) without guessing spacecraft size?
1. **Why**: $P_c$ scales roughly with $R_{\text{HBR}}^2$.
2. **Answer**: Uses operator-supplied/SQLite dimensions (`dimensions.py`), optional ESA DISCOSweb lookup, or CDM `HARD_BODY_RADIUS` via `SUM_OF_RADII` or `RSS`. Unknown dimensions remain `UNAVAILABLE` unless `allow_assumed_hbr=True`.
3. **Evidence**: `probability.py:139-175`, `dimensions.py`, `test_phase2_features.py`.
4. **Unverified**: Live ESA DISCOSweb API could not be tested because `ORBITGUARD_DISCOS_TOKEN` is unset.
5. **Follow-up**: *What if a satellite has large deployable solar arrays?* Spherical HBR is a standard conservative simplification; orientation-dependent cross-section is not modeled.

---

## Coordinate Frames, EOP & CCSDS CDM

### Q9. What happens if someone uploads a CDM with `COV_REF_FRAME = ITRF` or missing frame metadata?
1. **Why**: Rotating Earth-fixed covariances cannot be directly plugged into an inertial B-plane integral.
2. **Answer**: OrbitGuard explicitly rejects `ITRF` and missing/unsupported `COV_REF_FRAME` values with a `CDMParseError` (HTTP 400/422), refusing silent frame reinterpretation.
3. **Evidence**: `cdm_parser.py:156-206`, verified in `test_phase3_corrections.py`.
4. **Unverified**: Full CCSDS 508.0-B-1 schema compliance (OrbitGuard implements a validated KVN/XML subset).
5. **Follow-up**: *What frames ARE supported?* `RTN`, `TEME`, `J2000`, `EME2000`, and `GCRF`.

### Q10. How accurate are your `TEME <-> J2000 <-> GCRF` frame transformations?
1. **Why**: Round-trip orthogonality doesn't prove physical accuracy against IAU standards.
2. **Answer**: `frames.py` implements IAU-76/FK5 precession, 1980 nutation, and GCRF-J2000 bias, plus optional EOP CSV loading (`UT1-UTC`, `xp`, `yp`) for terrestrial `ITRF <-> TEME` rotation.
3. **Evidence**: `frames.py`, `test_phase4_validation.py`, `test_phase8_validation.py` (`itrf_to_teme_matrix` + linear EOP interpolation).
4. **Unverified**: External validation against IERS/Astropy/SOFA reference vectors and live IERS EOP retrieval; inertial conversions still approximate `TT = UTC + 69.184 s` and neglect $dQ/dt$ (`~1e-12 rad/s`).
5. **Follow-up**: *Do you silently extrapolate EOP outside the table's MJD range?* No—`get_eop_for_epoch` returns `EOP_OUT_OF_RANGE` and refuses silent extrapolation.

### Q11. What if a CDM's covariance epoch (`COV_EPOCH`) differs from TCA?
1. **Why**: Propagating 3×3 position-only covariance forward in time is mathematically invalid without velocity correlations.
2. **Answer**: If full 6×6 covariance is present, OrbitGuard propagates it via a linearized two-body+$J_2$ STM ($\Phi C_0 \Phi^T$, zero process noise). If only 3×3 covariance is given off-TCA, it refuses and returns `UNSUPPORTED_COVARIANCE_EPOCH`.
3. **Evidence**: `cdm_parser.py:454-537`, tested in `test_phase4_validation.py` and `test_phase5_validation.py`.
4. **Unverified**: Process noise ($Q = 0$) causes uncertainty underestimation over long arcs; STM linearization breaks down for large perturbations (demonstrated at 50 km in `test_phase6_validation.py`).
5. **Follow-up**: *How long is the safe propagation limit?* State propagation >72 h from TCA is rejected (`cdm_parser.py:434`).

---

## Maneuver Analysis & Simulation

### Q12. How does your avoidance maneuver propagation work?
1. **Why**: Simple Keplerian impulses ignore $J_2$ nodal/apsidal drift.
2. **Answer**: `maneuver.py` uses Encke-style differential Cowell RK4 (two-body + $J_2$, 15 s max substep) anchored to the SGP4 baseline state at burn epoch, supporting impulsive and finite-burn thrust integration.
3. **Evidence**: `maneuver.py:62-150`, tested in `test_scientific_extensions.py` and `test_phase4_validation.py`.
4. **Unverified**: Atmospheric drag, solar radiation pressure, third-body gravity, and attitude slew latency are not modeled.
5. **Follow-up**: *Do you check if an avoidance maneuver causes a new collision?* Yes—`analyze_avoidance_maneuvers` screens the post-maneuver trajectory against the rest of the catalog for secondary conjunctions.

### Q13. Can your maneuver simulator claim "maneuver success probability"?
1. **Why**: A bigger miss distance doesn't guarantee lower $P_c$ if the maneuver moves along an uncertainty axis or lacks covariance.
2. **Answer**: No. OrbitGuard reports `deterministic_outcome` (e.g., `DETERMINISTIC_SEPARATION_INCREASED`), keeps `post_maneuver_pc` as `UNAVAILABLE` without covariance, and labels results `MATHEMATICALLY_EVALUATED_ONLY` / `CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY`.
3. **Evidence**: `maneuver.py`, `test_phase10_readiness.py::test_maneuver_simulation_edge_cases`.
4. **Unverified**: Operational feasibility (tank geometry, thruster duty cycle, ground-station pass windows).
5. **Follow-up**: *What if the user requests a lead time longer than TCA?* It clamps to assessment start and appends an explicit limitation note.

### Q14. What does your Tsiolkovsky propellant calculation assume?
1. **Why**: Missing spacecraft mass or $I_{sp}$ shouldn't be silently invented.
2. **Answer**: Propellant mass $\Delta m = m_0 (1 - e^{-\Delta V / (I_{sp} g_0)})$ is computed only when `SpacecraftConstraints` (wet mass, $I_{sp}$, max $\Delta V$) are supplied; otherwise propellant stays `None`.
3. **Evidence**: `maneuver.py`, `test_phase2_features.py::test_maneuver_constraints_propellant_and_delta_v`.
4. **Unverified**: Burn-efficiency losses and station-keeping budget interactions.
5. **Follow-up**: *How are excessive $\Delta V$ inputs handled?* Pydantic rejects `delta_v_mps > 50` with HTTP 422 (`test_phase10_readiness.py`).

---

## Grounded Aerospace AI Assistant

### Q15. How do you prevent the AI Assistant from hallucinating orbital numbers or $P_c$?
1. **Why**: LLMs frequently fabricate probabilities and telemetry.
2. **Answer**: By default, `assistant.py` runs a deterministic rule-based explainer reading only the backend JSON (`ConjunctionEvent`, `DataProvenance`, `ManeuverAnalysisResponse`, `ManeuverSimulationResponse`). Optional external LLM enrichment is env-gated (`ORBITGUARD_LLM_API_KEY`) and receives a strict JSON-only system prompt.
3. **Evidence**: `assistant.py`, `test_phase9_final.py`, `test_phase10_readiness.py` (verifying prompt-injection refusal).
4. **Unverified**: If an external LLM key *is* enabled, an external model could still ignore system-prompt instructions because `assistant.py:217` assigns `base.answer = content` without post-output numeric verification.
5. **Follow-up**: *That's a real caveat—how would you harden the external LLM path?* Add a post-generation regex/JSON verifier comparing any emitted numbers/Pc strings against the backend context before returning.

---

## Scalability, Reliability & Data Provenance

### Q16. Can OrbitGuard screen the entire 14,000+ active satellite catalog in real time?
1. **Why**: Benchmarks often get overstated.
2. **Answer**: No—not yet. Interactive API runs are capped at `MAX_OBJECTS_PER_RUN = 60`. Offline benchmarks reached `N=1,000` in `147.282 s` (Phase 8) and `N=250` in `1.160 s` (Phase 12). `N=14,000` is unverified.
3. **Evidence**: `config.py:59`, `ORBITGUARD_PHASE12_PERFORMANCE_AND_SCALABILITY_AUDIT.md`.
4. **Unverified**: `use_spatial_hash=True` runtime and memory profile at `N=14,000`.
5. **Follow-up**: *Why did spatial hashing run slower than AABB at `N=250`?* Pure-Python per-timestep dictionary construction overhead (`1.286 s` vs `0.935 s`).

### Q17. What happens if CelesTrak is down or rate-limits (`HTTP 429`) during a `LIVE` run?
1. **Why**: Silent fallback to sample data can deceive operators.
2. **Answer**: `tle_fetcher.py` retries once on timeout, raises `TLEFetchError` (HTTP 502) on 429/403/network failure, and **never** silently substitutes `SAMPLE` data.
3. **Evidence**: `tle_fetcher.py:107-134`, `test_phase9_final.py`, `test_scientific_extensions.py`.
4. **Unverified**: Live `celestrak.org` connectivity in this offline sandbox (returned HTTP `403`; live test `SKIPPED`).
5. **Follow-up**: *How do you demo if the venue Wi-Fi fails?* Toggle `USE OFFLINE DEMO DATA` (`SAMPLE` mode), which explicitly badges `SAMPLE` across header, radar, provenance, and SQLite.

### Q18. Are background screening jobs thread-safe and leak-free?
1. **Why**: FastAPI background threads + shared dicts can race or leak memory.
2. **Answer**: Jobs use `_JOBS_LOCK`, validated state transitions (`_VALID_JOB_TRANSITIONS`), deep-copied status snapshots, cooperative cancellation (`cancel_event`), and TTL/max-retention eviction (`3600 s`, `100` jobs).
3. **Evidence**: `main.py`, `test_phase3_corrections.py`, `test_phase4_validation.py`, `test_phase6_validation.py`.
4. **Unverified**: In-memory job dict does not survive multi-worker (`--workers > 1`) deployments or server restarts (though completed screening runs *do* persist to SQLite).
5. **Follow-up**: *Can a cancelled job overwrite its status to COMPLETED?* No—`_transition_job_locked` enforces valid state transitions.

### Q19. Could the 2D TEME Orbital Radar mislead users into thinking two satellites are colliding?
1. **Why**: High-inclination orbits crossing in X-Y can be thousands of km apart in Z.
2. **Answer**: `Projection.jsx` plots real TEME `(x, y)` coordinates and displays an explicit amber 2D-projection disclaimer noting that vertical `Z`-separation (`ΔZ`) is not shown on the X-Y plane, alongside `3D MISS` in tooltips.
3. **Evidence**: `Projection.jsx`, verified in Phase 11/12 Playwright E2E.
4. **Unverified**: True interactive 3D WebGL orbit rendering is not implemented (intentionally deferred).
5. **Follow-up**: *Does the radar compute any risk?* No—it is purely a read-only visualization of backend coordinates.

### Q20. What about SQLite persistence—could repeated clicks duplicate runs?
1. **Why**: Double-clicking "Initialize Screening" pollutes history.
2. **Answer**: `history.py` implements 10-second run deduplication and stores `screening_runs`, `tle_snapshots`, `conjunction_events`, and `maneuver_analyses` with foreign-key cascades.
3. **Evidence**: `history.py`, `test_scientific_extensions.py::test_trend_classification_and_deduplication`.
4. **Unverified**: High-concurrency multi-writer SQLite locking under heavy load.
5. **Follow-up**: *How are trends like `WORSENING` or `IMPROVING` computed?* By comparing miss distance across real persisted runs for the same NORAD pair—never from synthetic history.

---

## Quick-Fire Defense Questions (Q21–Q30)

- **Q21. Does `GuidedDemoBar` alter any database or scientific outputs?** No—it is pure UI state (`demoOpen`, `demoStep`) in `App.jsx` and `GuidedDemoBar.jsx`.
- **Q22. Why not use Space-Track.org directly instead of CelesTrak?** CelesTrak provides unauthenticated GP/TLE endpoints suitable for a public research prototype; Space-Track requires per-user credentials and data-sharing agreements.
- **Q23. Are your CSV and PDF exports consistent with the UI?** Yes—`exportUtils.js` reads the exact `ConjunctionResponse` state, including `UNAVAILABLE` $P_c$, TLE ages, and provenance warnings.
- **Q24. What Python/Node versions are required?** Python 3.10+ (tested on 3.14.5) and Node 20.19+ / 22.12+ (Vite 8).
- **Q25. Are any API keys or secrets committed to Git?** Checked `.gitignore` (`.env`, `.env.*`, `*.db`, `cache/`) and `git status`; no secrets are committed.
- **Q26. How do you handle malformed TLE lines?** `_parse_tle_text` resyncs line-by-line; `propagate_all` catches per-object errors so one bad TLE never aborts the catalog.
- **Q27. What if `active.tle` has stale TLEs?** `tle_age_hours` computes exact age from Line 1 epoch to screening timestamp and flags `> 48 h` in `DataProvenance` and `EventProvenance`.
- **Q28. Why did 2 backend tests skip in `pytest`?** `test_live_celestrak_ingestion_when_online` (offline sandbox HTTP 403) and `test_live_esa_discos_lookup_when_configured` (`ORBITGUARD_DISCOS_TOKEN` unset).
- **Q29. What is the single biggest scientific gap before operational use?** Lack of live Special Perturbations ephemerides, operational 6×6+ covariances with process noise ($Q \neq 0$), and full IERS EOP integration.
- **Q30. What is OrbitGuard's core research contribution in one sentence?** Demonstrating how rigorous uncertainty disclosure (`Risk Score ≠ Pc`), multi-minima SGP4 refinement, Encke $J_2$ maneuver simulation, and context-grounded AI explanations can be unified into an honest orbital decision-support prototype.
