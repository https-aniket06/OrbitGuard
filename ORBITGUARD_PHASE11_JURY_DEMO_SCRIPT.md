# OrbitGuard Phase 11 — 5–7 Minute Jury Demonstration Script

**Mode:** Live (when networked) or `SAMPLE` (`USE OFFLINE DEMO DATA` toggled ON). Never present `SAMPLE` events as live conjunctions.

---

## 0:00 – 0:45 | Opening & Mission Context
- **UI**: Dashboard loaded at `http://localhost:5173/`, showing `SYSTEM NOMINAL`, `AWAITING SCREENING RUN`, and `LIVE MODE` / `SAMPLE MODE`.
- **Click**: `DEMO GUIDE` button in the top action bar to open the **Guided Jury Demo** bar (`Step 1 / 6`).
- **Narration**: *"Low Earth Orbit is increasingly congested. OrbitGuard is a research-grade conjunction screening and collision-risk prototype. Notice it starts empty—no fake seed numbers—and strictly separates LIVE CelesTrak ingestion from SAMPLE demo data."*

## 0:45 – 1:45 | Data Provenance & Real-Time Screening
- **UI Action**: Select Catalog Group (`Space Stations`), Forecast Window (`72 H`), Threshold (`25 KM`, or `50 KM` in `SAMPLE` mode), and click **INITIALIZE SCREENING**.
- **Expected Output**: Real backend job progress (`FETCHING TLES`, `PROPAGATING SGP4 (i/N)`, `SCREENING AND REFINING`) with a `CANCEL JOB` button, followed by the Provenance Banner (`MODE`, `SOURCE`, `RETRIEVED`, `COVARIANCE: UNAVAILABLE`).
- **Narration**: *"We propagate every object with SGP4, prune impossible pairs with exact radial-band and 3D AABB bounds, and refine closest approach using multi-local-minima Golden-Section SGP4."*

## 1:45 – 2:45 | Real TEME Orbital Radar & Risk Separation
- **UI Action**: Point to **Radar View** (`TEME X-Y`), drag the **FORECAST EPOCH OFFSET** slider (`T+...H`), and point to the amber 2D Z-axis disclaimer.
- **UI Action**: Click the top conjunction row in the **Precision Event Ledger** to open the **Flight Analysis** drawer.
- **Narration**: *"In the drawer, notice we separate our 0–100 Geometric Risk Score from statistical Collision Probability (Pc). Because TLEs do not include covariance or spacecraft size, Pc is honestly reported as UNAVAILABLE—or computed via 2D B-plane integration if you upload a CCSDS CDM."*

## 2:45 – 4:15 | Maneuver Analysis & Trajectory Simulation
- **UI Action**: In `FlightDrawer`, click **ANALYZE AVOIDANCE MANEUVERS**, then click **SIMULATE TRAJECTORY** on the top candidate. Click **PLAY** / scrub the time slider.
- **Narration**: *"OrbitGuard evaluates 6 RTN directions using Encke differential two-body+J2 RK4 propagation, checks Tsiolkovsky propellant constraints, and screens for secondary conjunctions. The simulation shows deterministic trajectory separation—not a flight-ready command or a guaranteed success probability."*

## 4:15 – 5:30 | Grounded Aerospace AI Assistant & Persistent History
- **UI Action**: Click **EXPLAIN EVENT** in the **Aerospace AI Assistant** section (toggle **SIMPLE** vs **TECHNICAL**).
- **UI Action**: Close drawer, switch to **HISTORY** tab, show SQLite-persisted runs and pair evolution.
- **Narration**: *"Our Aerospace AI Assistant translates these exact backend numbers for novice operators and refuses to invent missing Pc or declare flight readiness. Every run is persisted in SQLite for trend tracking."*

## 5:30 – 6:00 | Closing & Scientific Honesty
- **Narration**: *"OrbitGuard is a benchmark-validated research prototype (66+ backend tests passing, B-plane Pc validated against SciPy dblquad to 1e-4, N=1000 screened in 147.3 s). We clearly disclose remaining limitations: no external EOP live feed in offline mode, zero process noise in 6x6 STM, and no differential drag."*
