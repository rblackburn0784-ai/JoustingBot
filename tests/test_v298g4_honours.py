import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
import psycopg
from psycopg import sql
from db.migrate import migrate
from services.shared_honours import HonoursStore
from services.shared_gameplay import GameplayError
from services.competition import TITLE_RULES
from services.banner_art import BANNER_FILES
from services.tactics import TacticPlan
from services.hosted_playback import prepare

KS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HS=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)

class CatalogueTests(unittest.TestCase):
    def test_all_30_original_banners(self):
        self.assertEqual(len(TITLE_RULES),30)
        self.assertEqual(set(TITLE_RULES),set(BANNER_FILES))

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class HonoursTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game=HonoursStore(self.dsn,schema=self.schema)
        self.a,self.b=[self.game.resolve_discord(i).id for i in (101,102)]
        for actor,name in ((self.a,"Red"),(self.b,"Blue")):
            self.game.create_knight(actor,name,KS)
            self.game.bind_horse(actor,self.game.create_horse(actor,"Swift","courser",HS))

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def bout(self):
        cid=self.game.create_challenge(self.a,self.b,"royal_lists")
        self.game.lock_tactics(self.a,cid,TacticPlan())
        self.game.lock_tactics(self.b,cid,TacticPlan())
        return self.game.accept(self.b,cid)

    def test_daily_claim_is_atomic_and_training_not_ranked(self):
        with self.assertRaises(GameplayError):self.game.claim_goal(self.a,"training")
        self.game.train(self.a,"osric","royal_lists",TacticPlan())
        self.assertFalse(self.game.honours(self.a)["titles"]["first_lance"]["earned"])
        self.assertEqual(self.game.leaderboard(self.a,"jousts"),[])
        def claim(_):
            try:return self.game.claim_goal(self.a,"training")["renown"]
            except GameplayError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual([x for x in pool.map(claim,range(2)) if x is not None],[3])
        self.assertEqual(self.game.profile(self.a)["gold"],0)
        self.assertEqual(self.game.daily(self.a)["renown"],3)

    def test_earned_title_and_recorded_banner(self):
        with self.assertRaises(GameplayError):self.game.equip_title(self.a,"first_lance")
        for _ in range(10):
            self.bout()
            with self.game.transaction() as conn:
                conn.execute("UPDATE cooldowns SET available_at=now()-interval '1 second'")
        title="crowd_favourite"
        self.assertTrue(self.game.honours(self.a)["titles"][title]["earned"])
        self.game.equip_title(self.a,title)
        journal=self.bout()
        self.assertEqual(journal["a"]["banner_key"],title)
        self.game.equip_title(self.a,None)
        saved=self.game.replay(self.a,journal["id"])
        self.assertEqual(prepare(saved)[1].banner_a,title)
        self.assertEqual(self.game.honours(self.a)["titles"][title]["progress"],11)
        self.assertIsNone(self.game.honours(self.a)["equipped"])

    def test_preset_bound_mount_and_restore(self):
        original=self.game.profile(self.a)["horse_id"]
        self.game.preset_action(self.a,"balanced","save")
        self.game.equip(self.a,"lance","lance_heavy")
        self.game.preset_action(self.a,"balanced","apply")
        self.assertEqual(self.game.profile(self.a)["equipment"]["lance"],"lance_ash")
        new=self.game.create_horse(self.a,"Other","courser",HS)
        self.game.bind_horse(self.a,new)
        with self.assertRaises(GameplayError):self.game.preset_action(self.a,"balanced","apply")
        self.game.bind_horse(self.a,original)
        self.game.preset_action(self.a,"balanced","delete")
        self.assertEqual(self.game.presets(self.a),{})
