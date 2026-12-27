# OrbitGuard — Startup Product Gap Analysis

**Date:** 2026-12-27  
**Baseline:** `main` @ `30107e113b66db3321af1cfa96f7d54a0de9e9f1` (`87 passed, 2 skipped` in `pytest`; `vite build` & Playwright E2E passed)  
**Classification:** Benchmark-Validated Research Prototype (NOT a startup MVP, NOT production SaaS, NOT operationally certified)

---

## 1. Executive Summary: Prototype vs. Startup MVP vs. Operational System
- **What OrbitGuard Genuinely Accomplishes:** End-to-end SGP4 screening with exact radial/AABB pruning, multi-local-minima Golden-Section TCA refinement, covariance-gated 2D B-plane $P_c$ (validated vs `scipy.integrate.dblquad`), CCSDS CDM KVN/XML subset parsing (`COV_REF_FRAME`/`ITRF` rejection + 6×6 $J_2$ STM), Encke $J_2$ maneuver simulation, deterministic Grounded AI Assistant with post-output numeric verification, SQLite history, and strict `LIVE`/`SAMPLE` provenance.
- **What Prevents It from Being a Startup Product:** Single-user localhost architecture (`CORS` locked to `:5173`, `reload=True` in `run.py`), zero authentication/multi-tenancy, in-memory job queue (`_JOBS` lost on restart), missing `scipy` in `requirements.txt`, no CI/CD or containerization, no automated scheduled screening/alerting, `MAX_OBJECTS_PER_RUN = 60` cap, and unverified `N=14,000+` / external SOFA frame references.

---

## 2. Audit Across All 18 Product & Engineering Areas

| # | Audit Area | Current State (Repo Evidence) | Gap to Startup MVP |
|---|---|---|---|
| 1 | **Product Architecture & Maintainability** | Clean modular FastAPI (`backend/app/*.py`) + React 19/Vite (`frontend/src/`) | Preserve architecture; add `scipy` to `requirements.txt`, remove dev `reload=True` in prod entrypoint, archive `reference/` |
| 2 | **Scientific Correctness & Validation** | 87 tests pass; $P_c$, TCA, STM, Encke $J_2$ matched `SciPy` (`dblquad`, `DOP853`, `minimize_scalar`) | `astropy`/`pyerfa` unavailable offline; external SOFA/ERFA frame vectors unverified; `Q=0` STM |
| 3 | **Orbital Data Ingestion & Provenance** | `tle_fetcher.py` supports CelesTrak GP/TLE + disk cache + `LIVE`/`SAMPLE` isolation | Live CelesTrak blocked (`403`) in sandbox; no Space-Track.org / OEM / ephemeris connector; no automated cron ingestion |
| 4 | **Large-Catalog Screening & Performance** | `N=1000` in `18.880 s` (`use_spatial_hash=True`, `42.67 MB`); `MAX_OBJECTS_PER_RUN=60` in API | `N=14,000+` (`16,010` in `active.tle`) unverified; `use_spatial_hash` defaults `False`; no worker pool |
| 5 | **Collision Probability & Covariance** | Validated 2D B-plane $P_c$ + sharp-peak `dblquad` fallback; `UNAVAILABLE` without covariance | TLE-only users get no $P_c$; CDM upload is manual paste/upload only (no automated CDM inbox) |
| 6 | **Maneuver Evaluation & Optimization** | Encke $J_2$ RK4 (impulsive + finite-burn), Tsiolkovsky constraints, secondary screening | Omits drag/SRP/attitude/power; no multi-objective $\Delta V$ optimizer or burn-window schedule |
| 7 | **Backend Reliability & Concurrency** | `_JOBS_LOCK` + TTL eviction (`3600 s`, `100` jobs) in `main.py` | In-memory `_JOBS` dict fails under multi-worker (`--workers > 1`) and loses active jobs on restart |
| 8 | **Frontend Usability & Workflow** | Tactical dashboard, `FlightDrawer`, `Projection.jsx` (2D TEME), `GuidedDemoBar` | No Vitest/Jest unit tests; no asset-watchlist / fleet-filter view; no 3D WebGL view |
| 9 | **Auth, Authorization & Multi-User** | None (`Depends`/auth absent in `main.py`) | Required for any hosted SaaS: API keys / JWT auth, org/tenant isolation, RBAC |
| 10 | **Security & Sensitive Data Handling** | `.gitignore` excludes `.env`/`*.db`; `assistant.py` has numeric verifier; `422` input bounds | No rate limiting, no request-size limits on CDM uploads, `CORS` hardcoded to localhost in `config.py` |
| 11 | **Database Architecture & Persistence** | SQLite (`orbitguard_history.db`, 5 tables, `init_db` DDL) | No schema migrations (`alembic`), no tenant_id scoping, single-writer SQLite lock risk under scale |
| 12 | **Monitoring, Logging & Recovery** | Zero `logging` / structured logs / metrics in `backend/app/*.py` | Need structured JSON logging, `/api/health` readiness/liveness split, error tracking, job recovery |
| 13 | **Deployment, CI/CD & Environments** | `.github`, `Dockerfile`, `docker-compose.yml` all absent; `scipy` missing from `requirements.txt` | Need GitHub Actions CI (`pytest` + `npm run build`), `Dockerfile`, pinned `requirements.txt`, env-driven config |
| 14 | **API Contracts & Integration** | 15+ REST endpoints with Pydantic schemas; OpenAPI `/docs` | No API versioning (`/api/v1`), no webhook/callback notifications, no rate-limit headers |
| 15 | **Customer Reporting & Alerting** | Manual JSON/CSV/PDF export (`exportUtils.js`) | No scheduled watchlist screening, no threshold-triggered email/Slack/webhook alerts |
| 16 | **Operational Limitations & Safety** | Explicit `NOT_FLIGHT_READY`, `UNAVAILABLE` $P_c$, 2D Z-axis disclaimers | Must retain all safety disclaimers in commercial UI/exports (liability & scientific honesty) |
| 17 | **Commercial Differentiation** | Honest uncertainty gating + Encke simulation + grounded AI explainer | Needs customer-specific fleet watchlists & automated CDM ingestion to differentiate beyond research tools |
| 18 | **Technical Risks & Cost** | Low infra footprint today (single-node Python + React) | Scaling to `N=14,000+` multi-tenant screening increases compute/queue complexity |

