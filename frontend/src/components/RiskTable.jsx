import { useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Search, SearchX } from "lucide-react";

import { URGENCY_FILTERS, eventKey, fmt, riskInt } from "../constants";
import SeverityBadge from "./SeverityBadge";

const PAGE_SIZE = 4;

/**
 * Bottom-center dock panel: ranked risk table with urgency tabs, search,
 * non-color-only severity badges, tabular numbers, and pagination.
 */
export default function RiskTable({
  events,
  filtered,
  selected,
  onSelect,
  onOpenDetail,
  query,
  onQueryChange,
  filter,
  onFilterChange,
  hasRun,
  isLoading,
}) {
  const [page, setPage] = useState(0);

  const countFor = (name) =>
    name === "All" ? events.length : events.filter((e) => e.urgency === name).length;

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);

  const pageRows = useMemo(() => {
    const start = safePage * PAGE_SIZE;
    return filtered.slice(start, start + PAGE_SIZE);
  }, [filtered, safePage]);

  const handleFilter = (item) => {
    onFilterChange(item);
    setPage(0);
  };

  const handleSearch = (val) => {
    onQueryChange(val);
    setPage(0);
  };

  return (
    <section className="dock-card glass-panel risk-table-card" aria-label="Ranked conjunction events">
      <div className="risk-table-toolbar">
        <div className="pill-tabs" role="tablist" aria-label="Filter events by urgency">
          {URGENCY_FILTERS.map((item) => {
            const count = countFor(item);
            if (item !== "All" && count === 0 && filter !== item) return null;
            return (
              <button
                key={item}
                type="button"
                role="tab"
                aria-selected={filter === item}
                className={`pill-tab ${filter === item ? "active" : ""}`}
                onClick={() => handleFilter(item)}
              >
                <span>{item}</span>
                <b className="tabular">{count}</b>
              </button>
            );
          })}
        </div>

        <label className="table-search">
          <Search size={13} strokeWidth={1.5} aria-hidden="true" />
          <input
            type="search"
            aria-label="Search conjunctions by object name or NORAD ID"
            placeholder="Search name / NORAD"
            value={query}
            onChange={(e) => handleSearch(e.target.value)}
          />
        </label>
      </div>

      <div className="risk-table-scroll">
        {isLoading && !events.length ? (
          <div className="table-state">
            <div className="loading-dot-ring" />
            <span>Running SGP4 screening on sample catalog…</span>
          </div>
        ) : pageRows.length ? (
          <table className="risk-table">
            <thead>
              <tr>
                <th scope="col">Severity</th>
                <th scope="col">Pair</th>
                <th scope="col" className="num">Risk</th>
                <th scope="col" className="num">Miss</th>
                <th scope="col" className="num">Rel. v</th>
                <th scope="col" className="num">TCA</th>
              </tr>
            </thead>
            <tbody>
              {pageRows.map((ev) => {
                const isSelected =
                  selected &&
                  selected.norad_id_a === ev.norad_id_a &&
                  selected.norad_id_b === ev.norad_id_b;
                return (
                  <tr
                    key={eventKey(ev)}
                    className={isSelected ? "is-selected" : ""}
                    onClick={() => onSelect(ev)}
                    onDoubleClick={() => onOpenDetail?.(ev)}
                    tabIndex={0}
                    aria-selected={Boolean(isSelected)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect(ev);
                      }
                    }}
                  >
                    <td>
                      <SeverityBadge urgency={ev.urgency} compact />
                    </td>
                    <td className="pair-cell" title={`${ev.object_a} (${ev.norad_id_a}) × ${ev.object_b} (${ev.norad_id_b})`}>
                      <strong>{ev.object_a}</strong>
                      <span className="pair-sep"> × </span>
                      <span className="pair-b">{ev.object_b}</span>
                    </td>
                    <td className="num tabular">
                      <strong>{riskInt(ev.risk_score)}</strong>
                    </td>
                    <td className="num tabular">{fmt(ev.miss_distance_km, 2)}</td>
                    <td className="num tabular">{fmt(ev.relative_velocity_kmps, 2)}</td>
                    <td className="num tabular">{fmt(ev.time_to_closest_approach_hours, 1)} h</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <div className="table-state">
            <SearchX size={20} strokeWidth={1.5} className="muted-icon" />
            <span>
              {hasRun
                ? "No conjunction events match the current filter."
                : "No screening results yet. Click Pipeline on the left to run screening."}
            </span>
          </div>
        )}
      </div>

      <div className="risk-table-footer tabular">
        <span>
          {filtered.length
            ? `${safePage * PAGE_SIZE + 1}–${Math.min((safePage + 1) * PAGE_SIZE, filtered.length)} of ${filtered.length} events`
            : "0 events"}
        </span>
        <div className="pager">
          <span>
            Page {String(safePage + 1).padStart(2, "0")} / {String(totalPages).padStart(2, "0")}
          </span>
          <button
            type="button"
            className="pager-btn"
            disabled={safePage === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            aria-label="Previous page"
          >
            <ChevronLeft size={14} strokeWidth={1.5} />
          </button>
          <button
            type="button"
            className="pager-btn"
            disabled={safePage >= totalPages - 1}
            onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
            aria-label="Next page"
          >
            <ChevronRight size={14} strokeWidth={1.5} />
          </button>
        </div>
      </div>
    </section>
  );
}
