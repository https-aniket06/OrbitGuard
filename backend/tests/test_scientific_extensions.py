"""
Validation tests for OrbitGuard's scientific extensions:
- TLE epoch parsing & age calculation
- Live vs Sample strict mode isolation (no silent fallback to sample data)
- Covariance validation & 2D B-plane collision probability (Pc)
- Missing / stale data behavior
- Maneuver analysis, modified trajectory propagation & secondary screening
- SQLite historical persistence, retrieval, search, and pair evolution
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from app import config, history, tle_fetcher
from app.main import app
from app.maneuver import analyze_avoidance_maneuvers, propagate_post_maneuver, rtn_to_teme_matrix
from app.models import (
    ConjunctionEvent,
    ConjunctionResponse,
    CovarianceInput,
    DataProvenance,
    EventProvenance,
    ManeuverAnalysisRequest,
    TLERecord,
)
from app.probability import assess_conjunction_probability, compute_b_plane_pc, validate_covariance_matrix
from app.propagator import propagate_all


# ---------------------------------------------------------------------------
# 1. TLE Epoch & Age Calculations
# ---------------------------------------------------------------------------


def test_parse_tle_epoch_and_age():
    # Line 1 from sample_tles.txt: epoch 20233.54791667 -> 2020 day 233.54791667
    line1 = "1 25544U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996"
    epoch = tle_fetcher.parse_tle_epoch(line1)
    assert epoch is not None
    assert epoch.year == 2020
    ref = epoch + timedelta(hours=36.5)
    assert tle_fetcher.tle_age_hours(epoch, ref) == pytest.approx(36.5, abs=1e-2)


def test_parse_tle_epoch_handles_malformed_input():
    assert tle_fetcher.parse_tle_epoch("1 dummy") is None
    assert tle_fetcher.tle_age_hours(None, datetime.now(timezone.utc)) is None


# ---------------------------------------------------------------------------
# 2. Live vs Sample Strict Isolation
# ---------------------------------------------------------------------------


def test_live_mode_never_falls_back_to_sample_on_network_error(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)

    def fail_get(*args, **kwargs):
        raise requests.ConnectionError("Simulated network outage")

    monkeypatch.setattr(requests, "get", fail_get)

    with pytest.raises(tle_fetcher.TLEFetchError):
        tle_fetcher.get_tles_with_provenance(
            group="stations", use_sample_data=False, force_refresh=True
        )


def test_sample_mode_is_explicitly_labeled():
    records, prov = tle_fetcher.get_tles_with_provenance(
        group="stations", use_sample_data=True
    )
    assert len(records) >= 3
    assert prov.mode == "SAMPLE"
    assert prov.data_source == "sample_file"


# ---------------------------------------------------------------------------
# 3. Covariance Validation & 2D B-plane Collision Probability
# ---------------------------------------------------------------------------


def test_covariance_validation_rejects_bad_matrices():
    # Wrong shape
    ok, _, err = validate_covariance_matrix([[1.0, 0.0], [0.0, 1.0]])
    assert not ok and "3x3" in err

    # Asymmetric
    ok, _, err = validate_covariance_matrix([[1, 2, 0], [0, 1, 0], [0, 0, 1]])
    assert not ok and "symmetric" in err.lower()

    # Non-positive-definite
    ok, _, err = validate_covariance_matrix([[1, 0, 0], [0, -0.1, 0], [0, 0, 1]])
    assert not ok and "positive-definite" in err.lower()

    # NaN
    ok, _, err = validate_covariance_matrix([[float("nan"), 0, 0], [0, 1, 0], [0, 0, 1]])
    assert not ok


def test_b_plane_pc_matches_analytical_isotropic_center():
    # Head-on encounter at exact zero miss distance with isotropic 2D sigma = 1.0 km
    # Analytical Pc = 1 - exp(-R^2 / (2 * sigma^2))
    sigma_km = 1.0
    hbr_km = 0.05  # 50 m
    cov_comb = (sigma_km ** 2) * np.eye(3)
    pc, b_miss, err = compute_b_plane_pc(
        r_rel_km=np.array([0.0, 0.0, 0.0]),
        v_rel_kmps=np.array([10.0, 0.0, 0.0]),
        cov_combined_km2=cov_comb,
        hard_body_radius_km=hbr_km,
    )
    assert err is None
    assert b_miss == pytest.approx(0.0, abs=1e-9)
    expected = 1.0 - np.exp(-(hbr_km ** 2) / (2.0 * sigma_km ** 2))
    assert pc == pytest.approx(expected, rel=1e-4)


def test_probability_unavailable_when_no_covariance_and_no_opt_in():
    result = assess_conjunction_probability(
        r_a_km=np.array([7000.0, 0.0, 0.0]),
        v_a_kmps=np.array([0.0, 7.5, 0.0]),
        r_b_km=np.array([7001.0, 0.0, 0.0]),
        v_b_kmps=np.array([0.0, -7.5, 0.0]),
    )
    assert result.collision_probability is None
    assert result.covariance_available is False
    assert result.uncertainty_status == "UNAVAILABLE_COVARIANCE"
    assert result.assumed_sigma_km is None


def test_probability_computes_with_valid_covariances():
    cov = CovarianceInput(
        matrix_km2=[[0.5, 0.0, 0.0], [0.0, 0.5, 0.0], [0.0, 0.0, 0.5]],
        source="TEST_CDM",
    )
    result = assess_conjunction_probability(
        r_a_km=np.array([7000.0, 0.0, 0.0]),
        v_a_kmps=np.array([0.0, 7.5, 0.0]),
        r_b_km=np.array([7000.2, 0.0, 0.0]),
        v_b_kmps=np.array([0.0, -7.5, 0.0]),
        covariance_a=cov,
        covariance_b=cov,
        hard_body_radius_m=20.0,
    )
    assert result.collision_probability is not None
    assert 0.0 < result.collision_probability < 1.0
    assert result.uncertainty_status == "VALIDATED_COVARIANCE"
    assert result.covariance_available is True


# ---------------------------------------------------------------------------
# 4. Maneuver Analysis, Modified Trajectory & Secondary Conjunctions
# ---------------------------------------------------------------------------


def test_maneuver_propagation_and_secondary_screening():
    records = tle_fetcher.load_sample()
    epoch = tle_fetcher.parse_tle_epoch(records[0].line1)
    assert epoch is not None
    propagated = propagate_all(records, start=epoch, window_hours=24.0, step_seconds=60.0)
    assert len(propagated) >= 2

    ids = list(propagated.keys())
    # Verify zero-burn Encke propagation is identical to SGP4 baseline
    base = propagated[ids[0]]
    zero_burn = propagate_post_maneuver(base, burn_idx=10, delta_v_teme_kmps=np.zeros(3))
    np.testing.assert_allclose(zero_burn.positions_km, base.positions_km, atol=1e-9)

    # Verify RTN frame is orthonormal
    rot = rtn_to_teme_matrix(base.positions_km[10], base.velocities_kmps[10])
    np.testing.assert_allclose(rot.T @ rot, np.eye(3), atol=1e-9)

    # Construct a realistic crossing-orbit conjunction using ISS (25544) and a
    # retrograde/inclined crossing TLE at the same epoch, plus a third object
    # to exercise secondary conjunction screening.
    iss_rec = records[0]
    crossing_rec = TLERecord(
        name="CROSSING-DEBRIS",
        norad_id="99001",
        line1="1 99001U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9998",
        line2="2 99001  98.2000 180.0000 0001428  93.5566  38.9430 15.49386052241634",
    )
    prop_cross = propagate_all([iss_rec, crossing_rec, records[2]], start=epoch, window_hours=24.0, step_seconds=60.0)

    # Force a close encounter at t=12h by shifting crossing_rec's positions to intersect ISS at idx=720
    iss_obj = prop_cross[iss_rec.norad_id]
    cross_obj = prop_cross[crossing_rec.norad_id]
    tca_idx = 720
    offset_at_tca = iss_obj.positions_km[tca_idx] - cross_obj.positions_km[tca_idx] + np.array([0.5, 0.0, 0.0])
    cross_shifted = type(cross_obj)(
        record=cross_obj.record,
        t_offsets=cross_obj.t_offsets,
        positions_km=cross_obj.positions_km + offset_at_tca,
        velocities_kmps=cross_obj.velocities_kmps,
    )
    prop_cross[crossing_rec.norad_id] = cross_shifted

    req = ManeuverAnalysisRequest(
        norad_id_a=iss_rec.norad_id,
        norad_id_b=crossing_rec.norad_id,
        maneuver_object="A",
        use_sample_data=True,
        window_hours=24.0,
        step_seconds=60.0,
        threshold_km=25.0,
    )
    analysis = analyze_avoidance_maneuvers(
        req=req,
        propagated=prop_cross,
        propagation_start=epoch,
        mode="SAMPLE",
        data_source="sample_file",
    )
    assert len(analysis.candidates) == 6
    # The 0.5 km offset is at the 12 h grid sample. The true minimum falls between
    # samples: remove the along-velocity part of the offset (straight-line encounter).
    v_rel = iss_obj.velocities_kmps[tca_idx] - cross_shifted.velocities_kmps[tca_idx]
    v_hat = v_rel / np.linalg.norm(v_rel)
    offset = np.array([-0.5, 0.0, 0.0])
    expected_miss = float(np.linalg.norm(offset - (offset @ v_hat) * v_hat))
    assert analysis.baseline_miss_distance_km == pytest.approx(expected_miss, abs=0.01)
    assert any(c.predicted_miss_distance_km > c.original_miss_distance_km + 1.0 for c in analysis.candidates)
    for c in analysis.candidates:
        assert c.feasibility_status != "FLIGHT_READY"
        assert c.delta_v_mps > 0


# ---------------------------------------------------------------------------
# 5. Historical Persistence & Retrieval (SQLite) + API Integration
# ---------------------------------------------------------------------------


def test_historical_persistence_and_api_end_to_end(monkeypatch, tmp_path):
    db_file = tmp_path / "test_history.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)

    client = TestClient(app)

    # Run pipeline twice in SAMPLE mode
    r1 = client.post(
        "/api/conjunctions/run",
        json={
            "group": "stations",
            "threshold_km": 50,
            "window_hours": 24,
            "step_seconds": 60,
            "use_sample_data": True,
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["run_id"]
    assert d1["provenance"]["mode"] == "SAMPLE"
    assert d1["provenance"]["stale_objects_count"] > 0  # sample_tles.txt is from 2020
    assert d1["provenance"]["covariance_available"] is False

    r2 = client.post(
        "/api/conjunctions/run",
        json={
            "group": "stations",
            "threshold_km": 60,
            "window_hours": 24,
            "step_seconds": 60,
            "use_sample_data": True,
        },
    )
    assert r2.status_code == 200
    d2 = r2.json()

    # List runs
    runs_resp = client.get("/api/history/runs")
    assert runs_resp.status_code == 200
    runs = runs_resp.json()
    assert len(runs) == 2
    assert {runs[0]["run_id"], runs[1]["run_id"]} == {d1["run_id"], d2["run_id"]}

    # Get run detail
    detail_resp = client.get(f"/api/history/runs/{d1['run_id']}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["tle_count"] >= 3
    assert detail["summary"]["mode"] == "SAMPLE"

    # Search conjunctions by NORAD ID if any events were flagged
    if d1["events"]:
        ev = d1["events"][0]
        assert ev["probability"]["collision_probability"] is None
        assert ev["probability"]["uncertainty_status"] == "UNAVAILABLE_COVARIANCE"
        assert ev["provenance"]["is_stale_tle"] is True
        assert ev["provenance"]["data_quality_status"] == "SAMPLE_DATA"

        search_resp = client.get(f"/api/history/conjunctions?norad_id={ev['norad_id_a']}")
        assert search_resp.status_code == 200
        assert len(search_resp.json()) >= 1

        # Analyze maneuvers for this historical run and verify persistence
        man_resp = client.post(
            "/api/maneuvers/analyze",
            json={
                "run_id": d1["run_id"],
                "norad_id_a": ev["norad_id_a"],
                "norad_id_b": ev["norad_id_b"],
                "window_hours": 24,
                "step_seconds": 60,
                "threshold_km": 50,
            },
        )
        assert man_resp.status_code == 200
        man_data = man_resp.json()
        assert len(man_data["candidates"]) > 0

        # Compare successive assessments for the pair
        cmp_resp = client.get(
            f"/api/history/compare?norad_id_a={ev['norad_id_a']}&norad_id_b={ev['norad_id_b']}"
        )
        assert cmp_resp.status_code == 200
        cmp_data = cmp_resp.json()
        assert len(cmp_data["assessments"]) >= 1
        assert cmp_data["trend_status"] in ("NEWLY_DETECTED", "RECURRING_STABLE", "IMPROVING", "WORSENING")
        assert len(cmp_data["maneuver_analyses"]) == 1


def test_combined_hard_body_radius_conventions():
    from app.probability import resolve_combined_hard_body_radius

    # Sum of radii
    hbr, src, assumed, conv = resolve_combined_hard_body_radius(radius_a_m=12.0, radius_b_m=3.0, hbr_convention="SUM_OF_RADII")
    assert hbr == pytest.approx(15.0)
    assert assumed is False
    assert "SUM_OF_RADII" in conv

    # RSS
    hbr_rss, _, assumed_rss, conv_rss = resolve_combined_hard_body_radius(radius_a_m=3.0, radius_b_m=4.0, hbr_convention="RSS")
    assert hbr_rss == pytest.approx(5.0)
    assert assumed_rss is False
    assert "RSS" in conv_rss

    # Explicit opt-in assumed HBR
    hbr_ass, src_ass, is_ass, _ = resolve_combined_hard_body_radius(allow_assumed_hbr=True)
    assert hbr_ass == pytest.approx(config.DEFAULT_HARD_BODY_RADIUS_M)
    assert is_ass is True
    assert "ASSUMED" in src_ass

    # Unavailable by default
    hbr_none, src_none, is_ass_none, _ = resolve_combined_hard_body_radius()
    assert hbr_none is None
    assert is_ass_none is False
    assert "UNAVAILABLE" in src_none


def test_trend_classification_and_deduplication(monkeypatch, tmp_path):
    from app.models import PairEvolutionPoint

    db_file = tmp_path / "trend_dedup.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)

    pts = [
        PairEvolutionPoint(
            run_id="r1", generated_at_iso="2026-01-01T00:00:00+00:00",
            mode="LIVE", data_source="celestrak_live",
            miss_distance_km=10.0, relative_velocity_kmps=12.0,
            closest_approach_iso="2026-01-02T00:00:00+00:00",
            time_to_closest_approach_hours=24.0, risk_score=50.0, urgency="Moderate",
        ),
        PairEvolutionPoint(
            run_id="r2", generated_at_iso="2026-01-01T06:00:00+00:00",
            mode="LIVE", data_source="celestrak_live",
            miss_distance_km=4.0, relative_velocity_kmps=12.0,
            closest_approach_iso="2026-01-02T00:00:00+00:00",
            time_to_closest_approach_hours=18.0, risk_score=75.0, urgency="High",
        ),
    ]
    trend, miss_delta, risk_delta = history.classify_pair_trend(pts)
    assert trend == "WORSENING"
    assert miss_delta == pytest.approx(-6.0)
    assert risk_delta == pytest.approx(25.0)

    # Deduplication check via TestClient
    client = TestClient(app)
    payload = {
        "group": "stations", "threshold_km": 50,
        "window_hours": 24, "step_seconds": 60, "use_sample_data": True,
    }
    resp1 = client.post("/api/conjunctions/run", json=payload).json()
    resp2 = client.post("/api/conjunctions/run", json=payload).json()
    assert resp1["run_id"] == resp2["run_id"]
    assert len(history.list_runs(db_path=db_file)) == 1
