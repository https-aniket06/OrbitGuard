# OrbitGuard — Final Jury Presentation Package

**Status:** `READY WITH DOCUMENTED LIMITATIONS` (Benchmark-validated research prototype; NOT operationally certified or flight-ready)  
**Repository:** `https://github.com/https-aniket06/OrbitGuard.git` (`main`, commit `7831edd205b44053bb45aea02f23c4d21e82f9cf`)

---

## Part 1 — Three Presentation Lengths

### 30-Second Elevator Pitch
> "Low Earth Orbit is increasingly crowded, and screening satellites for potential collisions is both computationally expensive and easy to misinterpret. **OrbitGuard** is a scientifically transparent research prototype that screens real satellite TLE catalogs with SGP4, refines closest approaches using sub-step Golden-Section search, strictly separates geometric risk scores from true B-plane collision probability ($P_c$), and simulates Encke $J_2$ avoidance maneuvers—while a grounded Aerospace AI Assistant explains every number without ever fabricating missing uncertainty."

### 90-Second Research Pitch
> "Lightweight conjunction dashboards typically fail in two ways: they sample orbits on coarse 60-second grids—missing fast sub-step close approaches—or they display fabricated collision probabilities without covariance data. **OrbitGuard** addresses both engineering and scientific-honesty gaps in an end-to-end FastAPI and React research prototype.
>
> First, our screening pipeline vectorizes SGP4 propagation (`sgp4_array`), prunes impossible pairs with exact radial-band and 3D AABB bounds, and refines all plausible local minima via Golden-Section SGP4 search. Second, we strictly separate our 0–100 geometric Risk Score from statistical Collision Probability ($P_c$): $P_c$ is computed via 2D B-plane Gauss-Legendre quadrature **only** when validated covariance and hard-body radius are supplied—either directly or through our CCSDS CDM KVN/XML parser with `COV_REF_FRAME` validation and 6×6 $J_2$ STM propagation. Otherwise, $P_c$ is honestly reported as `UNAVAILABLE`.
>
> Third, operators can evaluate RTN avoidance maneuvers using differential Encke $J_2$ RK4 propagation, Tsiolkovsky propellant checks, secondary conjunction screening, and an interactive baseline-vs-maneuver trajectory simulator. Finally, a grounded Aerospace AI Assistant explains events and maneuvers strictly from verified backend JSON, backed by SQLite history and **66 passing backend tests**."

### 5-Minute Timed Jury Presentation (Aligned to 10 Slides)
- **0:00–0:25 (Slide 1 — Title & Identity):** Introduce OrbitGuard as a benchmark-validated satellite conjunction screening and collision-risk research prototype—not an operational flight system.
- **0:25–0:55 (Slide 2 — Problem & Motivation):** Explain orbital congestion, 14 km/s LEO crossing speeds (840 km motion in a 60 s step), and why operators need both accurate screening and honest uncertainty.
- **0:55–1:25 (Slide 3 — Existing Limitations & Research Gap):** Contrast operational NASA CARA / ESA DRAMA tools with typical hackathon dashboards that use coarse grids, fake $P_c$, or unconstrained LLMs.
- **1:25–1:55 (Slide 4 — System Architecture):** Walk through the 5-stage pipeline: `tle_fetcher` → `propagator` → `conjunction` → `risk_scoring`/`probability`/`maneuver` → React 19 dashboard + SQLite history.
- **1:55–2:25 (Slide 5 — Screening Methodology):** Explain vectorized `sgp4_array` in TEME, strict `LIVE` vs `SAMPLE` provenance isolation, and 48 h stale-TLE flagging.
- **2:25–2:55 (Slide 6 — TCA Refinement & Pruning):** Explain radial-band + 3D AABB pruning (triangle inequality, zero false negatives under `max(50, 12*dt)` km) and multi-local-minima Golden-Section SGP4 refinement (`85.57 km` coarse → `4.5677 km` refined vs `4.5703 km` 0.1 s scan).
- **2:55–3:30 (Slide 7 — $P_c$ vs. Geometric Risk Score):** Emphasize `Risk Score ≠ Pc`. Show 32×64 Gauss-Legendre B-plane $P_c$ (`4.01e-14` analytical error, `< 1e-4` vs `dblquad`), CCSDS CDM `COV_REF_FRAME`/`ITRF` rejection, and `UNAVAILABLE` disclosure on TLE-only runs.
- **3:30–4:05 (Slide 8 — Maneuver Simulation & Grounded AI):** Explain RTN Encke $J_2$ RK4 impulsive/finite-burn evaluation, secondary screening, deterministic separation comparison, and the prompt-injection-tested Aerospace AI Assistant.
- **4:05–4:35 (Slide 9 — Verification, Benchmarks & Limitations):** Cite `66 passed, 2 skipped` (`pytest`), Playwright E2E (`0` errors), `N=1,000` in `147.282 s` (`204` events), and disclose limitations (`Q=0` STM, no drag/SRP, `N=14,000+` unverified, offline live APIs).
- **4:35–5:00 (Slide 10 — Contribution, Future Work & Conclusion):** Summarize OrbitGuard's systems-integration contribution, roadmap (`N=14,000+` vectorized hashing, Special Perturbations, external SOFA validation), and invite live demo questions.

