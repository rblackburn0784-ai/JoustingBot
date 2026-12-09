import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg import sql
from db.migrate import migrate
from services.account_security import token_digest
from services.identity import IdentityStore, IdentityError, canonical_discord_id

PASSWORD = "correct horse jousting password"


class IdentityValidation(unittest.TestCase):
    def test_discord_snowflake_validation(self):
        self.assertEqual(canonical_discord_id(2**64-1), str(2**64-1))
        for invalid in (True, 0, -1, 2**64, "01", "123\n", "１２３", None, 1.2):
            with self.subTest(invalid=invalid), self.assertRaises(IdentityError):
                canonical_discord_id(invalid)


@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"), "isolated PostgreSQL required")
class IdentityIntegration(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema = "test_" + uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn, schema=self.schema)
        self.store = IdentityStore(self.dsn, schema=self.schema)
        self.admin = self.store.resolve_discord(100)
        with self.store.transaction() as conn:
            conn.execute("UPDATE accounts SET role='admin' WHERE id=%s", (self.admin.id,))

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def invite(self, reference="player"):
        return self.store.issue_invite(self.admin.id, reference)

    def test_parallel_discord_resolution(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            accounts = list(pool.map(lambda _: self.store.resolve_discord(200), range(8)))
        self.assertEqual(len({a.id for a in accounts}), 1)
        self.assertIsNone(self.store.knight_id(accounts[0].id))
        self.assertGreater(self.store.realm_id(), 0)

    def test_admin_only_and_recipient_reservation(self):
        player = self.store.resolve_discord(200)
        with self.assertRaises(IdentityError):
            self.store.issue_invite(player.id,"other")
        token = self.invite("Player")
        with self.assertRaises(IdentityError):
            self.invite(" player ")
        self.store.revoke_invite(self.admin.id,token_digest(token,"invite"))
        with self.assertRaises(IdentityError):
            self.store.redeem_invite(token,"rider",PASSWORD)
        token = self.invite("player")
        account = self.store.redeem_invite(token,"RIDER",PASSWORD)
        self.assertEqual(account.player_id,"rider")
        with self.assertRaises(IdentityError):
            self.invite("PLAYER")
        self.assertFalse(hasattr(account,"password_hash"))

    def test_parallel_invite_claim_and_duplicate_login_rollback(self):
        token = self.invite()
        def claim(n):
            try:
                return self.store.redeem_invite(token,f"rider_{n}",PASSWORD)
            except IdentityError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [x for x in pool.map(claim,range(2)) if x]
        self.assertEqual(len(winners),1)
        another = self.invite("second")
        with self.assertRaises(IdentityError):
            self.store.redeem_invite(another,winners[0].player_id,PASSWORD)
        self.assertEqual(self.store.redeem_invite(another,"different",PASSWORD).player_id,"different")

    def test_link_discord_and_existing_account_conflict(self):
        account = self.store.redeem_invite(self.invite(),"rider",PASSWORD)
        token = self.store.issue_link(account.id)
        existing = self.store.resolve_discord(200)
        with self.assertRaises(IdentityError):
            self.store.attach_discord(token,200)
        with self.assertRaises(IdentityError):
            self.store.attach_web(token,"unused",PASSWORD)
        linked = self.store.attach_discord(token,201)
        self.assertEqual(linked.id,account.id)
        self.assertEqual(self.store.resolve_discord(201).id,account.id)
        self.assertEqual(self.store.resolve_discord(200).id,existing.id)
        with self.assertRaises(IdentityError):
            self.store.attach_discord(token,202)
        with self.assertRaises(IdentityError):
            self.store.issue_link(account.id)

    def test_link_web_and_preserve_knight(self):
        account = self.store.resolve_discord(200)
        with self.store.transaction() as conn:
            knight = conn.execute("INSERT INTO knights(account_id,realm_id,name,attributes) VALUES (%s,%s,'Test','{}') RETURNING id",(account.id,self.store.realm_id())).fetchone()[0]
        token = self.store.issue_link(account.id)
        linked = self.store.attach_web(token,"Rider",PASSWORD)
        self.assertEqual(linked.id,account.id)
        self.assertEqual(self.store.knight_id(linked.id),knight)
        with self.assertRaises(IdentityError):
            self.store.attach_web(token,"second",PASSWORD)

    def test_expiry_and_suspension(self):
        token = self.invite()
        account = self.store.resolve_discord(200)
        link = self.store.issue_link(account.id)
        with self.store.transaction() as conn:
            conn.execute("UPDATE invitations SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day'")
            conn.execute("UPDATE link_tokens SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day'")
        with self.assertRaises(IdentityError):
            self.store.redeem_invite(token,"expired",PASSWORD)
        with self.assertRaises(IdentityError):
            self.store.attach_web(link,"expired",PASSWORD)
        with self.store.transaction() as conn:
            conn.execute("UPDATE accounts SET status='suspended' WHERE id=%s",(account.id,))
        with self.assertRaises(IdentityError):
            self.store.resolve_discord(200)
        with self.assertRaises(IdentityError):
            self.store.issue_link(account.id)
        with self.store.transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounts WHERE player_id='expired'").fetchone()[0],0)
