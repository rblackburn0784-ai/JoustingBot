# Discord OAuth login

Use the existing Jousting Bot Discord application, not Operation Snowfall's.
In Discord Developer Portal > OAuth2 > Redirects, add:

https://jousting-web-production.up.railway.app/auth/discord/callback

On the jousting-web Railway service set:
- JOUST_DISCORD_OAUTH_CLIENT_ID: the existing bot's Application ID.
- JOUST_DISCORD_OAUTH_CLIENT_SECRET: the OAuth2 client secret (not the bot token).
- JOUST_DISCORD_OAUTH_REDIRECT_URI: the exact callback above.

Keep secrets in Railway only. Existing invitation-only accounts and player
logins stay available. The button is shown when configuration is complete.
The OAuth code grant uses identify only, five-minute one-use state,
a browser-bound secure Lax cookie, and S256 PKCE. The verified /users/@me
Discord ID selects an existing active account; unknown users cannot register
through OAuth, and no accounts or roles are created or changed. Existing
administrator role opens Council, configured owner cannot sign in as a
non-admin. Session cookie remains Strict and lasts seven days. A same-origin
success page lets the user continue to Council or Hall after the callback.
No Discord access or refresh tokens are persisted. No new bot or database.
Tests use simulated provider responses. Actual Discord consent and callback
require the app configuration and a real login.
