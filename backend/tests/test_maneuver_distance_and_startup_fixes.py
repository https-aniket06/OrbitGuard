"""
Regression tests:
- Maneuver before/after distances are measured the same way, between grid samples
- Monitoring functions work on a database that has not been migrated yet
- First background telemetry refresh runs even just after the computer boots
- The Docker image contains every bundled data file the app can open with
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from app import config, conjunction, maneuver, monitoring, scheduler, tle_fetcher
from app.models import ManeuverAnalysisRequest, ManeuverSimulationRequest
from app.propagator import propagate_all

START = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def crossing_events():
    """Fast crossing pairs from the bundled real snapshot, screened with exact SGP4."""
    records = tle_fetcher.load_snapshot()[: config.MAX_OBJECTS_PER_RUN]
    prop = propagate_all(records, start=START, window_hours=48.0, step_seconds=60.0)
    events = conjunction.find_conjunctions(prop, threshold_km=25.0, propagation_start=START)
    fast = [e for e in events if e.relative_velocity_kmps > 5.0 and e.t_offset_seconds > 6 * 3600]
    assert len(fast) >= 3
    return prop, fast


def _simulate(prop, ev, delta_v_mps, direction=(0.0, 1.0, 0.0)):
    return maneuver.simulate_maneuver_trajectory(
        ManeuverSimulationRequest(
            norad_id_a=ev.norad_id_a, norad_id_b=ev.norad_id_b, rtn_unit_vector=list(direction),
            delta_v_mps=delta_v_mps, lead_time_hours=5.0, window_hours=48.0,
        ),
        prop, propagation_start=START,
    )


def test_refined_distance_matches_exact_sgp4_screening(crossing_events):
    prop, events = crossing_events
    for ev in events:
        ca = maneuver._refined_closest_approach(prop[ev.norad_id_a], prop[ev.norad_id_b])
        assert ca.miss_distance_km == pytest.approx(ev.miss_distance_km, abs=0.01)
        assert ca.t_offset_seconds == pytest.approx(ev.t_offset_seconds, abs=0.1)


def test_negligible_burn_does_not_change_miss_distance(crossing_events):
    prop, events = crossing_events
    for ev in events[:3]:
        sim = _simulate(prop, ev, delta_v_mps=1e-6)
        assert sim.original_miss_distance_km == pytest.approx(ev.miss_distance_km, abs=0.01)
        assert sim.predicted_miss_distance_km == pytest.approx(sim.original_miss_distance_km, abs=0.01)
        assert sim.deterministic_outcome.startswith("DETERMINISTIC_SEPARATION_NEGLIGIBLE_CHANGE")


def test_burn_result_does_not_depend_on_time_step(crossing_events):
    prop, events = crossing_events
    ev = events[0]
    records = [prop[ev.norad_id_a].record, prop[ev.norad_id_b].record]
    fine = propagate_all(records, start=START, window_hours=48.0, step_seconds=5.0)
    for dv in (0.1, 0.5):
        coarse_sim, fine_sim = _simulate(prop, ev, dv), _simulate(fine, ev, dv)
        # Burn start is snapped to the grid, so allow a small difference.
        assert coarse_sim.predicted_miss_distance_km == pytest.approx(fine_sim.predicted_miss_distance_km, abs=0.25)


def test_analysis_baseline_matches_screened_event(crossing_events):
    prop, events = crossing_events
    ev = events[0]
    res = maneuver.analyze_avoidance_maneuvers(
        ManeuverAnalysisRequest(norad_id_a=ev.norad_id_a, norad_id_b=ev.norad_id_b, window_hours=48.0),
        prop, propagation_start=START, mode="SNAPSHOT", data_source="test",
    )
    assert res.baseline_miss_distance_km == pytest.approx(ev.miss_distance_km, abs=0.01)
    assert len(res.candidates) == 6


def test_monitoring_works_on_unmigrated_database(tmp_path):
    assert monitoring.list_watchlists(db_path=tmp_path / "new.db") == []


def test_first_telemetry_refresh_runs_right_after_boot():
    sched = scheduler.WatchlistScheduler()
    with patch("app.scheduler.time.monotonic", return_value=5.0), patch(
        "app.tle_fetcher.refresh_telemetry"
    ) as refresh:
        sched._maybe_refresh_telemetry()
        sched._maybe_refresh_telemetry()
    assert refresh.call_count == 1


def test_docker_image_includes_bundled_catalogs():
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    for data_file in (config.SAMPLE_TLE_FILE, config.SNAPSHOT_TLE_FILE):
        assert f"COPY data/{data_file.name} " in dockerfile
