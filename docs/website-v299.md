# v2.9.9 — The Grand Lists website foundations

The new web role is JOUST_ROLE=website-preview on the existing jousting-web
service only. Keep the Discord service pinned to the current working release.
No additional database migration. The existing schema 6 and artwork loader
are reused. The foundation role remains health-only.

The website is a responsive, server-rendered, illustrated realm guide with
a landing page and Knight, Stables, Armoury, Arenas, Training, Tournament and
Honours pages. Six arena and five horse coat galleries use original artwork.
Public backgrounds are converted to WebP at startup, only from a curated
allowlist. No arbitrary static file access, private player records, client
JavaScript, account forms, cookies or gameplay actions. Login, registration
and recovery pages return an explanatory locked 503. /healthz is ready for
the preview, /readyz remains 503 for game readiness. All modifying HTTP
methods are rejected. CSP, same-origin assets and no-referrer policy are
applied; noindex is not an access-control mechanism.

Deploy only after CI; do not provision a public domain without an explicit
decision. A domain exposes the realm guide, not the game. Actual login,
single-use invitation redemption, password recovery, session management,
CSRF and throttling belong to v2.9.9a. Optional Discord linking and one
shared knight are next. Real user data, combat, purchases and administrator
actions must use authenticated server-side shared services, not demo state.
No change to disposable QA status or backup policy. Do not launch public
gameplay until backup, security and live acceptance requirements are met.
