import { useCallback, useEffect, useState } from "react";
import { ArrowDownRight, Clock, Database, GitCompare, History, RefreshCw, Search, ShieldAlert } from "lucide-react";

import {
  comparePairAssessments,
  getHistoricalRun,
  listHistoricalRuns,
  searchHistoricalConjunctions,
} from "../api";
import { fmt, isoStamp, riskInt, sev } from "../constants";
import Panel from "./Panel";

export default function HistoryPanel({ onLoadRun, onSelectEvent, pushToast }) {
  const [subTab, setSubTab] = useState("runs"); // "runs" | "search" | "compare"
  const [runs, setRuns] = useState([]);
  const [loadingRuns, setLoadingRuns] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [loadingSearch, setLoadingSearch] = useState(false);

  const [comparePair, setComparePair] = useState({ noradIdA: "", noradIdB: "" });
  const [evolution, setEvolution] = useState(null);
  const [loadingCompare, setLoadingCompare] = useState(false);

  const fetchRuns = useCallback(async () => {
    setLoadingRuns(true);
    try {
      const data = await listHistoricalRuns(50);
      setRuns(Array.isArray(data) ? data : []);
    } catch (error) {
      pushToast?.({ tone: "error", title: "HISTORY LOAD FAILED", message: error.message });
    } finally {
      setLoadingRuns(false);
    }
  }, [pushToast]);

  useEffect(() => {
    fetchRuns();
  }, [fetchRuns]);

  const handleSearch = async (e) => {
    e?.preventDefault();
    setLoadingSearch(true);
    try {
      const data = await searchHistoricalConjunctions({ query: searchQuery, limit: 100 });
      setSearchResults(Array.isArray(data) ? data : []);
    } catch (error) {
      pushToast?.({ tone: "error", title: "SEARCH FAILED", message: error.message });
    } finally {
      setLoadingSearch(false);
    }
  };

  useEffect(() => {
    if (subTab === "search" && searchResults.length === 0) {
      handleSearch();
    }
  }, [subTab]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleInspectRun = async (runId) => {
    try {
      const detail = await getHistoricalRun(runId);
      onLoadRun?.(detail);
      pushToast?.({
        tone: "info",
        title: "HISTORICAL RUN LOADED",
        message: `Viewing ${detail.summary.mode} run from ${isoStamp(detail.summary.generated_at_iso)} (${detail.events.length} events).`,
      });
    } catch (error) {
      pushToast?.({ tone: "error", title: "LOAD RUN FAILED", message: error.message });
    }
  };

  const handleCompare = async (noradIdA, noradIdB) => {
    if (!noradIdA || !noradIdB) return;
    setComparePair({ noradIdA, noradIdB });
    setSubTab("compare");
    setLoadingCompare(true);
    try {
      const data = await comparePairAssessments({ noradIdA, noradIdB });
      setEvolution(data);
    } catch (error) {
      pushToast?.({ tone: "error", title: "COMPARISON FAILED", message: error.message });
    } finally {
      setLoadingCompare(false);
    }
  };

  return (
    <Panel className="history-panel">
      <div className="ledger-head">
        <div>
          <p className="section-kicker">PERSISTENT ARCHIVE / SQLITE BACKED</p>
          <h3>Historical Conjunction Tracking</h3>
        </div>
        <div className="history-subtabs" role="tablist" aria-label="Historical views">
          <button
            role="tab"
            aria-selected={subTab === "runs"}
            className={subTab === "runs" ? "active" : ""}
            onClick={() => setSubTab("runs")}
          >
            <Database size={12} /> SCREENING RUNS ({runs.length})
          </button>
          <button
            role="tab"
            aria-selected={subTab === "search"}
            className={subTab === "search" ? "active" : ""}
            onClick={() => setSubTab("search")}
          >
            <Search size={12} /> CONJUNCTION SEARCH
          </button>
          <button
            role="tab"
            aria-selected={subTab === "compare"}
            className={subTab === "compare" ? "active" : ""}
            onClick={() => setSubTab("compare")}
          >
            <GitCompare size={12} /> PAIR EVOLUTION
          </button>
          <button className="history-refresh" onClick={fetchRuns} title="Refresh history" disabled={loadingRuns}>
            <RefreshCw size={12} className={loadingRuns ? "spin" : ""} />
          </button>
        </div>
      </div>

      {subTab === "runs" ? (
        <div className="history-list">
          {runs.length ? (
            runs.map((run) => (
              <div key={run.run_id} className="history-row">
                <div className="history-row-main">
                  <span className={`mode-badge ${run.mode === "SAMPLE" ? "sample" : "live"}`}>
                    {run.mode}
                  </span>
                  <div>
                    <b>{run.group.toUpperCase()}</b>
                    <small>
                      <Clock size={10} /> {isoStamp(run.generated_at_iso)} · SOURCE: {run.data_source}
                    </small>
                  </div>
                </div>
                <div className="history-row-stats">
                  <span>
                    <small>TRACKED</small>
                    <b>{run.objects_tracked}</b>
                  </span>
                  <span>
                    <small>EVENTS</small>
                    <b>{run.event_count}</b>
                  </span>
                  <span>
                    <small>CRITICAL</small>
                    <b className={run.critical_count > 0 ? "critical-text" : ""}>{run.critical_count}</b>
                  </span>
                  <span>
                    <small>STALE TLES</small>
                    <b className={run.stale_objects_count > 0 ? "amber-text" : ""}>{run.stale_objects_count}</b>
                  </span>
                  <span>
                    <small>WINDOW / THR</small>
                    <b>
                      {run.window_hours}H / {run.threshold_km}KM
                    </b>
                  </span>
                </div>
                <button className="history-action-btn" onClick={() => handleInspectRun(run.run_id)}>
                  INSPECT RUN
                </button>
              </div>
            ))
          ) : (
            <div className="empty-state">
              <History size={24} />
              <b>{loadingRuns ? "LOADING ARCHIVE..." : "NO HISTORICAL RUNS RECORDED"}</b>
              <small>
                Run the screening pipeline in Live or Sample mode. Every completed assessment and its TLE snapshot is
                persisted automatically.
              </small>
            </div>
          )}
        </div>
      ) : null}

      {subTab === "search" ? (
        <div>
          <form className="history-search-bar" onSubmit={handleSearch}>
            <div className="precision-search" style={{ flex: 1 }}>
              <Search size={14} />
              <input
                aria-label="Search historical conjunctions by satellite or NORAD ID"
                placeholder="SATELLITE NAME OR NORAD ID (E.G. 25544, ISS)"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
            </div>
            <button type="submit" className="history-action-btn" disabled={loadingSearch}>
              {loadingSearch ? "SEARCHING..." : "SEARCH ARCHIVE"}
            </button>
          </form>

          <div className="history-list">
            {searchResults.length ? (
              searchResults.map((rec) => (
                <div key={rec.event_id} className="history-row">
                  <div className="history-row-main">
                    <span className={`mode-badge ${rec.mode === "SAMPLE" ? "sample" : "live"}`}>
                      {rec.mode}
                    </span>
                    <span className={`ledger-status ${sev(rec.urgency)}`}>
                      <i />
                      {rec.urgency}
                    </span>
                    <div>
                      <b>
                        {rec.object_a} ({rec.norad_id_a}) <ArrowDownRight size={11} /> {rec.object_b} ({rec.norad_id_b})
                      </b>
                      <small>
                        ASSESSED {isoStamp(rec.generated_at_iso)} · TCA {isoStamp(rec.closest_approach_iso)} · QUALITY:{" "}
                        {rec.data_quality_status ?? "—"}
                      </small>
                    </div>
                  </div>
                  <div className="history-row-stats">
                    <span>
                      <small>MISS</small>
                      <b>{fmt(rec.miss_distance_km)} KM</b>
                    </span>
                    <span>
                      <small>RISK</small>
                      <b>{riskInt(rec.risk_score)}/100</b>
                    </span>
                    <span>
                      <small>PC</small>
                      <b>{rec.collision_probability != null ? rec.collision_probability.toExponential(2) : "N/A"}</b>
                    </span>
                  </div>
                  <div className="history-row-actions">
                    <button
                      className="history-action-btn"
                      onClick={() => handleCompare(rec.norad_id_a, rec.norad_id_b)}
                    >
                      COMPARE
                    </button>
                    <button
                      className="history-action-btn secondary"
                      onClick={() => onSelectEvent?.(rec)}
                    >
                      DETAIL
                    </button>
                  </div>
                </div>
              ))
            ) : (
              <div className="empty-state">
                <Search size={24} />
                <b>{loadingSearch ? "SEARCHING..." : "NO HISTORICAL CONJUNCTIONS FOUND"}</b>
                <small>Try a different satellite name or NORAD ID, or run a screening assessment first.</small>
              </div>
            )}
          </div>
        </div>
      ) : null}

      {subTab === "compare" ? (
        <div className="compare-section">
          <div className="history-search-bar">
            <input
              className="compare-input"
              placeholder="NORAD ID A (e.g. 25544)"
              value={comparePair.noradIdA}
              onChange={(e) => setComparePair((p) => ({ ...p, noradIdA: e.target.value }))}
            />
            <input
              className="compare-input"
              placeholder="NORAD ID B (e.g. 90001)"
              value={comparePair.noradIdB}
              onChange={(e) => setComparePair((p) => ({ ...p, noradIdB: e.target.value }))}
            />
            <button
              className="history-action-btn"
              disabled={loadingCompare || !comparePair.noradIdA || !comparePair.noradIdB}
              onClick={() => handleCompare(comparePair.noradIdA, comparePair.noradIdB)}
            >
              {loadingCompare ? "COMPARING..." : "COMPARE ASSESSMENTS"}
            </button>
          </div>

          {evolution ? (
            <div className="evolution-body">
              <div className="evolution-header">
                <b>
                  {evolution.object_a ?? `NORAD ${evolution.norad_id_a}`} ({evolution.norad_id_a}) ×{" "}
                  {evolution.object_b ?? `NORAD ${evolution.norad_id_b}`} ({evolution.norad_id_b})
                </b>
                <span>
                  TREND: <b>{evolution.trend_status}</b>
                  {evolution.miss_distance_delta_km != null
                    ? ` (${evolution.miss_distance_delta_km >= 0 ? "+" : ""}${fmt(evolution.miss_distance_delta_km, 3)} km)`
                    : ""}{" "}
                  · {evolution.assessments.length} ASSESSMENT{evolution.assessments.length === 1 ? "" : "S"} ·{" "}
                  {evolution.maneuver_analyses.length} MANEUVER ANALYS
                  {evolution.maneuver_analyses.length === 1 ? "IS" : "ES"}
                </span>
              </div>

              {evolution.assessments.length ? (
                <div className="evolution-table-wrap">
                  <table className="evolution-table">
                    <thead>
                      <tr>
                        <th>ASSESSED (UTC)</th>
                        <th>MODE / SOURCE</th>
                        <th>MISS DIST</th>
                        <th>DELTA MISS</th>
                        <th>PREDICTED TCA</th>
                        <th>RISK</th>
                        <th>PC</th>
                        <th>MAX TLE AGE</th>
                        <th>QUALITY</th>
                      </tr>
                    </thead>
                    <tbody>
                      {evolution.assessments.map((pt, idx) => {
                        const prev = idx > 0 ? evolution.assessments[idx - 1] : null;
                        const deltaMiss = prev ? pt.miss_distance_km - prev.miss_distance_km : null;
                        return (
                          <tr key={pt.run_id}>
                            <td>{isoStamp(pt.generated_at_iso)}</td>
                            <td>
                              <span className={`mode-badge ${pt.mode === "SAMPLE" ? "sample" : "live"}`}>
                                {pt.mode}
                              </span>
                            </td>
                            <td>{fmt(pt.miss_distance_km, 3)} km</td>
                            <td
                              className={
                                deltaMiss == null ? "" : deltaMiss < 0 ? "critical-text" : "green-text"
                              }
                            >
                              {deltaMiss == null ? "—" : `${deltaMiss >= 0 ? "+" : ""}${fmt(deltaMiss, 3)} km`}
                            </td>
                            <td>{isoStamp(pt.closest_approach_iso)}</td>
                            <td>
                              {riskInt(pt.risk_score)} ({pt.urgency})
                            </td>
                            <td>{pt.collision_probability != null ? pt.collision_probability.toExponential(2) : "UNAVAILABLE"}</td>
                            <td>{pt.max_tle_age_hours != null ? `${fmt(pt.max_tle_age_hours, 1)} h` : "—"}</td>
                            <td>{pt.data_quality_status ?? "—"}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-state">
                  <ShieldAlert size={20} />
                  <b>NO ASSESSMENTS FOUND FOR THIS PAIR</b>
                </div>
              )}

              {evolution.maneuver_analyses.length ? (
                <div className="evolution-maneuvers">
                  <p className="section-kicker" style={{ marginTop: 18 }}>
                    SAVED MANEUVER ANALYSES FOR THIS PAIR
                  </p>
                  {evolution.maneuver_analyses.map((ma) => (
                    <div key={ma.analysis_id} className="saved-maneuver-card">
                      <div className="saved-maneuver-head">
                        <b>
                          MANEUVERING: {ma.maneuvering_object_name} ({ma.maneuvering_norad_id})
                        </b>
                        <span>
                          {isoStamp(ma.analyzed_at_iso)} · BASELINE MISS {fmt(ma.baseline_miss_distance_km, 3)} KM
                        </span>
                      </div>
                      <div className="saved-maneuver-grid">
                        {ma.candidates.slice(0, 3).map((c) => (
                          <div key={c.candidate_id} className="saved-cand-chip">
                            <b>{c.maneuver_type}</b>
                            <small>
                              ΔV {c.delta_v_mps} m/s · POST MISS {fmt(c.predicted_miss_distance_km, 2)} km ·{" "}
                              {c.feasibility_status}
                            </small>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ) : (
            <div className="empty-state">
              <GitCompare size={24} />
              <b>SELECT A SATELLITE PAIR TO COMPARE</b>
              <small>
                Enter two NORAD IDs above or click COMPARE on any conjunction in the search tab to track miss distance,
                TCA, and risk evolution over time.
              </small>
            </div>
          )}
        </div>
      ) : null}
    </Panel>
  );
}
