# OrbitGuard — Roadmap & Known Limitations

---

## 1. Known Scientific & Operational Limitations
1. **TLE / SGP4 Accuracy**: TLEs lack covariance matrices and degrade over multi-day horizons; space-weather indices ($F_{10.7}$, $A_p$) are not modeled.
2. **Zero Process Noise in 6×6 STM**: Off-TCA CDM covariance propagation uses $\Phi C_0 \Phi^T$ without process noise ($Q=0$).
3. **Atmospheric Drag & Attitude**: Maneuver analysis (impulsive & finite-burn Encke $J_2$) omits differential drag, attitude slewing latency, and eclipse/comms constraints.
4. **Inertial EOP Scope**: `TEME <-> J2000 <-> GCRF` precession/nutation uses `TT = UTC + 69.184s`; `UT1-UTC` & polar motion apply to Earth-fixed (`ITRF <-> TEME`) rotations when `ORBITGUARD_EOP_PATH` is configured.
5. **Catalog Cap & Scalability**: `MAX_OBJECTS_PER_RUN = 60` protects interactive endpoints; `N=1000` takes `147.3 s` (Phase 8). Padded 3D spatial-temporal voxel hashing (`_generate_spatial_hash_candidates`) is implemented and equivalence-verified up to `N=250`, but defaults to `False` in `find_conjunctions()` and `N=14,000` remains unverified.
6. **External Network Verification**: Live CelesTrak (`HTTP 403` in offline sandbox), ESA DISCOSweb (`ORBITGUARD_DISCOS_TOKEN` unset), and live IERS EOP retrieval remain unverified offline.
7. **External LLM Path**: `_verify_llm_response` (`assistant.py`) validates unit-bearing numbers, `Pc`, and certification claims against backend JSON using mocked-provider interface tests; live external LLM provider verification remains untested without `ORBITGUARD_LLM_API_KEY`.
8. **External Frame Reference**: `astropy`/`pyerfa` are not installed in this offline environment; `frames.py` lacks external SOFA/ERFA vector comparison.

## 2. Recommended Future Research Directions
1. **Live External Verification**: Run live CelesTrak, ESA DISCOSweb, and IERS EOP tests in a networked environment.
2. **Full-Catalog (`N=14,000+`) Benchmarking**: Vectorize/parallelize spatial-temporal voxel hashing and benchmark on the full `active.tle` catalog (`16,010` objects).
3. **Special Perturbations & Process Noise**: Add Cowell drag/SRP force models and $Q \neq 0$ covariance propagation, validated against operational Space-Track CDMs.
4. **3D WebGL Orbital View**: Upgrade `Projection.jsx` from 2D TEME X-Y to interactive 3D WebGL while preserving Z-axis separation cues.
