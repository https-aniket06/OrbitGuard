# OrbitGuard Phase 17.1 — Deployment Verification & Release Audit Report

**Date:** 2026-12-27  
**Starting Commit:** `e5f7edc07bba3fb0b9690af901d34e642064fed3` (`main`, clean working tree)  
**Classification:** **DEPLOYMENT FOUNDATION PARTIALLY VERIFIED** *(Backend/Frontend/Migrations/Auth/Logging/CI verified locally; live Docker Engine container execution & GitHub Actions remote runtime not executed in offline sandbox)*

---

## 1. Defects Reproduced & Fixed
1. **SQLite Connection & Non-Atomic `executescript` Migration Risk (`backend/app/migrations.py`, `backend/app/jobs_store.py`):**
   - *Reproduced:* `with sqlite3.connect(...)` did not close connections on Windows (`PermissionError: WinError 32` on temp DB cleanup), and `conn.executescript(sql)` committed implicitly before running, preventing atomic rollback on mid-migration SQL failure.
   - *Fix:* Wrapped all connections in `contextlib.closing(...)` and executed migration statements inside `with conn:` transactions. Added regression test `test_failed_migration_rolls_back_atomically` in `test_phase17_mvp_foundation.py`.
2. **Runtime API-Key Header Support in Frontend (`frontend/src/api.js`):**
   - *Reproduced:* `api.js` had no mechanism to attach `X-API-Key` when `ORBITGUARD_API_KEY` is enabled on the backend.
   - *Fix:* Added optional runtime `sessionStorage.getItem("orbitguard_api_key")` -> `X-API-Key` header in `request()`, keeping secrets completely out of the Vite bundle (`dist/` scanned clean). *(Note: Browser-stored `sessionStorage` keys are an operator access token, not a server-side secret.)*

---

## 2. Independent Verification Matrix (Sections 1–13)

| Check | Status | Evidence |
|---|---|---|
| Backend installs from `requirements.txt` (`scipy==1.18.0` declared) | **VERIFIED PASS** | `requirements.txt` + `93 passed, 2 skipped` in `pytest` |
| Backend production config fail-fast (`ORBITGUARD_ENV=production`) | **VERIFIED PASS** | `phase17_1_checks.py` (`returncode != 0` without key) |
| Frontend `npm run build` (`vite build`) | **VERIFIED PASS** | `720ms`, `2288` modules; zero secrets in `dist/` |
| Docker Compose YAML syntax (`docker compose config --quiet`) | **VERIFIED PASS** | `compose_exit=0` |
| Docker Engine build & container runtime (`docker compose up`) | **NOT VERIFIED** | `DOCKER DEPLOYMENT: NOT EXECUTED — ENVIRONMENT LIMITATION` (no Docker Engine daemon in sandbox) |
| Fresh DB migration, idempotency & atomic rollback | **VERIFIED PASS** | `phase17_1_checks.py` + `test_failed_migration_rolls_back_atomically` |
| Legacy DB upgrade & data preservation | **VERIFIED PASS** | `phase17_1_checks.py` + `test_sqlite_migrations_idempotent_and_preserve_legacy_data` |
| Auth (`401`/`200`), rate limit (`429`), CDM cap (`422`), `X-Request-ID` | **VERIFIED PASS** | `test_phase17_mvp_foundation.py` + `phase17_1_checks.py` |
| Structured JSON logging (0 secret leaks) | **VERIFIED PASS** | `phase17_1_checks.py` (3 JSON records, keys absent) |
| Durable job persistence & `INTERRUPTED` restart recovery | **VERIFIED PASS** | `test_durable_job_persistence_and_restart_recovery` |
| Clean-start Playwright E2E integration | **VERIFIED PASS** | `PHASE13_E2E_PASS: health=ok, rows=1, console_errors=0, page_errors=0` |
| GitHub Actions CI workflow (`.github/workflows/ci.yml`) | **PARTIAL** | YAML & local commands verified; `GITHUB ACTIONS RUNTIME: NOT VERIFIED` |

---

## 3. Exact Test Counts & Remaining Work
- **Backend `pytest orbitguard\backend -v`:** **93 passed, 2 skipped, 1 warning in 45.11s** (`test_live_celestrak_ingestion_when_online` and `test_live_esa_discos_lookup_when_configured` skipped offline).
- **Frontend `npm run build`:** Passed (`720ms`).
- **Playwright E2E (`e2e_phase13.py`):** Passed (`0` console/page errors).
- **Remaining P0/P1/P2:** Execute `docker compose up --build` on a host with Docker Desktop running, inspect GitHub Actions run on `main`, and proceed to P1 (watchlists, scheduled screening, `N=14,000+` vectorized hashing).
