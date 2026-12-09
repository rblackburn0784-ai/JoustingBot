# v2.9.8b — Universal Player Identity

The shared account store now implements internal account resolution, verified
Discord identity mapping, invitation issuance/revocation/redemption, and
two-way single-use linking. No email. The existing gateway and web routes
are not connected to these operations yet. Password login/session/reset UI
and admin bootstrap remain future work; no public registration is enabled.

Trust boundary: IdentityStore methods accept authenticated actor IDs only
from server adapters. resolve_discord and attach_discord must receive a
verified Discord subject (gateway interaction or validated OAuth), not a
user-supplied ID. Do not call resolve_discord before attach_discord when
redeeming a link for a new Discord subject. Do not automatically merge
existing accounts, even if both appear empty; manual adjudication is required.

All operations use PostgreSQL transactions, with database row locking and
unique constraints. Invitation redemption rolls back if the login already
exists or the invitation expires. Recipient references are trimmed and
case-insensitively unique among non-revoked invites; a consumed reference
cannot be reused. Admin must revoke expired unused invites to issue a
replacement. Recipient labels are administrator-chosen non-email references,
not proof of real-world identity. Raw tokens are returned only at issuance,
stored as hashes; do not log them. Seven-day invitations, ten-minute linking
tokens. Multiple outstanding links cannot replace a linked credential.
Both directions preserve the same account and knight ID. A conflicting
Discord or web account is rejected rather than merged.

Migration 0002 adds recipient uniqueness and explicit link direction.
Migration 0001 remains byte-identical. Only the health-only process runs
on Railway at this stage. Never enable gateway/HTTP registration until
trusted adapters, admin authentication/bootstrap, rate limits, secure
sessions, CSRF protection, reset workflow and cross-platform game services
have been implemented and verified. No test accounts are seeded.

Run the PostgreSQL integration tests with a disposable isolated database
(JOUST_TEST_DATABASE_URL) and verify both migration and identity suites.
