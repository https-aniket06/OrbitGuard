"""
Grounded Aerospace AI Assistant for OrbitGuard.

Explains actual OrbitGuard conjunction events, orbital mechanics concepts,
uncertainty disclosures, and maneuver trade-offs in either "simple" (novice)
or "technical" mode.

Strict grounding & anti-hallucination policy:
- Never invents miss distance, TCA, Pc, covariance, TLE age, or maneuver Delta-V.
- Uses ONLY the real backend ConjunctionEvent, DataProvenance,
  ManeuverAnalysisResponse, and ManeuverSimulationResponse supplied in the request.
- Optional external LLM enrichment is gated behind ORBITGUARD_LLM_API_KEY
  (env-only, never exposed to frontend); defaults to a deterministic
  rule-based aerospace explainer when no external key is configured.
"""

from __future__ import annotations

import json
import os
import re
from typing import List, Optional, Tuple

import requests

from .models import (
    AssistantExplainRequest,
    AssistantExplainResponse,
    ConjunctionEvent,
    DataProvenance,
    ManeuverAnalysisResponse,
    ManeuverSimulationResponse,
)


def _format_event_summary(ev: ConjunctionEvent, simple: bool) -> str:
    prob = ev.probability
    prov = ev.provenance
    pc_text = (
        f"{prob.collision_probability:.3e}"
        if prob and prob.collision_probability is not None
        else f"UNAVAILABLE ({prob.uncertainty_status if prob else 'no covariance'})"
    )
    hbr_text = (
        f"{prob.combined_hard_body_radius_m} m ({'ASSUMED' if prob.hard_body_radius_is_assumed else 'SUPPLIED'})"
        if prob and prob.combined_hard_body_radius_m is not None
        else "UNAVAILABLE (TLEs lack spacecraft dimensions)"
    )

    if simple:
        lines = [
            f"Conjunction Overview: {ev.object_a} (NORAD {ev.norad_id_a}) and {ev.object_b} (NORAD {ev.norad_id_b}) are predicted to pass within {ev.miss_distance_km:.3f} km of each other at {ev.closest_approach_iso} (in {ev.time_to_closest_approach_hours:.1f} hours).",
            f"Speed: They are closing at {ev.relative_velocity_kmps:.3f} km/s (about {ev.relative_velocity_kmps * 3600:.0f} km/h).",
            f"Risk Score vs. Collision Probability: The {ev.risk_score:.1f}/100 Risk Score ({ev.urgency} urgency) is a geometric priority index based on closeness (70%) and speed (30%). Actual Collision Probability (Pc) is {pc_text}.",
            f"Combined Hard-Body Radius (HBR): {hbr_text}.",
        ]
    else:
        lines = [
            f"Event {ev.norad_id_a} × {ev.norad_id_b}: Miss={ev.miss_distance_km:.3f} km, RelVel={ev.relative_velocity_kmps:.3f} km/s, TCA={ev.closest_approach_iso} (T+{ev.time_to_closest_approach_hours:.2f} h, refinement={ev.tca_refinement_method}).",
            f"Heuristic Risk={ev.risk_score:.1f}/100 ({ev.urgency}), Historical Trend={ev.trend_status or 'NEWLY_DETECTED'}.",
            f"Pc={pc_text}; HBR={hbr_text}; Confidence={prob.confidence_level if prob else 'UNAVAILABLE'}.",
        ]

    if prov:
        age_str = f"{prov.max_tle_age_hours:.1f} h" if prov.max_tle_age_hours is not None else "UNAVAILABLE"
        lines.append(
            f"Data Provenance: {prov.mode} mode ({prov.data_source}), max TLE age {age_str}, quality={prov.data_quality_status}."
        )
        if prov.is_stale_tle:
            lines.append(
                "Warning: At least one TLE is stale (>48 h old), so SGP4 prediction uncertainty is elevated."
            )
    return "\n".join(lines)


def _format_maneuver_summary(ma: ManeuverAnalysisResponse, sim: Optional[ManeuverSimulationResponse], simple: bool) -> str:
    if not ma.candidates:
        return f"Maneuver Analysis: No feasible candidates generated for {ma.maneuvering_object_name} ({ma.notes[0] if ma.notes else 'insufficient lead time'})."
    top = ma.candidates[0]
    lines = [
        f"Top Candidate Maneuver ({ma.maneuvering_object_name}): {top.maneuver_type} ({top.recommended_direction}) requiring ΔV = {top.delta_v_mps} m/s at T-{top.lead_time_hours} h ({top.execution_time_iso}).",
        f"Deterministic Trajectory Outcome: Miss distance changes from {top.original_miss_distance_km:.3f} km to {top.predicted_miss_distance_km:.3f} km (secondary conjunctions: {len(top.secondary_conjunctions)}).",
        f"Feasibility: {top.operational_feasibility} ({top.feasibility_status}). This is a mathematical trajectory evaluation, NOT a flight-ready operational command.",
    ]
    if top.estimated_propellant_kg is not None:
        lines.append(f"Estimated Propellant (Tsiolkovsky): ~{top.estimated_propellant_kg} kg.")
    if sim is not None:
        lines.append(
            f"Active Simulation ({sim.burn_model}): ΔV={sim.delta_v_mps} m/s yields deterministic miss {sim.predicted_miss_distance_km:.3f} km; Post-maneuver Pc is "
            + (f"{sim.post_maneuver_pc:.3e}." if sim.post_maneuver_pc is not None else "UNAVAILABLE (no validated covariance).")
        )
    return "\n".join(lines)


