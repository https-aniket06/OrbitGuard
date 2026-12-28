"""
OrbitGuard API.

Endpoints
---------
GET  /api/health                -> service + sample-data status
GET  /api/tles?group=stations   -> raw TLE records currently in use
POST /api/conjunctions/run      -> run the full pipeline, return ranked risk events

Run locally with:
    uvicorn app.main:app --reload
or simply:
    python run.py
"""

from __future__ import annotations

import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import assistant, config, dimensions, frames, history, jobs_store, migrations, monitoring
from .cdm_parser import CDMParseError, parse_and_evaluate_cdm
from .conjunction import find_conjunctions
from .dimensions import SpacecraftDimension
from .logging_utils import get_logger
from .maneuver import analyze_avoidance_maneuvers, simulate_maneuver_trajectory
from .scheduler import scheduler
from .security import client_identifier, rate_limiter, require_api_key
from .models import (
    AlertStateUpdateRequest,
    AssistantExplainRequest,
    AssistantExplainResponse,
    CDMEvaluationRequest,
    CDMEvaluationResponse,
    ConjunctionEvent,
    ConjunctionRequest,
    ConjunctionResponse,
    EventProvenance,
    HealthResponse,
    HistoricalConjunctionRecord,
    HistoricalRunDetail,
    HistoricalRunSummary,
    ManeuverAnalysisRequest,
    ManeuverAnalysisResponse,
    ManeuverSimulationRequest,
    ManeuverSimulationResponse,
    MonitoringAlertRecord,
    NotificationRecord,
    OrbitTrackResponse,
    PairEvolutionResponse,
    ProbabilityAssessment,
    ProbabilityEvaluationRequest,
    ScreenedObjectPosition,
    ScreeningJobStatus,
    TLERecord,
    TelemetryCatalogResponse,
    TelemetryStatusResponse,
    WatchlistCreateRequest,
    WatchlistRecord,
    WatchlistScreeningResult,
    WatchlistUpdateRequest,
)
from .probability import assess_conjunction_probability
from .propagator import PropagatedObject, build_satrec, propagate_all, propagate_at_offset, propagate_object
from .risk_scoring import score_all
from .tle_fetcher import (
    TLEFetchError,
    get_telemetry_status,
    get_tles,
    get_tles_with_provenance,
    parse_tle_epoch,
    refresh_telemetry,
    tle_age_hours,
)

logger = get_logger("orbitguard.api")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    config.validate_runtime_config()
    migrations.run_migrations()
    recovered = jobs_store.recover_interrupted_jobs()
    scheduler.start()
    logger.info(
        "OrbitGuard startup complete",
        extra={"status": "ok", "error_type": f"recovered_jobs={recovered}"},
    )
    try:
        yield
    finally:
        scheduler.stop()


app = FastAPI(
    title="OrbitGuard API",
    description="Satellite conjunction & collision risk screening pipeline.",
    version="0.1.0",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_and_rate_limit(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:12]
    path = request.url.path
    if path != "/api/health" and not rate_limiter.check(client_identifier(request), config.RATE_LIMIT_PER_MIN):
        logger.warning(
            "Rate limit exceeded",
            extra={"request_id": req_id, "endpoint": path, "status": 429, "error_type": "RateLimit"},
        )
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded.", "request_id": req_id})

    t0 = time.perf_counter()
    try:
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "HTTP request completed",
            extra={
                "request_id": req_id,
                "endpoint": path,
                "status": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
    except Exception as exc:
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        logger.error(
            "Unhandled server exception",
            extra={
                "request_id": req_id,
                "endpoint": path,
                "status": 500,
                "duration_ms": duration_ms,
                "error_type": type(exc).__name__,
            },
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "request_id": req_id},
        )


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=app.version,
        sample_data_available=config.SAMPLE_TLE_FILE.exists(),
        snapshot_data_available=config.SNAPSHOT_TLE_FILE.exists(),
        snapshot_date=config.SNAPSHOT_DATE,
    )


@app.get("/api/tles", response_model=list[TLERecord], dependencies=[Depends(require_api_key)])
def list_tles(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    use_snapshot_data: bool = False,
) -> list[TLERecord]:
    try:
        return get_tles(
            group=group,
            use_sample_data=use_sample_data,
            use_snapshot_data=use_snapshot_data,
        )
    except TLEFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/telemetry/status", response_model=TelemetryStatusResponse, dependencies=[Depends(require_api_key)])
def telemetry_status(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    use_snapshot_data: bool = False,
) -> TelemetryStatusResponse:
    return get_telemetry_status(
        group=group,
        use_sample_data=use_sample_data,
        use_snapshot_data=use_snapshot_data,
    )


