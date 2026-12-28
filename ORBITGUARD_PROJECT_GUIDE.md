# OrbitGuard: Architecture, Capabilities, and Production Readiness

**Repository review date:** 2026-12-26  
**Purpose:** A code-oriented guide to what this repository implements, how a screening result is produced, and what is needed before operational use.

## 1. Executive overview

OrbitGuard is a prototype conjunction-assessment dashboard. It ingests Two-Line Element (TLE) orbital element sets, propagates objects with SGP4, searches for close approaches, ranks those events with a simple geometric score, and presents results with provenance and history. It also includes a separate probability evaluation path for supplied covariance data, CCSDS CDM parsing, a spacecraft-dimension registry, and mathematically modeled avoidance-maneuver candidates.

The core product is **screening and decision support**, not authoritative collision prediction or autonomous maneuver planning. A TLE-only screen has no covariance, so it cannot produce a defensible collision probability (Pc); the code reports Pc unavailable unless suitable covariance and hard-body-radius inputs are available or explicit assumptions are enabled. Maneuver results are mathematical candidates and do not account for a spacecraft's complete flight dynamics, propulsion, attitude, command, or mission constraints.

The codebase is more developed than the top-level README implies: it has SQLite persistence, background screening jobs, TCA refinement, orbit-position retrieval, CDM evaluation, Pc calculation, and maneuver analysis. The final audit report is useful historical context, but several of its statements are stale: current `conjunction.py` contains multi-minimum golden-section SGP4 refinement; `cdm_parser.py` exists; `/api/conjunctions/jobs` exposes job progress; and the UI has history and orbit position features.

## 2. Current offerings

| Offering | What the repository currently does | Key boundary |
|---|---|---|
| Catalog acquisition | Fetches CelesTrak GP TLE groups; caches by group; has an explicit offline sample mode. `stations` additionally attempts two debris groups. | No guarantee of freshness or source availability; cache fallback can be stale and is disclosed. TLE is not a covariance-bearing ephemeris. |
| Orbit propagation | Runs SGP4 at a shared UTC time grid and returns TEME position (km) and velocity (km/s). | Forecast quality depends on TLE age and model suitability; errors are not propagated statistically. |
| Conjunction screening | Compares object pairs; applies radial-envelope and AABB pruning; finds local minima on the grid and refines plausible candidates using SGP4 golden-section evaluations. | Pair enumeration remains O(n²); object cap is 60; results depend on time step and TLE input. |
| Risk ranking | Creates a 0–100 score from miss distance relative to the selected threshold (70%) and relative speed relative to 15 km/s (30%). | A prioritization heuristic, not Pc, expected loss, or an operator's validated risk threshold. |
| Data quality and provenance | Attaches live/sample source, retrieval time, TLE epochs/ages, stale status, forecast horizon and source notes to run/event data. | Quality gates are limited; stale data is flagged, not automatically rejected. |
| Collision probability | Projects supplied 3×3 position covariance onto the encounter plane and numerically integrates the Gaussian over a hard-body disk. Supports explicit assumed sigma/HBR options. | TLE-only runs generally lack covariance and real dimensions. Assumption-based outputs must be treated as sensitivity studies. |
| CDM evaluation | Parses/evaluates CCSDS CDM content, reads states/covariance and frame/epoch metadata, transforms supported inertial frames and evaluates Pc when the required data is valid. | Not a full operational CDM exchange/monitoring service; covariance propagation across differing epochs is deliberately not fabricated. EOP and frame caveats are disclosed. |
| Maneuver analysis | Generates candidate impulsive RTN burns; numerically propagates perturbed states with an Encke-style differential Cowell RK4 model (two-body + J2); recomputes event geometry and checks secondary conjunctions. | Not flight-ready: no validated vehicle dynamics, thrust/mass/Isp/fuel, attitude, command windows, navigation updates, or mission constraints. |
| History and reports | SQLite stores runs, TLE snapshots, events and maneuver analyses; supports search and pair evolution. Frontend exports CSV and printable HTML/PDF. | SQLite is a single-node prototype store; backup, retention, concurrency, tenancy and audit controls are not an operations platform. |
| Dashboard | React/Vite UI offers controls, event ledger, threat views, KPI summary, event details, history, and orbit position time offset. | The radar view is schematic; data-backed labels do not make its orbital geometry physically accurate. |

