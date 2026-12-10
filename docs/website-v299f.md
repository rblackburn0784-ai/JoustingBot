# v2.9.9f — The Training Yard

Private QA website combat uses the existing shared engine, original 12
NPCs, six arenas, six tactical categories, 120-second training cooldown,
3 XP per bout and 30 XP per UTC day. No competitive credit or gold in
training. Competitive challenges retain 30-second issue cooldown and
240-second expiry. Both lock private tactics and only challenged rider
can accept. Shared challenges are discoverable via each interface;
refresh manually, no push notifications yet. First 100 mounted active
realm opponents, latest 30 challenges/matches shown. No public player IDs
or Discord identifiers displayed. Match journal replay is participant-only.
Server-generated RNG, atomic rewards and injuries. Training and challenge
creation web request UUIDs are recorded in existing JSONB and retries
return existing results without rerolling. Medical receipts use the
existing idempotency service. Daily drills retain original cosmetic
mastery rules. Treatment costs/failure probabilities are unchanged.

Session guard allows the second participant only within the trusted
pair-locking helper; actor comes from the session, remains revalidated
under the actor account lock. No schema migration or data reset. Single
instance QA throttling remains in-memory. Actual animation, individual
NPC portraits and automatic refresh/live countdowns are deferred; arena
images and original textual commentary are used now. No new assets
required. Browser fixture and PostgreSQL integration tests are separate.
Keep Discord pinned; verify before deploying web. No public launch.
