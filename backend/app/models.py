"""Pydantic schemas shared between the API layer and the pipeline modules."""

from __future__ import annotations

from typing import List, Optional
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


class ConjunctionRequest(BaseModel):
    group: str = config.DEFAULT_GROUP
    threshold_km: float = config.DEFAULT_THRESHOLD_KM
    window_hours: float = config.DEFAULT_WINDOW_HOURS
    step_seconds: float = config.DEFAULT_STEP_SECONDS
    use_sample_data: bool = False
    force_refresh: bool = False
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)
    hard_body_radius_m: Optional[float] = Field(default=None, gt=0)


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


class HealthResponse(BaseModel):
    status: str
    version: str
    sample_data_available: bool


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
    hard_body_radius_m: float = Field(default=config.DEFAULT_HARD_BODY_RADIUS_M, gt=0)
    hard_body_radius_source: str = "USER_SUPPLIED"
    allow_assumed_sigma: bool = False
    assumed_sigma_km: Optional[float] = Field(default=None, gt=0)


class SecondaryConjunction(BaseModel):
    """A close approach between the maneuvered object and a third catalog object."""

    object_name: str
    norad_id: str
    miss_distance_km: float
    relative_velocity_kmps: float
    closest_approach_iso: str
    time_to_closest_approach_hours: float


class ManeuverCandidate(BaseModel):
    """A mathematically evaluated candidate avoidance maneuver."""

    candidate_id: str
    maneuver_type: str
    recommended_direction: str
    rtn_unit_vector: List[float]
    execution_time_iso: str
    lead_time_hours: float
    delta_v_mps: float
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
    assessments: List[PairEvolutionPoint]
    maneuver_analyses: List[ManeuverAnalysisResponse] = Field(default_factory=list)
