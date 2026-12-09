import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from db.migrate import migrate
from services.character_rules import validate_stats, validate_horse_stats
from services.shared_gameplay import GameplayStore, GameplayError
from services.identity import IdentityError
from services.tactics import TacticPlan

STATS = dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HORSE = dict(speed=5,stamina=5,power=5,obedience=5,courage=4)


class RulesTests(unittest.TestCase):
    def test_strict_stats(self):
        validate_stats(STATS)
        validate_horse_stats(HORSE)
        for bad in ({**STATS,"strength":4.0},{**STATS,"strength":True}, {**STATS,"extra":1},{**STATS,"strength":8}):
            with self.assertRaises(ValueError):
                validate_stats(bad)


@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"), "isolated PostgreSQL required")
class SharedGameplayTests(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema = "test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game = GameplayStore(self.dsn,schema=self.schema)
        self.a = self.game.resolve_discord(101).id
        self.b = self.game.resolve_discord(102).id

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def test_create_parallel_and_linked_profile(self):
        def create(_):
            try:
                return self.game.create_knight(self.a,"Sir Test",STATS)
            except (GameplayError,IdentityError):
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = [x for x in pool.map(create,range(2)) if x]
        self.assertEqual(len(ids),1)
        token = self.game.issue_link(self.a)
        linked = self.game.attach_web(token,"sir_test","a long safe test passphrase")
        self.assertEqual(self.game.profile(linked.id)["id"],ids[0])
        self.assertEqual(self.game.profile(self.a)["gold"],0)

    def test_horse_ownership_and_slots(self):
        self.game.create_knight(self.a,"First",STATS)
        self.game.create_knight(self.b,"Second",STATS)
        one = self.game.create_horse(self.a,"Swift","courser",HORSE)
        two = self.game.create_horse(self.a,"Storm","destrier",HORSE)
        self.game.bind_horse(self.a,one)
        self.game.set_coat(self.a,one,"grey")
        self.game.equip(self.a,"barding","barding_leather",horse=one)
        self.game.bind_horse(self.a,two)
        self.game.equip(self.a,"lance","lance_heavy")
        self.game.set_tactics(self.a,TacticPlan())
        profile = self.game.profile(self.a)
        self.assertEqual(profile["horse_id"],two)
        self.assertEqual(profile["horses"][0]["details"]["gear"]["barding"],"barding_leather")
        self.assertEqual(profile["horses"][1]["details"]["gear"]["barding"],"barding_none")
        self.assertEqual(profile["equipment"]["lance"],"lance_heavy")
        for action in (lambda:self.game.bind_horse(self.b,one),lambda:self.game.set_coat(self.b,one,"bay"),
            lambda:self.game.equip(self.b,"barding","barding_leather",horse=one),
            lambda:self.game.equip(self.a,"shield","lance_heavy"),
            lambda:self.game.equip(self.a,"lance","lance_oakbreaker")):
            with self.assertRaises(GameplayError):
                action()

    def test_purchase_requires_real_journal_and_is_atomic(self):
        a = self.game.create_knight(self.a,"First",STATS)
        b = self.game.create_knight(self.b,"Second",STATS)
        realm = self.game.realm_id()
        with self.assertRaises(GameplayError):
            self.game.buy_equipment(self.a,"lance_oakbreaker")
        # Server-generated fixture only: five resolved competitive victories.
        with self.game.transaction() as conn:
            for _ in range(5):
                c,m = uuid.uuid4(),uuid.uuid4()
                conn.execute("""INSERT INTO challenges(id,realm_id,challenger_id,opponent_id,status,expires_at)
                    VALUES (%s,%s,%s,%s,'resolved',now()+interval '1 day')""",(c,realm,a,b))
                conn.execute("""INSERT INTO matches(id,realm_id,challenge_id,mode,seed,arena_key,engine_version,result)
                    VALUES (%s,%s,%s,'competitive',1,'royal_lists','test',%s)""",
                    (m,realm,c,Jsonb({"a":{"score":3},"b":{"score":0},"passes":[]})))
                conn.execute("INSERT INTO match_participants VALUES (%s,%s,%s,'a'),(%s,%s,%s,'b')",(m,realm,a,m,realm,b))
            conn.execute("UPDATE knight_progression SET gold=150 WHERE knight_id=%s",(a,))
        def buy(_):
            try:
                return self.game.buy_equipment(self.a,"lance_oakbreaker")
            except (GameplayError,IdentityError):
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual([x for x in pool.map(buy,range(2)) if x is not None],[40])
        self.game.equip(self.a,"lance","lance_oakbreaker")
        profile = self.game.profile(self.a)
        self.assertEqual(profile["gold"],40)
        self.assertEqual(profile["unlocks"],["lance_oakbreaker"])

    def test_active_challenge_and_suspension(self):
        a = self.game.create_knight(self.a,"First",STATS)
        b = self.game.create_knight(self.b,"Second",STATS)
        realm = self.game.realm_id()
        with self.game.transaction() as conn:
            conn.execute("""INSERT INTO challenges(id,realm_id,challenger_id,opponent_id,status,expires_at)
                VALUES (%s,%s,%s,%s,'pending',now()+interval '1 day')""",(uuid.uuid4(),realm,a,b))
        with self.assertRaises(GameplayError):
            self.game.equip(self.a,"lance","lance_heavy")
        with self.game.transaction() as conn:
            conn.execute("UPDATE accounts SET status='suspended' WHERE id=%s",(self.a,))
        with self.assertRaises(IdentityError):
            self.game.profile(self.a)