## 3. Repository map

### Backend: `backend/app/`

- `main.py`: FastAPI app, HTTP endpoints, pipeline orchestration, asynchronous-in-process job registry, event enrichment and persistence calls.
- `config.py`: paths, environment settings, Earth constants, default forecast parameters, score weights and catalog cap.
- `models.py`: Pydantic request/response contracts, including events, provenance, Pc, CDM, maneuvers, jobs and history.
- `tle_fetcher.py`: CelesTrak HTTP access, TLE parsing, disk cache, bundled sample loading and provenance policy.
- `propagator.py`: SGP4 propagation and arbitrary-offset state evaluation; state frame is TEME.
- `conjunction.py`: pair filtering, sampled distance minima and continuous-time SGP4 refinement.
- `risk_scoring.py`: geometric score, urgency labels and event construction.
- `probability.py`: covariance checks, B-plane projection and 2D Gaussian Pc integration.
- `cdm_parser.py`: CDM parsing and assessment, including frame/epoch handling and explicit limitations.
- `frames.py`: supported inertial frame rotations (TEME/J2000/EME2000/GCRF); optional EOP loading, with documented approximations.
- `dimensions.py`: operator dimension storage and optional ESA DISCOS lookup.
- `maneuver.py`: candidate generation, RTN burn transforms, perturbed propagation, post-burn screening and feasibility labels.
- `history.py`: SQLite schema and persistence, run/event queries, duplicate-run handling and pair evolution.
- `backend/data/sample_tles.txt`: demo inputs, including a historical ISS TLE and synthetic debris objects.
- `backend/tests/`: unit/integration coverage for screening, scoring and scientific extensions.

### Frontend: `frontend/src/`

- `App.jsx`: application state, health polling, screening job lifecycle, history selection and view composition.
- `api.js`: JSON API client, timeout/error formatting and API endpoint wrappers.
- `components/ControlDeck.jsx`: screening inputs and mode controls.
- `ThreatDock.jsx`, `LedgerPanel.jsx`, `KpiStrip.jsx`: event lists, filtering and summary metrics.
- `FlightDrawer.jsx`: selected-event details, provenance, probability/maneuver affordances.
- `HistoryPanel.jsx`: saved-run/event history and pair comparisons.
- `Projection.jsx`: schematic visualizations and orbit-position related presentation.
- `exportUtils.js`: client-side CSV and printable report generation.

Top-level supporting docs include `README.md`, `SETUP.md`, the phase reports and `ORBITGUARD_FINAL_AUDIT_REPORT.md`. Treat those reports as dated snapshots; inspect code for current behavior.

## 4. End-to-end screening flow

