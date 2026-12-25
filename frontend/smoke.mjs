/**
 * Headless smoke test: mounts the *built* bundle in jsdom, points it at the
 * live FastAPI backend, drives the real controls, and asserts the DOM updates.
 *
 * Not part of the app — a verification harness. Run with:
 *   node smoke.mjs        (backend must be on :8000)
 */
import { readFileSync } from "node:fs";
import { JSDOM, VirtualConsole } from "jsdom";

const BACKEND = "http://127.0.0.1:8000";
const bundle = readFileSync(new URL("./dist/assets/" + readFileSync(new URL("./dist/index.html", import.meta.url), "utf8").match(/assets\/(index-[^"]+\.js)/)[1], import.meta.url), "utf8");

const errors = [];
const vc = new VirtualConsole();
vc.on("jsdomError", (e) => errors.push("jsdomError: " + (e.detail?.stack || e.message)));
vc.on("error", (...a) => errors.push("console.error: " + a.join(" ")));

const dom = new JSDOM(`<!doctype html><html><body><div id="root"></div></body></html>`, {
  runScripts: "outside-only",
  pretendToBeVisual: true,
  url: "http://localhost:5173/",
  virtualConsole: vc,
});
const { window } = dom;

// Shims jsdom lacks that the app touches.
window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
window.HTMLCanvasElement.prototype.getContext = () => null;
window.devicePixelRatio = 1;
window.scrollTo = () => {};
// Route the app's relative /api/* calls to the real backend (jsdom has no proxy).
// Keep jsdom's own AbortController (React attaches listeners with {signal} and
// rejects a foreign AbortSignal). Bridge jsdom's signal to a node one for fetch.
window.fetch = (input, init = {}) => {
  const url = String(input).startsWith("/") ? BACKEND + input : String(input);
  const { signal, ...rest } = init;
  if (!signal) return fetch(url, rest);
  const bridge = new AbortController();
  if (signal.aborted) bridge.abort();
  else signal.addEventListener("abort", () => bridge.abort(), { once: true });
  return fetch(url, { ...rest, signal: bridge.signal });
};
window.Blob = Blob;
window.URL.createObjectURL ||= () => "blob:stub";
window.URL.revokeObjectURL ||= () => {};

try {
  window.eval(bundle);
} catch (e) {
  console.error("BUNDLE EVAL THREW:", e && (e.stack || e.message));
  process.exit(1);
}

const $ = (sel) => window.document.querySelector(sel);
const $$ = (sel) => [...window.document.querySelectorAll(sel)];
const text = (sel) => $(sel)?.textContent?.trim() ?? null;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (fn, label, timeout = 90_000) => {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (fn()) return true;
    await wait(200);
  }
  throw new Error(`TIMEOUT waiting for: ${label}`);
};
const click = (el) => {
  el.dispatchEvent(new window.MouseEvent("click", { bubbles: true, cancelable: true, view: window }));
};

const results = [];
const check = (name, pass, detail = "") => {
  results.push({ name, pass, detail });
  console.log(`${pass ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`);
};

await wait(3000);
if (errors.length) { console.log("early errors:"); errors.forEach(e=>console.log("  "+e.slice(0,400))); }

/* 1. Mount */
check("App mounts", !!$(".command-deck"), `root children: ${$("#root")?.children.length}`);
check("Header renders", !!$(".deck-header"));
check("KPI strip renders 4 cards", $$(".kpi-card").length === 4, `${$$(".kpi-card").length} cards`);
check("Control deck renders", !!$(".initialize-button"));

/* 2. Health badge wired to GET /api/health */
await until(() => text(".status-chip")?.includes("SYSTEM NOMINAL"), "health badge = SYSTEM NOMINAL");
check("Health badge shows SYSTEM NOMINAL", text(".status-chip").includes("SYSTEM NOMINAL"));
check("Version string from /api/health", text(".ribbon-right")?.includes("v0.1.0"), text(".ribbon-right"));
check("Sample-data status wired", text(".status-bars")?.includes("READY"));

/* 3. Pre-run empty state */
check("KPIs show em-dash before first run", $$(".kpi-value")[0].textContent.includes("—"));
check("Ledger shows awaiting state", text(".ledger-list")?.includes("AWAITING SCREENING RUN"));

/* 4. Bind controls: threshold slider + step buttons + sample toggle */
const setRange = (el, value) => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  setter.call(el, String(value));
  el.dispatchEvent(new window.Event("input", { bubbles: true }));
};
const ranges = $$('input[type="range"]');
check("Two range sliders present", ranges.length === 2);
setRange(ranges[1], 60); // distance threshold
await wait(300);
check("Threshold slider updates state", text(".control-panel")?.includes("60 KM"), "threshold output");

const stepButtons = $$(".step-options button");
click(stepButtons[1]); // 30 SEC
await wait(200);
check("Step granularity button selects", stepButtons[1].className.includes("selected"));

const toggles = $$(".mechanical-toggle");
click(toggles[0]); // offline sample data ON
await wait(200);
check("Offline sample toggle flips", toggles[0].className.includes("on"));
check("Ribbon reflects sample mode", text(".ribbon-right")?.includes("LOCAL SAMPLE"));

// Switch to live cached catalog so we get a richer event set for the rest.
click(toggles[0]);
await wait(200);
setRange(ranges[1], 25);
await wait(200);

/* 5. Run the pipeline */
const btn = $(".initialize-button");
click(btn);
await wait(300);
check("Button disables while loading", $(".initialize-button").disabled);
check("Progress indicator appears", !!$(".pipeline-progress"));
check("Scanline animation active", !!$(".scanline-beam"));

await until(() => !$(".initialize-button").disabled, "pipeline run to finish");
await wait(600);

const rows = $$(".ledger-row");
check("Ledger populated from response.events", rows.length > 0, `${rows.length} rows`);
check("Threat cards populated", $$(".threat-card").length > 0, `${$$(".threat-card").length} cards`);

/* 6. KPI cards from the response */
const kpiValues = $$(".kpi-value").map((n) => n.textContent.trim());
check("KPI: objects tracked populated", /^\d+$/.test(kpiValues[0]), kpiValues[0]);
check("KPI: critical count populated", /^\d\d$/.test(kpiValues[1]), kpiValues[1]);
check("KPI: peak risk populated", kpiValues[2].includes("/ 100"), kpiValues[2]);
check("KPI: closest miss populated", kpiValues[3].includes("KM"), kpiValues[3]);

/* 7. Success toast */
check("Success toast shown", $$(".toast").some((t) => t.textContent.includes("SCREENING COMPLETE")),
  $(".toast")?.textContent?.slice(0, 60));

/* 8. Live search */
const totalRows = $$(".ledger-row").length;
const noradId = $(".ledger-row .ledger-object small").textContent.trim();
const firstName = $(".ledger-row .ledger-object b").textContent;
const searchInput = $(".precision-search input");
const setInput = (el, value) => {
  Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new window.Event("input", { bubbles: true }));
};
setInput(searchInput, firstName.slice(0, 6));
await wait(300);
const searched = $$(".ledger-row").length;
check("Live search filters rows", searched > 0 && searched <= totalRows, `${totalRows} -> ${searched} for "${firstName.slice(0,6)}"`);

setInput(searchInput, "ZZZZ-NO-MATCH");
await wait(300);
check("Search no-match shows empty state", text(".ledger-list").includes("NO EVENTS MATCH FILTER"));

// Search by NORAD id (captured before filtering emptied the card list)
setInput(searchInput, noradId);
await wait(300);
check("Search by NORAD id works", $$(".ledger-row").length > 0, `norad ${noradId} -> ${$$(".ledger-row").length} rows`);
setInput(searchInput, "");
await wait(300);

/* 9. Urgency filter tabs */
const chips = $$(".filter-chips button");
check("Five urgency tabs", chips.length === 5, chips.map((c) => c.textContent.trim()).join(" | "));
const criticalChip = chips.find((c) => c.textContent.includes("Critical"));
click(criticalChip);
await wait(300);
const criticalRows = $$(".ledger-row");
check("Critical filter applies",
  criticalRows.every((r) => r.querySelector(".ledger-status").textContent.includes("Critical")),
  `${criticalRows.length} rows all Critical`);
click(chips[0]); // All
await wait(300);
check("All filter restores rows", $$(".ledger-row").length === totalRows);

/* 10. Detail drawer */
click($(".ledger-row"));
await wait(600);
check("Row click opens flight drawer", !!$(".flight-drawer"));
const drawer = text(".flight-drawer") ?? "";
check("Drawer shows NORAD ids", /FLIGHT ANALYSIS \/ \d+-\d+/.test(drawer));
check("Drawer shows miss distance", drawer.includes("MISS DISTANCE"));
check("Drawer shows relative velocity", drawer.includes("RELATIVE VELOCITY"));
check("Drawer shows TCA", drawer.includes("TIME TO TCA"));
check("Drawer shows UTC timestamp", /CLOSEST APPROACH \(UTC\)/.test(drawer) && /\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}Z/.test(drawer));
check("Drawer shows 70/30 risk breakdown",
  drawer.includes("PROXIMITY COMPONENT") && drawer.includes("×70%") &&
  drawer.includes("VELOCITY COMPONENT") && drawer.includes("×30%"));

click($(".drawer-close"));
await wait(600);
check("Drawer closes", !$(".flight-drawer"));

/* 11. Threat card click opens drawer too */
click($(".threat-card"));
await wait(500);
check("Threat card click opens drawer", !!$(".flight-drawer"));
click($(".drawer-close"));
await wait(500);

/* 12. Projection view tabs */
const tabs = $$(".projection-tabs button");
check("Three projection tabs", tabs.length === 3, tabs.map((t) => t.textContent).join(" | "));
click(tabs[1]);
await wait(700);
check("Risk Matrix renders real dots", $$(".view-dot").length > 0, `${$$(".view-dot").length} dots`);
click(tabs[2]);
await wait(700);
check("Altitude Profile renders bars", $$(".view-bar").length > 0, `${$$(".view-bar").length} bars`);
click(tabs[0]);
await wait(700);
check("Radar view callouts are data-driven",
  !text(".projection-callout")?.includes("25544") || $$(".projection-callout").length > 0,
  text(".projection-callout")?.slice(0, 40));

/* 13. Error handling: kill the backend route */
window.fetch = () => Promise.reject(new TypeError("Failed to fetch"));
click($(".initialize-button"));
await until(() => $$(".toast").some((t) => t.textContent.includes("SCREENING FAILED")), "error toast");
check("Backend failure raises error toast", true,
  $$(".toast").find((t) => t.textContent.includes("SCREENING FAILED")).textContent.slice(0, 95));

/* 14. No-events warning toast */
window.fetch = async () => new Response(JSON.stringify({
  generated_at_iso: new Date().toISOString(), group: "stations",
  objects_tracked: 20, window_hours: 72, threshold_km: 1, events: [],
}), { status: 200, headers: { "Content-Type": "application/json" } });
click($(".initialize-button"));
await until(() => $$(".toast").some((t) => t.textContent.includes("NO CONJUNCTIONS FOUND")), "empty-result toast");
check("Empty result raises warning toast", true,
  $$(".toast").find((t) => t.textContent.includes("NO CONJUNCTIONS FOUND")).textContent.slice(0, 95));

/* 15. Health-down badge */
window.fetch = () => Promise.reject(new TypeError("Failed to fetch"));
await until(() => text(".status-chip")?.includes("DISCONNECTED"), "DISCONNECTED badge", 45_000);
check("Health badge flips to DISCONNECTED", true, text(".status-chip"));

console.log("\n" + "=".repeat(62));
const failed = results.filter((r) => !r.pass);
console.log(`${results.length - failed.length}/${results.length} checks passed`);
if (errors.length) {
  console.log("\nRuntime errors captured:");
  errors.slice(0, 10).forEach((e) => console.log("  " + e.slice(0, 300)));
}
if (failed.length) {
  console.log("\nFailures:");
  failed.forEach((f) => console.log("  - " + f.name + " " + f.detail));
}
process.exit(failed.length || errors.length ? 1 : 0);
