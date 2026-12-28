import { Clock3, Compass, Gauge, Target } from "lucide-react";

import { fmt, riskInt } from "../constants";
import GenericSatellite from "./GenericSatellite";
import SeverityBadge from "./SeverityBadge";

/**
 * Bottom-left dock panel: selected object telemetry.
 * Includes the generic unbranded satellite model labelled "Illustrative"
 * and a vertical relative-velocity gauge styled after the reference image.
 */
export default function TelemetryCard({ event, objectPosition }) {
  if (!event) {
    return (
      <section className="dock-card glass-panel telemetry-card" aria-label="Selected object telemetry">
        <div className="dock-card-head">
          <span className="section-label">Selected Telemetry</span>
        </div>
        <div className="telemetry-empty">
          <GenericSatellite compact />
          <p>Select a conjunction event to inspect primary object telemetry and relative velocity.</p>
        </div>
      </section>
    );
  }

  const relVel = Number(event.relative_velocity_kmps) || 0;
  // RISK_VELOCITY_REFERENCE_KMPS = 15.0 in backend/app/config.py
  const maxRef = 15;
  const fillPct = Math.max(0, Math.min(100, (relVel / maxRef) * 100));
  const ticks = [15, 12, 9, 6, 3, 0];

  return (
    <section className="dock-card glass-panel telemetry-card" aria-label="Selected object telemetry">
      <div className="dock-card-head">
        <div>
          <span className="section-label">{event.object_a}</span>
          <span className="telemetry-norad tabular">NORAD {event.norad_id_a}</span>
        </div>
        <SeverityBadge urgency={event.urgency} compact />
      </div>

      <div className="telemetry-body">
        <div className="telemetry-left">
          <GenericSatellite compact />
        </div>

        <div className="telemetry-metrics">
          {/* Vertical relative-velocity gauge */}
          <div className="vel-gauge" aria-label={`Relative velocity ${fmt(relVel, 2)} kilometers per second`}>
            <div className="vel-scale" aria-hidden="true">
              {ticks.map((t) => (
                <span key={t} className="tabular">
                  {t}
                </span>
              ))}
            </div>
            <div className="vel-track" aria-hidden="true">
              <div className="vel-fill" style={{ height: `${fillPct}%` }} />
              <div className="vel-marker" style={{ bottom: `${fillPct}%` }} />
            </div>
            <div className="vel-readout">
              <span className="vel-value tabular">
                {fmt(relVel, 2)}
                <small> km/s</small>
              </span>
              <span className="vel-label">Relative velocity</span>
              <span className="vel-sub">
                {objectPosition?.altitude_km != null
                  ? `Alt ${fmt(objectPosition.altitude_km, 0)} km`
                  : `Risk ${riskInt(event.risk_score)} / 100`}
              </span>
            </div>
          </div>

          {/* Two compact real-data tiles */}
          <div className="telemetry-tiles">
            <div className="mini-tile">
              <Target size={14} strokeWidth={1.5} className="cyan-icon" aria-hidden="true" />
              <div>
                <span className="mini-tile-label">Miss distance</span>
                <strong className="tabular">{fmt(event.miss_distance_km, 2)} km</strong>
              </div>
            </div>
            <div className="mini-tile">
              <Clock3 size={14} strokeWidth={1.5} className="amber-icon" aria-hidden="true" />
              <div>
                <span className="mini-tile-label">Time to TCA</span>
                <strong className="tabular">{fmt(event.time_to_closest_approach_hours, 1)} h</strong>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
