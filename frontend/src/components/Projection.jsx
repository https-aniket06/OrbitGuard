import { motion } from "framer-motion";
import { fmt, isoTime, riskInt, sev } from "../constants";

/* ------------------------------------------------------------------ *
 * Shared defs (gradients + glow filter) reused by every view.
 * ------------------------------------------------------------------ */
function Defs() {
  return (
    <defs>
      <radialGradient id="earth" cx="35%" cy="28%">
        <stop stopColor="#5c6967" />
        <stop offset=".55" stopColor="#2b3535" />
        <stop offset="1" stopColor="#11191a" />
      </radialGradient>
      <filter id="glow">
        <feGaussianBlur stdDeviation="5" result="b" />
        <feMerge>
          <feMergeNode in="b" />
          <feMergeNode in="SourceGraphic" />
        </feMerge>
      </filter>
    </defs>
  );
}

/* ------------------------------------------------------------------ *
 * 1. RADAR VIEW — Real 2D TEME Equatorial-Plane (X-Y) Projection.
 *    Plots Earth to scale (R_E = 6378.137 km), every SGP4-propagated
 *    screened object at its real TEME (x, y) coordinates, and every
 *    flagged conjunction event at its real TCA position.
 * ------------------------------------------------------------------ */
const EARTH_RADIUS_KM = 6378.137;

