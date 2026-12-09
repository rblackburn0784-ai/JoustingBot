# v2.9.8g6a — Private Discord Activation & Live Testing

Fail-closed activation: the existing Discord service remains offline until
all secrets/IDs, full pinned art, and explicit operator confirmations are
present. No automatic migration, registration, owner creation or Discord
connection occurs when these preconditions fail. Keep a single replica.

Required variables already set in the service: DATABASE_URL, JOUST_ROLE
(discord-qa), JOUST_ASSET_BASE_URL, JOUST_ASSET_MANIFEST_SHA256,
JOUST_REQUIRE_FULL_ART (true). Operator supplies DISCORD_BOT_TOKEN privately,
JOUST_QA_GUILD_ID, JOUST_QA_TESTER_IDS and initial
JOUST_BOOTSTRAP_ADMIN_DISCORD_ID. Owner must be an approved tester.

Before setting JOUST_QA_ENABLED=true, obtain a private recoverable
production backup and verify its restore independently. Set
JOUST_QA_BACKUP_VERIFIED=true only when this is complete. Stop any old
gateway using the token and then set JOUST_QA_LEGACY_STOPPED=true.
These flags are operator attestations, not automated proof. An isolated
CI restore is not a production backup. No credentials in chat or logs.

Verify all CI workflows including the new pinned R2 render job. Deploy
the locked foundation first after backup; then deploy the tested Discord
commit with the above gates. Check schema 6 and guild command sync/health.
Remove bootstrap owner variable after first provisioning. No public domain
or registration routes. Test /lists menu and /lists admin, create a knight
and horse, train and replay, check injury/XP persistence, then add approved
testers to exercise challenges and four-player tournaments. Public launch
requires actual Discord acceptance and backup policy, not merely CI.

## v2.9.8g6b disposable QA exception
Explicit operator opt-in JOUST_QA_DISPOSABLE_DB=true permits first activation without a production backup only if every existing application table other than the realm and migration ledger is empty. Exact SQL checks run under table locks in the migration transaction. A durable audit marker permits QA restarts. No deletion or reset occurs. Keep public registration locked; remove disposable opt-in and require a real verified backup before non-disposable gameplay. The legacy-stop confirmation remains mandatory.
