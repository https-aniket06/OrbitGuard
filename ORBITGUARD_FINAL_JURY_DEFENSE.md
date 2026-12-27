# OrbitGuard — Final Jury Defense (35 Questions & Response Framework)

Every answer below is concise enough to speak aloud, separates verified capabilities from unverified claims, and cites repository evidence.

---

## A. Propagation, Screening & Pruning (Q1–Q10)

1. **Why use SGP4 instead of a numerical Cowell propagator for catalog screening?**  
   TLEs are mean elements specifically fitted to SGP4/SDP4; propagating raw TLEs with a numerical force model without mean-to-osculating conversion introduces systematic error. *Evidence:* `propagator.py` (`sgp4_array`), verified `< 1e-12 km` across LEO/MEO/GEO/HEO/SSO in `test_phase5_validation.py`. *Unverified:* Comparison against an independent non-`sgp4` SGP4 implementation.
2. **How fast does TLE accuracy degrade?**  
   TLEs omit live space-weather ($F_{10.7}/A_p$) and covariance, so LEO errors grow ~km/day. OrbitGuard parses Line 1 epochs and flags TLEs `> 48 h` old (`STALE_TLE_THRESHOLD_HOURS` in `config.py`).
3. **Can a 60-second step miss a fast 14 km/s head-on conjunction?**  
   Coarse-grid misses are refined via multi-local-minima Golden-Section SGP4 search, and prefilters pad by `substep_reach_km = max(50.0, 12.0 * dt_step)`. *Evidence:* `conjunction.py`, verified against a `0.1 s` brute-force scan (`4.5677 km` vs `4.5703 km`, coarse `85.57 km`) in `test_phase3_corrections.py`.
4. **How do you prevent Golden-Section search from missing a secondary local minimum?**  
   `_find_local_minima_indices` identifies all discrete local valleys (interior and boundaries) within the reach margin and refines up to 12 plausible brackets (`GOLDEN_SECTION_MULTI_MINIMA_SGP4`). *Limitation:* Assumes unimodality within each 2-step bracket `[t_{i-1}, t_{i+1}]`.
5. **Can your radial-band and 3D AABB prefilters cause false negatives?**  
   No, under the `24 km/s` Earth-bound closing-speed bound: if global radial envelopes or 3D bounding boxes are separated by `> threshold_km`, Euclidean distance cannot be `<= threshold_km`. *Evidence:* Exact match verified in `test_phase2_features.py`, `test_phase6_validation.py`, and Phase 12 `N=60..250` checks.
6. **Why does `use_spatial_hash=True` run slower than AABB at `N=250`?**  
   `_generate_spatial_hash_candidates` builds a pure-Python `dict` per timestep and checks 27 neighbor cells (`1.286 s` vs `0.935 s` AABB at `N=250`), though event outputs are identical (`test_phase9_final.py`). It defaults to `False` in `find_conjunctions()`.
7. **Why filter out pairs closer than `0.5 km` (`MIN_MEANINGFUL_DISTANCE_KM`)?**  
   To prevent docked ISS/Tiangong modules in CelesTrak `stations` groups from flooding the alert board. *Limitation:* In operational use, docked vehicles should be excluded by NORAD/mission metadata rather than a distance floor.
8. **What happens if a TLE is malformed or decays mid-window?**  
   `_parse_tle_text` resyncs line-by-line, `propagate_all` catches per-object exceptions, and SGP4 propagation errors map to `NaN` (`positions[bad] = np.nan`) without crashing the run (`test_phase5_validation.py`).
9. **Are your validation boundaries tested across orbital regimes?**  
   Yes—LEO, MEO, GEO, HEO, and SSO in `test_phase5_validation.py`, plus a 10-minute LEO `DOP853` short-arc comparison (`< 15 km` difference reflecting unmodeled $J_3/J_4/B^*$ drag) in `test_phase6_validation.py`.
10. **What if `N=14,000+` objects are submitted?**  
    Interactive API runs are capped at `MAX_OBJECTS_PER_RUN = 60`. `N=1,000` ran in `147.282 s` (Phase 8); `N=14,000+` is **UNVERIFIED** and never claimed.

---

