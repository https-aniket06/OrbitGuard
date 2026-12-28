/**
 * Thin wrapper around the OrbitGuard FastAPI backend.
 *
 * Every function returns a parsed JSON payload and throws an Error with a
 * human-readable `.message` on failure, so callers can surface it straight
 * into a toast.
 *
 * All paths are relative (`/api/...`). In dev, Vite proxies them to
 * http://localhost:8000 (see vite.config.js). In a production build, set
 * VITE_API_BASE to point at the deployed API instead.
 */

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

/** A screening run on a large catalog can take ~15s; give it real headroom. */
const DEFAULT_TIMEOUT_MS = 120_000;

async function request(path, { timeoutMs = DEFAULT_TIMEOUT_MS, ...options } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const runtimeApiKey =
    typeof window !== "undefined" && window.sessionStorage
      ? window.sessionStorage.getItem("orbitguard_api_key") || ""
      : "";
  const headers = {
    "Content-Type": "application/json",
    ...(runtimeApiKey ? { "X-API-Key": runtimeApiKey } : {}),
    ...(options.headers || {}),
  };

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s. ` +
          `Try a shorter forecast window or a coarser step granularity.`,
      );
    }
    // Network-level failure: backend down, wrong port, proxy misconfigured.
    throw new Error(
      "Cannot reach the OrbitGuard API. Is the backend running on port 8000 (python run.py)?",
    );
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    // FastAPI puts human-readable errors in `detail`; it may be a string or
    // a list of validation objects.
    const payload = await response.json().catch(() => null);
    throw new Error(formatDetail(payload, response.status));
  }

  return response.json();
}

function formatDetail(payload, status) {
  const detail = payload?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const field = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
        return field ? `${field}: ${item.msg}` : item.msg;
      })
      .join("; ");
  }
  return `Request failed with HTTP ${status}.`;
}

/**
 * GET /api/health
 * -> { status: "ok", version: "0.1.0", sample_data_available: true }
 */
export function getHealth(options = {}) {
  // Health is a liveness probe — fail fast rather than hanging for 2 minutes.
  return request("/api/health", { timeoutMs: 8_000, ...options });
}

/**
 * POST /api/conjunctions/run
 * -> {
 *      generated_at_iso, group, objects_tracked, window_hours, threshold_km,
 *      events: [{ object_a, object_b, norad_id_a, norad_id_b, miss_distance_km,
 *                 relative_velocity_kmps, time_to_closest_approach_hours,
 *                 closest_approach_iso, risk_score, urgency }]
 *    }
 */
export function runConjunctionPipeline({
  group = "stations",
  thresholdKm = 25,
  windowHours = 72,
  stepSeconds = 60,
  useSampleData = false,
  useSnapshotData = false,
  forceRefresh = false,
  allowAssumedSigma = false,
  assumedSigmaKm = null,
  hardBodyRadiusM = null,
} = {}) {
  const payload = {
    group,
    threshold_km: Number(thresholdKm),
    window_hours: Number(windowHours),
    step_seconds: Number(stepSeconds),
    use_sample_data: Boolean(useSampleData),
    use_snapshot_data: Boolean(useSnapshotData),
    force_refresh: Boolean(forceRefresh),
    allow_assumed_sigma: Boolean(allowAssumedSigma),
  };
  if (allowAssumedSigma && assumedSigmaKm != null) {
    payload.assumed_sigma_km = Number(assumedSigmaKm);
  }
  if (hardBodyRadiusM != null) {
    payload.hard_body_radius_m = Number(hardBodyRadiusM);
  }
  return request("/api/conjunctions/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function startScreeningJob({
  group = "stations",
  thresholdKm = 25,
  windowHours = 72,
  stepSeconds = 60,
  useSampleData = false,
  useSnapshotData = false,
  forceRefresh = false,
  allowAssumedSigma = false,
  assumedSigmaKm = null,
  hardBodyRadiusM = null,
} = {}) {
  const payload = {
    group,
    threshold_km: Number(thresholdKm),
    window_hours: Number(windowHours),
    step_seconds: Number(stepSeconds),
    use_sample_data: Boolean(useSampleData),
    use_snapshot_data: Boolean(useSnapshotData),
    force_refresh: Boolean(forceRefresh),
    allow_assumed_sigma: Boolean(allowAssumedSigma),
  };
  if (allowAssumedSigma && assumedSigmaKm != null) {
    payload.assumed_sigma_km = Number(assumedSigmaKm);
  }
  if (hardBodyRadiusM != null) {
    payload.hard_body_radius_m = Number(hardBodyRadiusM);
  }
  return request("/api/conjunctions/jobs", {
    method: "POST",
    body: JSON.stringify(payload),
    timeoutMs: 15_000,
  });
}

export function getScreeningJob(jobId) {
  return request(`/api/conjunctions/jobs/${encodeURIComponent(jobId)}`, { timeoutMs: 10_000 });
}

export function cancelScreeningJob(jobId) {
  return request(`/api/conjunctions/jobs/${encodeURIComponent(jobId)}`, {
    method: "DELETE",
    timeoutMs: 10_000,
  });
}

/**
 * POST /api/cdm/evaluate
 */
export function evaluateCdm({ cdmContent, hardBodyRadiusM = null, allowAssumedHbr = false }) {
  const payload = {
    cdm_content: cdmContent,
    allow_assumed_hbr: Boolean(allowAssumedHbr),
  };
  if (hardBodyRadiusM != null && Number(hardBodyRadiusM) > 0) {
    payload.hard_body_radius_m = Number(hardBodyRadiusM);
  }
  return request("/api/cdm/evaluate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/**
 * POST /api/maneuvers/analyze
 */
export function analyzeManeuvers({
  runId = null,
  noradIdA,
  noradIdB,
  maneuverObject = "A",
  group = "stations",
  useSampleData = false,
  windowHours = 72,
  stepSeconds = 60,
  thresholdKm = 25,
  targetMissDistanceKm = null,
  constraints = null,
} = {}) {
  const payload = {
    run_id: runId || null,
    norad_id_a: String(noradIdA),
    norad_id_b: String(noradIdB),
    maneuver_object: maneuverObject,
    group,
    use_sample_data: Boolean(useSampleData),
    window_hours: Number(windowHours),
    step_seconds: Number(stepSeconds),
    threshold_km: Number(thresholdKm),
  };
  if (targetMissDistanceKm != null && Number(targetMissDistanceKm) > 0) {
    payload.target_miss_distance_km = Number(targetMissDistanceKm);
  }
  if (constraints && Object.keys(constraints).length > 0) {
    payload.constraints = constraints;
  }
  return request("/api/maneuvers/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/**
 * POST /api/maneuvers/simulate
 */
export function simulateManeuver({
  runId = null,
  noradIdA,
  noradIdB,
  maneuverObject = "A",
  group = "stations",
  useSampleData = false,
  windowHours = 72,
  stepSeconds = 60,
  thresholdKm = 25,
  rtnUnitVector,
  deltaVMps,
  leadTimeHours,
  constraints = null,
} = {}) {
  const payload = {
    run_id: runId || null,
    norad_id_a: String(noradIdA),
    norad_id_b: String(noradIdB),
    maneuver_object: maneuverObject,
    group,
    use_sample_data: Boolean(useSampleData),
    window_hours: Number(windowHours),
    step_seconds: Number(stepSeconds),
    threshold_km: Number(thresholdKm),
    rtn_unit_vector: rtnUnitVector,
    delta_v_mps: Number(deltaVMps),
    lead_time_hours: Number(leadTimeHours),
  };
  if (constraints && Object.keys(constraints).length > 0) {
    payload.constraints = constraints;
  }
  return request("/api/maneuvers/simulate", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

/**
 * POST /api/assistant/explain
 */
export function askAerospaceAssistant({
  question,
  mode = "simple",
  event = null,
  provenance = null,
  maneuverAnalysis = null,
  simulation = null,
}) {
  return request("/api/assistant/explain", {
    method: "POST",
    body: JSON.stringify({
      question,
      mode,
      event,
      provenance,
      maneuver_analysis: maneuverAnalysis,
      simulation,
    }),
  });
}

/**
 * GET /api/history/runs
 */
export function listHistoricalRuns(limit = 50) {
  return request(`/api/history/runs?limit=${Number(limit)}`, { timeoutMs: 15_000 });
}

/**
 * GET /api/history/runs/:runId
 */
export function getHistoricalRun(runId) {
  return request(`/api/history/runs/${encodeURIComponent(runId)}`, { timeoutMs: 15_000 });
}

/**
 * GET /api/history/conjunctions?query=...&norad_id=...
 */
export function searchHistoricalConjunctions({ query = "", noradId = "", limit = 100 } = {}) {
  const params = new URLSearchParams({
    query,
    norad_id: noradId,
    limit: String(Number(limit)),
  });
  return request(`/api/history/conjunctions?${params}`, { timeoutMs: 15_000 });
}

/**
 * GET /api/orbits/positions?run_id=...&t_offset_hours=...
 */
export function getOrbitPositions({ runId, tOffsetHours = 0 }) {
  const params = new URLSearchParams({
    run_id: String(runId),
    t_offset_hours: String(Number(tOffsetHours)),
  });
  return request(`/api/orbits/positions?${params}`, { timeoutMs: 30_000 });
}

/**
 * GET /api/orbits/track?run_id=...&norad_id_a=...&norad_id_b=...
 * Read-only SGP4 arcs (1 orbital period, 30s steps) + TCA ±5 min separation (1s steps).
 */
export function getOrbitTrack({ runId, noradIdA, noradIdB, tcaIso = null, includeTracked = true }) {
  const params = new URLSearchParams({
    run_id: String(runId),
    norad_id_a: String(noradIdA),
    norad_id_b: String(noradIdB),
    include_tracked: String(Boolean(includeTracked)),
  });
  if (tcaIso) params.set("tca_iso", String(tcaIso));
  return request(`/api/orbits/track?${params}`, { timeoutMs: 30_000 });
}

/**
 * GET /api/history/compare?norad_id_a=...&norad_id_b=...
 */
export function comparePairAssessments({ noradIdA, noradIdB }) {
  const params = new URLSearchParams({
    norad_id_a: String(noradIdA),
    norad_id_b: String(noradIdB),
  });
  return request(`/api/history/compare?${params}`, { timeoutMs: 15_000 });
}

/**
 * GET /api/tles?group=...&use_sample_data=...
 * -> [{ name, norad_id, line1, line2 }]
 */
export function getTles({ group = "stations", useSampleData = false, useSnapshotData = false } = {}) {
  const params = new URLSearchParams({
    group,
    use_sample_data: String(Boolean(useSampleData)),
    use_snapshot_data: String(Boolean(useSnapshotData)),
  });
  return request(`/api/tles?${params}`, { timeoutMs: 30_000 });
}


export function listWatchlists() {
  return request("/api/watchlists", { timeoutMs: 15_000 });
}

export function createWatchlist(payload) {
  return request("/api/watchlists", {
    method: "POST",
    body: JSON.stringify(payload),
    timeoutMs: 15_000,
  });
}

export function updateWatchlist(watchlistId, payload) {
  return request(`/api/watchlists/${encodeURIComponent(watchlistId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
    timeoutMs: 15_000,
  });
}

