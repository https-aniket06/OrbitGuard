import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, AlertTriangle, ArrowDownRight, Bot, Compass, Database, GitCompare, Pause, Play, RotateCcw, ShieldAlert, X } from "lucide-react";

import { analyzeManeuvers, askAerospaceAssistant, comparePairAssessments, evaluateCdm, simulateManeuver } from "../api";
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
  const [simResult, setSimResult] = useState(null);
  const [simLoading, setSimLoading] = useState(false);
  const [lastConstraints, setLastConstraints] = useState(null);
  const [pairHistory, setPairHistory] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  // Reset per-event analysis state when switching events
  useEffect(() => {
    setManeuverResult(null);
    setManeuverError(null);
    setSimResult(null);
    setLastConstraints(null);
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

  const handleAnalyzeManeuvers = async (constraints = null) => {
    if (!event) return;
    setManeuverLoading(true);
    setManeuverError(null);
    setSimResult(null);
    setLastConstraints(constraints);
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
        constraints,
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

  const handleSimulateCandidate = async (cand) => {
    if (!event) return;
    setSimLoading(true);
    try {
      const res = await simulateManeuver({
        runId: runId ?? event.run_id ?? null,
        noradIdA: event.norad_id_a,
        noradIdB: event.norad_id_b,
        maneuverObject,
        group: runContext?.group ?? "stations",
        useSampleData: runContext?.useSampleData ?? event.provenance?.mode === "SAMPLE",
        windowHours: runContext?.windowHours ?? event.provenance?.forecast_horizon_hours ?? 72,
        stepSeconds: runContext?.stepSeconds ?? 60,
        thresholdKm,
        rtnUnitVector: cand.rtn_unit_vector,
        deltaVMps: cand.delta_v_mps,
        leadTimeHours: cand.lead_time_hours,
        constraints: lastConstraints,
      });
      setSimResult(res);
    } catch (error) {
      pushToast?.({ tone: "error", title: "SIMULATION FAILED", message: error.message });
    } finally {
      setSimLoading(false);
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

            <CdmInputSection pushToast={pushToast} />

            <ProvenanceSection prov={prov} event={event} />

            <ManeuverSection
              event={event}
              maneuverObject={maneuverObject}
              setManeuverObject={setManeuverObject}
              maneuverLoading={maneuverLoading}
              maneuverError={maneuverError}
              maneuverResult={maneuverResult}
              onAnalyze={handleAnalyzeManeuvers}
              onSimulate={handleSimulateCandidate}
              simLoading={simLoading}
              simResult={simResult}
            />

            <AssistantSection
              event={event}
              maneuverResult={maneuverResult}
              simResult={simResult}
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
              <b className={prob.hard_body_radius_is_assumed ? "amber-text" : ""}>
                {prob.combined_hard_body_radius_m != null
                  ? `${prob.combined_hard_body_radius_m} m [${prob.hard_body_radius_is_assumed ? "ASSUMED" : "SUPPLIED"}]`
                  : "Unavailable"}{" "}
                ({prob.hard_body_radius_source}
                {prob.hard_body_radius_convention ? ` · ${prob.hard_body_radius_convention}` : ""})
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

function CdmInputSection({ pushToast }) {
  const [open, setOpen] = useState(false);
  const [cdmText, setCdmText] = useState("");
  const [hbrMeters, setHbrMeters] = useState("");
  const [allowAssumedHbr, setAllowAssumedHbr] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const handleFile = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setCdmText(String(reader.result || ""));
    reader.readAsText(file);
  };

  const handleEvaluate = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await evaluateCdm({
        cdmContent: cdmText,
        hardBodyRadiusM: hbrMeters ? Number(hbrMeters) : null,
        allowAssumedHbr,
      });
      setResult(res);
      pushToast?.({
        tone: res.probability?.collision_probability != null ? "success" : "warn",
        title: "CDM EVALUATED",
        message:
          res.probability?.collision_probability != null
            ? `Pc = ${res.probability.collision_probability.toExponential(3)} (${res.reference_frame})`
            : "CDM parsed; Pc unavailable (missing covariance or HBR).",
      });
    } catch (err) {
      setError(err.message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <ShieldAlert size={13} /> CCSDS CDM COVARIANCE INPUT
        </span>
        <button className="history-action-btn secondary" onClick={() => setOpen((o) => !o)}>
          {open ? "HIDE CDM" : "UPLOAD / PASTE CDM"}
        </button>
      </div>

      {open ? (
        <div className="cdm-panel">
          <input type="file" accept=".cdm,.txt,.kvn,.xml" onChange={handleFile} className="cdm-file-input" />
          <textarea
            className="cdm-textarea"
            rows={5}
            placeholder="Paste CCSDS CDM (KVN or XML) with TCA, OBJECT1/OBJECT2 state vectors, and CR_R/CT_R/CT_T/CN_R/CN_T/CN_N covariance..."
            value={cdmText}
            onChange={(e) => setCdmText(e.target.value)}
          />
          <div className="cdm-options">
            <input
              type="number"
              min="0.1"
              step="0.5"
              placeholder="Combined HBR (m) optional"
              value={hbrMeters}
              onChange={(e) => setHbrMeters(e.target.value)}
            />
            <label className="cdm-check">
              <input
                type="checkbox"
                checked={allowAssumedHbr}
                onChange={(e) => setAllowAssumedHbr(e.target.checked)}
              />
              Allow 10m assumed HBR if missing
            </label>
            <button className="history-action-btn" onClick={handleEvaluate} disabled={loading || !cdmText.trim()}>
              {loading ? "EVALUATING..." : "VALIDATE & COMPUTE Pc"}
            </button>
          </div>
          {error ? <p className="drawer-error">{error}</p> : null}
          {result ? (
            <div className="cdm-result">
              <div className="drawer-kv-grid">
                <div>
                  <small>OBJECTS ({result.format})</small>
                  <b>
                    {result.object1_name} ({result.object1_id}) × {result.object2_name} ({result.object2_id})
                  </b>
                </div>
                <div>
                  <small>TCA / FRAME</small>
                  <b>
                    {result.tca_iso} ({result.reference_frame})
                  </b>
                </div>
                <div>
                  <small>CDM MISS / REL VEL</small>
                  <b>
                    {fmt(result.miss_distance_km, 3)} km · {fmt(result.relative_velocity_kmps, 3)} km/s
                  </b>
                </div>
                <div>
                  <small>COLLISION PROBABILITY (Pc)</small>
                  <b className={result.probability?.collision_probability != null ? "cyan-text" : "amber-text"}>
                    {result.probability?.collision_probability != null
                      ? result.probability.collision_probability.toExponential(3)
                      : "UNAVAILABLE"}
                  </b>
                </div>
              </div>
              <small className="maneuver-method">{result.parser_note}</small>
            </div>
          ) : null}
        </div>
      ) : (
        <p className="drawer-muted">
          Upload or paste a CCSDS CDM (KVN or XML) to compute 2D B-plane Pc from real RTN covariances.
        </p>
      )}
    </div>
  );
}

function ProvenanceSection({ prov, event }) {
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
          <div>
            <small>HISTORICAL TREND</small>
            <b>{event?.trend_status ?? "NEWLY_DETECTED"}</b>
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
  onSimulate,
  simLoading,
  simResult,
}) {
  const [showConstraints, setShowConstraints] = useState(false);
  const [massKg, setMassKg] = useState("");
  const [propKg, setPropKg] = useState("");
  const [ispS, setIspS] = useState("");
  const [maxDv, setMaxDv] = useState("");

  const submitAnalysis = () => {
    const constraints = {};
    if (massKg && Number(massKg) > 0) constraints.spacecraft_mass_kg = Number(massKg);
    if (propKg !== "" && Number(propKg) >= 0) constraints.available_propellant_kg = Number(propKg);
    if (ispS && Number(ispS) > 0) constraints.thruster_isp_s = Number(ispS);
    if (maxDv && Number(maxDv) > 0) constraints.max_delta_v_mps = Number(maxDv);
    onAnalyze(Object.keys(constraints).length ? constraints : null);
  };

  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <Compass size={13} /> AVOIDANCE MANEUVER ENGINE
        </span>
        <button className="history-action-btn secondary" onClick={() => setShowConstraints((s) => !s)}>
          {showConstraints ? "HIDE CONSTRAINTS" : "SPACECRAFT CONSTRAINTS"}
        </button>
      </div>

      {showConstraints ? (
        <div className="constraints-grid">
          <input type="number" min="1" placeholder="Wet Mass (kg)" value={massKg} onChange={(e) => setMassKg(e.target.value)} />
          <input type="number" min="0" step="0.1" placeholder="Avail. Propellant (kg)" value={propKg} onChange={(e) => setPropKg(e.target.value)} />
          <input type="number" min="1" placeholder="Thruster Isp (s)" value={ispS} onChange={(e) => setIspS(e.target.value)} />
          <input type="number" min="0.05" step="0.1" placeholder="Max Delta-V (m/s)" value={maxDv} onChange={(e) => setMaxDv(e.target.value)} />
        </div>
      ) : null}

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
        <button className="history-action-btn" onClick={submitAnalysis} disabled={maneuverLoading}>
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
                  <small>DELTA-V / PROP.</small>
                  <b>
                    {cand.delta_v_mps} m/s
                    {cand.estimated_propellant_kg != null ? ` (~${cand.estimated_propellant_kg} kg)` : ""}
                  </b>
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
              {cand.constraint_violations?.length ? (
                <div className="secondary-list">
                  {cand.constraint_violations.map((v, idx) => (
                    <small key={idx}>Constraint Violation: {v}</small>
                  ))}
                </div>
              ) : null}
              <small className="maneuver-method">
                Status: {cand.operational_feasibility} · {cand.calculation_method}
              </small>
              <div style={{ marginTop: 8 }}>
                <button
                  className="history-action-btn secondary"
                  onClick={() => onSimulate?.(cand)}
                  disabled={simLoading}
                >
                  {simLoading ? "SIMULATING..." : "SIMULATE TRAJECTORY"}
                </button>
              </div>
            </div>
          ))}
          {simResult ? <ManeuverSimulationPanel sim={simResult} /> : null}
        </div>
      ) : null}
    </div>
  );
}