@app.post("/api/telemetry/refresh", response_model=TelemetryCatalogResponse, dependencies=[Depends(require_api_key)])
def telemetry_refresh(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    force_refresh: bool = True,
    use_snapshot_data: bool = False,
) -> TelemetryCatalogResponse:
    records, status_resp = refresh_telemetry(
        group=group,
        use_sample_data=use_sample_data,
        force_refresh=force_refresh,
        use_snapshot_data=use_snapshot_data,
    )
    return TelemetryCatalogResponse(telemetry=status_resp, records=records)


@app.get("/api/telemetry/catalog", response_model=TelemetryCatalogResponse, dependencies=[Depends(require_api_key)])
def telemetry_catalog(
    group: str = config.DEFAULT_GROUP,
    use_sample_data: bool = False,
    use_snapshot_data: bool = False,
) -> TelemetryCatalogResponse:
    try:
        records, _ = get_tles_with_provenance(
            group=group,
            use_sample_data=use_sample_data,
            force_refresh=False,
            use_snapshot_data=use_snapshot_data,
        )
    except TLEFetchError:
        records = []
    status_resp = get_telemetry_status(
        group=group,
        use_sample_data=use_sample_data,
        use_snapshot_data=use_snapshot_data,
    )
    return TelemetryCatalogResponse(telemetry=status_resp, records=records)


def _enrich_events(
    events: List[ConjunctionEvent],
    propagated: Dict[str, PropagatedObject],
    start: datetime,
    req: ConjunctionRequest,
    mode: str,
    data_source: str,
    retrieved_at_iso: str,
) -> List[ConjunctionEvent]:
    """Attach scientific probability assessments and per-event provenance."""
    for event in events:
        obj_a = propagated.get(event.norad_id_a)
        obj_b = propagated.get(event.norad_id_b)

        epoch_a = parse_tle_epoch(obj_a.record.line1) if obj_a else None
        epoch_b = parse_tle_epoch(obj_b.record.line1) if obj_b else None
        age_a = tle_age_hours(epoch_a, start)
        age_b = tle_age_hours(epoch_b, start)
        ages = [a for a in (age_a, age_b) if a is not None]
        max_age = max(ages) if ages else None
        is_stale = max_age is not None and max_age > config.STALE_TLE_THRESHOLD_HOURS

        if mode == "SAMPLE":
            dq_status = "SAMPLE_DATA"
        elif is_stale:
            dq_status = "STALE_TLE"
        elif max_age is None:
            dq_status = "INCOMPLETE"
        else:
            dq_status = "NOMINAL"

        event.provenance = EventProvenance(
            tle_epoch_a_iso=epoch_a.isoformat() if epoch_a else None,
            tle_epoch_b_iso=epoch_b.isoformat() if epoch_b else None,
            tle_age_a_hours=age_a,
            tle_age_b_hours=age_b,
            max_tle_age_hours=max_age,
            tle_retrieved_at_iso=retrieved_at_iso,
            forecast_horizon_hours=req.window_hours,
            is_stale_tle=is_stale,
            data_quality_status=dq_status,
            mode=mode,
            data_source=data_source,
        )

        if obj_a is not None and obj_b is not None:
            t_target_s = event.time_to_closest_approach_hours * 3600.0
            idx = int(np.argmin(np.abs(obj_a.t_offsets - t_target_s)))
            radii_map = req.object_radii_m or {}
            dim_a = dimensions.lookup_object_radius(event.norad_id_a, overrides=radii_map)
            dim_b = dimensions.lookup_object_radius(event.norad_id_b, overrides=radii_map)
            hbr_src_note = (
                f"{dim_a.source} + {dim_b.source}"
                if dim_a is not None and dim_b is not None
                else None
            )
            event.probability = assess_conjunction_probability(
                r_a_km=obj_a.positions_km[idx],
                v_a_kmps=obj_a.velocities_kmps[idx],
                r_b_km=obj_b.positions_km[idx],
                v_b_kmps=obj_b.velocities_kmps[idx],
                hard_body_radius_m=req.hard_body_radius_m,
                hard_body_radius_source=hbr_src_note,
                radius_a_m=dim_a.radius_m if dim_a else None,
                radius_b_m=dim_b.radius_m if dim_b else None,
                allow_assumed_hbr=req.allow_assumed_hbr,
                hbr_convention=req.hbr_convention,
                allow_assumed_sigma=req.allow_assumed_sigma,
                assumed_sigma_km=req.assumed_sigma_km,
            )

        trend, prior_cnt = history.classify_event_against_history(
            event.norad_id_a, event.norad_id_b, event.miss_distance_km
        )
        event.trend_status = trend
        event.prior_assessments_count = prior_cnt
    return events


# In-memory background job registry (non-persistent across backend restarts;
# completed screening results are persisted separately in SQLite via history.py).
JOB_TTL_SECONDS = 3600.0
MAX_RETAINED_JOBS = 100
_JOBS_LOCK = threading.Lock()
_JOBS: Dict[str, ScreeningJobStatus] = {}
_JOB_CANCEL_FLAGS: Dict[str, threading.Event] = {}
_JOB_FINISHED_AT: Dict[str, float] = {}


