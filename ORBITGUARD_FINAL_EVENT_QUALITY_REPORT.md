# OrbitGuard — Final Event Quality Report

## 1. Investigation of the `60,989`-Event Result (`N=16,010`, `1.0h @ 60s`, `25 km`)
- `_closest_approach` in `backend/app/conjunction.py` returns **at most one** `RawConjunction` per pair (its global minimum over the forecast window).
- Direct inspection at `N=2,000` (`141` events) confirmed:
  - **Unique unordered pairs**: `141 / 141` (`0` duplicate pairs, `0` repeated interval detections).
  - **Miss distance**: `min = 0.6211 km`, `median = 16.3452 km`, `max = 25.0000 km`.
  - **Relative velocity**: `min = 0.0001 km/s`, `median = 11.0061 km/s`, `max = 15.1687 km/s`.
  - **Refinement**: `133` `GOLDEN_SECTION_MULTI_MINIMA_SGP4`, `8` `DISCRETE_GRID`.
  - **Constellation share**: `63` Starlink-involved (`44.7%`), `78` other objects (`55.3%`).
- Conclusion: The `60,989` events at `N=16,010` represent `60,989` distinct object pairs passing within `25 km` in dense LEO shells (primarily Starlink/OneWeb trains and crossing shells), not duplicate pair artifacts.