1. **Operator configures a run.** The UI selects a catalog group, distance threshold, forecast window, time step, sample/live mode and optional forced refresh. The main screening action uses the job endpoints, while a synchronous run endpoint also exists.
2. **API validates the request.** FastAPI/Pydantic validates request fields. `POST /api/conjunctions/jobs` allocates an in-memory job ID and launches a daemon thread. `GET` polls status; `DELETE` requests cancellation. Jobs disappear on process restart and are retained only in process memory for a bounded period.
3. **TLEs are resolved.** `get_tles_with_provenance()` loads sample data only when explicitly requested. Live mode uses a fresh disk cache unless force-refresh is requested, otherwise fetches CelesTrak. For the `stations` group it merges station records with Cosmos-2251 and Fengyun-1C debris groups, de-duplicating NORAD IDs. A failed live fetch can use an existing stale cache with a warning; it does not silently substitute sample data. The catalog is truncated to `MAX_OBJECTS_PER_RUN` (60).
4. **Freshness is measured.** TLE epochs are parsed and compared to run start. Stale counts and maximum age are attached to run provenance. Current stale threshold defaults to 48 hours. Staleness is a warning and not a hard stop.
5. **SGP4 states are generated.** Each usable record is propagated on a common UTC grid over the selected window. Positions and velocities are TEME-frame arrays. SGP4 failures become NaNs; propagation exceptions are skipped by the orchestration layer.
6. **Candidate pairs are screened.** Every unique pair is considered. Optional radial envelope and axis-aligned bounding-box checks prune pairs that cannot approach within threshold. For remaining pairs, sampled relative position norms find local minima. Plausible minima are refined against actual SGP4 evaluations with golden-section minimization. Distances below the configured 0.5 km meaningful-distance floor are discarded (intended to suppress co-located/docked objects); accepted events are within the requested threshold.
7. **Events are scored and enriched.** Distance component is `clamp(1 - miss_distance / threshold, 0, 1)`; velocity component is `clamp(relative_speed / 15 km/s, 0, 1)`. Score is `100 × (0.7 × distance_component + 0.3 × velocity_component)`. Urgency is based on time-to-TCA: under 6h Critical, 24h High, 48h Moderate, otherwise Low. Event provenance includes TLE age and data source. Pc is attempted using available radius data and configured explicit assumptions; missing covariance/HBR yields unavailable status. Historical comparison supplies trend/count metadata.
8. **Results persist and return.** SQLite stores run summary/provenance, archived TLE snapshot, events and their scientific metadata. The response includes event list and positions at run start. Repeated near-identical runs within a short window can reuse a prior run ID. The frontend polls jobs, renders events and can request positions at a time offset using archived TLEs.

## 5. API surface

Implemented routes in `backend/app/main.py`:

| Route | Function |
|---|---|
| `GET /api/health` | Process health/version and whether sample TLE file exists. This is a liveness-style check, not a deep dependency readiness check. |
| `GET /api/tles` | Return TLE records for selected group/mode. |
| `POST /api/conjunctions/run` | Synchronous complete screening. |
| `POST /api/conjunctions/jobs` | Start background screening job. |
| `GET /api/conjunctions/jobs/{job_id}` | Read in-memory job progress/result. |
| `DELETE /api/conjunctions/jobs/{job_id}` | Request job cancellation. |
| `GET /api/orbits/positions` | Propagate archived run TLEs to a requested offset. |
| `POST /api/probability/evaluate` | Evaluate Pc from explicit state/covariance/radius inputs. |
| `GET /api/dimensions`, `POST /api/dimensions` | List/register spacecraft radius records in SQLite. |
| `POST /api/cdm/evaluate` | Parse and evaluate supplied CDM content. |
| `POST /api/maneuvers/analyze` | Evaluate candidate maneuvers against archived or selected TLE data. |
| `GET /api/history/runs` | List stored run summaries. |
| `GET /api/history/runs/{run_id}` | Retrieve run details and archived data. |
| `GET /api/history/conjunctions` | Search historical conjunctions. |
| `GET /api/history/compare` | Compare a pair across runs. |

The Vite development server proxies `/api` to the local backend. Production frontend builds can set `VITE_API_BASE`; deployment, TLS, authentication and production hosting are not defined in this repository.

## 6. Scientific interpretation and expert talking points

### TLE and propagation

SGP4 is the appropriate propagator for TLE/GP mean elements, and its output here is TEME. It is not equivalent to propagating a precision orbit solution with a state covariance. Forecast error grows with element age and object-specific perturbations. `step_seconds` controls candidate sampling; golden-section refinement reduces grid quantization for plausible local minima but cannot fix bad inputs or model error.

### Risk score vs collision probability

The 0–100 score is designed for sortable UI triage. Its distance term is relative to a user-selected screening threshold, so the score is not a universal or calibrated probability. Relative speed is only a simple severity proxy. Operators should see raw miss distance, TCA, relative speed, data quality and any valid Pc alongside it.

The Pc engine validates 3×3 covariance matrices and projects combined position uncertainty into a two-dimensional encounter plane. Pc requires a defensible covariance at TCA and a combined hard-body radius. TLE data alone supplies neither. Explicit assumed sigma/HBR options are useful for sensitivity analysis only and must remain visibly labeled. CDM inputs can carry covariance, but differing covariance epochs require proper state-transition/covariance propagation; this implementation refuses to invent growth where it cannot justify it.

