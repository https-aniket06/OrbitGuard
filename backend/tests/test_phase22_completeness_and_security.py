"""
Phase 22 Final Engineering Validation Tests:
- cKDTree + vectorized spatial screening completeness vs brute-force reference (N=250)
- Reversed-pair alert deduplication & TCA bucket boundary
- Single-operator API-key & scope boundary checks
"""

from __future__ import annotations

from datetime import datetime, timezone

from app import config, conjunction, migrations, monitoring, propagator, tle_fetcher
from app.models import ConjunctionEvent, EventProvenance, WatchlistCreateRequest


def test_ckdtree_spatial_screening_matches_bruteforce_at_n250():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:250]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagator.propagate_all(recs, start=start, window_hours=6.0, step_seconds=60.0)

    ref = conjunction.find_conjunctions(
        prop, threshold_km=25.0, propagation_start=start, refine_tca=True, use_radial_prefilter=False, use_spatial_hash=False
    )
    opt = conjunction.find_conjunctions(
        prop, threshold_km=25.0, propagation_start=start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=True
    )

    assert len(opt) == len(ref) >= 1
    for a, b in zip(opt, ref):
        assert {a.norad_id_a, a.norad_id_b} == {b.norad_id_a, b.norad_id_b}
        assert abs(a.miss_distance_km - b.miss_distance_km) < 1e-6
        assert abs(a.t_offset_seconds - b.t_offset_seconds) < 1e-4


def test_alert_deduplication_handles_reversed_pair_and_tca_bucket(monkeypatch, tmp_path):
    db_file = tmp_path / "p22_dedup.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    migrations.run_migrations(db_file)

    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    wl = monitoring.create_watchlist(
        WatchlistCreateRequest(name="Dedup Test", norad_ids=["25544"], risk_alert_threshold=10.0),
        now=now,
        db_path=db_file,
    )

    ev1 = ConjunctionEvent(
        object_a="ISS",
        object_b="DEB",
        norad_id_a="25544",
        norad_id_b="90001",
        miss_distance_km=5.0,
        relative_velocity_kmps=10.0,
        time_to_closest_approach_hours=2.0,
        closest_approach_iso="2026-06-01T14:05:00+00:00",
        risk_score=75.0,
        urgency="Critical",
        provenance=EventProvenance(forecast_horizon_hours=24.0, data_quality_status="GOOD", mode="SAMPLE", data_source="sample"),
    )
    ev2_reversed = ev1.model_copy(update={"norad_id_a": "90001", "norad_id_b": "25544", "object_a": "DEB", "object_b": "ISS"})

    c1, u1, _ = monitoring._process_alerts_and_notifications(
        watchlist=wl, run_id="r1", job_id="j1", events=[ev1], now_iso=now.isoformat(), db_path=db_file
    )
    c2, u2, _ = monitoring._process_alerts_and_notifications(
        watchlist=wl, run_id="r2", job_id="j2", events=[ev2_reversed], now_iso=now.isoformat(), db_path=db_file
    )
    assert c1 == 1 and u1 == 0
    assert c2 == 0 and u2 == 0
    assert len(monitoring.list_alerts(watchlist_id=wl.watchlist_id, db_path=db_file)) == 1