---

## Part 2 — 10-Slide Presentation Outline

### Slide 1: Title and Research Identity
- **Bullets:**
  - **OrbitGuard**: Satellite Conjunction Screening, Collision Probability & Avoidance Simulation Prototype
  - Stack: FastAPI, Python `sgp4`, NumPy/SciPy, SQLite, React 19 + Vite 8
  - Classification: **Benchmark-Validated Research Prototype** (NOT operationally certified or flight-ready)
- **Visual:** Clean command-center title card showing the 5-stage pipeline badge and `READY WITH DOCUMENTED LIMITATIONS` status.
- **Speaker Notes:** Establish immediately that OrbitGuard is a research prototype built for scientific transparency rather than replacing operational space-agency systems.
- **Key Takeaway:** OrbitGuard pairs real astrodynamics with strict uncertainty disclosure.

### Slide 2: Satellite Collision Problem & Motivation
- **Bullets:**
  - LEO constellations and debris clouds (`cosmos-2251-debris`, `fengyun-1c-debris`) create frequent high-energy crossings (~14 km/s).
  - At 14 km/s, two objects move ~840 km between 60-second samples—coarse grids can miss true closest approaches.
  - Public TLEs lack covariance matrices and spacecraft dimensions, making naive "$P_c$" estimates scientifically invalid.
- **Visual:** Diagram comparing a 60 s discrete sample (`85.57 km`) vs. true sub-step crossing (`4.57 km`).
- **Speaker Notes:** Motivate why both numerical refinement and honest uncertainty reporting matter before any avoidance decision.
- **Key Takeaway:** Fast orbital crossings demand sub-step refinement and honest uncertainty boundaries.

### Slide 3: Existing Limitations & Research Gap
- **Bullets:**
  - Operational systems (NASA CARA, ESA CREAM/DRAMA) use Special Perturbations and owner-operator CDMs—not accessible as lightweight open research sandboxes.
  - Typical lightweight dashboards conflate geometric distance with $P_c$, silently fall back to sample data, or use unconstrained LLMs.
  - **Research Gap:** An integrated, transparent research prototype that enforces scientific guardrails across the full decision-support loop.
- **Visual:** Comparison table: Operational Systems vs. Conventional Dashboards vs. OrbitGuard.
- **Speaker Notes:** Explicitly state that OrbitGuard does not replace NASA/ESA operational pipelines; it fills the transparent research-prototype gap.
- **Key Takeaway:** Scientific honesty in UI, APIs, and AI interpretation is as critical as numerical precision.

### Slide 4: OrbitGuard System Architecture
- **Bullets:**
  - **Backend (`orbitguard/backend/app/`):** `tle_fetcher` → `propagator` → `conjunction` → `risk_scoring` / `probability` / `maneuver` / `cdm_parser` → `assistant` & `history`.
  - **Persistence & Jobs:** SQLite (`screening_runs`, `tle_snapshots`, `conjunction_events`, `maneuver_analyses`) + thread-safe background jobs with cancellation & TTL eviction.
  - **Frontend (`orbitguard/frontend/src/`):** Tactical dashboard with real TEME 2D radar, Flight Analysis drawer, Trajectory Simulator, History, CSV/PDF exports, and 6-step `GuidedDemoBar`.
- **Visual:** Five-stage data-flow diagram from CelesTrak/`sample_tles.txt` to SQLite & React UI.
- **Speaker Notes:** Highlight that every UI number originates from backend calculations—zero hardcoded telemetry or synthetic history.
- **Key Takeaway:** Modular, end-to-end architecture with persistent auditability.

### Slide 5: Scientific Conjunction Screening Methodology
- **Bullets:**
  - **Strict `LIVE` vs `SAMPLE` Isolation:** Network failures (`403`/`429`/timeout) raise `TLEFetchError`; never silently substitute sample data.
  - **Provenance & Age:** Parses TLE Line 1 epochs, tracks retrieval timestamps, and flags TLEs `> 48 h` as stale.
  - **Vectorized SGP4:** `sgp4_array` propagates trajectories in TEME; interactive runs capped at `MAX_OBJECTS_PER_RUN = 60` (`MIN_MEANINGFUL_DISTANCE_KM = 0.5` filters docked modules).
