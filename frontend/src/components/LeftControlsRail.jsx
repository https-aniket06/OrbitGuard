import { Activity, AlertOctagon, AlertTriangle, Eye, EyeOff, RefreshCw, Rocket, SlidersHorizontal, X } from "lucide-react";

import { CATALOG_GROUPS, STEP_OPTIONS } from "../constants";

/**
 * Slim left floating rail inspired by the reference image's left icon toggles,
 * paired with a collapsible frosted popover for the full screening pipeline controls.
 */
export default function LeftControlsRail({
  controls,
  setControl,
  onRun,
  onCancel,
  isLoading,
  progress,
  health,
  telemetry,
  telemetryRefreshing,
  onRefreshTelemetry,
  filter,
  onFilterChange,
  showAllNodes,
  onToggleAllNodes,
  showOrbits,
  onToggleOrbits,
  pipelineOpen,
  onTogglePipeline,
}) {
  const {
    group,
    thresholdKm,
    windowHours,
    stepSeconds,
    useSampleData,
    useSnapshotData,
    forceRefresh,
  } = controls;
  const apiUp = health.status === "ok";
  const sampleUnavailable = apiUp && health.sample_data_available === false;
  const snapshotUnavailable = apiUp && health.snapshot_data_available === false;
  const snapshotDate = health.snapshot_date ?? "2026-12-27";

  return (
    <div className="left-rail-wrap">
      <nav className="left-rail" aria-label="View and filter controls">
        <div className="rail-group">
          <span className="section-label rail-label">Controls</span>
          <button
            type="button"
            className={`rail-btn ${pipelineOpen ? "is-active" : ""}`}
            onClick={onTogglePipeline}
            aria-expanded={pipelineOpen}
            title="Open screening pipeline parameters"
          >
            <span className="rail-icon-box">
              <SlidersHorizontal size={15} strokeWidth={1.5} />
            </span>
            <span>Pipeline</span>
          </button>

          <button
            type="button"
            className="rail-btn"
            onClick={onRun}
            disabled={isLoading}
            title="Re-run conjunction screening"
          >
            <span className="rail-icon-box">
              {isLoading ? (
                <Activity size={15} strokeWidth={1.5} className="spin" />
              ) : (
                <Rocket size={15} strokeWidth={1.5} />
              )}
            </span>
            <span>{isLoading ? "Running…" : "Run Scan"}</span>
          </button>
        </div>

        <div className="rail-group">
          <span className="section-label rail-label">Filters</span>
          <button
            type="button"
            className={`rail-btn ${filter === "Critical" ? "is-active is-crit" : ""}`}
            onClick={() => onFilterChange(filter === "Critical" ? "All" : "Critical")}
            aria-pressed={filter === "Critical"}
            title="Toggle Critical conjunctions filter"
          >
            <span className="rail-icon-box">
              <AlertOctagon size={15} strokeWidth={1.5} />
            </span>
            <span>Critical</span>
          </button>

          <button
            type="button"
            className={`rail-btn ${filter === "High" ? "is-active is-amber" : ""}`}
            onClick={() => onFilterChange(filter === "High" ? "All" : "High")}
            aria-pressed={filter === "High"}
            title="Toggle High urgency filter"
          >
            <span className="rail-icon-box">
              <AlertTriangle size={15} strokeWidth={1.5} />
            </span>
            <span>High Risk</span>
          </button>

          <button
            type="button"
            className={`rail-btn ${showAllNodes ? "is-active" : ""}`}
            onClick={onToggleAllNodes}
            aria-pressed={showAllNodes}
            title="Show or hide dim nodes for all tracked objects"
          >
            <span className="rail-icon-box">
              {showAllNodes ? <Eye size={15} strokeWidth={1.5} /> : <EyeOff size={15} strokeWidth={1.5} />}
            </span>
            <span>All Nodes</span>
          </button>

          <button
            type="button"
            className={`rail-btn ${showOrbits ? "is-active" : ""}`}
            onClick={onToggleOrbits}
            aria-pressed={showOrbits}
            title="Show or hide orbital arcs for the selected pair"
          >
            <span className="rail-icon-box">
              <Activity size={15} strokeWidth={1.5} />
            </span>
            <span>Orbit Arcs</span>
          </button>
        </div>
      </nav>

      {/* Collapsible frosted popover for full screening parameters */}
      {pipelineOpen ? (
        <div className="pipeline-popover glass-panel" role="dialog" aria-label="Screening pipeline settings">
          <div className="popover-head">
            <div>
              <span className="section-label">Screening Pipeline</span>
              <p className="popover-sub">TLE/SGP4 parameters</p>
            </div>
            <button
              type="button"
              className="icon-ctrl-btn sm"
              onClick={onTogglePipeline}
              aria-label="Close pipeline settings"
            >
              <X size={15} strokeWidth={1.5} />
            </button>
          </div>

          <label className="pop-field">
            <span>Catalog group</span>
            <select
              value={group}
              onChange={(e) => setControl("group", e.target.value)}
              disabled={isLoading}
            >
              {CATALOG_GROUPS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>

          <label className="pop-field">
            <span className="pop-field-row">
              <span>Forecast window</span>
              <output className="tabular">{windowHours} h</output>
            </span>
            <input
              type="range"
              min="12"
              max="168"
              step="12"
              value={windowHours}
              disabled={isLoading}
              onChange={(e) => setControl("windowHours", Number(e.target.value))}
            />
          </label>

          <label className="pop-field">
            <span className="pop-field-row">
              <span>Miss distance threshold</span>
              <output className="tabular">{thresholdKm} km</output>
            </span>
            <input
              type="range"
              min="1"
              max="100"
              value={thresholdKm}
              disabled={isLoading}
              onChange={(e) => setControl("thresholdKm", Number(e.target.value))}
            />
          </label>

          <div className="pop-field">
            <span>Step granularity</span>
            <div className="pop-step-row">
              {STEP_OPTIONS.map((item) => (
                <button
                  key={item}
                  type="button"
                  className={`pop-step-btn tabular ${stepSeconds === item ? "is-selected" : ""}`}
                  disabled={isLoading}
                  onClick={() => setControl("stepSeconds", item)}
                >
                  {item} s
                </button>
              ))}
            </div>
          </div>

          <div className="pop-field">
            <span>Data source</span>
            <div className="pop-step-row">
              <button
                type="button"
                className={`pop-step-btn ${useSnapshotData ? "is-selected" : ""}`}
                disabled={isLoading || snapshotUnavailable}
                onClick={() => {
                  setControl("useSnapshotData", true);
                  setControl("useSampleData", false);
                }}
                title={snapshotUnavailable ? "Snapshot file missing" : `Bundled real CelesTrak TLEs (${snapshotDate})`}
              >
                Snapshot
              </button>
              <button
                type="button"
                className={`pop-step-btn ${useSampleData && !useSnapshotData ? "is-selected" : ""}`}
                disabled={isLoading || sampleUnavailable}
                onClick={() => {
                  setControl("useSnapshotData", false);
                  setControl("useSampleData", true);
                }}
                title={sampleUnavailable ? "Sample file missing" : "Legacy 3-object sample_tles.txt"}
              >
                Sample
              </button>
              <button
                type="button"
                className={`pop-step-btn ${!useSampleData && !useSnapshotData ? "is-selected" : ""}`}
                disabled={isLoading}
                onClick={() => {
                  setControl("useSnapshotData", false);
                  setControl("useSampleData", false);
                }}
                title="Live CelesTrak feed (requires internet)"
              >
                Live
              </button>
            </div>
          </div>

          <div className="pop-toggle-row">
            <div>
              <strong>Use offline sample data</strong>
              <small>{sampleUnavailable ? "Sample file missing" : "Legacy local sample_tles.txt"}</small>
            </div>
            <button
              type="button"
              className={`glass-switch ${useSampleData ? "on" : ""}`}
              onClick={() => {
                const next = !useSampleData;
                setControl("useSampleData", next);
                if (next) setControl("useSnapshotData", false);
              }}
              disabled={isLoading || sampleUnavailable}
              aria-pressed={useSampleData}
              aria-label="Toggle offline sample data"
            >
              <i />
            </button>
          </div>

          <div className="pop-toggle-row">
            <div>
              <strong>Force refresh TLEs</strong>
              <small>Bypass local disk cache</small>
            </div>
            <button
              type="button"
              className={`glass-switch ${forceRefresh ? "on" : ""}`}
              onClick={() => setControl("forceRefresh", !forceRefresh)}
              disabled={isLoading || useSampleData || useSnapshotData}
              aria-pressed={forceRefresh}
              aria-label="Toggle force refresh"
            >
              <i />
            </button>
          </div>

          <button type="button" className="pop-run-btn" onClick={onRun} disabled={isLoading}>
            {isLoading ? (
              <>
                <Activity size={15} strokeWidth={1.6} className="spin" />
                <span>Processing telemetry</span>
              </>
            ) : (
              <>
                <Rocket size={15} strokeWidth={1.6} />
                <span>Initialize Screening</span>
              </>
            )}
          </button>

          {isLoading ? (
            <div className="pop-progress">
              <div className="pop-progress-head">
                <span>{progress?.label || "Working"}</span>
                <b className="tabular">
                  {progress?.value != null ? `${Math.round(progress.value)}%` : "Stage"}
                </b>
              </div>
              <div className="pop-progress-track">
                <i style={{ width: `${progress?.value != null ? progress.value : 35}%` }} />
              </div>
              <button type="button" className="pop-cancel-btn" onClick={onCancel}>
                Cancel job
              </button>
            </div>
          ) : (
            <div className="pop-ready-line">
              <span className={apiUp ? "cyan-val" : "red-val"}>
                {apiUp ? "● Pipeline ready" : "● Backend unreachable"}
              </span>
              <span>
                {useSnapshotData ? "Snapshot" : useSampleData ? "Sample" : "Live"} mode
              </span>
            </div>
          )}

          {/* Telemetry & Network Status Bars */}
          <div className="pop-status-box">
            <div className="pop-status-head">
              <span className="section-label">Telemetry &amp; Network</span>
              <span className={apiUp && telemetry?.status !== "OFFLINE" && telemetry?.status !== "ERROR" ? "cyan-val" : "red-val"}>
                {apiUp ? (telemetry?.status ?? "Checking") : "Disconnected"}
              </span>
            </div>
            <div className="pop-status-bars">
              <div className={apiUp ? "" : "is-down"}>
                <span>Catalog API</span>
                <i><em /></i>
                <small className="tabular">{apiUp ? health.version : "Down"}</small>
              </div>
              <div className={telemetry?.status === "OFFLINE" || telemetry?.status === "ERROR" || !apiUp ? "is-down" : ""}>
                <span>TLE Feed ({telemetry?.record_count ?? 0})</span>
                <i><em /></i>
                <small>{telemetry?.status ?? "Checking"}</small>
              </div>
              <div className={isLoading ? "is-busy" : ""}>
                <span>Collision Engine</span>
                <i><em /></i>
                <small>{isLoading ? "Busy" : "Ready"}</small>
              </div>
            </div>
            <div className="pop-tel-meta">
              <span>
                {telemetry?.source ?? "—"}
                {telemetry?.last_successful_fetch ? ` · ${telemetry.last_successful_fetch.slice(11, 19)}Z` : ""}
                {telemetry?.freshness_seconds != null ? ` (${Math.round(telemetry.freshness_seconds / 60)}m)` : ""}
              </span>
              <button
                type="button"
                className="pop-refresh-link"
                onClick={onRefreshTelemetry}
                disabled={!apiUp || telemetryRefreshing || isLoading}
              >
                <RefreshCw size={12} strokeWidth={1.5} className={telemetryRefreshing ? "spin" : ""} />
                <span>Retry</span>
              </button>
            </div>
            {telemetry?.error_message ? (
              <div className="status-error-line" role="alert">
                {telemetry.error_message}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
