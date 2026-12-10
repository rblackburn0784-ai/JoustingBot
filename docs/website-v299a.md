# v2.9.9a — The Royal Gates

Website-only role: JOUST_ROLE=website-gates. No schema migration; keep the
working Discord service on its existing pinned revision. Requires canonical
HTTPS JOUST_WEB_ORIGIN and existing DATABASE_URL, strict pinned R2 art.
JOUST_WEB_ACCOUNTS_ENABLED=true explicitly enables invitation-only private QA.
Default false. Public gameplay remains locked. Use one replica; current
rate limiter is bounded in-memory (global and normalized identity), not a
distributed production rate limiter. No anonymous public account creation.

Issue an invitation privately with the existing Discord /lists admin.
Compose https://YOUR-HOST/register#TOKEN (fragment only); never use a query
string. The page reads and clears the fragment locally, or users paste the
token manually. Reset seals use /reset#TOKEN. Seven-day invitations and
30-minute approved reset seals are single-use. No email. Existing Discord
accounts must NOT register a separate account to link their knight; the
linking adapter arrives in 2.9.9b. Account recovery replies do not reveal
whether an ID exists. Administrator recovery requires operator review.

Sessions expire in seven days, are stored as digests, and use host-only
Secure HttpOnly SameSite=Strict cookies. Logout, suspension and successful
password reset revoke sessions. Exact Origin, CSRF cookie/field comparison,
strict body parsing, bounded requests and concurrency. No user-provided
redirects, arbitrary file serving, token query URLs or gameplay mutations.
Do not enable account routes on plain HTTP or public launch without
production backup and further security review.

Visual identity: original R2 illustrations, stone/wood tones, double gold
borders, heraldic shields, wax seals, parchment register forms, iron menu
plaques, readable serif headings, reduced-motion and responsive layouts.
No new artwork files required. Actual player hall pages are placeholders
until character/gameplay adapters arrive.

CI tests use disposable PostgreSQL and synthetic HTTP requests, with the
canonical HTTPS Host/Origin; Railway TLS/browser acceptance still required.
