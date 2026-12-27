# OrbitGuard Phase 22 — Security Audit Report

## 1. Scope & Threat Model
OrbitGuard is a **single-operator startup MVP / research prototype**. It is not a multi-tenant SaaS platform or an operationally certified flight-safety system.

## 2. Verified Security Controls
1. **API Key Authentication (`backend/security.py`, `backend/main.py`)**:
   - Supports optional `ORBITGUARD_API_KEY` enforcement on protected endpoints while keeping `/api/health` public for container health probes.
   - Tested by `test_api_key_authentication_and_public_health`.
2. **Rate Limiting & Payload Size Limits (`backend/security.py`)**:
   - Enforces request rate limits and rejects oversized CDM payloads (`test_rate_limiter_and_cdm_size_limit`).
3. **Aerospace AI Assistant Guardrails (`backend/app/ai_assistant.py`)**:
   - Grounded strictly in computed screening/conjunction records; rejects prompt-injection attempts and refuses to fabricate collision probability (`Pc`) or operational certification claims (`test_ai_assistant_prompt_injection_and_missing_data_safety`, `test_grounded_aerospace_ai_assistant_never_fabricates_pc`, `test_external_llm_verifier_rejects_fabricated_pc_and_cert_claims`).
4. **No Hardcoded Secrets in Source or Frontend Bundle**:
   - Production Vite build (`dist/assets/index-BrLItgId.js`) contains no backend API keys or `ORBITGUARD_DISCOS_TOKEN`.
5. **Strict `LIVE` vs `SAMPLE` Provenance Separation**:
   - `CelesTrak` rate limits/timeouts raise explicit errors rather than silently falling back to `SAMPLE` data (`test_celestrak_rate_limit_and_timeout_raise_without_sample_fallback`).

## 3. Explicit Trust Boundary: `X-Operator-Scope`
- `X-Operator-Scope` is a **client-supplied logical namespace header** used to isolate watchlists, alerts, and notifications in SQLite (`test_watchlist_crud_validation_and_ownership_isolation`).
- **Limitation**: Because `X-Operator-Scope` is not cryptographically signed or bound to an identity provider (JWT/OAuth2/OIDC), it provides logical workspace separation for a single-operator MVP and **must not** be relied upon as an adversarial multi-tenant security boundary without adding proper user authentication.
