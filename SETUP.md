# OrbitGuard — Setup & Integration Notes

Satellite conjunction screening and collision-risk dashboard.
FastAPI backend + Vite/React frontend.

---

## 1. Run it

You need **two terminals**. Backend first.

### Terminal 1 — backend (port 8000)

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

Confirm it's up: <http://localhost:8000/api/health> should return

```json
{"status":"ok","version":"0.1.0","sample_data_available":true}
```

Interactive API docs are at <http://localhost:8000/docs>.

### Terminal 2 — frontend (port 5173)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. Requires **Node 20.19+ or 22.12+** (Vite 8).

Production build: `npm run build` → `frontend/dist/`, then `npm run preview`.

### Production & Docker Startup (MVP)
- **Production backend (no reload):** `cd orbitguard/backend && ORBITGUARD_ENV=production ORBITGUARD_API_KEY=<16+-char-secret> python run_prod.py`
- **Docker Compose:** `cd orbitguard && docker compose up --build` (frontend on `:8080`, backend on `:8000`, persistent SQLite volume `orbitguard_data`; stop with `docker compose down`).
- **Key Environment Variables:** `ORBITGUARD_ENV` (`development`/`production`), `ORBITGUARD_API_KEY` (required in `production`, optional in `development`), `ORBITGUARD_CORS_ORIGINS`, `ORBITGUARD_RATE_LIMIT_PER_MIN` (`120`), `ORBITGUARD_MAX_CDM_BYTES` (`524288`).

### First run

The dashboard starts **empty on purpose** — no fake seed data, so nothing on
screen is ever a number the backend didn't produce. Hit **INITIALIZE SCREENING**
in the right-hand panel to populate it.

For a guaranteed-offline demo (no internet needed), flip **USE OFFLINE DEMO
DATA** on first. Note the bundled sample file only has 3 objects, so it yields
one low-urgency event — it proves the wiring works, it isn't an impressive demo.
For a real demo use `Space Stations` with the toggle **off**.

---

## 2. What changed, and why

### The design zip was a Next.js app, not React components

`orbit-guard-dashboard-design.zip` is a **Next.js 16 + TypeScript + Tailwind v4
+ shadcn** project (`app/page.tsx`, `app/layout.tsx`, `next.config.mjs`). It
could not be copied into `frontend/src` as-is, so it was ported to Vite/JSX.

Two things made that much cleaner than expected:

- **The design uses zero Tailwind.** It imports `tailwindcss`,
  `tw-animate-css` and `shadcn/tailwind.css`, but every rule in `globals.css` is
  hand-written custom CSS (`.command-deck`, `.threat-card`, `.ledger-row`) and
  the page never emits a utility class. `components/ui/button.tsx` is never
  imported by the page at all.
- Consequently **`tailwindcss`, `clsx`, `tailwind-merge`,
  `class-variance-authority` and `@base-ui/react` are not needed** and are not
  installed. Neither is `three` — it belonged to the old `OrbitView.jsx`, and
  the new design has no 3D view. Adding them would mean a PostCSS toolchain and
  ~40 MB of `node_modules` for code nothing imports.

Actual dependencies: `react`, `react-dom`, `framer-motion`, `lucide-react`.

`frontend/vite.config.js` already contained the required `/api` → `:8000`
proxy, so it was left untouched.

### Backend fix: `GROUP=debris` is not a real CelesTrak group

`tle_fetcher.get_tles()` combined the `stations` group with a `debris` group so
station objects would have independent objects to be screened against.
**CelesTrak has no group named `debris`** — `gp.php?GROUP=debris` returns an
invalid-query body, the bare `except` swallowed the failure, and
`debris_records` was silently always `[]`.

The visible symptom: screening `stations` returns ISS × CREW DRAGON 12,
ISS × PROGRESS-MS 34 and similar at ~0.6 km flagged **Critical** — those are
*docked vehicles*, not conjunctions.

Fixed to pull the two real LEO debris-cloud slugs
(`cosmos-2251-debris`, `fengyun-1c-debris`). See `DEBRIS_GROUPS` in
`backend/app/tle_fetcher.py`.

> **Important:** `backend/data/cache/stations.tle` is a stale cache from the old
> project containing only docked ISS modules. Delete `backend/data/cache/*.tle`,
> or use the **FORCE REFRESH** toggle, to pull fresh data and see the fix take
> effect. Docked-module pairs below 0.5 km are already filtered out by
> `MIN_MEANINGFUL_DISTANCE_KM`, but pairs at 0.5–1 km still slip through.

### Catalog dropdown sends slugs, not labels

The design's `<select>` held display strings (`'Space Stations'`, `'Active
Satellites'`). The backend forwards `group` straight into CelesTrak's
`gp.php?GROUP=` query, so those would have 502'd. Each option now carries a
`label` and a verified CelesTrak `value` — see `CATALOG_GROUPS` in
`frontend/src/constants.js`.

