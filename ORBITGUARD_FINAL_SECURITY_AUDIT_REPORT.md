# OrbitGuard — Final Security Audit Report

## 1. Verified Controls
- **API Key Authentication (`backend/app/security.py`)**: `ORBITGUARD_API_KEY` protects endpoints while keeping `/api/health` public (`test_api_key_authentication_and_public_health`).
- **Rate Limiting & Payload Caps**: Sliding-window rate limiter and CDM size limits (`test_rate_limiter_and_cdm_size_limit`).
- **AI Guardrails (`backend/app/assistant.py`)**: Prompt-injection resistance and post-output verifier rejecting fabricated `Pc` or certification claims.
- **Zero Secret Leakage**: Built frontend (`dist/assets/index-BrLItgId.js`) contains no backend secrets or API tokens.

## 2. Trust Boundary Disclosure (`X-Operator-Scope`)
- `X-Operator-Scope` is a **client-supplied logical namespace** for SQLite watchlist/alert isolation (`test_watchlist_crud_validation_and_ownership_isolation`), **not** a cryptographically authenticated multi-tenant boundary. Full multi-tenancy requires JWT/OAuth2/OIDC user identity enforcement.