export function deleteWatchlist(watchlistId) {
  return request(`/api/watchlists/${encodeURIComponent(watchlistId)}`, {
    method: "DELETE",
    timeoutMs: 15_000,
  });
}

export function runWatchlistNow(watchlistId) {
  return request(`/api/watchlists/${encodeURIComponent(watchlistId)}/run`, {
    method: "POST",
    timeoutMs: 90_000,
  });
}

export function listAlerts({ watchlistId = "", state = "" } = {}) {
  const params = new URLSearchParams();
  if (watchlistId) params.set("watchlist_id", watchlistId);
  if (state) params.set("state", state);
  const q = params.toString();
  return request(`/api/alerts${q ? `?${q}` : ""}`, { timeoutMs: 15_000 });
}

export function updateAlertState(alertId, state, note = "") {
  return request(`/api/alerts/${encodeURIComponent(alertId)}/state`, {
    method: "PATCH",
    body: JSON.stringify({ state, note: note || null }),
    timeoutMs: 15_000,
  });
}

export function listNotifications() {
  return request("/api/notifications", { timeoutMs: 15_000 });
}

export function getTelemetryStatus(
  { group = "stations", useSampleData = false, useSnapshotData = false } = {},
  options = {},
) {
  const params = new URLSearchParams({
    group,
    use_sample_data: String(Boolean(useSampleData)),
    use_snapshot_data: String(Boolean(useSnapshotData)),
  });
  return request(`/api/telemetry/status?${params.toString()}`, { timeoutMs: 10_000, ...options });
}

export function refreshTelemetry(
  { group = "stations", useSampleData = false, useSnapshotData = false, forceRefresh = true } = {},
  options = {},
) {
  const params = new URLSearchParams({
    group,
    use_sample_data: String(Boolean(useSampleData)),
    use_snapshot_data: String(Boolean(useSnapshotData)),
    force_refresh: String(Boolean(forceRefresh)),
  });
  return request(`/api/telemetry/refresh?${params.toString()}`, {
    method: "POST",
    timeoutMs: 25_000,
    ...options,
  });
}

export function getTelemetryCatalog(
  { group = "stations", useSampleData = false, useSnapshotData = false } = {},
  options = {},
) {
  const params = new URLSearchParams({
    group,
    use_sample_data: String(Boolean(useSampleData)),
    use_snapshot_data: String(Boolean(useSnapshotData)),
  });
  return request(`/api/telemetry/catalog?${params.toString()}`, { timeoutMs: 20_000, ...options });
}