## B. Collision Probability, Covariance, CDM & Frames (Q11–Q21)

11. **Why is $P_c$ `UNAVAILABLE` for CelesTrak TLE runs?**  
    TLEs lack covariance matrices and spacecraft dimensions. OrbitGuard refuses to invent uncertainty and reports `Pc = None` (`UNAVAILABLE`), unless validated covariances or explicit opt-in `allow_assumed_sigma=True` are supplied (`probability.py`).
12. **How does the 0–100 Risk Score differ from $P_c$?**  
    Risk Score (`70%` proximity + `30%` closing velocity in `risk_scoring.py`) is a deterministic geometric triage index, explicitly labeled as **not** a collision probability in UI, exports, and AI responses.
13. **How is 2D B-plane $P_c$ computed and validated?**  
    `compute_b_plane_pc` projects relative state and combined covariance onto the plane perpendicular to $\mathbf{v}_{\text{rel}}$, diagonalizes the 2×2 matrix, and integrates via 32×64 Gauss-Legendre polar quadrature. *Evidence:* `4.01e-14` relative error vs. analytical isotropic formula and `< 1e-4` vs. `scipy.integrate.dblquad` (`test_phase5_validation.py`).
14. **What B-plane assumptions can break down?**  
    Rectilinear relative motion, Gaussian uncorrelated errors, and spherical HBR. For `v_rel < 1e-6 km/s` (near-zero relative velocity), `compute_b_plane_pc` rejects the singular encounter instead of dividing by zero.
15. **How do you validate covariance matrices?**  
    `validate_covariance_matrix` enforces `(3, 3)` shape, finiteness, symmetry, and positive-definiteness via `eigvalsh` (`test_scientific_extensions.py`).
16. **How is Combined Hard-Body Radius (HBR) determined?**  
    From SQLite operator-supplied dimensions (`dimensions.py`), optional ESA DISCOSweb lookup (untested offline without token), or CDM `HARD_BODY_RADIUS` via `SUM_OF_RADII` or `RSS`—never invented from satellite names.
17. **What are the limitations of your CCSDS CDM parser?**  
    `cdm_parser.py` implements a validated KVN/XML subset (not full CCSDS 508.0-B-1 schema), supporting `RTN`, `TEME`, `J2000`, `EME2000`, and `GCRF` while rejecting missing/unsupported `COV_REF_FRAME` and `ITRF` (`test_phase3_corrections.py`).
18. **How do you handle CDM covariance epochs that differ from TCA?**  
    If full 6×6 covariance is present, it propagates via linearized two-body+$J_2$ STM ($\Phi C_0 \Phi^T$). If only 3×3 covariance is given off-TCA, it refuses and returns `UNSUPPORTED_COVARIANCE_EPOCH` (`test_phase4_validation.py`).
19. **Why is zero process noise ($Q=0$) in the 6×6 STM a limitation?**  
    Without process noise, predicted uncertainty can be underestimated over longer arcs, and STM linearization breaks down for large perturbations (demonstrated at 50 km in `test_phase6_validation.py`).
20. **How accurate are your coordinate frame transformations (`TEME/J2000/GCRF`)?**  
    `frames.py` implements IAU-76/FK5 precession, 1980 nutation, and GCRF-J2000 bias, plus optional EOP CSV (`UT1-UTC`, `xp`, `yp`) for `ITRF <-> TEME` (`test_phase8_validation.py`). *Unverified:* External validation against IERS/SOFA/Astropy vectors and live IERS EOP retrieval.
21. **Do you silently extrapolate EOP tables outside their date range?**  
    No—`get_eop_for_epoch` returns `EOP_OUT_OF_RANGE` and refuses silent extrapolation (`test_phase6_validation.py`).

---

## C. Maneuver Modeling, AI Safety & System Reliability (Q22–Q35)

22. **How does OrbitGuard model avoidance maneuvers?**  
    `maneuver.py` uses Encke differential Cowell RK4 (two-body + $J_2$, 15 s max substep) anchored to the SGP4 baseline state at burn epoch, supporting impulsive and finite-burn thrust integration (`test_phase4_validation.py`).
