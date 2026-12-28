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
    use_snapshot_data: bool = False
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


class OrbitTrackResponse(BaseModel):
    """Read-only SGP4 orbital arcs (1 period, 30s steps) & TCA separation curve (±5m, 1s steps)."""

    run_id: str
    norad_id_a: str
    object_a: str
    period_a_seconds: float
    norad_id_b: str
    object_b: str
    period_b_seconds: float
    tca_iso: str
    tca_offset_seconds: float
    gmst_rad_at_tca: float
    arc_step_seconds: float = 30.0
    arc_t_offsets_from_tca_s_a: List[float]
    arc_positions_a_km: List[List[float]]
    arc_t_offsets_from_tca_s_b: List[float]
    arc_positions_b_km: List[List[float]]
    separation_t_offsets_from_tca_s: List[float]
    separation_distances_km: List[float]
    separation_min_km: float
    separation_min_offset_s: float
    reported_miss_distance_km: Optional[float] = None
    min_mismatch_km: Optional[float] = None
    tracked_positions_at_tca: List[ScreenedObjectPosition] = Field(default_factory=list)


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
    snapshot_data_available: bool = False
    snapshot_date: Optional[str] = None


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


class WatchlistCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    norad_ids: List[str] = Field(..., min_length=1, max_length=100)
    enabled: bool = True
    catalog_group: str = Field(default="stations", min_length=1, max_length=64)
    use_sample_data: bool = False
    interval_minutes: float = Field(default=60.0, ge=1.0, le=10080.0)
    window_hours: float = Field(default=24.0, gt=0.0, le=336.0)
    threshold_km: float = Field(default=25.0, gt=0.0, le=5000.0)
    step_seconds: float = Field(default=60.0, ge=5.0, le=3600.0)
    risk_alert_threshold: float = Field(default=50.0, ge=0.0, le=100.0)
    notification_channels: List[str] = Field(default_factory=lambda: ["IN_APP"])
    retention_days: int = Field(default=30, ge=1, le=3650)
    timezone_display: str = Field(default="UTC", min_length=1, max_length=40)


class WatchlistUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    norad_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=100)
    enabled: Optional[bool] = None
    catalog_group: Optional[str] = Field(default=None, min_length=1, max_length=64)
    use_sample_data: Optional[bool] = None
    interval_minutes: Optional[float] = Field(default=None, ge=1.0, le=10080.0)
    window_hours: Optional[float] = Field(default=None, gt=0.0, le=336.0)
    threshold_km: Optional[float] = Field(default=None, gt=0.0, le=5000.0)
    step_seconds: Optional[float] = Field(default=None, ge=5.0, le=3600.0)
    risk_alert_threshold: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    notification_channels: Optional[List[str]] = None
    retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    timezone_display: Optional[str] = Field(default=None, min_length=1, max_length=40)


class WatchlistRecord(BaseModel):
    watchlist_id: str
    owner_scope: str
    name: str
    description: str
    norad_ids: List[str]
    enabled: bool
    catalog_group: str
    use_sample_data: bool
    interval_minutes: float
    window_hours: float
    threshold_km: float
    step_seconds: float
    risk_alert_threshold: float
    notification_channels: List[str]
    retention_days: int
    timezone_display: str
    last_run_id: Optional[str] = None
    last_screened_at_iso: Optional[str] = None
    next_run_at_iso: Optional[str] = None
    last_status: str
    last_error: Optional[str] = None
    created_at_iso: str
    updated_at_iso: str
    threshold_note: str = (
        "Configurable demonstration threshold (geometric risk 0-100); NOT a validated operational collision criterion."
    )


class MonitoringAlertRecord(BaseModel):
    alert_id: str
    owner_scope: str
    watchlist_id: str
    run_id: str
    job_id: Optional[str] = None
    norad_id_a: str
    norad_id_b: str
    object_a: str
    object_b: str
    tca_iso: str
    miss_distance_km: float
    risk_score: float
    collision_probability: Optional[float] = None
    alert_threshold_used: float
    data_source: str
    mode: str
    tle_epoch_a_iso: Optional[str] = None
    tle_epoch_b_iso: Optional[str] = None
    state: str  # NEW | ACKNOWLEDGED | RESOLVED | DISMISSED
    notification_status: str
    occurrence_count: int
    created_at_iso: str
    updated_at_iso: str


class AlertStateUpdateRequest(BaseModel):
    state: str = Field(..., pattern="^(NEW|ACKNOWLEDGED|RESOLVED|DISMISSED)$")
    note: Optional[str] = Field(default=None, max_length=300)


class NotificationRecord(BaseModel):
    notification_id: str
    owner_scope: str
    alert_id: str
    watchlist_id: str
    channel: str
    status: str
    attempts: int
    max_attempts: int
    last_error: Optional[str] = None
    message: str
    created_at_iso: str
    updated_at_iso: str


class WatchlistScreeningResult(BaseModel):
    watchlist: WatchlistRecord
    run_id: str
    job_id: Optional[str] = None
    events_detected: int
    alerts_created: int
    alerts_updated: int
    email_delivery_status: str
    provenance: DataProvenance


class TelemetryStatusResponse(BaseModel):
    """Structured telemetry connection, freshness, and upstream error state."""

    group: str
    source: str
    status: str  # LIVE | CACHED | SAMPLE | STALE | OFFLINE | ERROR
    fetched_at: Optional[str] = None
    last_successful_fetch: Optional[str] = None
    record_count: int = 0
    freshness_seconds: Optional[float] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    sample_data_available: bool = False
    snapshot_data_available: bool = False
    snapshot_date: Optional[str] = None
    refresh_interval_seconds: int = config.TELEMETRY_REFRESH_SECONDS
    cooldown_remaining_seconds: Optional[float] = None


class TelemetryCatalogResponse(BaseModel):
    """Telemetry status paired with the validated TLE records."""

    telemetry: TelemetryStatusResponse
    records: List[TLERecord] = Field(default_factory=list)
