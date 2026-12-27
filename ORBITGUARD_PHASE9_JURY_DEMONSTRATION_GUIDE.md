# OrbitGuard Phase 9 — Jury Demonstration Guide

1. **Launch Locally**:
   - Backend: `cd orbitguard/backend; python run.py` (port `8000`)
   - Frontend: `cd orbitguard/frontend; npm run dev` (port `5173`)
2. **Offline / Live Mode**:
   - In networked environments, keep **USE OFFLINE DEMO DATA** OFF for `LIVE` CelesTrak screening.
   - In offline venues, toggle **USE OFFLINE DEMO DATA** ON (`SAMPLE` mode) — clearly labeled in the header, provenance banner, and archive.
3. **Demo Flow**:
   - Click **INITIALIZE SCREENING** -> observe real backend job stage/item progress and cancellation button.
   - Inspect **Radar View** (real TEME X-Y positions + time scrubber + explicit 2D Z-axis disclaimer), **Risk Matrix**, and **Altitude Profile**.
   - Click a conjunction row -> inspect **Flight Analysis Drawer**: 0–100 Risk Breakdown, **Collision Probability ($P_c$)** (`UNAVAILABLE` in TLE-only mode), **CCSDS CDM Upload/Paste**, **Data Provenance** (TLE epoch, age, stale flags), **Avoidance Maneuver Engine** (RTN Encke $J_2$ + constraints), **Interactive Trajectory Simulation** (Play/Pause/Reset/Scrubber), and **Grounded Aerospace AI Assistant** (`EXPLAIN EVENT` / `EXPLAIN MANEUVER` in Simple or Technical mode).
   - Switch to **HISTORY** tab to show persistent SQLite runs, search, and pair evolution.
4. **Safe Claims**: Research prototype with real SGP4, validated B-plane $P_c$ (when covariance is supplied), Encke $J_2$ maneuver math, and strict `UNAVAILABLE` disclosures.
5. **Claims to Avoid**: Operational certification, flight-readiness, solved 14,000-object screening, or live-verified CelesTrak/DISCOS while offline.
