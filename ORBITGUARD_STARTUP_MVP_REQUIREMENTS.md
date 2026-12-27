# OrbitGuard — Startup MVP Requirements

**Target:** Transition from single-user research prototype to a reliable, hosted, single-to-multi-tenant **Startup MVP** (explicitly NOT an operationally certified flight-safety system).

---

## P0 — Critical Requirements for Startup MVP

1. **Reproducible Packaging & Production Entrypoint (`P0-1`)**
   - Add `scipy` to `backend/requirements.txt` (currently imported by `probability.py` but omitted from manifest).
   - Separate dev `run.py` (`reload=True`) from production `uvicorn app.main:app` entrypoint; add `Dockerfile` + `docker-compose.yml` + GitHub Actions CI (`pytest` + `npm run build`).
   - Make `FRONTEND_ORIGINS` (`config.py`) configurable via `ORBITGUARD_CORS_ORIGINS`.

2. **Durable Background Job Queue & Structured Logging (`P0-2`)**
   - Replace in-memory `_JOBS` dict (`main.py`) with SQLite/Redis-backed job state so jobs survive restarts and work across multiple workers.
   - Add Python `logging` with structured JSON request/job IDs and error-safe HTTP exception handlers.

3. **Authentication, Tenant Isolation & API Protection (`P0-3`)**
   - Add API-key / JWT authentication (`Depends`), per-tenant scoping on `screening_runs`, `spacecraft_dimensions`, and `maneuver_analyses`, request-size limits on CDM payloads, and rate limiting.

4. **Database Schema Migrations (`P0-4`)**
   - Introduce `alembic` (or versioned SQL migration runner) for `history.py` and `dimensions.py` instead of `CREATE TABLE IF NOT EXISTS` DDL alone.

5. **Live External Integration Verification (`P0-5`)**
   - Run and pass `test_live_celestrak_ingestion_when_online`, `test_live_esa_discos_lookup_when_configured`, and `astropy`/`pyerfa` frame comparison in a networked CI/staging environment.

---

## P1 — Reliability, Customer Usability & Integration

6. **Satellite Fleet Watchlist & Automated Scheduled Screening (`P1-1`)** — *Requires customer confirmation*
   - Allow users to register a NORAD watchlist (e.g., 1–50 protected assets) and run scheduled screening against `active.tle` / Space-Track.
7. **Alerting & Webhook / Email Notifications (`P1-2`)** — *Requires customer confirmation*
   - Trigger configurable alerts when a watched asset crosses a `threshold_km` or `Pc` trigger, preserving `Risk Score ≠ Pc` and `SAMPLE`/`LIVE` labels.
8. **Validated Full-Catalog Screening (`N=14,000+`) (`P1-3`)**
   - Benchmark and optimize `use_spatial_hash=True` (vectorized/multiprocessed) on full `active.tle` (`16,010` objects) against a brute-force subset before raising `MAX_OBJECTS_PER_RUN`.
9. **Frontend Automated Unit/Component Tests (`P1-4`)**
   - Add Vitest component tests for `FlightDrawer`, `GuidedDemoBar`, `HistoryPanel`, and `exportUtils.js` alongside Playwright E2E.

---

## P2 — Advanced Capabilities & Future Research

10. **Space-Track / Operator OEM Ephemeris Ingestion (`P2-1`)** — *Requires customer confirmation*
11. **6×6 Process Noise ($Q \neq 0$) & Special Perturbations (Drag + SRP) (`P2-2`)**
12. **Post-Output Numeric Verifier Live Provider Suite (`P2-3`)**