### Maneuvers

RTN directions and numerical post-burn screening are useful for comparing candidate geometry. They are not commands. The “best” candidate may be infeasible or unsafe for a real spacecraft. Current candidate constraints are limited relative to what flight dynamics and mission operations require; collision probability after maneuver is only as credible as covariance propagation and model assumptions.

## 7. Current shortcomings and operational risks

### Data and assessment quality

- CelesTrak TLEs are not an operational CDM feed and do not carry covariance. A robust operator product needs authoritative, licensed, timely ephemerides/CDMs and clear source/epoch lineage.
- Stale cache is permitted in live mode and only flagged. There is no configurable hard freshness policy, multi-source reconciliation, checksum/validation archive policy, or operator acknowledgement gate.
- The sample set includes an old ISS TLE and synthetic objects; it is demonstration-only and must never be confused with live results.
- The 0.5 km suppression rule can hide extremely close values, including physically meaningful collision-like cases. Make it explicit/configurable and preserve suppressed events with a classification rather than dropping them.
- Radial/AABB pruning and TCA refinement need adversarial, independent validation over edge cases, high eccentricity, failed propagation spans, multiple minima and time-step sensitivity.
- Frame conversion uses approximations and no default external EOP data; no ITRF/ECEF support is available for the Pc path. CDM interoperability needs extensive standards conformance tests.

### Reliability, security, and deployment

- No authentication, authorization, tenant separation, audit identity, rate limiting, secrets management, TLS/reverse-proxy configuration or deployment manifests are present.
- SQLite and in-process daemon threads are single-instance prototype choices. Jobs vanish on restart; horizontal scaling breaks job visibility and risks duplicate work. Long calculations can contend with API worker capacity.
- No health/readiness check covers database, CelesTrak, cache permissions or worker capacity. There is no structured logging, metrics, tracing, alerting or incident runbook.
- Request bounds and resource controls need review: maximum horizon, step count, CDM payload size, concurrent jobs, maneuver candidate count, and user-triggered repeated expensive analyses.
- Persistence lacks an explicit retention, backup/restore, migration, integrity-check and disaster-recovery strategy. TLE snapshots may be stored, but the full reproducibility contract should include code/model version and configuration.
- CORS only lists localhost origins. No production origin/environment configuration is supplied.
- The current UI is a dashboard prototype, not an operator workflow: no acknowledgement/escalation, configurable watchlists, alert integrations, team handoff, review/signoff, or verified data ingest health.

### Validation and UX

- The project audit reports runtime tests and a frontend build at its audit date, but those results do not establish flight-grade scientific validity or continuous integration quality.
- UI radar geometry is schematic. Explain this clearly in-product or replace with properly transformed propagated states and a documented projection.
- Frontend exports are convenience reports, not controlled, digitally signed operational records.
- Pair history/trend logic is helpful but should account for changing input sources, covariance, event identity and TCA migration, not only object pair and geometric measurements.

## 8. Production-readiness roadmap

### Gate 1: Define the operational concept

Choose target orbit regimes, object classes, supported jurisdictions/data licenses, required latency, decision authority, acceptable false-negative/false-positive rates and whether the system is advisory or part of an established flight-dynamics process. Define operator roles, alert thresholds, escalation, evidence retention and human approval. Do not market the score as probability.

### Gate 2: Replace/augment input data

Integrate supported CCSDS CDM feeds and/or operator ephemerides through authenticated, monitored adapters. Validate schema/version, units, frames, epochs, covariance positive definiteness and object identity. Preserve immutable raw messages and hashes, record provider and receipt times, quarantine invalid inputs, and define hard freshness/availability policies. Establish license and data-sharing controls.

### Gate 3: Scientific verification and independent validation

