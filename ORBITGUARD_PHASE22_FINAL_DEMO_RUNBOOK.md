# OrbitGuard Phase 22 — Final Demo Runbook

## 1. Local Startup Commands
Run from `orbitguard/`:

1. **Backend (FastAPI + Uvicorn)**:
   ```powershell
   cd backend
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. **Frontend (React 19 + Vite)**:
   ```powershell
   cd frontend
   npm run dev
   ```
   Open `http://127.0.0.1:5173`.

## 2. Six-Step Guided Jury Demonstration Flow
1. **System Health & Provenance (`SAMPLE` vs `LIVE`)**: Verify `/api/health` is green and show explicit `SAMPLE` / `CACHED` / `LIVE` data-source badges without silent fallback.
2. **Conjunction Screening**: Run a `SAMPLE` or cached catalog screening (`<= 60` interactive objects) and inspect miss distance, relative velocity, and sub-step Golden-Section refined TCA.
3. **2D TEME Orbital Radar & Event Ledger**: Scrub the forecast timeline to view propagated TEME positions and select a conjunction event in the detail drawer.
4. **Collision Probability (`Pc`) & CDM Assessment**: Inspect B-plane `Pc` when valid covariance is supplied via CCSDS CDM KVN/XML, and highlight why TLE-only runs display geometric risk score rather than `Pc`.
5. **Avoidance Maneuver Simulation**: Evaluate RTN Encke J2 impulsive/finite-burn Δv options, Tsiolkovsky propellant feasibility, and baseline vs. post-maneuver trajectory separation.
6. **Monitoring & Grounded Aerospace AI**: Show persistent SQLite watchlists/alerts and query the grounded Aerospace AI Assistant, noting it refuses to fabricate `Pc` or operational certification.

## 3. Key Scientific Disclosures for Jury Q&A
- **Research Prototype**: Benchmark-validated research prototype, **not** operationally certified or flight-ready.
- **Geometric Risk Score vs. `Pc`**: Geometric risk score (`0–100`) is a heuristic screening index, not a statistical collision probability.
- **Scale**: `N=16,010` real CelesTrak catalog screening (`1.0h` window) benchmarked offline in `845.328s` (`~14.1 min`) via `cKDTree` + vectorized linearized sub-step bounds; interactive UI screening is capped at `N=60`.
