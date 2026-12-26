# OrbitGuard Phase 5 — Scientific Validation Matrix

| Scientific Claim | Validation Method | Reference Source | Measured Result | Tolerance | Supported? |
|---|---|---|---|---|---|
| **SGP4 Propagation (LEO, MEO, GEO, HEO, SSO)** | Forward (+6h) & backward (-1h) `propagate_at_offset` | Direct `sgp4.api.Satrec` TEME state vectors | Max diff `< 1e-12 km`, `< 1e-14 km/s` across all 5 regimes | `1e-12 km` / `1e-14 km/s` | **YES (SGP4 model)** |
| **Sub-step TCA Refinement (Multi-Minima)** | `GOLDEN_SECTION_MULTI_MINIMA_SGP4` on 120 s grid | Independent 0.1 s & 1.0 s brute-force SGP4 scans | `4.5677 km @ 1454.33 s` vs `4.5703 km @ 1454.30 s` | `< 0.1 km` | **YES (within local bracket)** |
| **2D B-Plane Collision Probability ($P_c$)** | `compute_b_plane_pc` (32×64 Gauss-Legendre) | Analytical isotropic formula & independent `scipy.integrate.dblquad` (isotropic, anisotropic, rotated, ill-conditioned) | Analytical `rel_err = 4.01e-14`; `dblquad` match `rel < 1e-4` | `1e-4` rel | **YES (linear encounter assumption)** |
| **CDM 6×6 STM Covariance Propagation** | `_compute_j2_stm` ($\Phi C_0 \Phi^T$) in `cdm_parser.py` | Validated 6×6 PD check + linearized two-body+$J_2$ STM; 3×3-only off-TCA refused | `Pc` computed for 6×6 off-TCA CDM; `None` (`UNSUPPORTED_COVARIANCE_EPOCH`) for 3×3-only | N/A | **YES (zero process noise)** |
| **Inertial Frame Transformations (`TEME/J2000/GCRF`)** | `frames.transform_state_and_covariance` (IAU-76/FK5) | Orthogonality ($R^T R = I$), $\det(R)=1$, round-trip `< 1e-9 km` | `err < 1e-12`, `det = 1.0` | `1e-9 km` | **PARTIAL (no external EOP; ~arcsec)** |
| **RTN-to-Inertial Covariance Rotation** | `rtn_to_teme_matrix` ($R C_{RTN} R^T$) | Orthonormality & determinant check | `err = 0.0`, `det = 1.0` | `1e-12` | **YES** |
| **Radial-Band Screening Prefilter** | `use_radial_prefilter=True` vs `False` | Full unfiltered $O(n^2)$ pairwise scan | Identical event count & miss distances (`N=21`, `N=120`) | Exact | **YES** |
| **Live CelesTrak & ESA DISCOS Ingestion** | Live HTTP GET to `celestrak.org` & DISCOSweb | External live APIs | CelesTrak returned HTTP `403` (sandbox); DISCOS token unset | N/A | **BLOCKED (environment)** |
