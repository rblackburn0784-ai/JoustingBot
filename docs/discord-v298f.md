# v2.9.8f — Hosted Discord adapter (restricted QA)

The Railway entrypoint supports a separate, guild-scoped /lists QA gateway
using CombatStore (PostgreSQL), never legacy main.py or JSON writes. Default
foundation remains health-only. No public game registration or live cutover.

Only enable after CI passes and the old gateway using the same bot token is
stopped. Configure the existing jousting-discord service, not the web service:

    JOUST_ROLE=discord-qa
    JOUST_QA_ENABLED=true
    JOUST_QA_GUILD_ID=<private test server ID>
    JOUST_QA_TESTER_IDS=<comma-separated approved Discord user IDs>
    DATABASE_URL=${{Postgres.DATABASE_URL}}
    DISCORD_BOT_TOKEN=<set privately in Railway, never in chat or GitHub>

Use one replica. Invite the bot into the private test server with bot and
applications.commands scopes. No privileged message-content or member
intent required. Guild-only sync does not delete old global commands.
Old global commands may still appear until deliberately retired; do not
sync or purge them automatically. A missing token, DB or opt-in fails closed.
The QA gateway uses the production realm database; test characters would
persist, so review/reset before public launch. Do not turn QA on for a
public guild. Account resolution uses verified interaction user IDs.
Only approved guild and user IDs can invoke commands; no arbitrary player ID
is accepted as an actor. Both challenge participants must be approved.
Link redemption deliberately avoids creating an independent account first.

19 QA subcommands provide basic profile, character creation, horse
management, gear, training, challenges, private tactics, replay recaps and
link tokens. These are temporary text/embedded interfaces, not the full
existing menu or cinematic presentation. Tournament, Houses, daily goals,
horse bond and treatment parity remain outstanding, as do password recovery,
admin account provisioning, web sessions, graphics display and live gateway
testing. Do not claim full Discord migration or open registration.

Artwork: the approved exporter now includes the six UI arena backgrounds.
The user-supplied tournament art fills the last required artwork slot.
R2 publication and pinned manifest configuration remain external tasks.
