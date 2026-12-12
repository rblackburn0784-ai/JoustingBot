# v2.9.9l1 — Permanent Owner Access

Configure JOUST_OWNER_DISCORD_ID on the website only. This allowlist does not
grant or alter any administrator role. The account must already be active,
Discord-linked and an administrator. Startup reports whether that is true
without logging the ID. No account is created at startup.

Visit /admin-password. Use the configured Discord ID and existing private
website passphrase if the owner has website credentials. Otherwise use
/admin-setup once with a valid private Discord administrator seal and a new
passphrase, entered directly on the website. The existing Discord-only
account receives a random internal registry alias and PBKDF2 password hash
because the original schema requires them together. No new account, player
character, gold or role is created. No need to remember or enter that alias.
Setup cannot replace an existing password; enrollment consumes the seal
and revokes old outstanding link tokens and sessions in one transaction.
Subsequent logins use only Discord ID plus passphrase, no repeated seals.
Seven-day revocable secure cookies, CSRF and bounded shared owner throttle.
Forgotten credentials still require verified recovery; the dedicated Discord
admin_web command on the newer gateway can provide seal-based access.
The old pinned gateway cannot issue link_web once both identities exist.

Direct login fails closed if the configured owner does not match the
existing administrator. Do not promote or overwrite a different owner.
No production data migration, no public registration, no Discord deploy.
