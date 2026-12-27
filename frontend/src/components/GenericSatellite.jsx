import React from "react";

/**
 * Generic, unbranded, original procedural SVG satellite illustration.
 * Represents a standard 3-axis stabilized bus with symmetric solar wings
 * and a small parabolic dish — intentionally does not depict any branded
 * spacecraft or constellation.
 */
export default function GenericSatellite({ className = "", compact = false }) {
  return (
    <div className={`sat-visual ${compact ? "is-compact" : ""} ${className}`}>
      <svg
        viewBox="0 0 240 160"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        role="img"
        aria-label="Generic satellite illustration"
      >
        <defs>
          <linearGradient id="satSolarGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#1B3E54" />
            <stop offset="50%" stopColor="#132A3A" />
            <stop offset="100%" stopColor="#0C1C28" />
          </linearGradient>
          <linearGradient id="satSolarEdge" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#5FD4E8" stopOpacity="0.65" />
            <stop offset="100%" stopColor="#5FD4E8" stopOpacity="0.12" />
          </linearGradient>
          <linearGradient id="satBusTop" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#B8C7D1" />
            <stop offset="100%" stopColor="#6D808D" />
          </linearGradient>
          <linearGradient id="satBusSide" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#536572" />
            <stop offset="100%" stopColor="#26343F" />
          </linearGradient>
          <linearGradient id="satBusFront" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#8EA1AE" />
            <stop offset="100%" stopColor="#435461" />
          </linearGradient>
          <radialGradient id="satGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#5FD4E8" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#5FD4E8" stopOpacity="0" />
          </radialGradient>
        </defs>

        {/* Soft ambient halo */}
        <ellipse cx="120" cy="82" rx="92" ry="52" fill="url(#satGlow)" />

        {/* Left solar wing */}
        <g transform="translate(0, 6)">
          <polygon
            points="16,58 84,38 84,74 16,94"
            fill="url(#satSolarGrad)"
            stroke="url(#satSolarEdge)"
            strokeWidth="1.1"
          />
          {/* Subtle cell grid */}
          <line x1="33" y1="53" x2="33" y2="89" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="50" y1="48" x2="50" y2="84" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="67" y1="43" x2="67" y2="79" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="16" y1="70" x2="84" y2="50" stroke="#5FD4E8" strokeOpacity="0.25" strokeWidth="0.7" />
          <line x1="16" y1="82" x2="84" y2="62" stroke="#5FD4E8" strokeOpacity="0.2" strokeWidth="0.7" />
          {/* Boom */}
          <line x1="84" y1="56" x2="96" y2="62" stroke="#8A9AA5" strokeWidth="2.2" strokeLinecap="round" />
        </g>

        {/* Right solar wing */}
        <g transform="translate(0, 6)">
          <polygon
            points="156,70 224,50 224,86 156,106"
            fill="url(#satSolarGrad)"
            stroke="url(#satSolarEdge)"
            strokeWidth="1.1"
          />
          <line x1="173" y1="65" x2="173" y2="101" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="190" y1="60" x2="190" y2="96" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="207" y1="55" x2="207" y2="91" stroke="#5FD4E8" strokeOpacity="0.22" strokeWidth="0.7" />
          <line x1="156" y1="82" x2="224" y2="62" stroke="#5FD4E8" strokeOpacity="0.25" strokeWidth="0.7" />
          <line x1="156" y1="94" x2="224" y2="74" stroke="#5FD4E8" strokeOpacity="0.2" strokeWidth="0.7" />
          {/* Boom */}
          <line x1="144" y1="74" x2="156" y2="88" stroke="#8A9AA5" strokeWidth="2.2" strokeLinecap="round" />
        </g>

        {/* Spacecraft main bus (isometric box) */}
        <g transform="translate(0, 2)">
          {/* Top face */}
          <polygon points="120,44 150,58 120,73 90,59" fill="url(#satBusTop)" stroke="#E8EEF2" strokeOpacity="0.35" strokeWidth="0.8" />
          {/* Left face */}
          <polygon points="90,59 120,73 120,108 90,94" fill="url(#satBusFront)" stroke="#E8EEF2" strokeOpacity="0.2" strokeWidth="0.8" />
          {/* Right face */}
          <polygon points="120,73 150,58 150,93 120,108" fill="url(#satBusSide)" stroke="#E8EEF2" strokeOpacity="0.16" strokeWidth="0.8" />
          {/* Thermal panel detail */}
          <polygon points="96,67 114,76 114,98 96,89" fill="#C9A255" fillOpacity="0.22" stroke="#E5A13A" strokeOpacity="0.45" strokeWidth="0.7" />
          <rect x="128" y="76" width="12" height="14" rx="1" fill="#0B141A" fillOpacity="0.55" stroke="#5FD4E8" strokeOpacity="0.45" strokeWidth="0.7" />
        </g>

        {/* Small nadir parabolic dish & antenna */}
        <g>
          <line x1="120" y1="110" x2="120" y2="126" stroke="#9EB0BC" strokeWidth="1.6" />
          <path d="M107 126 Q120 137 133 126" stroke="#D2DEE6" strokeWidth="1.6" fill="#2A3B47" fillOpacity="0.8" />
          <circle cx="120" cy="123" r="1.8" fill="#5FD4E8" />
          {/* Top star-tracker mast */}
          <line x1="120" y1="46" x2="120" y2="30" stroke="#9EB0BC" strokeWidth="1.3" />
          <circle cx="120" cy="28" r="2.6" fill="#E8EEF2" />
          <circle cx="120" cy="28" r="5" stroke="#5FD4E8" strokeOpacity="0.45" strokeWidth="0.8" />
        </g>
      </svg>
      <span className="sat-illustrative-label">Illustrative</span>
    </div>
  );
}
