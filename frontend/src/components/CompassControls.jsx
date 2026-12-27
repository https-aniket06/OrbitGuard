import { Minus, Plus, RotateCw } from "lucide-react";

/**
 * Right-edge zoom buttons and circular compass/rotate ring control.
 * Styled after the reference image; wired to globe camera state in Step 2.
 */
export default function CompassControls({
  zoom = 1,
  rotation = 0,
  autoRotate = false,
  onZoomIn,
  onZoomOut,
  onResetView,
  onToggleRotate,
}) {
  return (
    <div className="compass-rail" aria-label="Globe camera controls">
      <div className="zoom-stack glass-panel">
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onZoomIn}
          aria-label="Zoom in"
          title="Zoom in"
        >
          <Plus size={16} strokeWidth={1.5} />
        </button>
        <div className="zoom-divider" />
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onZoomOut}
          aria-label="Zoom out"
          title="Zoom out"
        >
          <Minus size={16} strokeWidth={1.5} />
        </button>
      </div>

      <div className="compass-widget">
        <button
          type="button"
          className="compass-reset-chip"
          onClick={onResetView}
          aria-label="Reset camera view"
          title="Reset view (1×)"
        >
          {zoom.toFixed(1)}×
        </button>

        <button
          type="button"
          className={`compass-ring ${autoRotate ? "is-rotating" : ""}`}
          onClick={onToggleRotate}
          aria-pressed={autoRotate}
          aria-label={autoRotate ? "Pause auto-rotation" : "Start auto-rotation"}
          title={autoRotate ? "Pause globe rotation" : "Toggle auto-rotation"}
        >
          <span className="cardinal n">N</span>
          <span className="cardinal e">E</span>
          <span className="cardinal s">S</span>
          <span className="cardinal w">W</span>
          <span
            className="compass-needle"
            style={{ transform: `rotate(${rotation}deg)` }}
            aria-hidden="true"
          />
          <span className="compass-core">
            <RotateCw size={12} strokeWidth={1.5} className={autoRotate ? "spin-slow" : ""} />
            <span>Rotate</span>
          </span>
        </button>
      </div>
    </div>
  );
}