function ManeuverSimulationPanel({ sim }) {
  const n = sim.t_offsets_hours.length;
  const [stepIdx, setStepIdx] = useState(Math.max(0, Math.floor(n * 0.7)));
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    setStepIdx(Math.max(0, Math.floor(n * 0.7)));
    setPlaying(false);
  }, [sim.execution_time_iso, n]);

  useEffect(() => {
    if (!playing || n === 0) return;
    const timer = setInterval(() => {
      setStepIdx((prev) => (prev + 1 >= n ? 0 : prev + 1));
    }, 90);
    return () => clearInterval(timer);
  }, [playing, n]);

  const idx = Math.min(stepIdx, Math.max(0, n - 1));
  const curBaseSep = sim.baseline_separations_km[idx] ?? 0;
  const curPostSep = sim.post_separations_km[idx] ?? 0;

  // Build SVG separation curve (x = index, y = separation km)
  const W = 420;
  const H = 130;
  const PAD = 22;
  const maxSep = Math.max(...sim.baseline_separations_km, ...sim.post_separations_km, 1);
  const px = (i) => PAD + (n > 1 ? (i / (n - 1)) * (W - 2 * PAD) : 0);
  const py = (km) => H - PAD - (km / maxSep) * (H - 2 * PAD);
  const basePath = sim.baseline_separations_km.map((v, i) => `${i === 0 ? "M" : "L"}${px(i).toFixed(1)},${py(v).toFixed(1)}`).join(" ");
  const postPath = sim.post_separations_km.map((v, i) => `${i === 0 ? "M" : "L"}${px(i).toFixed(1)},${py(v).toFixed(1)}`).join(" ");

  return (
    <div className="sim-panel">
      <div className="drawer-section-head">
        <span>INTERACTIVE AVOIDANCE SIMULATION ({sim.burn_model})</span>
        <b>ΔV {sim.delta_v_mps} m/s</b>
      </div>

      <div className="drawer-kv-grid">
        <div>
          <small>ORIG -&gt; POST MISS (DETERMINISTIC)</small>
          <b>
            {fmt(sim.original_miss_distance_km, 3)} -&gt; {fmt(sim.predicted_miss_distance_km, 3)} km
          </b>
        </div>
        <div>
          <small>ORIG -&gt; POST Pc (PROBABILISTIC)</small>
          <b>
            {sim.original_pc != null ? sim.original_pc.toExponential(2) : "UNAVAILABLE"} -&gt;{" "}
            {sim.post_maneuver_pc != null ? sim.post_maneuver_pc.toExponential(2) : "UNAVAILABLE"}
          </b>
        </div>
        <div>
          <small>EXECUTION / MODEL</small>
          <b>
            T+{sim.execution_offset_hours}h · {sim.burn_duration_seconds != null ? `${sim.burn_duration_seconds}s finite` : "impulsive"}
          </b>
        </div>
        <div>
          <small>TIME @ T+{fmt(sim.t_offsets_hours[idx], 2)}h</small>
          <b>
            Base {fmt(curBaseSep, 2)} km | Post {fmt(curPostSep, 2)} km
          </b>
        </div>
      </div>

      <svg className="sim-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Baseline vs post-maneuver separation">
        <path d={basePath} fill="none" stroke="#e54657" strokeWidth="1.5" strokeDasharray="4 3" />
        <path d={postPath} fill="none" stroke="#98d9d1" strokeWidth="2" />
        <line x1={px(idx)} x2={px(idx)} y1={PAD / 2} y2={H - PAD} stroke="#d7a33d" strokeWidth="1" />
        <circle cx={px(idx)} cy={py(curBaseSep)} r="3.5" fill="#e54657" />
        <circle cx={px(idx)} cy={py(curPostSep)} r="3.5" fill="#98d9d1" />
        <text x={PAD} y={13} className="view-axis-label" fill="#98d9d1">
          CYAN: POST-MANEUVER | RED DASHED: BASELINE (MAX {fmt(maxSep, 0)} KM)
        </text>
      </svg>

      <div className="sim-controls">
        <button className="history-action-btn secondary" onClick={() => setPlaying((p) => !p)}>
          {playing ? <Pause size={12} /> : <Play size={12} />} {playing ? "PAUSE" : "PLAY"}
        </button>
        <button
          className="history-action-btn secondary"
          onClick={() => {
            setPlaying(false);
            setStepIdx(0);
          }}
        >
          <RotateCcw size={12} /> RESET
        </button>
        <input
          type="range"
          min="0"
          max={Math.max(0, n - 1)}
          value={idx}
          onChange={(e) => {
            setPlaying(false);
            setStepIdx(Number(e.target.value));
          }}
        />
      </div>
      <small className="maneuver-method">
        {sim.deterministic_outcome} · {sim.propagation_model}. {sim.limitations?.[0]}
      </small>
    </div>
  );
}

