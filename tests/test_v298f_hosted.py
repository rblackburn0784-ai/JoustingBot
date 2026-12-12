import threading
import unittest

from services.hosted_discord import QAPolicy,HostedClient,allocation,positive_id
from services.character_rules import STATS


class HostedQATests(unittest.TestCase):
    def test_fail_closed_policy(self):
        valid = {"JOUST_QA_ENABLED":"true","JOUST_QA_GUILD_ID":"123","JOUST_QA_TESTER_IDS":"456,789"}
        policy = QAPolicy.from_env(valid)
        self.assertTrue(policy.permits(123,456))
        self.assertFalse(policy.permits(124,456))
        self.assertFalse(policy.permits(123,1))
        self.assertFalse(policy.permits(None,456))
        for overrides in ({"JOUST_QA_ENABLED":"false"},{"JOUST_QA_TESTER_IDS":""},{"JOUST_QA_GUILD_ID":"0"}):
            with self.assertRaises(ValueError):
                QAPolicy.from_env({**valid,**overrides})

    def test_guild_only_registration(self):
        client = HostedClient(QAPolicy(123,frozenset({456})),None,threading.Event())
        self.assertEqual(client.tree.get_commands(),[])
        commands = client.tree.get_commands(guild=client.guild_scope)
        self.assertEqual([g.name for g in commands],["lists"])
        names = {c.name for c in commands[0].commands}
        self.assertTrue({"knight","horse","train","challenge","accept","replay","link_web","link_discord","admin_web"}<=names)
        self.assertFalse(client.intents.message_content)

    def test_strict_inputs(self):
        self.assertEqual(sum(allocation("4,4,3,3,3,3",STATS).values()),20)
        self.assertEqual(positive_id("123"),123)
        for raw in ("1,2","1.5,2,3,4,5,6","1,2,3,4,5,abc"):
            with self.assertRaises(ValueError):
                allocation(raw,STATS)
        for raw in ("-1","0","1.2",str(2**63)):
            with self.assertRaises(ValueError):
                positive_id(raw)