function RadarView({ events, objectPositions, focus, onSelect, mode }) {
  const W = 900;
  const H = 530;
  const CX = 450;
  const CY = 265;
  const MAX_R_PX = 225;

  const validPositions = (objectPositions ?? []).filter(
    (p) => Array.isArray(p.position_km) && p.position_km.length >= 2 && Number.isFinite(p.position_km[0]),
  );

  const eventCoords = (events ?? []).flatMap((e) => {
    const pts = [];
    if (Array.isArray(e.position_a_km)) pts.push(e.position_a_km);
    if (Array.isArray(e.position_b_km)) pts.push(e.position_b_km);
    return pts;
  });

  const allRadiiKm = [
    EARTH_RADIUS_KM + 1200,
    ...validPositions.map((p) => Math.hypot(p.position_km[0], p.position_km[1])),
    ...eventCoords.map((c) => Math.hypot(c[0], c[1])),
  ];
  const maxKm = Math.max(...allRadiiKm, EARTH_RADIUS_KM + 1200) * 1.08;
  const scale = MAX_R_PX / maxKm;

  const toX = (xKm) => CX + xKm * scale;
  const toY = (yKm) => CY - yKm * scale; // +Y up in SVG
  const earthPx = EARTH_RADIUS_KM * scale;

  const ringAltitudesKm = maxKm > 20000 ? [2000, 10000, 20000, 35786] : [500, 1000, 2000];
  const hasData = validPositions.length > 0 || (events ?? []).length > 0;

  return (
    <motion.svg
      className="projection-svg"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label="Real SGP4 TEME equatorial-plane orbital projection"
      initial={{ opacity: 0, scale: 0.98 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.5 }}
    >
      <Defs />

      {/* TEME equatorial axes */}
      <line className="view-grid-line" x1={CX - MAX_R_PX - 20} x2={CX + MAX_R_PX + 20} y1={CY} y2={CY} />
      <line className="view-grid-line" x1={CX} x2={CX} y1={CY - MAX_R_PX - 15} y2={CY + MAX_R_PX + 15} />
      <text className="view-axis-label" x={CX + MAX_R_PX + 8} y={CY - 6}>
        +X TEME
      </text>
      <text className="view-axis-label" x={CX + 6} y={CY - MAX_R_PX - 4}>
        +Y TEME
      </text>

      {/* Altitude reference rings */}
      {ringAltitudesKm
        .filter((alt) => EARTH_RADIUS_KM + alt < maxKm)
        .map((alt) => {
          const rPx = (EARTH_RADIUS_KM + alt) * scale;
          return (
            <g key={alt}>
              <circle className="orbit-track orbit-track-two" cx={CX} cy={CY} r={rPx} />
              <text className="view-axis-label" x={CX + rPx * 0.707 + 4} y={CY - rPx * 0.707}>
                {alt} KM
              </text>
            </g>
          );
        })}

      {/* Earth disk to scale */}
      <circle className="earth" cx={CX} cy={CY} r={earthPx} fill="url(#earth)" />
      <text x={CX} y={CY - 4} textAnchor="middle" className="earth-label">
        EARTH
      </text>
      <text x={CX} y={CY + 13} textAnchor="middle" className="earth-label-sub">
        TEME X-Y ({mode ?? "LIVE"})
      </text>

      {/* Real SGP4-propagated screened objects */}
      {validPositions.map((obj) => {
        const x = toX(obj.position_km[0]);
        const y = toY(obj.position_km[1]);
        const zKm = obj.position_km[2] ?? 0;
        const isInFocus = focus && (focus.norad_id_a === obj.norad_id || focus.norad_id_b === obj.norad_id);
        return (
          <g key={obj.norad_id} className={`projection-node ${isInFocus ? "cyan-node" : ""}`}>
            <circle cx={x} cy={y} r={isInFocus ? 4.5 : 2.6} fill={isInFocus ? "#98d9d1" : "#74b49b"} opacity={0.85} />
            <title>
              {obj.name} (NORAD {obj.norad_id}) — Alt {fmt(obj.altitude_km, 1)} km | TEME X={fmt(obj.position_km[0], 1)}, Y=
              {fmt(obj.position_km[1], 1)}, Z={fmt(zKm, 1)} km (out-of-plane Z not plotted)
            </title>
          </g>
        );
      })}

      {/* Real conjunction TCA markers */}
      {(events ?? []).map((ev) => {
        if (!Array.isArray(ev.position_a_km) || ev.position_a_km.length < 2) return null;
        const x = toX(ev.position_a_km[0]);
        const y = toY(ev.position_a_km[1]);
        const zA = ev.position_a_km[2] ?? 0;
        const zB = Array.isArray(ev.position_b_km) ? (ev.position_b_km[2] ?? 0) : null;
        const isFocused = focus && focus.norad_id_a === ev.norad_id_a && focus.norad_id_b === ev.norad_id_b;
        const nodeCls =
          ev.urgency === "Critical" ? "critical-node" : ev.urgency === "High" ? "amber-node" : "cyan-node";
        return (
          <g
            key={`${ev.norad_id_a}-${ev.norad_id_b}`}
            className={`projection-node ${nodeCls}`}
            style={{ cursor: "pointer" }}
            onClick={() => onSelect?.(ev)}
            filter={isFocused ? "url(#glow)" : undefined}
          >
            <circle cx={x} cy={y} r={isFocused ? 6.5 : 4.5} />
            <circle cx={x} cy={y} r={isFocused ? 14 : 10} />
            <title>
              TCA: {ev.object_a} × {ev.object_b} — 3D Miss {fmt(ev.miss_distance_km, 3)} km @ {isoTime(ev.closest_approach_iso)}Z
              {zB !== null ? ` | ΔZ=${fmt(Math.abs(zA - zB), 2)} km` : ""}
            </title>
          </g>
        );
      })}

      {/* Real data callout for focused conjunction */}
      {focus && Array.isArray(focus.position_a_km) ? (
        <g className="projection-callout" transform="translate(22 38)">
          <text>
            {focus.object_a} × {focus.object_b}
            <tspan x="0" dy="16">
              NORAD {focus.norad_id_a} / {focus.norad_id_b} · {focus.urgency.toUpperCase()}
            </tspan>
            <tspan x="0" dy="16" className={focus.urgency === "Critical" ? "callout-danger" : ""}>
              3D MISS {fmt(focus.miss_distance_km, 3)} KM · REL {fmt(focus.relative_velocity_kmps, 2)} KM/S
            </tspan>
            <tspan x="0" dy="16">
              TCA {isoTime(focus.closest_approach_iso)}Z · Z_A={fmt(focus.position_a_km[2] ?? 0, 1)} km
              {Array.isArray(focus.position_b_km) ? ` · ΔZ=${fmt(Math.abs((focus.position_a_km[2] ?? 0) - (focus.position_b_km[2] ?? 0)), 1)} km` : ""}
            </tspan>
          </text>
        </g>
      ) : null}

      {!hasData ? (
        <text x={CX} y={H - 28} textAnchor="middle" className="view-empty">
          AWAITING SCREENING RUN — NO PROPAGATED POSITIONS
        </text>
      ) : null}
    </motion.svg>
  );
}

/* ------------------------------------------------------------------ *
 * 2. RISK MATRIX — real scatter plot of every event.
 *    x = time to closest approach (h), y = miss distance (km),
 *    radius = risk score, colour = urgency.
 * ------------------------------------------------------------------ */