### Components the design did not include

- **KPI metric cards** — the design file had none. Built new in its visual
  language. Before the first run they show an em-dash, not `0`, so the
  dashboard never implies "we screened and found nothing" when it hasn't
  screened yet.
- **Toast notifications** — also absent. Added for request failures, empty
  results, backend disconnect/reconnect, and export.

### Projection tabs

The design's three tabs (`Radar View` / `3D Globe` / `Altitude Profile`)
rendered the **same SVG** with a transition between them. All three are now
genuinely different and data-driven:

| Tab | What it shows |
|---|---|
| Radar View | The original design composition; callouts now read from the top real events |
| **Risk Matrix** | Scatter — x = TCA hours, y = miss distance, radius = risk score, colour = urgency. Clickable. |
| Altitude Profile | Lollipop chart ranking events by miss distance against the threshold |

The middle tab was **renamed from "3D Globe"** — shipping a tab labelled 3D that
renders a 2D SVG seemed worse than renaming it. If you want a real three.js
globe there, that's a separate piece of work.

### Hardcoded values now driven by the API

The design had these baked in; all are live now:

- `SYSTEM NOMINAL` badge → `GET /api/health` (`SYSTEM NOMINAL` / `HANDSHAKING` /
  `DISCONNECTED`), polled every 30 s
- Version string and sample-data status → `/api/health`
- Threat ribbon (`01 CRITICAL CONJUNCTION / ISS / COSMOS 2251 DEB / 02.84 KM`)
- Radar callouts (`NORAD 25544`, `CRITICAL / 02.84 KM`, `TCA 04:42:00`)
- Footer `TRACKED OBJECTS 12,847` → `response.objects_tracked`
- Advisory text's fixed "5 km threshold" → the actual threshold used

---

## 3. API contract

### `GET /api/health`

```json
{ "status": "ok", "version": "0.1.0", "sample_data_available": true }
```

### `POST /api/conjunctions/run`

Request:

```json
{
  "group": "stations",
  "threshold_km": 25,
  "window_hours": 72,
  "step_seconds": 60,
  "use_sample_data": false,
  "force_refresh": false
}
```

Response:

```json
{
  "generated_at_iso": "2026-09-16T08:51:05+00:00",
  "group": "stations",
  "objects_tracked": 20,
  "window_hours": 72.0,
  "threshold_km": 25.0,
  "events": [
    {
      "object_a": "ISS (ZARYA)", "object_b": "COSMOS 2251 DEB",
      "norad_id_a": "25544", "norad_id_b": "34454",
      "miss_distance_km": 2.84, "relative_velocity_kmps": 14.71,
      "time_to_closest_approach_hours": 4.7,
      "closest_approach_iso": "2026-09-16T18:42:00+00:00",
      "risk_score": 96.3, "urgency": "Critical"
    }
  ]
}
```

`urgency` is assigned purely by time to closest approach
(`risk_scoring._urgency_label`): `Critical` < 6 h, `High` < 24 h,
`Moderate` < 48 h, else `Low`. So the **Critical Threats (< 6 h)** KPI is
exactly `urgency === "Critical"` — no second rule needed.

`risk_score` = `70% × clamp(1 − miss/threshold) + 30% × clamp(relVel/15)`.
The flight drawer shows this split with the actual numbers substituted.

### `GET /api/tles?group=…&use_sample_data=…`

Returns raw TLE records. Wrapped as `getTles()` in `api.js` but not yet used by
any UI surface.

---

## 4. Measured performance

Timed on this machine, so the 120 s client timeout in `api.js` is sized against
real numbers rather than a guess:

| Config | Objects | Time |
|---|---|---|
| Sample data, 72 h / 60 s | 3 | 0.04 s |
| Stations (cached), 72 h / 60 s | 20 | 0.27 s |
| Active, 72 h / 60 s | 60 | ~1.0 s |
| Active, 72 h / 10 s | 60 | ~6.0 s |
| Active, 168 h / 10 s | 60 | ~14.1 s |

`MAX_OBJECTS_PER_RUN = 60` in `config.py` caps every run. Screening is
brute-force O(n² × steps), so **10 SEC** step granularity at a **168 H** window
is the slow corner — the step buttons carry tooltips saying so.

The progress bar is an **indicative ramp**, not a real progress stream: the
backend does the whole run in one synchronous POST with nothing to subscribe to.
It deliberately stops at 90% until the response actually lands.

---

## 5. Project layout

