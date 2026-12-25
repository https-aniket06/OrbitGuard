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

import uuid
from datetime import datetime, timezone
from typing import Dict, List

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from . import config, history
from .conjunction import find_conjunctions
from .maneuver import analyze_avoidance_maneuvers
from .models import (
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
    PairEvolutionResponse,
    ProbabilityAssessment,
    ProbabilityEvaluationRequest,
    TLERecord,
)
from .probability import assess_conjunction_probability
from .propagator import PropagatedObject, propagate_all
from .risk_scoring import score_all
from .tle_fetcher import (
    TLEFetchError,
    get_tles,
    get_tles_with_provenance,
    parse_tle_epoch,
    tle_age_hours,
)

app = FastAPI(
    title="OrbitGuard API",
    description="Satellite conjunction & collision risk screening pipeline.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        version=app.version,
        sample_data_available=config.SAMPLE_TLE_FILE.exists(),
    )


@app.get("/api/tles", response_model=list[TLERecord])
def list_tles(group: str = config.DEFAULT_GROUP, use_sample_data: bool = False) -> list[TLERecord]:
    try:
        return get_tles(group=group, use_sample_data=use_sample_data)
    except TLEFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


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
            event.probability = assess_conjunction_probability(
                r_a_km=obj_a.positions_km[idx],
                v_a_kmps=obj_a.velocities_kmps[idx],
                r_b_km=obj_b.positions_km[idx],
                v_b_kmps=obj_b.velocities_kmps[idx],
                hard_body_radius_m=req.hard_body_radius_m,
                allow_assumed_sigma=req.allow_assumed_sigma,
                assumed_sigma_km=req.assumed_sigma_km,
            )
    return events


@app.post("/api/conjunctions/run", response_model=ConjunctionResponse)
def run_conjunction_pipeline(req: ConjunctionRequest) -> ConjunctionResponse:
    try:
        records, provenance = get_tles_with_provenance(
            group=req.group,
            use_sample_data=req.use_sample_data,
            force_refresh=req.force_refresh,
        )
    except TLEFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if not records:
        raise HTTPException(status_code=502, detail="No TLE records available to screen.")

    records = records[: config.MAX_OBJECTS_PER_RUN]

    start = datetime.now(timezone.utc)

    # Compute catalog-level TLE freshness stats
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

    propagated = propagate_all(
        records,
        start=start,
        window_hours=req.window_hours,
        step_seconds=req.step_seconds,
    )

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

    raw_events = find_conjunctions(propagated, threshold_km=req.threshold_km)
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

    resp = ConjunctionResponse(
        run_id=run_id,
        generated_at_iso=start.isoformat(),
        group=req.group,
        objects_tracked=len(propagated),
        window_hours=req.window_hours,
        threshold_km=req.threshold_km,
        step_seconds=req.step_seconds,
        provenance=provenance,
        events=scored_events,
    )
    history.save_screening_run(resp, records)
    return resp


@app.post("/api/probability/evaluate", response_model=ProbabilityAssessment)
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
        allow_assumed_sigma=req.allow_assumed_sigma,
        assumed_sigma_km=req.assumed_sigma_km,
    )


@app.post("/api/maneuvers/analyze", response_model=ManeuverAnalysisResponse)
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


@app.get("/api/history/runs", response_model=List[HistoricalRunSummary])
def list_historical_runs(limit: int = 50) -> List[HistoricalRunSummary]:
    return history.list_runs(limit=limit)


@app.get("/api/history/runs/{run_id}", response_model=HistoricalRunDetail)
def get_historical_run(run_id: str) -> HistoricalRunDetail:
    detail = history.get_run_detail(run_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Historical run '{run_id}' not found.")
    return detail


@app.get("/api/history/conjunctions", response_model=List[HistoricalConjunctionRecord])
def search_historical_conjunctions(
    query: str = "",
    norad_id: str = "",
    limit: int = 100,
) -> List[HistoricalConjunctionRecord]:
    return history.search_conjunctions(query=query, norad_id=norad_id, limit=limit)


@app.get("/api/history/compare", response_model=PairEvolutionResponse)
def compare_pair_assessments(norad_id_a: str, norad_id_b: str) -> PairEvolutionResponse:
    return history.get_pair_evolution(norad_id_a=norad_id_a, norad_id_b=norad_id_b)
