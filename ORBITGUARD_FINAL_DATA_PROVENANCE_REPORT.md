# OrbitGuard — Final Data Provenance Report

## 1. Strict `LIVE` vs `SAMPLE` Separation
- **`SAMPLE` Mode**: Uses `backend/data/sample_tles.txt` (real ISS ZARYA TLE + two deterministic `SIM-DEBRIS` objects). Explicitly labeled `SAMPLE` across API responses, UI badges, and CSV/PDF exports.
- **`LIVE` Mode**: Queries CelesTrak GP/TLE feeds or fresh local cache (`backend/data/cache/`). Rate limits, HTTP errors, and timeouts raise explicit errors rather than silently falling back to `SAMPLE` data (`test_live_mode_never_falls_back_to_sample_on_network_error`, `test_celestrak_rate_limit_and_timeout_raise_without_sample_fallback`).

## 2. TLE Age, Cache & External Service Status
- **TLE Epoch & Age**: Every screened event records `tle_epoch_a_iso`, `tle_epoch_b_iso`, `tle_age_a_hours`, `tle_age_b_hours`, `is_stale_tle`, and `data_quality_status`.
- **Cached Real Dataset**: `backend/data/cache/active.tle` (`16,010` real CelesTrak records) used for offline scalability and completeness validation.
- **External Services Status**:
  - `CelesTrak` live fetch: **UNVERIFIED** in this environment (HTTP `403` in restricted sandbox).
  - `ESA DISCOSweb` dimensions: **UNVERIFIED** (`ORBITGUARD_DISCOS_TOKEN` unset; fallback hard-body radius assumptions explicitly flagged).
  - `IERS EOP` live retrieval: **UNVERIFIED** offline (falls back to bundled/explicit EOP status disclosure).
