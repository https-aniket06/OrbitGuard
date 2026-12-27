"""Pydantic schemas shared between the API layer and the pipeline modules."""

from __future__ import annotations

from typing import Dict, List, Optional
from pydantic import BaseModel, Field

from . import config


class TLERecord(BaseModel):
    """A single Two-Line Element set."""

    name: str
    norad_id: str
    line1: str
    line2: str
    epoch_iso: Optional[str] = None
    retrieved_at_iso: Optional[str] = None
    source: Optional[str] = None


class OrbitSample(BaseModel):
    """One propagated (time, position, velocity) sample for a single object."""

    t_offset_seconds: float
    position_km: List[float]  # [x, y, z] in the TEME frame
    velocity_kmps: List[float]  # [vx, vy, vz] in the TEME frame


class ProbabilityAssessment(BaseModel):
    """Scientific collision probability & uncertainty disclosure."""

    collision_probability: Optional[float] = None
    calculation_method: str
    uncertainty_status: str
    covariance_available: bool = False
    covariance_source: str
    uncertainty_model: str
    assumed_sigma_km: Optional[float] = None
    combined_hard_body_radius_m: Optional[float] = None
    hard_body_radius_source: str
    hard_body_radius_is_assumed: bool = False
    hard_body_radius_convention: Optional[str] = None
    confidence_level: str
    confidence_methodology: str
    b_plane_miss_distance_km: Optional[float] = None
    limitations: List[str] = Field(default_factory=list)


class EventProvenance(BaseModel):
    """Per-conjunction data provenance and quality metadata."""

    tle_epoch_a_iso: Optional[str] = None
    tle_epoch_b_iso: Optional[str] = None
    tle_age_a_hours: Optional[float] = None
    tle_age_b_hours: Optional[float] = None
    max_tle_age_hours: Optional[float] = None
    tle_retrieved_at_iso: Optional[str] = None
    forecast_horizon_hours: float
    is_stale_tle: bool = False
    data_quality_status: str
    mode: str
    data_source: str


class DataProvenance(BaseModel):
    """Run-level data origin, freshness, and limitation summary."""

    mode: str  # "LIVE" | "SAMPLE"
    data_source: str
    retrieved_at_iso: str
    cache_age_seconds: Optional[float] = None
    api_fetch_error: Optional[str] = None
    stale_tle_threshold_hours: float = config.STALE_TLE_THRESHOLD_HOURS
    stale_objects_count: int = 0
    max_tle_age_hours: Optional[float] = None
    covariance_available: bool = False
    covariance_source: str = (
        "UNAVAILABLE (TLE-only catalog; CelesTrak GP/TLEs do not include covariance matrices)"
    )
    notes: List[str] = Field(default_factory=list)


class ConjunctionEvent(BaseModel):
    """A single flagged close-approach event between two tracked objects."""

    object_a: str
    object_b: str
    norad_id_a: str
    norad_id_b: str
    miss_distance_km: float
    relative_velocity_kmps: float
    time_to_closest_approach_hours: float
    closest_approach_iso: str
    risk_score: float = Field(..., ge=0, le=100)
    urgency: str  # "Critical" | "High" | "Moderate" | "Low"
    probability: Optional[ProbabilityAssessment] = None
    provenance: Optional[EventProvenance] = None
    trend_status: Optional[str] = None
    prior_assessments_count: int = 0
    tca_refined: bool = False
    tca_refinement_method: str = "DISCRETE_GRID"
    position_a_km: Optional[List[float]] = None
    position_b_km: Optional[List[float]] = None


class ConjunctionRequest(BaseModel):
    group: str = config.DEFAULT_GROUP
    threshold_km: float = Field(default=config.DEFAULT_THRESHOLD_KM, gt=0, le=5000)
    window_hours: float = Field(default=config.DEFAULT_WINDOW_HOURS, gt=0, le=336)
    step_seconds: float = Field(default=config.DEFAULT_STEP_SECONDS, gt=0, le=3600)
    use_sample_data: bool = False
    force_refresh: bool = False
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)
    object_radii_m: Optional[Dict[str, float]] = None
    allow_assumed_hbr: bool = False
    hbr_convention: str = "SUM_OF_RADII"


class ScreenedObjectPosition(BaseModel):
    """Real SGP4-propagated position of a screened object in TEME frame."""

    norad_id: str
    name: str
    position_km: List[float]
    altitude_km: float


class ConjunctionResponse(BaseModel):
    run_id: Optional[str] = None
    generated_at_iso: str
    group: str
    objects_tracked: int
    window_hours: float
    threshold_km: float
    step_seconds: float = config.DEFAULT_STEP_SECONDS
    provenance: Optional[DataProvenance] = None
    events: List[ConjunctionEvent]
    object_positions: List[ScreenedObjectPosition] = Field(default_factory=list)
    positions_timestamp_iso: Optional[str] = None


class HealthResponse(BaseModel):
    status: str
    version: str
    sample_data_available: bool


