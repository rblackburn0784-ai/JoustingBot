from dataclasses import asdict
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace
from services.combat import Fighter,run_single_match
from services.economy_rules import STARTER
from services.hosted_playback import Cinematic,prepare,play
from services.final_scorecard import template_colour


def journal():
    ks=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
    hs=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)
    a=Fighter(1,"Same name","Swift",ks,hs,"lance_ash","armour_mail","barding_none")
    b=Fighter(2,"Same name","Storm",ks,hs,"lance_ash","armour_mail","barding_none")
    result=run_single_match(a,b,"royal_lists",seed=123)
    def side(f,score,coat):
        return {"user_id":f.user_id,"knight":f.knight_name,"horse":f.horse_name,
                "knight_stats":ks,"horse_stats":hs,"horse_breed":"courser",
                "gear":STARTER,"score":score,"visual_coat":coat}
    return {"id":"test-match","mode":"challenge","arena_key":"royal_lists","arena_name":result.arena_name,
        "seed":result.seed,"winner":result.winner,"a":side(a,result.score_a,"grey"),
        "b":side(b,result.score_b,"black"),"passes":[asdict(p) for p in result.passes],
        "injuries":[{"user_id":1,"key":"bruise"}]}


class PlaybackTests(IsolatedAsyncioTestCase):
    def interaction(self):
        return SimpleNamespace(edit_original_response=AsyncMock(),followup=SimpleNamespace(send=AsyncMock()))

    def test_recorded_coats_injuries_and_winner(self):
        j=journal()
        r,p=prepare(j)
        self.assertEqual(p.horse_a.sprite_coat,"grey")
        self.assertEqual(p.horse_b.sprite_coat,"black")
        self.assertEqual(p.scorecard_injuries,{"a":1,"b":0})
        self.assertEqual(template_colour(r),"red" if r.score_a>r.score_b else "blue" if r.score_b>r.score_a else None)

    async def test_intro_passes_and_final_in_same_message(self):
        j=journal()
        it=self.interaction()
        with patch("services.hosted_playback.arena_intro.render",return_value=b"intro"),patch("services.hosted_playback._clip",return_value=(b"clip",1,"png")) as clip,patch("services.hosted_playback.broadcast_art.final",return_value=b"final"):
            await play(it,Cinematic(j,True),sleep=AsyncMock())
        self.assertEqual(it.edit_original_response.await_count,len(j["passes"])+2)
        it.followup.send.assert_not_called()
        self.assertTrue(all(c.args[-1] for c in clip.call_args_list))
        self.assertEqual(clip.call_args_list[0].args[-3],(0,0))
        self.assertEqual(it.edit_original_response.call_args.kwargs["embed"].footer.text,"Match ID: test-match")

    async def test_render_failure_still_shows_saved_result(self):
        it=self.interaction()
        with patch("services.hosted_playback.arena_intro.render",return_value=None),patch("services.hosted_playback._clip",side_effect=RuntimeError("failed")),patch("services.hosted_playback.broadcast_art.final",return_value=None):
            await play(it,Cinematic(journal()),sleep=AsyncMock())
        self.assertIn("Final Result",it.edit_original_response.call_args.kwargs["embed"].title)
        it.followup.send.assert_not_called()

    async def test_invalid_journal_rejected_before_render(self):
        j=journal()
        j["a"]["score"]+=1
        it=self.interaction()
        with self.assertRaises(ValueError):
            await play(it,Cinematic(j),sleep=AsyncMock())
        it.edit_original_response.assert_not_called()
