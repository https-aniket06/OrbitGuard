"""
SQLite-backed Historical Tracking Store for OrbitGuard.

Persists every screening run, archived TLE snapshot, flagged conjunction event,
data provenance, probability/uncertainty assessment, and maneuver analysis so
assessments survive application restarts and can be compared over time.

Never fabricates historical records: only genuine screening runs and maneuver
analyses are persisted.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from . import config
from .models import (
    ConjunctionEvent,
    ConjunctionResponse,
    DataProvenance,
    EventProvenance,
    HistoricalConjunctionRecord,
    HistoricalRunDetail,
    HistoricalRunSummary,
    ManeuverAnalysisResponse,
    PairEvolutionPoint,
    PairEvolutionResponse,
    ProbabilityAssessment,
    TLERecord,
)


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or config.HISTORY_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[Path] = None) -> None:
    """Create historical tracking tables if they do not yet exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS screening_runs (
                run_id TEXT PRIMARY KEY,
                generated_at_iso TEXT NOT NULL,
                group_name TEXT NOT NULL,
                mode TEXT NOT NULL,
                data_source TEXT NOT NULL,
                objects_tracked INTEGER NOT NULL,
                window_hours REAL NOT NULL,
                threshold_km REAL NOT NULL,
                step_seconds REAL NOT NULL,
                event_count INTEGER NOT NULL,
                critical_count INTEGER NOT NULL,
                stale_objects_count INTEGER NOT NULL,
                provenance_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tle_snapshots (
                snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL REFERENCES screening_runs(run_id) ON DELETE CASCADE,
                norad_id TEXT NOT NULL,
                name TEXT NOT NULL,
                line1 TEXT NOT NULL,
                line2 TEXT NOT NULL,
                epoch_iso TEXT,
                retrieved_at_iso TEXT,
                source TEXT
            );

            CREATE TABLE IF NOT EXISTS conjunction_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL REFERENCES screening_runs(run_id) ON DELETE CASCADE,
                object_a TEXT NOT NULL,
                object_b TEXT NOT NULL,
                norad_id_a TEXT NOT NULL,
                norad_id_b TEXT NOT NULL,
                miss_distance_km REAL NOT NULL,
                relative_velocity_kmps REAL NOT NULL,
                time_to_closest_approach_hours REAL NOT NULL,
                closest_approach_iso TEXT NOT NULL,
                risk_score REAL NOT NULL,
                urgency TEXT NOT NULL,
                collision_probability REAL,
                uncertainty_status TEXT,
                data_quality_status TEXT,
                tle_epoch_a_iso TEXT,
                tle_epoch_b_iso TEXT,
                tle_age_a_hours REAL,
                tle_age_b_hours REAL,
                probability_json TEXT,
                provenance_json TEXT
            );

            CREATE TABLE IF NOT EXISTS maneuver_analyses (
                analysis_id TEXT PRIMARY KEY,
                run_id TEXT,
                analyzed_at_iso TEXT NOT NULL,
                norad_id_a TEXT NOT NULL,
                norad_id_b TEXT NOT NULL,
                maneuvering_norad_id TEXT NOT NULL,
                threat_norad_id TEXT NOT NULL,
                response_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_events_norad_pair
                ON conjunction_events(norad_id_a, norad_id_b);
            CREATE INDEX IF NOT EXISTS idx_events_run
                ON conjunction_events(run_id);
            CREATE INDEX IF NOT EXISTS idx_tles_run
                ON tle_snapshots(run_id);
            """
        )


def classify_pair_trend(
    assessments: List[PairEvolutionPoint],
) -> Tuple[str, Optional[float], Optional[float]]:
    """
    Classify a conjunction pair's trajectory evolution from real historical
    assessments: NO_DATA, NEWLY_DETECTED, WORSENING, IMPROVING, or RECURRING_STABLE.
    """
    if not assessments:
        return "NO_DATA", None, None
    if len(assessments) == 1:
        return "NEWLY_DETECTED", None, None
    prev = assessments[-2]
    latest = assessments[-1]
    miss_delta = round(latest.miss_distance_km - prev.miss_distance_km, 3)
    risk_delta = round(latest.risk_score - prev.risk_score, 1)
    if miss_delta < -0.05:
        trend = "WORSENING"
    elif miss_delta > 0.05:
        trend = "IMPROVING"
    else:
        trend = "RECURRING_STABLE"
    return trend, miss_delta, risk_delta


def classify_event_against_history(
    norad_id_a: str,
    norad_id_b: str,
    current_miss_km: float,
    db_path: Optional[Path] = None,
) -> Tuple[str, int]:
    """
    Compare a newly screened conjunction against prior stored assessments
    for the same NORAD pair without fabricating history.
    """
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.miss_distance_km
            FROM conjunction_events c
            JOIN screening_runs r ON c.run_id = r.run_id
            WHERE (c.norad_id_a = ? AND c.norad_id_b = ?)
               OR (c.norad_id_a = ? AND c.norad_id_b = ?)
            ORDER BY r.generated_at_iso ASC
            """,
            (norad_id_a, norad_id_b, norad_id_b, norad_id_a),
        ).fetchall()

    count = len(rows)
    if count == 0:
        return "NEWLY_DETECTED", 0
    prev_miss = float(rows[-1]["miss_distance_km"])
    delta = current_miss_km - prev_miss
    if delta < -0.05:
        return "WORSENING", count
    if delta > 0.05:
        return "IMPROVING", count
    return "RECURRING_STABLE", count