---

## 3. Top 5 Engineering, Scientific, and Product Gaps
- **Top 5 Engineering Gaps:** (1) Missing `scipy` in `backend/requirements.txt` & dev `reload=True` in `run.py`; (2) In-memory `_JOBS` incompatible with multi-worker/restart recovery; (3) Zero auth/multi-tenancy/rate-limiting; (4) No CI/CD, Docker, or structured logging/migrations; (5) API `MAX_OBJECTS_PER_RUN = 60` + unbenchmarked `N=14,000+` spatial hashing.
- **Top 5 Scientific Gaps:** (1) Unverified external SOFA/ERFA frame vectors (`astropy`/`pyerfa` unavailable offline); (2) `Q=0` zero process noise in 6×6 $J_2$ STM; (3) Unmodeled drag/SRP/attitude in maneuver propagation; (4) TLE-only runs lack covariance (`Pc = UNAVAILABLE`); (5) Live CelesTrak/DISCOS/IERS EOP unverified in offline sandbox.
- **Top 5 Product & Customer Gaps:** (1) No fleet/NORAD watchlist management; (2) No automated periodic screening or webhook/email alerting; (3) No Space-Track / operator ephemeris (OEM) ingestion; (4) Manual-only CDM evaluation workflow; (5) No user accounts or saved organization settings.

---

## 4. Architecture Verdict & Features NOT to Build Yet
- **Architecture Verdict:** **Preserve** the existing FastAPI + React/Vite + modular astrodynamics architecture; harden its boundaries (durable job queue, auth, Postgres/SQLite migrations, Docker/CI) rather than rewriting.
- **Do NOT Build Yet:** Autonomous flight-command uplinks, custom 3D WebGL game-engine scenes, unverified ML collision predictors, or multi-region Kubernetes before validating actual customer workflows.
