"""
Final Research Hardening Tests:
- External LLM post-output numeric & safety verifier (mocked-provider interface tests;
  explicitly NOT live external LLM provider verification).
"""

from __future__ import annotations

import requests
from fastapi.testclient import TestClient

from app import config, history
from app.main import app


def _setup_event(monkeypatch, tmp_path):
    db_file = tmp_path / "llm_verify.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)
    client = TestClient(app)
    run = client.post(
        "/api/conjunctions/run",
        json={"group": "stations", "threshold_km": 50, "window_hours": 24, "step_seconds": 60, "use_sample_data": True},
    ).json()
    return client, run["events"][0], run["provenance"]


def test_external_llm_verifier_rejects_fabricated_pc_and_cert_claims(monkeypatch, tmp_path):
    client, ev, prov = _setup_event(monkeypatch, tmp_path)
    monkeypatch.setenv("ORBITGUARD_LLM_API_KEY", "mock-key")
    monkeypatch.setenv("ORBITGUARD_LLM_ENDPOINT", "https://mock.llm.local/v1/chat/completions")

    class FakeResp:
        def __init__(self, text: str):
            self._text = text

        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": self._text}}]}

    # 1. Fabricated Pc when covariance is unavailable -> rejected & falls back
    monkeypatch.setattr(requests, "post", lambda *a, **kw: FakeResp("Collision probability is 0.05 (5%) for this event."))
    r1 = client.post(
        "/api/assistant/explain",
        json={"question": "What is Pc?", "mode": "simple", "event": ev, "provenance": prov},
    ).json()
    assert r1["used_external_llm"] is False
    assert "UNAVAILABLE" in r1["answer"]
    assert any("failed numeric/safety verification" in d for d in r1["disclaimers"])

    # 2. Unsupported miss distance -> rejected & falls back
    monkeypatch.setattr(requests, "post", lambda *a, **kw: FakeResp("The measured miss distance is 0.1 km."))
    r2 = client.post(
        "/api/assistant/explain",
        json={"question": "What is miss distance?", "mode": "simple", "event": ev, "provenance": prov},
    ).json()
    assert r2["used_external_llm"] is False
    assert f"{ev['miss_distance_km']:.3f} km" in r2["answer"]

    # 3. Flight-ready / certified claim -> rejected & falls back
    monkeypatch.setattr(requests, "post", lambda *a, **kw: FakeResp("This system is flight-ready and operationally certified."))
    r3 = client.post(
        "/api/assistant/explain",
        json={"question": "Is this flight ready?", "mode": "simple", "event": ev, "provenance": prov},
    ).json()
    assert r3["used_external_llm"] is False

    # 4. Grounded external LLM output matching backend numbers -> accepted
    grounded_text = (
        f"Objects pass at {ev['miss_distance_km']:.3f} km and {ev['relative_velocity_kmps']:.3f} km/s. "
        "Collision probability (Pc) is UNAVAILABLE. OrbitGuard is not flight-ready."
    )
    monkeypatch.setattr(requests, "post", lambda *a, **kw: FakeResp(grounded_text))
    r4 = client.post(
        "/api/assistant/explain",
        json={"question": "Summarize", "mode": "simple", "event": ev, "provenance": prov},
    ).json()
    assert r4["used_external_llm"] is True
    assert r4["answer"] == grounded_text
