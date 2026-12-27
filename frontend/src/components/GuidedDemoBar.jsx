import { ChevronLeft, ChevronRight, Compass, RotateCcw, X } from "lucide-react";

const DEMO_STEPS = [
  {
    title: "1. Mission & Data Provenance",
    detail:
      "OrbitGuard screens satellite catalogs for close approaches. Verify LIVE vs SAMPLE mode in the top bar—LIVE fetches CelesTrak TLEs and never silently substitutes sample data.",
  },
  {
    title: "2. Conjunction Screening",
    detail:
      "Click INITIALIZE SCREENING on the right. The backend propagates SGP4 orbits, applies radial-band + 3D AABB pruning, and refines TCA with multi-minima Golden-Section SGP4.",
  },
  {
    title: "3. Real TEME Orbital Radar",
    detail:
      "Inspect the 2D TEME X-Y projection and use the Epoch Offset slider. Note the amber disclaimer: vertical Z-separation is not shown in 2D X-Y.",
  },
  {
    title: "4. Event, Risk Score vs. Pc",
    detail:
      "Click any event in the Threat Board or Ledger. The 0–100 Risk Score is a geometric heuristic; Collision Probability (Pc) is UNAVAILABLE unless validated covariance & HBR are supplied (or uploaded via CCSDS CDM).",
  },
  {
    title: "5. Maneuver Analysis & Simulation",
    detail:
      "In the Flight Analysis drawer, click ANALYZE AVOIDANCE MANEUVERS, then SIMULATE TRAJECTORY to compare baseline SGP4 vs. post-maneuver Encke J2 separation (deterministic comparison, not flight-ready).",
  },
  {
    title: "6. Grounded Aerospace AI & History",
    detail:
      "Click EXPLAIN EVENT in the Aerospace AI Assistant to see plain-language explanations strictly grounded in backend JSON, then switch to HISTORY to inspect SQLite-persisted runs.",
  },
];

export default function GuidedDemoBar({
  open,
  stepIndex,
  onStepChange,
  onResetDemo,
  onClose,
  mode,
}) {
  if (!open) return null;
  const step = DEMO_STEPS[stepIndex] ?? DEMO_STEPS[0];

  return (
    <div className="guided-demo-bar" role="region" aria-label="Guided jury demonstration">
      <div className="guided-demo-head">
        <span>
          <Compass size={13} /> GUIDED JURY DEMO · STEP {stepIndex + 1} / {DEMO_STEPS.length}
        </span>
        <span className={`mode-badge ${mode === "SAMPLE" ? "sample" : "live"}`}>
          {mode} DATA
        </span>
      </div>
      <div className="guided-demo-body">
        <div>
          <b>{step.title}</b>
          <p>{step.detail}</p>
        </div>
        <div className="guided-demo-actions">
          <button
            className="history-action-btn secondary"
            onClick={() => onStepChange(Math.max(0, stepIndex - 1))}
            disabled={stepIndex === 0}
          >
            <ChevronLeft size={12} /> PREV
          </button>
          <button
            className="history-action-btn"
            onClick={() => onStepChange(Math.min(DEMO_STEPS.length - 1, stepIndex + 1))}
            disabled={stepIndex === DEMO_STEPS.length - 1}
          >
            NEXT <ChevronRight size={12} />
          </button>
          <button className="history-action-btn secondary" onClick={onResetDemo} title="Reset demo view">
            <RotateCcw size={12} /> RESET
          </button>
          <button className="history-action-btn secondary" onClick={onClose} aria-label="Close guided demo">
            <X size={12} />
          </button>
        </div>
      </div>
    </div>
  );
}
