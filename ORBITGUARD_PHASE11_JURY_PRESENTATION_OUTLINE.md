# OrbitGuard Phase 11 — Jury Presentation Outline (10 Slides)

1. **Title & Problem Statement**: *Satellite Conjunction Screening & Collision-Risk Transparency* — Growing LEO congestion; why operators need traceable, honest screening. (Avoid claiming operational certification).
2. **Why Conjunction Screening Is Hard**: Coarse discrete grids miss crossings (`85.57 km` at `120 s` vs `4.57 km` true TCA); $O(n^2)$ scaling; TLEs lack covariance.
3. **OrbitGuard Architecture**: React 19 + Vite 8 frontend, FastAPI backend, `sgp4`, NumPy/SciPy, SQLite persistent history, thread-safe job queue.
4. **Scientific Screening Pipeline**: Vectorized `sgp4_array`, exact radial-band + 3D AABB pruning, `Satrec`-cached multi-minima Golden-Section TCA refinement.
5. **Collision Probability ($P_c$) & Uncertainty**: 2D encounter-plane (B-plane) Gauss-Legendre $P_c$, KVN/XML CCSDS CDM parser (`COV_REF_FRAME`, `ITRF` rejection, 6×6 $J_2$ STM), strict separation of 0–100 Risk Score vs $P_c = \text{UNAVAILABLE}$.
6. **Maneuver Analysis & Trajectory Simulation**: RTN Encke $J_2$ RK4 (impulsive & finite-burn), Tsiolkovsky propellant checks, secondary conjunction screening, Play/Pause/Reset/Scrubber deterministic comparison.
7. **Grounded Aerospace AI Assistant**: Simple/Technical explanations strictly bound to backend JSON; prompt-injection & probability-fabrication guardrails.
8. **Validation & Benchmark Results**: **66+ pytest passed**, `vite build` & Playwright E2E passed; $P_c$ `rel_err = 4.01e-14` (analytical) & `< 1e-4` (`scipy.integrate.dblquad`); `N=1000` real `active.tle` in `147.282 s` (`2.67×` speedup).
9. **Limitations & Roadmap**: Offline sandbox blocked live CelesTrak (`403`) & DISCOS (no token); `N=14,000` not yet benchmarked; zero process noise in 6×6 STM; no differential drag/attitude slewing.
10. **Conclusion & Impact**: Scientifically transparent, reproducible research prototype ready for Round-2 demonstration.
