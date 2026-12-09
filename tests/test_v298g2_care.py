import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from db.migrate import migrate
from services.shared_combat import CombatStore
from services.shared_gameplay import GameplayError
from services.tactics import TacticPlan

STATS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HORSE=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class CareTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game=CombatStore(self.dsn,schema=self.schema)
        self.a,self.b=[self.game.resolve_discord(i).id for i in (101,102)]
        self.k,self.other=[self.game.create_knight(a,n,STATS) for a,n in ((self.a,"First"),(self.b,"Second"))]
        self.h,self.hb=[self.game.create_horse(a,n,"courser",HORSE) for a,n in ((self.a,"Swift"),(self.b,"Storm"))]
        self.game.bind_horse(self.a,self.h)
        self.game.bind_horse(self.b,self.hb)

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def wound(self):
        with self.game.transaction() as conn:
            conn.execute("UPDATE knight_progression SET gold=100 WHERE knight_id=%s",(self.k,))
            return conn.execute("""INSERT INTO injuries(knight_id,injury_key,inflicted_at,recovers_at,details)
                VALUES (%s,'jarred_wrist',now(),now()+interval '48 hours',%s) RETURNING id""",
                (self.k,Jsonb({"stat":"control","severity":"moderate"}))).fetchone()[0]

    def test_groom_once_and_match_bond(self):
        def groom(_):
            try:return self.game.groom(self.a,self.h)["score"]
            except GameplayError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual([x for x in pool.map(groom,range(2)) if x is not None],[3])
        with self.assertRaises(GameplayError):
            self.game.groom(self.b,self.h)
        self.game.train(self.a,"osric","royal_lists",TacticPlan())
        self.assertEqual(self.game.profile(self.a)["horses"][0]["bond"]["score"],5)
        with self.game.transaction() as conn:
            conn.execute("""INSERT INTO horse_grooming SELECT %s,((now() AT TIME ZONE 'UTC')::date-n),
                (((now() AT TIME ZONE 'UTC')::date-n)::timestamp AT TIME ZONE 'UTC')
                FROM generate_series(1,13) n""",(self.h,))
            fighter,side=self.game._fighter(conn,self.game._knight(conn,self.a))
            self.assertEqual(fighter.bond_bonus,1)
            self.assertEqual(side["bond_bonus"],1)

    def test_drills_daily_and_no_currency(self):
        with patch("services.shared_care.secrets.randbelow",return_value=19):
            outcome=self.game.run_drill(self.a,"accuracy")
        self.assertTrue(outcome["success"])
        with self.assertRaises(GameplayError):
            self.game.run_drill(self.a,"accuracy")
        p=self.game.profile(self.a)
        self.assertEqual((p["gold"],p["xp"],p["drills"]["mastery"]),(0,0,1))
        self.assertNotIn("accuracy",p["drills"]["available"])

    def test_treatment_retry_failure_and_ownership(self):
        wound=self.wound()
        token=uuid.uuid4()
        with patch("services.shared_care.secrets.randbelow",side_effect=[99,0]):
            result=self.game.treat(self.a,wound,"private_doctor",token)
        self.assertEqual(result["gold"],45)
        self.assertEqual(result["hours_reduced"],30)
        self.assertTrue(result["support_ready"])
        self.assertEqual(self.game.treat(self.a,wound,"private_doctor",token),result)
        with self.assertRaises(GameplayError):
            self.game.treat(self.b,wound,"faith_healer",uuid.uuid4())
        with patch("services.shared_care.secrets.randbelow",return_value=0):
            failed=self.game.treat(self.a,wound,"faith_healer",uuid.uuid4())
        self.assertFalse(failed["success"])
        self.assertEqual(failed["gold"],33)
        self.assertEqual(failed["hours_reduced"],0)

    def test_support_only_next_competitive_bout(self):
        wound=self.wound()
        with patch("services.shared_care.secrets.randbelow",side_effect=[99,0]):
            self.game.treat(self.a,wound,"faith_healer",uuid.uuid4())
        self.game.train(self.a,"osric","royal_lists",TacticPlan())
        self.assertTrue(self.game.profile(self.a)["support_ready"])
        cid=self.game.create_challenge(self.a,self.b,"royal_lists")
        self.game.lock_tactics(self.a,cid,TacticPlan())
        self.game.lock_tactics(self.b,cid,TacticPlan())
        result=self.game.accept(self.b,cid)
        self.assertIsNotNone(result["a"]["support_token"])
        self.assertFalse(self.game.profile(self.a)["support_ready"])
        self.assertEqual(self.game.accept(self.b,cid),result)
