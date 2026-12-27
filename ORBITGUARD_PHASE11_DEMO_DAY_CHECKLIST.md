# OrbitGuard Phase 11 — Demo-Day Checklist & Recovery Plan

## Pre-Demo & 30 Minutes Before
- Verify Python 3.10+ (`pytest -v` passing) and Node 20.19+/22.12+ (`npm run build` passing).
- Start backend: `cd orbitguard/backend && python run.py` (port `8000`).
- Start frontend: `cd orbitguard/frontend && npm run dev` (port `5173`).
- Verify `http://localhost:8000/api/health` returns `{"status":"ok","version":"0.1.0","sample_data_available":true}`.

## 5 Minutes Before
- Open `http://localhost:5173/` in Chrome/Edge; confirm header shows `SYSTEM NOMINAL`.
- Check network: if `celestrak.org` is reachable, leave **USE OFFLINE DEMO DATA** OFF; if offline/rate-limited, toggle **USE OFFLINE DEMO DATA** ON (`SAMPLE` mode) and set Threshold to `50 KM`.
- Toggle **DEMO GUIDE** ON (`Step 1 / 6`) for structured narration.

## Emergency Recovery
- **Live CelesTrak 403/Timeout**: Flip **USE OFFLINE DEMO DATA** ON—never claim `SAMPLE` is `LIVE`.
- **Stuck Screening Job**: Click **CANCEL JOB** in the Control Deck, or restart `python run.py`.
- **Reset Demo State**: Click **RESET** in the **Guided Jury Demo** bar to return to `Step 1 / 6` cleanly.