function RiskMatrix({ events, windowHours, thresholdKm, focus, onSelect }) {
  const PAD = { left: 62, right: 34, top: 30, bottom: 46 };
  const W = 900;
  const H = 530;
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;

  const maxX = Math.max(windowHours, 1);
  const maxY = Math.max(thresholdKm, ...events.map((e) => e.miss_distance_km), 1);

  const px = (hours) => PAD.left + (Math.min(hours, maxX) / maxX) * plotW;
  const py = (km) => PAD.top + (Math.min(km, maxY) / maxY) * plotH;

  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * maxX);
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * maxY);

  return (
    <svg className="projection-svg" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Risk matrix of conjunction events">
      <Defs />

      {yTicks.map((tick) => (
        <g key={`y${tick}`}>
          <line className="view-grid-line" x1={PAD.left} x2={W - PAD.right} y1={py(tick)} y2={py(tick)} />
          <text className="view-axis-label" x={PAD.left - 10} y={py(tick) + 3} textAnchor="end">
            {tick.toFixed(0)}
          </text>
        </g>
      ))}
      {xTicks.map((tick) => (
        <g key={`x${tick}`}>
          <line className="view-grid-line" x1={px(tick)} x2={px(tick)} y1={PAD.top} y2={H - PAD.bottom} />
          <text className="view-axis-label" x={px(tick)} y={H - PAD.bottom + 18} textAnchor="middle">
            {tick.toFixed(0)}H
          </text>
        </g>
      ))}

      <line className="view-threshold" x1={PAD.left} x2={W - PAD.right} y1={py(thresholdKm)} y2={py(thresholdKm)} />
      <text className="view-axis-label" x={W - PAD.right} y={py(thresholdKm) - 7} textAnchor="end" fill="#e54657">
        SCREENING THRESHOLD {thresholdKm} KM
      </text>

      <text className="view-axis-label" x={PAD.left - 44} y={PAD.top + plotH / 2} transform={`rotate(-90 ${PAD.left - 44} ${PAD.top + plotH / 2})`} textAnchor="middle">
        MISS DISTANCE (KM)
      </text>
      <text className="view-axis-label" x={PAD.left + plotW / 2} y={H - 12} textAnchor="middle">
        TIME TO CLOSEST APPROACH (HOURS)
      </text>

      {events.map((event) => {
        const selected = focus && focus.norad_id_a === event.norad_id_a && focus.norad_id_b === event.norad_id_b;
        const r = 4 + (Number(event.risk_score) / 100) * 9;
        return (
          <motion.circle
            key={`${event.norad_id_a}-${event.norad_id_b}`}
            className={`view-dot ${sev(event.urgency)}`}
            cx={px(event.time_to_closest_approach_hours)}
            cy={py(event.miss_distance_km)}
            role="button"
            tabIndex={0}
            style={{ cursor: "pointer" }}
            onClick={() => onSelect(event)}
            initial={{ r: 0, opacity: 0 }}
            animate={{ r: selected ? r + 4 : r, opacity: 1 }}
            transition={{ type: "spring", stiffness: 300, damping: 22 }}
            filter={selected ? "url(#glow)" : undefined}
          >
            <title>
              {event.object_a} × {event.object_b} — {fmt(event.miss_distance_km)} km at T+
              {fmt(event.time_to_closest_approach_hours, 1)}h, risk {riskInt(event.risk_score)}
            </title>
          </motion.circle>
        );
      })}

      {!events.length ? (
        <text x={W / 2} y={H / 2} textAnchor="middle" className="view-empty">
          NO EVENTS TO PLOT
        </text>
      ) : null}
    </svg>
  );
}

/* ------------------------------------------------------------------ *
 * 3. ALTITUDE PROFILE — lollipop chart ranking events by miss distance.
 * ------------------------------------------------------------------ */
