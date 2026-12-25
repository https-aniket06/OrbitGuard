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
 * 1. RADAR VIEW — the original design composition.
 *    The design hardcoded "ISS (ZARYA) / NORAD 25544 / CRITICAL / 02.84 KM"
 *    into the callouts; those now read from the top three real events.
 * ------------------------------------------------------------------ */
function RadarView({ events, focus }) {
  const [first, second, third] = events;

  return (
    <motion.svg
      className="projection-svg"
      viewBox="0 0 900 530"
      role="img"
      aria-label="Orbital projection around Earth"
      initial={{ opacity: 0, scale: 0.96 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.8 }}
      style={{ transformOrigin: "center" }}
    >
      <Defs />
      <linearGradient id="arc" x1="0" x2="1">
        <stop stopColor="#df2847" stopOpacity="0" />
        <stop offset=".5" stopColor="#ff5364" />
        <stop offset="1" stopColor="#df2847" stopOpacity="0" />
      </linearGradient>

      <g className="projection-stars">
        <circle cx="90" cy="100" r="1" />
        <circle cx="735" cy="90" r="1.4" />
        <circle cx="820" cy="350" r="1" />
        <circle cx="160" cy="420" r="1.2" />
        <circle cx="620" cy="450" r=".8" />
      </g>

      <motion.g
        animate={{ strokeDashoffset: [0, -220] }}
        transition={{ duration: 8, repeat: Infinity, ease: "linear" }}
      >
        <ellipse className="orbit-track orbit-track-one" cx="440" cy="268" rx="360" ry="145" strokeDasharray="8 12" />
        <ellipse
          className="orbit-track orbit-track-two"
          cx="440"
          cy="268"
          rx="292"
          ry="92"
          transform="rotate(-26 440 268)"
          strokeDasharray="4 10"
        />
        <ellipse
          className="orbit-track orbit-track-three"
          cx="440"
          cy="268"
          rx="405"
          ry="190"
          transform="rotate(19 440 268)"
          strokeDasharray="3 14"
        />
      </motion.g>

      <motion.g
        animate={{ rotate: 360 }}
        transition={{ duration: 40, repeat: Infinity, ease: "linear" }}
        style={{ transformOrigin: "440px 268px" }}
      >
        <circle className="earth" cx="440" cy="268" r="103" fill="url(#earth)" />
        <ellipse className="earth-line" cx="440" cy="268" rx="103" ry="30" />
        <ellipse className="earth-line" cx="440" cy="268" rx="40" ry="103" />
        <path
          className="earth-contour"
          d="M382 221c22 17 29 2 49 16s39 2 49 19 44 1 62 23M355 282c31-17 48 21 77 8s45 18 72 8 40 9 70-3"
        />
        <text x="440" y="259" textAnchor="middle" className="earth-label">
          EARTH
        </text>
        <text x="440" y="276" textAnchor="middle" className="earth-label-sub">
          LEO CONUS
        </text>
      </motion.g>

      <path className="trajectory-main" d="M102 350 C245 105 580 78 808 287" />
      <path className="trajectory-secondary" d="M110 176 C330 455 620 460 817 153" />
      <path className="trajectory-dashed" d="M166 428 C360 255 518 150 765 108" />

      {first ? (
        <motion.g
          animate={{ x: [0, 80, 160, 80, 0], y: [0, 35, 0, -35, 0] }}
          transition={{ duration: 18, repeat: Infinity, ease: "easeInOut" }}
          className={`projection-node ${first.urgency === "Critical" ? "critical-node" : "amber-node"}`}
          filter="url(#glow)"
        >
          <motion.circle
            cx="242"
            cy="195"
            r="8"
            animate={{ scale: [1, 1.18, 1] }}
            transition={{ duration: 2, repeat: Infinity }}
          />
          <motion.circle
            cx="242"
            cy="195"
            r="17"
            animate={{ scale: [1, 1.4, 1], opacity: [0.8, 0.1, 0.8] }}
            transition={{ duration: 2, repeat: Infinity }}
          />
        </motion.g>
      ) : null}

      {second ? (
        <g className="projection-node amber-node">
          <circle cx="676" cy="185" r="6" />
          <circle cx="676" cy="185" r="14" />
        </g>
      ) : null}

      {third ? (
        <g className="projection-node cyan-node">
          <circle cx="602" cy="390" r="5" />
          <circle cx="602" cy="390" r="12" />
        </g>
      ) : null}

      {first ? <path className="leader-line" d="M242 195 L108 126 H24" /> : null}
      {second ? <path className="leader-line danger" d="M676 185 L764 126 H875" /> : null}
      {third ? <path className="leader-line" d="M602 390 L706 438 H870" /> : null}

      {first ? (
        <g className="projection-callout" transform="translate(24 96)">
          <text>{first.object_a}</text>
          <tspan x="0" dy="18">
            NORAD {first.norad_id_a}
          </tspan>
          <tspan x="0" dy="17" className={first.urgency === "Critical" ? "callout-danger" : ""}>
            {first.urgency.toUpperCase()} / {fmt(first.miss_distance_km)} KM
          </tspan>
        </g>
      ) : null}

      {first ? (
        <g className="projection-callout" transform="translate(764 98)">
          <text>{first.object_b}</text>
          <tspan x="0" dy="18">
            NORAD {first.norad_id_b}
          </tspan>
          <tspan x="0" dy="17" className="callout-danger">
            TCA {isoTime(first.closest_approach_iso)}
          </tspan>
        </g>
      ) : null}

      {focus ? (
        <g className="projection-callout" transform="translate(708 430)">
          <text>{focus.object_a}</text>
          <tspan x="0" dy="18">
            REL VEL {fmt(focus.relative_velocity_kmps)} KM/S / RISK {riskInt(focus.risk_score)}
          </tspan>
        </g>
      ) : null}

      {!events.length ? (
        <text x="450" y="452" textAnchor="middle" className="view-empty">
          NO CONJUNCTIONS IN CURRENT SCREENING SET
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
  selected,
  onSelect,
  objectsTracked,
  windowHours,
  thresholdKm,
  generatedAt,
}) {
  const focus = selected ?? events[0] ?? null;

  return (
    <div className="projection-shell">
      <div className="projection-topline">
        <span>
          <i className="signal-dot" /> ORBITAL PROJECTION / {view.toUpperCase()}
        </span>
        <span>
          REF FRAME: TEME <b>●</b> {events.length ? "DATA LIVE" : "AWAITING RUN"}
        </span>
      </div>

      {view === "Radar View" ? (
        <RadarView events={events} focus={focus} />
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
