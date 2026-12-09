# v2.9.8g2 — Horse Care, Injuries & Specialist Training

Schema 3 adds daily grooming records, drill attempts and idempotent treatment
receipts. Existing migrations unchanged. Bond is calculated from +3 grooming
per horse per UTC day and +2 per recorded training/competitive bout on that
horse, capped at 100. Original ranks and +1 obedience at 40 are retained.
No user time or RNG input. Original four drills use allocated knight and
bound horse stats plus d20, once per type per UTC day, cosmetic mastery only.

Original three treatment tiers and failure/support probabilities, paid even
on failure; recovery is never shortened below three hours. Treatment receipt
ID makes same-request retry idempotent. Relief offsets one penalty on the
next eligible competitive bout within 24 hours while the injury is active,
and all outstanding opportunities are consumed by the next completed
competitive match, not training or a declined challenge. Bond and support
snapshot recorded with the match; no legacy JSON reads in the hosted path.
All mutations use shared locks and reject active challenges.

Stable, infirmary and drill menus support these operations. Existing
competitive and training rewards unchanged. No public gateway activation.
The tests use isolated PostgreSQL schemas; actual Discord interaction and
artwork behavior await private QA. Older foundation images cannot start
against a newer migration ledger; deploy schema 3 only after CI succeeds.
