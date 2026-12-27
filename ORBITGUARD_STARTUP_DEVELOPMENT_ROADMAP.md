# OrbitGuard — Startup Development Roadmap

Each item is grounded in the current repository state (`main` @ `30107e1`).

---

## P0 — Critical Startup MVP Milestones (Do First)

### 1. Reproducible Dependencies, Docker & CI Pipeline
- **Problem Solved:** `scipy` is missing from `backend/requirements.txt`, `run.py` hardcodes `reload=True`, and no CI/Docker exists.
- **Status:** Missing (`backend/requirements.txt`, `.github/`, `Dockerfile`).
- **Missing Functionality:** Pinned `scipy`, production ASGI config, `ORBITGUARD_CORS_ORIGINS`, Dockerfile, GitHub Actions workflow.
- **Dependencies:** None (immediate first milestone).
- **Technical Risks:** Python/Node version drift between local dev and containers.
- **Acceptance Criteria:** Clean container build starts backend+frontend; CI runs `pytest` and `npm run build` on every push.
- **Tests Required:** Container healthcheck + full `pytest` + `vite build`.
- **Customer Confirmation Required?** No.

### 2. Durable Job Persistence, Logging & DB Migrations
- **Problem Solved:** In-memory `_JOBS` loses active jobs on restart and breaks multi-worker scaling; zero structured logging or migrations exist.
- **Status:** In-memory `_JOBS` + `init_db()` DDL in `main.py` / `history.py`.
- **Missing Functionality:** Persistent job table/Redis queue, `alembic` migrations, structured JSON logging.
- **Dependencies:** P0-1.
- **Technical Risks:** SQLite write-lock contention under concurrent background workers.
- **Acceptance Criteria:** Jobs survive backend restart; schema upgrades preserve existing history.
- **Tests Required:** Restart-recovery test, concurrent job stress test, migration up/down test.
- **Customer Confirmation Required?** No.

### 3. Authentication, Tenant Isolation & API Hardening
- **Problem Solved:** All endpoints are currently unauthenticated and single-tenant.
- **Status:** Missing (`main.py`).
- **Missing Functionality:** API-key/JWT auth, `tenant_id` scoping in SQLite/Postgres, rate limiting, CDM payload size cap.
- **Dependencies:** P0-2.
- **Technical Risks:** Breaking existing unauthenticated local demo flow unless local dev mode is preserved.
- **Acceptance Criteria:** Unauthenticated requests to protected routes return `401`; Tenant A cannot read Tenant B runs.
- **Tests Required:** Auth unit/integration tests + cross-tenant isolation tests.
- **Customer Confirmation Required?** No (auth model choice may be confirmed with pilot users).

### 4. Networked External Reference Verification (`astropy`/`pyerfa`, CelesTrak, DISCOS)
- **Problem Solved:** External SOFA/ERFA frame vectors and live CelesTrak/DISCOS integrations are unverified in the offline sandbox.
- **Status:** `frames.py` internal checks pass; 2 live tests `SKIPPED` offline; `astropy`/`pyerfa` not installed.
- **Missing Functionality:** Networked test run + optional dev-dependency `astropy`/`pyerfa` comparison suite.
- **Dependencies:** Networked CI runner / `ORBITGUARD_DISCOS_TOKEN`.
- **Technical Risks:** Discrepancies in `teme_to_j2000_matrix` nutation truncation (leading terms vs full IAU-80/2000).
- **Acceptance Criteria:** `frames.py` error bounds against `astropy`/`pyerfa` measured and documented; 2 skipped live tests pass.
- **Tests Required:** `test_phase3_corrections.py` live tests + external frame vector comparison test.
- **Customer Confirmation Required?** No.

---

## P1 — Reliability, Customer Usability & Integration

### 5. Protected-Asset Watchlist & Scheduled Screening
- **Problem Solved:** Operators monitor specific satellites rather than manually clicking "Initialize Screening" on `stations`.
- **Status:** Not implemented (manual run only).
- **Missing Functionality:** Watchlist CRUD, background scheduler, incremental diffing.
- **Dependencies:** P0-2, P0-3.
- **Technical Risks:** Screening latency if watchlist screens against full `active.tle` (`16,010` objects).
- **Acceptance Criteria:** Watchlist screens automatically on schedule and persists only genuine runs.
- **Tests Required:** Scheduler + watchlist persistence + deduplication tests.
- **Customer Confirmation Required?** **Yes** (confirm preferred cadence, catalog sources, and alert thresholds).

### 6. Threshold-Triggered Webhooks / Email Alerts
- **Problem Solved:** Manual dashboard checking is impractical for operational monitoring.
- **Status:** Not implemented.
- **Missing Functionality:** Alert rules (`threshold_km`, `Pc`, `is_stale_tle`), webhook/SMTP dispatcher with `NOT_FLIGHT_READY` disclosures.
- **Dependencies:** P1-5.
- **Technical Risks:** Alert fatigue on TLE-only runs without covariance.
- **Acceptance Criteria:** Alert fires once per new/worsening event with full provenance.
- **Tests Required:** Mocked webhook/SMTP dispatch + deduplication tests.
- **Customer Confirmation Required?** **Yes**.

### 7. Full-Catalog (`N=14,000+`) Vectorized Spatial-Hash Scaling
- **Problem Solved:** Interactive API is capped at `N=60`; `N=14,000+` is unverified (`N=1000` takes `18.880 s` with `use_spatial_hash=True`).
- **Status:** `_generate_spatial_hash_candidates` implemented (`conjunction.py`) but defaults `False`.
- **Missing Functionality:** Vectorized NumPy cell hashing / multiprocessing + `N=16,010` benchmark vs brute-force subset.
- **Dependencies:** P0-2.
- **Technical Risks:** Memory pressure (`pos_stack`) or subtle boundary regressions.
- **Acceptance Criteria:** Full `active.tle` (`16,010` objects) screens in target budget with `0` false negatives vs brute-force subset.
- **Tests Required:** Equivalence + memory + runtime benchmark tests.
- **Customer Confirmation Required?** No.

---

## P2 — Advanced Capabilities & Future Research

- **P2-1: Space-Track / OEM Ephemeris Ingestion** (*Customer confirmation required*)
- **P2-2: Special Perturbations (Drag + SRP) & $Q \neq 0$ STM Covariance**
- **P2-3: Live External LLM Provider Evaluation** (against `_verify_llm_response` guardrails)
