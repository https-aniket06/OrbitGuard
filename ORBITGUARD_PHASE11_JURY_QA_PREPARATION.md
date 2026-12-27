# OrbitGuard Phase 11 — Jury Q&A Preparation

1. **Why SGP4?** Standard, fast analytical propagator matching CelesTrak TLE mean elements (`sgp4==2.23`).
2. **Why does TLE accuracy degrade with age?** TLEs omit covariance and use simplified `B*` drag without live space-weather ($F_{10.7}/A_p$); errors grow nonlinearly (~km/day), so OrbitGuard flags TLEs `> 48 h` as stale.
3. **How is TCA refined & how are false negatives prevented?** Radial-band + 3D AABB bounds are mathematically exact (triangle inequality); local minima within `max(50, 12*dt)` km are refined via 28-step Golden-Section SGP4.
4. **How is $P_c$ calculated & why is Risk Score not $P_c$?** $P_c$ integrates the 2D Gaussian PDF over the combined HBR disk on the encounter B-plane (validated against `scipy.integrate.dblquad`). Risk Score (0–100) is a 70/30 proximity/velocity heuristic; when covariance is absent, $P_c$ is `UNAVAILABLE`.
5. **What coordinate frames & EOP limitations exist?** `TEME`, `J2000`/`EME2000`, `GCRF` via IAU-76/FK5; `ITRF` is rejected for inertial B-plane $P_c$. Optional CSV EOP (`ORBITGUARD_EOP_PATH`) supports UT1-UTC & polar motion for `ITRF->TEME`; without EOP, transformations are approximate.
6. **How does maneuver simulation work & does larger miss distance guarantee safety?** Encke differential two-body+$J_2$ RK4 (impulsive or finite-burn). Larger miss distance is a deterministic improvement—it does not guarantee safety without validated post-maneuver covariance and operational constraints.
7. **How is the AI Assistant prevented from hallucinating?** It receives only real backend JSON and explicitly refuses prompt-injection, probability-fabrication, and flight-readiness requests.
8. **Why is 14,000-object screening not claimed?** Largest benchmarked run is `N=1000` (`147.282 s`, `204` events); `N=14,000` requires compiled/parallel spatial-temporal hashing.
9. **Benchmark-validated vs operationally certified?** Our math is verified against independent numerical solvers (`DOP853`, `dblquad`), but operational certification requires authoritative CDM/EOP feeds, spacecraft propulsion/attitude integration, and 6×6 process-noise modeling.
