import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

const ICONS = {
  success: CheckCircle2,
  error: XCircle,
  warn: AlertTriangle,
  info: Info,
};

/**
 * Bottom-right notification stack. Not part of the original design file —
 * added to satisfy the error-handling requirement (failed backend requests,
 * empty screening results, health-check failures).
 */
export default function Toasts({ toasts, onDismiss }) {
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      <AnimatePresence initial={false}>
        {toasts.map((toast) => {
          const Icon = ICONS[toast.tone] ?? Info;
          return (
            <motion.div
              key={toast.id}
              className={`toast ${toast.tone}`}
              layout
              initial={{ opacity: 0, x: 40, scale: 0.96 }}
              animate={{ opacity: 1, x: 0, scale: 1 }}
              exit={{ opacity: 0, x: 40, scale: 0.96 }}
              transition={{ type: "spring", stiffness: 320, damping: 28 }}
            >
              <Icon size={16} />
              <div>
                <b>{toast.title}</b>
                {toast.message ? <small>{toast.message}</small> : null}
              </div>
              <button onClick={() => onDismiss(toast.id)} aria-label="Dismiss notification">
                <X size={13} />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
