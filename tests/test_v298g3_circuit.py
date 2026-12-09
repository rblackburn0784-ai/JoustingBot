import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
import psycopg
from psycopg import sql
from db.migrate import migrate
from services.shared_circuit import CircuitStore
from services.shared_gameplay import GameplayError
from services.identity import IdentityError
from services.tournaments import pending

KS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HS=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class CircuitTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game=CircuitStore(self.dsn,schema=self.schema)
        self.admin=self.game.resolve_discord(100).id
        with self.game.transaction() as conn:
            conn.execute("UPDATE accounts SET role='admin' WHERE id=%s",(self.admin,))
        self.players=[]
        for i in range(4):
            a=self.game.resolve_discord(101+i).id
            self.game.create_knight(a,f"Knight {i}",KS)
            self.game.bind_horse(a,self.game.create_horse(a,f"Horse {i}","courser",HS))
            self.players.append(a)

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))

    def event(self,fmt="single_elimination"):
        e=self.game.create_event(self.admin,"King's Cup",4,fmt,checkin=True)
        for a in self.players:
            self.game.registration(a,e,"join")
        with self.assertRaises(GameplayError):self.game.start_event(self.admin,e)
        for a in self.players:self.game.registration(a,e,"checkin")
        self.game.start_event(self.admin,e)
        return e

    def test_knockout_exactly_once(self):
        with self.assertRaises(IdentityError):self.game.create_event(self.players[0],"Forbidden",4)
        e=self.event()
        item=self.game.circuit_view(self.admin)["event"]
        p=pending(item)["match"]["id"]
        self.assertNotIn("seed",item)
        self.assertNotIn("seed",pending(item)["match"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=list(pool.map(lambda _:self.game.next_bout(self.admin,e,p),range(2)))
        self.assertEqual(a,b)
        with self.assertRaises(GameplayError):self.game.cancel_event(self.admin,e)
        for _ in range(2):
            item=self.game.circuit_view(self.admin)["event"]
            self.game.next_bout(self.admin,e,pending(item)["match"]["id"])
        view=self.game.circuit_view(self.admin)
        self.assertIsNone(view["event"])
        self.assertEqual(len(view["champions"]),1)
        with self.game.transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM tournament_bouts").fetchone()[0],3)
            self.assertEqual(conn.execute("SELECT count(*) FROM match_rewards").fetchone()[0],6)

    def test_round_robin(self):
        e=self.event("round_robin")
        for _ in range(6):
            self.game.next_bout(self.admin,e,pending(self.game.circuit_view(self.admin)["event"])["match"]["id"])
        self.assertIsNone(self.game.circuit_view(self.admin)["event"])

    def test_houses(self):
        a,b,c,d=self.players
        self.game.house_action(a,"create","Lion")
        self.game.house_action(c,"create","Wolf")
        houses=self.game.circuit_view(a)["houses"]
        lion=next(h for h in houses if h["name"]=="Lion")
        wolf=next(h for h in houses if h["name"]=="Wolf")
        self.game.house_action(b,"join",lion["id"])
        with self.assertRaises(GameplayError):self.game.house_action(a,"leave")
        self.game.house_action(a,"transfer",self.game.knight_id(b))
        self.game.house_action(a,"leave")
        with self.assertRaises(GameplayError):self.game.house_action(a,"join",wolf["id"])
        self.game.house_action(a,"join",lion["id"])
        with self.assertRaises(GameplayError):self.game.house_action(a,"join",wolf["id"])
