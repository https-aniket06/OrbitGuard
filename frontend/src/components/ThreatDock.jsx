import { motion } from "framer-motion";
import { ArrowDownRight, ArrowUpRight, SatelliteDish } from "lucide-react";

import { eventKey, fmt, riskInt, sev } from "../constants";

function ThreatCard({ event, active, onClick }) {
  return (
    <motion.button
      className={`threat-card ${sev(event.urgency)} ${active ? "active" : ""}`}
      onClick={onClick}
      aria-pressed={active}
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      whileHover={{ scale: 1.025, y: -4, transition: { type: "spring", stiffness: 400, damping: 25 } }}
      transition={{ type: "spring", stiffness: 250, damping: 22 }}
    >
      <div className="threat-card-head">
        <span className={`threat-pill ${sev(event.urgency)}`}>
          <i /> {event.urgency}
        </span>
        <span className="risk-score">
          RISK <b>{riskInt(event.risk_score)}</b>
        </span>
      </div>
      <div className="threat-pair">
        <strong>{event.object_a}</strong>
        <ArrowDownRight size={14} />
        <strong>{event.object_b}</strong>
      </div>
      <div className="threat-meta">
        <span>
          <small>MISS</small>
          {fmt(event.miss_distance_km)} KM
        </span>
        <span>
          <small>REL VEL</small>
          {fmt(event.relative_velocity_kmps)} KM/S
        </span>
        <span>
          <small>TCA</small>
          {fmt(event.time_to_closest_approach_hours, 1)} H
        </span>
      </div>
      <div className="threat-bar">
        <i style={{ width: `${Math.min(100, riskInt(event.risk_score))}%` }} />
      </div>
      <div className="threat-ids">
        NORAD {event.norad_id_a} <span>×</span> {event.norad_id_b}
        <ArrowUpRight size={13} />
      </div>
    </motion.button>
  );
}

export default function ThreatDock({ events, filtered, selected, onSelect, hasRun, lastRunTime }) {
  const critical = events.filter((e) => e.urgency === "Critical").length;
  const high = events.filter((e) => e.urgency === "High").length;

  return (
    <aside className="threat-dock">
      <div className="dock-heading">
        <div>
          <p className="section-kicker">01 / PRIORITY QUEUE</p>
          <h1>Threat Board</h1>
        </div>
        <span className="queue-count">
          {String(events.length).padStart(2, "0")} <small>EVENTS</small>
        </span>
      </div>

      <div className="dock-summary">
        <span>
          <i className="red-dot" /> {critical} CRITICAL
        </span>
        <span>
          <i className="amber-dot" /> {high} HIGH
        </span>
        <span>
          <i className="green-dot" /> {critical === 0 ? "NOMINAL" : "ALERT"}
        </span>
      </div>

      <div className="threat-list">
        {filtered.length ? (
          filtered.map((event) => (
            <ThreatCard
              key={eventKey(event)}
              event={event}
              active={
                !!selected &&
                selected.norad_id_a === event.norad_id_a &&
                selected.norad_id_b === event.norad_id_b
              }
              onClick={() => onSelect(event)}
            />
          ))
        ) : (
          <div className="empty-state">
            <SatelliteDish size={22} />
            <b>{hasRun ? "NO MATCHING EVENTS" : "QUEUE EMPTY"}</b>
            <small>
              {hasRun
                ? "No conjunction in the current result set matches your search and urgency filter."
                : "Run the screening pipeline to populate the priority queue."}
            </small>
          </div>
        )}
      </div>

      <div className="dock-footer">
        CATALOG LAST UPDATED <b>{lastRunTime ?? "—"}</b>
        <span>
          SYNC <i />
        </span>
      </div>
    </aside>
  );
}
