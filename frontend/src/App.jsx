import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Download, History, Radio, Satellite } from "lucide-react";

import { getHealth, runConjunctionPipeline } from "./api";
import {
  CATALOG_GROUPS,
  PROJECTION_VIEWS,
  deriveMetrics,
  isoStamp,
  isoTime,
} from "./constants";

import ControlDeck from "./components/ControlDeck";
import DeckHeader from "./components/DeckHeader";
import FlightDrawer from "./components/FlightDrawer";
import HistoryPanel from "./components/HistoryPanel";
import KpiStrip from "./components/KpiStrip";
import LedgerPanel from "./components/LedgerPanel";
import Panel from "./components/Panel";
import ParticleField from "./components/ParticleField";
import Projection from "./components/Projection";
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
    ({ tone = "info", title, message, ttl = 7000 }) => {
      const id = ++toastId.current;
      setToasts((current) => [...current.slice(-3), { id, tone, title, message }]);
      if (ttl) setTimeout(() => dismissToast(id), ttl);
    },
    [dismissToast],
  );

  /* ---------------- health ---------------- */
  const [health, setHealth] = useState({
    status: "checking",
    version: "—",
    sample_data_available: false,
  });
  // Only toast about a lost backend once per outage, not every 30s.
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
        });
        if (wasDown.current) {
          wasDown.current = false;
          pushToast({ tone: "success", title: "BACKEND RECONNECTED", message: "Screening pipeline is available again." });
        }
      } catch (error) {
        if (cancelled) return;
        setHealth({ status: "down", version: "—", sample_data_available: false });
        if (!wasDown.current) {
          wasDown.current = true;
          pushToast({ tone: "error", title: "BACKEND DISCONNECTED", message: error.message, ttl: 12000 });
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

  /* ---------------- pipeline controls ---------------- */
  const [controls, setControls] = useState({
    group: "stations",
    thresholdKm: 25,
    windowHours: 72,
    stepSeconds: 60,
    useSampleData: false,
    forceRefresh: false,
  });

  const setControl = useCallback((key, value) => {
    setControls((current) => ({ ...current, [key]: value }));
  }, []);

  /* ---------------- screening results ---------------- */
  const [result, setResult] = useState(null); // full ConjunctionResponse
  const [isLoading, setIsLoading] = useState(false);
  const [progress, setProgress] = useState({ value: 0, label: "IDLE" });
  const [selected, setSelected] = useState(null);
  const [filter, setFilter] = useState("All");
  const [query, setQuery] = useState("");
  const [projectionView, setProjectionView] = useState(PROJECTION_VIEWS[0]);
  const [activeView, setActiveView] = useState("screening"); // "screening" | "history"

  const events = result?.events ?? [];
  const hasRun = result !== null;
  const effectiveMode = result?.provenance?.mode ?? (controls.useSampleData ? "SAMPLE" : "LIVE");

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
    setSelected(null);
    setFilter("All");
    setActiveView("screening");
  }, []);

  const runPipeline = useCallback(async () => {
    setIsLoading(true);
    setSelected(null);
    setProgress({ value: 8, label: "FETCHING TLE CATALOG" });

    // The backend does the whole run in one synchronous POST, so there is no
    // real progress stream to subscribe to. This is an indicative ramp that
    // mirrors the pipeline's actual stages; it never reaches 100% until the
    // response lands, so it can't imply completion that hasn't happened.
    const stages = [
      { at: 900, value: 32, label: "PROPAGATING SGP4 ORBITS" },
      { at: 2200, value: 58, label: "SCREENING OBJECT PAIRS" },
      { at: 4200, value: 78, label: "SCORING CONJUNCTIONS" },
      { at: 8000, value: 90, label: "FINALISING" },
    ];
    const timers = stages.map((stage) =>
      setTimeout(() => setProgress({ value: stage.value, label: stage.label }), stage.at),
    );

    try {
      const data = await runConjunctionPipeline(controls);
      setProgress({ value: 100, label: "COMPLETE" });
      setResult(data);
      setFilter("All");

      const groupLabel =
        CATALOG_GROUPS.find((g) => g.value === data.group)?.label ?? data.group;

      if (!data.events.length) {
        pushToast({
          tone: "warn",
          title: "NO CONJUNCTIONS FOUND",
          message: `Screened ${data.objects_tracked} objects in "${groupLabel}" over ${data.window_hours} h. Nothing came within ${data.threshold_km} km. Try raising the distance threshold or widening the forecast window.`,
          ttl: 11000,
        });
      } else {
        const critical = data.events.filter((e) => e.urgency === "Critical").length;
        pushToast({
          tone: critical > 0 ? "warn" : "success",
          title: `SCREENING COMPLETE — ${data.events.length} EVENT${data.events.length === 1 ? "" : "S"}`,
          message: `${data.objects_tracked} objects tracked in "${groupLabel}". ${critical} critical (TCA < 6 h).`,
        });
      }
    } catch (error) {
      pushToast({ tone: "error", title: "SCREENING FAILED", message: error.message, ttl: 14000 });
      setProgress({ value: 0, label: "FAILED" });
    } finally {
      timers.forEach(clearTimeout);
      setIsLoading(false);
    }
  }, [controls, pushToast]);

  /* ---------------- search + urgency filtering ---------------- */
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

  /* ---------------- export ---------------- */
  const exportReport = useCallback(() => {
    if (!result) {
      pushToast({
        tone: "info",
        title: "NOTHING TO EXPORT",
        message: "Run the screening pipeline first.",
      });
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
    pushToast({ tone: "success", title: "REPORT EXPORTED", message: `${result.events.length} events written to JSON.` });
  }, [result, pushToast]);

  return (
    <main className="command-deck">
      <ParticleField />

      <DeckHeader
        health={health}
        utc={utc}
        events={events}
        useSampleData={controls.useSampleData}
      />

      <div className="deck-layout">
        <ThreatDock
          events={events}
          filtered={filtered}
          selected={selected}
          onSelect={setSelected}
          hasRun={hasRun}
          lastRunTime={result ? `${isoTime(result.generated_at_iso)}Z` : null}
        />

        <section className="main-deck">
          <div className="deck-title">
            <div>
              <p className="section-kicker">ORBITAL SITUATIONAL AWARENESS</p>
              <h2>
                Conjunction <span>Command Center</span>
              </h2>
            </div>
            <div className="title-actions">
              <div className="deck-mode-tabs">
                <button
                  className={activeView === "screening" ? "active" : ""}
                  onClick={() => setActiveView("screening")}
                >
                  <Satellite size={12} /> SCREENING
                </button>
                <button
                  className={activeView === "history" ? "active" : ""}
                  onClick={() => setActiveView("history")}
                >
                  <History size={12} /> HISTORY
                </button>
              </div>
              <span className={effectiveMode === "SAMPLE" ? "mode-indicator sample" : "mode-indicator"}>
                <motion.i
                  className="telemetry-pulse"
                  animate={{
                    opacity: [0.35, 1, 0.35],
                    scale: [1, 1.35, 1],
                    backgroundColor:
                      effectiveMode === "SAMPLE"
                        ? ["#d7a33d", "#e5b85c", "#d7a33d"]
                        : ["#74b49b", "#98d9d1", "#e54657"],
                  }}
                  transition={{ duration: 2, repeat: Infinity }}
                />
                <Radio size={13} /> {effectiveMode === "SAMPLE" ? "SAMPLE MODE" : "LIVE TELEMETRY"}
              </span>
              <button onClick={exportReport} aria-label="Export screening report" title="Export screening report as JSON">
                <Download size={15} />
              </button>
            </div>
          </div>

          {result?.provenance ? (
            <div className={`provenance-banner ${result.provenance.mode === "SAMPLE" ? "sample" : ""}`}>
              <div>
                <span className={`mode-badge ${result.provenance.mode === "SAMPLE" ? "sample" : "live"}`}>
                  {result.provenance.mode}
                </span>
                <b>SOURCE: {result.provenance.data_source}</b>
                <span>RETRIEVED: {isoStamp(result.provenance.retrieved_at_iso)}</span>
                <span>
                  COVARIANCE: {result.provenance.covariance_available ? "AVAILABLE" : "UNAVAILABLE (Pc NOT COMPUTED)"}
                </span>
              </div>
              {result.provenance.stale_objects_count > 0 || result.provenance.api_fetch_error ? (
                <div className="provenance-warn">
                  <AlertTriangle size={13} />
                  <span>
                    {result.provenance.stale_objects_count > 0
                      ? `${result.provenance.stale_objects_count} stale TLE(s) (>${result.provenance.stale_tle_threshold_hours}h old). `
                      : ""}
                    {result.provenance.api_fetch_error ? `API fetch note: ${result.provenance.api_fetch_error}` : ""}
                  </span>
                </div>
              ) : null}
            </div>
          ) : null}

          {activeView === "history" ? (
            <HistoryPanel
              onLoadRun={handleLoadHistoricalRun}
              onSelectEvent={(ev) => setSelected(ev)}
              pushToast={pushToast}
            />
          ) : (
            <>
              <KpiStrip metrics={metrics} thresholdKm={controls.thresholdKm} hasRun={hasRun} />

              <Panel className={`projection-panel ${isLoading ? "is-scanning" : ""}`}>
                <div className="projection-tabs">
                  {PROJECTION_VIEWS.map((view) => (
                    <button
                      key={view}
                      className={projectionView === view ? "active" : ""}
                      onClick={() => setProjectionView(view)}
                    >
                      {view}
                    </button>
                  ))}
                </div>
                <AnimatePresence mode="wait">
                  <motion.div
                    key={projectionView}
                    initial={{ opacity: 0, x: 18 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: -18 }}
                    transition={{ duration: 0.28 }}
                  >
                    <Projection
                      view={projectionView}
                      events={events}
                      selected={selected}
                      onSelect={setSelected}
                      objectsTracked={result?.objects_tracked ?? 0}
                      windowHours={result?.window_hours ?? controls.windowHours}
                      thresholdKm={result?.threshold_km ?? controls.thresholdKm}
                      generatedAt={result?.generated_at_iso ?? null}
                    />
                  </motion.div>
                </AnimatePresence>
                {isLoading ? (
                  <motion.div
                    className="scanline-beam"
                    initial={{ y: "-10%" }}
                    animate={{ y: "110%" }}
                    transition={{ duration: 0.9, ease: "linear", repeat: Infinity }}
                  />
                ) : null}
              </Panel>

              <LedgerPanel
                events={events}
                filtered={filtered}
                selected={selected}
                onSelect={setSelected}
                query={query}
                onQueryChange={setQuery}
                filter={filter}
                onFilterChange={setFilter}
                hasRun={hasRun}
              />
            </>
          )}
        </section>

        <ControlDeck
          controls={controls}
          setControl={setControl}
          onRun={runPipeline}
          isLoading={isLoading}
          progress={progress}
          health={health}
        />
      </div>

      <FlightDrawer
        event={selected}
        thresholdKm={result?.threshold_km ?? controls.thresholdKm}
        runId={result?.run_id ?? null}
        runContext={controls}
        onClose={() => setSelected(null)}
        pushToast={pushToast}
      />

      <Toasts toasts={toasts} onDismiss={dismissToast} />
    </main>
  );
}
