# OrbitGuard — Roadmap & Known Limitations

---

## 1. Known Scientific & Operational Limitations
1. **TLE / SGP4 Accuracy**: TLEs lack covariance matrices and degrade over multi-day horizons; space-weather indices ($F_{10.7}$, $A_p$) are not modeled.
2. **Zero Process Noise in 6×6 STM**: Off-TCA CDM covariance propagation uses $\Phi C_0 \Phi^T$ without process noise ($Q=0$).
3. **Atmospheric Drag & Attitude**: Maneuver analysis (impulsive & finite-burn Encke $J_2$) omits differential drag, attitude slewing latency, and eclipse/comms constraints.
4. **Inertial EOP Scope**: `TEME <-> J2000 <-> GCRF` precession/nutation uses `TT = UTC + 69.184s`; `UT1-UTC` & polar motion apply to Earth-fixed (`ITRF <-> TEME`) rotations when `ORBITGUARD_EOP_PATH` is configured.
5. **Catalog Cap**: `MAX_OBJECTS_PER_RUN = 60` protects interactive endpoints; `N=1000` takes `147.3 s`, and `N=14,000` is not yet solved.
6. **External Network Verification**: Live CelesTrak and ESA DISCOSweb APIs remain unverified in the offline sandbox.

## 2. Recommended Next Phase (Phase 9)
1. **Live External Verification**: Run live CelesTrak, ESA DISCOSweb, and IERS EOP tests in a networked environment.
2. **Spatial-Temporal Voxel Hashing (`N=14,000`)**: Replace $O(n^2)$ pair iteration with padded 3D spatial-temporal grid hashing to target `< 30 s` for full catalogs.
3. **Grounded Aerospace AI Assistant**: Add a context-bound explainer drawer grounded strictly in backend `ConjunctionEvent` and `ManeuverAnalysisResponse` JSON.
4. **Dual-Plane (X-Y + X-Z) / 3D WebGL Orbital View**: Upgrade `RadarView` using existing TEME `[x, y, z]` coordinates.