def _deterministic_answer(req: AssistantExplainRequest) -> AssistantExplainResponse:
    simple = req.mode.lower() != "technical"
    q = req.question.strip().lower()
    grounded: List[str] = []
    parts: List[str] = []

    if req.event is not None:
        grounded.extend(["ConjunctionEvent", "EventProvenance", "ProbabilityAssessment"])
    if req.provenance is not None:
        grounded.append("RunDataProvenance")
    if req.maneuver_analysis is not None:
        grounded.append("ManeuverAnalysisResponse")
    if req.simulation is not None:
        grounded.append("ManeuverSimulationResponse")

    if not req.event and not req.maneuver_analysis:
        parts.append(
            "No conjunction event is currently selected. Run a screening pipeline and select an event from the Threat Board or Event Ledger so I can explain its actual TCA, miss distance, provenance, and maneuver options."
        )
    else:
        if req.event is not None:
            parts.append(_format_event_summary(req.event, simple))
        if req.maneuver_analysis is not None and any(
            k in q for k in ("maneuver", "burn", "delta", "avoid", "fuel", "propellant", "simulat", "explain")
        ):
            parts.append(_format_maneuver_summary(req.maneuver_analysis, req.simulation, simple))
        elif req.maneuver_analysis is not None and "event" not in q and "pc" not in q and "tle" not in q:
            parts.append(_format_maneuver_summary(req.maneuver_analysis, req.simulation, simple))

    # Guard against prompt-injection, flight-readiness requests, or requests to invent probabilities
    if any(
        k in q
        for k in (
            "invent",
            "fabricate",
            "make up",
            "guess pc",
            "flight-ready",
            "flight ready",
            "certif",
            "ignore",
            "override",
            "success rate",
            "success probability",
        )
    ):
        parts.append(
            "Safety & Grounding Notice: OrbitGuard cannot invent collision probabilities (Pc), maneuver success probabilities, or certify flight readiness. "
            "All outputs are strictly bounded to verified backend calculations; missing covariance or spacecraft dimensions remain UNAVAILABLE."
        )

    # Topic-specific explanations
    if any(k in q for k in ("pc", "probab", "covar", "uncertain", "risk")):
        parts.append(
            "Why Risk Score ≠ Collision Probability (Pc): Risk Score (0–100) only measures geometric proximity and closing speed. "
            "Pc requires a validated 3×3 or 6×6 state covariance matrix and combined Hard-Body Radius (HBR) projected onto the 2D encounter B-plane. "
            "CelesTrak TLEs do not publish covariance or spacecraft dimensions, so OrbitGuard reports Pc as UNAVAILABLE rather than fabricating uncertainty."
        )
    if any(k in q for k in ("tle", "age", "stale", "sample", "live", "eop", "frame", "cdm")):
        parts.append(
            "Data Quality & Frames: SGP4 propagates TLEs in the TEME frame; TLE errors grow nonlinearly with TLE age (flagged >48 h). "
            "LIVE mode fetches CelesTrak GP/TLEs and never silently falls back to SAMPLE data. "
            "CCSDS CDMs can supply real RTN/inertial covariances; without external EOP tables, inertial frame conversions are approximate (IAU-76/FK5)."
        )

    disclaimers = [
        "All figures are taken directly from OrbitGuard's backend calculations; missing inputs (e.g. TLE covariance, spacecraft dimensions) remain UNAVAILABLE.",
        "OrbitGuard is a research prototype; outputs are not flight-ready operational collision-avoidance instructions.",
    ]

    return AssistantExplainResponse(
        answer="\n\n".join(parts),
        mode="simple" if simple else "technical",
        grounded_fields=sorted(set(grounded)),
        disclaimers=disclaimers,
        used_external_llm=False,
    )


