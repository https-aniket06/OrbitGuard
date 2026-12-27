# OrbitGuard — Jury Demonstration Guide (5–7 Minute Flow)

## 1. Local Startup Commands
- **Backend (Terminal 1)**: `cd orbitguard/backend && python run.py` (port `8000`)
- **Frontend (Terminal 2)**: `cd orbitguard/frontend && npm run dev` (port `5173`)
- **Health Check**: `http://localhost:8000/api/health` -> `{"status":"ok","version":"0.1.0","sample_data_available":true}`

## 2. Offline vs. Live Contingency
- **Live Network Available**: Keep **USE OFFLINE DEMO DATA** OFF (`LIVE` mode, CelesTrak GP/TLEs).
- **Offline Venue / Rate-Limited**: Flip **USE OFFLINE DEMO DATA** ON (`SAMPLE` mode, `sample_tles.txt`). OrbitGuard clearly badges `SAMPLE` in the header, provenance banner, radar, and SQLite archive—never presenting sample data as live.

## 3. Recommended 5–7 Minute Demonstration Sequence
1. **Orbital Conjunction Problem & Provenance**: Point out `LIVE` vs `SAMPLE` mode indicators and `AWAITING SCREENING RUN` honest empty state.
2. **Screening & Real-Time Progress**: Click **INITIALIZE SCREENING** to show real backend job stages (`FETCHING_TLES`, `PROPAGATING_SGP4` item counter, `SCREENING_AND_REFINING`) and cancellation support.
3. **Real TEME Orbital Radar**: Show the 2D TEME X-Y projection, forecast epoch time scrubber, and the explicit Z-axis vertical-separation disclaimer.
4. **Conjunction Detail & Uncertainty**: Click an event in the Ledger -> show 0–100 Geometric Risk Breakdown vs **Collision Probability ($P_c$)** (`UNAVAILABLE` in TLE-only mode because TLEs lack covariance/dimensions) and **Data Provenance** (TLE epoch, age, stale flags).
5. **CCSDS CDM Evaluation (Optional)**: Expand **UPLOAD / PASTE CDM** to show KVN/XML covariance validation (`COV_REF_FRAME`, `ITRF` rejection, 6×6 $J_2$ STM).
6. **Maneuver Analysis & Trajectory Simulation**: Run **ANALYZE AVOIDANCE MANEUVERS** -> click **SIMULATE TRAJECTORY** to demonstrate Play/Pause/Reset/Scrubber comparing baseline SGP4 vs post-maneuver Encke $J_2$ RK4 separation (`DETERMINISTIC_SEPARATION_INCREASED`).
7. **Grounded Aerospace AI Assistant**: Click **EXPLAIN EVENT** / **EXPLAIN MANEUVER** (Simple & Technical modes) to show grounded explanations that refuse to invent missing $P_c$ or declare flight readiness.
8. **Persistent History & Exports**: Switch to **HISTORY** tab (SQLite runs, search, pair evolution) and show JSON/CSV/PDF exports.
