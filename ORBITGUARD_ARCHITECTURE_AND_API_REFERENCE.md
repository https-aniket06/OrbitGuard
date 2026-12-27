# OrbitGuard — Architecture & API Reference

---

## 1. Backend Modules (`orbitguard/backend/app/`)
- `main.py`: FastAPI routes, lifespan startup (config validation, migrations, interrupted-job recovery), structured logging & rate-limit middleware, job manager (`_JOBS`, `_JOBS_LOCK`).
- `config.py`: Tunable thresholds (`MAX_OBJECTS_PER_RUN=60`, `STALE_TLE_THRESHOLD_HOURS=48.0`, WGS-84 constants), `ORBITGUARD_ENV`, `ORBITGUARD_API_KEY`, `ORBITGUARD_CORS_ORIGINS`, `validate_runtime_config()`.
- `security.py`: `require_api_key` (`X-API-Key` / `Bearer`), `SlidingWindowRateLimiter`.
- `logging_utils.py`: Structured JSON logger (`request_id`, `job_id`, `endpoint`, `status`, `duration_ms`).
- `migrations.py`: Versioned idempotent SQLite schema migrations (`schema_migrations`, `WAL` mode, v1–v3).
- `jobs_store.py`: SQLite-backed durable screening jobs (`screening_jobs`) & restart recovery (`INTERRUPTED`).
- `monitoring.py` & `scheduler.py`: Owner-scoped `watchlists`, `monitoring_alerts` lifecycle & deduplication, `notifications` (in-app + optional SMTP), and single-process `WatchlistScheduler`.
- `models.py`: Pydantic request/response schemas.
- `tle_fetcher.py`: CelesTrak GP/TLE ingestion, disk cache, Line 1 epoch parsing, strict `LIVE` vs `SAMPLE` isolation.
- `propagator.py`: Vectorized `sgp4_array` propagation + `build_satrec` / `propagate_at_offset`.
- `conjunction.py`: Radial-band + 3D AABB prefiltering, optional 3D spatial-temporal voxel hashing (`use_spatial_hash`), multi-local-minima Golden-Section SGP4 TCA refinement.
- `risk_scoring.py`: 0–100 geometric risk score & urgency labeling.
- `probability.py`: 3×3 covariance validation, HBR resolution (`SUM_OF_RADII` / `RSS`), 2D B-plane Gauss-Legendre $P_c$.
- `cdm_parser.py`: KVN/XML CCSDS CDM subset parser, `COV_REF_FRAME`/`ITRF` validation, 6×6 $J_2$ STM propagation, EOP status.
- `frames.py`: IAU-76/FK5 inertial rotations (`TEME/J2000/EME2000/GCRF`), EOP CSV loading/interpolation, `itrf_to_teme_matrix`.
- `dimensions.py`: SQLite spacecraft dimensions registry + optional ESA DISCOSweb lookup.
- `maneuver.py`: RTN Encke $J_2$ RK4 impulsive & finite-burn maneuver evaluation, secondary screening, and trajectory simulation.
- `assistant.py`: Grounded Aerospace AI Assistant (`simple` / `technical` deterministic explainer + optional env-gated external LLM).
- `history.py`: SQLite persistence (`screening_runs`, `tle_snapshots`, `conjunction_events`, `maneuver_analyses`), trend classification, 10 s deduplication.

## 2. REST API Endpoints
- `GET /api/health`
- `GET /api/tles?group=...&use_sample_data=...`
- `POST /api/conjunctions/run`
- `POST /api/conjunctions/jobs`, `GET /api/conjunctions/jobs/{job_id}`, `DELETE /api/conjunctions/jobs/{job_id}`
- `GET /api/orbits/positions?run_id=...&t_offset_hours=...`
- `POST /api/probability/evaluate`
- `POST /api/cdm/evaluate`
- `GET /api/dimensions`, `POST /api/dimensions`
- `POST /api/maneuvers/analyze`, `POST /api/maneuvers/simulate`
- `POST /api/assistant/explain`
- `GET /api/history/runs`, `GET /api/history/runs/{run_id}`, `GET /api/history/conjunctions`, `GET /api/history/compare`
