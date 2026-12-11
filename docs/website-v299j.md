# v2.9.9j — Royal Administration

Administrator-only Royal Council, available from the Great Hall. Existing
RoyalStore handles account inspection, invitation issue/revocation, verified
recovery decisions, suspension/reactivation and access revocation. Session
and administrator checks apply to every read and write. The web target helper
rechecks the actor's session after both account rows are locked, closing
the gap in the original sorted-lock helper. CSRF, origin and QA throttling
remain in effect. Invite and reset plaintext only appears in no-store
one-time receipt HTML; share privately, never refresh/resubmit the form.
Recovery requires an independent identity check. No passwords or tokens
shown in lists or audit. No new privileges or account promotion.

Metrics include held gold/XP, valid web session accounts (not live presence),
last 24-hour match counts, account and game totals. Read-only diagnostics
report local schema/artwork, not backup verification. Latest 20 audit rows,
invitations and recovery requests; player listing uses 20-row cursors.
Suspended entrants are flagged for review and possible reactivation;
existing marshal controls remain authoritative. No forced results,
forfeiture or manual advancement. No database reset, restore, manual
economy edits, service deployment or public registration control.

No migration or new artwork. Existing tournament scene reused. Admin
browser fixtures contain synthetic data; HTTP tests exercise real isolated
PostgreSQL authorization, revocation and recovery. Private testing only.
Before public release, independent backup/restore proof and live security
acceptance are required. Do not deploy until cumulative CI passes.
