import unittest
from unittest.mock import Mock
from services.hosted_acceptance import sample
from web_preview.cinematic import stages,player,MediaCache,RenderBusy
from web_preview.training_yard import result

class CinematicTests(unittest.TestCase):
    def test_manifest_and_winner(self):
        j=sample()
        s=stages(j)
        self.assertEqual(len(s),len(j["passes"])+2)
        self.assertEqual(s[0]["before"],[0,0])
        total=[0,0]
        for stage,p in zip(s[1:-1],j["passes"]):
            self.assertEqual(stage["before"],total)
            total=[total[0]+p["points_a"],total[1]+p["points_b"]]
            self.assertEqual(stage["after"],total)
            self.assertEqual(len(stage["frames"]),26)
            self.assertEqual(stage["phases"][stage["outcome"]],"Outcome")
        self.assertEqual(s[-1]["after"],[j["a"]["score"],j["b"]["score"]])
        self.assertIn("data-stages=",player(j))
        self.assertIn("Skip to final",player(j))
        expected="Draw" if total[0]==total[1] else j["winner"]+" victorious"
        self.assertIn(expected,result(j))

    def test_invalid_journal_fallback(self):
        j=sample();j["a"]["score"]+=1
        self.assertIn("Cinematic unavailable",player(j))

    def test_bounded_cache_and_snapshot_identity(self):
        render=Mock(return_value=("image/png",b"x"*100))
        cache=MediaCache(render)
        j=sample()
        self.assertEqual(cache.get(j,"intro"),("image/png",b"x"*100))
        cache.get(j,"intro")
        self.assertEqual(render.call_count,1)
        cache.slot.acquire()
        try:
            with self.assertRaises(RenderBusy):cache.get(j,"final")
            self.assertEqual(cache.get(j,"intro")[1],b"x"*100)
        finally:cache.slot.release()
        for n in range(40):
            cache.get({**j,"id":str(n)},"intro")
        self.assertLessEqual(len(cache.entries),32)
        self.assertEqual(cache.size,sum(len(x[1]) for x in cache.entries.values()))