```
backend/
  app/
    main.py          FastAPI routes
    models.py        Pydantic schemas (the API contract)
    tle_fetcher.py   CelesTrak fetch + disk cache + sample fallback  [FIXED]
    propagator.py    SGP4 propagation
    conjunction.py   Pairwise closest-approach screening
    risk_scoring.py  70/30 risk model + urgency labels
    config.py        Every tunable knob
  data/
    sample_tles.txt  Offline demo set (3 objects)
    cache/*.tle      Disk cache — safe to delete
  run.py             python run.py -> uvicorn on :8000

frontend/
  index.html
  vite.config.js     /api -> localhost:8000 proxy
  smoke.mjs          Headless verification harness (see below)
  src/
    main.jsx
    App.jsx          State, API orchestration, layout
    api.js           REST client (timeouts, FastAPI error formatting)
    constants.js     Catalog groups, filters, formatters, KPI derivation
    index.css        Ported design CSS + new component styles
    components/
      DeckHeader.jsx    Header + live health badge + threat ribbon
      KpiStrip.jsx      4 metric cards            [new]
      ThreatDock.jsx    Priority queue cards
      Projection.jsx    Radar / Risk Matrix / Altitude Profile
      LedgerPanel.jsx   Event table + search + urgency tabs
      ControlDeck.jsx   Pipeline controls
      FlightDrawer.jsx  Detail modal + risk breakdown
      Toasts.jsx        Notifications              [new]
      Panel.jsx, ParticleField.jsx
```

---

## 6. Verification

`npm run build` — clean, 2285 modules, no errors.
`python -m pytest` in `backend/` — 9 passed.

`frontend/smoke.mjs` mounts the **built bundle** in jsdom against the **live
backend**, drives the real controls, and asserts on the resulting DOM:

```bash
# backend must be running on :8000
cd frontend
npm install --no-save jsdom
node smoke.mjs
```

Current result: **46/46 checks passed**, covering mount, health badge, version
and sample-data wiring, pre-run empty states, both sliders, step buttons, both
toggles, button-disable and progress during the run, all four KPI cards from the
response, live search by name *and* NORAD id, the no-match empty state, all five
urgency tabs, drawer open from both row and card, drawer fields including the
70/30 breakdown and UTC timestamp, all three projection views, and the error /
empty-result / disconnect toasts.

`smoke.mjs` is a test harness, not app code — delete it if you don't want it in
the repo. It is not imported by anything.

### Not verified

No real browser was available in this environment, so **visual rendering,
layout, and the framer-motion animations have not been eyeballed.** jsdom
confirms the DOM structure and behaviour, not that it looks right. Check it in
Chrome before you demo — especially the responsive breakpoints at 1200 px,
920 px and 650 px, which came from the design file untested.

---

## 7. What was deliberately left out of this package

The two uploads were ~59 MB zipped / **199 MB extracted**. This package is
~1.6 MB zipped / 4.5 MB extracted. The difference is almost entirely two
machine-generated dependency trees:

| Path | Size | Why it's gone |
|---|---|---|
| `backend/.venv/` | **113 MB** | A **Windows** virtualenv (`Scripts/python.exe` is a PE32+ binary, `.pyd` extension modules). It is not portable to another machine or OS and is rebuilt in ~30 s by `pip install -r requirements.txt`. Committing it is also why the original zip was 59 MB. |
| `frontend/node_modules/` | **82 MB** | Rebuilt by `npm install`. The old tree was for the *old* dependency set (React 18, three.js) and is wrong for this one regardless. |

That is 195 MB of the 199 MB. **Your actual source was ~5 MB**, and 4.1 MB of
*that* is `backend/data/cache/*.tle` — TLE snapshots that are also
regenerated on demand. Every hand-written file you sent is present here.

Both directories are now in `.gitignore`, which is where they should have been
from the start — a 59 MB repo that can't be checked out usefully on a
non-Windows machine is a liability at a hackathon.

### Preserved for reference

Nothing you sent was thrown away. `reference/` holds:

- `reference/stitch-design/` — the **complete original Next.js design project**
  (`app/page.tsx`, `globals.css`, `components/ui/button.tsx`, `lib/utils.ts`,
  configs, `pnpm-lock.yaml`, all `public/` assets). Diff against it any time you
  want to check the port stayed faithful.
- `reference/legacy-frontend-src/` — your **original `frontend/src`**, including
  `components/OrbitView.jsx`.

`reference/` is documentation, not build input — nothing imports it, and Vite
never touches it. Delete it if you want a lean repo.

### `OrbitView.jsx` — you already have a 3D globe

Worth flagging: your old `frontend/src/components/OrbitView.jsx` is a working
141-line three.js Earth-with-orbit-paths renderer. When I renamed the design's
dead "3D Globe" tab to "Risk Matrix", I didn't know you already had this.

If you want a genuine 3D globe tab back, that component is the starting point —
it's preserved at `reference/legacy-frontend-src/components/OrbitView.jsx`.
You'd need to re-add `three` to `package.json` and restyle it to the new
palette. Its own header comment notes it draws *representative* circular orbits
rather than the literal SGP4 path, because the API returns closest-approach
summaries and not per-timestep positions — so a literally accurate 3D replay
would need a new endpoint exposing `PropagatedObject` samples.
