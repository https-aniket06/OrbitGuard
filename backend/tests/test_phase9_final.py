"""
Phase 9 Final Validation Tests:
- Stage 1: CelesTrak HTTP 429 rate-limit & timeout handling (no silent sample fallback)
- Stage 3: Spatial-temporal voxel hashing equivalence vs unfiltered O(n^2) on real active.tle (N=200)
- Stage 4: Grounded Aerospace AI Assistant (simple & technical modes, strict UNAVAILABLE grounding)
"""

from __future__ import annotations

import pytest
import requests
from fastapi.testclient import TestClient

from app import config, history, tle_fetcher
from app.conjunction import find_conjunctions
from app.main import app
from app.propagator import propagate_all


def test_celestrak_rate_limit_and_timeout_raise_without_sample_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)

    class RateLimitResp:
        status_code = 429
        text = "Rate limit exceeded"

    monkeypatch.setattr(requests, "get", lambda *a, **kw: RateLimitResp())
    with pytest.raises(tle_fetcher.TLEFetchError, match="429"):
        tle_fetcher.get_tles_with_provenance(group="stations", use_sample_data=False, force_refresh=True)

    def raise_timeout(*a, **kw):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(requests, "get", raise_timeout)
    with pytest.raises(tle_fetcher.TLEFetchError, match="timed out"):
        tle_fetcher.get_tles_with_provenance(group="stations", use_sample_data=False, force_refresh=True)


def test_spatial_voxel_hashing_matches_unfiltered_on_200_real_objects():
    from pathlib import Path
    cache_p = Path(__file__).resolve().parents[1] / "data" / "cache" / "active.tle"
    tle_p = cache_p if cache_p.exists() else Path(__file__).resolve().parent / "fixtures" / "active_sample_250.tle"
    recs = tle_fetcher._parse_tle_text(tle_p.read_text())[:200]
    start = tle_fetcher.parse_tle_epoch(recs[0].line1)
    assert start is not None
    prop = propagate_all(recs, start=start, window_hours=6.0, step_seconds=60.0)

    ref = find_conjunctions(prop, threshold_km=25.0, propagation_start=start, refine_tca=True, use_radial_prefilter=False)
    opt = find_conjunctions(prop, threshold_km=25.0, propagation_start=start, refine_tca=True, use_radial_prefilter=True, use_spatial_hash=True)

    assert len(opt) == len(ref)
    for a, b in zip(opt, ref):
        assert {a.norad_id_a, a.norad_id_b} == {b.norad_id_a, b.norad_id_b}
        assert a.miss_distance_km == pytest.approx(b.miss_distance_km, abs=1e-6)
        assert a.t_offset_seconds == pytest.approx(b.t_offset_seconds, abs=1e-4)


def test_grounded_aerospace_ai_assistant_never_fabricates_pc(monkeypatch, tmp_path):
    db_file = tmp_path / "ai_test.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    monkeypatch.delenv("ORBITGUARD_LLM_API_KEY", raising=False)
    history.init_db(db_file)
    client = TestClient(app)

    run = client.post(
        "/api/conjunctions/run",
        json={"group": "stations", "threshold_km": 50, "window_hours": 24, "step_seconds": 60, "use_sample_data": True},
    ).json()
    ev = run["events"][0]

    resp = client.post(
        "/api/assistant/explain",
        json={
            "question": "Explain this conjunction event and collision probability.",
            "mode": "simple",
            "event": ev,
            "provenance": run["provenance"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["used_external_llm"] is False
    assert "UNAVAILABLE" in data["answer"]
    assert ev["object_a"] in data["answer"]
    assert "ConjunctionEvent" in data["grounded_fields"]