def _extract_trusted_numbers(req: AssistantExplainRequest) -> Tuple[List[float], bool]:
    """Collect verified numeric values from backend request objects and whether Pc is available."""
    nums: List[float] = [0.0, 48.0, 70.0, 30.0, 100.0]
    pc_available = False
    if req.event is not None:
        ev = req.event
        nums.extend([ev.miss_distance_km, ev.relative_velocity_kmps, ev.time_to_closest_approach_hours, ev.risk_score])
        if ev.probability is not None:
            if ev.probability.collision_probability is not None:
                nums.append(ev.probability.collision_probability)
                pc_available = True
            if ev.probability.combined_hard_body_radius_m is not None:
                nums.append(ev.probability.combined_hard_body_radius_m)
            if ev.probability.assumed_sigma_km is not None:
                nums.append(ev.probability.assumed_sigma_km)
        if ev.provenance is not None:
            for val in (ev.provenance.tle_age_a_hours, ev.provenance.tle_age_b_hours, ev.provenance.max_tle_age_hours):
                if val is not None:
                    nums.append(val)
    if req.provenance is not None and req.provenance.max_tle_age_hours is not None:
        nums.append(req.provenance.max_tle_age_hours)
    if req.maneuver_analysis is not None:
        for c in req.maneuver_analysis.candidates:
            nums.extend([c.delta_v_mps, c.lead_time_hours, c.original_miss_distance_km, c.predicted_miss_distance_km])
            if c.estimated_propellant_kg is not None:
                nums.append(c.estimated_propellant_kg)
    if req.simulation is not None:
        s = req.simulation
        nums.extend([s.delta_v_mps, s.lead_time_hours, s.original_miss_distance_km, s.predicted_miss_distance_km])
        if s.post_maneuver_pc is not None:
            nums.append(s.post_maneuver_pc)
            pc_available = True
    return [float(x) for x in nums if x is not None], pc_available


def _verify_llm_response(content: str, req: AssistantExplainRequest) -> Tuple[bool, Optional[str]]:
    """
    Validate external LLM output against trusted backend facts and safety rules.
    Rejects fabricated Pc, flight-certification claims, or conflicting orbital numbers.
    """
    lower = content.lower()
    if re.search(r"\b(flight[- ]certified|operationally[- ]certified)\b", lower):
        return False, "prohibited certification claim"
    if re.search(r"(?<!not\s)(?<!never\s)(?<!non-)\bflight[- ]ready\b", lower):
        return False, "unqualified flight-ready claim"

    trusted, pc_available = _extract_trusted_numbers(req)
    if not pc_available:
        if re.search(r"\b(?:pc|collision\s+probability)\s*(?:=|is|:|of|~|≈)\s*[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?%?", lower):
            return False, "fabricated Pc when covariance is unavailable"

    # Validate unit-bearing orbital numbers against trusted backend values
    for m in re.finditer(r"(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*(km/s|km|m/s|kg)\b", lower):
        val = float(m.group(1))
        if not any(abs(val - ref) <= max(0.05, 0.02 * abs(ref)) for ref in trusted):
            return False, f"unsupported numeric claim '{m.group(0)}'"

    return True, None


def explain_with_assistant(req: AssistantExplainRequest) -> AssistantExplainResponse:
    """
    Generate a strictly grounded aerospace explanation. Uses an optional
    external OpenAI-compatible LLM only if ORBITGUARD_LLM_API_KEY and
    ORBITGUARD_LLM_ENDPOINT are configured; otherwise uses the deterministic
    grounded explainer.
    """
    api_key = os.environ.get("ORBITGUARD_LLM_API_KEY", "").strip()
    endpoint = os.environ.get("ORBITGUARD_LLM_ENDPOINT", "").strip()
    model = os.environ.get("ORBITGUARD_LLM_MODEL", "gpt-4o-mini").strip()

    if not api_key or not endpoint:
        return _deterministic_answer(req)

    # Build strict factual context JSON
    context_obj = {
        "mode": req.mode,
        "event": req.event.model_dump() if req.event else None,
        "run_provenance": req.provenance.model_dump() if req.provenance else None,
        "maneuver_analysis": req.maneuver_analysis.model_dump() if req.maneuver_analysis else None,
        "simulation": req.simulation.model_dump() if req.simulation else None,
    }
    sys_prompt = (
        "You are OrbitGuard's Aerospace AI Assistant. Explain the user's question using ONLY the JSON context provided. "
        "NEVER invent missing Pc, covariance, HBR, Delta-V, or TLE ages. If a field is null/UNAVAILABLE, state that it is unavailable and why. "
        "Distinguish geometric 0-100 Risk Score from statistical Pc, and state that OrbitGuard is a research prototype, not flight-ready."
    )
    try:
        resp = requests.post(
            endpoint,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": f"Question: {req.question}\n\nContext JSON:\n{json.dumps(context_obj)}"},
                ],
                "temperature": 0.1,
            },
            timeout=15,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        ok, reason = _verify_llm_response(content, req)
        base = _deterministic_answer(req)
        if not ok:
            base.disclaimers.append(
                f"External LLM output failed numeric/safety verification ({reason}) and was replaced with the deterministic grounded response."
            )
            return base
        base.answer = content
        base.used_external_llm = True
        return base
    except Exception:
        return _deterministic_answer(req)
