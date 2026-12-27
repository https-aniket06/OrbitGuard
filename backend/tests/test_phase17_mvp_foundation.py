"""
Phase 17 Startup MVP Foundation Tests:
- P0-1: Runtime config validation (CORS wildcard rejection, production API-key requirement)
- P0-4: Durable SQLite job state & restart recovery (INTERRUPTED vs COMPLETED)
- P0-5: Structured request ID & safe unhandled error handling
- P0-6: API-key authentication, rate limiting, and CDM size limit
- P0-7: Versioned SQLite migrations (empty init, idempotency, upgrade preserving data)
"""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import config, history, jobs_store, migrations
from app.main import app
from app.models import ScreeningJobStatus
from app.security import rate_limiter


def test_runtime_config_validation_rejects_wildcard_and_weak_prod_key(monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_ORIGINS", ["*"])
    with pytest.raises(ValueError, match="Wildcard"):
        config.validate_runtime_config()

    monkeypatch.setattr(config, "FRONTEND_ORIGINS", ["http://localhost:5173"])
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    monkeypatch.setattr(config, "API_KEY", "short")
    with pytest.raises(ValueError, match="ORBITGUARD_API_KEY"):
        config.validate_runtime_config()

    monkeypatch.setattr(config, "API_KEY", "a-very-strong-mvp-api-key-123456")
    config.validate_runtime_config()


def test_api_key_authentication_and_public_health(monkeypatch, tmp_path):
    db_file = tmp_path / "auth_test.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    monkeypatch.setattr(config, "API_KEY", "test-secret-key-9876543210")
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MIN", 0)
    migrations.run_migrations(db_file)
    client = TestClient(app)

    # /api/health remains public
    h = client.get("/api/health")
    assert h.status_code == 200
    assert "X-Request-ID" in h.headers

    # Protected endpoint rejects missing/wrong key
    r_unauth = client.get("/api/history/runs")
    assert r_unauth.status_code == 401
    r_bad = client.get("/api/history/runs", headers={"X-API-Key": "wrong"})
    assert r_bad.status_code == 401

    # Valid X-API-Key and Bearer token succeed
    r_ok1 = client.get("/api/history/runs", headers={"X-API-Key": "test-secret-key-9876543210"})
    assert r_ok1.status_code == 200
    r_ok2 = client.get(
        "/api/history/runs",
        headers={"Authorization": "Bearer test-secret-key-9876543210"},
    )
    assert r_ok2.status_code == 200


def test_rate_limiter_and_cdm_size_limit(monkeypatch, tmp_path):
    db_file = tmp_path / "rl_test.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(config, "ENVIRONMENT", "development")
    migrations.run_migrations(db_file)
    rate_limiter.reset()
    client = TestClient(app)

    # CDM payload exceeding MAX_CDM_BYTES rejected with 422
    oversized = "X" * (config.MAX_CDM_BYTES + 10)
    r_big = client.post("/api/cdm/evaluate", json={"cdm_content": oversized})
    assert r_big.status_code == 422

    # Rate limiter triggers 429 when limit exceeded
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MIN", 3)
    rate_limiter.reset()
    for _ in range(3):
        assert client.get("/api/history/runs").status_code == 200
    assert client.get("/api/history/runs").status_code == 429
    rate_limiter.reset()


def test_durable_job_persistence_and_restart_recovery(monkeypatch, tmp_path):
    db_file = tmp_path / "jobs_recover.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    migrations.run_migrations(db_file)

    jobs_store.save_job(ScreeningJobStatus(job_id="j-run", status="RUNNING", stage="PROPAGATING_SGP4"), db_file)
    jobs_store.save_job(ScreeningJobStatus(job_id="j-done", status="COMPLETED", stage="COMPLETE", progress_percent=100.0), db_file)

    recovered = jobs_store.recover_interrupted_jobs(db_file)
    assert recovered == 1

    j_run = jobs_store.get_job("j-run", db_file)
    j_done = jobs_store.get_job("j-done", db_file)
    assert j_run is not None and j_run.status == "INTERRUPTED"
    assert j_done is not None and j_done.status == "COMPLETED"


def test_sqlite_migrations_idempotent_and_preserve_legacy_data(tmp_path):
    db_file = tmp_path / "legacy.db"
    # Simulate pre-migration v0 database with existing screening_runs row
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE screening_runs (
                run_id TEXT PRIMARY KEY, generated_at_iso TEXT NOT NULL, group_name TEXT NOT NULL,
                mode TEXT NOT NULL, data_source TEXT NOT NULL, objects_tracked INTEGER NOT NULL,
                window_hours REAL NOT NULL, threshold_km REAL NOT NULL, step_seconds REAL NOT NULL,
                event_count INTEGER NOT NULL, critical_count INTEGER NOT NULL,
                stale_objects_count INTEGER NOT NULL, provenance_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO screening_runs VALUES ('r1','2026-01-01T00:00:00Z','stations','SAMPLE','sample',3,24,50,60,1,0,0,'{}')"
        )

    applied = migrations.run_migrations(db_file)
    assert applied == [1, 2, 3, 4]
    assert migrations.get_schema_version(db_file) == 4
    assert migrations.run_migrations(db_file) == []

    # Legacy row preserved
    runs = history.list_runs(db_path=db_file)
    assert len(runs) == 1 and runs[0].run_id == "r1"


def test_failed_migration_rolls_back_atomically(monkeypatch, tmp_path):
    db_file = tmp_path / "atomic_fail.db"
    broken = list(migrations._MIGRATIONS) + [(99, "broken_mig", "CREATE TABLE tmp_ok (id INT); INVALID SQL SYNTAX HERE;")]
    monkeypatch.setattr(migrations, "_MIGRATIONS", broken)
    with pytest.raises(sqlite3.OperationalError):
        migrations.run_migrations(db_file)
    assert migrations.get_schema_version(db_file) == 0
    with sqlite3.connect(str(db_file)) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "tmp_ok" not in tables
    conn.close()
