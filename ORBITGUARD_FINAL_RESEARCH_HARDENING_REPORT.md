# OrbitGuard — Final Research Hardening Report

**Date:** 2026-12-27  
**Repository:** `https://github.com/https-aniket06/OrbitGuard.git` (`main`)  
**Classification:** **RELEASE READY WITH DOCUMENTED LIMITATIONS** (Benchmark-validated research prototype; NOT operationally certified or flight-ready)

---

## 1. Initial State & Work Completed
- **Baseline:** Commit `17c14a88c3fcf2e58bd4a11eaa25c0194d5564ea` (`main`, clean working tree).
- **External LLM Post-Output Numeric & Safety Verifier (`backend/app/assistant.py`):**
  - Added `_extract_trusted_numbers` and `_verify_llm_response` to validate optional external LLM responses against trusted backend JSON (`miss_distance_km`, `relative_velocity_kmps`, `risk_score`, `Pc`, `HBR`, `tle_age`, maneuver `delta_v_mps`, `predicted_miss_distance_km`, `estimated_propellant_kg`).
  - Rejects fabricated `Pc` when covariance is unavailable, rejects conflicting unit-bearing orbital numbers (`km`, `km/s`, `m/s`, `kg`), and rejects `flight-certified` / unqualified `flight-ready` claims—falling back to `_deterministic_answer(req)` with an explicit disclaimer.
  - Verified via mocked-provider interface tests in `backend/tests/test_final_llm_verifier.py` (real external LLM provider remains untested because `ORBITGUARD_LLM_API_KEY` is unset).
- **External Frame Validation Status (`frames.py`):**
  - Checked Python environment and pip cache: `astropy`, `pyerfa`, and `jplephem` are **not installed** and no local wheels are cached in this offline environment.
  - Therefore, external SOFA/ERFA vector validation remains **UNVERIFIED** (no reference vectors fabricated). Internal orthogonality, determinant, and round-trip checks (`<= 3.35e-16`), plus EOP interpolation and `ITRF->TEME` UT1/polar-motion sensitivity (`232.63 m` shift), remain verified.

## 2. Scalability Benchmark Results (`active.tle`, `16,010` records, 12 h @ 60 s, `25 km` threshold)
Executed with `tracemalloc` (`part4_scalability_benchmark.py`):

| `N` Objects | Prop (s) | AABB Screen+Refine (s) | Peak Mem (MB) | Spatial Hash Screen+Refine (s) | Events (`AABB == Hash`) |
|---:|---:|---:|---:|---:|---:|
| **60** | 0.321 | 0.704 | 3.82 | 0.119 | 2 |
| **150** | 0.525 | 2.146 | 6.44 | 0.720 | 3 |
| **250** | 0.895 | 5.019 | 10.67 | 1.316 | 5 |
| **500** | 1.815 | 23.309 | 21.30 | 4.662 | 30 |
| **1000** | 3.721 | 111.997 | 42.67 | 18.880 | 204 |

- At `N=1000`, `use_spatial_hash=True` reduced screening+refinement runtime by **5.93×** (`111.997 s` → `18.880 s`) with **identical `204` events**.
- **`N=2000..16,010` remains UNVERIFIED** (not executed; `N=14,000+` is not claimed).

## 3. Final Verification & Remaining Limitations
- **Backend `pytest`:** **87 passed, 2 skipped, 1 warning** (offline CelesTrak / DISCOS token skips).
- **Frontend `npm run build` & Playwright E2E:** Passed (`0` console errors, `0` page errors).
- **Remaining Limitations:** Offline `astropy`/`pyerfa` unavailable; live CelesTrak/DISCOS/IERS/LLM unverified offline; `Q=0` in 6×6 STM; no drag/SRP/attitude in maneuvers; `N=14,000+` catalog screening unverified.
