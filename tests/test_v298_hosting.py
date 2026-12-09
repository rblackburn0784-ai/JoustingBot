import unittest

from hosting import Settings, response_for
from services.account_security import (
    canonical_player_id, hash_password, new_token, token_digest, verify_password,
)


class HostingTests(unittest.TestCase):
    def test_environment_and_port(self):
        self.assertEqual(Settings.from_env({"PORT": "9876", "JOUST_ENV": "production"}).port, 9876)
        for env in ({"PORT": "0"}, {"PORT": "65536"}, {"PORT": "xyz"},
                    {"JOUST_ENV": "bad"}, {"JOUST_ROLE": "discord"},
                    {"JOUST_ROLE": "web", "DATABASE_URL": "fake"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                Settings.from_env(env)

    def test_only_health_is_ready(self):
        code, payload = response_for("/healthz")
        self.assertEqual(code, 200)
        self.assertFalse(payload["gameplay"])
        self.assertFalse(payload["registration"])
        self.assertEqual(response_for("/readyz")[0], 503)
        self.assertEqual(response_for("/")[0], 503)
        self.assertEqual(response_for("/register")[0], 404)
        self.assertEqual(response_for("/healthz?token=anything")[0], 404)


class CredentialTests(unittest.TestCase):
    def test_player_id_is_case_insensitive(self):
        self.assertEqual(canonical_player_id("Sir_Blackwood"), "sir_blackwood")
        for value in ("ab", "a b", "a/b", "éclair", "a" * 25):
            with self.subTest(value=value), self.assertRaises(ValueError):
                canonical_player_id(value)

    def test_token_purpose_and_entropy(self):
        token = new_token()
        self.assertNotEqual(token, new_token())
        self.assertEqual(len(token), 43)
        digest = token_digest(token, "invite")
        self.assertEqual(len(digest), 64)
        self.assertEqual(digest, token_digest(token, "invite"))
        self.assertNotEqual(digest, token_digest(token, "reset"))
        for invalid in ("", "x" * 42, "x" * 44, "/" * 43):
            with self.assertRaises(ValueError):
                token_digest(invalid, "invite")
        with self.assertRaises(ValueError):
            token_digest(token, "unknown")

    def test_password_hash(self):
        password = "a long jousting passphrase!"
        hashed = hash_password(password)
        self.assertNotIn(password, hashed)
        self.assertNotEqual(hashed, hash_password(password))
        self.assertTrue(verify_password(password, hashed))
        self.assertFalse(verify_password(password + "x", hashed))
        self.assertFalse(verify_password(password, "bad"))
        self.assertFalse(verify_password(password, hashed.replace("600000", "999999999")))
        with self.assertRaises(ValueError):
            hash_password("short")


if __name__ == "__main__":
    unittest.main()