23. **What physical effects are missing from maneuver propagation?**  
    Atmospheric drag, solar radiation pressure (SRP), third-body gravity, attitude slewing latency, and eclipse/power constraints are omitted—hence outputs are labeled `MATHEMATICALLY_EVALUATED_ONLY` or `CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY`.
24. **Can a maneuver worsen another conjunction?**  
    Yes—that is why `analyze_avoidance_maneuvers` screens every post-maneuver trajectory against the rest of the catalog for secondary conjunctions (`test_scientific_extensions.py`).
25. **Does larger post-maneuver miss distance mean lower collision risk?**  
    Not necessarily—it is a `DETERMINISTIC_SEPARATION_*` change; `post_maneuver_pc` stays `UNAVAILABLE` unless validated covariance is available.
26. **How do you prevent AI hallucination and prompt injection?**  
    By default, `assistant.py` runs a deterministic rule-based explainer reading only backend JSON, verified against prompt injection and $P_c$-fabrication requests in `test_phase10_readiness.py`. *Limitation:* Optional external LLM mode (`ORBITGUARD_LLM_API_KEY`) lacks a post-output numeric verifier.
27. **Why not just use NASA CARA or ESA DRAMA?**  
    Operational tools like CARA/DRAMA are closed or heavy mission-ops suites; OrbitGuard is an open, accessible research prototype demonstrating transparent uncertainty and grounded AI integration.
28. **What is genuinely novel about OrbitGuard?**  
    Not individual astrodynamics equations, but their **end-to-end integration** with strict uncertainty gating (`Risk Score ≠ Pc`), multi-minima SGP4 refinement, Encke $J_2$ simulation, and grounded AI explanations in one inspectable prototype.
29. **Could the 2D TEME radar mislead users on out-of-plane crossings?**  
    `Projection.jsx` displays an explicit amber 2D-projection disclaimer noting `ΔZ` is omitted from the X-Y plane and shows `3D MISS` in tooltips.
30. **How do you ensure `LIVE` mode never silently shows `SAMPLE` data?**  
    `tle_fetcher.py` raises `TLEFetchError` (HTTP 502) on `403`/`429`/timeout and never falls back to `sample_tles.txt` (`test_phase9_final.py`).
31. **Are background screening jobs thread-safe?**  
    Yes—`_JOBS_LOCK`, `_VALID_JOB_TRANSITIONS`, deep-copied snapshots, cooperative `cancel_event`, and TTL/max-retention eviction (`test_phase3_corrections.py`, `test_phase4_validation.py`).
32. **Why is OrbitGuard not flight-ready?**  
    It relies on public TLEs/SGP4, omits $Q \neq 0$ process noise and drag/SRP in maneuvers, lacks live Space-Track/DISCOS/IERS EOP verification, and is not benchmarked at `N=14,000+`.
33. **How could OrbitGuard become an operational-grade system?**  
    Integrate Special Perturbations ephemerides (drag + SRP), operational 6×6+ covariances with process noise, SOFA/Astropy-validated EOP frame transforms, spacecraft propulsion/attitude models, and distributed `N=14,000+` screening.
34. **What would you improve next?**  
    (1) Live CelesTrak/DISCOS/IERS EOP verification in a networked environment, (2) vectorized/parallel spatial hashing benchmarked at `N=14,000+`, and (3) post-output numeric verification for the optional external LLM path.
35. **What is your current test and verification status?**  
    Backend `pytest`: **66 passed, 2 skipped** (offline CelesTrak/DISCOS); Frontend `vite build`: **passed**; Phase 13 clean-start Playwright E2E: **passed with 0 console/page errors**.

---

## How to Answer When You Don't Know
Use this 3-step honest framework if a jury question goes beyond OrbitGuard's validated scope:
1. **Acknowledge the Boundary Directly:** *"We have not implemented or benchmarked that specific capability in this prototype."*
2. **Anchor to What IS Verified:** *"What we did validate is [cite closest verified module/test, e.g., B-plane Pc against SciPy dblquad / N=1,000 benchmark]."*
3. **State the Engineering Path Forward:** *"To support that operationally, we would need [e.g., Special Perturbations drag/SRP, external SOFA validation, or $Q \neq 0$ process noise]."*
