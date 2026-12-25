import { motion } from "framer-motion";

/** Animated bordered panel shell used by every deck section. */
export default function Panel({ children, className = "" }) {
  return (
    <motion.section
      className={`deck-panel ${className}`}
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      whileHover={{ scale: 1.012, y: -2, transition: { type: "spring", stiffness: 400, damping: 25 } }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}
    >
      {children}
    </motion.section>
  );
}
