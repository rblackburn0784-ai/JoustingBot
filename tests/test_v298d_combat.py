import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import psycopg
from psycopg import sql

from db.migrate import migrate
from services.shared_combat import CombatStore
from services.shared_gameplay import GameplayError
from services.tactics import TacticPlan

STATS = dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HORSE = dict(speed=5,stamina=5,power=5,obedience=5,courage=4)


@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"), "isolated PostgreSQL required")
class CombatIntegration(unittest.TestCase):
    def setUp(self):
        self.dsn = os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema = "test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game = CombatStore(self.dsn,schema=self.schema)
        self.a,self.b,self.c = [self.game.resolve_discord(i).id for i in (101,102,103)]
        for i,actor in enumerate((self.a,self.b,self.c)):
            self.game.create_knight(actor,f"Knight {i}",STATS)
            horse = self.game.create_horse(actor,f"Horse {i}","courser",HORSE)
            self.game.bind_horse(actor,horse)

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def challenge(self):
        cid = self.game.create_challenge(self.a,self.b,"royal_lists")
        self.game.lock_tactics(self.a,cid,TacticPlan(style="cautious"))
        self.game.lock_tactics(self.b,cid,TacticPlan())
        return cid

    def test_private_tactics_and_exactly_once(self):
        cid = self.challenge()
        view = self.game.challenge_view(self.b,cid)
        self.assertEqual(view["your_plan"],TacticPlan().as_dict())
        self.assertNotIn("plans",view)
        self.assertTrue(view["locked_a"])
        for op in (lambda:self.game.challenge_view(self.c,cid),
                   lambda:self.game.accept(self.a,cid),
                   lambda:self.game.lock_tactics(self.a,cid,TacticPlan()),
                   lambda:self.game.create_challenge(self.c,self.b,"royal_lists")):
            with self.assertRaises(GameplayError):
                op()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _:self.game.accept(self.b,cid),range(2)))
        self.assertEqual(results[0],results[1])
        journal = results[0]
        self.assertEqual(self.game.replay(self.a,journal["id"]),journal)
        with self.assertRaises(GameplayError):
            self.game.replay(self.c,journal["id"])
        own,other = journal["a"]["score"],journal["b"]["score"]
        self.assertEqual(self.game.profile(self.a)["gold"],12+(8 if own>other else 4 if own==other else 0))
        self.assertEqual(self.game.profile(self.b)["gold"],12+(8 if other>own else 4 if other==own else 0))
        with self.game.transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM matches").fetchone()[0],1)
            self.assertEqual(conn.execute("SELECT count(*) FROM match_rewards").fetchone()[0],2)
            self.assertEqual(conn.execute("SELECT count(*) FROM injuries").fetchone()[0],len(journal["injuries"]))

    def test_decline_expiry_and_cooldown(self):
        cid = self.game.create_challenge(self.a,self.b,"royal_lists")
        with self.assertRaises(GameplayError):
            self.game.accept(self.b,cid)
        self.game.decline(self.b,cid)
        with self.assertRaises(GameplayError):
            self.game.create_challenge(self.a,self.b,"royal_lists")
        with self.game.transaction() as conn:
            conn.execute("UPDATE cooldowns SET available_at=now()-interval '1 second'")
        cid = self.challenge()
        with self.game.transaction() as conn:
            conn.execute("UPDATE challenges SET created_at=now()-interval '2 days',expires_at=now()-interval '1 day' WHERE id=%s",(cid,))
        with self.assertRaises(GameplayError):
            self.game.accept(self.b,cid)
        self.assertEqual(self.game.challenge_view(self.a,cid)["status"],"expired")
        self.assertEqual(self.game.profile(self.a)["gold"],0)

    def test_training_cap_and_persistence(self):
        first = self.game.train(self.a,"osric","royal_lists",TacticPlan())
        with self.assertRaises(GameplayError):
            self.game.train(self.a,"osric","royal_lists",TacticPlan())
        for _ in range(10):
            with self.game.transaction() as conn:
                conn.execute("UPDATE cooldowns SET available_at=now()-interval '1 second'")
            self.game.train(self.a,"osric","royal_lists",TacticPlan())
        profile = self.game.profile(self.a)
        self.assertEqual(profile["gold"],0)
        self.assertEqual(profile["xp"],30)
        self.assertEqual(self.game.replay(self.a,first["id"]),first)

    def test_failed_combat_rolls_back(self):
        cid = self.challenge()
        with patch("services.shared_combat.make_events",side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.game.accept(self.b,cid)
        self.assertEqual(self.game.challenge_view(self.a,cid)["status"],"pending")
        self.assertEqual(self.game.profile(self.a)["gold"],0)
        self.game.accept(self.b,cid)
