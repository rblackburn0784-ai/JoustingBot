import io
import json
from pathlib import Path
import tempfile
import unittest
from PIL import Image

from services.asset_distribution import (AssetError,allowed_path,manifest_for,
    manifest_bytes,digest,hydrate,object_url,export_pack,load_remote,base_url)
from services.shared_replay import playback_frames
from services.combat import Fighter,run_single_match
from services.economy_rules import STARTER
from dataclasses import asdict

PATH = "assets/jousting/arenas/royal_lists.png"
ORIGIN = "https://art.example.test/joust-v1"


class AssetTests(unittest.TestCase):
    def test_paths(self):
        self.assertTrue(allowed_path(PATH))
        self.assertTrue(allowed_path("assets/jousting/horses/Bay/Gallop/gallop_05.png"))
        for p in ("../.env","storage/knights.json","assets/jousting/horses/Bay/Gallop/idle_01.png",
                  "assets/jousting/knights/red_knight/gallop/blue_knight_gallop_left_01.png",
                  "assets/jousting/arenas/royal_lists.png?x","assets/jousting/props/../shield.png"):
            self.assertFalse(allowed_path(p))
        for u in ("http://art.example.test","https://user:pass@art.example.test","https://art.example.test/?key=x"):
            with self.assertRaises(AssetError):
                base_url(u)

    def test_export_hydrate_cache_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"source"
            source = root/PATH
            source.parent.mkdir(parents=True)
            Image.new("RGB",(160,90),"red").save(source)
            pack = Path(tmp)/"export"
            with self.assertRaises(AssetError):
                export_pack(root,pack)
            pin,report = export_pack(root,pack,strict=False)
            self.assertEqual(report["present"],1)
            raw = (pack/"manifest.json").read_bytes()
            item = json.loads(raw)["files"][0]
            calls = []
            def reader(url,limit):
                calls.append(url)
                if url.endswith("/manifest.json"):
                    return raw
                return (pack/"objects"/(item["sha256"]+".png")).read_bytes()
            dest = Path(tmp)/"runtime"
            self.assertEqual(hydrate(dest,ORIGIN,pin,reader=reader)["downloaded"],1)
            self.assertEqual((dest/PATH).read_bytes(),source.read_bytes())
            calls.clear()
            self.assertEqual(hydrate(dest,ORIGIN,pin,reader=reader)["cached"],1)
            self.assertEqual(len(calls),1)
            with self.assertRaises(AssetError):
                load_remote(ORIGIN,"0"*64,reader=reader)
            def corrupt(url,limit):
                return raw if url.endswith("/manifest.json") else b"bad"
            other = Path(tmp)/"other"
            with self.assertRaises(AssetError):
                hydrate(other,ORIGIN,pin,reader=corrupt)
            self.assertFalse((other/PATH).exists())

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/"target.png"
            Image.new("RGB",(160,90)).save(target)
            p = root/PATH
            p.parent.mkdir(parents=True)
            p.symlink_to(target)
            with self.assertRaises(AssetError):
                manifest_for(root)


class ReplayTests(unittest.TestCase):
    def test_saved_combat_frames(self):
        ks = dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
        hs = dict(speed=5,stamina=5,power=5,obedience=5,courage=4)
        a = Fighter(1,"Red","Swift",ks,hs,"lance_ash","armour_mail","barding_none")
        b = Fighter(2,"Blue","Storm",ks,hs,"lance_ash","armour_mail","barding_none")
        result = run_single_match(a,b,"royal_lists",seed=123)
        def side(f,score):
            return {"user_id":f.user_id,"knight":f.knight_name,"horse":f.horse_name,
                "knight_stats":ks,"horse_stats":hs,"horse_breed":"courser","gear":STARTER,"score":score}
        journal = {"arena_key":"royal_lists","arena_name":result.arena_name,"seed":result.seed,
            "winner":result.winner,"a":side(a,result.score_a),"b":side(b,result.score_b),
            "passes":[asdict(p) for p in result.passes]}
        self.assertEqual(len(playback_frames(journal)),4*len(result.passes))
        journal["winner"]="not a recorded rider"
        with self.assertRaises(ValueError):
            playback_frames(journal)
        journal["winner"]=result.winner
        journal["a"]["score"]+=1
        with self.assertRaises(ValueError):
            playback_frames(journal)


class DownloadDiagnosticsTests(unittest.TestCase):
    def test_http_status_and_safe_filename(self):
        from unittest.mock import patch
        from urllib.error import HTTPError
        from services.asset_distribution import fetch,AssetDownloadError
        url = ORIGIN+"/manifest.json"
        with patch("services.asset_distribution.build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError(url,404,"secret body",None,None)
            with self.assertRaisesRegex(AssetDownloadError,r"^HTTP 404 for manifest\.json$"):
                fetch(url,100)

    def test_object_filename_only(self):
        from services.asset_distribution import AssetDownloadError
        exc = AssetDownloadError(ORIGIN+"/objects/"+"a"*64+".png?secret=token", "HTTP 403")
        self.assertIn("HTTP 403 for objects/",str(exc))
        self.assertNotIn("secret",str(exc))
