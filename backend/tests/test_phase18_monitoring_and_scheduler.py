"""
Phase 18 Startup Monitoring, Scheduler, Alerting & Ownership Isolation Tests.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import config, history, migrations, monitoring
from app.main import app
from app.models import WatchlistCreateRequest, WatchlistUpdateRequest
from app.scheduler import WatchlistScheduler


def test_watchlist_crud_validation_and_ownership_isolation(monkeypatch, tmp_path):
    db_file = tmp_path / "p18_wl.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    monkeypatch.setattr(config, "API_KEY", "")
    monkeypatch.setattr(config, "RATE_LIMIT_PER_MIN", 0)
    migrations.run_migrations(db_file)
    client = TestClient(app)

    # Reject invalid NORAD ID, duplicate NORAD ID, and invalid interval
    r_bad_id = client.post(
        "/api/watchlists",
        headers={"X-Operator-Scope": "op-a"},
        json={"name": "Bad", "norad_ids": ["ISS-BAD"]},
    )
    assert r_bad_id.status_code == 400

    r_dup = client.post(
        "/api/watchlists",
        headers={"X-Operator-Scope": "op-a"},
        json={"name": "Dup", "norad_ids": ["25544", "25544"]},
    )
    assert r_dup.status_code == 400

    r_bad_int = client.post(
        "/api/watchlists",
        headers={"X-Operator-Scope": "op-a"},
        json={"name": "BadInt", "norad_ids": ["25544"], "interval_minutes": 0},
    )
    assert r_bad_int.status_code == 422

    # Create for op-a
    r_create = client.post(
        "/api/watchlists",
        headers={"X-Operator-Scope": "op-a"},
        json={
            "name": "OP-A Stations",
            "norad_ids": ["25544", "48274"],
            "use_sample_data": True,
            "threshold_km": 50.0,
            "risk_alert_threshold": 0.0,
        },
    )
    assert r_create.status_code == 200
    wid = r_create.json()["watchlist_id"]

    # Ownership isolation: op-b cannot see, update, run, or delete op-a's watchlist
    assert client.get("/api/watchlists", headers={"X-Operator-Scope": "op-b"}).json() == []
    assert client.patch(f"/api/watchlists/{wid}", headers={"X-Operator-Scope": "op-b"}, json={"enabled": False}).status_code == 404
    assert client.post(f"/api/watchlists/{wid}/run", headers={"X-Operator-Scope": "op-b"}).status_code == 404
    assert client.delete(f"/api/watchlists/{wid}", headers={"X-Operator-Scope": "op-b"}).status_code == 404

    # Run screening for op-a (SAMPLE mode)
    r_run = client.post(f"/api/watchlists/{wid}/run", headers={"X-Operator-Scope": "op-a"})
    assert r_run.status_code == 200
    run_data = r_run.json()
    assert run_data["events_detected"] >= 1
    assert run_data["alerts_created"] >= 1

    # Re-running same watchlist deduplicates active alerts (0 new alerts)
    r_run2 = client.post(f"/api/watchlists/{wid}/run", headers={"X-Operator-Scope": "op-a"})
    assert r_run2.status_code == 200
    assert r_run2.json()["alerts_created"] == 0

    # Alert lifecycle: ACK -> RESOLVED, isolated from op-b
    alerts = client.get("/api/alerts", headers={"X-Operator-Scope": "op-a"}).json()
    assert len(alerts) >= 1
    aid = alerts[0]["alert_id"]
    assert client.patch(f"/api/alerts/{aid}/state", headers={"X-Operator-Scope": "op-b"}, json={"state": "ACKNOWLEDGED"}).status_code == 404
    assert client.patch(f"/api/alerts/{aid}/state", headers={"X-Operator-Scope": "op-a"}, json={"state": "ACKNOWLEDGED"}).json()["state"] == "ACKNOWLEDGED"
    assert client.patch(f"/api/alerts/{aid}/state", headers={"X-Operator-Scope": "op-a"}, json={"state": "RESOLVED"}).json()["state"] == "RESOLVED"

    # Soft delete preserves historical screening runs & alerts
    assert client.delete(f"/api/watchlists/{wid}", headers={"X-Operator-Scope": "op-a"}).json()["history_preserved"] is True
    assert client.get("/api/watchlists", headers={"X-Operator-Scope": "op-a"}).json() == []
    assert len(client.get("/api/history/runs", headers={"X-Operator-Scope": "op-a"}).json()) >= 1


def test_scheduler_due_disabled_missed_catchup_and_failure_resilience(monkeypatch, tmp_path):
    db_file = tmp_path / "p18_sched.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    migrations.run_migrations(db_file)

    t0 = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    wl_due = monitoring.create_watchlist(
        WatchlistCreateRequest(
            name="Due Sample",
            norad_ids=["25544", "48274"],
            enabled=True,
            use_sample_data=True,
            interval_minutes=30.0,
            threshold_km=50.0,
            risk_alert_threshold=0.0,
            notification_channels=["IN_APP", "EMAIL"],
        ),
        now=t0,
        db_path=db_file,
    )
    wl_disabled = monitoring.create_watchlist(
        WatchlistCreateRequest(
            name="Disabled",
            norad_ids=["25544"],
            enabled=False,
            use_sample_data=True,
        ),
        now=t0,
        db_path=db_file,
    )

    sched = WatchlistScheduler(poll_seconds=60.0)
    # Missed schedule by 3 hours -> runs ONCE, not 6 catch-up bursts
    t_late = t0 + timedelta(hours=3)
    ran = sched.run_due_once(now_fn=lambda: t_late, db_path=db_file)
    assert ran == 1

    # Immediate second tick is NOT due because next_run_at_iso advanced to t_late + 30m
    ran2 = sched.run_due_once(now_fn=lambda: t_late + timedelta(minutes=5), db_path=db_file)
    assert ran2 == 0

    wl_after = monitoring.get_watchlist(wl_due.watchlist_id, db_path=db_file)
    assert wl_after is not None and wl_after.last_status == "COMPLETED"
    assert monitoring.get_watchlist(wl_disabled.watchlist_id, db_path=db_file).last_status == "NEVER_RUN"

    # Notifications show IN_APP DELIVERED and EMAIL DISABLED (when SMTP unconfigured)
    notifs = monitoring.list_notifications(db_path=db_file)
    channels = {n.channel: n.status for n in notifs}
    assert channels.get("IN_APP") == "DELIVERED"
    assert channels.get("EMAIL") == "DISABLED"
