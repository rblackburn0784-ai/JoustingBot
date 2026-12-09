# v2.9.8a — PostgreSQL & Persistent Database

A new independent Railway PostgreSQL service and a versioned schema for the
shared Grand Lists realm. Legacy JSON is not imported or deleted.

- Accounts use generated internal numeric IDs, unique case-normalized player
  IDs and unique Discord IDs; no email column. One knight per account.
- Invite, reset, link and session tables store token digests, not raw secrets.
  These tables are not registration or authorization services. Transactional
  redemption, permission checks and rate limits must be implemented before
  registration opens. An invitation claim must lock the row, check expiry
  and revocation, create the account, and consume the invite in one transaction.
- Initial gameplay tables store ownership, progression, gear, injuries,
  cooldowns, challenges, matches, reward deduplication, tournaments, Houses and
  achievements. Detailed gameplay rules and JSON payload contracts remain in
  existing services and will be ported in subsequent releases. No dual writes.
- Migration 0001 is immutable and checksummed. A PostgreSQL advisory lock
  serializes startup migrations; changes and ledger commit together. Unknown
  or changed migration versions fail startup. No automatic destructive repair.
- Production hosting requires DATABASE_URL and initializes the schema before
  opening its health listener. Use a private Railway service reference
  ${{Postgres.DATABASE_URL}}. Never print credentials. The existing local
  bot remains JSON-only and the hosted Discord service must remain offline.
- Health 200 means startup completed; readiness 503 deliberately blocks
  gameplay. Health is not a continuous database probe in this release.
- Run python -m db.migrate to initialize explicitly. Integration tests require
  JOUST_TEST_DATABASE_URL for an isolated disposable test database, and create
  and remove uniquely named test schemas. Never point tests at production.
- Before cutover, implement runtime transaction services, backup/restore
  testing, durable cooldowns, authenticated identity mapping, role checks,
  and replay/economy consistency tests. Do not enable gameplay yet.
