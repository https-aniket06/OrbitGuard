import { motion } from "framer-motion";
import { Activity, ArrowUpRight, ChevronDown, RefreshCw, Rocket, Zap } from "lucide-react";

import Panel from "./Panel";
import { CATALOG_GROUPS, STEP_OPTIONS } from "../constants";

export default function ControlDeck({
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
}) {
  const { group, thresholdKm, windowHours, stepSeconds, useSampleData, forceRefresh } = controls;
  const activeGroup = CATALOG_GROUPS.find((g) => g.value === group);
  const sampleUnavailable = health.status === "ok" && health.sample_data_available === false;
  const apiUp = health.status === "ok";

  return (
    <aside className="control-deck">
      <Panel className="control-panel">
        <div className="control-heading">
          <div>
            <p className="section-kicker">03 / MISSION CONTROL</p>
            <h3>Screening Pipeline</h3>
          </div>
          <Zap size={18} />
        </div>

        <label className="console-field">
          CATALOG GROUP
          <select
            value={group}
            onChange={(e) => setControl("group", e.target.value)}
            disabled={isLoading}
            title={activeGroup?.hint}
          >
            {CATALOG_GROUPS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </label>

        <label className="console-field">
          FORECAST WINDOW <output>{windowHours} H</output>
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

        <label className="console-field">
          DISTANCE THRESHOLD <output>{thresholdKm} KM</output>
          <input
            type="range"
            min="1"
            max="100"
            value={thresholdKm}
            disabled={isLoading}
            onChange={(e) => setControl("thresholdKm", Number(e.target.value))}
          />
        </label>

        <div className="console-field">
          STEP GRANULARITY
          <div className="step-options">
            {STEP_OPTIONS.map((item) => (
              <button
                key={item}
                className={stepSeconds === item ? "selected" : ""}
                disabled={isLoading}
                onClick={() => setControl("stepSeconds", item)}
                title={
                  item === 10
                    ? "Highest fidelity — noticeably slower on large catalogs."
                    : item === 60
                      ? "Fastest — coarser closest-approach timing."
                      : "Balanced."
                }
              >
                {item} SEC
              </button>
            ))}
          </div>
        </div>

        <div className="mechanical-row">
          <div>
            <b>USE OFFLINE DEMO DATA</b>
            <small>{sampleUnavailable ? "Sample file missing on backend" : "Safe local sample catalog"}</small>
          </div>
          <button
            className={`mechanical-toggle ${useSampleData ? "on" : ""}`}
            onClick={() => setControl("useSampleData", !useSampleData)}
            disabled={isLoading || sampleUnavailable}
            aria-pressed={useSampleData}
            aria-label="Toggle offline demo data"
          >
            <i />
          </button>
        </div>

        <div className="mechanical-row">
          <div>
            <b>FORCE REFRESH</b>
            <small>Bypass the TLE disk cache</small>
          </div>
          <button
            className={`mechanical-toggle ${forceRefresh ? "on" : ""}`}
            onClick={() => setControl("forceRefresh", !forceRefresh)}
            // Force-refresh only affects the live CelesTrak path; it is a no-op
            // when the run is reading the bundled sample file.
            disabled={isLoading || useSampleData}
            aria-pressed={forceRefresh}
            aria-label="Toggle force refresh"
          >
            <i />
          </button>
        </div>

        <button className="initialize-button" onClick={onRun} disabled={isLoading}>
          {isLoading ? (
            <>
              <Activity className="spin" size={17} /> PROCESSING TELEMETRY
            </>
          ) : (
            <>
              <Rocket size={17} /> INITIALIZE SCREENING <ArrowUpRight size={15} />
            </>
          )}
        </button>

        {isLoading ? (
          <div className="pipeline-progress">
            <div>
              <span>{progress.label}</span>
              <b>{progress.value != null ? `${Math.round(progress.value)}%` : "STAGE"}</b>
            </div>
            <div className="progress-track">
              <motion.i
                animate={{ width: `${progress.value != null ? progress.value : 35}%` }}
                transition={{ duration: 0.25 }}
              />
            </div>
            {onCancel ? (
              <button className="cancel-job-btn" onClick={onCancel}>
                CANCEL JOB
              </button>
            ) : null}
          </div>
        ) : (
          <div className="ready-line">
            <span>
              <i /> {apiUp ? "PIPELINE READY" : "BACKEND UNREACHABLE"}
            </span>
            <span>{useSampleData ? "SAMPLE MODE" : "LIVE MODE"}</span>
          </div>
        )}
      </Panel>

      <Panel className="status-panel">
        <div className="status-panel-head">
          <span className="section-kicker">TELEMETRY & NETWORK</span>
          <span className={`nominal ${apiUp && telemetry?.status !== "OFFLINE" && telemetry?.status !== "ERROR" ? "" : "offline"}`}>
            {apiUp ? (telemetry?.status ?? "CHECKING") : "DISCONNECTED"}
          </span>
        </div>
        <div className="status-bars">
          <span className={apiUp ? "" : "down"}>
            <b>CATALOG API</b>
            <i>
              <em />
            </i>
            <small>{apiUp ? health.version : "DOWN"}</small>
          </span>
          <span className={telemetry?.status === "OFFLINE" || telemetry?.status === "ERROR" || !apiUp ? "down" : ""}>
            <b>TLE FEED ({telemetry?.record_count ?? 0})</b>
            <i>
              <em />
            </i>
            <small>{telemetry?.status ?? "CHECKING"}</small>
          </span>
          <span className={isLoading ? "down" : ""}>
            <b>COLLISION ENGINE</b>
            <i>
              <em />
            </i>
            <small>{isLoading ? "BUSY" : "READY"}</small>
          </span>
        </div>
        <div style={{ marginTop: 10, fontSize: 11, opacity: 0.85, display: "flex", flexDirection: "column", gap: 6 }}>
          <div>
            Source: <b>{telemetry?.source ?? "—"}</b>
            {telemetry?.last_successful_fetch ? ` · Updated ${telemetry.last_successful_fetch.slice(11, 19)}Z` : ""}
            {telemetry?.freshness_seconds != null ? ` (${Math.round(telemetry.freshness_seconds / 60)}m ago)` : ""}
          </div>
          {telemetry?.error_message ? (
            <div style={{ color: "#ff8c96" }} role="alert">
              {telemetry.error_message}
            </div>
          ) : null}
          {onRefreshTelemetry ? (
            <button
              type="button"
              className="cancel-job-btn"
              onClick={onRefreshTelemetry}
              disabled={!apiUp || telemetryRefreshing || isLoading}
              style={{ display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 6 }}
            >
              <RefreshCw size={12} className={telemetryRefreshing ? "spin" : ""} />
              {telemetryRefreshing ? "REFRESHING TELEMETRY..." : "REFRESH / RETRY TELEMETRY"}
            </button>
          ) : null}
        </div>
      </Panel>
    </aside>
  );
}