class ScreeningJobStatus(BaseModel):
    job_id: str
    status: str  # "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED"
    stage: str
    completed_items: Optional[int] = None
    total_items: Optional[int] = None
    progress_percent: Optional[float] = None
    error: Optional[str] = None
    result: Optional[ConjunctionResponse] = None


class CovarianceInput(BaseModel):
    """3x3 position covariance matrix in km^2 (TEME frame)."""

    matrix_km2: List[List[float]]
    source: str = "USER_SUPPLIED_CDM"


class ProbabilityEvaluationRequest(BaseModel):
    """Explicit scientific Pc calculation request with validated covariance or opt-in parametric sigma."""

    position_a_km: List[float]
    velocity_a_kmps: List[float]
    position_b_km: List[float]
    velocity_b_kmps: List[float]
    covariance_a: Optional[CovarianceInput] = None
    covariance_b: Optional[CovarianceInput] = None
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)
    hard_body_radius_source: Optional[str] = None
    radius_a_m: Optional[float] = Field(default=None, gt=0)
    radius_b_m: Optional[float] = Field(default=None, gt=0)
    allow_assumed_hbr: bool = False
    hbr_convention: str = "SUM_OF_RADII"
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)


class CDMEvaluationRequest(BaseModel):
    cdm_content: str = Field(..., min_length=1, max_length=config.MAX_CDM_BYTES)
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)
    allow_assumed_hbr: bool = False


class CDMEvaluationResponse(BaseModel):
    format: str
    tca_iso: str
    reference_frame: str
    eop_status: str = "EOP_UNAVAILABLE"
    frame_conversion_applied: bool = False
    state_epoch_1_iso: Optional[str] = None
    state_epoch_2_iso: Optional[str] = None
    covariance_epoch_1_iso: Optional[str] = None
    covariance_epoch_2_iso: Optional[str] = None
    covariance_propagation_method: str = "NONE (Evaluated at source TCA epoch)"
    object1_id: str
    object1_name: str
    object2_id: str
    object2_name: str
    miss_distance_km: float
    relative_velocity_kmps: float
    covariance_parsed: bool
    probability: ProbabilityAssessment
    parser_note: str = (
        "Subset CCSDS CDM parser (state vectors, RTN/Cartesian 3x3 position covariance, HBR, IAU-76/FK5 inertial frame conversion without external EOP); not a full CCSDS 508.0-B-1 schema validator."
    )


class SecondaryConjunction(BaseModel):
    """A close approach between the maneuvered object and a third catalog object."""

    object_name: str
    norad_id: str
    miss_distance_km: float
    relative_velocity_kmps: float
    closest_approach_iso: str
    time_to_closest_approach_hours: float


class SpacecraftConstraints(BaseModel):
    """Optional operator-supplied spacecraft propulsion & mission constraints."""

    spacecraft_mass_kg: Optional[float] = Field(default=None, gt=0)
    available_propellant_kg: Optional[float] = Field(default=None, ge=0)
    thruster_isp_s: Optional[float] = Field(default=None, gt=0)
    thrust_n: Optional[float] = Field(default=None, gt=0)
    max_delta_v_mps: Optional[float] = Field(default=None, gt=0)
    min_lead_time_hours: Optional[float] = Field(default=None, ge=0)
    max_lead_time_hours: Optional[float] = Field(default=None, gt=0)
    burn_duration_limit_s: Optional[float] = Field(default=None, gt=0)
    burn_exclusion_windows: List[List[str]] = Field(default_factory=list)


class ManeuverCandidate(BaseModel):
    """A mathematically evaluated candidate avoidance maneuver."""

    candidate_id: str
    maneuver_type: str
    recommended_direction: str
    rtn_unit_vector: List[float]
    execution_time_iso: str
    lead_time_hours: float
    delta_v_mps: float
    burn_duration_seconds: Optional[float] = None
    burn_model: str = "IMPULSIVE"
    estimated_propellant_kg: Optional[float] = None
    original_miss_distance_km: float
    predicted_miss_distance_km: float
    miss_distance_change_km: float
    original_pc: Optional[float] = None
    post_maneuver_pc: Optional[float] = None
    original_risk_score: float
    post_maneuver_risk_score: float
    risk_reduction: float
    secondary_conjunctions: List[SecondaryConjunction] = Field(default_factory=list)
    feasibility_status: str
    operational_feasibility: str = "UNCONSTRAINED_MATHEMATICAL_ONLY"
    constraint_violations: List[str] = Field(default_factory=list)
    calculation_method: str
    supporting_assumptions: List[str]
    limitations: List[str]


class ManeuverAnalysisRequest(BaseModel):
    run_id: Optional[str] = None
    norad_id_a: str
    norad_id_b: str
    maneuver_object: str = "A"  # "A" or "B"
    group: str = config.DEFAULT_GROUP
    use_sample_data: bool = False
    window_hours: float = config.DEFAULT_WINDOW_HOURS
    step_seconds: float = config.DEFAULT_STEP_SECONDS
    threshold_km: float = config.DEFAULT_THRESHOLD_KM
    target_miss_distance_km: Optional[float] = Field(default=None, gt=0)
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)
    constraints: Optional[SpacecraftConstraints] = None


