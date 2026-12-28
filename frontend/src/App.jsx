import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Compass,
  Download,
  FileSpreadsheet,
  FileText,
  History,
  Layers,
  ListOrdered,
  Orbit,
  RefreshCw,
  Satellite,
  X,
} from "lucide-react";

import {
  cancelScreeningJob,
  getHealth,
  getOrbitPositions,
  getOrbitTrack,
  getScreeningJob,
  getTelemetryStatus,
  refreshTelemetry,
  startScreeningJob,
} from "./api";
import { exportCsvReport, exportPdfReport } from "./exportUtils";
import {
  CATALOG_GROUPS,
  PROJECTION_VIEWS,
  deriveMetrics,
  fmt,
  isoStamp,
  isoTime,
} from "./constants";

import ChartsPanel from "./components/ChartsPanel";
import CompassControls from "./components/CompassControls";
import DetailCard from "./components/DetailCard";
import FlightDrawer from "./components/FlightDrawer";
import GlobeStage from "./components/GlobeStage";
import GuidedDemoBar from "./components/GuidedDemoBar";
import HistoryPanel from "./components/HistoryPanel";
import KpiStrip from "./components/KpiStrip";
import LeftControlsRail from "./components/LeftControlsRail";
import MonitoringPanel from "./components/MonitoringPanel";
import Projection from "./components/Projection";
import RiskTable from "./components/RiskTable";
import TelemetryCard from "./components/TelemetryCard";
import ThreatDock from "./components/ThreatDock";
import Toasts from "./components/Toasts";

const HEALTH_POLL_MS = 30_000;

