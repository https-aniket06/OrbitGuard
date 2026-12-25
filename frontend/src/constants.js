/**
 * Shared constants + small pure helpers.
 *
 * The important thing here is CATALOG_GROUPS: the design's dropdown showed
 * human labels ("Space Stations"), but the backend forwards `group` straight
 * into CelesTrak's `gp.php?GROUP=` query. So each option carries both a
 * display `label` and the real CelesTrak slug in `value`.
 */

export const CATALOG_GROUPS = [
  {
    label: "Space Stations",
    value: "stations",
    hint: "ISS + CSS complexes, screened against COSMOS 2251 debris. Small and fast.",
  },
  {
    label: "Active Satellites",
    value: "active",
    hint: "Full active-payload catalog (truncated to MAX_OBJECTS_PER_RUN).",
  },
  { label: "Starlink", value: "starlink", hint: "Starlink constellation." },
  { label: "Weather", value: "weather", hint: "Weather / meteorological satellites." },
  {
    label: "COSMOS 2251 Debris",
    value: "cosmos-2251-debris",
    hint: "Debris cloud from the 2009 Iridium 33 collision.",
  },
  {
    label: "FENGYUN 1C Debris",
    value: "fengyun-1c-debris",
    hint: "Debris cloud from the 2007 Chinese ASAT test.",
  },
  {
    label: "Launched Last 30 Days",
    value: "last-30-days",
    hint: "Recently launched objects with fresh elements.",
  },
];

/** Urgency values the backend's risk_scoring._urgency_label() can emit. */
export const URGENCY_FILTERS = ["All", "Critical", "High", "Moderate", "Low"];

/** Matches the design's three-way step selector. */
export const STEP_OPTIONS = [10, 30, 60];

export const PROJECTION_VIEWS = ["Radar View", "Risk Matrix", "Altitude Profile"];

/** Backend urgency label -> CSS modifier class. */
export const sev = (urgency) => String(urgency || "low").toLowerCase();

/**
 * The backend rounds risk_score to 1dp (e.g. 54.6), but the design renders it
 * as a bare integer. Round for display without lying about the underlying value.
 */
export const riskInt = (score) => Math.round(Number(score) || 0);

export const fmt = (value, digits = 2) => {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits) : "—";
};

/** "2026-09-16T18:42:00+00:00" -> "18:42:00" */
export const isoTime = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "--:--:--" : d.toISOString().slice(11, 19);
};

/** "2026-09-16T18:42:00+00:00" -> "2026-09-16 18:42:00Z" */
export const isoStamp = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : `${d.toISOString().slice(0, 19).replace("T", " ")}Z`;
};

/** Stable React key for an event (a NORAD pair is unique within a run). */
export const eventKey = (event) => `${event.norad_id_a}-${event.norad_id_b}`;

/**
 * KPI aggregates derived from a screening response.
 *
 * Note on "Critical Threats (<6h)": the backend labels urgency purely by time
 * to closest approach — Critical is `hours_to_ca < 6` — so counting
 * urgency === "Critical" *is* the "<6h" count. No second rule needed.
 */
export function deriveMetrics(events, objectsTracked) {
  const list = Array.isArray(events) ? events : [];
  return {
    objectsTracked: objectsTracked ?? 0,
    criticalCount: list.filter((e) => e.urgency === "Critical").length,
    highCount: list.filter((e) => e.urgency === "High").length,
    peakRisk: list.length ? Math.max(...list.map((e) => Number(e.risk_score) || 0)) : null,
    closestMiss: list.length
      ? Math.min(...list.map((e) => Number(e.miss_distance_km) || Infinity))
      : null,
    total: list.length,
  };
}
