"""Real PostgreSQL tests; never point these at a production database."""
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg import sql
from db.migrate import migrate, migration_files, MigrationError


class MigrationManifestTests(unittest.TestCase):
    def test_manifest(self):
        files = migration_files()
        self.assertEqual([row[0] for row in files], [1, 2, 3, 4, 5, 6])
        self.assertEqual(len(files[0][1]), 64)


@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"), "isolated PostgreSQL required")
class PostgresTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema = "test_" + uuid.uuid4().hex
        self.addCleanup(self.drop_schema)
        self.assertEqual(migrate(self.dsn, schema=self.schema), 6)

    def drop_schema(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def connect(self):
        conn = psycopg.connect(self.dsn)
        conn.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))
        return conn

    def test_idempotent_concurrent_and_empty(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(lambda _: migrate(self.dsn, schema=self.schema), range(2))), [6,6])
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounts").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM knights").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 6)

    def test_one_knight_and_unique_logins(self):
        with self.connect() as conn:
            uid = conn.execute("INSERT INTO accounts(player_id,password_hash) VALUES ('test_rider','hash') RETURNING id").fetchone()[0]
            realm = conn.execute("SELECT id FROM realms").fetchone()[0]
            conn.execute("INSERT INTO knights(account_id,realm_id,name,attributes) VALUES (%s,%s,'Test','{}')", (uid,realm))
        for query, params in [
            ("INSERT INTO knights(account_id,realm_id,name,attributes) VALUES (%s,%s,'Again','{}')", (uid,realm)),
            ("INSERT INTO accounts(player_id,password_hash) VALUES ('test_rider','hash')", ()),
            ("INSERT INTO accounts(player_id,password_hash) VALUES ('TEST_RIDER','hash')", ()),
            ("INSERT INTO accounts DEFAULT VALUES", ()),
        ]:
            with self.assertRaises(psycopg.IntegrityError):
                with self.connect() as conn:
                    conn.execute(query, params)
        with self.connect() as conn:
            conn.execute("INSERT INTO accounts(discord_id) VALUES ('12345')")
        with self.assertRaises(psycopg.IntegrityError):
            with self.connect() as conn:
                conn.execute("INSERT INTO accounts(discord_id) VALUES ('12345')")

    def test_checksum_mismatch_fails_closed(self):
        with self.connect() as conn:
            conn.execute("UPDATE schema_migrations SET checksum='bad'")
        with self.assertRaises(MigrationError):
            migrate(self.dsn, schema=self.schema)

    def test_invite_claim_atomic_contract(self):
        # Demonstrate the conditional claim pattern, not a production registration API.
        digest = "a"*64
        with self.connect() as conn:
            admin = conn.execute("INSERT INTO accounts(discord_id,role) VALUES ('12345','admin') RETURNING id").fetchone()[0]
            conn.execute("INSERT INTO invitations(digest,issued_by,recipient_reference,expires_at) VALUES (%s,%s,'test',now()+interval '1 day')", (digest,admin))
        def claim(n):
            with self.connect() as conn:
                row = conn.execute("SELECT digest FROM invitations WHERE digest=%s AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>now() FOR UPDATE", (digest,)).fetchone()
                if not row:
                    return False
                account = conn.execute("INSERT INTO accounts(player_id,password_hash) VALUES (%s,'hash') RETURNING id", (f"rider_{n}",)).fetchone()[0]
                conn.execute("UPDATE invitations SET consumed_at=now(),consumed_by=%s WHERE digest=%s", (account,digest))
                return True
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(claim, range(2))), [False,True])
        with self.connect() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounts WHERE role='player'").fetchone()[0], 1)
