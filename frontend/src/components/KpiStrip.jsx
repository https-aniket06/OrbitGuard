import { motion } from "framer-motion";
import { AlertOctagon, Gauge, Satellite, Target } from "lucide-react";

import { fmt, riskInt } from "../constants";

/**
 * Four headline metrics derived from the screening response.
 *
 * The design file shipped no KPI cards, so these are new — built in the same
 * visual language (mono type, hairline border, accent left-rule).
 *
 * Before the first run every card shows an em-dash rather than a zero, so the
 * dashboard never implies "we screened and found nothing" when it simply
 * hasn't screened yet.
 */
function Card({ icon: Icon, kicker, value, unit, foot, accent, fill, hasRun }) {
  return (
    <motion.div
      className={`kpi-card accent-${accent}`}
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}
    >
      <div className="kpi-head">
        <span>{kicker}</span>
        <Icon size={13} />
      </div>
      <span className={`kpi-value ${hasRun ? "" : "dim"}`}>
        {hasRun ? value : "—"}
        {hasRun && unit ? <span className="kpi-unit">{unit}</span> : null}
      </span>
      <span className="kpi-foot">{foot}</span>
      <div className="kpi-spark">
        <motion.i
          initial={{ width: 0 }}
          animate={{ width: `${hasRun ? Math.max(0, Math.min(100, fill)) : 0}%` }}
          transition={{ duration: 0.6, ease: "easeOut" }}
        />
      </div>
    </motion.div>
  );
}

export default function KpiStrip({ metrics, thresholdKm, hasRun }) {
  const { objectsTracked, criticalCount, peakRisk, closestMiss, total } = metrics;

  return (
    <div className="kpi-strip">
      <Card
        icon={Satellite}
        kicker="ACTIVE OBJECTS TRACKED"
        value={objectsTracked}
        foot={`${total} CONJUNCTION${total === 1 ? "" : "S"} FLAGGED`}
        accent="cyan"
        // 60 = MAX_OBJECTS_PER_RUN in backend/app/config.py
        fill={(objectsTracked / 60) * 100}
        hasRun={hasRun}
      />
      <Card
        icon={AlertOctagon}
        kicker="CRITICAL THREATS"
        value={String(criticalCount).padStart(2, "0")}
        foot="TCA UNDER 6 HOURS"
        accent={criticalCount > 0 ? "red" : "green"}
        fill={total ? (criticalCount / total) * 100 : 0}
        hasRun={hasRun}
      />
      <Card
        icon={Gauge}
        kicker="PEAK RISK SCORE"
        value={peakRisk === null ? "00" : riskInt(peakRisk)}
        unit="/ 100"
        foot="70% PROXIMITY + 30% VELOCITY"
        accent={peakRisk !== null && peakRisk >= 70 ? "red" : peakRisk !== null && peakRisk >= 40 ? "amber" : "green"}
        fill={peakRisk ?? 0}
        hasRun={hasRun}
      />
      <Card
        icon={Target}
        kicker="CLOSEST MISS DISTANCE"
        value={closestMiss === null ? "—" : fmt(closestMiss, 2)}
        unit="KM"
        foot={`THRESHOLD ${thresholdKm} KM`}
        accent={closestMiss !== null && closestMiss < thresholdKm * 0.25 ? "red" : "amber"}
        // Inverted: a smaller miss distance should read as a fuller/worse bar.
        fill={closestMiss === null ? 0 : (1 - Math.min(1, closestMiss / thresholdKm)) * 100}
        hasRun={hasRun}
      />
    </div>
  );
}
