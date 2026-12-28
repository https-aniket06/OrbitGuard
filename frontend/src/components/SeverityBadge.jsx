import { AlertOctagon, AlertTriangle, CheckCircle2, Info } from "lucide-react";

const META = {
  critical: { label: "Critical", Icon: AlertOctagon },
  high: { label: "High", Icon: AlertTriangle },
  moderate: { label: "Moderate", Icon: Info },
  low: { label: "Low", Icon: CheckCircle2 },
};

export default function SeverityBadge({ urgency = "Low", compact = false }) {
  const key = String(urgency || "low").toLowerCase();
  const { label, Icon } = META[key] ?? META.low;
  return (
    <span className={`sev-badge sev-${key} ${compact ? "is-compact" : ""}`}>
      <Icon size={compact ? 12 : 13} strokeWidth={1.6} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
