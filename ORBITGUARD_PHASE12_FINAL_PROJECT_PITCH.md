# OrbitGuard Phase 12 — Final Project Pitch (30s / 90s / 3m)

**Classification:** Benchmark-Validated Research Prototype (NOT operationally certified or flight-ready)

---

## 1. 30-Second Pitch
> "Low Earth Orbit is increasingly crowded, and screening satellites for potential collisions is both computationally expensive and easy to misinterpret. **OrbitGuard** is a scientifically transparent research prototype that screens real satellite TLE catalogs using SGP4, refines closest approaches with sub-step Golden-Section search, separates geometric risk scores from true B-plane collision probability ($P_c$), and simulates Encke $J_2$ avoidance maneuvers—while a grounded Aerospace AI Assistant explains every number without ever fabricating missing uncertainty."

---

## 2. 90-Second Research Pitch
> "Most lightweight conjunction dashboards either sample orbits on coarse 60-second grids—missing sub-step close approaches—or display fabricated collision probabilities without covariance data. **OrbitGuard** addresses both engineering and scientific-honesty gaps in an end-to-end FastAPI and React research prototype.
>
> First, our screening pipeline vectorizes SGP4 propagation (`sgp4_array`), applies exact radial-band and 3D AABB pruning, and refines all plausible local minima using Golden-Section SGP4 search. Second, we strictly separate our 0–100 geometric Risk Score from statistical Collision Probability ($P_c$): $P_c$ is computed via 2D B-plane Gauss-Legendre quadrature **only** when validated covariance and hard-body radius are supplied—either directly or via our CCSDS CDM KVN/XML parser with 6×6 $J_2$ STM propagation and strict `ITRF` rejection. Otherwise, $P_c$ is honestly reported as `UNAVAILABLE`.
>
> Third, operators can evaluate RTN avoidance maneuvers using differential Encke $J_2$ RK4 propagation, Tsiolkovsky propellant checks, secondary conjunction screening, and an interactive baseline-vs-maneuver trajectory simulator. Finally, a grounded Aerospace AI Assistant explains events and maneuvers strictly from verified backend JSON, backed by SQLite historical tracking and 66 passing automated tests."

---

## 3. 3-Minute Technical Pitch
> "As mega-constellations and debris populations grow, satellite conjunction assessment requires both numerical rigor and transparent uncertainty communication. **OrbitGuard** is a benchmark-validated research prototype built on FastAPI, Python SGP4, NumPy/SciPy, SQLite, and React 19 + Vite.
>
> **Pipeline & Performance:** OrbitGuard ingests CelesTrak GP/TLEs with strict `LIVE` vs. `SAMPLE` isolation—never silently falling back to sample data on network errors—and flags TLEs older than 48 hours. Trajectories are propagated in TEME using vectorized `sgp4_array`. To avoid missing fast sub-step encounters between 60-second samples, we apply exact radial-band and 3D AABB pruning followed by multi-local-minima Golden-Section SGP4 TCA refinement. On real `active.tle` catalogs, our Phase 8 benchmark scaled to `N=1,000` objects in `147.3 s` (`204` events, `40.8 MB`), and Phase 12 re-verification confirmed `N=250` in `1.16 s` with identical event detection across unfiltered and pruned paths. Interactive API runs are capped at `60` objects, and full `N=14,000+` catalog screening remains future work.
>
> **Uncertainty & Frames:** We enforce a strict distinction between our 0–100 geometric Risk Score (`70%` proximity, `30%` closing speed) and 2D B-plane $P_c$. Our 32×64 Gauss-Legendre $P_c$ integrator matches analytical isotropic solutions to `4.01e-14` relative error and independent SciPy `dblquad` within `1e-4`. Through our CCSDS CDM parser, we support KVN/XML covariance ingestion (`RTN`, `TEME`, `J2000`, `EME2000`, `GCRF`), reject Earth-fixed `ITRF` frames, and propagate 6×6 covariances using a linearized two-body+$J_2$ STM (`Q=0`), while explicitly disclosing EOP status.
>
> **Maneuver Simulation & Grounded AI:** Our maneuver engine evaluates impulsive and finite-burn RTN options via Encke $J_2$ RK4 propagation, checks Tsiolkovsky constraints, screens for secondary conjunctions, and powers an interactive Play/Pause/Scrubber trajectory comparator. Our Aerospace AI Assistant translates these outputs for novice or technical users strictly from backend JSON—verified against prompt-injection to never invent $P_c$ or claim flight readiness.
>
> **Limitations & Next Steps:** OrbitGuard is not operationally certified: TLEs degrade over multi-day horizons, our 6×6 STM omits process noise, and maneuver propagation omits drag/SRP. Future work focuses on benchmarking vectorized spatial hashing for `N=14,000+` catalogs, Special Perturbations force models, and live Space-Track CDM validation."