def find_recent_duplicate_run(
    group: str,
    mode: str,
    data_source: str,
    window_hours: float,
    threshold_km: float,
    step_seconds: float,
    objects_tracked: int,
    event_count: int,
    reference_time: datetime,
    dedup_window_seconds: float = 10.0,
    db_path: Optional[Path] = None,
) -> Optional[str]:
    """
    Return an existing run_id if an identical screening run was recorded
    within `dedup_window_seconds` (prevents accidental double-click duplicates).
    """
    init_db(db_path)
    cutoff = (reference_time - timedelta(seconds=dedup_window_seconds)).isoformat()
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT run_id FROM screening_runs
            WHERE group_name = ? AND mode = ? AND data_source = ?
              AND window_hours = ? AND threshold_km = ? AND step_seconds = ?
              AND objects_tracked = ? AND event_count = ?
              AND generated_at_iso >= ?
            ORDER BY generated_at_iso DESC
            LIMIT 1
            """,
            (
                group,
                mode,
                data_source,
                window_hours,
                threshold_km,
                step_seconds,
                objects_tracked,
                event_count,
                cutoff,
            ),
        ).fetchone()
    return row["run_id"] if row else None


def save_screening_run(
    response: ConjunctionResponse,
    tle_records: List[TLERecord],
    db_path: Optional[Path] = None,
) -> None:
    """Persist a completed screening run, its TLE snapshots, and all flagged events."""
    init_db(db_path)
    assert response.run_id is not None
    prov = response.provenance or DataProvenance(
        mode="LIVE",
        data_source="unknown",
        retrieved_at_iso=response.generated_at_iso,
    )
    critical_count = sum(1 for e in response.events if e.urgency == "Critical")

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO screening_runs (
                run_id, generated_at_iso, group_name, mode, data_source,
                objects_tracked, window_hours, threshold_km, step_seconds,
                event_count, critical_count, stale_objects_count, provenance_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                response.run_id,
                response.generated_at_iso,
                response.group,
                prov.mode,
                prov.data_source,
                response.objects_tracked,
                response.window_hours,
                response.threshold_km,
                response.step_seconds,
                len(response.events),
                critical_count,
                prov.stale_objects_count,
                prov.model_dump_json(),
            ),
        )

        conn.executemany(
            """
            INSERT INTO tle_snapshots (
                run_id, norad_id, name, line1, line2, epoch_iso, retrieved_at_iso, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    response.run_id,
                    r.norad_id,
                    r.name,
                    r.line1,
                    r.line2,
                    r.epoch_iso,
                    r.retrieved_at_iso,
                    r.source,
                )
                for r in tle_records
            ],
        )

        conn.executemany(
            """
            INSERT INTO conjunction_events (
                run_id, object_a, object_b, norad_id_a, norad_id_b,
                miss_distance_km, relative_velocity_kmps, time_to_closest_approach_hours,
                closest_approach_iso, risk_score, urgency,
                collision_probability, uncertainty_status, data_quality_status,
                tle_epoch_a_iso, tle_epoch_b_iso, tle_age_a_hours, tle_age_b_hours,
                probability_json, provenance_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    response.run_id,
                    e.object_a,
                    e.object_b,
                    e.norad_id_a,
                    e.norad_id_b,
                    e.miss_distance_km,
                    e.relative_velocity_kmps,
                    e.time_to_closest_approach_hours,
                    e.closest_approach_iso,
                    e.risk_score,
                    e.urgency,
                    e.probability.collision_probability if e.probability else None,
                    e.probability.uncertainty_status if e.probability else None,
                    e.provenance.data_quality_status if e.provenance else None,
                    e.provenance.tle_epoch_a_iso if e.provenance else None,
                    e.provenance.tle_epoch_b_iso if e.provenance else None,
                    e.provenance.tle_age_a_hours if e.provenance else None,
                    e.provenance.tle_age_b_hours if e.provenance else None,
                    e.probability.model_dump_json() if e.probability else None,
                    e.provenance.model_dump_json() if e.provenance else None,
                )
                for e in response.events
            ],
        )


def save_maneuver_analysis(
    analysis: ManeuverAnalysisResponse,
    norad_id_a: str,
    norad_id_b: str,
    db_path: Optional[Path] = None,
) -> None:
    """Persist a maneuver analysis result."""
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO maneuver_analyses (
                analysis_id, run_id, analyzed_at_iso, norad_id_a, norad_id_b,
                maneuvering_norad_id, threat_norad_id, response_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis.analysis_id,
                analysis.run_id,
                analysis.analyzed_at_iso,
                norad_id_a,
                norad_id_b,
                analysis.maneuvering_norad_id,
                analysis.threat_norad_id,
                analysis.model_dump_json(),
            ),
        )


def list_runs(limit: int = 50, db_path: Optional[Path] = None) -> List[HistoricalRunSummary]:
    """Return recent screening runs, newest first."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT run_id, generated_at_iso, group_name, mode, data_source,
                   objects_tracked, window_hours, threshold_km, step_seconds,
                   event_count, critical_count, stale_objects_count
            FROM screening_runs
            ORDER BY generated_at_iso DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [
        HistoricalRunSummary(
            run_id=r["run_id"],
            generated_at_iso=r["generated_at_iso"],
            group=r["group_name"],
            mode=r["mode"],
            data_source=r["data_source"],
            objects_tracked=r["objects_tracked"],
            window_hours=r["window_hours"],
            threshold_km=r["threshold_km"],
            step_seconds=r["step_seconds"],
            event_count=r["event_count"],
            critical_count=r["critical_count"],
            stale_objects_count=r["stale_objects_count"],
        )
        for r in rows
    ]


def get_run_tles(run_id: str, db_path: Optional[Path] = None) -> List[TLERecord]:
    """Retrieve the exact archived TLE snapshot for a historical run."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT norad_id, name, line1, line2, epoch_iso, retrieved_at_iso, source
            FROM tle_snapshots
            WHERE run_id = ?
            ORDER BY snapshot_id ASC
            """,
            (run_id,),
        ).fetchall()
    return [
        TLERecord(
            name=r["name"],
            norad_id=r["norad_id"],
            line1=r["line1"],
            line2=r["line2"],
            epoch_iso=r["epoch_iso"],
            retrieved_at_iso=r["retrieved_at_iso"],
            source=r["source"],
        )
        for r in rows
    ]


