import { useCallback, useEffect, useState } from "react";
import { Bell, CheckCircle2, Play, Plus, RefreshCw, ShieldAlert, Trash2, XCircle } from "lucide-react";

import {
  createWatchlist,
  deleteWatchlist,
  listAlerts,
  listNotifications,
  listWatchlists,
  runWatchlistNow,
  updateAlertState,
  updateWatchlist,
} from "../api";
import { isoStamp } from "../constants";
import Panel from "./Panel";

export default function MonitoringPanel({ useSampleDataDefault = false, pushToast }) {
  const [watchlists, setWatchlists] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [notifications, setNotifications] = useState([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [name, setName] = useState("");
  const [noradText, setNoradText] = useState("25544, 48274");
  const [intervalMinutes, setIntervalMinutes] = useState(60);
  const [windowHours, setWindowHours] = useState(24);
  const [thresholdKm, setThresholdKm] = useState(50);
  const [riskThreshold, setRiskThreshold] = useState(50);
  const [useSample, setUseSample] = useState(Boolean(useSampleDataDefault));

  const refreshAll = useCallback(async () => {
    setLoading(true);
    try {
      const [wl, al, nt] = await Promise.all([listWatchlists(), listAlerts(), listNotifications()]);
      setWatchlists(wl);
      setAlerts(al);
      setNotifications(nt);
    } catch (err) {
      pushToast?.({ tone: "error", title: "MONITORING LOAD FAILED", message: err.message });
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const handleCreate = async (e) => {
    e.preventDefault();
    const ids = noradText
      .split(/[\s,]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!name.trim()) {
      pushToast?.({ tone: "error", title: "VALIDATION", message: "Watchlist name is required." });
      return;
    }
    if (ids.length === 0) {
      pushToast?.({ tone: "error", title: "VALIDATION", message: "Enter at least one NORAD ID." });
      return;
    }
    setSubmitting(true);
    try {
      await createWatchlist({
        name: name.trim(),
        norad_ids: ids,
        enabled: true,
        catalog_group: "stations",
        use_sample_data: useSample,
        interval_minutes: Number(intervalMinutes),
        window_hours: Number(windowHours),
        threshold_km: Number(thresholdKm),
        step_seconds: 60,
        risk_alert_threshold: Number(riskThreshold),
        notification_channels: ["IN_APP"],
      });
      setName("");
      pushToast?.({ tone: "success", title: "WATCHLIST CREATED", message: "Persistent monitoring configured." });
      setSubmitting(false);
      await refreshAll();
    } catch (err) {
      pushToast?.({ tone: "error", title: "CREATE FAILED", message: err.message });
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggle = async (wl) => {
    try {
      await updateWatchlist(wl.watchlist_id, { enabled: !wl.enabled });
      await refreshAll();
    } catch (err) {
      pushToast?.({ tone: "error", title: "UPDATE FAILED", message: err.message });
    }
  };

  const handleRunNow = async (wl) => {
    setSubmitting(true);
    try {
      const res = await runWatchlistNow(wl.watchlist_id);
      pushToast?.({
        tone: "success",
        title: "WATCHLIST SCREENED",
        message: `${res.events_detected} event(s), ${res.alerts_created} new alert(s).`,
      });
      setSubmitting(false);
      await refreshAll();
    } catch (err) {
      pushToast?.({ tone: "error", title: "SCREENING FAILED", message: err.message });
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (wl) => {
    try {
      await deleteWatchlist(wl.watchlist_id);
      pushToast?.({ tone: "info", title: "WATCHLIST ARCHIVED", message: "Historical screening evidence preserved." });
      await refreshAll();
    } catch (err) {
      pushToast?.({ tone: "error", title: "DELETE FAILED", message: err.message });
    }
  };

  const handleAlertState = async (alertId, state) => {
    try {
      await updateAlertState(alertId, state);
      await refreshAll();
    } catch (err) {
      pushToast?.({ tone: "error", title: "ALERT UPDATE FAILED", message: err.message });
    }
  };

  return (
    <div className="monitoring-grid">
      <Panel className="monitoring-panel">
        <div className="monitoring-head">
          <div>
            <p className="section-kicker">PROTECTED ASSET WATCHLISTS</p>
            <h3>Automated Conjunction Monitoring</h3>
          </div>
          <button className="history-action-btn secondary" onClick={refreshAll} disabled={loading}>
            <RefreshCw size={12} /> REFRESH
          </button>
        </div>

        <p className="monitoring-disclaimer">
          Configurable demonstration thresholds (geometric 0–100 risk score). Not a validated operational collision criterion; Pc remains UNAVAILABLE without covariance.
        </p>

        <form className="watchlist-form" onSubmit={handleCreate}>
          <input
            type="text"
            placeholder="Watchlist name (e.g. LEO Stations)"
            value={name}
            onChange={(e) => setName(e.target.value)}
            aria-label="Watchlist name"
          />
          <input
            type="text"
            placeholder="NORAD IDs (comma-separated)"
            value={noradText}
            onChange={(e) => setNoradText(e.target.value)}
            aria-label="NORAD IDs"
          />
          <label>
            Interval (min)
            <input type="number" min={1} max={10080} value={intervalMinutes} onChange={(e) => setIntervalMinutes(e.target.value)} />
          </label>
          <label>
            Horizon (h)
            <input type="number" min={1} max={336} value={windowHours} onChange={(e) => setWindowHours(e.target.value)} />
          </label>
          <label>
            Threshold (km)
            <input type="number" min={1} max={5000} value={thresholdKm} onChange={(e) => setThresholdKm(e.target.value)} />
          </label>
          <label>
            Risk Alert (0-100)
            <input type="number" min={0} max={100} value={riskThreshold} onChange={(e) => setRiskThreshold(e.target.value)} />
          </label>
          <label className="watchlist-check">
            <input type="checkbox" checked={useSample} onChange={(e) => setUseSample(e.target.checked)} />
            SAMPLE MODE
          </label>
          <button type="submit" className="history-action-btn" disabled={submitting}>
            <Plus size={12} /> CREATE WATCHLIST
          </button>
        </form>

        {watchlists.length === 0 ? (
          <div className="empty-state">No protected watchlists configured yet.</div>
        ) : (
          <div className="watchlist-list">
            {watchlists.map((wl) => (
              <div key={wl.watchlist_id} className="watchlist-card">
                <div className="watchlist-card-top">
                  <div>
                    <b>{wl.name}</b>
                    <span className={`mode-badge ${wl.use_sample_data ? "sample" : "live"}`}>
                      {wl.use_sample_data ? "SAMPLE" : "LIVE"}
                    </span>
                    <span className="wl-status">{wl.enabled ? "ENABLED" : "PAUSED"} · {wl.last_status}</span>
                  </div>
                  <div className="watchlist-actions">
                    <button className="history-action-btn" onClick={() => handleRunNow(wl)} disabled={submitting}>
                      <Play size={11} /> RUN NOW
                    </button>
                    <button className="history-action-btn secondary" onClick={() => handleToggle(wl)}>
                      {wl.enabled ? "PAUSE" : "ENABLE"}
                    </button>
                    <button className="history-action-btn secondary" onClick={() => handleDelete(wl)} title="Archive watchlist">
                      <Trash2 size={11} />
                    </button>
                  </div>
                </div>
                <div className="watchlist-meta">
                  <span>NORADs: {wl.norad_ids.join(", ")}</span>
                  <span>Every {wl.interval_minutes}m · {wl.window_hours}h · ≤{wl.threshold_km}km · Risk ≥{wl.risk_alert_threshold}</span>
                  <span>Next: {wl.next_run_at_iso ? isoStamp(wl.next_run_at_iso) : "Paused"}</span>
                </div>
                {wl.last_error ? <div className="wl-error">{wl.last_error}</div> : null}
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Panel className="monitoring-panel">
        <div className="monitoring-head">
          <div>
            <p className="section-kicker">ALERT LIFECYCLE & NOTIFICATIONS</p>
            <h3><ShieldAlert size={14} /> Active Alerts ({alerts.length}) · <Bell size={14} /> Notifications ({notifications.length})</h3>
          </div>
        </div>
        {alerts.length === 0 ? (
          <div className="empty-state">No conjunction alerts triggered yet.</div>
        ) : (
          <div className="alert-list">
            {alerts.map((al) => (
              <div key={al.alert_id} className="alert-card">
                <div className="watchlist-card-top">
                  <div>
                    <b>{al.object_a} × {al.object_b}</b>
                    <span className={`mode-badge ${al.mode === "SAMPLE" ? "sample" : "live"}`}>{al.mode}</span>
                    <span className="wl-status">{al.state} (×{al.occurrence_count})</span>
                  </div>
                  <div className="watchlist-actions">
                    <button className="history-action-btn secondary" onClick={() => handleAlertState(al.alert_id, "ACKNOWLEDGED")}>
                      ACK
                    </button>
                    <button className="history-action-btn secondary" onClick={() => handleAlertState(al.alert_id, "RESOLVED")}>
                      <CheckCircle2 size={11} /> RESOLVE
                    </button>
                    <button className="history-action-btn secondary" onClick={() => handleAlertState(al.alert_id, "DISMISSED")}>
                      <XCircle size={11} /> DISMISS
                    </button>
                  </div>
                </div>
                <div className="watchlist-meta">
                  <span>Miss: {al.miss_distance_km.toFixed(3)} km · Risk: {al.risk_score.toFixed(1)}/100 · Pc: {al.collision_probability != null ? al.collision_probability.toExponential(2) : "UNAVAILABLE"}</span>
                  <span>TCA: {al.tca_iso}</span>
                </div>
              </div>
            ))}
          </div>
        )}
        {notifications.length > 0 ? (
          <div style={{ marginTop: 14 }}>
            <p className="section-kicker" style={{ marginBottom: 8 }}>NOTIFICATION LOG ({notifications.length})</p>
            <div className="alert-list">
              {notifications.slice(0, 10).map((nt) => (
                <div key={nt.notification_id} className="alert-card">
                  <div className="watchlist-card-top">
                    <div>
                      <b>{nt.channel}</b>
                      <span className="wl-status">{nt.status}</span>
                    </div>
                    <span className="watchlist-meta">{isoStamp(nt.created_at_iso)}</span>
                  </div>
                  <div className="watchlist-meta">{nt.message}</div>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
