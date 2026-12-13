# Discord callback compatibility and diagnostics

Retains PKCE, browser-bound one-use state, HTTPS cookies, existing-account-only
access and server-side administrator role checks. Uses Discord's documented
HTTP Basic client authentication at the token endpoint. Accepts normal bearer
token syntax and ignores non-authoritative callback metadata; callback identity
always comes from /users/@me. Start links ignore tracking parameters, which
cannot control any redirect target. Failure pages and runtime logs now provide
fixed reason codes distinguishing missing cookies, expired or mismatched state,
provider rejection, temporary provider failure, invalid identity and denied
account access. Never logs or returns OAuth codes, state, client secrets,
access tokens, provider error payloads or actual Discord identities.
The original live 403 did not record a failure category, so its exact cause
cannot be established retrospectively. Live OAuth consent remains required.
