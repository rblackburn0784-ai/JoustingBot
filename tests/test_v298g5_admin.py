import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
import psycopg
from psycopg import sql
from db.migrate import migrate
from services.royal_admin import RoyalStore
from services.identity import IdentityError
from services.account_security import verify_password
from services.shared_gameplay import GameplayError

KS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class AdminTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game=RoyalStore(self.dsn,schema=self.schema)
        self.admin=self.game.bootstrap_admin(101)
        self.player=self.game.redeem_invite(self.game.issue_invite(self.admin,"Tester"),"tester","original strong password").id

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def test_bootstrap_and_permission(self):
        self.assertEqual(self.game.bootstrap_admin(101),self.admin)
        with self.assertRaises(IdentityError):self.game.bootstrap_admin(102)
        with self.assertRaises(IdentityError):self.game.admin_overview(self.player)
        with self.assertRaises(IdentityError):self.game.set_suspended(self.admin,self.admin,True)
        self.assertEqual(self.game.inspect_player(self.admin,self.player)["player_id"],"tester")
        self.assertNotIn("password_hash",self.game.inspect_player(self.admin,self.player))

    def test_invite_revoke_and_no_digest(self):
        raw=self.game.issue_invite(self.admin,"Other")
        row=next(v for v in self.game.admin_invites(self.admin) if v["recipient"]=="Other")
        self.assertNotIn("digest",row)
        self.game.revoke_invite_ref(self.admin,row["ref"])
        with self.assertRaises(IdentityError):self.game.redeem_invite(raw,"other","another strong password")

    def test_reset_approval_and_single_use(self):
        request=self.game.request_reset(self.player)
        self.assertEqual(request,self.game.request_reset(self.player))
        with self.assertRaises(IdentityError):self.game.decide_reset(self.admin,request,True)
        with self.assertRaises(IdentityError):self.game.decide_reset(self.player,request,True,identity_verified=True)
        token=self.game.decide_reset(self.admin,request,True,identity_verified=True)
        with self.game.transaction() as conn:
            conn.execute("INSERT INTO sessions(digest,account_id,expires_at) VALUES (%s,%s,now()+interval '1 day')",("a"*64,self.player))
        def attempt(_):
            try:self.game.redeem_reset(token,"replacement secure password");return True
            except IdentityError:return False
        with ThreadPoolExecutor(max_workers=2) as pool:self.assertEqual(sorted(pool.map(attempt,range(2))),[False,True])
        with self.game.transaction() as conn:
            hashed=conn.execute("SELECT password_hash FROM accounts WHERE id=%s",(self.player,)).fetchone()[0]
            self.assertTrue(verify_password("replacement secure password",hashed))
            self.assertIsNotNone(conn.execute("SELECT revoked_at FROM sessions WHERE account_id=%s",(self.player,)).fetchone()[0])
        self.assertNotIn(token,str(self.game.audit_recent(self.admin)))

    def test_suspend_and_respec(self):
        kid=self.game.create_knight(self.player,"Tester",KS)
        new={**KS,"strength":3,"agility":4}
        self.game.respec(self.player,new)
        with self.assertRaises(GameplayError):self.game.respec(self.player,KS)
        self.game.set_suspended(self.admin,self.player,True)
        with self.assertRaises(IdentityError):self.game.profile(self.player)
        self.game.set_suspended(self.admin,self.player,False)
        self.assertEqual(self.game.profile(self.player)["id"],kid)
        self.assertEqual(self.game.profile(self.player)["stats"],new)
        self.assertEqual(self.game.standard(self.player,"none")["selected"],"none")
        with self.assertRaises(GameplayError):self.game.standard(self.player,"royal")
