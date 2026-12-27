"""
Lightweight, idempotent versioned SQLite migration runner for OrbitGuard.

Tracks applied schema versions in `schema_migrations` and preserves existing
data across upgrades.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import config

_MIGRATIONS: List[Tuple[int, str, str]] = [
    (
        1,
        "initial_history_and_dimensions_schema",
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

        CREATE TABLE IF NOT EXISTS spacecraft_dimensions (
            norad_id TEXT PRIMARY KEY,
            radius_m REAL NOT NULL,
            source TEXT NOT NULL,
            retrieved_at_iso TEXT NOT NULL,
            is_verified INTEGER NOT NULL DEFAULT 1,
            notes TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_events_norad_pair
            ON conjunction_events(norad_id_a, norad_id_b);
        CREATE INDEX IF NOT EXISTS idx_events_run
            ON conjunction_events(run_id);
        CREATE INDEX IF NOT EXISTS idx_tles_run
            ON tle_snapshots(run_id);
        """,
    ),
    (
        2,
        "durable_screening_jobs_table",
        """
        CREATE TABLE IF NOT EXISTS screening_jobs (
            job_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            stage TEXT NOT NULL,
            completed_items INTEGER,
            total_items INTEGER,
            progress_percent REAL,
            error TEXT,
            result_json TEXT,
            created_at_iso TEXT NOT NULL,
            updated_at_iso TEXT NOT NULL,
            finished_at_iso TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_jobs_status
            ON screening_jobs(status);
        """,
    ),
]


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or config.HISTORY_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def run_migrations(db_path: Optional[Path] = None) -> List[int]:
    """Apply all pending SQLite schema migrations idempotently; return applied versions."""
    applied_now: List[int] = []
    with closing(_connect(db_path)) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at_iso TEXT NOT NULL
                );
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            existing = {int(r["version"]) for r in rows}

            for version, name, sql in _MIGRATIONS:
                if version in existing:
                    continue
                for stmt in (s.strip() for s in sql.split(";") if s.strip()):
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at_iso) VALUES (?, ?, ?)",
                    (version, name, datetime.now(timezone.utc).isoformat()),
                )
                applied_now.append(version)
    return applied_now


def get_schema_version(db_path: Optional[Path] = None) -> int:
    with closing(_connect(db_path)) as conn:
        exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if not exists:
            return 0
        row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
        return int(row["v"]) if row else 0
