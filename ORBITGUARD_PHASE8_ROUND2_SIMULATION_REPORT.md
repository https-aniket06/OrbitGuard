# OrbitGuard Phase 8 — Round-2 Interactive Simulation Report

**Date:** 2026-12-26

---

## 1. Implementation Summary
- **Backend (`POST /api/maneuvers/simulate`)**: Reuses `propagate_all`, `rtn_to_teme_matrix`, `propagate_post_maneuver` (impulsive), `propagate_post_maneuver_finite` (finite-burn when mass+Isp+thrust supplied), and `_closest_approach` to return real sampled baseline SGP4 vs. post-maneuver Encke $J_2$ separation curves and trajectory arrays.
- **Frontend (`FlightDrawer.jsx` -> `ManeuverSimulationPanel`)**: Adds a `SIMULATE TRAJECTORY` button on every evaluated maneuver candidate, rendering an interactive **Play / Pause / Reset / Time Scrubber** SVG separation plot with explicit separation of **deterministic** miss-distance improvement from **probabilistic** $P_c$ (`UNAVAILABLE` when covariance is absent).

## 2. Verification
- **API Test (`test_maneuver_simulation_endpoint_returns_real_trajectories`)**: **PASSED**.
- **Playwright Headless Chromium E2E**: **PASSED** (`PW_P8_OK has_sim_svg= True has_unavail_pc= True console_errors= 0`).