export default function App() {
  /* ---------------- clock ---------------- */
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  const utc = now.toISOString().slice(11, 19);

  /* ---------------- toasts ---------------- */
  const [toasts, setToasts] = useState([]);
  const toastId = useRef(0);

  const dismissToast = useCallback((id) => {
    setToasts((current) => current.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback(
    ({ tone = "info", title, message, ttl = 6500 }) => {
      const id = ++toastId.current;
      setToasts((current) => [...current.slice(-2), { id, tone, title, message }]);
      if (ttl) setTimeout(() => dismissToast(id), ttl);
    },
    [dismissToast],
  );

  /* ---------------- health ---------------- */
  const [health, setHealth] = useState({
    status: "checking",
    version: "—",
    sample_data_available: true,
    snapshot_data_available: true,
    snapshot_date: "2026-12-27",
  });
  const wasDown = useRef(false);

  useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const data = await getHealth();
        if (cancelled) return;
        setHealth({
          status: data.status ?? "ok",
          version: data.version ? `v${data.version}` : "—",
          sample_data_available: Boolean(data.sample_data_available),
          snapshot_data_available: Boolean(data.snapshot_data_available),
          snapshot_date: data.snapshot_date ?? "2026-12-27",
        });
        if (wasDown.current) {
          wasDown.current = false;
          pushToast({
            tone: "success",
            title: "API reconnected",
            message: "Screening backend is reachable again.",
          });
        }
      } catch (error) {
        if (cancelled) return;
        setHealth((prev) => ({
          ...prev,
          status: "down",
          version: "—",
          sample_data_available: false,
          snapshot_data_available: false,
        }));
        if (!wasDown.current) {
          wasDown.current = true;
          pushToast({
            tone: "error",
            title: "API unreachable",
            message: error.message,
            ttl: 12000,
          });
        }
      }
    };

    check();
    const timer = setInterval(check, HEALTH_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [pushToast]);

  /* ---------------- pipeline controls (default to offline SNAPSHOT mode) ---------------- */
  const [controls, setControls] = useState({
    group: "stations",
    thresholdKm: 25,
    windowHours: 72,
    stepSeconds: 60,
    useSnapshotData: true,
    useSampleData: false,
    forceRefresh: false,
  });

  const setControl = useCallback((key, value) => {
    setControls((current) => ({ ...current, [key]: value }));
  }, []);

  /* ---------------- telemetry polling ---------------- */
  const [telemetry, setTelemetry] = useState(null);
  const [telemetryRefreshing, setTelemetryRefreshing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    const pollTelemetry = async () => {
      try {
        const data = await getTelemetryStatus(
          {
            group: controls.group,
            useSampleData: controls.useSampleData,
            useSnapshotData: controls.useSnapshotData,
          },
          { signal: controller.signal },
        );
        if (!cancelled) setTelemetry(data);
      } catch {
        if (!cancelled) {
          setTelemetry((prev) =>
            prev
              ? { ...prev, status: "OFFLINE", error_message: "Telemetry endpoint unreachable." }
              : {
                  status: "OFFLINE",
                  source: "none",
                  record_count: 0,
                  error_message: "Telemetry endpoint unreachable.",
                },
          );
        }
      }
    };

    pollTelemetry();
    const timer = setInterval(pollTelemetry, HEALTH_POLL_MS);
    return () => {
      cancelled = true;
      controller.abort();
      clearInterval(timer);
    };
  }, [controls.group, controls.useSampleData, controls.useSnapshotData]);

  const handleRefreshTelemetry = useCallback(async () => {
    setTelemetryRefreshing(true);
    try {
      const resp = await refreshTelemetry({
        group: controls.group,
        useSampleData: controls.useSampleData,
        useSnapshotData: controls.useSnapshotData,
        forceRefresh: true,
      });
      if (resp?.telemetry) {
        setTelemetry(resp.telemetry);
        pushToast({
          tone:
            resp.telemetry.status === "LIVE" ||
            resp.telemetry.status === "SNAPSHOT" ||
            resp.telemetry.status === "SAMPLE" ||
            resp.telemetry.status === "CACHED"
              ? "success"
              : "warn",
          title: `Telemetry ${resp.telemetry.status}`,
          message:
            resp.telemetry.error_message ||
            `${resp.telemetry.record_count} TLE records ready (${resp.telemetry.source}).`,
        });
      }
    } catch (error) {
      pushToast({ tone: "error", title: "Telemetry refresh failed", message: error.message });
    } finally {
      setTelemetryRefreshing(false);
    }
  }, [controls.group, controls.useSampleData, controls.useSnapshotData, pushToast]);

  /* ---------------- screening state ---------------- */
  const [result, setResult] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [apiError, setApiError] = useState(null);
  const [progress, setProgress] = useState({ value: null, label: "Idle" });
  const activeJobIdRef = useRef(null);
  const [selected, setSelected] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [filter, setFilter] = useState("All");
  const [query, setQuery] = useState("");
  const [activeView, setActiveView] = useState("overview"); // "overview" | "projections" | "queue" | "history" | "monitoring"
  const [projectionView, setProjectionView] = useState(PROJECTION_VIEWS[0]);
  const [simOffsetHours, setSimOffsetHours] = useState(0);
  const [livePositions, setLivePositions] = useState(null);
  const [pipelineOpen, setPipelineOpen] = useState(false);
  const [metricsOpen, setMetricsOpen] = useState(false);
  const [demoOpen, setDemoOpen] = useState(false);
  const [demoStep, setDemoStep] = useState(0);

  /* ---------------- globe display controls ---------------- */
  const globeRef = useRef(null);
  const [showAllNodes, setShowAllNodes] = useState(true);
  const [showOrbits, setShowOrbits] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [autoRotate, setAutoRotate] = useState(false);
  const [selectedTrack, setSelectedTrack] = useState(null);

  const events = result?.events ?? [];
  const hasRun = result !== null;
  const effectiveMode =
    result?.provenance?.mode ??
    (controls.useSnapshotData ? "SNAPSHOT" : controls.useSampleData ? "SAMPLE" : "LIVE");
  const snapshotDate = health.snapshot_date ?? "2026-12-27";

  const handleSimOffsetChange = useCallback(
    async (hours) => {
      setSimOffsetHours(hours);
      if (!result?.run_id) return;
      try {
        const pos = await getOrbitPositions({ runId: result.run_id, tOffsetHours: hours });
        setLivePositions(pos);
      } catch (err) {
        pushToast({ tone: "error", title: "Orbit propagation failed", message: err.message });
      }
    },
    [result?.run_id, pushToast],
  );

  const cancelPipeline = useCallback(async () => {
    const jid = activeJobIdRef.current;
    if (!jid) return;
    try {
      await cancelScreeningJob(jid);
      setProgress({ value: null, label: "Cancelled" });
      pushToast({ tone: "warn", title: "Screening cancelled", message: "Job cancelled on backend." });
    } catch {
      // Ignore if job already finished
    }
  }, [pushToast]);

  const runPipeline = useCallback(
    async (overrideControls = null, { silent = false } = {}) => {
      const cfg = overrideControls ?? controls;
      setIsLoading(true);
      setApiError(null);
      setProgress({ value: null, label: "Starting job" });

      try {
        const job = await startScreeningJob(cfg);
        activeJobIdRef.current = job.job_id;

        let current = job;
        while (current.status === "QUEUED" || current.status === "RUNNING") {
          const countLabel =
            current.completed_items != null && current.total_items
              ? ` (${current.completed_items}/${current.total_items})`
              : "";
          setProgress({
            value: current.progress_percent ?? null,
            label: `${current.stage.replace(/_/g, " ").toLowerCase()}${countLabel}`,
          });
          await new Promise((r) => setTimeout(r, 250));
          current = await getScreeningJob(job.job_id);
        }

        if (current.status === "CANCELLED") {
          setProgress({ value: null, label: "Cancelled" });
          return;
        }

        if (current.status === "FAILED" || !current.result) {
          throw new Error(current.error || "Screening job failed on backend.");
        }

        const data = current.result;
        setProgress({ value: 100, label: "Complete" });
        setResult(data);
        setSimOffsetHours(0);
        setLivePositions(data.object_positions ?? null);
        setFilter("All");
        // Auto-select highest-risk event (backend score_all sorts descending by risk_score)
        setSelected(data.events?.[0] ?? null);
        setPipelineOpen(false);

        if (!silent) {
          const groupLabel =
            CATALOG_GROUPS.find((g) => g.value === data.group)?.label ?? data.group;
          if (!data.events.length) {
            pushToast({
              tone: "warn",
              title: "No conjunctions found",
              message: `Screened ${data.objects_tracked} objects in ${groupLabel} over ${data.window_hours} h within ${data.threshold_km} km.`,
            });
          } else {
            const critical = data.events.filter((e) => e.urgency === "Critical").length;
            pushToast({
              tone: critical > 0 ? "warn" : "success",
              title: `Screening complete — ${data.events.length} event${data.events.length === 1 ? "" : "s"}`,
              message: `${data.objects_tracked} objects tracked (${data.provenance?.mode ?? "LIVE"}). ${critical} critical.`,
            });
          }
        }
      } catch (error) {
        setApiError(error.message);
        setProgress({ value: null, label: "Failed" });
        if (!silent) {
          pushToast({ tone: "error", title: "Screening failed", message: error.message, ttl: 12000 });
        }
      } finally {
        activeJobIdRef.current = null;
        setIsLoading(false);
      }
    },
    [controls, pushToast],
  );

  /* Auto-load real CelesTrak SNAPSHOT run once on mount for offline demo readiness */
  const didBoot = useRef(false);
  useEffect(() => {
    if (didBoot.current) return;
    didBoot.current = true;
    runPipeline(
      {
        group: "stations",
        thresholdKm: 25,
        windowHours: 72,
        stepSeconds: 60,
        useSnapshotData: true,
        useSampleData: false,
        forceRefresh: false,
      },
      { silent: true },
    );
  }, [runPipeline]);

  const handleLoadHistoricalRun = useCallback((detail) => {
    setResult({
      run_id: detail.summary.run_id,
      generated_at_iso: detail.summary.generated_at_iso,
      group: detail.summary.group,
      objects_tracked: detail.summary.objects_tracked,
      window_hours: detail.summary.window_hours,
      threshold_km: detail.summary.threshold_km,
      step_seconds: detail.summary.step_seconds,
      provenance: detail.provenance,
      events: detail.events,
    });
    setSimOffsetHours(0);
    setLivePositions(null);
    setSelectedTrack(null);
    setSelected(detail.events?.[0] ?? null);
    setFilter("All");
    setActiveView("overview");
  }, []);

  /* Fetch exact SGP4 orbit arcs + separation curve for selected pair */
  useEffect(() => {
    if (!result?.run_id || !selected?.norad_id_a || !selected?.norad_id_b) {
      setSelectedTrack(null);
      return undefined;
    }
    let cancelled = false;
    getOrbitTrack({
      runId: result.run_id,
      noradIdA: selected.norad_id_a,
      noradIdB: selected.norad_id_b,
      tcaIso: selected.closest_approach_iso,
      includeTracked: true,
    })
      .then((data) => {
        if (!cancelled) setSelectedTrack(data);
      })
      .catch(() => {
        if (!cancelled) setSelectedTrack(null);
      });
    return () => {
      cancelled = true;
    };
  }, [result?.run_id, selected?.norad_id_a, selected?.norad_id_b, selected?.closest_approach_iso]);

  const handleResetDemo = useCallback(() => {
    setDemoStep(0);
    setSelected(events[0] ?? null);
    setActiveView("overview");
    setProjectionView(PROJECTION_VIEWS[0]);
    setFilter("All");
    setQuery("");
    setZoom(1);
    setRotation(0);
  }, [events]);

  /* ---------------- filtered events & KPI metrics ---------------- */
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return events.filter((event) => {
      if (filter !== "All" && event.urgency !== filter) return false;
      if (!needle) return true;
      return `${event.object_a} ${event.object_b} ${event.norad_id_a} ${event.norad_id_b}`
        .toLowerCase()
        .includes(needle);
    });
  }, [events, filter, query]);

  const metrics = useMemo(
    () => deriveMetrics(events, result?.objects_tracked ?? 0),
    [events, result],
  );

  const selectedObjectPos = useMemo(() => {
    if (!selected || !result?.object_positions?.length) return null;
    return (
      result.object_positions.find((p) => p.norad_id === selected.norad_id_a) ?? null
    );
  }, [selected, result]);

  /* ---------------- exports ---------------- */
  const exportJson = useCallback(() => {
    if (!result) {
      pushToast({ tone: "info", title: "Nothing to export", message: "Run screening first." });
      return;
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = `orbitguard-${result.group}-${result.generated_at_iso.slice(0, 19).replace(/[:]/g, "")}.json`;
    a.click();
    URL.revokeObjectURL(url);
    pushToast({ tone: "success", title: "JSON exported", message: `${result.events.length} events saved.` });
  }, [result, pushToast]);

  const exportCsv = useCallback(() => {
    if (!result) {
      pushToast({ tone: "info", title: "Nothing to export", message: "Run screening first." });
      return;
    }
    exportCsvReport(result);
    pushToast({ tone: "success", title: "CSV exported", message: `${result.events.length} events saved.` });
  }, [result, pushToast]);

  const exportPdf = useCallback(() => {
    if (!result) {
      pushToast({ tone: "info", title: "Nothing to export", message: "Run screening first." });
      return;
    }
    const opened = exportPdfReport(result);
    if (!opened) {
      pushToast({ tone: "warn", title: "Popup blocked", message: "Allow popups for the printable PDF report." });
    }
  }, [result, pushToast]);

  const lastUpdateLabel = result?.provenance?.retrieved_at_iso
    ? isoStamp(result.provenance.retrieved_at_iso)
    : telemetry?.last_successful_fetch
      ? isoStamp(telemetry.last_successful_fetch)
      : "—";

  const staleCount = result?.provenance?.stale_objects_count ?? 0;
  const criticalEvents = events.filter((e) => e.urgency === "Critical");
  const criticalCount = criticalEvents.length;
  const headline = criticalEvents[0] ?? events[0] ?? null;

  const modeBadgeLabel =
    effectiveMode === "SNAPSHOT"
      ? `SNAPSHOT · ${snapshotDate}`
      : effectiveMode;

  return (
    <div className="mc-shell">
      {/* Full-viewport 3D Earth background */}
      <GlobeStage
        ref={globeRef}
        objectPositions={livePositions ?? result?.object_positions ?? []}
        positionsTimestampIso={result?.positions_timestamp_iso ?? result?.generated_at_iso ?? null}
        events={filter === "All" ? events : filtered}
        selected={selected}
        onSelectEvent={(ev) => setSelected(ev)}
        track={selectedTrack}
        showAllNodes={showAllNodes}
        showOrbits={showOrbits}
        autoRotate={autoRotate}
        onCameraChange={({ zoom: z, lng }) => {
          if (Number.isFinite(z)) setZoom(z);
          if (Number.isFinite(lng)) setRotation(Math.round(lng));
        }}
      />

      {/* Top Navigation Bar */}
      <header className="mc-topbar">
        <div className="mc-brand">
          <div className="brand-glyph" aria-hidden="true">
            <Orbit size={20} strokeWidth={1.5} />
          </div>
          <div className="brand-text-stack">
            <div className="brand-name-row">
              <span className="brand-name">ORBITGUARD</span>
              <span
                className={`env-badge ${
                  effectiveMode === "SAMPLE"
                    ? "is-sample"
                    : effectiveMode === "SNAPSHOT"
                      ? "is-snapshot"
                      : "is-live"
                }`}
                title={
                  effectiveMode === "SNAPSHOT"
                    ? `Bundled real CelesTrak TLE snapshot (${snapshotDate})`
                    : effectiveMode === "SAMPLE"
                      ? "Bundled legacy sample_tles.txt"
                      : "Live CelesTrak TLEs"
                }
              >
                {modeBadgeLabel}
              </span>
            </div>
            <span className="brand-sub-team">
              Team: Meraki Prime · API {health.status === "ok" ? health.version : "offline"}
            </span>
          </div>
        </div>

        <nav className="pill-nav glass-panel" aria-label="Primary navigation">
          <button
            type="button"
            className={`pill-nav-btn ${activeView === "overview" ? "is-active" : ""}`}
            onClick={() => setActiveView("overview")}
          >
            <i className="nav-dot" aria-hidden="true" />
            <span>Overview</span>
          </button>
          <button
            type="button"
            className={`pill-nav-btn ${activeView === "projections" ? "is-active" : ""}`}
            onClick={() => setActiveView("projections")}
          >
            <Layers size={13} strokeWidth={1.5} aria-hidden="true" />
            <span>Projections</span>
          </button>
          <button
            type="button"
            className={`pill-nav-btn ${activeView === "queue" ? "is-active" : ""}`}
            onClick={() => setActiveView("queue")}
          >
            <ListOrdered size={13} strokeWidth={1.5} aria-hidden="true" />
            <span>Queue</span>
          </button>
          <button
            type="button"
            className={`pill-nav-btn ${activeView === "history" ? "is-active" : ""}`}
            onClick={() => setActiveView("history")}
          >
            <History size={13} strokeWidth={1.5} aria-hidden="true" />
            <span>History</span>
          </button>
          <button
            type="button"
            className={`pill-nav-btn ${activeView === "monitoring" ? "is-active" : ""}`}
            onClick={() => setActiveView("monitoring")}
          >
            <Bell size={13} strokeWidth={1.5} aria-hidden="true" />
            <span>Monitoring</span>
          </button>
        </nav>

        <div className="top-actions glass-panel">
          <button
            type="button"
            className={`icon-ctrl-btn ${metricsOpen ? "is-active" : ""}`}
            onClick={() => setMetricsOpen((o) => !o)}
            title="Toggle KPI metrics & data provenance"
            aria-label="Toggle KPI metrics and provenance"
            aria-pressed={metricsOpen}
          >
            <BarChart3 size={15} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="icon-ctrl-btn"
            onClick={handleRefreshTelemetry}
            disabled={telemetryRefreshing || health.status !== "ok"}
            title="Refresh TLE telemetry"
            aria-label="Refresh TLE telemetry"
          >
            <RefreshCw size={15} strokeWidth={1.5} className={telemetryRefreshing ? "spin" : ""} />
          </button>
          <button
            type="button"
            className={`icon-ctrl-btn ${demoOpen ? "is-active" : ""}`}
            onClick={() => setDemoOpen((o) => !o)}
            title="Toggle guided demo bar"
            aria-label="Toggle guided demo bar"
            aria-pressed={demoOpen}
          >
            <Compass size={15} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="icon-ctrl-btn"
            onClick={exportJson}
            title="Export screening JSON"
            aria-label="Export screening JSON"
          >
            <Download size={15} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="icon-ctrl-btn"
            onClick={exportCsv}
            title="Export screening CSV"
            aria-label="Export screening CSV"
          >
            <FileSpreadsheet size={15} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="icon-ctrl-btn"
            onClick={exportPdf}
            title="Print / Export PDF report"
            aria-label="Print or export PDF report"
          >
            <FileText size={15} strokeWidth={1.5} />
          </button>
        </div>
      </header>

      {/* Subtle Threat Ribbon (restored from DeckHeader) */}
      <div className="mc-threat-ribbon" aria-live="polite">
        <AlertTriangle size={12} strokeWidth={1.6} className={criticalCount > 0 ? "red-icon" : "amber-icon"} aria-hidden="true" />
        <div className="mc-ribbon-track">
          <div className="mc-ribbon-scroll">
            <span>
              <strong>{String(criticalCount).padStart(2, "0")} CRITICAL</strong>
              {headline ? (
                <>
                  {" "}· {headline.object_a} × {headline.object_b} ·{" "}
                  <b className="tabular">{fmt(headline.miss_distance_km, 2)} km</b>
                </>
              ) : (
                " · No events in current screening set"
              )}
            </span>
            <span aria-hidden="true">
              <strong>{String(criticalCount).padStart(2, "0")} CRITICAL</strong>
              {headline ? (
                <>
                  {" "}· {headline.object_a} × {headline.object_b} ·{" "}
                  <b className="tabular">{fmt(headline.miss_distance_km, 2)} km</b>
                </>
              ) : (
                " · No events in current screening set"
              )}
            </span>
          </div>
        </div>
        <span className="mc-ribbon-right tabular">
          FEED: {telemetry?.status ?? "CHECKING"} ({telemetry?.record_count ?? 0})
        </span>
      </div>

      {/* Collapsible KPI Metrics & Provenance Drawer Overlay */}
      {metricsOpen ? (
        <div className="mc-metrics-overlay glass-panel" role="dialog" aria-label="KPI metrics and data provenance">
          <div className="popover-head">
            <div>
              <span className="section-label">Mission KPIs &amp; Data Provenance</span>
              <p className="popover-sub">Derived directly from the active screening run</p>
            </div>
            <button
              type="button"
              className="icon-ctrl-btn sm"
              onClick={() => setMetricsOpen(false)}
              aria-label="Close KPI metrics"
            >
              <X size={15} strokeWidth={1.5} />
            </button>
          </div>
          <KpiStrip
            metrics={metrics}
            thresholdKm={result?.threshold_km ?? controls.thresholdKm}
            hasRun={hasRun}
          />
          {result?.provenance ? (
            <div
              className={`provenance-strip ${
                result.provenance.mode === "SAMPLE" ? "is-sample" : result.provenance.mode === "SNAPSHOT" ? "is-snapshot" : ""
              }`}
            >
              <div>
                <span className={`mode-badge ${result.provenance.mode === "SAMPLE" ? "sample" : "live"}`}>
                  {result.provenance.mode}
                </span>
                <strong>Source: {result.provenance.data_source}</strong>
                <span className="tabular">Retrieved: {isoStamp(result.provenance.retrieved_at_iso)}</span>
                <span>
                  Covariance: {result.provenance.covariance_available ? "Available" : "Unavailable (Pc not computed)"}
                </span>
              </div>
              {staleCount > 0 || result.provenance.api_fetch_error ? (
                <div className="provenance-warn-line">
                  <AlertTriangle size={13} />
                  <span>
                    {staleCount > 0
                      ? `${staleCount} stale TLE(s) (>${result.provenance.stale_tle_threshold_hours}h old). `
                      : ""}
                    {result.provenance.api_fetch_error ? `API fetch note: ${result.provenance.api_fetch_error}` : ""}
                  </span>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Main Content */}
      {activeView === "overview" ? (
        <main className="mc-stage">
          {/* Upper-left system status card + left rail */}
          <div className="mc-left-column">
            <section className="status-card glass-panel" aria-label="System status">
              <div className="status-card-top">
                <span
                  className={`live-indicator ${
                    health.status === "ok" ? (staleCount > 0 ? "is-warn" : "is-ok") : "is-err"
                  }`}
                >
                  <i aria-hidden="true" />
                  <span>
                    {health.status === "ok"
                      ? isLoading
                        ? "Screening…"
                        : staleCount > 0
                          ? "Stale TLEs"
                          : "System Nominal"
                      : health.status === "checking"
                        ? "Connecting…"
                        : "Backend Offline"}
                  </span>
                </span>
                <span className="status-clock tabular">{utc}Z</span>
              </div>

              <div className="status-metrics tabular">
                <div className="status-metric">
                  <Satellite size={13} strokeWidth={1.5} className="cyan-icon" aria-hidden="true" />
                  <div>
                    <strong>{result?.objects_tracked ?? telemetry?.record_count ?? "—"}</strong>
                    <span>Tracked</span>
                  </div>
                </div>
                <div className="status-metric">
                  <AlertTriangle
                    size={13}
                    strokeWidth={1.5}
                    className={criticalCount > 0 ? "red-icon" : "amber-icon"}
                    aria-hidden="true"
                  />
                  <div>
                    <strong>{hasRun ? events.length : "—"}</strong>
                    <span>Events ({criticalCount} crit)</span>
                  </div>
                </div>
              </div>

              <div className="status-meta-line tabular">
                <span>TLE update: {lastUpdateLabel}</span>
                {result?.provenance?.max_tle_age_hours != null ? (
                  <span className={staleCount > 0 ? "amber-val" : ""}>
                    Max age {fmt(result.provenance.max_tle_age_hours, 1)} h
                  </span>
                ) : null}
              </div>

              {apiError ? (
                <div className="status-error-line" role="alert">
                  {apiError}
                </div>
              ) : null}

              <p className="status-disclaimer">
                TLE/SGP4 screening is approximate — not for manoeuvre decisions.
              </p>
            </section>

            <LeftControlsRail
              controls={controls}
              setControl={setControl}
              onRun={() => runPipeline()}
              onCancel={cancelPipeline}
              isLoading={isLoading}
              progress={progress}
              health={health}
              telemetry={telemetry}
              telemetryRefreshing={telemetryRefreshing}
              onRefreshTelemetry={handleRefreshTelemetry}
              filter={filter}
              onFilterChange={setFilter}
              showAllNodes={showAllNodes}
              onToggleAllNodes={() => setShowAllNodes((v) => !v)}
              showOrbits={showOrbits}
              onToggleOrbits={() => setShowOrbits((v) => !v)}
              pipelineOpen={pipelineOpen}
              onTogglePipeline={() => setPipelineOpen((v) => !v)}
            />
          </div>

          {/* Floating Demo Bar if toggled */}
          {demoOpen ? (
            <div className="mc-demo-float">
              <GuidedDemoBar
                open={demoOpen}
                stepIndex={demoStep}
                onStepChange={setDemoStep}
                onResetDemo={handleResetDemo}
                onClose={() => setDemoOpen(false)}
                mode={effectiveMode}
              />
            </div>
          ) : null}

          {/* Right column: detail card + edge zoom/compass controls */}
          <div className="mc-right-column">
            <DetailCard
              event={selected}
              thresholdKm={result?.threshold_km ?? controls.thresholdKm}
              onOpenDrawer={() => setDrawerOpen(true)}
              isLoading={isLoading}
            />

            <CompassControls
              zoom={zoom}
              rotation={rotation}
              autoRotate={autoRotate}
              onZoomIn={() => globeRef.current?.zoomIn()}
              onZoomOut={() => globeRef.current?.zoomOut()}
              onResetView={() => {
                setAutoRotate(false);
                globeRef.current?.resetView();
              }}
              onToggleRotate={() => setAutoRotate((r) => !r)}
            />
          </div>

          {/* Bottom Dock: 3 balanced frosted panels */}
          <footer className="mc-bottom-dock">
            <TelemetryCard event={selected} objectPosition={selectedObjectPos} />

            <RiskTable
              events={events}
              filtered={filtered}
              selected={selected}
              onSelect={(ev) => setSelected(ev)}
              onOpenDetail={(ev) => {
                setSelected(ev);
                setDrawerOpen(true);
              }}
              query={query}
              onQueryChange={setQuery}
              filter={filter}
              onFilterChange={setFilter}
              hasRun={hasRun}
              isLoading={isLoading}
            />

            <ChartsPanel
              runId={result?.run_id ?? null}
              events={events}
              selected={selected}
              onSelect={(ev) => setSelected(ev)}
            />
          </footer>
        </main>
      ) : (
        <main className="mc-subview">
          <div className="mc-subview-inner">
            {activeView === "projections" ? (
              <div className="glass-panel subview-card">
                <div className="projection-tabs">
                  {PROJECTION_VIEWS.map((view) => (
                    <button
                      key={view}
                      type="button"
                      className={projectionView === view ? "active" : ""}
                      onClick={() => setProjectionView(view)}
                    >
                      {view}
                    </button>
                  ))}
                </div>
                <Projection
                  view={projectionView}
                  events={events}
                  objectPositions={livePositions ?? result?.object_positions ?? []}
                  selected={selected}
                  onSelect={(ev) => {
                    setSelected(ev);
                    setDrawerOpen(true);
                  }}
                  objectsTracked={result?.objects_tracked ?? 0}
                  windowHours={result?.window_hours ?? controls.windowHours}
                  thresholdKm={result?.threshold_km ?? controls.thresholdKm}
                  generatedAt={result?.generated_at_iso ?? null}
                  mode={effectiveMode}
                  simOffsetHours={simOffsetHours}
                  onSimOffsetChange={handleSimOffsetChange}
                  canScrubTime={Boolean(result?.run_id)}
                />
              </div>
            ) : activeView === "queue" ? (
              <div className="glass-panel subview-card">
                <ThreatDock
                  events={events}
                  filtered={filtered}
                  selected={selected}
                  onSelect={(ev) => {
                    setSelected(ev);
                    setDrawerOpen(true);
                  }}
                  hasRun={hasRun}
                  lastRunTime={result ? `${isoTime(result.generated_at_iso)}Z` : null}
                />
              </div>
            ) : activeView === "history" ? (
              <HistoryPanel
                onLoadRun={handleLoadHistoricalRun}
                onSelectEvent={(ev) => {
                  setSelected(ev);
                  setDrawerOpen(true);
                }}
                pushToast={pushToast}
              />
            ) : (
              <MonitoringPanel
                useSampleDataDefault={controls.useSampleData}
                pushToast={pushToast}
              />
            )}
          </div>
        </main>
      )}

      {/* Existing rich analysis drawer (maneuvers, CDM upload, AI, pair history) */}
      <FlightDrawer
        event={drawerOpen ? selected : null}
        thresholdKm={result?.threshold_km ?? controls.thresholdKm}
        runId={result?.run_id ?? null}
        runContext={controls}
        onClose={() => setDrawerOpen(false)}
        pushToast={pushToast}
      />

      <Toasts toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
