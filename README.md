# OrbitGuard

**Real-Time Satellite Conjunction & Collision Risk Screening Dashboard**  
*By Aniket Parida (DRIEMS University)*

OrbitGuard is a modern space-safety dashboard that pulls live orbital data, propagates satellite trajectories forward in time, screens for close-approach events, and ranks collision risks in an intuitive, interactive UI.

### Key Features
- **SGP4 Orbital Propagation:** Propagates orbital paths forward in time using standard SGP4 models.
- **Precision Conjunction Screening:** Analyzes closest-approach distances over forecast windows.
- **Docking Proximity Filtering:** Automatically filters out near-zero (<0.5 km) approaches (such as docked ISS/Tiangong modules) to eliminate false-positive events.
- **Cross-Group Threat Screening:** Supports screening the space station complex against independent debris objects.
- **Composite Risk Scoring:** Blends miss distance and relative velocity to produce an actionable 0-100 risk index.
- **Real TEME 2D Orbital Radar:** Plots real SGP4-propagated TEME `(x, y)` coordinates with explicit Z-axis vertical-separation disclosures.

---

## How it's built

```
orbitguard/
├── backend/                 FastAPI service — the actual pipeline
│   ├── app/
│   │   ├── main.py          FastAPI routes, lifespan, logging & rate-limit middleware
│   │   ├── config.py        tunable constants & runtime validation
│   │   ├── models.py        Pydantic request/response schemas
│   │   ├── security.py      API-key auth & sliding-window rate limiter
│   │   ├── logging_utils.py structured JSON logger
│   │   ├── migrations.py    versioned SQLite migrations (WAL mode)
│   │   ├── jobs_store.py    durable SQLite screening jobs & restart recovery
│   │   ├── tle_fetcher.py   pulls + caches TLEs from CelesTrak (strict LIVE vs SAMPLE)
│   │   ├── propagator.py    vectorized SGP4 orbit propagation
│   │   ├── conjunction.py   radial/AABB/cKDTree screening & multi-minima TCA refinement
│   │   ├── risk_scoring.py  turns geometry into a 0-100 risk score
│   │   ├── probability.py   2D B-plane collision probability (Pc) & sharp-peak dblquad
│   │   ├── cdm_parser.py    CCSDS CDM KVN/XML subset parser & 6x6 J2 STM
│   │   ├── frames.py        IAU-76/FK5 inertial & EOP-aware ITRF->TEME transforms
│   │   ├── maneuver.py      RTN / Encke J2 avoidance maneuver & trajectory simulation
│   │   ├── assistant.py     grounded Aerospace AI Assistant + post-output verifier
│   │   ├── monitoring.py    persistent watchlists, alert lifecycle & notifications
│   │   ├── scheduler.py     single-process recurring watchlist scheduler
│   │   └── history.py       SQLite historical run, TLE snapshot & maneuver persistence
│   ├── data/
│   │   ├── sample_tles.txt  offline demo data (see below)
│   │   └── orbitguard_history.db  auto-created SQLite archive on first run
│   ├── scripts/
│   │   └── gen_sample_tles.py
│   ├── tests/                pytest unit & integration tests
│   ├── requirements.txt
│   └── run.py                `python run.py` starts the API on :8000
│
└── frontend/                 React + Vite dashboard
    ├── src/
    │   ├── App.jsx
    │   ├── api.js             talks to the backend
    │   ├── constants.js
    │   └── components/        ControlDeck, DeckHeader, FlightDrawer, HistoryPanel,
    │                          KpiStrip, LedgerPanel, Projection, ThreatDock, Toasts
    └── package.json
```

This mirrors the five-stage pipeline from the pitch deck:

```
Data Ingestion → Orbit Propagation → Conjunction Screening → Risk Scoring → Dashboard
 (tle_fetcher)      (propagator)         (conjunction)      (risk_scoring)  (frontend)
```

---

## Quick start (Run Locally)

You'll need **Python 3.10+** and **Node.js 20.19+ or 22.12+** (required by Vite 8). You need **two terminals** — start the backend first, then the frontend.

### 1. Backend (port 8000)

```bash
cd orbitguard/backend
python -m venv .venv

# macOS / Linux:
source .venv/bin/activate
# Windows (PowerShell):
.venv\Scripts\Activate.ps1

pip install -r requirements.txt

# run the backend test suite (99 collected: 97 passed offline + 2 astropy/pyerfa-gated)
pytest -v

# start the FastAPI server
python run.py
```

The API is now live at `http://localhost:8000`.
- Health check: `http://localhost:8000/api/health`
- Interactive Swagger docs: `http://localhost:8000/docs`
- Persistent SQLite history database is created automatically at `backend/data/orbitguard_history.db`.

### 2. Frontend (port 5173)

In a second terminal:

