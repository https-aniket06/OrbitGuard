/**
 * Factual CSV and Printable PDF report exporters for OrbitGuard.
 * Every field mirrors the backend ConjunctionResponse without fabrication.
 */

function csvEscape(value) {
  const str = value == null ? "" : String(value);
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function exportCsvReport(result) {
  const prov = result.provenance ?? {};
  const headers = [
    "run_id",
    "generated_at_iso",
    "mode",
    "data_source",
    "tle_retrieved_at_iso",
    "forecast_horizon_hours",
    "threshold_km",
    "object_a",
    "norad_id_a",
    "object_b",
    "norad_id_b",
    "closest_approach_iso",
    "time_to_closest_approach_hours",
    "miss_distance_km",
    "relative_velocity_kmps",
    "risk_score",
    "urgency",
    "trend_status",
    "tle_epoch_a_iso",
    "tle_age_a_hours",
    "tle_epoch_b_iso",
    "tle_age_b_hours",
    "is_stale_tle",
    "data_quality_status",
    "combined_hard_body_radius_m",
    "hard_body_radius_source",
    "hard_body_radius_is_assumed",
    "hard_body_radius_convention",
    "covariance_available",
    "covariance_source",
    "assumed_sigma_km",
    "collision_probability",
    "calculation_method",
    "uncertainty_status",
    "confidence_level",
    "limitations",
  ];

  const rows = (result.events ?? []).map((ev) => {
    const ep = ev.provenance ?? {};
    const pr = ev.probability ?? {};
    return [
      result.run_id ?? "",
      result.generated_at_iso,
      ep.mode ?? prov.mode ?? "",
      ep.data_source ?? prov.data_source ?? "",
      ep.tle_retrieved_at_iso ?? prov.retrieved_at_iso ?? "",
      ep.forecast_horizon_hours ?? result.window_hours,
      result.threshold_km,
      ev.object_a,
      ev.norad_id_a,
      ev.object_b,
      ev.norad_id_b,
      ev.closest_approach_iso,
      ev.time_to_closest_approach_hours,
      ev.miss_distance_km,
      ev.relative_velocity_kmps,
      ev.risk_score,
      ev.urgency,
      ev.trend_status ?? "",
      ep.tle_epoch_a_iso ?? "UNAVAILABLE",
      ep.tle_age_a_hours ?? "UNAVAILABLE",
      ep.tle_epoch_b_iso ?? "UNAVAILABLE",
      ep.tle_age_b_hours ?? "UNAVAILABLE",
      ep.is_stale_tle ?? false,
      ep.data_quality_status ?? "",
      pr.combined_hard_body_radius_m ?? "UNAVAILABLE",
      pr.hard_body_radius_source ?? "UNAVAILABLE",
      pr.hard_body_radius_is_assumed ?? false,
      pr.hard_body_radius_convention ?? "",
      pr.covariance_available ?? false,
      pr.covariance_source ?? "UNAVAILABLE",
      pr.assumed_sigma_km ?? "",
      pr.collision_probability ?? "UNAVAILABLE",
      pr.calculation_method ?? "",
      pr.uncertainty_status ?? "",
      pr.confidence_level ?? "",
      (pr.limitations ?? []).join(" | "),
    ].map(csvEscape);
  });

  const csv = [headers.join(","), ...rows.map((r) => r.join(","))].join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `orbitguard-${result.group}-${result.generated_at_iso.slice(0, 19).replace(/[:]/g, "")}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function escHtml(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

export function exportPdfReport(result) {
  const prov = result.provenance ?? {};
  const events = result.events ?? [];
  const win = window.open("", "_blank", "width=1024,height=768");
  if (!win) return false;

  const eventRows = events
    .map((ev) => {
      const ep = ev.provenance ?? {};
      const pr = ev.probability ?? {};
      const pcText =
        pr.collision_probability != null
          ? Number(pr.collision_probability).toExponential(3)
          : "UNAVAILABLE";
      const hbrText =
        pr.combined_hard_body_radius_m != null
          ? `${pr.combined_hard_body_radius_m} m (${pr.hard_body_radius_is_assumed ? "ASSUMED" : "SUPPLIED"}: ${pr.hard_body_radius_source})`
          : `UNAVAILABLE (${pr.hard_body_radius_source ?? "TLE-only"})`;

      return `
        <tr>
          <td><strong>${escHtml(ev.object_a)}</strong> (${escHtml(ev.norad_id_a)})<br/>vs <strong>${escHtml(ev.object_b)}</strong> (${escHtml(ev.norad_id_b)})</td>
          <td>${escHtml(ev.closest_approach_iso)}<br/><small>T+${escHtml(ev.time_to_closest_approach_hours)} h</small></td>
          <td>${escHtml(ev.miss_distance_km)} km<br/><small>${escHtml(ev.relative_velocity_kmps)} km/s</small></td>
          <td>${escHtml(ev.risk_score)} / 100<br/><small>${escHtml(ev.urgency)} · ${escHtml(ev.trend_status ?? "—")}</small></td>
          <td>A: ${escHtml(ep.tle_age_a_hours ?? "—")} h<br/>B: ${escHtml(ep.tle_age_b_hours ?? "—")} h<br/><small>${escHtml(ep.data_quality_status ?? "")}</small></td>
          <td>Pc: ${escHtml(pcText)}<br/>HBR: ${escHtml(hbrText)}<br/><small>${escHtml(pr.confidence_level ?? "")}</small></td>
        </tr>`;
    })
    .join("");

  const html = `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>OrbitGuard Conjunction Report — ${escHtml(result.group)}</title>
  <style>
    body { font-family: Arial, sans-serif; color: #111; margin: 24px; font-size: 12px; }
    h1 { margin: 0 0 4px; font-size: 18px; }
    .meta { margin: 10px 0 16px; padding: 10px; border: 1px solid #ccc; background: #f8f9fa; }
    .meta p { margin: 3px 0; }
    .warn { padding: 8px 10px; border-left: 4px solid #c97a00; background: #fff8e6; margin-bottom: 14px; }
    table { width: 100%; border-collapse: collapse; margin-top: 10px; }
    th, td { border: 1px solid #ccc; padding: 6px 8px; text-align: left; vertical-align: top; }
    th { background: #eef1f3; font-size: 11px; }
    small { color: #555; }
    @media print { body { margin: 12px; } }
  </style>
</head>
<body>
  <h1>OrbitGuard Conjunction Assessment Report</h1>
  <div class="meta">
    <p><strong>Run ID:</strong> ${escHtml(result.run_id ?? "—")} &nbsp;|&nbsp; <strong>Assessed (UTC):</strong> ${escHtml(result.generated_at_iso)}</p>
    <p><strong>Mode:</strong> ${escHtml(prov.mode ?? "—")} &nbsp;|&nbsp; <strong>Data Source:</strong> ${escHtml(prov.data_source ?? "—")} &nbsp;|&nbsp; <strong>Retrieved:</strong> ${escHtml(prov.retrieved_at_iso ?? "—")}</p>
    <p><strong>Catalog Group:</strong> ${escHtml(result.group)} &nbsp;|&nbsp; <strong>Objects Tracked:</strong> ${escHtml(result.objects_tracked)} &nbsp;|&nbsp; <strong>Forecast Horizon:</strong> ${escHtml(result.window_hours)} h &nbsp;|&nbsp; <strong>Threshold:</strong> ${escHtml(result.threshold_km)} km</p>
    <p><strong>Covariance Source:</strong> ${escHtml(prov.covariance_source ?? "UNAVAILABLE")}</p>
  </div>
  ${
    prov.mode === "SAMPLE" || prov.stale_objects_count > 0 || prov.api_fetch_error
      ? `<div class="warn">
          <strong>Data Quality Notice:</strong>
          ${prov.mode === "SAMPLE" ? "Offline SAMPLE data mode active (not a live operational assessment). " : ""}
          ${prov.stale_objects_count > 0 ? `${prov.stale_objects_count} TLE(s) exceed ${prov.stale_tle_threshold_hours}h freshness threshold. ` : ""}
          ${prov.api_fetch_error ? `API fetch note: ${escHtml(prov.api_fetch_error)}` : ""}
        </div>`
      : ""
  }
  <table>
    <thead>
      <tr>
        <th>Objects (NORAD)</th>
        <th>Predicted TCA</th>
        <th>Miss / Rel Vel</th>
        <th>Risk / Trend</th>
        <th>TLE Age & Quality</th>
        <th>Pc, HBR & Confidence</th>
      </tr>
    </thead>
    <tbody>
      ${eventRows || `<tr><td colspan="6">No conjunction events flagged within ${escHtml(result.threshold_km)} km.</td></tr>`}
    </tbody>
  </table>
  <p style="margin-top:16px;color:#555;font-size:11px;">
    Limitations: Screening uses SGP4 two-line element propagation. Where covariance or spacecraft dimensions are unavailable, Collision Probability (Pc) and Combined Hard-Body Radius are marked UNAVAILABLE rather than fabricated. Risk Score (0–100) is a geometric proximity/velocity index, not a collision probability.
  </p>
  <script>window.onload = function() { window.print(); };</script>
</body>
</html>`;

  win.document.open();
  win.document.write(html);
  win.document.close();
  return true;
}