function AltitudeProfile({ events, thresholdKm, focus, onSelect }) {
  const W = 900;
  const PAD = { left: 250, right: 70, top: 26, bottom: 40 };
  const rows = events.slice(0, 12);
  const rowH = 30;
  const H = Math.max(310, PAD.top + rows.length * rowH + PAD.bottom);
  const plotW = W - PAD.left - PAD.right;
  const maxX = Math.max(thresholdKm, ...rows.map((e) => e.miss_distance_km), 1);
  const px = (km) => PAD.left + (km / maxX) * plotW;

  return (
    <svg
      className="projection-svg"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label="Conjunction events ranked by miss distance"
    >
      <Defs />
      {[0, 0.25, 0.5, 0.75, 1].map((f) => (
        <g key={f}>
          <line className="view-grid-line" x1={px(f * maxX)} x2={px(f * maxX)} y1={PAD.top - 8} y2={H - PAD.bottom} />
          <text className="view-axis-label" x={px(f * maxX)} y={H - PAD.bottom + 18} textAnchor="middle">
            {(f * maxX).toFixed(0)} KM
          </text>
        </g>
      ))}

      <line className="view-threshold" x1={px(thresholdKm)} x2={px(thresholdKm)} y1={PAD.top - 8} y2={H - PAD.bottom} />

      {rows.map((event, index) => {
        const y = PAD.top + index * rowH + rowH / 2;
        const selected = focus && focus.norad_id_a === event.norad_id_a && focus.norad_id_b === event.norad_id_b;
        return (
          <g
            key={`${event.norad_id_a}-${event.norad_id_b}`}
            style={{ cursor: "pointer" }}
            onClick={() => onSelect(event)}
          >
            <rect x="0" y={y - rowH / 2} width={W} height={rowH} fill={selected ? "rgba(152,217,209,.07)" : "transparent"} />
            <text className="view-label" x={PAD.left - 14} y={y + 3} textAnchor="end">
              {event.object_a.slice(0, 16)} × {event.object_b.slice(0, 14)}
            </text>
            <motion.rect
              className={`view-bar ${sev(event.urgency)}`}
              x={PAD.left}
              y={y - 3}
              height="6"
              initial={{ width: 0 }}
              animate={{ width: Math.max(2, px(event.miss_distance_km) - PAD.left) }}
              transition={{ duration: 0.5, delay: index * 0.03 }}
            />
            <circle
              className={`view-dot ${sev(event.urgency)}`}
              cx={px(event.miss_distance_km)}
              cy={y}
              r={selected ? 7 : 5}
            />
            <text className="view-axis-label" x={W - PAD.right + 12} y={y + 3}>
              R {riskInt(event.risk_score)}
            </text>
            <title>
              {event.object_a} × {event.object_b}
            </title>
          </g>
        );
      })}

      {!rows.length ? (
        <text x={W / 2} y={H / 2} textAnchor="middle" className="view-empty">
          NO EVENTS TO RANK
        </text>
      ) : null}
    </svg>
  );
}

/* ------------------------------------------------------------------ *
 * Shell: topline + chosen view + footer.
 * ------------------------------------------------------------------ */
export default function Projection({
  view,
  events,
  objectPositions,
  selected,
  onSelect,
  objectsTracked,
  windowHours,
  thresholdKm,
  generatedAt,
  mode,
  simOffsetHours = 0,
  onSimOffsetChange,
  canScrubTime = false,
}) {
  const focus = selected ?? events[0] ?? null;

  return (
    <div className="projection-shell">
      <div className="projection-topline">
        <span>
          <i className="signal-dot" /> ORBITAL PROJECTION / {view.toUpperCase()}
        </span>
        <span>
          REF FRAME: TEME <b>●</b>{" "}
          {objectPositions?.length || events.length ? `${mode ?? "LIVE"} T+${fmt(simOffsetHours, 1)}H` : "AWAITING RUN"}
        </span>
      </div>

      {view === "Radar View" ? (
        <>
          <RadarView
            events={events}
            objectPositions={objectPositions}
            focus={focus}
            onSelect={onSelect}
            mode={mode}
          />
          <div className="radar-disclaimer">
            2D TEME projection: vertical separation (Z-axis) is not displayed. Visual proximity does not necessarily
            indicate a physical conjunction.
          </div>
        </>
      ) : view === "Risk Matrix" ? (
        <RiskMatrix
          events={events}
          windowHours={windowHours}
          thresholdKm={thresholdKm}
          focus={focus}
          onSelect={onSelect}
        />
      ) : (
        <AltitudeProfile events={events} thresholdKm={thresholdKm} focus={focus} onSelect={onSelect} />
      )}

      {view === "Radar View" && canScrubTime ? (
        <div className="radar-time-scrub">
          <label>
            FORECAST EPOCH OFFSET: <b>T+{fmt(simOffsetHours, 1)} H</b>
            <input
              type="range"
              min="0"
              max={windowHours}
              step="1"
              value={simOffsetHours}
              onChange={(e) => onSimOffsetChange?.(Number(e.target.value))}
            />
          </label>
        </div>
      ) : null}

      <div className="projection-footer">
        <span>
          THRESHOLD <b>{thresholdKm} KM</b>
        </span>
        <span>
          TRACKED OBJECTS <b>{objectsTracked}</b>
        </span>
        <span>
          CONJUNCTIONS <b>{events.length} ACTIVE</b>
        </span>
        <span>
          LAST RUN <b>{generatedAt ? isoTime(generatedAt) : "—"}</b>
        </span>
      </div>
    </div>
  );
}
