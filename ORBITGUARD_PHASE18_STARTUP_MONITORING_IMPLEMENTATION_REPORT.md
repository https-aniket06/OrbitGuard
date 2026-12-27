# OrbitGuard Phase 18 — Startup Monitoring & Scalability Implementation Report

**Date:** 2026-12-27  
**Starting Commit:** `69f74187345d264a24787fe930cf880a0389c1c9` (`main`)  
**Classification:** **SINGLE-OPERATOR STARTUP MVP FOUNDATION (NOT operationally certified, NOT flight-ready)**

---

## 1. Architecture & Implemented Features
1. **Persistent Satellite Watchlists (`backend/app/monitoring.py`, `migrations.py` v3):**
   - SQLite `watchlists` table scoped by `owner_scope` (`X-Operator-Scope`, default `'default'`).
   - Validates NORAD IDs (`1–9` digits, no duplicates), intervals (`1–10080 min`), horizons (`0–336 h`), thresholds (`0–5000 km`), and geometric risk thresholds (`0–100`, explicitly documented as configurable demo thresholds, NOT operational collision criteria).
   - Soft-delete (`deleted_at_iso`) preserves associated historical runs and alerts.
2. **Automated Scheduled Screening (`backend/app/scheduler.py`):**
   - Single-process `WatchlistScheduler` started/stopped in `main.py` lifespan.
   - Polls enabled watchlists (`next_run_at_iso <= now`), prevents per-watchlist overlapping runs, handles missed schedules with single-pass advancement (no catch-up bursts), logs failures without disabling watchlists, and persists job status via `jobs_store.py`.
3. **Alert Lifecycle & Notifications (`monitoring.py`):**
   - `monitoring_alerts` (`NEW` → `ACKNOWLEDGED` / `RESOLVED` / `DISMISSED`) + `alert_audit_log`.
   - Deterministic deduplication by `(owner_scope, watchlist_id, sorted_pair, 15-min TCA bucket)`.
   - `notifications` table: `IN_APP` (`DELIVERED`) + optional SMTP `EMAIL` (`ORBITGUARD_SMTP_*`; bounded 3 retries; reports `EMAIL NOTIFICATION DELIVERY: DISABLED — CONFIGURATION REQUIRED` when unconfigured).
4. **Frontend Monitoring Workflow (`frontend/src/components/MonitoringPanel.jsx`, `App.jsx`, `api.js`):**
   - Added `MONITORING` tab for watchlist creation, `RUN NOW`, `PAUSE`/`ENABLE`, soft-delete archive, alert `ACK`/`RESOLVE`/`DISMISS`, and `SAMPLE`/`LIVE` badges.
5. **SQLite Concurrency Hardening (`migrations.py`, `monitoring.py`):**
   - Enabled `PRAGMA journal_mode=WAL;` and `_ensure_migrated()` guard to avoid write-lock contention on concurrent `GET` reads.

---

## 2. `N=14,000+` Real-Catalog Scalability Benchmark (`active.tle`, `16,010` records)
**Environment:** Python 3.14.5 on `Windows-11-10.0.26300-SP0`, `active.tle` (`16,010` real CelesTrak records), `threshold_km = 25.0`, `step_seconds = 60.0`, `refine_tca = True`, `use_spatial_hash = True`.

| `N` Objects | Window | Prop (s) | Hash Candidates (`time`) | Full Screen+Refine (s) | Peak Mem (MB) | Events | Status |
|---:|---:|---:|---:|---:|---:|---:|---|
| **1,000** | 1 h | 0.461 | 20,706 (2.985 s) | 13.894 | 11.07–14.68 | 24 | **VERIFIED PASS** |
| **1,000** | 6 h | 3.298 | — | 70.565 | 39.62 | 99 | **VERIFIED PASS** |
| **5,000** | 1 h | 1.746 | 1,090,905 (18.010 s) | > 240 s (timeout) | 152.40 | — | **PARTIAL (bottleneck exposed)** |
| **14,000** | 1 h | 7.097 | > 120 s (timeout) | — | 56.80 (prop) | — | **PARTIAL (prop only)** |
| **16,010** | 1 h | 5.647 | — | — | 64.85 (prop) | — | **PARTIAL (prop only)** |

- **Root Bottleneck Identified:** With `refine_tca=True`, `cell_size = threshold_km + 12 * dt_step = 745 km`. In dense LEO/Starlink shells, `745 km` voxels group thousands of satellites into neighboring cells, generating `1.09M+` candidate `(i, j)` Python tuples at `N=5,000` (and millions at `N=14,000+`) inside a pure-Python `set`, exceeding single-process interactive budgets. Solving `N=14,000+` end-to-end requires finer spatial-temporal partitioning (e.g., per-timestep vectorized cell distance pruning before pair set insertion) or multiprocessing/Cython kernels.

---

## 3. Verification Results
- **Backend `pytest orbitguard\backend -v`:** **95 passed, 2 skipped, 1 warning in 45.41s** (skipped: `test_live_celestrak_ingestion_when_online` and `test_live_esa_discos_lookup_when_configured`).
- **Frontend `npm run build`:** **Passed** (`vite build` in `904ms`, `2289` modules).
- **Playwright E2E (`e2e_phase13.py` & `e2e_phase18_monitoring.py`):** **Both PASSED** (`0` console errors, `0` page errors).
- **Docker Engine & GitHub Actions Remote Runtime:** **NOT VERIFIED** in offline sandbox.

---

## 4. Remaining Limitations & Customer Confirmations Needed
- Single-process SQLite (`WAL` mode) limits horizontal multi-worker scaling.
- `N=14,000+` full screening+refinement remains **UNVERIFIED** end-to-end (propagation verified at `N=16,010` in `5.647 s` / `64.85 MB`).
- Customer confirmation required for: production alert cadences, email/webhook policies, Space-Track/OEM credentials, and retention durations.