Build a verification plan against trusted reference cases and independent conjunction software/data. Test TCA, miss distance, Pc, frame transforms, covariance projection and maneuvers across representative regimes. Include convergence studies for time step and quadrature, uncertainty sensitivity, numerical conditioning and failure cases. Review implementations by astrodynamics and flight-dynamics experts. Version every algorithm and configuration and expose that version in each assessment.

### Gate 4: Operator-grade assessment workflow

Show data source, message/TLE epoch, covariance epoch, uncertainty quality, model/version and assumptions before any action. Separate screening score from Pc; present Pc only when inputs satisfy a documented validity policy. Preserve below-floor events. Add event acknowledgement, assignment, notes, approvals, immutable audit history and integrations with operator notification/mission tools. Replace schematic views with true coordinate-based views and show frame/time explicitly.

### Gate 5: Durable services and secure deployment

Move long-running jobs to a durable queue/worker architecture; use a transactional database such as PostgreSQL for multi-user deployments and object storage for raw messages/artifacts. Add migrations, idempotency keys, retry policy, job leases, cancellation semantics, retention and tested backup/restore. Add auth/RBAC, tenant boundaries, TLS, secrets management, input limits, rate limits and security review. Containerize and provide deployment configuration, health/readiness probes and rollback procedures.

### Gate 6: Observability and service operations

Add structured logs with correlation/run IDs, metrics for ingestion age/failures, queue depth, propagation failures, latency and event counts, plus traces across API/worker/data adapters. Define SLOs and alerting, dashboards, incident response, on-call ownership, runbooks and regular recovery drills. Monitor upstream feed outages and stale-data conditions.

### Gate 7: Scale and acceptance

Benchmark realistic catalogs and forecast windows. Replace all-pairs screening with a validated broad-phase candidate generator (time-bucketed spatial indexing / encounter-window filtering) while proving it does not introduce false negatives; retain precise propagation/refinement for candidates. Remove arbitrary truncation only after safe resource controls and measured capacity. Complete automated API/UI tests, browser flows, load tests, security tests and release acceptance with operators.

## 9. Expert Q&A quick reference

- **What is OrbitGuard?** A conjunction screening and analysis dashboard prototype, with TLE/SGP4 screening, historical tracking, CDM/Pc evaluation and experimental maneuver analysis.
- **What is the main pipeline?** CelesTrak/sample TLEs → freshness/provenance → SGP4 TEME states → pair candidate screening → TCA refinement → heuristic score/event enrichment → SQLite persistence → React dashboard.
- **Does it calculate collision probability from TLEs?** No. TLE-only input has no covariance. Pc is unavailable unless valid covariance and HBR data are provided, or clearly disclosed assumptions are opted into.
- **Is the 0–100 score Pc?** No. It is a threshold-dependent weighted geometric ranking score.
- **Does it refine TCA?** Yes. It detects sampled local minima and refines plausible candidates with golden-section minimization using continuous SGP4 evaluations.
- **Can it screen the full catalog?** Not currently. A 60-object cap bounds runs, and pair screening is still quadratic.
- **Are maneuver outputs executable?** No. They are mathematical candidate evaluations without complete spacecraft dynamics or operational constraints.
- **Is there persistence?** Yes, SQLite persists runs, TLE snapshots, events and maneuvers. Job state itself is in-memory and lost on restart.
- **Is the visualization a literal orbit plot?** The radar view is schematic; orbit positions can be fetched from archived TLEs, but the display should not be treated as flight-dynamics visualization without checking its implementation.
- **What is the biggest step toward operator use?** Trusted CDM/ephemeris ingestion plus scientific independent validation and an auditable human decision workflow; production infrastructure alone is insufficient.

## 10. Useful commands

Backend setup and run (see `SETUP.md` for platform details):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

Frontend development server:

```powershell
cd frontend
npm install
npm run dev
```

The API publishes interactive OpenAPI docs at `/docs` while running. Tests are under `backend/tests`; this documentation task did not rerun them.

## 11. Source-of-truth notes

This guide summarizes the checked-in implementation and uses the audit reports as supporting history. If this document and source disagree, current code is authoritative. Particularly verify source behavior before operational decisions; this repository is a prototype and does not establish a certified or flight-qualified system.
