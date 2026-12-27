import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { Activity, Crosshair, History } from "lucide-react";

import { comparePairAssessments, getOrbitTrack } from "../api";
import { eventKey, fmt, isoStamp, riskInt, sev } from "../constants";

const TABS = [
  { id: "separation", label: "Separation", Icon: Activity },
  { id: "scatter", label: "Scatter", Icon: Crosshair },
  { id: "history", label: "History", Icon: History },
];

const URGENCY_COLOR = {
  critical: "#E5484D",
  high: "#E5A13A",
  moderate: "#5FD4E8",
  low: "#7BC9D9",
};

const URGENCY_SYMBOL = {
  critical: "diamond",
  high: "triangle",
  moderate: "rect",
  low: "circle",
};

/**
 * Bottom-right dock panel powered by ECharts.
 * - Main tab: overlays top-10 separation curves aligned on TCA (log distance axis),
 *   with the selected event highlighted + minimum distance labelled.
 * - Secondary tab: Miss distance vs. TCA scatter colored & shaped by urgency.
 * - Secondary tab: Pair risk history from GET /api/history/compare.
 */
export default function ChartsPanel({ runId, events = [], selected = null, onSelect }) {
  const [activeTab, setActiveTab] = useState("separation");
  const [tracksMap, setTracksMap] = useState({});
  const [tracksLoading, setTracksLoading] = useState(false);
  const [pairHistory, setPairHistory] = useState(null);
  const [historyLoading, setHistoryLoading] = useState(false);

  const chartElRef = useRef(null);
  const chartInstRef = useRef(null);

  const reducedMotion = useMemo(() => {
    if (typeof window === "undefined" || !window.matchMedia) return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }, []);

  const topTen = useMemo(() => events.slice(0, 10), [events]);

  // Fetch exact TCA ±5 min (1s step) separation curves for the top 10 events
  useEffect(() => {
    if (!runId || !topTen.length) {
      setTracksMap({});
      return undefined;
    }
    let cancelled = false;
    setTracksLoading(true);
    Promise.allSettled(
      topTen.map((ev) =>
        getOrbitTrack({
          runId,
          noradIdA: ev.norad_id_a,
          noradIdB: ev.norad_id_b,
          tcaIso: ev.closest_approach_iso,
          includeTracked: false,
        }).then((data) => [eventKey(ev), data]),
      ),
    ).then((results) => {
      if (cancelled) return;
      const next = {};
      for (const r of results) {
        if (r.status === "fulfilled") {
          next[r.value[0]] = r.value[1];
        }
      }
      setTracksMap(next);
      setTracksLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [runId, topTen]);

  // Fetch historical assessments for the selected pair when History tab is active
  useEffect(() => {
    if (activeTab !== "history" || !selected?.norad_id_a || !selected?.norad_id_b) {
      return undefined;
    }
    let cancelled = false;
    setHistoryLoading(true);
    comparePairAssessments({
      noradIdA: selected.norad_id_a,
      noradIdB: selected.norad_id_b,
    })
      .then((data) => {
        if (!cancelled) setPairHistory(data);
      })
      .catch(() => {
        if (!cancelled) setPairHistory(null);
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, selected?.norad_id_a, selected?.norad_id_b]);

  // Initialize ECharts instance + ResizeObserver
  useEffect(() => {
    const el = chartElRef.current;
    if (!el) return undefined;
    const chart = echarts.init(el, null, { renderer: "canvas" });
    chartInstRef.current = chart;

    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      chartInstRef.current = null;
    };
  }, []);

  // Build and apply ECharts option
  useEffect(() => {
    const chart = chartInstRef.current;
    if (!chart) return;

    const selKey = selected ? eventKey(selected) : null;
    const baseText = { color: "#8A9AA5", fontFamily: "Outfit, sans-serif", fontSize: 10.5 };
    const splitLine = { lineStyle: { color: "rgba(232,238,242,0.08)", type: "dotted" } };

    chart.off("click");

    if (activeTab === "separation") {
      // Sample every 2 s for crisp smooth rendering at 60 fps while ALWAYS keeping exact 0 s (TCA)
      const series = [];
      let minCurve = Infinity;
      let maxCurve = 0;

      for (const ev of topTen) {
        const key = eventKey(ev);
        const tr = tracksMap[key];
        if (!tr?.separation_t_offsets_from_tca_s?.length) continue;

        const isSel = key === selKey;
        const sc = Number(ev.risk_score) || 0;
        const baseColor = isSel
          ? sc >= 70
            ? "#E5484D"
            : sc >= 40
              ? "#E5A13A"
              : "#5FD4E8"
          : sc >= 70
            ? "rgba(229, 72, 77, 0.36)"
            : sc >= 40
              ? "rgba(229, 161, 58, 0.28)"
              : "rgba(95, 212, 232, 0.22)";

        const pts = [];
        const ts = tr.separation_t_offsets_from_tca_s;
        const ds = tr.separation_distances_km;
        for (let i = 0; i < ts.length; i += 1) {
          const tSec = ts[i];
          if (tSec !== 0 && Math.abs(tSec) % 3 !== 0) continue;
          const d = Math.max(0.05, Number(ds[i]) || 0.05);
          if (d < minCurve) minCurve = d;
          if (d > maxCurve) maxCurve = d;
          pts.push([+(tSec / 60).toFixed(3), d]);
        }

        const markPoint = isSel
          ? {
              symbol: "circle",
              symbolSize: 7,
              itemStyle: {
                color: baseColor,
                borderColor: "#E8EEF2",
                borderWidth: 1.5,
                shadowBlur: 12,
                shadowColor: baseColor,
              },
              label: {
                show: true,
                position: "bottom",
                distance: 6,
                formatter: `min ${fmt(tr.separation_min_km, 2)} km`,
                color: "#E8EEF2",
                fontFamily: "Outfit, sans-serif",
                fontSize: 10.5,
                backgroundColor: "rgba(11,20,26,0.85)",
                padding: [2, 5],
                borderRadius: 4,
              },
              data: [
                {
                  coord: [tr.separation_min_offset_s / 60, Math.max(0.05, tr.separation_min_km)],
                },
              ],
            }
          : undefined;

        series.push({
          name: `${ev.object_a} × ${ev.object_b} (${ev.norad_id_b})`,
          type: "line",
          data: pts,
          showSymbol: false,
          smooth: 0.2,
          z: isSel ? 10 : 2,
          lineStyle: {
            width: isSel ? 2.1 : 1.0,
            color: baseColor,
            shadowBlur: isSel ? 12 : 0,
            shadowColor: isSel ? baseColor : "transparent",
          },
          emphasis: { focus: "series" },
          markPoint,
        });
      }

      const yMin = Number.isFinite(minCurve) ? Math.max(0.1, Math.pow(10, Math.floor(Math.log10(minCurve)))) : 1;
      const yMax = maxCurve > 0 ? Math.max(100, Math.pow(10, Math.ceil(Math.log10(maxCurve)))) : 10000;

      chart.setOption(
        {
          animation: !reducedMotion,
          animationDuration: 350,
          grid: { left: 42, right: 14, top: 14, bottom: 26 },
          tooltip: {
            trigger: "axis",
            backgroundColor: "rgba(11,20,26,0.92)",
            borderColor: "rgba(255,255,255,0.12)",
            textStyle: { color: "#E8EEF2", fontFamily: "Outfit, sans-serif", fontSize: 11 },
            axisPointer: { lineStyle: { color: "rgba(95,212,232,0.45)", type: "dashed" } },
            formatter: (params) => {
              if (!Array.isArray(params) || !params.length) return "";
              const tMin = Number(params[0].data[0]);
              const header = `<div style="margin-bottom:4px;color:#8A9AA5">TCA ${tMin >= 0 ? "+" : ""}${tMin.toFixed(2)} min</div>`;
              const lines = params
                .slice(0, 5)
                .map(
                  (p) =>
                    `<div style="display:flex;justify-content:space-between;gap:12px"><span>${p.marker}${p.seriesName.slice(0, 22)}</span><b>${Number(p.data[1]).toFixed(2)} km</b></div>`,
                )
                .join("");
              return header + lines;
            },
          },
          xAxis: {
            type: "value",
            min: -5,
            max: 5,
            name: "min from TCA",
            nameLocation: "middle",
            nameGap: 16,
            nameTextStyle: { ...baseText, fontSize: 9.5 },
            axisLine: { lineStyle: { color: "rgba(232,238,242,0.12)" } },
            axisTick: { show: false },
            axisLabel: { ...baseText, formatter: (v) => (v > 0 ? `+${v}` : `${v}`) },
            splitLine,
          },
          yAxis: {
            type: "log",
            min: yMin,
            max: yMax,
            name: "km",
            nameTextStyle: { ...baseText, fontSize: 9.5, padding: [0, 0, -4, -18] },
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: {
              ...baseText,
              formatter: (v) => (v >= 1000 ? `${v / 1000}k` : `${v}`),
            },
            splitLine,
          },
          series,
        },
        true,
      );
      return;
    }

    if (activeTab === "scatter") {
      const data = events.map((ev) => {
        const key = eventKey(ev);
        const isSel = key === selKey;
        const u = sev(ev.urgency);
        const color = URGENCY_COLOR[u] ?? URGENCY_COLOR.low;
        return {
          value: [ev.time_to_closest_approach_hours, ev.miss_distance_km, riskInt(ev.risk_score)],
          event: ev,
          symbol: URGENCY_SYMBOL[u] ?? "circle",
          symbolSize: isSel ? 13 : 7 + (riskInt(ev.risk_score) / 100) * 6,
          itemStyle: {
            color,
            borderColor: isSel ? "#E8EEF2" : "rgba(11,20,26,0.7)",
            borderWidth: isSel ? 1.8 : 0.8,
            shadowBlur: isSel || u === "critical" ? 12 : 0,
            shadowColor: color,
          },
        };
      });

      chart.setOption(
        {
          animation: !reducedMotion,
          grid: { left: 40, right: 14, top: 14, bottom: 26 },
          tooltip: {
            backgroundColor: "rgba(11,20,26,0.92)",
            borderColor: "rgba(255,255,255,0.12)",
            textStyle: { color: "#E8EEF2", fontFamily: "Outfit, sans-serif", fontSize: 11 },
            formatter: (p) => {
              const ev = p.data?.event;
              if (!ev) return "";
              return `<b>${ev.object_a} × ${ev.object_b}</b><br/>${ev.urgency} · Risk score ${riskInt(ev.risk_score)}/100<br/>Miss ${fmt(ev.miss_distance_km, 2)} km · TCA T+${fmt(ev.time_to_closest_approach_hours, 1)} h`;
            },
          },
          xAxis: {
            type: "value",
            name: "TCA (h)",
            nameLocation: "middle",
            nameGap: 16,
            nameTextStyle: { ...baseText, fontSize: 9.5 },
            axisLine: { lineStyle: { color: "rgba(232,238,242,0.12)" } },
            axisLabel: baseText,
            splitLine,
          },
          yAxis: {
            type: "value",
            name: "km",
            nameTextStyle: { ...baseText, fontSize: 9.5, padding: [0, 0, -4, -18] },
            axisLine: { show: false },
            axisLabel: baseText,
            splitLine,
          },
          series: [
            {
              type: "scatter",
              data,
              emphasis: { scale: 1.2 },
            },
          ],
        },
        true,
      );

      chart.on("click", (params) => {
        const ev = params?.data?.event;
        if (ev && onSelect) onSelect(ev);
      });
      return;
    }

    // History tab: pair risk score evolution over archived runs
    const assessments = pairHistory?.assessments ?? [];
    if (assessments.length > 0) {
      const labels = assessments.map((a) => isoStamp(a.generated_at_iso).slice(5, 16));
      const risks = assessments.map((a) => riskInt(a.risk_score));
      const misses = assessments.map((a) => Number(a.miss_distance_km));

      chart.setOption(
        {
          animation: !reducedMotion,
          grid: { left: 36, right: 38, top: 14, bottom: 26 },
          tooltip: {
            trigger: "axis",
            backgroundColor: "rgba(11,20,26,0.92)",
            borderColor: "rgba(255,255,255,0.12)",
            textStyle: { color: "#E8EEF2", fontFamily: "Outfit, sans-serif", fontSize: 11 },
          },
          xAxis: {
            type: "category",
            data: labels,
            axisLine: { lineStyle: { color: "rgba(232,238,242,0.12)" } },
            axisLabel: { ...baseText, fontSize: 9.5 },
          },
          yAxis: [
            {
              type: "value",
              min: 0,
              max: 100,
              name: "Risk",
              nameTextStyle: { ...baseText, fontSize: 9.5 },
              axisLabel: baseText,
              splitLine,
            },
            {
              type: "value",
              name: "km",
              nameTextStyle: { ...baseText, fontSize: 9.5 },
              axisLabel: baseText,
              splitLine: { show: false },
            },
          ],
          series: [
            {
              name: "Risk score",
              type: "line",
              data: risks,
              smooth: 0.25,
              symbolSize: 6,
              lineStyle: { color: "#E5484D", width: 2, shadowBlur: 10, shadowColor: "rgba(229,72,77,0.6)" },
              itemStyle: { color: "#E5484D" },
            },
            {
              name: "Miss (km)",
              type: "line",
              yAxisIndex: 1,
              data: misses,
              smooth: 0.25,
              symbolSize: 5,
              lineStyle: { color: "#5FD4E8", width: 1.5, type: "dashed" },
              itemStyle: { color: "#5FD4E8" },
            },
          ],
        },
        true,
      );
    } else {
      chart.clear();
    }
  }, [activeTab, topTen, tracksMap, events, selected, pairHistory, reducedMotion, onSelect]);

  const loadedCount = Object.keys(tracksMap).length;
  const histCount = pairHistory?.assessments?.length ?? 0;

  return (
    <section className="dock-card glass-panel charts-card" aria-label="Risk and separation charts">
      <div className="dock-card-head">
        <div>
          <span className="section-label">
            {activeTab === "separation"
              ? "Separation around TCA (Top 10)"
              : activeTab === "scatter"
                ? "Miss Distance vs. TCA"
                : "Pair Risk History"}
          </span>
        </div>
        <div className="chart-tab-group" role="tablist" aria-label="Chart view">
          {TABS.map(({ id, label, Icon }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={activeTab === id}
              className={`chart-tab-btn ${activeTab === id ? "active" : ""}`}
              onClick={() => setActiveTab(id)}
              title={label}
            >
              <Icon size={13} strokeWidth={1.5} />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="chart-canvas-wrap">
        <div ref={chartElRef} className="echarts-box" />

        {activeTab === "separation" && (tracksLoading && !loadedCount) ? (
          <div className="chart-overlay-msg">Propagating TCA ±5 min curves…</div>
        ) : activeTab === "separation" && !events.length ? (
          <div className="chart-overlay-msg">No conjunction events to plot.</div>
        ) : activeTab === "scatter" && !events.length ? (
          <div className="chart-overlay-msg">No conjunction events to plot.</div>
        ) : activeTab === "history" && historyLoading ? (
          <div className="chart-overlay-msg">Loading pair history…</div>
        ) : activeTab === "history" && !selected ? (
          <div className="chart-overlay-msg">Select an event to inspect risk history.</div>
        ) : activeTab === "history" && histCount === 0 ? (
          <div className="chart-overlay-msg">No prior history stored for this pair yet.</div>
        ) : null}
      </div>
    </section>
  );
}
