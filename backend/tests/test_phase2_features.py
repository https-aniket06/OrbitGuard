"""
Phase 2 Validation Tests:
- P0: Sub-step TCA refinement (Golden-Section SGP4)
- P1: Real orbital radar positions (/api/orbits/positions)
- P1: CCSDS CDM parser (KVN & XML, validation, frame/unit checks, Pc)
- P2: Spacecraft dimension lookup & registration
- P2: Maneuver feasibility constraints (Tsiolkovsky propellant, max Delta-V, lead time)
- P3: Radial-band pre-filter equivalence & benchmark
- P3: Real backend job progress & cancellation
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, dimensions, history, tle_fetcher
from app.cdm_parser import CDMParseError, parse_and_evaluate_cdm
from app.conjunction import _closest_approach, find_conjunctions
from app.main import app
from app.maneuver import analyze_avoidance_maneuvers
from app.models import ManeuverAnalysisRequest, SpacecraftConstraints, TLERecord
from app.propagator import PropagatedObject, propagate_all, propagate_at_offset


# ---------------------------------------------------------------------------
# P0: Sub-step TCA Refinement
# ---------------------------------------------------------------------------


def test_substep_tca_refinement_improves_coarse_grid():
    # Two real-format TLEs at the same epoch, with slightly different inclinations
    # and mean anomalies so they cross between 60s samples.
    rec_a = TLERecord(
        name="SAT-A",
        norad_id="81001",
        line1="1 81001U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9996",
        line2="2 81001  51.6455  76.9234 0001428  93.5566  38.9430 15.49386052241634",
    )
    rec_b = TLERecord(
        name="SAT-B",
        norad_id="81002",
        line1="1 81002U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9997",
        line2="2 81002  97.5000  76.9234 0001428  93.5566  39.0000 15.49386052241635",
    )
    epoch = tle_fetcher.parse_tle_epoch(rec_a.line1)
    assert epoch is not None
    # Start 12 minutes before epoch, 2-hour window, coarse 120s step
    start = epoch - timedelta(minutes=12)
    prop = propagate_all([rec_a, rec_b], start=start, window_hours=2.0, step_seconds=120.0)

    coarse = _closest_approach(prop["81001"], prop["81002"], propagation_start=start, refine=False)
    refined = _closest_approach(prop["81001"], prop["81002"], propagation_start=start, refine=True)

    assert coarse is not None and refined is not None
    assert refined.tca_refined is True
    assert "GOLDEN_SECTION" in refined.refinement_method
    assert refined.miss_distance_km <= coarse.miss_distance_km
    assert refined.relative_velocity_kmps > 0

    # Verify refined state matches direct SGP4 evaluation at refined.t_offset_seconds
    sa = propagate_at_offset(rec_a, start, refined.t_offset_seconds)
    sb = propagate_at_offset(rec_b, start, refined.t_offset_seconds)
    assert sa is not None and sb is not None
    assert float(np.linalg.norm(sa[0] - sb[0])) == pytest.approx(refined.miss_distance_km, abs=1e-6)


# ---------------------------------------------------------------------------
# P1: Real Orbital Radar Positions
# ---------------------------------------------------------------------------


def test_orbit_positions_endpoint_returns_real_propagated_coordinates(monkeypatch, tmp_path):
    db_file = tmp_path / "radar_pos.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)
    client = TestClient(app)

    run = client.post(
        "/api/conjunctions/run",
        json={"group": "stations", "threshold_km": 50, "window_hours": 12, "step_seconds": 60, "use_sample_data": True},
    ).json()
    assert len(run["object_positions"]) >= 3

    pos_t0 = client.get(f"/api/orbits/positions?run_id={run['run_id']}&t_offset_hours=0").json()
    pos_t1 = client.get(f"/api/orbits/positions?run_id={run['run_id']}&t_offset_hours=0.5").json()
    assert len(pos_t0) == len(pos_t1)
    assert pos_t0[0]["position_km"] != pos_t1[0]["position_km"]


# ---------------------------------------------------------------------------
# P1: CCSDS CDM Parser & Validation
# ---------------------------------------------------------------------------


VALID_KVN_CDM = """
CCSDS_CDM_VERS = 1.0
TCA = 2026-12-26T12:00:00.000
OBJECT = OBJECT1
OBJECT_DESIGNATOR = 25544
OBJECT_NAME = ISS (ZARYA)
REF_FRAME = EME2000
X = 6790.0 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = 7.66 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 250000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
OBJECT = OBJECT2
OBJECT_DESIGNATOR = 99001
OBJECT_NAME = DEBRIS-X
REF_FRAME = EME2000
X = 6790.15 [km]
Y = 0.0 [km]
Z = 0.0 [km]
X_DOT = 0.0 [km/s]
Y_DOT = -7.66 [km/s]
Z_DOT = 0.0 [km/s]
COV_REF_FRAME = RTN
CR_R = 10000.0 [m**2]
CT_R = 0.0 [m**2]
CT_T = 250000.0 [m**2]
CN_R = 0.0 [m**2]
CN_T = 0.0 [m**2]
CN_N = 10000.0 [m**2]
"""


VALID_XML_CDM = """<?xml version="1.0" encoding="UTF-8"?>
<cdm>
  <body>
    <relativeMetadataData>
      <TCA>2026-12-26T12:00:00.000</TCA>
    </relativeMetadataData>
    <segment>
      <metadata><OBJECT>OBJECT1</OBJECT><OBJECT_DESIGNATOR>25544</OBJECT_DESIGNATOR><OBJECT_NAME>ISS</OBJECT_NAME><REF_FRAME>TEME</REF_FRAME></metadata>
      <data><stateVector><X>6790.0</X><Y>0.0</Y><Z>0.0</Z><X_DOT>0.0</X_DOT><Y_DOT>7.66</Y_DOT><Z_DOT>0.0</Z_DOT></stateVector>
      <covarianceMatrix><COV_REF_FRAME>RTN</COV_REF_FRAME><CR_R>10000</CR_R><CT_R>0</CT_R><CT_T>200000</CT_T><CN_R>0</CN_R><CN_T>0</CN_T><CN_N>10000</CN_N></covarianceMatrix></data>
    </segment>
    <segment>
      <metadata><OBJECT>OBJECT2</OBJECT><OBJECT_DESIGNATOR>99001</OBJECT_DESIGNATOR><OBJECT_NAME>DEB</OBJECT_NAME><REF_FRAME>TEME</REF_FRAME></metadata>
      <data><stateVector><X>6790.1</X><Y>0.0</Y><Z>0.0</Z><X_DOT>0.0</X_DOT><Y_DOT>-7.66</Y_DOT><Z_DOT>0.0</Z_DOT></stateVector>
      <covarianceMatrix><COV_REF_FRAME>RTN</COV_REF_FRAME><CR_R>10000</CR_R><CT_R>0</CT_R><CT_T>200000</CT_T><CN_R>0</CN_R><CN_T>0</CN_T><CN_N>10000</CN_N></covarianceMatrix></data>
    </segment>
  </body>
