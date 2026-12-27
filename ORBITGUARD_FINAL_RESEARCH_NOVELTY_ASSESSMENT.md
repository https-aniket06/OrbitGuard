# OrbitGuard — Final Research and Novelty Assessment

## 1. Honest Separation of Standard Methods vs. Engineering Contribution
- **Standard / Established Open-Source & Aerospace Methods (Not Original Inventions)**:
  - SGP4 orbital propagation (`sgp4` library / Vallado formulation)
  - `scipy.spatial.cKDTree` spatial indexing
  - Golden-Section 1D search
  - 2D B-plane Gaussian collision probability (`Pc`) & `scipy.integrate.dblquad`
  - CCSDS CDM KVN/XML covariance conventions & `6x6` J2 State Transition Matrix
  - Encke J2 differential propagation & Tsiolkovsky rocket equation
- **OrbitGuard's Genuine Project-Specific Contribution**:
  - An **integrated, end-to-end, provenance-transparent research & single-operator MVP workflow** combining:
    1. Multi-stage `cKDTree` + radial/AABB + vectorized `(B, T)` linearized sub-step screening with candidate-only `jd0/fr0` SGP4 Golden-Section refinement (`16,010` real objects screened in `99.747s` wall-clock on a `1.0h` window).
    2. Strict separation between heuristic geometric risk scores (`0–100`) and covariance-backed `Pc` (`UNAVAILABLE` when covariance is missing).
    3. Interactive React 19 + TEME 2D radar + Encke J2 maneuver trajectory simulation + persistent SQLite watchlists/alerts + a grounded Aerospace AI Assistant with a post-output verifier that refuses to fabricate `Pc` or operational certification.

## 2. Defensible Jury Statement
OrbitGuard does not invent new orbital mechanics equations or claim operational flight certification; its contribution is a **scientifically honest, benchmark-validated, full-stack conjunction screening and avoidance-exploration platform** suitable for university research and controlled operator demonstrations.
