# OrbitGuard — Final Demo Runbook

## 1. Exact Local Startup Commands
Run from `orbitguard/` in two terminals:

1. **Backend (FastAPI + Uvicorn on `:8000`)**:
   ```powershell
   cd backend
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. **Frontend (React 19 + Vite on `:5173`)**:
   ```powershell
   cd frontend
   npm run dev
   ```
   Open `http://127.0.0.1:5173`.

## 2. Reproducible Offline Demo Workflow (No External Network Required)
1. **Health & `SAMPLE` Mode**: Confirm `/api/health` is green; toggle **USE OFFLINE DEMO DATA** (`SAMPLE` badge visible).
2. **Conjunction Screening**: Run screening on `stations` (`<= 60` interactive objects) and inspect miss distance, relative velocity, and Golden-Section refined TCA.
3. **2D TEME Orbital Radar & Event Ledger**: Scrub forecast time to view propagated TEME `(x, y)` coordinates (noting the 2D Z-axis disclaimer) and open an event in the **Flight Analysis** drawer.
4. **Geometric Score vs. `Pc`**: Show why TLE-only runs display geometric risk score (`0–100`) and `Pc = UNAVAILABLE`, and optionally upload a CCSDS CDM to compute covariance-backed B-plane `Pc`.
5. **Avoidance Maneuver Simulation**: Run RTN Encke J2 maneuver options and inspect baseline vs. post-maneuver separation.
6. **Watchlists, Alerts & History**: Create a watchlist, execute a monitoring run, inspect generated alerts (`ACK`/`RESOLVED`), review the **HISTORY** tab, and export CSV/PDF reports.
7. **Restart Persistence**: Restart Uvicorn and confirm historical runs, watchlists, and alerts remain intact in `backend/data/orbitguard_history.db`.

## 3. Optional Live-Data Workflow
Uncheck **USE OFFLINE DEMO DATA** to query CelesTrak (requires outbound HTTPS access to CelesTrak and optionally `ORBITGUARD_DISCOS_TOKEN` for ESA DISCOS dimensions). If CelesTrak is unreachable or rate-limited, OrbitGuard surfaces an explicit error instead of silently substituting `SAMPLE` data.
