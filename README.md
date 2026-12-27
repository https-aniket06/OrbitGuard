# OrbitGuard

**Intelligent Satellite Conjunction Screening & Operator Decision-Support Platform**  
*By Aniket Parida (DRIEMS University)*

> [!IMPORTANT]
> **Research Prototype Notice:** OrbitGuard is a benchmark-validated **research prototype and single-operator startup MVP**, **NOT** an operationally certified, flight-ready, or mission-qualified collision-avoidance system. TLE/SGP4 predictions and heuristic risk scores must not be used for autonomous maneuver execution or operational flight safety decisions.

OrbitGuard is a full-stack space situational awareness (SSA) and conjunction-screening platform built with **FastAPI**, **SGP4**, **SciPy**, **SQLite**, and **React 19 + Vite**. It ingests live CelesTrak GP/TLE catalogs (or an explicit offline sample catalog), propagates orbital trajectories in the TEME frame, screens close approaches using spatial-temporal `cKDTree` pruning and Golden-Section TCA refinement, evaluates 2D B-plane collision probability ($P_c$) when covariance data is available, simulates hypothetical RTN/Encke-$J_2$ avoidance maneuvers, and supports persistent SQLite watchlists, alerts, and historical tracking.

---

## Table of Contents

- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Project Directory Structure](#project-directory-structure)
- [Technology Stack](#technology-stack)
- [Prerequisites](#prerequisites)
- [Local Installation & Running](#local-installation--running)
  - [Windows (PowerShell)](#windows-powershell)
  - [macOS / Linux](#macos--linux)
  - [Production Build & Preview](#production-build--preview)
- [Environment Variables](#environment-variables)
- [Live Telemetry & Data-Source Semantics](#live-telemetry--data-source-semantics)
- [Offline Sample / Demo Mode](#offline-sample--demo-mode)
- [API Reference](#api-reference)
- [Scientific Methodology & Disclaimers](#scientific-methodology--disclaimers)
- [Database & Persistence](#database--persistence)
- [Security Architecture](#security-architecture)
- [Deployment (Docker & CI)](#deployment-docker--ci)
- [Testing & Validation](#testing--validation)
- [Known Limitations & Issues](#known-limitations--issues)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License & Author](#license--author)

---

## Key Features

- **Resilient CelesTrak Telemetry Ingestion:** Fetches live GP/TLE catalogs from CelesTrak with mod-10 checksum and epoch validation, `(5s, 15s)` connect/read timeouts, exponential backoff with jitter on transient `5xx`/timeouts, `403`/`429` cooldown protection, concurrent refresh locking, atomic `.tle.tmp` disk caching, and SQLite telemetry state persistence.
- **Honest Data-Source States:** Explicitly distinguishes `LIVE`, `CACHED`, `SAMPLE`, `STALE`, `OFFLINE`, and `ERROR` states across backend APIs, UI headers, and exports. Live mode **never** silently falls back to sample data.
- **SGP4 Orbital Propagation:** Vectorized `sgp4_array` propagation in the TEME frame (`km`, `km/s`) with decayed/error-state masking.
- **Scalable Conjunction Screening & TCA Refinement:** Combines radial-band (perigee/apogee) and 3D AABB bounding-box pruning, `scipy.spatial.cKDTree` spatial-temporal candidate generation, vectorized `(B, T)` linearized sub-step bounds, and candidate-only multi-minima Golden-Section SGP4 TCA refinement. Near-zero (`< 0.5 km`) co-located/docked pairs are filtered via `MIN_MEANINGFUL_DISTANCE_KM`.
- **Geometric Risk Scoring vs. B-Plane $P_c$:** Computes a `0–100` heuristic geometric risk index separately from 2D B-plane Gaussian collision probability ($P_c$), which requires validated covariance + hard-body radius (or explicit opt-in parametric sensitivity) and otherwise reports `UNAVAILABLE`.
- **CCSDS CDM & Frame Transformations:** Parses a subset of CCSDS CDM KVN/XML messages, validates `COV_REF_FRAME`, transforms RTN covariance to inertial coordinates, and propagates `6×6` covariance via a linearized two-body + $J_2$ State Transition Matrix (`Q = 0`).
- **Hypothetical Maneuver Simulation:** Evaluates impulsive and finite-burn RTN maneuvers using Encke-$J_2$ differential propagation and Tsiolkovsky propellant checks, with interactive baseline vs. post-maneuver trajectory comparison.
- **Real TEME 2D Orbital Radar:** Plots SGP4-propagated TEME `(x, y)` coordinates with forecast time scrubbing and explicit Z-axis vertical-separation disclosures.
- **Persistent Monitoring & History:** SQLite WAL storage for historical screening runs, TLE snapshots, durable background jobs, recurring single-process watchlists, deduplicated alerts (`NEW`, `ACKNOWLEDGED`, `RESOLVED`, `DISMISSED`), and notification logs.
- **Grounded Aerospace AI Assistant:** Explains screening events using computed run/event records and includes a post-output verifier that rejects fabricated $P_c$ or operational certification claims.
- **Exports:** JSON, CSV, and printable HTML/PDF exports preserving provenance, TLE age, $P_c$ availability, and scientific limitations.

---

## System Architecture

```mermaid
flowchart LR
    CT["CelesTrak GP/TLE API"] -->|"HTTP + Checksum Validation"| TF["tle_fetcher.py + Disk Cache"]
    SM["sample_tles.txt"] -->|"Explicit SAMPLE Mode"| TF
    TF --> PR["propagator.py (SGP4 TEME)"]
    PR --> CJ["conjunction.py (cKDTree + AABB + Golden-Section TCA)"]
    CJ --> RS["risk_scoring.py (0-100 Index)"]
    CJ --> PB["probability.py (2D B-Plane Pc)"]
    CDM["cdm_parser.py + frames.py (6x6 J2 STM)"] --> PB
    CJ --> MN["maneuver.py (RTN Encke J2)"]
    CJ --> DB["SQLite WAL (history, jobs, watchlists, alerts)"]
    API["FastAPI (main.py + security.py)"] --> UI["React 19 + Vite Dashboard"]
```

---

## Project Directory Structure

```text
orbitguard/
├── .github/
│   └── workflows/
│       └── ci.yml                 GitHub Actions CI (backend pytest + frontend build)
├── backend/
│   ├── app/
│   │   ├── assistant.py           Grounded Aerospace AI Assistant + post-output verifier
│   │   ├── cdm_parser.py          CCSDS CDM KVN/XML subset parser & 6x6 J2 STM
│   │   ├── config.py              Central configuration, CORS origins & runtime validation
│   │   ├── conjunction.py         Radial/AABB/cKDTree screening & Golden-Section TCA refinement
│   │   ├── dimensions.py          Spacecraft dimensions registry & optional ESA DISCOS lookup
│   │   ├── frames.py              IAU-76/FK5 inertial & EOP-aware terrestrial transforms
│   │   ├── history.py             SQLite historical runs, TLE snapshots & trend comparison
│   │   ├── jobs_store.py          Durable SQLite background screening jobs & recovery
│   │   ├── logging_utils.py       Structured JSON logger
│   │   ├── main.py                FastAPI routes, lifespan, middleware & error handling
│   │   ├── maneuver.py            RTN Encke-J2 maneuver evaluation & trajectory simulation
│   │   ├── migrations.py          Idempotent versioned SQLite schema migrations (v1-v4, WAL)
│   │   ├── models.py              Pydantic request/response schemas
│   │   ├── monitoring.py          Watchlists, alert deduplication & notification records
│   │   ├── probability.py         2D B-plane Pc integration & covariance validation
│   │   ├── propagator.py          Vectorized SGP4 propagation in TEME frame
│   │   ├── risk_scoring.py        0-100 geometric risk score & urgency classification
│   │   ├── scheduler.py           Single-process watchlist & telemetry refresh scheduler
│   │   ├── security.py            Optional API-key auth & sliding-window rate limiter
│   │   └── tle_fetcher.py         CelesTrak ingestion, checksums, backoff, cache & status
│   ├── data/
│   │   ├── cache/                 Disk cache (*.tle) for CelesTrak groups
│   │   ├── sample_tles.txt        Bundled offline demo catalog (ISS + 2 SIM-DEBRIS)
│   │   └── orbitguard_history.db  Auto-created SQLite database on first run
│   ├── scripts/
│   │   └── gen_sample_tles.py     Generator for sample_tles.txt
│   ├── tests/                     19 pytest modules (109 collected tests)
│   ├── Dockerfile                 Python 3.12 backend container image
│   ├── pytest.ini                 Pytest configuration
│   ├── requirements.txt           Backend Python dependencies
│   ├── run.py                     Development server entrypoint (uvicorn :8000, reload)
│   └── run_prod.py                Production server entrypoint
├── frontend/
│   ├── src/
│   │   ├── components/            ControlDeck, DeckHeader, FlightDrawer, GuidedDemoBar,
│   │   │                          HistoryPanel, KpiStrip, LedgerPanel, MonitoringPanel,
│   │   │                          Panel, ParticleField, Projection, ThreatDock, Toasts
│   │   ├── App.jsx                Root dashboard state, polling & job orchestration
│   │   ├── api.js                 Backend HTTP client (/api/* proxy)
│   │   ├── constants.js           Catalog groups, steps, formatters & KPI derivation
│   │   ├── exportUtils.js         CSV and printable PDF report exporters
│   │   ├── index.css              Dashboard styling
│   │   └── main.jsx               React 19 entrypoint
│   ├── Dockerfile                 Multi-stage Node build + Nginx runtime
│   ├── nginx.conf                 Nginx reverse proxy for /api/* -> backend:8000
│   ├── package.json               Frontend dependencies & Vite scripts
│   └── vite.config.js             Vite dev server (:5173) & /api proxy to :8000
├── reference/                     Scientific reference artifacts
├── docker-compose.yml             Backend + Frontend compose definition
├── README.md                      Primary project documentation
└── SETUP.md                       Quick setup notes
```

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python `3.10+` (`3.12` in CI/Docker), FastAPI `0.115.0`, Uvicorn `0.30.6`, Pydantic `2.9.2`, Requests `2.32.3` |
| **Astrodynamics & Math** | `sgp4`, `numpy`, `scipy` (`cKDTree`, `dblquad`) |
| **Database** | SQLite (WAL mode, versioned migrations `v1–v4`) |
| **Frontend** | React `19.2.0`, Vite `8.3.0`, Framer Motion `13.3.0`, Lucide React `1.16.0` |
| **Testing** | Pytest `8.3+`, FastAPI `TestClient`, Playwright (external E2E) |

---

## Prerequisites

- **Python**: `3.10+` (CI uses `3.12`; verified locally on `3.14.5`)
- **Node.js**: `^20.19.0` or `>=22.12.0` (required by Vite `8.3.0` in `frontend/package.json`)
- **Git**

---

## Local Installation & Running

You need **two terminals**: start the backend first on port `8000`, then start the frontend.

### Windows (PowerShell)

#### 1. Backend (`http://127.0.0.1:8000`)

```powershell
cd orbitguard\backend
```

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1cd
```

```powershell
pip install -r requirements.txt
```

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Verify backend endpoints:
- Health check: `http://127.0.0.1:8000/api/health`
- Swagger UI: `http://127.0.0.1:8000/docs`

*(You can also run `python run.py` for auto-reloading development mode.)*

#### 2. Frontend (`http://localhost:5173` or `http://localhost:5174`)

In a second PowerShell terminal:

```powershell
cd orbitguard\frontend
```

```powershell
npm install
```

```powershell
npm run dev
```

- Open the URL printed by Vite (by default `http://localhost:5173`).
- **Port Fallback Note:** If port `5173` is already in use, Vite automatically increments to `http://localhost:5174`. Both `5173` and `5174` (`localhost` and `127.0.0.1`) are allowed in `backend/app/config.py` default CORS origins, and `frontend/vite.config.js` proxies all `/api/*` requests to `http://localhost:8000`.
- To force port `5174` explicitly:

```powershell
npm run dev -- --port 5174
```

### macOS / Linux

#### 1. Backend (`http://127.0.0.1:8000`)

```bash
cd orbitguard/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

#### 2. Frontend (`http://localhost:5173`)

```bash
cd orbitguard/frontend
npm install
npm run dev
```

### Production Build & Preview

```powershell
cd orbitguard\frontend
npm run build
npm run preview
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `ORBITGUARD_ENV` | `development` | `development`, `production`, or `test`. `production` enforces `ORBITGUARD_API_KEY` (`>= 16` chars). |
| `ORBITGUARD_API_KEY` | `""` | Optional API key (`X-API-Key` header) protecting non-health endpoints. |
| `ORBITGUARD_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174` | Explicit allowed CORS origins (`*` is rejected). |
| `ORBITGUARD_DB_PATH` | `backend/data/orbitguard_history.db` | SQLite database file path. |
| `ORBITGUARD_GROUP` | `stations` | Default CelesTrak catalog group. |
| `ORBITGUARD_CACHE_TTL` | `10800` (3h) | Disk cache freshness window in seconds. |
| `ORBITGUARD_TELEMETRY_REFRESH_SECONDS` | `900` (15m) | Background scheduler telemetry refresh interval in seconds. |
| `ORBITGUARD_TELEMETRY_CONNECT_TIMEOUT` | `5.0` | CelesTrak HTTP connect timeout (seconds). |
| `ORBITGUARD_TELEMETRY_READ_TIMEOUT` | `15.0` | CelesTrak HTTP read timeout (seconds). |
| `ORBITGUARD_TELEMETRY_COOLDOWN_SECONDS` | `300` (5m) | Backoff cooldown after HTTP `403` or `429` from CelesTrak. |
| `ORBITGUARD_STALE_TLE_HOURS` | `48.0` | Age threshold (hours) above which TLEs are flagged stale. |
| `ORBITGUARD_MAX_OBJECTS` | `60` | Synchronous screening cap (`MAX_OBJECTS_PER_RUN`). |
| `ORBITGUARD_RATE_LIMIT_PER_MIN` | `120` | Sliding-window per-client request limit (excludes `/api/health`). |
| `ORBITGUARD_MAX_CDM_BYTES` | `524288` (512 KB) | Maximum accepted CCSDS CDM payload size. |
| `ORBITGUARD_DISCOS_TOKEN` | unset | Optional ESA DISCOSweb API token for spacecraft dimensions. |
| `VITE_API_BASE` | `""` | Optional frontend API base URL for non-proxied deployments. |

---

## Live Telemetry & Data-Source Semantics

Successful backend startup (`OrbitGuard startup complete`) does **not** guarantee upstream CelesTrak connectivity. Telemetry status is tracked independently per catalog group in SQLite (`telemetry_state`) and polled by the React dashboard every `30s`:

- **Fetch & Validation (`tle_fetcher.py`)**: Queries `https://celestrak.org/NORAD/elements/gp.php?GROUP={group}&FORMAT=tle` with `(5s, 15s)` timeouts, `User-Agent` header, HTML/JSON error-page rejection, and strict 69-character mod-10 TLE checksum + NORAD ID + epoch validation.
- **Resilience & Caching**: Transient `5xx` and timeout errors retry up to 3 attempts with exponential backoff + jitter. HTTP `403` and `429` activate a `300s` cooldown (`TELEMETRY_COOLDOWN_SECONDS`) so OrbitGuard does not hammer CelesTrak. Valid fetches write atomically via `.tle.tmp` to `backend/data/cache/{group}.tle`.
- **Frontend Controls**: `DeckHeader` and `ControlDeck` display the real `telemetry.status`, `record_count`, `source`, last update UTC time, freshness age, sanitized error alerts, and a **REFRESH / RETRY TELEMETRY** button.

| Status | Meaning |
|---|---|
| `LIVE` | Freshly fetched and checksum-validated from CelesTrak (`source: "celestrak_live"`). |
| `CACHED` | Served from local disk cache within `CACHE_TTL_SECONDS` (`source: "celestrak_cache"`). |
| `STALE` | Disk cache older than `CACHE_TTL_SECONDS` or preserved after an upstream failure (`source: "celestrak_stale_cache"`). |
| `SAMPLE` | Explicit offline demonstration mode using `sample_tles.txt` (`source: "sample_file"`). |
| `OFFLINE` | Upstream unreachable/denied/timed out and no cached dataset is available (`source: "none"`). |
| `ERROR` | Invalid payload or missing sample file (`source: "none"` or `"sample_file"`). |

---

## Offline Sample / Demo Mode

Toggle **USE OFFLINE DEMO DATA** in the dashboard (or pass `"use_sample_data": true`) to run completely offline using `backend/data/sample_tles.txt` (one real `ISS (ZARYA)` TLE plus two synthetic `SIM-DEBRIS` objects generated by `backend/scripts/gen_sample_tles.py`). Sample mode is always labelled `SAMPLE` and is never substituted silently when `LIVE` mode fails.

---

## API Reference

All endpoints except `GET /api/health` enforce `require_api_key` (`X-API-Key` header) when `ORBITGUARD_API_KEY` is configured. Common error responses: `401` (invalid/missing API key), `422` (Pydantic validation failure), `429` (rate limit exceeded), `502` (upstream TLE fetch error without cache).

### Health & Telemetry

| Method | Endpoint | Query / Body | Response |
|---|---|---|---|
| `GET` | `/api/health` | — | `HealthResponse` (`status`, `version`, `sample_data_available`) |
| `GET` | `/api/tles` | `?group=stations&use_sample_data=false` | `list[TLERecord]` |
| `GET` | `/api/telemetry/status` | `?group=stations&use_sample_data=false` | `TelemetryStatusResponse` |
| `POST` | `/api/telemetry/refresh` | `?group=stations&use_sample_data=false&force_refresh=true` | `TelemetryCatalogResponse` (`telemetry`, `records`) |
| `GET` | `/api/telemetry/catalog` | `?group=stations&use_sample_data=false` | `TelemetryCatalogResponse` (`telemetry`, `records`) |

Example `GET /api/telemetry/status?group=stations&use_sample_data=false`:

```json
{
  "group": "stations",
  "source": "celestrak_live",
  "status": "LIVE",
  "fetched_at": "2026-12-27T13:45:10.123456+00:00",
  "last_successful_fetch": "2026-12-27T13:45:10.123456+00:00",
  "record_count": 2584,
  "freshness_seconds": 0.0,
  "error_code": null,
  "error_message": null,
  "sample_data_available": true,
  "refresh_interval_seconds": 900,
  "cooldown_remaining_seconds": null
}
```

### Screening, Orbits & Probability

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/conjunctions/run` | Synchronous screening (`ConjunctionRequest` -> `ConjunctionResponse`) |
| `POST` | `/api/conjunctions/jobs` | Start durable background screening job (`ScreeningJobStatus`) |
| `GET` | `/api/conjunctions/jobs/{job_id}` | Poll job progress & result |
| `DELETE` | `/api/conjunctions/jobs/{job_id}` | Cancel queued/running job |
| `GET` | `/api/orbits/positions` | Propagated TEME `(x, y, z)` positions for a run (`run_id`, `t_offset_hours`) |
| `POST` | `/api/probability/evaluate` | Standalone 2D B-plane $P_c$ calculation (`ProbabilityEvaluationRequest`) |
| `GET` / `POST` | `/api/dimensions` | List or register spacecraft hard-body radii |
| `POST` | `/api/cdm/evaluate` | Parse CCSDS CDM (KVN/XML subset) & evaluate $P_c$ (`CDMEvaluationRequest`) |

Example `POST /api/conjunctions/run` request:

```json
{
  "group": "stations",
  "threshold_km": 25,
  "window_hours": 72,
  "step_seconds": 60,
  "use_sample_data": true,
  "force_refresh": false
}
```

### Maneuvers, AI Assistant, History & Monitoring

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/maneuvers/analyze` | Evaluate RTN Encke-$J_2$ impulsive/finite-burn Δv options |
| `POST` | `/api/maneuvers/simulate` | Simulate baseline vs. post-maneuver trajectories |
| `POST` | `/api/assistant/explain` | Grounded AI explanation with numeric post-output verification |
| `GET` | `/api/history/runs` | List persisted historical screening runs |
| `GET` | `/api/history/runs/{run_id}` | Inspect historical run detail, provenance & events |
| `GET` | `/api/history/conjunctions` | Search historical conjunctions by NORAD ID/name |
| `GET` | `/api/history/compare` | Compare pair evolution (miss distance, TCA, risk) across runs |
| `GET` / `POST` | `/api/watchlists` | List or create recurring watchlists (`X-Operator-Scope` namespace) |
| `PATCH` / `DELETE` | `/api/watchlists/{watchlist_id}` | Update or soft-delete a watchlist |
| `POST` | `/api/watchlists/{watchlist_id}/run` | Execute watchlist screening immediately |
| `GET` | `/api/alerts` | List monitoring alerts |
| `PATCH` | `/api/alerts/{alert_id}/state` | Transition alert (`NEW`, `ACKNOWLEDGED`, `RESOLVED`, `DISMISSED`) |
| `GET` | `/api/notifications` | List alert notification delivery records |
| `GET` | `/api/monitoring/scheduler-status` | Inspect background watchlist scheduler status |

---

## Scientific Methodology & Disclaimers

1. **Geometric Risk Score (`0–100`) is NOT Collision Probability ($P_c$):**
   `risk_scoring.py` computes a heuristic index (`0.7 × distance_factor + 0.3 × velocity_factor`) for triage. It is never labeled as $P_c$.
2. **TLE-Only Screening vs. CDM-Based $P_c$:**
   CelesTrak GP/TLEs do not include state covariance matrices or spacecraft dimensions. Therefore, TLE-only runs report `collision_probability: null` (`UNAVAILABLE`) unless validated covariances (e.g., via `/api/cdm/evaluate`) or explicit opt-in parametric assumptions (`allow_assumed_sigma: true`) are supplied.
3. **Covariance Propagation (`6×6` $J_2$ STM):**
   Uses a linearized two-body + $J_2$ State Transition Matrix with zero process noise (`Q = 0`).
4. **Hypothetical Maneuver Simulation vs. Operational Planning:**
   Encke-$J_2$ maneuver simulation models single-burn impulsive or finite-burn Δv in RTN and omits atmospheric drag, solar radiation pressure, attitude/power constraints, and burn execution uncertainty.

---

## Database & Persistence

SQLite (`backend/data/orbitguard_history.db`, WAL mode) is initialized automatically on startup via versioned migrations (`v1`–`v4`) in `backend/app/migrations.py`:
- `v1`: `screening_runs`, `tle_snapshots`, `conjunction_events`, `maneuver_analyses`, `spacecraft_dimensions`
- `v2`: `screening_jobs` (durable job recovery on restart)
- `v3`: `watchlists`, `monitoring_alerts`, `notifications`
- `v4`: `telemetry_state` (persistent upstream telemetry status, timestamps, errors, and cooldowns)

---

## Security Architecture

- **API Key Auth:** Optional `ORBITGUARD_API_KEY` (`X-API-Key` header) enforced on all routes except `/api/health`; required (`>= 16` chars) when `ORBITGUARD_ENV=production`.
- **Rate Limiting & Payload Caps:** Sliding-window rate limiter (`120 req/min` default) and `512 KB` CDM payload cap.
- **`X-Operator-Scope` Trust Boundary:** `X-Operator-Scope` provides a **client-supplied logical namespace** for single-operator watchlist/alert separation; it is **not** a cryptographically authenticated multi-tenant security boundary.

---

## Deployment (Docker & CI)

- **Docker Compose:** `docker-compose.yml` defines `backend` (`:8000`, `orbitguard_data` volume at `/app/data`) and `frontend` (`:8080`, Nginx proxying `/api/*` to `backend:8000`).
- **GitHub Actions:** `.github/workflows/ci.yml` runs `pytest backend -v` (Python `3.12`) and `npm ci && npm run build` (Node `22`).
- **Deployment Status Note:** Local Docker Engine container execution and remote GitHub Actions runners could not be executed in the local Windows verification environment (`docker` config permission error); local `uvicorn` + Vite and Playwright E2E were verified directly.

---

## Testing & Validation

Freshly executed on the current codebase:

- **Backend Test Suite** (`python -m pytest orbitguard/backend -v`):
  - **Collected:** `109` tests
  - **Passed:** `107`
  - **Skipped:** `2` (require optional external `astropy`/`pyerfa` packages)
  - **Failed:** `0`
  - **Warnings:** `1` (`anyio` pytest plugin deprecation warning)
- **Frontend Production Build** (`cd orbitguard/frontend && npm run build`):
  - **Result:** Passed (`vite v8.3.0`, `2289` modules transformed in `824ms`, `dist/assets/index-CJRJdvup.js` `457.87 kB`)
- **Playwright E2E (Latest Telemetry Verification)**:
  - `e2e_phase13.py`: Passed (`health=ok`, `rows=1`, `console_errors=0`, `page_errors=0`)
  - `e2e_phase18_monitoring.py`: Passed (`console_errors=0`, `page_errors=0`)
  - `e2e_telemetry_5174.py`: Passed against live CelesTrak (`FEED: LIVE (2584 SAT) / v0.1.0` and `FEED: SAMPLE (3 SAT) / v0.1.0`, `0` console/page errors)

---

## Known Limitations & Issues

- **Not Flight-Ready:** Research prototype only; not certified for operational collision avoidance.
- **Single-Process Scheduler:** `WatchlistScheduler` runs in-process and is not suitable for multi-worker/distributed deployments.
- **External Dependencies:** Live CelesTrak, ESA DISCOSweb (`ORBITGUARD_DISCOS_TOKEN`), IERS EOP retrieval, and external LLM providers require network access and/or credentials.
- **No `astropy`/`pyerfa` Installed by Default:** Two external frame reference comparison tests skip unless `astropy`/`pyerfa` are installed.
- **Full-Catalog Screening:** Interactive API screening is capped at `60` objects (`MAX_OBJECTS_PER_RUN`); `16,010`-object screening (`active.tle`, `1.0h` window) was benchmarked offline in `99.747s` via background Python execution.

---

## Roadmap

Planned engineering milestones toward a multi-operator production release:
- Cryptographic JWT/OAuth2/OIDC multi-tenant authentication replacing `X-Operator-Scope`
- External `astropy`/`pyerfa` frame validation in CI
- Process-noise (`Q != 0`) covariance propagation and drag/SRP maneuver modeling
- Distributed job queue & scheduler for multi-worker deployments
- Verified Docker Compose and remote CI execution

---

## Contributing

1. Fork or branch from `main`.
2. Run backend tests (`pytest -v` in `backend/`) and frontend build (`npm run build` in `frontend/`).
3. Keep `SAMPLE`, `CACHED`, and `LIVE` provenance strictly separated and never fabricate orbital data or $P_c$.
4. Submit a pull request with Conventional Commits (`feat(...)`, `fix(...)`, `docs(...)`).

---

## License & Author

- **License:** No `LICENSE` file is currently present in this repository.
- **Author:** **Aniket Parida** (DRIEMS University)
- **Repository:** https://github.com/https-aniket06/OrbitGuard
