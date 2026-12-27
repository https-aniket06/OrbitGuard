# OrbitGuard — 3-Minute Live Jury Demo Script (Offline-Safe `SAMPLE` Mode)

**Target Duration:** 3:00 (`0:00 – 3:00`)  
**Required Mode:** Offline `SAMPLE` mode (`USE OFFLINE DEMO DATA` ON, Threshold `50 KM`) — works with zero internet, zero ESA DISCOS token, zero EOP file, and zero external LLM key.

---

## Click-by-Click Demo Flow

| Time | Presenter Action | What Appears on Screen | Presenter Narration (Spoken) | Concept & Mandatory Disclosure |
|---|---|---|---|---|
| **0:00–0:25** | Open `http://localhost:5173/`. Click **DEMO GUIDE** in top bar (`Step 1 / 6`). Flip **USE OFFLINE DEMO DATA** ON and set Threshold to `50 KM`. | Header shows `SYSTEM NOMINAL` & `SAMPLE` badge. `GuidedDemoBar` shows **1. Mission & Data Provenance** with `SAMPLE DATA` pill. Dashboard starts empty (`AWAITING SCREENING RUN`). | *"OrbitGuard starts intentionally empty—no fake seed numbers. Notice the `SAMPLE DATA` badge: OrbitGuard strictly isolates live CelesTrak ingestion from offline sample data and never silently substitutes sample data for live telemetry."* | **Data Provenance:** Strict `LIVE` vs `SAMPLE` isolation. |
| **0:25–0:55** | Click **NEXT** (`Step 2 / 6`). Click **INITIALIZE SCREENING** in the right-hand Control Deck. | Real backend job stages progress (`FETCHING TLES`, `PROPAGATING SGP4`, `SCREENING AND REFINING`) with `CANCEL JOB` support; Provenance Banner & Precision Event Ledger populate. | *"Clicking Initialize Screening runs vectorized SGP4 propagation, prunes impossible pairs using exact radial-band and 3D AABB bounds, and refines closest approach via multi-local-minima Golden-Section SGP4."* | **Screening & Pruning:** Sub-step TCA refinement without coarse-grid misses. |
| **0:55–1:20** | Click **NEXT** (`Step 3 / 6`). Point to **Radar View**, drag the **FORECAST EPOCH OFFSET** slider, and point to the amber disclaimer. | 2D TEME `X-Y` projection updates satellite positions dynamically; amber banner notes vertical `Z`-separation is omitted. | *"This radar plots real SGP4-propagated TEME X-Y coordinates—not a static SVG. As our amber disclosure notes, this is a 2D X-Y projection, so vertical Z-separation is shown in the 3D miss tooltip rather than on the plane."* | **Real TEME Visualization:** Explicit 2D X-Y projection caveat. |
| **1:20–1:50** | Click **NEXT** (`Step 4 / 6`). Click the flagged conjunction row in the **Precision Event Ledger**. | **Flight Analysis** drawer opens showing 0–100 Risk Score Breakdown, `Pc: UNAVAILABLE`, TLE age/epoch provenance, and optional CCSDS CDM input. | *"We strictly separate our 0–100 geometric Risk Score from statistical Collision Probability. Because TLEs lack covariance and spacecraft dimensions, OrbitGuard honestly reports Pc as UNAVAILABLE—only computing 2D B-plane Pc when validated covariance is supplied via CCSDS CDM."* | **Risk Score ≠ $P_c$:** TLE-only runs cannot yield valid $P_c$ without covariance. |
| **1:50–2:30** | Click **NEXT** (`Step 5 / 6`). In `FlightDrawer`, click **ANALYZE AVOIDANCE MANEUVERS**, then **SIMULATE TRAJECTORY** on the top candidate; click **PLAY**. | Candidate RTN maneuvers appear with $\Delta V$, lead time, secondary conjunction count, and `MATHEMATICALLY_EVALUATED_ONLY`; trajectory simulator plots baseline vs. post-maneuver separation (`DETERMINISTIC_SEPARATION_*`). | *"Our maneuver engine evaluates RTN burns using differential Encke J2 RK4 propagation and screens for secondary conjunctions. This simulation shows deterministic trajectory separation—not an operational flight command or guaranteed collision avoidance."* | **Maneuver Simulation:** Deterministic comparison, not flight-ready. |
| **2:30–3:00** | Click **NEXT** (`Step 6 / 6`). Click **EXPLAIN EVENT** in the **Aerospace AI Assistant**, then close drawer and click **HISTORY** tab. Click **RESET** / close demo bar. | `.ai-reply` displays grounded explanation citing actual miss distance, `UNAVAILABLE` $P_c$, and stale TLE warning; **HISTORY** tab shows SQLite-persisted screening runs. | *"Our Aerospace AI Assistant explains these exact backend calculations in plain language and refuses to invent missing Pc or certify flight readiness. Every run survives restarts in SQLite. OrbitGuard is a benchmark-validated research prototype—not flight-ready."* | **Grounded AI & Persistence:** Zero hallucination + SQLite audit trail + final non-flight-ready disclosure. |

---

## Fallback Plan (If Anything Misbehaves Live)
1. **Live CelesTrak Fails (`403`/`429`/Timeout):** Keep **USE OFFLINE DEMO DATA** ON (`SAMPLE` mode) and state transparently that the demo is running on the bundled offline TLE fixture.
2. **Screening Job Hangs:** Click **CANCEL JOB** in the Control Deck, or restart `python run.py` in Terminal 1.
3. **Demo Step Out of Sync:** Click **RESET** in the `GuidedDemoBar` to return cleanly to `Step 1 / 6`.
4. **UI/Server Crash Backup:** Present the pre-captured screenshots/recording and `ORBITGUARD_FINAL_JURY_PRESENTATION.md` slides.