class ManeuverAnalysisResponse(BaseModel):
    analysis_id: str
    run_id: Optional[str] = None
    analyzed_at_iso: str
    maneuvering_object_name: str
    maneuvering_norad_id: str
    threat_object_name: str
    threat_norad_id: str
    baseline_miss_distance_km: float
    baseline_tca_iso: str
    baseline_risk_score: float
    baseline_pc: Optional[float] = None
    mode: str
    data_source: str
    candidates: List[ManeuverCandidate]
    notes: List[str] = Field(default_factory=list)


class ManeuverSimulationRequest(BaseModel):
    run_id: Optional[str] = None
    norad_id_a: str
    norad_id_b: str
    maneuver_object: str = "A"
    group: str = config.DEFAULT_GROUP
    use_sample_data: bool = False
    window_hours: float = config.DEFAULT_WINDOW_HOURS
    step_seconds: float = config.DEFAULT_STEP_SECONDS
    threshold_km: float = config.DEFAULT_THRESHOLD_KM
    rtn_unit_vector: List[float]
    delta_v_mps: float = Field(..., gt=0, le=50.0)
    lead_time_hours: float = Field(..., gt=0)
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)
    constraints: Optional[SpacecraftConstraints] = None


class ManeuverSimulationResponse(BaseModel):
    maneuvering_object_name: str
    maneuvering_norad_id: str
    threat_object_name: str
    threat_norad_id: str
    delta_v_mps: float
    burn_model: str
    burn_duration_seconds: Optional[float] = None
    estimated_propellant_kg: Optional[float] = None
    execution_time_iso: str
    execution_offset_hours: float
    original_miss_distance_km: float
    predicted_miss_distance_km: float
    original_tca_iso: str
    post_tca_iso: str
    original_pc: Optional[float] = None
    post_maneuver_pc: Optional[float] = None
    deterministic_outcome: str = "DETERMINISTIC_TRAJECTORY_COMPARISON"
    t_offsets_hours: List[float]
    timestamps_iso: List[str]
    baseline_positions_km: List[List[float]]
    post_maneuver_positions_km: List[List[float]]
    threat_positions_km: List[List[float]]
    baseline_separations_km: List[float]
    post_separations_km: List[float]
    propagation_model: str
    limitations: List[str]


class AssistantExplainRequest(BaseModel):
    question: str
    mode: str = "simple"  # "simple" | "technical"
    event: Optional[ConjunctionEvent] = None
    provenance: Optional[DataProvenance] = None
    maneuver_analysis: Optional[ManeuverAnalysisResponse] = None
    simulation: Optional[ManeuverSimulationResponse] = None


class AssistantExplainResponse(BaseModel):
    answer: str
    mode: str
    grounded_fields: List[str] = Field(default_factory=list)
    disclaimers: List[str] = Field(default_factory=list)
    used_external_llm: bool = False


class HistoricalRunSummary(BaseModel):
    run_id: str
    generated_at_iso: str
    group: str
    mode: str
    data_source: str
    objects_tracked: int
    window_hours: float
    threshold_km: float
    step_seconds: float
    event_count: int
    critical_count: int
    stale_objects_count: int


class HistoricalConjunctionRecord(BaseModel):
    event_id: int
    run_id: str
    generated_at_iso: str
    mode: str
    data_source: str
    object_a: str
    object_b: str
    norad_id_a: str
    norad_id_b: str
    miss_distance_km: float
    relative_velocity_kmps: float
    time_to_closest_approach_hours: float
    closest_approach_iso: str
    risk_score: float
    urgency: str
    collision_probability: Optional[float] = None
    uncertainty_status: Optional[str] = None
    data_quality_status: Optional[str] = None
    tle_epoch_a_iso: Optional[str] = None
    tle_epoch_b_iso: Optional[str] = None
    tle_age_a_hours: Optional[float] = None
    tle_age_b_hours: Optional[float] = None
    probability: Optional[ProbabilityAssessment] = None
    provenance: Optional[EventProvenance] = None


class HistoricalRunDetail(BaseModel):
    summary: HistoricalRunSummary
    provenance: DataProvenance
    events: List[ConjunctionEvent]
    tle_count: int
    maneuver_analyses: List[ManeuverAnalysisResponse] = Field(default_factory=list)


class PairEvolutionPoint(BaseModel):
    run_id: str
    generated_at_iso: str
    mode: str
    data_source: str
    miss_distance_km: float
    relative_velocity_kmps: float
    closest_approach_iso: str
    time_to_closest_approach_hours: float
    risk_score: float
    urgency: str
    collision_probability: Optional[float] = None
    max_tle_age_hours: Optional[float] = None
    data_quality_status: Optional[str] = None


class PairEvolutionResponse(BaseModel):
    norad_id_a: str
    norad_id_b: str
    object_a: Optional[str] = None
    object_b: Optional[str] = None
    trend_status: str = "NO_DATA"
    miss_distance_delta_km: Optional[float] = None
    risk_score_delta: Optional[float] = None
    assessments: List[PairEvolutionPoint]
    maneuver_analyses: List[ManeuverAnalysisResponse] = Field(default_factory=list)
