# v2.9.9l — Full Website Acceptance & Administrator Entrance

## Operator access

Open /admin-login. With the existing Discord-only bootstrap administrator,
use /lists link_web in the approved QA server and paste the private one-use
10-minute seal. No Player ID, passphrase or knight needed. Ignore the
old gateway's stale registration wording. The existing account must already
be administrator. Never type a raw Discord ID as proof of identity.

The next gateway release adds /lists admin_web, usable for already-linked
administrators too. Its purpose-separated seal cannot be used for ordinary
account linking. New dedicated seals revoke older outstanding web seals.
The pinned older gateway remains compatible for Discord-only admins.
The new session lasts eight hours and uses Secure, HttpOnly, SameSite Strict
cookies, fresh CSRF, no-store responses, same-origin POST and bounded
throttling. The login transaction checks the current role under account
lock, consumes the seal once, writes a session and audits the event without
the secret. No role escalation or new account is possible through this route.
Normal player login and invite registration remain unchanged.

## Acceptance

Run all existing unit, isolated PostgreSQL, Docker, real pinned artwork,
desktop/mobile browser, cinematic playback and soundtrack tests. New tests
cover no-player-ID access, normal-player refusal, replay, purpose separation,
expired/revoked seals, session expiry, simultaneous redemption and forged
Discord identifiers. No schema migration. Do not deploy failed builds.
Production visual review, actual device listening, simultaneous real-player
testing and independent off-service backup/restore evidence remain mandatory
before a public launch. Private QA only. No database resets or changes to
actual player data. Keep Discord pinned until its next explicit deployment.
