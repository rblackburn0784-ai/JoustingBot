# v2.9.9c — The Knight's Quarters

The first website gameplay-management release, reusing the shared schema 6
and original services. No new migration. Discord remains pinned. Accounts
must have a valid session, same-origin CSRF seal and explicit QA account
access. Three POST routes create a knight, reallocate stats or save preferred
tactics. All use the existing shared methods and server rules. Actor ID
comes only from the session. Session digest is rechecked under the same
account row lock used by Discord mutations; logout takes the same lock.
No arbitrary actor IDs, duplicate knights, client-supplied totals or stat
bonuses. Reallocation retains 14-day cooldown and challenge/tournament
guards. Tactics retain the original six options/categories and engine.

Authenticated navigation shows real gold, yard XP, wounds and knight name.
The illustrated dashboard shows attributes, prestige tier, competitive stats,
equipped gear, bound horse, injury recovery timestamps and preferred tactics.
Training is excluded from competitive records. No combat, shopping, horse
creation, treatment, tournament administration or achievements mutation on
web yet. Existing Discord actions are reflected on next page load. The current
account-wide mutation throttler is in-memory QA only.

Tests extend the PostgreSQL HTTP integration suite for creation, validation,
session revocation, forged fields, duplicate creation, reallocation, tactics
and shared Discord identity. Browser CI captures synthetic create/knight
pages at desktop and mobile widths using real R2 artwork. Actual browser
authentication and live QA remain separate. Deploy only web service after
tests; preserve IPv6 dual-stack listener, PORT=8080, healthcheck and HTTPS
origin. Do not reset data.
