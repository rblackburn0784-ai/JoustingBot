import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock,Mock,patch
import discord

from services.hosted_discord import QAPolicy
from services.hosted_menu import Menu,Session,permitted,page_rows,horse_coat

PROFILE={"id":1,"name":"Sir Test","gold":150,"xp":3,"horse_id":3,
    "stats":dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3),
    "equipment":{"lance":"lance_ash"},"unlocks":[],"injuries":[],
    "horses":[{"id":3,"name":"Swift","breed":"courser","details":{"visual_coat":"grey",
        "stats":dict(speed=5,stamina=5,power=5,obedience=5,courage=4),"gear":{"barding":"barding_none"}}}]}


class MenuTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store=Mock()
        self.store.resolve_discord.return_value=SimpleNamespace(id=1)
        self.store.knight_id.return_value=1
        self.store.profile.return_value=PROFILE
        self.session=Session(QAPolicy(10,frozenset({20,21})),self.store,20)

    def interaction(self,uid=20,guild=10):
        return SimpleNamespace(user=SimpleNamespace(id=uid),guild_id=guild,
            response=SimpleNamespace(defer=AsyncMock(),send_message=AsyncMock()),
            edit_original_response=AsyncMock(),followup=SimpleNamespace(send=AsyncMock()))

    async def test_all_pages_fit_discord_limits(self):
        pages=[("home",{}),("knight",{}),("stable",{}),("horse",{"horse":3}),
            ("gear",{"slot":"barding","key":"barding_none"}),("shop",{"slot":"lance","key":"lance_oakbreaker"}),
            ("training",{}),("arenas",{}),("challenges",{}),("new_challenge",{}),
            ("injuries",{}),("replay",{}),("account",{}),("future",{})]
        for page,state in pages:
            with self.subTest(page=page):
                view=Menu(self.session,0,page,state,PROFILE)
                self.assertLessEqual(len(view.children),25)
                if page!="home":
                    self.assertTrue(any(getattr(c,"label",None)=="Main Menu" for c in view.children))
        view=Menu(self.session,0,"knight",{},None)
        self.assertTrue(any(getattr(c,"label",None)=="Create knight" for c in view.children))
        view=Menu(self.session,0,"challenge",{"cid":"test"},PROFILE,detail={
            "arena":"royal_lists","status":"pending","locked_a":True,"locked_b":True,
            "your_plan":{},"your_seat":"a"})
        self.assertTrue(next(c for c in view.children if getattr(c,"label",None)=="Accept").disabled)

    async def test_owner_revision_and_same_message(self):
        wrong=self.interaction(21)
        self.assertFalse(permitted(self.session,wrong,0))
        action=Mock(return_value="done")
        await self.session.act(wrong,0,"home",{},action)
        action.assert_not_called()
        it=self.interaction()
        with patch("services.hosted_menu.ui_art.render",return_value=None):
            await self.session.act(it,0,"knight",{},action)
        action.assert_called_once_with(1)
        it.edit_original_response.assert_awaited_once()
        it.followup.send.assert_not_called()
        self.assertEqual(it.edit_original_response.call_args.kwargs["attachments"],[])
        stale=self.interaction()
        await self.session.act(stale,0,"home",{},action)
        action.assert_called_once_with(1)
        stale.response.send_message.assert_awaited_once()

    async def test_concurrent_menu_action_runs_once(self):
        action=Mock(return_value="done")
        with patch("services.hosted_menu.ui_art.render",return_value=None):
            await asyncio.gather(*(self.session.act(self.interaction(),0,"knight",{},action) for _ in range(2)))
        action.assert_called_once_with(1)

    async def test_horse_selection_and_pagination(self):
        self.assertEqual(horse_coat(PROFILE["horses"][0]),"grey")
        self.assertEqual(page_rows(list(range(41)),9),( [40],2,2))
        view=Menu(self.session,0,"horse",{"horse":3},PROFILE)
        self.assertEqual(view.art["coat"],"grey")
        self.assertIn("barding",view.art["equipped"])
