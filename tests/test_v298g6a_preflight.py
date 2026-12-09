import unittest
from unittest.mock import patch
from services.qa_preflight import check,REQUIRED,CONFIRMATIONS
from services.hosted_discord import run_gateway

VALID={"DATABASE_URL":"not-a-real-database","DISCORD_BOT_TOKEN":"not-a-real-token",
    "JOUST_ROLE":"discord-qa","JOUST_QA_ENABLED":"true","JOUST_QA_GUILD_ID":"123",
    "JOUST_QA_TESTER_IDS":"456,789","JOUST_BOOTSTRAP_ADMIN_DISCORD_ID":"456",
    "JOUST_ASSET_BASE_URL":"https://example.com/art","JOUST_ASSET_MANIFEST_SHA256":"a"*64,
    "JOUST_REQUIRE_FULL_ART":"true", "JOUST_QA_BACKUP_VERIFIED":"true","JOUST_QA_LEGACY_STOPPED":"true"}

class ActivationTests(unittest.TestCase):
    def test_preflight_valid(self):
        p,port=check(VALID)
        self.assertTrue(p.permits(123,456))
        self.assertFalse(p.permits(123,999))
        self.assertEqual(port,8080)
    def test_missing_or_unsafe_settings(self):
        for key in REQUIRED+CONFIRMATIONS+("JOUST_ROLE","JOUST_QA_ENABLED","JOUST_REQUIRE_FULL_ART"):
            with self.subTest(key=key),self.assertRaises(ValueError):
                check({k:v for k,v in VALID.items() if k!=key})
        for override in ({"JOUST_BOOTSTRAP_ADMIN_DISCORD_ID":"999"},{"PORT":"65536"},
            {"JOUST_ASSET_MANIFEST_SHA256":"invalid"},{"JOUST_ASSET_BASE_URL":"http://example.com"}):
            with self.assertRaises(ValueError):check({**VALID,**override})
    def test_gate_precedes_database_and_gateway(self):
        with patch("services.hosted_discord.initialize") as db,patch("services.hosted_discord.HostedClient") as gateway:
            with self.assertRaises(SystemExit):run_gateway({**VALID,"JOUST_QA_BACKUP_VERIFIED":"false"})
            db.assert_not_called()
            gateway.assert_not_called()
    def test_art_failure_precedes_database(self):
        with patch("hosting.prepare_artwork",side_effect=SystemExit("art missing")),patch("services.hosted_discord.initialize") as db:
            with self.assertRaises(SystemExit):run_gateway(VALID)
            db.assert_not_called()

    def test_disposable_exception_requires_explicit_opt_in(self):
        check({**VALID,"JOUST_QA_BACKUP_VERIFIED":"false","JOUST_QA_DISPOSABLE_DB":"true"})
        with self.assertRaises(ValueError):
            check({**VALID,"JOUST_QA_BACKUP_VERIFIED":"false","JOUST_QA_DISPOSABLE_DB":"true","JOUST_QA_LEGACY_STOPPED":"false"})
