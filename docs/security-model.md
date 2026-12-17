# Security Model — V1.1

- **Password Hashing:** Argon2id (`argon2-cffi`).
- **Session Management:** Server-side `user_sessions` table with SHA-256 hashed tokens in `HttpOnly`, `SameSite=Lax` cookies (`Secure` configurable via `COOKIE_SECURE=true` in HTTPS production), explicit expiry (`SESSION_TTL_HOURS`), and revocation on logout.
- **CSRF Protection:** `X-CSRF-Token` header required and verified against `user_sessions.csrf_token` on all `POST`, `PATCH`, `PUT`, and `DELETE` mutations.
- **Tenant Isolation:** `AuthContext.tenant_id` is derived exclusively from the authenticated server-side session—never trusted from client payloads. All case, order, import, dashboard, and AI queries filter by `tenant_id`. Cross-tenant object ID lookups return `404 Not Found`.
- **RBAC:** Centralized role checks (`admin`, `operator`) and `can_approve_resolutions` enforcement in `app/application/services/auth_service.py`.
- **Rate Limiting:** Atomic Redis Lua fixed-window rate limiter on login (by IP and email), general tenant API traffic, CSV imports, webhooks, and LLM endpoints, returning `429` with `Retry-After`.
- **Telemetry & Logs:** `redact_pii()` and structured logging exclude passwords, session tokens, API keys, and raw LLM prompts.
