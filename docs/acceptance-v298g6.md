# v2.9.8g6 — Hosted Discord acceptance gate

This is a pre-live acceptance build, not public release certification.
Populated menu tests use a disposable PostgreSQL schema, covering ordinary
player, honours, admin and completed tournament views. No production
records are created. The optional JOUST_QA_ART_SMOKE=true startup test
decodes real hydrated menu artwork, six introductions, all five coats,
30 title galleries, one animated and reduced-motion pass and three final
scorecard templates. It renders synthetic fixtures without DB writes.
Visual alignment and real Discord interaction timing still need human QA.

## Before activation

1. Verify both CI workflows on the exact commit.
2. Secure a private recoverable PostgreSQL backup, restore in isolation.
   Railway manual/scheduled volume backup requires an eligible workspace.
   Do not change plan, restore production or reset gameplay automatically.
   If unavailable, use a PostgreSQL 18-compatible logical backup from a
   trusted private operator environment and test its restore separately.
3. Deploy the locked web foundation and verify schema 6, full R2 audit and
   optional graphical smoke. Do not open a public domain yet.
4. Stop the old local gateway using the same token. In the existing
   jousting-discord service, privately configure DISCORD_BOT_TOKEN,
   JOUST_QA_GUILD_ID, JOUST_QA_TESTER_IDS and
   JOUST_BOOTSTRAP_ADMIN_DISCORD_ID (owner must be a tester).
   Keep JOUST_QA_ENABLED=false until these checks are completed.
5. Invite bot to private test guild with bot/application commands scopes.
   One replica. Enable QA and deploy exact tested commit; verify gateway
   health and guild-only commands. Remove initial owner bootstrap variable
   after provisioning.
6. Test /lists menu, knight creation, stable, gear, training, both challenge
   participants, replay, four-player event, honours, recovery, suspension,
   restart persistence, reduced motion and two concurrent players.
7. Verify no credentials in logs, one reward per match and no public
   registration. Keep web registration locked.

Remaining known limitations: no website auth endpoints, no public cinematic
broadcast, suspended entrants may block a tournament, no automatic reset
executor, no automatic backup on ineligible workspace, advanced event
creation UI and complete live visual acceptance outstanding.

The CI restore drill uses PostgreSQL 18's pg_dump and pg_restore in a disposable service container, restoring a seeded schema into a separate test database and verifying identity, ledger, replay and progression. It does not back up or restore the Railway production database.