function AssistantSection({ event, maneuverResult, simResult }) {
  const [mode, setMode] = useState("simple");
  const [question, setQuestion] = useState("Explain this conjunction event and why Pc is or is not available.");
  const [loading, setLoading] = useState(false);
  const [reply, setReply] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setReply(null);
    setError(null);
  }, [event?.norad_id_a, event?.norad_id_b]);

  const handleAsk = async (customQ) => {
    const q = (customQ ?? question).trim();
    if (!q) return;
    setLoading(true);
    setError(null);
    try {
      const res = await askAerospaceAssistant({
        question: q,
        mode,
        event,
        provenance: null,
        maneuverAnalysis: maneuverResult,
        simulation: simResult,
      });
      setReply(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="drawer-section">
      <div className="drawer-section-head">
        <span>
          <Bot size={13} /> AEROSPACE AI ASSISTANT (GROUNDED)
        </span>
        <div className="ai-mode-pills">
          <button className={mode === "simple" ? "active" : ""} onClick={() => setMode("simple")}>
            SIMPLE
          </button>
          <button className={mode === "technical" ? "active" : ""} onClick={() => setMode("technical")}>
            TECHNICAL
          </button>
        </div>
      </div>

      <div className="ai-quick-prompts">
        <button className="history-action-btn secondary" onClick={() => handleAsk("Explain this conjunction event, risk score, and Pc.")}>
          EXPLAIN EVENT
        </button>
        <button className="history-action-btn secondary" onClick={() => handleAsk("Explain the maneuver options and limitations.")}>
          EXPLAIN MANEUVER
        </button>
      </div>

      <div className="ai-input-row">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about TCA, Pc, TLE age, or maneuvers..."
        />
        <button className="history-action-btn" onClick={() => handleAsk()} disabled={loading}>
          {loading ? "ANALYZING..." : "ASK AI"}
        </button>
      </div>

      {error ? <p className="drawer-error">{error}</p> : null}
      {reply ? (
        <div className="ai-reply">
          <pre>{reply.answer}</pre>
          <small className="maneuver-method">
            Grounded in: {reply.grounded_fields?.join(", ") || "none"} · {reply.disclaimers?.[0]}
          </small>
        </div>
      ) : (
        <p className="drawer-muted">
          Explains real backend outputs only; missing covariance or Pc remains UNAVAILABLE.
        </p>
      )}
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
