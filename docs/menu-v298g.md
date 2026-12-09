# v2.9.8g — Hosted Bot Consolidation: illustrated menus

/list commands remain available as /lists; /lists menu now opens a private
interactive message with the original artwork via services.ui_art. The
owner, QA guild, allowlist and current menu revision are checked on each
button, select and modal. Menu actions use the shared PostgreSQL store,
not legacy JSON. A lock rejects concurrent operations on the same menu;
database locks remain authoritative across menus and clients. Navigation
replaces embed, view and attachments in the original message. Missing art
uses the same text and controls. A failed edit does not repeat a mutation;
the player can reopen the menu. Views expire after four minutes.

Implemented: knight creation/profile, paginated stable, bind and coat,
equipment category/item selection, explicit shop purchase and separate equip,
arena previews, NPC training, challenge issue/list/lock/accept/decline, injury
readout and saved-match lookup. Tactics and attribute entry use simple forms
rather than the legacy full builders. Menus and recaps are private in QA;
cinematic pass animations, public broadcasts, scorecards, and full interactive
tactic builders remain later work. Account linking remains via slash commands.
Tournament, House, care/treatment, daily goals, titles and admin operations
are labelled unavailable; no legacy mutating cogs are loaded.

Both foundation and Discord QA startup now use the same pinned asset loader.
Configure the Discord service with the already verified R2 origin, manifest
pin and JOUST_REQUIRE_FULL_ART=true if visual QA requires all art.
Do not start the gateway before the token, QA guild and tester allowlist
are configured, old bot is stopped, and CI succeeds. No public launch.