def get_run_detail(run_id: str, db_path: Optional[Path] = None) -> Optional[HistoricalRunDetail]:
    """Retrieve full details for a single screening run."""
    init_db(db_path)
    with _connect(db_path) as conn:
        run_row = conn.execute(
            "SELECT * FROM screening_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if run_row is None:
            return None

        event_rows = conn.execute(
            "SELECT * FROM conjunction_events WHERE run_id = ? ORDER BY risk_score DESC",
            (run_id,),
        ).fetchall()

        tle_count_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM tle_snapshots WHERE run_id = ?", (run_id,)
        ).fetchone()

        maneuver_rows = conn.execute(
            "SELECT response_json FROM maneuver_analyses WHERE run_id = ? ORDER BY analyzed_at_iso DESC",
            (run_id,),
        ).fetchall()

    events = [
        ConjunctionEvent(
            object_a=e["object_a"],
            object_b=e["object_b"],
            norad_id_a=e["norad_id_a"],
            norad_id_b=e["norad_id_b"],
            miss_distance_km=e["miss_distance_km"],
            relative_velocity_kmps=e["relative_velocity_kmps"],
            time_to_closest_approach_hours=e["time_to_closest_approach_hours"],
            closest_approach_iso=e["closest_approach_iso"],
            risk_score=e["risk_score"],
            urgency=e["urgency"],
            probability=(
                ProbabilityAssessment.model_validate_json(e["probability_json"])
                if e["probability_json"]
                else None
            ),
            provenance=(
                EventProvenance.model_validate_json(e["provenance_json"])
                if e["provenance_json"]
                else None
            ),
        )
        for e in event_rows
    ]

    summary = HistoricalRunSummary(
        run_id=run_row["run_id"],
        generated_at_iso=run_row["generated_at_iso"],
        group=run_row["group_name"],
        mode=run_row["mode"],
        data_source=run_row["data_source"],
        objects_tracked=run_row["objects_tracked"],
        window_hours=run_row["window_hours"],
        threshold_km=run_row["threshold_km"],
        step_seconds=run_row["step_seconds"],
        event_count=run_row["event_count"],
        critical_count=run_row["critical_count"],
        stale_objects_count=run_row["stale_objects_count"],
    )

    return HistoricalRunDetail(
        summary=summary,
        provenance=DataProvenance.model_validate_json(run_row["provenance_json"]),
        events=events,
        tle_count=tle_count_row["cnt"] if tle_count_row else 0,
        maneuver_analyses=[
            ManeuverAnalysisResponse.model_validate_json(m["response_json"])
            for m in maneuver_rows
        ],
    )


