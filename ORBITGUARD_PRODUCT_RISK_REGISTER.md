# OrbitGuard — Product & Technical Risk Register

**Date:** 2026-12-27  
**Baseline:** `main` @ `30107e1`

| ID | Risk | Category | Likelihood | Impact | Current Mitigation | Required Action (Priority) |
|---|---|---|---|---|---|---|
| **R1** | `scipy` missing from `backend/requirements.txt` causes fresh-install crash on sharp-peak $P_c$ | Engineering / Deployment | High | High | Works in dev env where `scipy` is pre-installed | Pin `scipy` in `requirements.txt` + add CI clean-install test (**P0**) |
| **R2** | In-memory `_JOBS` dict loses active jobs on restart & fails with `--workers > 1` | Reliability | High | High | Single-worker `run.py`, TTL eviction (`3600 s`) | Move job state to SQLite/Redis (**P0**) |
| **R3** | Unauthenticated API endpoints allow unauthorized screening/history access in hosted deploy | Security | High | Critical | Localhost-only CORS (`:5173`) | Add API-key/JWT auth + tenant scoping + rate limits (**P0**) |
| **R4** | `frames.py` lacks external `astropy`/`pyerfa` vector validation | Scientific | Medium | Medium | Internal orthogonality/round-trip (`<=3.35e-16`), `ITRF` rejection | Run `astropy`/`pyerfa` vector comparison in networked env (**P0**) |
| **R5** | Live CelesTrak (`403` offline) & ESA DISCOS (no token) unverified in sandbox | Data Ingestion | Medium | Medium | Strict `LIVE`/`SAMPLE` isolation + unit tests with mocks | Run live tests in networked CI (**P0**) |
| **R6** | `N=14,000+` full-catalog screening unverified; API capped at `60` objects | Scalability | High | High | `N=1000` verified in `18.88 s` (`use_spatial_hash=True`), `MAX_OBJECTS_PER_RUN=60` | Vectorize spatial hashing & benchmark `N=16,010` (**P1**) |
| **R7** | TLE-only runs yield `Pc = UNAVAILABLE`; users may misread 0–100 Risk Score as $P_c$ | Product / Safety | Medium | High | Explicit UI/export/AI `Risk Score ≠ Pc` & `UNAVAILABLE` labels | Preserve disclosures; add CDM/OEM ingestion (**P1/P2**) |
| **R8** | Zero process noise (`Q=0`) in 6×6 $J_2$ STM (`cond=1.76e18` at 48 h HEO) | Scientific | Medium | Medium | 72 h propagation cap + explicit `Q=0` disclosure | Add process-noise model $Q$ (**P2**) |
| **R9** | Maneuver engine omits drag, SRP, attitude slewing, and power constraints | Scientific / Safety | Medium | High | Explicit `NOT_FLIGHT_READY` & `DETERMINISTIC_SEPARATION_*` labels | Keep deterministic framing; add SP force models (**P2**) |
| **R10** | SQLite write-locking under concurrent multi-user writes | Database | Medium | Medium | 10 s deduplication, `PRAGMA foreign_keys = ON` | Add `alembic` migrations; plan Postgres option for SaaS (**P0/P1**) |
