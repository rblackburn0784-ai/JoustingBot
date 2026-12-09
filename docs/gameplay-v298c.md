# v2.9.8c — Shared Gameplay Services (character and stable foundation)

Platform-neutral rules for the existing knight and horse allocation pools,
equipment catalogue, unlock prices and thresholds. Legacy Discord validators
now use the shared rules; numeric attributes must be integers. The legacy bot
still uses its own JSON persistence. No dual writes.

GameplayStore uses the active internal account ID from an authenticated
adapter, never a client-submitted ID. It creates a knight, initializes
progression and loadout atomically, creates and binds owned horses, sets
cosmetic coats, equips owned or freely available gear, reads the profile,
injuries and balance, and saves preferred tactics. Horse gear belongs to the
individual horse. Existing free horse creation is preserved, but hosted
horse ownership requires a knight first. No invented horse prices or rewards.

Purchase thresholds reuse existing progression functions with a supplied
PostgreSQL history, not local files. Only resolved competitive challenges with
relational participants count in the initial history adapter. The future
combat writer must store server-generated result a/b and passes, maintain
participant/seat linkage, and update wallet/reward ledger exactly once in the
same transaction. No player-facing reward credit function is exposed.
Tournament scoring parity, combat, training, injuries/treatment, horse care,
daily goals, respec, presets, Houses and achievements still require porting.

Mutations lock active account then knight and reject relevant changes during
pending unexpired or accepted challenges. Future writers must honor the same
lock order (multi-account operations sorted by ID). No schema change.
The health-only Railway process remains closed. No live game adapters or
password recovery/login endpoints yet. Integration tests run against a
disposable PostgreSQL instance with isolated schemas.
