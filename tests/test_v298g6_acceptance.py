import os
import unittest
import uuid
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock,Mock
import psycopg
from psycopg import sql
from db.migrate import migrate
from services.hosted_menu import Menu,Session,page_rows
from services.hosted_discord import QAPolicy,HostedClient
from services.royal_admin import RoyalStore
from services.identity import IdentityError
from services.tactics import TacticPlan
from services.tournaments import pending
from services.hosted_acceptance import sample,verify
from services.hosted_playback import prepare
from services.competition import CATEGORIES

KS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HS=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)

class AcceptanceUnit(IsolatedAsyncioTestCase):
    async def test_fixture_and_page_length(self):
        self.assertEqual(prepare(sample())[1].banner_a,"first_lance")
        self.assertEqual(page_rows(list(range(28)),3,8),([24,25,26,27],3,3))
        with self.assertRaises(ValueError):verify(None,"PNG")

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class AcceptanceDB(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        self.addCleanup(self.drop)
        migrate(self.dsn,schema=self.schema)
        self.game=RoyalStore(self.dsn,schema=self.schema)
        self.admin=self.game.bootstrap_admin(101)
        self.actors=[self.admin]+[self.game.resolve_discord(102+i).id for i in range(3)]
        for n,actor in enumerate(self.actors):
            self.game.create_knight(actor,f"Acceptance {n}",KS)
            self.game.bind_horse(actor,self.game.create_horse(actor,f"Mount {n}","courser",HS))
        self.session=Session(QAPolicy(10,frozenset({101,102,103,104})),self.game,101)
    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))
    def view(self,page,state=None,detail=None):
        view=Menu(self.session,0,page,state or {},self.game.profile(self.admin),detail=detail)
        self.assertLessEqual(len(view.children),25)
        self.assertLessEqual(len(view.embed),6000)
        for f in view.embed.fields:
            self.assertTrue(0<len(f.value)<=1024)
        return view
    async def test_populated_player_admin_and_tournament_views(self):
        g=self.game;a=self.admin
        g.house_action(a,"create","Lion")
        g.house_action(self.actors[1],"join",g.circuit_view(a)["houses"][0]["id"])
        g.train(a,"osric","royal_lists",TacticPlan())
        g.preset_action(a,"balanced","save")
        g.issue_invite(a,"Acceptance invite")
        web=g.redeem_invite(g.issue_invite(a,"Web tester"),"webtester","test password only 123").id
        g.request_reset(web)
        for page,detail in (("titles",g.honours(a)),("trophies",g.honours(a)),
            ("daily",g.daily(a)),("presets",g.presets(a)),("standards",g.standard(a)),
            ("chronicle",g.circuit_extras(a)),("arena_champions",g.circuit_extras(a)),
            ("missions",g.circuit_extras(a)),("admin",g.admin_overview(a)),
            ("admin_players",g.admin_players(a)),("admin_invites",g.admin_invites(a)),
            ("admin_resets",g.reset_queue(a)),("admin_audit",g.audit_recent(a)),
            ("admin_health",g.diagnostics(a))):
            with self.subTest(page=page):self.view(page,detail=detail)
        self.view("admin_player",{"target":web},g.inspect_player(a,web))
        for category in CATEGORIES:self.view("leaderboard",{"category":category},g.leaderboard(a,category))
        for page in ("home","knight","stable","gear","shop","training","injuries","drills","account","arenas","replay","new_challenge","challenges"):
            self.view(page)
        event=g.create_event(a,"Acceptance Cup",4,checkin=True)
        for actor in self.actors:g.registration(actor,event,"join")
        view=self.view("tournaments",detail=g.circuit_view(a))
        self.assertTrue(next(c for c in view.children if getattr(c,"label",None)=="Start").disabled)
        for actor in self.actors:g.registration(actor,event,"checkin")
        g.start_event(a,event)
        self.view("tournaments",detail=g.circuit_view(a))
        for _ in range(3):
            pairing=pending(g.circuit_view(a)["event"])["match"]["id"]
            journal=g.next_bout(a,event,pairing)
            self.assertEqual(g.next_bout(a,event,pairing),journal)
        for page in ("tournaments","houses","circuit","champions"):self.view(page,detail=g.circuit_view(a))
        self.view("chronicle",detail=g.circuit_extras(a))
        with self.assertRaises(IdentityError):g.admin_overview(self.actors[1])