</cdm>"""


def test_cdm_kvn_and_xml_evaluation():
    res_kvn = parse_and_evaluate_cdm(VALID_KVN_CDM, hard_body_radius_m=20.0)
    assert res_kvn["format"] == "KVN"
    assert res_kvn["covariance_parsed"] is True
    assert res_kvn["probability"].collision_probability is not None
    assert 0.0 < res_kvn["probability"].collision_probability < 1.0

    res_xml = parse_and_evaluate_cdm(VALID_XML_CDM, hard_body_radius_m=20.0)
    assert res_xml["format"] == "XML"
    assert res_xml["probability"].collision_probability is not None


def test_cdm_rejects_mismatched_frames_and_malformed_input():
    bad_frame = VALID_KVN_CDM.replace("REF_FRAME = EME2000", "REF_FRAME = ITRF", 1)
    with pytest.raises(CDMParseError, match="ITRF"):
        parse_and_evaluate_cdm(bad_frame, hard_body_radius_m=20.0)

    with pytest.raises(CDMParseError, match="Malformed CDM XML"):
        parse_and_evaluate_cdm("<cdm><broken>")

    # Missing HBR without allow_assumed_hbr -> UNAVAILABLE Pc
    no_hbr = parse_and_evaluate_cdm(VALID_KVN_CDM, hard_body_radius_m=None, allow_assumed_hbr=False)
    assert no_hbr["probability"].collision_probability is None


# ---------------------------------------------------------------------------
# P2: Spacecraft Dimension Lookup
# ---------------------------------------------------------------------------


def test_spacecraft_dimension_registration_and_lookup(monkeypatch, tmp_path):
    db_file = tmp_path / "dims.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    dimensions.init_dimensions_table(db_file)

    assert dimensions.lookup_object_radius("99999", db_path=db_file) is None

    client = TestClient(app)
    resp = client.post(
        "/api/dimensions",
        json={
            "norad_id": "25544",
            "radius_m": 54.5,
            "source": "NASA_ISS_REFERENCE",
            "retrieved_at_iso": datetime.now(timezone.utc).isoformat(),
            "is_verified": True,
        },
    )
    assert resp.status_code == 200
    found = dimensions.lookup_object_radius("25544", db_path=db_file)
    assert found is not None and found.radius_m == pytest.approx(54.5)


# ---------------------------------------------------------------------------
# P2: Maneuver Feasibility Constraints
# ---------------------------------------------------------------------------


def test_maneuver_constraints_propellant_and_delta_v():
    records = tle_fetcher.load_sample()
    epoch = tle_fetcher.parse_tle_epoch(records[0].line1)
    assert epoch is not None
    iss_rec = records[0]
    crossing_rec = TLERecord(
        name="CROSSING-DEBRIS",
        norad_id="99001",
        line1="1 99001U 98067A   20233.54791667  .00000622  00000-0  17423-4 0  9998",
        line2="2 99001  98.2000 180.0000 0001428  93.5566  38.9430 15.49386052241634",
    )
    prop = propagate_all([iss_rec, crossing_rec], start=epoch, window_hours=24.0, step_seconds=60.0)
    iss_obj = prop[iss_rec.norad_id]
    cross_obj = prop[crossing_rec.norad_id]
    offset = iss_obj.positions_km[720] - cross_obj.positions_km[720] + np.array([0.5, 0.0, 0.0])
    prop[crossing_rec.norad_id] = PropagatedObject(
        record=cross_obj.record,
        t_offsets=cross_obj.t_offsets,
        positions_km=cross_obj.positions_km + offset,
        velocities_kmps=cross_obj.velocities_kmps,
    )

    # Tight propellant budget -> should mark candidates infeasible
    req = ManeuverAnalysisRequest(
        norad_id_a=iss_rec.norad_id,
        norad_id_b=crossing_rec.norad_id,
        window_hours=24.0,
        step_seconds=60.0,
        threshold_km=25.0,
        constraints=SpacecraftConstraints(
            spacecraft_mass_kg=400000.0,
            available_propellant_kg=0.001,
            thruster_isp_s=300.0,
            max_delta_v_mps=1.0,
        ),
    )
    res = analyze_avoidance_maneuvers(req, prop, epoch, "SAMPLE", "sample_file")
    assert all(c.estimated_propellant_kg is not None for c in res.candidates)
    assert all(c.operational_feasibility == "INFEASIBLE_UNDER_CONSTRAINTS" for c in res.candidates)


# ---------------------------------------------------------------------------
# P3: Screening Performance (Radial Pre-Filter)
# ---------------------------------------------------------------------------


def test_radial_prefilter_matches_unfiltered_results():
    rng = np.random.default_rng(42)
    n_steps = 120
    t_offsets = np.arange(n_steps, dtype=np.float64) * 60.0
    objs = {}
    # 20 objects across distinct altitude bands (6800 km .. 25000 km) + 1 close pair
    for i in range(20):
        alt = 6800.0 + i * 900.0
        pos = np.column_stack([np.full(n_steps, alt), np.linspace(-500, 500, n_steps), np.zeros(n_steps)])
        vel = np.tile([0.0, 7.5, 0.0], (n_steps, 1))
        nid = f"700{i:02d}"
        objs[nid] = PropagatedObject(
            record=TLERecord(name=f"SAT-{i}", norad_id=nid, line1="1 dummy", line2="2 dummy"),
            t_offsets=t_offsets,
            positions_km=pos,
            velocities_kmps=vel,
        )
    # Add close partner to SAT-0
    objs["79999"] = PropagatedObject(
        record=TLERecord(name="CLOSE-PARTNER", norad_id="79999", line1="1 dummy", line2="2 dummy"),
        t_offsets=t_offsets,
        positions_km=objs["70000"].positions_km + np.array([2.0, 0.0, 0.0]),
        velocities_kmps=objs["70000"].velocities_kmps,
    )

    unfiltered = find_conjunctions(objs, threshold_km=25.0, use_radial_prefilter=False)
    filtered = find_conjunctions(objs, threshold_km=25.0, use_radial_prefilter=True)
    assert [(c.norad_id_a, c.norad_id_b, round(c.miss_distance_km, 6)) for c in filtered] == [
        (c.norad_id_a, c.norad_id_b, round(c.miss_distance_km, 6)) for c in unfiltered
    ]


# ---------------------------------------------------------------------------
# P3: Real Backend Progress Job Endpoint
# ---------------------------------------------------------------------------


def test_screening_job_progress_lifecycle(monkeypatch, tmp_path):
    db_file = tmp_path / "jobs.db"
    monkeypatch.setattr(config, "HISTORY_DB_PATH", db_file)
    history.init_db(db_file)
    client = TestClient(app)

    start_resp = client.post(
        "/api/conjunctions/jobs",
        json={"group": "stations", "threshold_km": 50, "window_hours": 12, "step_seconds": 60, "use_sample_data": True},
    )
    assert start_resp.status_code == 200
    job_id = start_resp.json()["job_id"]

    deadline = time.time() + 15.0
    final = None
    while time.time() < deadline:
        poll = client.get(f"/api/conjunctions/jobs/{job_id}").json()
        if poll["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
            final = poll
            break
        time.sleep(0.1)

    assert final is not None
    assert final["status"] == "COMPLETED"
    assert final["progress_percent"] == 100.0
    assert final["result"] is not None
    assert final["result"]["provenance"]["mode"] == "SAMPLE"
