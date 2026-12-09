"""Fail-closed private gateway activation checks. No network or DB writes."""
import re

REQUIRED=("DATABASE_URL","DISCORD_BOT_TOKEN","JOUST_QA_GUILD_ID","JOUST_QA_TESTER_IDS",
          "JOUST_ASSET_BASE_URL","JOUST_ASSET_MANIFEST_SHA256")
CONFIRMATIONS=("JOUST_QA_BACKUP_VERIFIED","JOUST_QA_LEGACY_STOPPED")


def check(env):
    from services.hosted_discord import QAPolicy
    from services.identity import canonical_discord_id
    from services.asset_distribution import base_url
    missing=[k for k in REQUIRED if not isinstance(env.get(k),str) or not env[k].strip()]
    if missing:raise ValueError("Missing QA settings: "+", ".join(missing))
    if env.get("JOUST_ROLE")!="discord-qa":
        raise ValueError("Explicit discord-qa role required")
    policy=QAPolicy.from_env(env)
    for k in CONFIRMATIONS:
        if k=="JOUST_QA_BACKUP_VERIFIED" and env.get("JOUST_QA_DISPOSABLE_DB")=="true":
            continue
        if env.get(k)!="true":raise ValueError("Operator confirmation required: "+k)
    if env.get("JOUST_REQUIRE_FULL_ART")!="true":
        raise ValueError("Full artwork required for live QA")
    base_url(env["JOUST_ASSET_BASE_URL"])
    if not re.fullmatch(r"[0-9a-f]{64}",env["JOUST_ASSET_MANIFEST_SHA256"]):
        raise ValueError("Valid artwork checksum required")
    owner=env.get("JOUST_BOOTSTRAP_ADMIN_DISCORD_ID")
    if owner and int(canonical_discord_id(owner)) not in policy.testers:
        raise ValueError("Bootstrap owner must be in QA tester allowlist")
    port=env.get("PORT","8080")
    if not isinstance(port,str) or not port.isascii() or not port.isdigit() or len(port)>5 or not 1<=int(port)<=65535:
        raise ValueError("Invalid PORT")
    return policy,int(port)
