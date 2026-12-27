import { motion } from "framer-motion";
import { AlertTriangle, Clock3, Menu, Satellite } from "lucide-react";

import { fmt } from "../constants";

/**
 * Header + scrolling threat ribbon.
 *
 * The design hardcoded "SYSTEM NOMINAL" and a fixed ISS/COSMOS ribbon string.
 * Both are now driven by /api/health and the live event set.
 */
export default function DeckHeader({ health, utc, events, useSampleData, telemetry }) {
  const statusClass =
    health.status === "ok" ? "" : health.status === "checking" ? "checking" : "offline";
  const statusLabel =
    health.status === "ok"
      ? "SYSTEM NOMINAL"
      : health.status === "checking"
        ? "HANDSHAKING"
        : "DISCONNECTED";

  const telStatus = telemetry?.status ?? (useSampleData ? "SAMPLE" : "CHECKING");
  const telCount = telemetry?.record_count ?? 0;
  const feedLabel =
    health.status !== "ok"
      ? "BACKEND OFFLINE"
      : telStatus === "LIVE"
        ? `LIVE (${telCount} SAT)`
        : telStatus === "CACHED"
          ? `CACHED (${telCount} SAT)`
          : telStatus === "SAMPLE"
            ? `SAMPLE (${telCount} SAT)`
            : telStatus === "STALE"
              ? `STALE CACHE (${telCount} SAT)`
              : telStatus === "OFFLINE"
                ? "UPSTREAM OFFLINE"
                : telStatus === "ERROR"
                  ? "TELEMETRY ERROR"
                  : "CHECKING FEED";

  const critical = events.filter((e) => e.urgency === "Critical");
  const headline = critical[0] ?? events[0] ?? null;

  // The marquee text is duplicated so the -1000px loop never shows a gap.
  const ribbonBlock = (keyPrefix) => (
    <>
      <span key={`${keyPrefix}-a`}>THREAT BOARD</span>
      <b key={`${keyPrefix}-b`}>
        {String(critical.length).padStart(2, "0")} CRITICAL CONJUNCTION
        {critical.length === 1 ? "" : "S"}
      </b>
      {headline ? (
        <>
          <em key={`${keyPrefix}-c`}>
            {headline.object_a} / {headline.object_b}
          </em>
          <strong key={`${keyPrefix}-d`}>{fmt(headline.miss_distance_km)} KM</strong>
        </>
      ) : (
        <em key={`${keyPrefix}-e`}>NO EVENTS IN CURRENT SCREENING SET</em>
      )}
      <i key={`${keyPrefix}-f`}>›</i>
    </>
  );

  return (
    <>
      <header className="deck-header">
        <div className="deck-brand">
          <div className="brand-mark">
            <Satellite size={20} />
          </div>
          <div>
            <div className="brand-wordmark">
              ORBITGUARD <span>//</span> MISSION CONTROL
            </div>
            <div className="brand-caption">SPACE SAFETY / CONJUNCTION SCREENING NETWORK</div>
          </div>
        </div>
        <div className="header-status">
          <span className={`status-chip ${statusClass}`} title={`Backend API ${health.version}`}>
            <i /> {statusLabel}
          </span>
          <span>
            TEAM <b>THE BIT BUSTERS</b>
          </span>
          <span className="utc-clock">
            <Clock3 size={14} /> {utc} UTC
          </span>
          <button className="menu-button" aria-label="Open menu">
            <Menu size={18} />
          </button>
        </div>
      </header>

      <div className="threat-ribbon">
        <AlertTriangle size={14} />
        <motion.div
          className="ribbon-marquee"
          animate={{ x: [0, -1000] }}
          transition={{ duration: 22, repeat: Infinity, ease: "linear" }}
        >
          {ribbonBlock("one")}
          {ribbonBlock("two")}
        </motion.div>
        <span className="ribbon-right" title={telemetry?.error_message || telemetry?.source || ""}>
          FEED: {feedLabel} / {health.status === "ok" ? health.version : "OFFLINE"}
        </span>
      </div>
    </>
  );
}
