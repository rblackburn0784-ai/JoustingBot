# v2.9.8g3 — Tournaments and Noble Houses

Schema 4 preserves previous migrations. One active event per realm.
Administrator role checked in service, not a client flag. 4/8-player
knockout and round robin, ranked/random seeding, check-in, withdrawal,
scheduled start and qualified finals service support. Ordinary creation,
check-in, start, cancellation confirmation and next bout in QA menu;
advanced schedule and championship creation UI remain outstanding.
Registration consents to admin-run bouts using saved preferred tactics.
Seeds stay private until match completion. Pairing UUID is a durable
idempotency key. Journal, rewards, injury/support, bracket advancement
commit together. Tournament bouts count as competitive for normal gold,
unlocks and bond, not training XP. Draw gold remains unchanged and
deterministic marshal decision advances one rider. No cancellation after a bout.

House founding/join/leave/captain transfer, limits 12/50, 24h transfer wait,
same-House return exception, archived names for historic standings.
Affiliation captured when match completes. Circuit standings reuse verified
legacy scoring from explicit SQL snapshots; 42-day seasons, 2 participation
+ 5 win, 10 champion + 3 knockout runner-up. House points 1 participation
+ 3 win + 1 rival House win; intra-House excluded. No spendable Circuit rewards.
Menus include brackets, champion history, rider and House standings.
Full trophy/title equipping, chronicle, House missions and arena champions
UI remain future work. Admin bootstrap not yet enabled; private gateway offline.
