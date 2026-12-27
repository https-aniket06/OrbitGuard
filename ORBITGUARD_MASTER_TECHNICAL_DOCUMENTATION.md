# OrbitGuard — Master Technical Documentation

**Status:** Scientifically Transparent / Benchmark-Validated Research Prototype (NOT flight-ready or operationally certified).

---

## 1. System Overview
OrbitGuard is a satellite conjunction screening, collision probability, and avoidance maneuver analysis platform built on:
- **Backend**: FastAPI (`backend/app/main.py`), Python SGP4 (`sgp4==2.23`), NumPy/SciPy, SQLite (`orbitguard_history.db`).
- **Frontend**: React 19 + Vite 8 (`frontend/src/`).

## 2. Core Capabilities & Phase Milestones
- **Phase 1 (Foundations & Provenance)**: SQLite persistent historical tracking (`history.py`), strict `LIVE` vs `SAMPLE` mode isolation (`tle_fetcher.py`), TLE Line 1 epoch parsing & 48h stale-TLE flagging, 2D B-plane Gaussian $P_c$ (`probability.py`) with `UNAVAILABLE` disclosure when covariance/HBR are absent, RTN/Encke $J_2$ maneuver analysis (`maneuver.py`), and JSON/CSV/PDF exports (`exportUtils.js`).
- **Phase 2–3 (Scientific Hardening)**: Multi-local-minima Golden-Section SGP4 TCA refinement (`conjunction.py`), real TEME 2D equatorial orbital radar with Z-axis disclaimer (`Projection.jsx`), CCSDS CDM KVN/XML parser (`cdm_parser.py`) with strict `COV_REF_FRAME` and `ITRF` rejection, spacecraft dimensions registry + optional ESA DISCOS (`dimensions.py`), maneuver propulsion constraints (`SpacecraftConstraints`), radial-band prefilter, and thread-safe background jobs (`_JOBS_LOCK`, `_VALID_JOB_TRANSITIONS`).
- **Phase 4–6 (Validation & Optimization)**: IAU-76/FK5 inertial frame transformations (`frames.py`), 6×6 linearized two-body+$J_2$ STM covariance propagation in `cdm_parser.py`, finite-burn Encke RK4 thrust integration, job TTL eviction (`JOB_TTL_SECONDS=3600`, `MAX_RETAINED_JOBS=100`), 3D AABB pruning, candidate-only refinement, and optional EOP table loading.
- **Phase 8 (EOP, Performance & Simulation)**: EOP linear interpolation + UT1 GMST + polar motion (`itrf_to_teme_matrix`), `Satrec` caching (`build_satrec`), `sgp4_array` vectorized propagation, tighter half-step refinement bound (`12 * dt_step`), and interactive Round-2 maneuver trajectory simulation (`POST /api/maneuvers/simulate`, `ManeuverSimulationPanel`).
- **Phase 9–11 (Spatial Hashing, Grounded AI & Jury Showcase)**: Padded 3D spatial-temporal voxel hashing (`_generate_spatial_hash_candidates` in `conjunction.py`, opt-in via `use_spatial_hash=True`), Grounded Aerospace AI Assistant (`assistant.py`, `POST /api/assistant/explain`), prompt-injection & maneuver edge-case hardening, and 6-step `GuidedDemoBar` walkthrough (`GuidedDemoBar.jsx`).
- **Phase 12–18 (Final Validation, Startup MVP & Automated Monitoring)**: Independent `SciPy` & brute-force validation, sharp-peak `compute_b_plane_pc`, external LLM post-output verifier, P0 startup MVP foundation (pinned `scipy`, `run_prod.py`, API-key auth, rate limiting, structured logging, atomic SQLite WAL migrations, durable jobs, Docker/CI), plus Phase 18 persistent watchlists (`monitoring.py`), single-process `WatchlistScheduler` (`scheduler.py`), deduplicated alert lifecycle, in-app/optional SMTP notifications, `MonitoringPanel.jsx`, and `N=14,000`/`16,010` propagation benchmarks (`95 passed, 2 skipped` in `pytest`, `vite build` + Playwright E2E verified).

## 3. Scientific Principles & Strict Disclaimers
- **Geometric Risk Score (0–100)** (`70% proximity + 30% velocity`) is a prioritization heuristic, **not** a collision probability ($P_c$).
- **$P_c$ is `UNAVAILABLE` (`None`)** in TLE-only runs unless validated 3×3/6×6 covariances or explicit opt-in parametric sensitivity (`allow_assumed_sigma=True`) are provided.
- **Maneuver Analysis** is labeled `MATHEMATICALLY_EVALUATED_ONLY` or `CONSTRAINTS_SATISFIED_NOT_FLIGHT_READY` and is never presented as a flight-ready command.
