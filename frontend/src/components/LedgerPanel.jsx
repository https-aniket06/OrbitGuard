import { motion } from "framer-motion";
import { ArrowDownRight, ArrowUpRight, Search, SearchX } from "lucide-react";

import Panel from "./Panel";
import { URGENCY_FILTERS, eventKey, fmt, sev } from "../constants";

export default function LedgerPanel({
  events,
  filtered,
  selected,
  onSelect,
  query,
  onQueryChange,
  filter,
  onFilterChange,
  hasRun,
}) {
  /** Per-tab counts so the filter chips are informative, not just decorative. */
  const countFor = (name) =>
    name === "All" ? events.length : events.filter((e) => e.urgency === name).length;

  return (
    <Panel className="ledger-panel">
      <div className="ledger-head">
        <div>
          <p className="section-kicker">02 / SCREENING OUTPUT</p>
          <h3>Precision Event Ledger</h3>
        </div>
        <div className="ledger-tools">
          <div className="precision-search">
            <Search size={14} />
            <input
              aria-label="Search by satellite name or NORAD ID"
              placeholder="SEARCH CATALOG"
              value={query}
              onChange={(e) => onQueryChange(e.target.value)}
            />
          </div>
          <div className="filter-chips" role="tablist" aria-label="Filter events by urgency">
            {URGENCY_FILTERS.map((item) => (
              <button
                key={item}
                role="tab"
                aria-selected={filter === item}
                className={filter === item ? "active" : ""}
                onClick={() => onFilterChange(item)}
              >
                {item} {countFor(item)}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="ledger-list">
        {filtered.length ? (
          filtered.map((event) => {
            const isSelected =
              !!selected &&
              selected.norad_id_a === event.norad_id_a &&
              selected.norad_id_b === event.norad_id_b;
            return (
              <motion.button
                className={`ledger-row ${isSelected ? "selected" : ""}`}
                key={eventKey(event)}
                onClick={() => onSelect(event)}
                title="Open flight analysis"
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                whileHover={{
                  scale: 1.025,
                  y: -4,
                  transition: { type: "spring", stiffness: 400, damping: 25 },
                }}
              >
                <span className={`ledger-status ${sev(event.urgency)}`}>
                  <i />
                  {event.urgency}
                </span>
                <span className="ledger-object">
                  <b>{event.object_a}</b>
                  <small>{event.norad_id_a}</small>
                </span>
                <ArrowDownRight size={14} />
                <span className="ledger-object">
                  <b>{event.object_b}</b>
                  <small>{event.norad_id_b}</small>
                </span>
                <span>
                  <small>MISS DISTANCE</small>
                  <b>{fmt(event.miss_distance_km)} KM</b>
                </span>
                <span>
                  <small>REL VELOCITY</small>
                  <b>{fmt(event.relative_velocity_kmps)} KM/S</b>
                </span>
                <span>
                  <small>TCA</small>
                  <b>{fmt(event.time_to_closest_approach_hours, 1)} H</b>
                </span>
                <ArrowUpRight size={15} />
              </motion.button>
            );
          })
        ) : (
          <div className="empty-state">
            <SearchX size={24} />
            <b>{hasRun ? "NO EVENTS MATCH FILTER" : "AWAITING SCREENING RUN"}</b>
            <small>
              {hasRun
                ? "Try clearing the search box or switching the urgency tab back to All."
                : "Configure the pipeline on the right and hit INITIALIZE SCREENING to load conjunction events from the backend."}
            </small>
          </div>
        )}
      </div>

      {filtered.length ? (
        <span className="ledger-count">
          SHOWING {filtered.length} OF {events.length} EVENT{events.length === 1 ? "" : "S"}
        </span>
      ) : null}
    </Panel>
  );
}