def search_conjunctions(
    query: str = "",
    norad_id: str = "",
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> List[HistoricalConjunctionRecord]:
    """Search historical conjunction events by satellite name or NORAD ID."""
    init_db(db_path)
    sql = """
        SELECT c.*, r.generated_at_iso, r.mode, r.data_source
        FROM conjunction_events c
        JOIN screening_runs r ON c.run_id = r.run_id
        WHERE 1=1
    """
    params: list = []

    if norad_id.strip():
        nid = norad_id.strip()
        sql += " AND (c.norad_id_a = ? OR c.norad_id_b = ?)"
        params.extend([nid, nid])

    if query.strip():
        like = f"%{query.strip()}%"
        sql += " AND (c.object_a LIKE ? OR c.object_b LIKE ? OR c.norad_id_a LIKE ? OR c.norad_id_b LIKE ?)"
        params.extend([like, like, like, like])

    sql += " ORDER BY r.generated_at_iso DESC, c.risk_score DESC LIMIT ?"
    params.append(limit)

    with _connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()

    return [
        HistoricalConjunctionRecord(
            event_id=r["event_id"],
            run_id=r["run_id"],
            generated_at_iso=r["generated_at_iso"],
            mode=r["mode"],
            data_source=r["data_source"],
            object_a=r["object_a"],
            object_b=r["object_b"],
            norad_id_a=r["norad_id_a"],
            norad_id_b=r["norad_id_b"],
            miss_distance_km=r["miss_distance_km"],
            relative_velocity_kmps=r["relative_velocity_kmps"],
            time_to_closest_approach_hours=r["time_to_closest_approach_hours"],
            closest_approach_iso=r["closest_approach_iso"],
            risk_score=r["risk_score"],
            urgency=r["urgency"],
            collision_probability=r["collision_probability"],
            uncertainty_status=r["uncertainty_status"],
            data_quality_status=r["data_quality_status"],
            tle_epoch_a_iso=r["tle_epoch_a_iso"],
            tle_epoch_b_iso=r["tle_epoch_b_iso"],
            tle_age_a_hours=r["tle_age_a_hours"],
            tle_age_b_hours=r["tle_age_b_hours"],
            probability=(
                ProbabilityAssessment.model_validate_json(r["probability_json"])
                if r["probability_json"]
                else None
            ),
            provenance=(
                EventProvenance.model_validate_json(r["provenance_json"])
                if r["provenance_json"]
                else None
            ),
        )
        for r in rows
    ]


def get_pair_evolution(
    norad_id_a: str,
    norad_id_b: str,
    db_path: Optional[Path] = None,
) -> PairEvolutionResponse:
    """Compare successive assessments and maneuver analyses for a satellite pair."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.*, r.generated_at_iso, r.mode, r.data_source
            FROM conjunction_events c
            JOIN screening_runs r ON c.run_id = r.run_id
            WHERE (c.norad_id_a = ? AND c.norad_id_b = ?)
               OR (c.norad_id_a = ? AND c.norad_id_b = ?)
            ORDER BY r.generated_at_iso ASC
            """,
            (norad_id_a, norad_id_b, norad_id_b, norad_id_a),
        ).fetchall()

        maneuver_rows = conn.execute(
            """
            SELECT response_json FROM maneuver_analyses
            WHERE (norad_id_a = ? AND norad_id_b = ?)
               OR (norad_id_a = ? AND norad_id_b = ?)
            ORDER BY analyzed_at_iso DESC
            """,
            (norad_id_a, norad_id_b, norad_id_b, norad_id_a),
        ).fetchall()

    assessments = [
        PairEvolutionPoint(
            run_id=r["run_id"],
            generated_at_iso=r["generated_at_iso"],
            mode=r["mode"],
            data_source=r["data_source"],
            miss_distance_km=r["miss_distance_km"],
            relative_velocity_kmps=r["relative_velocity_kmps"],
            closest_approach_iso=r["closest_approach_iso"],
            time_to_closest_approach_hours=r["time_to_closest_approach_hours"],
            risk_score=r["risk_score"],
            urgency=r["urgency"],
            collision_probability=r["collision_probability"],
            max_tle_age_hours=(
                max(
                    [v for v in (r["tle_age_a_hours"], r["tle_age_b_hours"]) if v is not None],
                    default=None,
                )
            ),
            data_quality_status=r["data_quality_status"],
        )
        for r in rows
    ]

    object_a = rows[-1]["object_a"] if rows else None
    object_b = rows[-1]["object_b"] if rows else None
    trend_status, miss_delta, risk_delta = classify_pair_trend(assessments)

    return PairEvolutionResponse(
        norad_id_a=norad_id_a,
        norad_id_b=norad_id_b,
        object_a=object_a,
        object_b=object_b,
        trend_status=trend_status,
        miss_distance_delta_km=miss_delta,
        risk_score_delta=risk_delta,
        assessments=assessments,
        maneuver_analyses=[
            ManeuverAnalysisResponse.model_validate_json(m["response_json"])
            for m in maneuver_rows
        ],
    )
