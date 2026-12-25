import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, AlertTriangle, ArrowDownRight, Compass, Database, GitCompare, ShieldAlert, X } from "lucide-react";

import { analyzeManeuvers, comparePairAssessments } from "../api";
import { fmt, isoStamp, isoTime, riskInt, sev } from "../constants";

/**
 * Mirrors backend/app/risk_scoring.py so the drawer can show *why* an event
 * scored what it did, rather than just the final number:
 *
 *   risk = 70% * clamp(1 - miss / threshold)  +  30% * clamp(relVel / 15)
 *
 * RISK_VELOCITY_REFERENCE_KMPS = 15.0 in backend/app/config.py.
 */
const VELOCITY_REFERENCE_KMPS = 15.0;
const DISTANCE_WEIGHT = 0.7;
const VELOCITY_WEIGHT = 0.3;

function breakdown(event, thresholdKm) {
  const clamp = (v) => Math.max(0, Math.min(1, v));
  const distanceComponent = thresholdKm > 0 ? clamp(1 - event.miss_distance_km / thresholdKm) : 0;
  const velocityComponent = clamp(event.relative_velocity_kmps / VELOCITY_REFERENCE_KMPS);
  return {
    distanceComponent,
    velocityComponent,
    distanceContribution: DISTANCE_WEIGHT * distanceComponent * 100,
    velocityContribution: VELOCITY_WEIGHT * velocityComponent * 100,
  };
}

