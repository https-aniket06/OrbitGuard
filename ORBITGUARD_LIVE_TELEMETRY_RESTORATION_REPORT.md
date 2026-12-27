# OrbitGuard — Live Telemetry Restoration Report

## 1. Original Root Cause
Live CelesTrak (`https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=tle`) was reachable from the host network (`HTTP 200 OK`), so the telemetry failure was caused by five codebase/integration defects rather than upstream CelesTrak unavailability:
1. **Missing Telemetry Status & Refresh API**: No `/api/telemetry/status`, `/api/telemetry/refresh`, or `/api/telemetry/catalog` endpoints existed; `/api/health` returned only service liveness.
2. **Hardcoded Frontend Telemetry State**: `DeckHeader.jsx` hardcoded `FEED: LIVE NETWORK` and `App.jsx` hardcoded `LIVE TELEMETRY` whenever `!useSampleData`, with zero telemetry polling, zero error/freshness visibility, and no manual retry control.
3. **CORS Port Mismatch**: `backend/app/config.py` `_DEFAULT_ORIGINS` only allowed port `5173`, omitting `http://localhost:5174` and `http://127.0.0.1:5174`.
4. **Missing TLE Validation & Upstream Resilience**: `tle_fetcher.py` lacked mod-10 TLE checksum validation, `(connect, read)` timeouts, `User-Agent` headers, exponential backoff + jitter for transient `5xx`/timeouts, `403`/`429` cooldown protection, concurrent refresh locking, atomic cache writes, and SQLite state persistence.
5. **Raw Exception Leakage**: `tle_fetcher.py` forwarded raw `str(exc)` into `api_fetch_error` and `HTTP 502` responses.

## 2. Files Inspected
- `orbitguard/backend/app/config.py`
- `orbitguard/backend/app/tle_fetcher.py`
- `orbitguard/backend/app/main.py`
- `orbitguard/backend/app/models.py`
- `orbitguard/backend/app/migrations.py`
- `orbitguard/backend/app/scheduler.py`
- `orbitguard/backend/data/sample_tles.txt`
- `orbitguard/frontend/vite.config.js`
- `orbitguard/frontend/src/api.js`
- `orbitguard/frontend/src/App.jsx`
- `orbitguard/frontend/src/components/DeckHeader.jsx`
- `orbitguard/frontend/src/components/ControlDeck.jsx`

## 3. Files Modified & Created
- **Modified**:
  - `orbitguard/backend/app/config.py`
  - `orbitguard/backend/app/migrations.py`
  - `orbitguard/backend/app/models.py`
  - `orbitguard/backend/app/tle_fetcher.py`
  - `orbitguard/backend/app/scheduler.py`
  - `orbitguard/backend/app/main.py`
  - `orbitguard/backend/tests/test_phase17_mvp_foundation.py` (updated expected migration version `3 -> 4`)
  - `orbitguard/frontend/src/api.js`
  - `orbitguard/frontend/src/App.jsx`
  - `orbitguard/frontend/src/components/DeckHeader.jsx`
  - `orbitguard/frontend/src/components/ControlDeck.jsx`
- **Created**:
  - `orbitguard/backend/tests/test_live_telemetry_restoration.py`
  - `orbitguard/ORBITGUARD_LIVE_TELEMETRY_RESTORATION_REPORT.md`

## 4. Exact Defects Discovered & Fixes Implemented
1. **CORS (`config.py`)**: Added `http://localhost:5174,http://127.0.0.1:5174` to `_DEFAULT_ORIGINS` and added configurable `TELEMETRY_REFRESH_SECONDS`, `TELEMETRY_CONNECT_TIMEOUT`, `TELEMETRY_READ_TIMEOUT`, `TELEMETRY_COOLDOWN_SECONDS`.
2. **SQLite Persistence (`migrations.py`)**: Added migration `4` (`telemetry_state` table) to persist `status`, `source`, `fetched_at_iso`, `last_successful_fetch_iso`, `record_count`, `freshness_seconds`, `error_code`, `error_message`, and `cooldown_until_iso`.
3. **Ingestion & Resilience (`tle_fetcher.py`)**:
   - Added `validate_tle_checksum` and `validate_tle_pair` (length `>= 69`, matching NORAD IDs, valid epoch, mod-10 checksums).
   - Added `TLEUpstreamError` with sanitized `error_code`/`user_message`, `(5s, 15s)` timeouts, `User-Agent`, HTML/JSON payload rejection, exponential backoff + jitter on `5xx`/timeouts, `403`/`429` cooldown enforcement, per-group `threading.Lock`, and atomic `.tle.tmp` cache replacement.
   - Implemented `get_telemetry_status()` and `refresh_telemetry()` supporting `LIVE`, `CACHED`, `SAMPLE`, `STALE`, `OFFLINE`, and `ERROR`.
