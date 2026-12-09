# v2.9.8 — Railway Deployment Foundations

This release adds a safe hosting entry point, Docker build, Railway health probe,
environment validation, invitation-account credential primitives and tests.
The existing local Discord bot, combat rules, assets, and JSON data paths are
unchanged. This is not a playable Railway deployment.

## Environments and cutover

- Development: existing local bot, `python main.py`.
- Staging: foundation only; later a separate empty PostgreSQL database and test
  Discord application. Never share the production bot token or database.
- Production: foundation only until the transactional shared store, account
  mapping and all gameplay entry points have passed acceptance.
- Railway services: jousting-web (future web/API), jousting-discord (future
  gateway), jousting-postgres (planned in v2.9.8a). Only one gateway instance
  per token. No public Discord gateway endpoint required.
- Do not attach or start the Discord service yet. Do not set a bot token on the
  web service. Do not migrate or delete legacy test data; initialize a fresh
  independent database in v2.9.8a.
- Set JOUST_ENV to staging or production as appropriate; JOUST_ROLE=foundation
  is the only supported hosted role in this release. PORT is supplied by Railway.
  Future DATABASE_URL and Discord secrets belong in service-scoped secret
  variables, never in source or diagnostics. No .env file is copied by Docker.
- /healthz reports process health only; /readyz reports 503 because gameplay
  is intentionally unavailable. No registration or mutation endpoints exist.

## Invitation-only access (no email collection)

Use permanent internal numeric player keys, independent of public login IDs
and Discord snowflakes. Discord players retain Discord login; email is neither
required nor collected. Normalize website login IDs case-insensitively.
Each account owns at most one knight, and Discord IDs and login IDs are unique.
Website-only players receive an administrator-issued registration link. The
administrator issues one per approved person; this reduces, but cannot
guarantee prevention of, alternate accounts. No public self-registration.

1. An administrator authenticated and authorized server-side creates a
   random 256-bit invitation, bound to one intended recipient/reference and
   expiring after 7 days by default. Show the plaintext link only at issuance;
   persist its purpose-separated SHA-256 digest, issuer, expiry, revocation and
   consumption metadata. Use an HTTPS origin configured by the server.
2. A GET or link preview never claims the invitation. The recipient chooses a
   unique player login ID (3–24 letters, digits or underscores) and a password
   (15–128 characters). Explicit POST with CSRF protection and rate limiting.
3. In a single PostgreSQL transaction, conditionally claim an unexpired,
   unused, unrevoked token, insert the account, and record the claim. The
   unique constraints and transaction must make simultaneous redemption safe.
   A failed registration rolls back the claim. No knight until creation
   succeeds; knight ownership has a UNIQUE account ID constraint.
4. Passwords are salted and hashed with PBKDF2-HMAC-SHA256 (600,000 iterations,
   format versioned for upgrades); no plaintext or reversible storage.
   Before exposing login, add throttling per account and IP, generic failures,
   breached-password screening where practical, secure HTTP-only SameSite
   cookies, server-side sessions, session expiry and CSRF protection.
5. A player can submit a reset request by login ID with generic response and
   abuse throttling. Admin verifies identity through an established out-of-band
   contact, never solely from a claimed username. Admin approves or denies.
   Approval creates a separate one-use reset link (30-minute default expiry).
   The player chooses a new password. Admin never sees it. Atomically consume
   the reset token, update password, revoke old reset tokens and sessions.
   A reset cannot create an account or knight. Audit approvals and revocations.
6. For Discord linking, require proof of control of both identities using an
   authenticated session and one-use link challenge. Reject links if either
   account already has a conflicting identity/knight. Do not auto-merge
   accounts or trust a user-submitted Discord ID.
7. Use no-store/no-referrer pages, no third-party scripts on secret-bearing
   pages, no token logging, and redirect/strip URL secrets after exchange.
   Admins must be able to revoke unused invitations and reset links. Use
   explicit role checks and audit logs for administrative actions.

The credential helpers in services/account_security.py are implemented and
tested independently; the database transactions, UI, reset queue, OAuth,
session middleware, admin permissions and delivery remain future work. Do not
expose credential helpers as a standalone authentication service.

## Validation

Run:
```sh
python -m unittest discover -s tests -p 'test_v298_hosting.py' -v
python -m unittest discover -s tests -v
docker build -t jousting-foundation .
docker run --rm -p 8080:8080 jousting-foundation
curl -i http://localhost:8080/healthz
curl -i http://localhost:8080/readyz
```
Expected: health 200; readiness 503. Before a later production cutover,
require DB restart persistence, duplicate invite/reset concurrency tests,
single-knight ownership, Discord-link proof, shared cooldowns and idempotent
match rewards, plus full real-asset animation and live Discord verification.
