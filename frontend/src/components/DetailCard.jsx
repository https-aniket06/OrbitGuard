import { ExternalLink, Satellite } from "lucide-react";

import { fmt, isoStamp, riskInt } from "../constants";
import GenericSatellite from "./GenericSatellite";
import SeverityBadge from "./SeverityBadge";

/**
 * Right floating frosted card for the selected conjunction.
 * Matches the reference's vertical card with bottom red glow when critical.
 */
export default function DetailCard({ event, thresholdKm, onOpenDrawer, isLoading }) {
  if (isLoading && !event) {
    return (
      <aside className="detail-card glass-panel is-loading" aria-label="Selected conjunction detail">
        <div className="detail-skeleton-head" />
        <div className="detail-skeleton-sat" />
        <div className="detail-skeleton-row" />
        <div className="detail-skeleton-row" />
        <div className="detail-skeleton-row" />
      </aside>
    );
  }

  if (!event) {
    return (
      <aside className="detail-card glass-panel is-empty" aria-label="Selected conjunction detail">
        <div className="detail-card-head">
          <div className="detail-title-group">
            <Satellite size={16} strokeWidth={1.5} className="muted-icon" />
            <span>No Event Selected</span>
          </div>
        </div>
        <GenericSatellite className="detail-sat-model" />
        <p className="detail-empty-copy">
          Select a conjunction from the ranked table below or run screening to inspect orbital proximity data.
        </p>
      </aside>
    );
  }

  const score = Number(event.risk_score) || 0;
  const glowClass = score >= 70 ? "detail-critical" : score >= 40 ? "detail-high" : "detail-low";
  const scoreClass = score >= 70 ? "critical" : score >= 40 ? "high" : "low";
  const pc = event.probability?.collision_probability;
  const maxAge = event.provenance?.max_tle_age_hours;
  const isStale = Boolean(event.provenance?.is_stale_tle);

  return (
    <aside
      className={`detail-card glass-panel ${glowClass}`}
      aria-label={`Conjunction detail for ${event.object_a} and ${event.object_b}`}
    >
      <div className="detail-card-head">
        <div className="detail-title-group">
          <Satellite size={16} strokeWidth={1.5} className="cyan-icon" />
          <div>
            <h3>{event.object_a}</h3>
            <span className="detail-sub">NORAD {event.norad_id_a}</span>
          </div>
        </div>
        <SeverityBadge urgency={event.urgency} compact />
      </div>

      <GenericSatellite className="detail-sat-model" />

      <div className="detail-pair-line">
        <span className="section-label">Secondary Object</span>
        <strong>
          {event.object_b} <small className="tabular">{event.norad_id_b}</small>
        </strong>
      </div>

      <dl className="detail-rows">
        <div>
          <dt>Risk score</dt>
          <dd className="tabular">
            <span className={`score-text-${scoreClass}`}>{riskInt(event.risk_score)}</span>
            <span className="muted-unit"> / 100</span>
          </dd>
        </div>
        <div>
          <dt>Miss distance</dt>
          <dd className="tabular">
            {fmt(event.miss_distance_km, 2)} <span className="muted-unit">km</span>
          </dd>
        </div>
        <div>
          <dt>Rel. velocity</dt>
          <dd className="tabular">
            {fmt(event.relative_velocity_kmps, 2)} <span className="muted-unit">km/s</span>
          </dd>
        </div>
        <div>
          <dt>TCA</dt>
          <dd className="tabular">
            T+{fmt(event.time_to_closest_approach_hours, 1)} h
            <small className="detail-sub-ts">{isoStamp(event.closest_approach_iso)}</small>
          </dd>
        </div>
        <div>
          <dt>Max TLE age</dt>
          <dd className={`tabular ${isStale ? "amber-val" : ""}`}>
            {maxAge != null ? `${fmt(maxAge, 1)} h${isStale ? " (Stale)" : ""}` : "Unavailable"}
          </dd>
        </div>
        {pc != null ? (
          <div>
            <dt>Collision prob. (Pc)</dt>
            <dd className="tabular cyan-val">{pc.toExponential(2)}</dd>
          </div>
        ) : null}
      </dl>

      <div className="detail-card-foot">
        <button
          type="button"
          className="detail-action-btn"
          onClick={onOpenDrawer}
        >
          <span>Analysis &amp; Maneuvers</span>
          <ExternalLink size={13} strokeWidth={1.5} />
        </button>
        <p className="detail-honesty-note">
          Threshold {thresholdKm} km · {pc != null ? "Pc from covariance" : "No covariance — Pc unavailable"}
        </p>
      </div>

      {/* Bottom severity glow gradient */}
      <div className="detail-bottom-glow" aria-hidden="true" />
    </aside>
  );
}