def _cleanup_expired_jobs_locked(now_mono: Optional[float] = None) -> int:
    """
    Evict expired terminal jobs (and excess oldest terminal jobs beyond
    MAX_RETAINED_JOBS) while holding _JOBS_LOCK. Never evicts QUEUED or RUNNING jobs.
    """
    now = now_mono if now_mono is not None else time.monotonic()
    removed = 0
    expired = [
        jid
        for jid, fin in _JOB_FINISHED_AT.items()
        if (now - fin) >= JOB_TTL_SECONDS
        and jid in _JOBS
        and _JOBS[jid].status in ("COMPLETED", "FAILED", "CANCELLED")
    ]
    for jid in expired:
        _JOBS.pop(jid, None)
        _JOB_CANCEL_FLAGS.pop(jid, None)
        _JOB_FINISHED_AT.pop(jid, None)
        removed += 1

    if len(_JOBS) > MAX_RETAINED_JOBS:
        terminal_sorted = sorted(
            (
                (fin, jid)
                for jid, fin in _JOB_FINISHED_AT.items()
                if jid in _JOBS and _JOBS[jid].status in ("COMPLETED", "FAILED", "CANCELLED")
            ),
            key=lambda item: item[0],
        )
        for _, jid in terminal_sorted:
            if len(_JOBS) <= MAX_RETAINED_JOBS:
                break
            _JOBS.pop(jid, None)
            _JOB_CANCEL_FLAGS.pop(jid, None)
            _JOB_FINISHED_AT.pop(jid, None)
            removed += 1
    return removed

_VALID_JOB_TRANSITIONS: Dict[str, set[str]] = {
    "QUEUED": {"RUNNING", "CANCELLED", "INTERRUPTED"},
    "RUNNING": {"COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED"},
    "COMPLETED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
    "INTERRUPTED": set(),
}


def _transition_job_locked(
    job_id: str,
    new_status: str,
    *,
    stage: Optional[str] = None,
    completed_items: Optional[int] = None,
    total_items: Optional[int] = None,
    progress_percent: Optional[float] = None,
    error: Optional[str] = None,
    result: Optional[ConjunctionResponse] = None,
) -> bool:
    """Validate and apply a job lifecycle transition while holding _JOBS_LOCK."""
    job = _JOBS.get(job_id)
    if job is None:
        return False
    if new_status != job.status and new_status not in _VALID_JOB_TRANSITIONS.get(job.status, set()):
        return False
    job.status = new_status
    if stage is not None:
        job.stage = stage
    if completed_items is not None:
        job.completed_items = completed_items
    if total_items is not None:
        job.total_items = total_items
    if progress_percent is not None:
        job.progress_percent = progress_percent
    if error is not None:
        job.error = error
    if result is not None:
        job.result = result
    if new_status in ("COMPLETED", "FAILED", "CANCELLED", "INTERRUPTED"):
        _JOB_FINISHED_AT[job_id] = time.monotonic()
    try:
        jobs_store.save_job(job)
    except Exception as exc:
        logger.error(
            "Failed to persist job transition",
            extra={"job_id": job_id, "error_type": type(exc).__name__},
        )
    return True