export default function FlightDrawer({ event, thresholdKm, runId, runContext, onClose, pushToast }) {
  const [maneuverObject, setManeuverObject] = useState("A");
  const [maneuverResult, setManeuverResult] = useState(null);
  const [maneuverLoading, setManeuverLoading] = useState(false);
  const [maneuverError, setManeuverError] = useState(null);
  const [pairHistory, setPairHistory] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Reset per-event analysis state when switching events
  useEffect(() => {
    setManeuverResult(null);
    setManeuverError(null);
    setPairHistory(null);
    setManeuverObject("A");
  }, [event?.norad_id_a, event?.norad_id_b, runId]);

  // Close on Escape, and lock background scroll while the drawer is open.
  useEffect(() => {
    if (!event) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [event, onClose]);

  const handleAnalyzeManeuvers = async () => {
    if (!event) return;
    setManeuverLoading(true);
    setManeuverError(null);
    try {
      const res = await analyzeManeuvers({
        runId: runId ?? event.run_id ?? null,
        noradIdA: event.norad_id_a,
        noradIdB: event.norad_id_b,
        maneuverObject,
        group: runContext?.group ?? "stations",
        useSampleData: runContext?.useSampleData ?? event.provenance?.mode === "SAMPLE",
        windowHours: runContext?.windowHours ?? event.provenance?.forecast_horizon_hours ?? 72,
        stepSeconds: runContext?.stepSeconds ?? 60,
        thresholdKm,
      });
      setManeuverResult(res);
      pushToast?.({
        tone: "success",
        title: "MANEUVER ANALYSIS COMPLETE",
        message: `Evaluated ${res.candidates.length} candidate directions for ${res.maneuvering_object_name}.`,
      });
    } catch (error) {
      setManeuverError(error.message);
      pushToast?.({ tone: "error", title: "MANEUVER ANALYSIS FAILED", message: error.message });
    } finally {
      setManeuverLoading(false);
    }
  };

  const handleLoadPairHistory = async () => {
    if (!event) return;
    setHistoryLoading(true);
    try {
      const res = await comparePairAssessments({
        noradIdA: event.norad_id_a,
        noradIdB: event.norad_id_b,
      });
      setPairHistory(res);
    } catch (error) {
      pushToast?.({ tone: "error", title: "HISTORY LOOKUP FAILED", message: error.message });
    } finally {
      setHistoryLoading(false);
    }
  };

  const prob = event?.probability;
  const prov = event?.provenance;

  return (
    <AnimatePresence>
      {event ? (
        <motion.div
          className="drawer-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={onClose}
        >
          <motion.aside
            className="flight-drawer"
            role="dialog"
            aria-modal="true"
            aria-label="Conjunction flight analysis"
            onClick={(e) => e.stopPropagation()}
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 280, damping: 30 }}
          >
            <button className="drawer-close" onClick={onClose} aria-label="Close flight analysis">
              <X size={17} />
            </button>

            <div className="drawer-kicker">
              FLIGHT ANALYSIS / {event.norad_id_a}-{event.norad_id_b}
            </div>

            <div className="drawer-title">
              <div>
                <h2>Conjunction Detail</h2>
                <p>Two-body proximity assessment</p>
              </div>
              <span className={`threat-pill ${sev(event.urgency)}`}>
                <i /> {event.urgency} RISK
              </span>
            </div>

            <div className="drawer-pair">
              <div>
                <small>PRIMARY OBJECT</small>
                <b>{event.object_a}</b>
                <span>NORAD {event.norad_id_a}</span>
              </div>
              <ArrowDownRight size={19} />
              <div>
                <small>THREAT OBJECT</small>
                <b>{event.object_b}</b>
                <span>NORAD {event.norad_id_b}</span>
              </div>
            </div>

            <div className="drawer-metrics">
              <span>
                <small>MISS DISTANCE</small>
                <b className={event.urgency === "Critical" ? "critical-text" : ""}>
                  {fmt(event.miss_distance_km)} KM
                </b>
              </span>
              <span>
                <small>RELATIVE VELOCITY</small>
                <b>{fmt(event.relative_velocity_kmps)} KM/S</b>
              </span>
              <span>
                <small>TIME TO TCA</small>
                <b>{fmt(event.time_to_closest_approach_hours, 1)} HOURS</b>
              </span>
              <span>
                <small>RISK SCORE</small>
                <b>{riskInt(event.risk_score)} / 100</b>
              </span>
              <span>
                <small>CLOSEST APPROACH (UTC)</small>
                <b>{isoStamp(event.closest_approach_iso)}</b>
              </span>
              <span>
                <small>SCREENING THRESHOLD</small>
                <b>{thresholdKm} KM</b>
              </span>
            </div>

            <RiskBreakdown event={event} thresholdKm={thresholdKm} />

            <ProbabilitySection prob={prob} />

            <ProvenanceSection prov={prov} />

            <ManeuverSection
              event={event}
              maneuverObject={maneuverObject}
              setManeuverObject={setManeuverObject}
              maneuverLoading={maneuverLoading}
              maneuverError={maneuverError}
              maneuverResult={maneuverResult}
              onAnalyze={handleAnalyzeManeuvers}
            />

            <PairHistorySection
              pairHistory={pairHistory}
              loading={historyLoading}
              onLoad={handleLoadPairHistory}
            />

            <div className="advisory">
              <AlertTriangle size={17} />
              <span>
                <b>AVOIDANCE ADVISORY</b>
                <small>
                  {event.urgency === "Critical"
                    ? `Closest approach in ${fmt(event.time_to_closest_approach_hours, 1)} h at ${fmt(
                        event.miss_distance_km,
                      )} km. Inside the ${thresholdKm} km screening threshold — recommend operator review and a conjunction data message request.`
                    : `Closest approach at ${fmt(event.miss_distance_km)} km, ${fmt(
                        event.time_to_closest_approach_hours,
                        1,
                      )} h out. Within the ${thresholdKm} km screening threshold — monitor; no immediate manoeuvre indicated.`}
                </small>
              </span>
            </div>
          </motion.aside>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

function RiskBreakdown({ event, thresholdKm }) {
  const b = breakdown(event, thresholdKm);
  const rows = [
    {
      label: "PROXIMITY COMPONENT",
      weight: "70%",
      detail: `1 − ${fmt(event.miss_distance_km)} / ${thresholdKm} = ${b.distanceComponent.toFixed(3)}`,
      contribution: b.distanceContribution,
      accent: "var(--red)",
    },
    {
      label: "VELOCITY COMPONENT",
      weight: "30%",
      detail: `${fmt(event.relative_velocity_kmps)} / ${VELOCITY_REFERENCE_KMPS} = ${b.velocityComponent.toFixed(3)}`,
      contribution: b.velocityContribution,
      accent: "var(--amber)",
    },
  ];

  return (
    <div className="drawer-chart" style={{ marginBottom: 17 }}>
      <div>
        <span>RISK SCORE BREAKDOWN</span>
        <b>{riskInt(event.risk_score)} / 100</b>
      </div>
      <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 11 }}>
        {rows.map((row) => (
          <div key={row.label}>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                color: "#91a19a",
                font: "8px 'Courier New',monospace",
                letterSpacing: ".1em",
              }}
            >
              <span>
                {row.label} <span style={{ color: "#66736e" }}>×{row.weight}</span>
              </span>
              <span style={{ color: "#dce6e0" }}>+{row.contribution.toFixed(1)}</span>
            </div>
            <div style={{ height: 3, background: "#262e2b", marginTop: 6 }}>
              <motion.div
                style={{ height: "100%", background: row.accent }}
                initial={{ width: 0 }}
                animate={{ width: `${row.contribution}%` }}
                transition={{ duration: 0.5 }}
              />
            </div>
            <div style={{ marginTop: 5, color: "#61716a", font: "8px 'Courier New',monospace" }}>{row.detail}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function ProbabilitySection({ prob }) {
  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <ShieldAlert size={13} /> COLLISION PROBABILITY (Pc) & UNCERTAINTY
        </span>
        <b className={prob?.collision_probability != null ? "cyan-text" : "amber-text"}>
          {prob?.collision_probability != null ? prob.collision_probability.toExponential(3) : "UNAVAILABLE"}
        </b>
      </div>
      {prob ? (
        <>
          <div className="drawer-kv-grid">
            <div>
              <small>UNCERTAINTY STATUS</small>
              <b>{prob.uncertainty_status}</b>
            </div>
            <div>
              <small>METHODOLOGY</small>
              <b>{prob.calculation_method}</b>
            </div>
            <div>
              <small>COVARIANCE SOURCE</small>
              <b>{prob.covariance_source}</b>
            </div>
            <div>
              <small>ASSUMED SIGMA</small>
              <b>{prob.assumed_sigma_km != null ? `${prob.assumed_sigma_km} km` : "None (Not Substituted)"}</b>
            </div>
            <div>
              <small>HARD-BODY RADIUS</small>
              <b>
                {prob.combined_hard_body_radius_m != null ? `${prob.combined_hard_body_radius_m} m` : "Unavailable"} (
                {prob.hard_body_radius_source})
              </b>
            </div>
            <div>
              <small>CONFIDENCE LEVEL</small>
              <b>{prob.confidence_level}</b>
            </div>
          </div>
          {prob.limitations?.length ? (
            <ul className="drawer-limitations">
              {prob.limitations.map((lim, i) => (
                <li key={i}>{lim}</li>
              ))}
            </ul>
          ) : null}
        </>
      ) : (
        <p className="drawer-muted">No probability assessment attached to this event.</p>
      )}
    </div>
  );
}

function ProvenanceSection({ prov }) {
  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <Database size={13} /> DATA PROVENANCE & QUALITY
        </span>
        <b className={prov?.is_stale_tle ? "amber-text" : "green-text"}>
          {prov?.data_quality_status ?? "UNKNOWN"}
        </b>
      </div>
      {prov ? (
        <div className="drawer-kv-grid">
          <div>
            <small>MODE / SOURCE</small>
            <b>
              {prov.mode} ({prov.data_source})
            </b>
          </div>
          <div>
            <small>FORECAST HORIZON</small>
            <b>{prov.forecast_horizon_hours} HOURS</b>
          </div>
          <div>
            <small>TLE EPOCH A</small>
            <b>{prov.tle_epoch_a_iso ? isoStamp(prov.tle_epoch_a_iso) : "UNAVAILABLE"}</b>
          </div>
          <div>
            <small>TLE AGE A</small>
            <b className={prov.is_stale_tle ? "amber-text" : ""}>
              {prov.tle_age_a_hours != null ? `${fmt(prov.tle_age_a_hours, 1)} h` : "UNAVAILABLE"}
            </b>
          </div>
          <div>
            <small>TLE EPOCH B</small>
            <b>{prov.tle_epoch_b_iso ? isoStamp(prov.tle_epoch_b_iso) : "UNAVAILABLE"}</b>
          </div>
          <div>
            <small>TLE AGE B</small>
            <b className={prov.is_stale_tle ? "amber-text" : ""}>
              {prov.tle_age_b_hours != null ? `${fmt(prov.tle_age_b_hours, 1)} h` : "UNAVAILABLE"}
            </b>
          </div>
          <div>
            <small>RETRIEVAL TIMESTAMP</small>
            <b>{prov.tle_retrieved_at_iso ? isoStamp(prov.tle_retrieved_at_iso) : "UNAVAILABLE"}</b>
          </div>
        </div>
      ) : (
        <p className="drawer-muted">No provenance metadata attached to this event.</p>
      )}
    </div>
  );
}

function ManeuverSection({
  event,
  maneuverObject,
  setManeuverObject,
  maneuverLoading,
  maneuverError,
  maneuverResult,
  onAnalyze,
}) {
  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <Compass size={13} /> AVOIDANCE MANEUVER ENGINE
        </span>
        <b>RTN / ENCKE J2</b>
      </div>

      <div className="maneuver-controls">
        <label>
          MANEUVERING OBJECT
          <select value={maneuverObject} onChange={(e) => setManeuverObject(e.target.value)} disabled={maneuverLoading}>
            <option value="A">
              A: {event.object_a} ({event.norad_id_a})
            </option>
            <option value="B">
              B: {event.object_b} ({event.norad_id_b})
            </option>
          </select>
        </label>
        <button className="history-action-btn" onClick={onAnalyze} disabled={maneuverLoading}>
          {maneuverLoading ? (
            <>
              <Activity className="spin" size={12} /> PROPAGATING...
            </>
          ) : (
            "ANALYZE AVOIDANCE MANEUVERS"
          )}
        </button>
      </div>

      {maneuverError ? <p className="drawer-error">{maneuverError}</p> : null}

      {maneuverResult ? (
        <div className="maneuver-results">
          <p className="drawer-muted" style={{ marginBottom: 10 }}>
            {maneuverResult.notes?.[0]}
          </p>
          {maneuverResult.candidates.map((cand) => (
            <div key={cand.candidate_id} className="maneuver-card">
              <div className="maneuver-card-head">
                <b>{cand.maneuver_type}</b>
                <span className={`feasibility-pill ${cand.feasibility_status === "MATHEMATICALLY_EVALUATED_ONLY" ? "ok" : "warn"}`}>
                  {cand.feasibility_status}
                </span>
              </div>
              <div className="maneuver-card-grid">
                <span>
                  <small>DIRECTION</small>
                  <b>{cand.recommended_direction}</b>
                </span>
                <span>
                  <small>EXECUTION TIME</small>
                  <b>
                    {isoTime(cand.execution_time_iso)}Z (-{cand.lead_time_hours}h)
                  </b>
                </span>
                <span>
                  <small>DELTA-V</small>
                  <b>{cand.delta_v_mps} m/s</b>
                </span>
                <span>
                  <small>ORIG -&gt; POST MISS</small>
                  <b>
                    {fmt(cand.original_miss_distance_km, 2)} -&gt; {fmt(cand.predicted_miss_distance_km, 2)} km
                  </b>
                </span>
                <span>
                  <small>RISK REDUCTION</small>
                  <b>
                    {cand.risk_reduction >= 0 ? `-${cand.risk_reduction}` : `+${Math.abs(cand.risk_reduction)}`} pts
                  </b>
                </span>
                <span>
                  <small>POST-MANEUVER PC</small>
                  <b>{cand.post_maneuver_pc != null ? cand.post_maneuver_pc.toExponential(2) : "UNAVAILABLE"}</b>
                </span>
                <span>
                  <small>SECONDARY CONJ.</small>
                  <b className={cand.secondary_conjunctions.length ? "critical-text" : "green-text"}>
                    {cand.secondary_conjunctions.length}
                  </b>
                </span>
              </div>
              {cand.secondary_conjunctions.length ? (
                <div className="secondary-list">
                  {cand.secondary_conjunctions.map((sec) => (
                    <small key={sec.norad_id}>
                      Secondary: {sec.object_name} ({sec.norad_id}) @ {fmt(sec.miss_distance_km, 2)} km
                    </small>
                  ))}
                </div>
              ) : null}
              <small className="maneuver-method">Method: {cand.calculation_method}</small>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function PairHistorySection({ pairHistory, loading, onLoad }) {
  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <GitCompare size={13} /> HISTORICAL PAIR EVOLUTION
        </span>
        <button className="history-action-btn secondary" onClick={onLoad} disabled={loading}>
          {loading ? "LOADING..." : "LOAD HISTORY"}
        </button>
      </div>
      {pairHistory ? (
        pairHistory.assessments.length ? (
          <div className="pair-history-list">
            {pairHistory.assessments.map((pt) => (
              <div key={pt.run_id} className="pair-history-row">
                <span>{isoStamp(pt.generated_at_iso)}</span>
                <span>{pt.mode}</span>
                <b>{fmt(pt.miss_distance_km, 3)} km</b>
                <span>Risk {riskInt(pt.risk_score)}</span>
              </div>
            ))}
          </div>
        ) : (
          <p className="drawer-muted">No prior assessments recorded for this pair.</p>
        )
      ) : (
        <p className="drawer-muted">Load historical assessments to track miss distance and TCA changes.</p>
      )}
    </div>
  );
}
