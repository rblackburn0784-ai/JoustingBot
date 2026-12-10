# v2.9.9b — The United Realm

No schema change. The website adapter uses the existing Discord gateway
commands and account/link constraints. Keep Discord pinned to the tested
v2.9.8g6b deployment; its old "website registration is not open yet" wording
is stale, but linking commands already work.

Existing Discord player: run /lists link_web in the approved QA server,
copy the ten-minute seal privately, visit /link-web, choose a Player ID
and passphrase, then log in. No invitation or second account is necessary.
The original account ID, administrator role, knight and progress remain.

Website-only player: log in, open Account Ledger, choose Bind Discord identity,
confirm the current passphrase, then copy the seal into /lists link_discord
on the approved server. The Discord user must be in the QA allowlist. Do not
run other bot commands first: those create a Discord account if absent.
Conflicting pre-existing identities are rejected, not merged. The newest
website-issued seal supersedes older ones. Seals expire after ten minutes.

Account Ledger displays the original knight's name and link status only.
Web gameplay remains locked. No Discord OAuth, unlinking, account mergers,
or public launch. The private QA website may be reachable through a public
HTTPS Railway domain; account creation remains invitation-only or through
an existing verified Discord account. No email required. No production
backup exists; disposable QA authorisation remains in force.

Deployment: set JOUST_ROLE=website-gates, JOUST_WEB_ORIGIN to the exact
Railway HTTPS origin, JOUST_WEB_ACCOUNTS_ENABLED=true and strict full art.
Deploy only the web service at the tested commit. No changes to PostgreSQL
configuration or Discord source. Verify HTTPS account pages and actual
cross-interface linking with a test account before wider acceptance.