- **Visual:** Provenance banner screenshot showing `MODE`, `SOURCE`, `MAX TLE AGE`, and `COVARIANCE: UNAVAILABLE`.
- **Speaker Notes:** Explain why `LIVE` vs `SAMPLE` isolation prevents an operator from mistaking demo data for live space traffic.
- **Key Takeaway:** Traceable orbital provenance from TLE ingestion to every flagged event.

### Slide 6: TCA Refinement & Pruning Techniques
- **Bullets:**
  - **Exact Pruning:** Radial-band (`[r_min, r_max]`) + 3D AABB envelopes eliminate non-intersecting pairs with zero false negatives under the `max(50, 12*dt)` km bound.
  - **Multi-Local-Minima Golden-Section SGP4:** Refines all plausible local valleys (`_find_local_minima_indices`), avoiding missed secondary dips.
  - **Benchmark Proof:** `120 s` grid (`85.57 km`) refined to `4.5677 km @ 1454.33 s` vs. independent `0.1 s` scan (`4.5703 km @ 1454.30 s`).
- **Visual:** Plot of coarse 60 s/120 s distance curve vs. Golden-Section refined minimum.
- **Speaker Notes:** Note the unimodality assumption per bracket and that `use_spatial_hash=True` is equivalence-verified up to `N=250` (`N=200` in tests) but defaults `False`.
- **Key Takeaway:** Exact geometric pruning + SGP4 refinement recovers sub-step miss distances without brute-force overhead.

### Slide 7: Collision Probability ($P_c$) vs. Geometric Risk Score
- **Bullets:**
  - **0–100 Geometric Risk Score:** `70%` proximity + `30%` closing velocity—strictly a triage heuristic, **never** a probability.
  - **2D B-Plane $P_c$:** 32×64 Gauss-Legendre polar quadrature over combined HBR; matches analytical isotropic (`4.01e-14`) and `scipy.integrate.dblquad` (`< 1e-4`).
  - **CCSDS CDM Ingestion:** KVN/XML parser validates `COV_REF_FRAME` (`RTN`/`TEME`/`J2000`/`EME2000`/`GCRF`), rejects `ITRF`, propagates 6×6 covariance via $J_2$ STM (`Q=0`), and refuses off-TCA 3×3 propagation.
- **Visual:** Side-by-side card: `Risk Score: 78.4 / 100 (Heuristic)` vs. `Pc: UNAVAILABLE (No TLE Covariance)` vs. `CDM Evaluated Pc`.
- **Speaker Notes:** Emphasize that refusing to fabricate $P_c$ when covariance is absent is a core scientific integrity feature.
- **Key Takeaway:** Heuristic triage and statistical $P_c$ are cleanly separated and covariance-gated.

### Slide 8: Maneuver Simulation & Grounded Aerospace AI Assistant
- **Bullets:**
  - **Maneuver Engine:** Evaluates 6 RTN directions via Encke differential two-body+$J_2$ RK4 (impulsive & finite-burn), checks Tsiolkovsky propellant constraints, and screens for secondary conjunctions.
  - **Interactive Trajectory Simulator:** Play/Pause/Reset/Scrubber comparing baseline SGP4 vs. post-maneuver separation (`DETERMINISTIC_SEPARATION_*`), labeled `NOT_FLIGHT_READY`.
  - **Grounded AI Assistant:** Deterministic `simple`/`technical` explainer bound strictly to backend JSON; verified resistant to prompt injection and $P_c$ fabrication.
- **Visual:** Trajectory comparison curve (baseline vs. maneuvered separation) + AI explanation card.
- **Speaker Notes:** Clarify that larger deterministic miss distance does not guarantee lower $P_c$ without post-maneuver covariance, and disclose that optional external LLM mode lacks a post-output numeric verifier.
- **Key Takeaway:** Actionable, deterministic maneuver exploration paired with hallucination-resistant AI explanations.

### Slide 9: Verification Results, Benchmarks & Scientific Limitations
- **Bullets:**
  - **Verification:** `66 passed, 2 skipped` (`pytest`), `npm run build` (`1.12s`), Phase 13 Playwright E2E (`0` console/page errors).
  - **Scalability (`active.tle`, 12 h @ 60 s):** Phase 8 `N=1,000` in `147.282 s` (`204` events, `40.79 MB`); Phase 12 re-run `N=250` in `1.160 s` (AABB) / `1.511 s` (hash). **`N=14,000+` is UNVERIFIED.**
  - **Disclosed Limitations:** TLE multi-day degradation, `Q=0` in 6×6 STM, no drag/SRP/attitude in maneuvers, offline live CelesTrak (`403`) / DISCOS (no token), no external SOFA frame benchmark.
