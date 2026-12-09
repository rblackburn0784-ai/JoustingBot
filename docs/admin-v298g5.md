# v2.9.8g5 — Royal Administration

Schema 6 adds opaque invitation references and persistent respec timestamps.
One initial administrator can be provisioned with the private Railway variable
JOUST_BOOTSTRAP_ADMIN_DISCORD_ID, which must be on the QA tester allowlist.
This is an operator setting, not a player command. It refuses a different
owner if an admin exists. Remove the variable after provisioning. No
self-suspension or administrator role changes through the bot.

/lists admin opens private accounts, suspension, reactivation, access
revocation, invitation management, password reset queue, audit, diagnostics
and tournament controls. Plaintext invite/reset tokens are returned once
in a private response; no email or password collection. Deliver out of
band only. /lists request_reset is for verified linked Discord accounts.
Approve only after independent identity verification; the reset token lasts
30 minutes and redemption revokes sessions, links and outstanding reset
tokens. Anonymous web recovery, HTTP registration/login/reset endpoints,
and HTTPS invitation links remain for the website release. Do not issue live
invitations yet. Link conflicts remain blocked by unique constraints; no
automatic merges. Suspended tournament entrants require manual adjudication.

Stat reallocation retains the 20-point pool and 14-day cooldown, rejects
active challenges and open tournament registration/participation. Original
honorary progression standards remain separate from title banners.

## Maintenance acceptance gate

No destructive reset or restore is exposed through Discord. Before public
launch verify a private database backup and restore in an isolated test
database. Keep backups encrypted and access-restricted: they contain account
data and password hashes, never put them in the public artwork bucket.
Stop all game writers before any QA gameplay reset. Preserve accounts,
roles, identity bindings, invitation history, audit history and the migration
ledger. Only gameplay tables may be cleared, with an explicit confirmation
and a verified fresh backup. Automated backup scheduling, a guarded reset
executor and a real restore drill remain acceptance work. This release has
not taken a live backup, reset or restored any data.
