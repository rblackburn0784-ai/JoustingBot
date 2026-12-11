# v2.9.9h — Tournament Hall & Noble Houses

Illustrated authenticated tournament hall, shared existing 4/8 rider knockout
and round robin, random or ranked knockout seeding, optional check-in and UTC
scheduled start (60 days maximum), qualified circuit finals. Registration
consents to marshal-run bouts using saved preferred tactics. Only admins can
create, start, run the next stored pairing or cancel before a completed bout.
One active event. No browser-supplied seed, winner, opponent IDs for a bout,
or gold. Same existing realm/account lock order, server-picked participants
and idempotent bout transactions. Operator need not have a knight. Admin
scope only applies inside the event pair helper. Ordinary player sessions
cannot use it to impersonate other accounts. Brackets show persisted scores
from joined match records, marshal tiebreak and participant-only replay links.
Nonparticipants see score/bracket summaries only. Full graphical replay
remains private to participants. No live spectators or automatic scheduling.

Houses use original 12 house/50 member caps, one membership per knight,
24-hour transfer cooldown, captain succession and empty-house archival.
House standards are decorative CSS, not new custom artwork. Existing
tournament scene and trophy cabinet art are reused. Grand Circuit displays
verified 42-day season standings and champion history, not new reward
mechanics. Completed events accessible by ID from verified champions list.
No new schema or destructive operations. Existing limitation: suspended
entrant may block a running tournament; adjudication is deferred to royal
administration. Private QA rate limits remain single instance. All game
changes share PostgreSQL with the pinned Discord service. No deployment
until checks pass; browser fixture tests are not live manual acceptance.
