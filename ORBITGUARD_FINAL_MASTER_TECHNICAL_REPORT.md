# OrbitGuard — Final Master Technical Report

## 1. Project Overview & Release Classification
OrbitGuard is an aerospace research prototype and single-operator startup MVP for satellite conjunction screening, collision-risk assessment, avoidance maneuver exploration, and automated watchlist monitoring.
- **Final Release Classification**: **`RESEARCH PROTOTYPE — VALIDATED FOR CONTROLLED DEMONSTRATION`** (not operationally certified or flight-ready).

## 2. Architecture & Module Inventory
- **Backend (`orbitguard/backend/app/`)**:
  - Core API & Runtime: `main.py`, `config.py`, `models.py`, `security.py`, `logging_utils.py`, `migrations.py`, `jobs_store.py`.
  - Astrodynamics & Screening: `tle_fetcher.py`, `propagator.py`, `conjunction.py`, `risk_scoring.py`, `probability.py`, `cdm_parser.py`, `frames.py`, `maneuver.py`, `dimensions.py`.
  - Monitoring, History & AI: `history.py`, `monitoring.py`, `scheduler.py`, `assistant.py`.
- **Frontend (`orbitguard/frontend/src/`)**: `App.jsx`, `api.js`, `constants.js`, `exportUtils.js`, `main.jsx`, `index.css`, and 13 React components (`ControlDeck`, `DeckHeader`, `FlightDrawer`, `GuidedDemoBar`, `HistoryPanel`, `KpiStrip`, `LedgerPanel`, `MonitoringPanel`, `Panel`, `ParticleField`, `Projection`, `ThreatDock`, `Toasts`).
- **Database (`backend/data/orbitguard_history.db`)**: SQLite in WAL mode with versioned migrations storing screening runs, TLE snapshots, maneuver evaluations, durable jobs, watchlists, alerts, and notifications.

## 3. Scientific Algorithms & Data Flow
1. **Ingestion (`tle_fetcher.py`)**: Strict separation of `SAMPLE` (`sample_tles.txt`) and `LIVE`/`CACHED` CelesTrak TLEs with epoch and age provenance.
2. **Propagation (`propagator.py`)**: Vectorized `sgp4_array` propagation in TEME (`km`, `km/s`).
3. **Screening & Refinement (`conjunction.py`)**: `cKDTree.query_pairs` candidate generation (`radius = threshold + max(50, 12*dt_step)`), vectorized radial-band and 3D AABB pruning, vectorized `(B, T)` linearized sub-step bound (`accel_margin = max(15, 0.5*0.015*dt_step^2)`), and candidate-only `jd0/fr0` Golden-Section SGP4 TCA refinement.
4. **Risk & Probability (`risk_scoring.py`, `probability.py`)**: Heuristic `0–100` geometric risk score (never labeled `Pc`) + 2D B-plane `Pc` with covariance validation and sharp-peak `dblquad` fallback (explicitly `UNAVAILABLE` without valid covariance).
5. **Covariance & Maneuvers (`cdm_parser.py`, `frames.py`, `maneuver.py`)**: CCSDS CDM KVN/XML subset parsing, `6x6` J2 STM (`Q=0`), RTN-to-inertial transforms, and Encke J2 impulsive/finite-burn maneuver evaluation.

## 4. Performance, Validation & Test Summary
- **Backend `pytest`**: **`97 passed, 2 skipped, 1 warning in 65.00s`** (`99` collected; `2` skipped require external `astropy`/`pyerfa`).
- **Frontend `vite build`**: Passed in `1.38s` (`dist/assets/index-BrLItgId.js`, `454.91 kB`).
- **Playwright E2E**: `e2e_phase13.py` and `e2e_phase18_monitoring.py` both passed (`0` console errors, `0` page errors).
- **16K Scalability (`active.tle`, `1.0h @ 60s`, `25 km`)**: `N=1,000` in `0.206s` (`24` events); `N=14,000` in `67.561s` (`42,331` events); `N=16,010` in `99.747s` (`60,989` unique-pair events, `255.4 MB` RSS).

## 5. Security, Deployment, Limitations & Future Recommendations
- **Security**: `ORBITGUARD_API_KEY` + rate limiting + CDM caps + AI post-output verifier. `X-Operator-Scope` is a client-supplied logical namespace, not cryptographic multi-tenancy.
- **Blocked / Unverified**: Docker Engine runtime (`config.json: Access is denied`), remote GitHub Actions CI, live `CelesTrak` (`HTTP 403`), `ESA DISCOSweb` (token unset), live IERS EOP, and `astropy`/`pyerfa` (`2 skipped`).
- **Recommendations**: Add JWT/OIDC multi-tenant auth, run Docker Compose and CI in a Linux/Docker-enabled runner, validate external frames with `astropy`/`pyerfa`, and add covariance process noise (`Q != 0`) for operational growth.