```bash
cd orbitguard/frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/api/*` requests to `http://localhost:8000` automatically (see `vite.config.js`).

To create a production bundle:

```bash
npm run build
npm run preview
```

### 3. Running an Assessment

1. In the right-hand **Screening Pipeline** panel, choose a catalog group (e.g., `Space Stations`), forecast window, threshold, and step granularity.
2. Click **INITIALIZE SCREENING**.
   - **LIVE MODE** (default): fetches real TLEs from CelesTrak (or local fresh cache). Live mode never silently falls back to sample data if CelesTrak is unreachable.
   - **SAMPLE MODE**: toggle **USE OFFLINE DEMO DATA** on to test offline with `backend/data/sample_tles.txt`.
3. Click any conjunction in the **Threat Board** or **Precision Event Ledger** to open the **Flight Analysis** drawer for Collision Probability ($P_c$) & uncertainty disclosures, Data Provenance, **Avoidance Maneuver Analysis**, and pair history.
4. Switch to the **HISTORY** tab at the top of the command center to inspect past runs, search historical conjunctions, and compare miss distance / TCA / risk evolution over time.

---

## Offline sample data

`backend/data/sample_tles.txt` contains a real, publicly published example
ISS (ZARYA) TLE plus two synthetic "SIM-DEBRIS" objects generated by
`scripts/gen_sample_tles.py` — their orbital elements are nudged just
enough from the ISS's real elements that they reliably produce a flagged
close-approach when propagated, so the whole pipeline can be demoed with
zero network dependency (e.g. flaky venue wifi on hackathon day).

This is clearly separate from live-mode: uncheck "Use offline sample
data" in the dashboard (or pass `use_sample_data: false` to the API) to
pull real, current TLEs from CelesTrak and screen genuine tracked
objects instead.

---

## API reference

### `GET /api/health`
Returns service status and whether sample data is bundled.

### `GET /api/tles?group=stations&use_sample_data=false`
Returns the raw TLE records currently resolvable for a group.

### `POST /api/conjunctions/run`
Runs the full pipeline and returns ranked risk events.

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

Response (example `SAMPLE` mode output):

```json
{
  "generated_at_iso": "2026-08-12T10:00:00+00:00",
  "group": "stations",
  "objects_tracked": 3,
  "window_hours": 72,
  "threshold_km": 25,
  "events": [
    {
      "object_a": "ISS (ZARYA)",
      "object_b": "SIM-DEBRIS-1",
      "norad_id_a": "25544",
      "norad_id_b": "90001",
      "miss_distance_km": 4.82,
      "relative_velocity_kmps": 0.31,
      "time_to_closest_approach_hours": 11.4,
      "closest_approach_iso": "2026-08-12T21:24:00+00:00",
      "risk_score": 87.3,
      "urgency": "High"
    }
  ]
}
```

---

## The risk model, explained

Every flagged conjunction gets a single 0–100 risk score, so judges (and
future operators) don't have to mentally interpret raw kilometers and
km/s themselves:

```
risk = 70% × how deep into the "danger zone" the miss distance is
     + 30% × how fast the objects are closing (relative velocity)
```

Both components are normalized to `[0, 1]` before weighting — distance
proximity relative to your chosen safety threshold, and relative velocity
relative to a ~15 km/s reference (roughly the fastest closing speed for
crossing LEO orbits). Events are also tagged with an urgency label based
on time to closest approach: **Critical** (<6h), **High** (<24h),
**Moderate** (<48h), **Low** (beyond that).

The weights and reference velocity are constants in `backend/app/config.py`
— tune them for your specific risk appetite without touching any pipeline
logic.

---

## Known limitations & architecture notes

- **Single-Operator MVP Scope:** OrbitGuard is a research prototype / single-operator MVP (NOT operationally certified or flight-ready). Interactive API screening is capped at `MAX_OBJECTS_PER_RUN = 60`; large-catalog screening uses `cKDTree` spatial-temporal candidate pruning + vectorized batching (`use_spatial_hash=True`).
- **Real TEME 2D Radar & Simulation:** The orbital radar plots real SGP4-propagated TEME `(x, y)` coordinates (with an explicit 2D Z-axis disclaimer), and the Flight Analysis drawer includes an interactive Encke $J_2$ trajectory simulator.
- **Persistent SQLite Storage:** Historical screening runs, TLE snapshots, durable background jobs, watchlists, and alerts persist in SQLite (`orbitguard_history.db`) across restarts.
- **Covariance & $P_c$:** TLE-only runs report `Pc = UNAVAILABLE` unless validated 3×3/6×6 covariances (e.g., via CCSDS CDM) or explicit opt-in parametric sensitivity are supplied.

---

## Tech stack

Python · FastAPI · sgp4 · NumPy · SciPy · SQLite · React · Vite · Docker · GitHub Actions · CelesTrak (data source)