def _execute_screening_pipeline(
    req: ConjunctionRequest,
    on_progress: Optional[Callable[[str, Optional[int], Optional[int]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> ConjunctionResponse:
    if on_progress:
        on_progress("FETCHING_TLES", None, None)

    records, provenance = get_tles_with_provenance(
        group=req.group,
        use_sample_data=req.use_sample_data,
        force_refresh=req.force_refresh,
        use_snapshot_data=req.use_snapshot_data,
    )
    if not records:
        raise TLEFetchError("No TLE records available to screen.")

    records = records[: config.MAX_OBJECTS_PER_RUN]
    start = datetime.now(timezone.utc)

    ages = []
    stale_count = 0
    for rec in records:
        ep = parse_tle_epoch(rec.line1)
        age = tle_age_hours(ep, start)
        if age is not None:
            ages.append(age)
            if age > config.STALE_TLE_THRESHOLD_HOURS:
                stale_count += 1
    provenance.stale_objects_count = stale_count
    provenance.max_tle_age_hours = max(ages) if ages else None
    if stale_count > 0:
        provenance.notes.append(
            f"{stale_count} of {len(records)} TLEs exceed the {config.STALE_TLE_THRESHOLD_HOURS:.0f}h freshness threshold."
        )

    total_recs = len(records)
    propagated: Dict[str, PropagatedObject] = {}
    for idx, rec in enumerate(records, start=1):
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Screening job cancelled by user.")
        try:
            propagated[rec.norad_id] = propagate_object(
                rec, start, req.window_hours, req.step_seconds
            )
        except Exception:
            pass
        if on_progress:
            on_progress("PROPAGATING_SGP4", idx, total_recs)

    run_id = str(uuid.uuid4())

    if len(propagated) < 2:
        resp = ConjunctionResponse(
            run_id=run_id,
            generated_at_iso=start.isoformat(),
            group=req.group,
            objects_tracked=len(propagated),
            window_hours=req.window_hours,
            threshold_km=req.threshold_km,
            step_seconds=req.step_seconds,
            provenance=provenance,
            events=[],
        )
        history.save_screening_run(resp, records)
        return resp

    if on_progress:
        on_progress("SCREENING_AND_REFINING", None, None)

    raw_events = find_conjunctions(
        propagated,
        threshold_km=req.threshold_km,
        propagation_start=start,
        cancel_event=cancel_event,
    )

    if on_progress:
        on_progress("RISK_AND_PROVENANCE", None, None)

    scored_events = score_all(raw_events, threshold_km=req.threshold_km, propagation_start=start)
    _enrich_events(
        scored_events,
        propagated=propagated,
        start=start,
        req=req,
        mode=provenance.mode,
        data_source=provenance.data_source,
        retrieved_at_iso=provenance.retrieved_at_iso,
    )

    dup_run_id = history.find_recent_duplicate_run(
        group=req.group,
        mode=provenance.mode,
        data_source=provenance.data_source,
        window_hours=req.window_hours,
        threshold_km=req.threshold_km,
        step_seconds=req.step_seconds,
        objects_tracked=len(propagated),
        event_count=len(scored_events),
        reference_time=start,
    )

    object_positions: List[ScreenedObjectPosition] = []
    for nid, obj in propagated.items():
        pos = obj.positions_km[0]
        if not np.any(np.isnan(pos)):
            alt_km = float(np.linalg.norm(pos) - config.EARTH_RADIUS_KM)
            object_positions.append(
                ScreenedObjectPosition(
                    norad_id=nid,
                    name=obj.record.name,
                    position_km=[round(float(x), 3) for x in pos],
                    altitude_km=round(alt_km, 2),
                )
            )

    if on_progress:
        on_progress("PERSISTING", None, None)

    resp = ConjunctionResponse(
        run_id=dup_run_id or run_id,
        generated_at_iso=start.isoformat(),
        group=req.group,
        objects_tracked=len(propagated),
        window_hours=req.window_hours,
        threshold_km=req.threshold_km,
        step_seconds=req.step_seconds,
        provenance=provenance,
        events=scored_events,
        object_positions=object_positions,
        positions_timestamp_iso=start.isoformat(),
    )
    if dup_run_id is None:
        history.save_screening_run(resp, records)
    return resp


@app.post("/api/conjunctions/run", response_model=ConjunctionResponse, dependencies=[Depends(require_api_key)])
def run_conjunction_pipeline(req: ConjunctionRequest) -> ConjunctionResponse:
    try:
        return _execute_screening_pipeline(req)
    except TLEFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _run_job_thread(job_id: str, req: ConjunctionRequest, cancel_ev: threading.Event) -> None:
    with _JOBS_LOCK:
        if cancel_ev.is_set() or not _transition_job_locked(job_id, "RUNNING", stage="FETCHING_TLES"):
            _transition_job_locked(job_id, "CANCELLED", stage="CANCELLED")
            return

    def on_progress(stage: str, done: Optional[int], total: Optional[int]) -> None:
        pct = round((done / total) * 100.0, 1) if done is not None and total else None
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
            if job and job.status == "RUNNING":
                job.stage = stage
                job.completed_items = done
                job.total_items = total
                job.progress_percent = pct

    try:
        result = _execute_screening_pipeline(req, on_progress=on_progress, cancel_event=cancel_ev)
        with _JOBS_LOCK:
            if cancel_ev.is_set():
                _transition_job_locked(job_id, "CANCELLED", stage="CANCELLED")
            else:
                _transition_job_locked(
                    job_id,
                    "COMPLETED",
                    stage="COMPLETE",
                    progress_percent=100.0,
                    result=result,
                )
    except Exception as exc:
        with _JOBS_LOCK:
            if cancel_ev.is_set():
                _transition_job_locked(job_id, "CANCELLED", stage="CANCELLED", error=str(exc))
            else:
                _transition_job_locked(job_id, "FAILED", stage="FAILED", error=str(exc))


@app.post("/api/conjunctions/jobs", response_model=ScreeningJobStatus, dependencies=[Depends(require_api_key)])
def start_screening_job(req: ConjunctionRequest) -> ScreeningJobStatus:
    job_id = str(uuid.uuid4())
    cancel_ev = threading.Event()
    status = ScreeningJobStatus(
        job_id=job_id,
        status="QUEUED",
        stage="QUEUED",
    )
    with _JOBS_LOCK:
        _cleanup_expired_jobs_locked()
        try:
            jobs_store.cleanup_expired_jobs(JOB_TTL_SECONDS, MAX_RETAINED_JOBS)
        except Exception:
            pass
        _JOBS[job_id] = status
        _JOB_CANCEL_FLAGS[job_id] = cancel_ev
        jobs_store.save_job(status)
        snapshot = status.model_copy(deep=True)
    t = threading.Thread(target=_run_job_thread, args=(job_id, req, cancel_ev), daemon=True)
    t.start()
    return snapshot


@app.get("/api/conjunctions/jobs/{job_id}", response_model=ScreeningJobStatus, dependencies=[Depends(require_api_key)])
def get_screening_job(job_id: str) -> ScreeningJobStatus:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            return job.model_copy(deep=True)
    persisted = jobs_store.get_job(job_id)
    if persisted is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return persisted


@app.delete("/api/conjunctions/jobs/{job_id}", response_model=ScreeningJobStatus, dependencies=[Depends(require_api_key)])
def cancel_screening_job(job_id: str) -> ScreeningJobStatus:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is not None:
            ev = _JOB_CANCEL_FLAGS.get(job_id)
            if ev:
                ev.set()
            if job.status in ("QUEUED", "RUNNING"):
                _transition_job_locked(job_id, "CANCELLED", stage="CANCELLED")
            return job.model_copy(deep=True)
    persisted = jobs_store.get_job(job_id)
    if persisted is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return persisted


@app.get("/api/orbits/positions", response_model=List[ScreenedObjectPosition], dependencies=[Depends(require_api_key)])
def get_orbit_positions(run_id: str, t_offset_hours: float = 0.0) -> List[ScreenedObjectPosition]:
    """Propagate archived TLEs from `run_id` to `t_offset_hours` using SGP4."""
    detail = history.get_run_detail(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Historical run '{run_id}' not found.")
    tles = history.get_run_tles(run_id)
    start = datetime.fromisoformat(detail.summary.generated_at_iso)
    t_offset_s = float(t_offset_hours) * 3600.0
    out: List[ScreenedObjectPosition] = []
    for rec in tles:
        res = propagate_at_offset(rec, start, t_offset_s)
        if res is None:
            continue
        pos, _ = res
        alt_km = float(np.linalg.norm(pos) - config.EARTH_RADIUS_KM)
        out.append(
            ScreenedObjectPosition(
                norad_id=rec.norad_id,
                name=rec.name,
                position_km=[round(float(x), 3) for x in pos],
                altitude_km=round(alt_km, 2),
            )
        )
    return out


def _orbital_period_seconds(record: TLERecord, satrec) -> float:
    """Derive nominal orbital period (seconds) from TLE mean motion (rev/day)."""
    try:
        # Line 2 columns 53-63 (0-indexed 52:63): mean motion in revolutions per day
        rev_per_day = float(record.line2[52:63].strip())
        if rev_per_day > 0:
            return max(600.0, min(86400.0 * 2.0, 86400.0 / rev_per_day))
    except (ValueError, IndexError):
        pass
    try:
        # satrec.no_kozai is rad/min
        no = float(getattr(satrec, "no_kozai", 0.0))
        if no > 0:
            return max(600.0, min(86400.0 * 2.0, (2.0 * np.pi / no) * 60.0))
    except Exception:
        pass
    return 5400.0


def _sample_arc_around_tca(
    record: TLERecord,
    satrec,
    start: datetime,
    tca_offset_s: float,
    period_s: float,
    step_s: float = 30.0,
) -> tuple[List[float], List[List[float]]]:
    """Sample one full orbital period centered on TCA, guaranteed to include offset 0.0."""
    half = period_s / 2.0
    neg_steps = np.arange(-step_s, -half - step_s * 0.5, -step_s)[::-1]
    pos_steps = np.arange(step_s, half + step_s * 0.5, step_s)
    rel_offsets = np.concatenate([neg_steps, np.array([0.0]), pos_steps])
    out_t: List[float] = []
    out_pos: List[List[float]] = []
    for dt_s in rel_offsets:
        res = propagate_at_offset(record, start, tca_offset_s + float(dt_s), satrec=satrec)
        if res is None:
            continue
        pos, _ = res
        if np.any(np.isnan(pos)):
            continue
        out_t.append(round(float(dt_s), 2))
        out_pos.append([round(float(x), 3) for x in pos])
    return out_t, out_pos


@app.get("/api/orbits/track", response_model=OrbitTrackResponse, dependencies=[Depends(require_api_key)])
def get_orbit_track(
    run_id: str,
    norad_id_a: str,
    norad_id_b: str,
    tca_iso: Optional[str] = None,
    include_tracked: bool = True,
) -> OrbitTrackResponse:
    """
    Read-only endpoint returning exact SGP4 orbital arcs (1 orbital period,
    30 s steps) and TCA ±5 min separation curve (1 s steps, including exact
    TCA) using the exact archived TLEs of `run_id`.
    """
    detail = history.get_run_detail(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Historical run '{run_id}' not found.")
    tles = history.get_run_tles(run_id)
    by_id = {r.norad_id: r for r in tles}
    rec_a = by_id.get(str(norad_id_a))
    rec_b = by_id.get(str(norad_id_b))
    if rec_a is None or rec_b is None:
        raise HTTPException(
            status_code=404,
            detail=f"NORAD ID(s) not found in run '{run_id}': {norad_id_a}, {norad_id_b}.",
        )

    start = datetime.fromisoformat(detail.summary.generated_at_iso)
    matched_event = next(
        (
            e
            for e in detail.events
            if (e.norad_id_a == str(norad_id_a) and e.norad_id_b == str(norad_id_b))
            or (e.norad_id_a == str(norad_id_b) and e.norad_id_b == str(norad_id_a))
        ),
        None,
    )

    resolved_tca_iso = tca_iso or (matched_event.closest_approach_iso if matched_event else None)
    if not resolved_tca_iso:
        raise HTTPException(
            status_code=400,
            detail="tca_iso is required when the NORAD pair is not listed in the run's events.",
        )

    tca_dt = datetime.fromisoformat(resolved_tca_iso)
    if tca_dt.tzinfo is None:
        tca_dt = tca_dt.replace(tzinfo=timezone.utc)
    tca_offset_s = (tca_dt - start).total_seconds()
    gmst_val = float(frames.gmst_rad(tca_dt))

    sat_a = build_satrec(rec_a)
    sat_b = build_satrec(rec_b)
    period_a = _orbital_period_seconds(rec_a, sat_a)
    period_b = _orbital_period_seconds(rec_b, sat_b)

    arc_t_a, arc_pos_a = _sample_arc_around_tca(rec_a, sat_a, start, tca_offset_s, period_a, step_s=30.0)
    arc_t_b, arc_pos_b = _sample_arc_around_tca(rec_b, sat_b, start, tca_offset_s, period_b, step_s=30.0)

    # Exact separation curve: TCA ± 5 min (±300 s) at 1 s steps, including 0.0 s
    sep_t: List[float] = []
    sep_d: List[float] = []
    for dt_s in range(-300, 301, 1):
        res_a = propagate_at_offset(rec_a, start, tca_offset_s + float(dt_s), satrec=sat_a)
        res_b = propagate_at_offset(rec_b, start, tca_offset_s + float(dt_s), satrec=sat_b)
        if res_a is None or res_b is None:
            continue
        pos_a, _ = res_a
        pos_b, _ = res_b
        if np.any(np.isnan(pos_a)) or np.any(np.isnan(pos_b)):
            continue
        dist = float(np.linalg.norm(pos_a - pos_b))
        sep_t.append(float(dt_s))
        sep_d.append(round(dist, 4))

    if not sep_d:
        raise HTTPException(status_code=500, detail="Could not propagate separation curve for this pair.")

    min_idx = int(np.argmin(sep_d))
    min_dist = float(sep_d[min_idx])
    min_off = float(sep_t[min_idx])
    reported_miss = float(matched_event.miss_distance_km) if matched_event is not None else None
    mismatch = round(abs(min_dist - reported_miss), 4) if reported_miss is not None else None

    tracked: List[ScreenedObjectPosition] = []
    if include_tracked:
        for rec in tles:
            res = propagate_at_offset(rec, start, tca_offset_s)
            if res is None:
                continue
            pos, _ = res
            if np.any(np.isnan(pos)):
                continue
            alt_km = float(np.linalg.norm(pos) - config.EARTH_RADIUS_KM)
            tracked.append(
                ScreenedObjectPosition(
                    norad_id=rec.norad_id,
                    name=rec.name,
                    position_km=[round(float(x), 3) for x in pos],
                    altitude_km=round(alt_km, 2),
                )
            )

    return OrbitTrackResponse(
        run_id=run_id,
        norad_id_a=rec_a.norad_id,
        object_a=rec_a.name,
        period_a_seconds=round(period_a, 2),
        norad_id_b=rec_b.norad_id,
        object_b=rec_b.name,
        period_b_seconds=round(period_b, 2),
        tca_iso=tca_dt.isoformat(),
        tca_offset_seconds=round(tca_offset_s, 3),
        gmst_rad_at_tca=gmst_val,
        arc_step_seconds=30.0,
        arc_t_offsets_from_tca_s_a=arc_t_a,
        arc_positions_a_km=arc_pos_a,
        arc_t_offsets_from_tca_s_b=arc_t_b,
        arc_positions_b_km=arc_pos_b,
        separation_t_offsets_from_tca_s=sep_t,
        separation_distances_km=sep_d,
        separation_min_km=round(min_dist, 4),
        separation_min_offset_s=min_off,
        reported_miss_distance_km=reported_miss,
        min_mismatch_km=mismatch,
        tracked_positions_at_tca=tracked,
    )


@app.post("/api/probability/evaluate", response_model=ProbabilityAssessment, dependencies=[Depends(require_api_key)])
def evaluate_probability(req: ProbabilityEvaluationRequest) -> ProbabilityAssessment:
    return assess_conjunction_probability(
        r_a_km=np.asarray(req.position_a_km, dtype=np.float64),
        v_a_kmps=np.asarray(req.velocity_a_kmps, dtype=np.float64),
        r_b_km=np.asarray(req.position_b_km, dtype=np.float64),
        v_b_kmps=np.asarray(req.velocity_b_kmps, dtype=np.float64),
        covariance_a=req.covariance_a,
        covariance_b=req.covariance_b,
        hard_body_radius_m=req.hard_body_radius_m,
        hard_body_radius_source=req.hard_body_radius_source,
        radius_a_m=req.radius_a_m,
        radius_b_m=req.radius_b_m,
        allow_assumed_hbr=req.allow_assumed_hbr,
        hbr_convention=req.hbr_convention,
        allow_assumed_sigma=req.allow_assumed_sigma,
        assumed_sigma_km=req.assumed_sigma_km,
    )


@app.get("/api/dimensions", response_model=List[SpacecraftDimension], dependencies=[Depends(require_api_key)])
def list_spacecraft_dimensions() -> List[SpacecraftDimension]:
    return dimensions.list_dimensions()


@app.post("/api/dimensions", response_model=SpacecraftDimension, dependencies=[Depends(require_api_key)])
def register_spacecraft_dimension(dim: SpacecraftDimension) -> SpacecraftDimension:
    return dimensions.save_operator_dimension(
        norad_id=dim.norad_id,
        radius_m=dim.radius_m,
        source=dim.source,
        is_verified=dim.is_verified,
        notes=dim.notes,
    )


@app.post("/api/cdm/evaluate", response_model=CDMEvaluationResponse, dependencies=[Depends(require_api_key)])
def evaluate_cdm(req: CDMEvaluationRequest) -> CDMEvaluationResponse:
    try:
        res = parse_and_evaluate_cdm(
            content=req.cdm_content,
            hard_body_radius_m=req.hard_body_radius_m,
            allow_assumed_hbr=req.allow_assumed_hbr,
        )
    except CDMParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return CDMEvaluationResponse(**res)


@app.post("/api/maneuvers/analyze", response_model=ManeuverAnalysisResponse, dependencies=[Depends(require_api_key)])
def analyze_maneuvers(req: ManeuverAnalysisRequest) -> ManeuverAnalysisResponse:
    start = datetime.now(timezone.utc)
    if req.run_id:
        run_detail = history.get_run_detail(req.run_id)
        if run_detail is None:
            raise HTTPException(status_code=404, detail=f"Historical run '{req.run_id}' not found.")
        records = history.get_run_tles(req.run_id)
        if not records:
            raise HTTPException(status_code=404, detail=f"No archived TLEs found for run '{req.run_id}'.")
        start = datetime.fromisoformat(run_detail.summary.generated_at_iso)
        mode = run_detail.summary.mode
        data_source = run_detail.summary.data_source
    else:
        try:
            records, prov = get_tles_with_provenance(
                group=req.group,
                use_sample_data=req.use_sample_data,
                force_refresh=False,
            )
        except TLEFetchError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        records = records[: config.MAX_OBJECTS_PER_RUN]
        mode = prov.mode
        data_source = prov.data_source

    propagated = propagate_all(
        records,
        start=start,
        window_hours=req.window_hours,
        step_seconds=req.step_seconds,
    )
    try:
        analysis = analyze_avoidance_maneuvers(
            req=req,
            propagated=propagated,
            propagation_start=start,
            mode=mode,
            data_source=data_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    history.save_maneuver_analysis(analysis, norad_id_a=req.norad_id_a, norad_id_b=req.norad_id_b)
    return analysis


@app.post("/api/maneuvers/simulate", response_model=ManeuverSimulationResponse, dependencies=[Depends(require_api_key)])
def simulate_maneuver(req: ManeuverSimulationRequest) -> ManeuverSimulationResponse:
    start = datetime.now(timezone.utc)
    if req.run_id:
        run_detail = history.get_run_detail(req.run_id)
        if run_detail is None:
            raise HTTPException(status_code=404, detail=f"Historical run '{req.run_id}' not found.")
        records = history.get_run_tles(req.run_id)
        start = datetime.fromisoformat(run_detail.summary.generated_at_iso)
    else:
        try:
            records, _ = get_tles_with_provenance(
                group=req.group,
                use_sample_data=req.use_sample_data,
                force_refresh=False,
            )
        except TLEFetchError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        records = records[: config.MAX_OBJECTS_PER_RUN]

    propagated = propagate_all(
        records,
        start=start,
        window_hours=req.window_hours,
        step_seconds=req.step_seconds,
    )
    try:
        return simulate_maneuver_trajectory(req, propagated, propagation_start=start)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/assistant/explain", response_model=AssistantExplainResponse, dependencies=[Depends(require_api_key)])
def explain_with_ai_assistant(req: AssistantExplainRequest) -> AssistantExplainResponse:
    return assistant.explain_with_assistant(req)


@app.get("/api/history/runs", response_model=List[HistoricalRunSummary], dependencies=[Depends(require_api_key)])
def list_historical_runs(limit: int = 50) -> List[HistoricalRunSummary]:
    return history.list_runs(limit=limit)


@app.get("/api/history/runs/{run_id}", response_model=HistoricalRunDetail, dependencies=[Depends(require_api_key)])
def get_historical_run(run_id: str) -> HistoricalRunDetail:
    detail = history.get_run_detail(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Historical run '{run_id}' not found.")
    return detail


@app.get("/api/history/conjunctions", response_model=List[HistoricalConjunctionRecord], dependencies=[Depends(require_api_key)])
def search_historical_conjunctions(
    query: str = "",
    norad_id: str = "",
    limit: int = 100,
) -> List[HistoricalConjunctionRecord]:
    return history.search_conjunctions(query=query, norad_id=norad_id, limit=limit)


@app.get("/api/history/compare", response_model=PairEvolutionResponse, dependencies=[Depends(require_api_key)])
def compare_pair_assessments(norad_id_a: str, norad_id_b: str) -> PairEvolutionResponse:
    return history.get_pair_evolution(norad_id_a=norad_id_a, norad_id_b=norad_id_b)


def _owner_scope(x_operator_scope: Optional[str] = Header(default="default", alias="X-Operator-Scope")) -> str:
    scope = (x_operator_scope or "default").strip()
    return scope[:64] if scope else "default"


@app.get("/api/watchlists", response_model=List[WatchlistRecord], dependencies=[Depends(require_api_key)])
def list_watchlists_endpoint(scope: str = Depends(_owner_scope)) -> List[WatchlistRecord]:
    return monitoring.list_watchlists(owner_scope=scope)


@app.post("/api/watchlists", response_model=WatchlistRecord, dependencies=[Depends(require_api_key)])
def create_watchlist_endpoint(
    req: WatchlistCreateRequest, scope: str = Depends(_owner_scope)
) -> WatchlistRecord:
    try:
        return monitoring.create_watchlist(req, owner_scope=scope)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/watchlists/{watchlist_id}", response_model=WatchlistRecord, dependencies=[Depends(require_api_key)])
def update_watchlist_endpoint(
    watchlist_id: str, req: WatchlistUpdateRequest, scope: str = Depends(_owner_scope)
) -> WatchlistRecord:
    try:
        updated = monitoring.update_watchlist(watchlist_id, req, owner_scope=scope)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Watchlist '{watchlist_id}' not found.")
    return updated


@app.delete("/api/watchlists/{watchlist_id}", dependencies=[Depends(require_api_key)])
def delete_watchlist_endpoint(watchlist_id: str, scope: str = Depends(_owner_scope)) -> Dict[str, object]:
    ok = monitoring.delete_watchlist(watchlist_id, owner_scope=scope)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Watchlist '{watchlist_id}' not found.")
    return {"deleted": True, "watchlist_id": watchlist_id, "history_preserved": True}


@app.post("/api/watchlists/{watchlist_id}/run", response_model=WatchlistScreeningResult, dependencies=[Depends(require_api_key)])
def run_watchlist_now_endpoint(
    watchlist_id: str, scope: str = Depends(_owner_scope)
) -> WatchlistScreeningResult:
    wl = monitoring.get_watchlist(watchlist_id, owner_scope=scope)
    if wl is None:
        raise HTTPException(status_code=404, detail=f"Watchlist '{watchlist_id}' not found.")
    try:
        return monitoring.run_watchlist_screening(wl)
    except TLEFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/alerts", response_model=List[MonitoringAlertRecord], dependencies=[Depends(require_api_key)])
def list_alerts_endpoint(
    watchlist_id: Optional[str] = None,
    state: Optional[str] = None,
    limit: int = 100,
    scope: str = Depends(_owner_scope),
) -> List[MonitoringAlertRecord]:
    return monitoring.list_alerts(owner_scope=scope, watchlist_id=watchlist_id, state=state, limit=limit)


@app.patch("/api/alerts/{alert_id}/state", response_model=MonitoringAlertRecord, dependencies=[Depends(require_api_key)])
def update_alert_state_endpoint(
    alert_id: str, req: AlertStateUpdateRequest, scope: str = Depends(_owner_scope)
) -> MonitoringAlertRecord:
    try:
        updated = monitoring.update_alert_state(alert_id, req.state, owner_scope=scope, note=req.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Alert '{alert_id}' not found.")
    return updated


@app.get("/api/notifications", response_model=List[NotificationRecord], dependencies=[Depends(require_api_key)])
def list_notifications_endpoint(
    limit: int = 100, scope: str = Depends(_owner_scope)
) -> List[NotificationRecord]:
    return monitoring.list_notifications(owner_scope=scope, limit=limit)


@app.get("/api/monitoring/scheduler-status", dependencies=[Depends(require_api_key)])
def scheduler_status_endpoint() -> Dict[str, object]:
    return scheduler.status()
