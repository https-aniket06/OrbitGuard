# OrbitGuard — Final Memory Profile Report

## 1. Process RSS & `tracemalloc` Observations
- **Process RSS (`psutil`, `1.0h`)**: Started at `87.0 MB`, reached `117.2 MB` at `N=1,000`, `141.7 MB` at `N=5,000`, `230.0 MB` at `N=14,000`, and **`255.4 MB`** at `N=16,010` (`60,989` flagged events).
- **Python `tracemalloc` Peak (Phase 22 run)**: `21.17 MB` at `N=1,000`, `93.10 MB` at `N=5,000`, `496.12 MB` at `N=14,000`, `638.24 MB` at `N=16,010`.
- **Memory Optimization Applied**: Eliminating intermediate Python `(int, int)` tuple lists in `_generate_spatial_hash_candidates_array` and chunking vectorized `(B, T, 3)` trajectory diffs to `chunk_size = 4,096` kept `N=16,010` peak RSS at `255.4 MB`.
