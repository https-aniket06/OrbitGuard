# OrbitGuard Phase 22 — Deployment Verification Report

## 1. Verified Local Deployment & Build Checks
| Check | Command / Target | Observed Result | Status |
|---|---|---|---|
| Frontend Production Build | `cd orbitguard/frontend; npm run build` | `vite v8.3.0` built `2289` modules in `3.35s` (`dist/assets/index-BrLItgId.js`, `454.91 kB`) | **PASSED** |
| Phase 13 Clean-Start E2E | `e2e_phase13.py` (Playwright Chromium + live Uvicorn + Vite proxy) | `PHASE13_E2E_PASS: health=ok, rows=1, console_errors=0, page_errors=0` | **PASSED** |
| Phase 18 Monitoring E2E | `e2e_phase18_monitoring.py` (Watchlists, Runs, Alerts, Notifications) | `PHASE18_MONITORING_E2E_PASS: console_errors=0, page_errors=0` | **PASSED** |

## 2. Unverified / Blocked Deployment Targets
| Target | Blocker / Observed Condition | Status |
|---|---|---|
| Docker Engine / Docker Compose Runtime | Local Docker CLI failed with `open C:\Users\netca\.docker\config.json: Access is denied`; containers could not be built or started in this environment | **BLOCKED / UNVERIFIED** |
| GitHub Actions Remote CI Runner | Offline sandbox; remote CI execution could not be triggered or observed | **UNVERIFIED** |
| Live External APIs (`CelesTrak`, `ESA DISCOSweb`, `IERS EOP`) | `CelesTrak` returned HTTP `403` in offline/restricted environment; `ORBITGUARD_DISCOS_TOKEN` unset; live EOP retrieval not verified | **UNVERIFIED** |

## 3. Configuration Files Inspected
- `orbitguard/docker-compose.yml`
- `orbitguard/backend/Dockerfile`
- `orbitguard/frontend/Dockerfile`
- `orbitguard/frontend/nginx.conf`
- `orbitguard/.github/workflows/ci.yml`