4. **Background Refresh (`scheduler.py`)**: Added `_maybe_refresh_telemetry()` to the scheduler loop at `TELEMETRY_REFRESH_SECONDS` intervals.

## 5. API Changes (`main.py`, `models.py`)
- Added `TelemetryStatusResponse` and `TelemetryCatalogResponse` schemas.
- Added:
  - `GET /api/telemetry/status?group=...&use_sample_data=...`
  - `POST /api/telemetry/refresh?group=...&use_sample_data=...&force_refresh=...`
  - `GET /api/telemetry/catalog?group=...&use_sample_data=...`
- Preserved `/api/health`, `/api/tles`, and all existing conjunction/monitoring routes.

## 6. Frontend Changes (`api.js`, `App.jsx`, `DeckHeader.jsx`, `ControlDeck.jsx`)
- Added `getTelemetryStatus`, `refreshTelemetry`, and `getTelemetryCatalog` to `api.js`.
- Added 30s telemetry polling in `App.jsx` with `AbortController` + `clearInterval` cleanup on unmount/group/mode change.
- Replaced hardcoded `LIVE NETWORK` / `LIVE TELEMETRY` labels in `DeckHeader.jsx` and `App.jsx` with real backend `telemetry.status` (`LIVE`, `CACHED`, `SAMPLE`, `STALE`, `OFFLINE`, `ERROR`) and satellite count.
- Added **TELEMETRY & NETWORK** status card in `ControlDeck.jsx` showing source, last update time, freshness age, sanitized error alert, and **REFRESH / RETRY TELEMETRY** button.

## 7. Data-Source Architecture
- `LIVE`: Freshly fetched & checksum-validated upstream CelesTrak TLEs (`source="celestrak_live"`).
- `CACHED`: Disk cache within `CACHE_TTL_SECONDS` (`source="celestrak_cache"`).
- `STALE`: Disk cache older than `CACHE_TTL_SECONDS` or preserved after upstream failure (`source="celestrak_stale_cache"`).
- `SAMPLE`: Explicitly toggled `sample_tles.txt` (`source="sample_file"`).
- `OFFLINE` / `ERROR`: No usable cache or invalid payload (`source="none"`), with sanitized `error_code` and `error_message`.

## 8. Test & Production Build Results
- **Backend `pytest`** (`orbitguard/backend`): **`107 passed, 2 skipped, 1 warning in 64.72s`** (`109` collected; `2` skipped require external `astropy`/`pyerfa`).
- **Frontend Production Build** (`cd orbitguard/frontend; npm run build`): **`vite v8.3.0` built `2289` modules in `1.21s`** (`dist/assets/index-CJRJdvup.js`, `457.87 kB`).

## 9. Local End-to-End & External Connectivity Verification
- **`e2e_phase13.py` + `e2e_phase18_monitoring.py`** (`http://127.0.0.1:8000` + `http://localhost:5173`):
  - `PHASE13_E2E_PASS: health=ok, rows=1, console_errors=0, page_errors=0`
  - `PHASE18_MONITORING_E2E_PASS: console_errors=0, page_errors=0`
- **`e2e_telemetry_5174.py`** (`http://127.0.0.1:8000` + `http://localhost:5174`, live CelesTrak outside sandbox):
  - `TELEMETRY_5174_E2E_PASS: live='FEED: LIVE (2584 SAT) / v0.1.0' | sample='FEED: SAMPLE (3 SAT) / v0.1.0' | console_errors=0 | page_errors=0`
  - Confirmed genuine live CelesTrak retrieval (`2,584` validated TLE records) and clean UI switching between `LIVE` and `SAMPLE` modes.

## 10. Remaining Limitations
- Two external `astropy`/`pyerfa` frame comparison tests remain skipped in the offline test environment.
- Live CelesTrak connectivity requires outbound HTTPS access (`celestrak.org`); when blocked or rate-limited, OrbitGuard safely degrades to `STALE` cache or `OFFLINE` without fabricating data.
- No Git commit or push was performed (awaiting explicit user authorization).

## 11. Commands to Start the Application
From `orbitguard/`:
```powershell
# Terminal 1 — Backend (http://127.0.0.1:8000)
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend (http://localhost:5174)
cd frontend
npm run dev -- --port 5174
```

## 12. Final Classifications
- **`LIVE TELEMETRY VERIFIED`**
- **`CACHED TELEMETRY VERIFIED`**
- **`SAMPLE MODE VERIFIED`**