- **Visual:** Benchmark scaling table (`N=60` to `N=1,000`) + explicit `UNVERIFIED` callout for `N=14,000`.
- **Speaker Notes:** Present limitations upfront—juries trust teams that know their exact validation boundaries.
- **Key Takeaway:** Verified math and end-to-end reliability within clearly documented research boundaries.

### Slide 10: Research Contribution, Future Work & Conclusion
- **Bullets:**
  - **Core Contribution:** End-to-end systems integration of multi-minima SGP4 refinement, exact pruning, covariance-gated $P_c$, CDM frame/epoch checks, Encke $J_2$ simulation, grounded AI, and provenance disclosures.
  - **Future Work:** Vectorized/parallel spatial hashing for `N=14,000+`, Special Perturbations (drag + SRP) & $Q \neq 0$ covariance propagation, Space-Track CDM & SOFA/Astropy validation.
  - **Conclusion:** `READY WITH DOCUMENTED LIMITATIONS` for Round-2 demonstration.
- **Visual:** 3-horizon roadmap graphic (Prototype Verified → Full-Catalog Scaling → Special Perturbations & External Validation).
- **Speaker Notes:** End concisely and invite live demonstration or technical Q&A.
- **Key Takeaway:** A scientifically honest, benchmark-validated research prototype ready for live demonstration.

---

## Part 3 — Research Contribution & Novelty Defense

OrbitGuard does **not** claim to have independently invented SGP4, B-plane $P_c$, Golden-Section search, or Encke's method. Its genuine contribution is a **systems-integration and scientific-transparency research prototype** combining:
1. Multi-local-minima SGP4 conjunction refinement
2. Exact radial-band and 3D AABB pruning
3. Covariance-gated 2D B-plane collision probability
4. CCSDS CDM covariance frame (`COV_REF_FRAME`, `ITRF` rejection) and epoch validation (6×6 $J_2$ STM)
5. Encke $J_2$ RK4 maneuver evaluation and interactive trajectory simulation
6. Context-grounded Aerospace AI event explanation
7. Explicit data provenance (`LIVE` vs `SAMPLE`, TLE age) and limitation disclosures
8. Interactive screening, real TEME 2D radar, SQLite history, and 6-step guided demonstration

- **Why Integration Is Valuable:** Bridging raw astrodynamics with transparent uncertainty and decision-support UX prevents silent misuse (e.g., mistaking geometric risk for $P_c$ or sample data for live telemetry).
- **Technical Challenges Solved:** Avoiding sub-step false negatives during pruning, enforcing strict frame/epoch covariance guards, ensuring thread-safe cancellable background jobs, and preventing AI prompt-injection fabrication.
- **Independently Validated:** B-plane $P_c$ (`dblquad` & analytical), TCA refinement (`0.1 s` scan), AABB/spatial-hash equivalence (`N=60..250`), AI prompt-injection safety, and E2E UI flows.
- **Partially Validated / Research-Level:** `Q=0` 6×6 STM, Encke $J_2$ without drag/SRP, IAU-76/FK5 inertial frames (orthogonality/round-trip only), and `N=14,000+` catalog scaling.

---

## Part 4 — Final Presentation Checklist (Aligned to `SETUP.md`)

- [ ] **Hardware:** Laptop, charger, HDMI/USB-C display adapter.
- [ ] **Backend Startup (`SETUP.md`):**
  ```bash
  cd orbitguard/backend
  # Activate venv (.venv\Scripts\activate on Windows, source .venv/bin/activate on macOS/Linux)
  python run.py
  ```
  Verify `http://localhost:8000/api/health` → `{"status":"ok","version":"0.1.0","sample_data_available":true}`.
- [ ] **Frontend Startup (`SETUP.md`):**
  ```bash
  cd orbitguard/frontend
  npm run dev
  ```
  Open `http://localhost:5173` in Chrome/Edge; confirm `SYSTEM NOMINAL`.
- [ ] **Offline Internet-Independent Plan:** Toggle **USE OFFLINE DEMO DATA** ON (`SAMPLE` mode) and set Threshold to `50 KM`. Click **DEMO GUIDE** to open `Step 1 / 6`.
- [ ] **Backup Materials:** Export PDF/PPT of slides, keep GitHub repo open (`https://github.com/https-aniket06/OrbitGuard`), and save a local screen-recording or screenshots of the 6-step demo.
- [ ] **Time Management:** Keep pitch ≤ 5 min or live demo ≤ 3 min, leaving time for Q&A; state scientific disclosures clearly on every step.
