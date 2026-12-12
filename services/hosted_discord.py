"""Restricted, guild-scoped PostgreSQL Discord QA gateway.

This is a separate adapter, not the legacy JSON bot. Do not expose publicly
until remaining gameplay parity and acceptance tests are complete.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
from pathlib import Path
import threading

import discord
from discord import app_commands

from db.migrate import initialize
from services.identity import canonical_discord_id
from services.royal_admin import RoyalStore
from services.shared_gameplay import GameplayError
from services.character_rules import STATS, HORSE_STATS
from services.equipment import ITEMS
from services.economy_rules import UNLOCKS
from services.arenas import ARENAS
from services.training import OPPONENTS
from services.tactics import TacticPlan
from services.shared_replay import playback_frames

LOG = logging.getLogger("joust.hosted")
VERSION = "2.9.8g6b"
ROOT = Path(__file__).resolve().parents[1]


def _ids(value):
    if not isinstance(value,str) or not value.strip():
        raise ValueError("A nonempty QA tester allowlist is required")
    return frozenset(int(canonical_discord_id(part.strip())) for part in value.split(","))


@dataclass(frozen=True)
class QAPolicy:
    guild: int
    testers: frozenset[int]

    @classmethod
    def from_env(cls,env):
        if env.get("JOUST_QA_ENABLED")!="true":
            raise ValueError("Explicit QA enablement required")
        return cls(int(canonical_discord_id(env.get("JOUST_QA_GUILD_ID",""))),
                   _ids(env.get("JOUST_QA_TESTER_IDS","")))

    def permits(self,guild,user):
        return guild==self.guild and type(user) is int and user in self.testers


def allocation(raw,keys):
    if not isinstance(raw,str) or len(raw)>100:
        raise ValueError("Invalid attribute allocation")
    values = [part.strip() for part in raw.split(",")]
    if len(values)!=len(keys) or any(not p.isascii() or not p.isdigit() or len(p)>2 for p in values):
        raise ValueError("Enter the attributes as comma-separated whole numbers")
    return dict(zip(keys,map(int,values)))


def positive_id(raw):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isdigit() or len(raw)>19:
        raise ValueError("Invalid horse ID")
    value = int(raw)
    if not 0<value<2**63:
        raise ValueError("Invalid horse ID")
    return value


def score_text(journal):
    a,b = journal["a"],journal["b"]
    # Validate saved journal before presenting it. Never rerun combat.
    playback_frames(journal)
    lines = [f"{a['knight']} {a['score']} — {b['score']} {b['knight']}",
             f"Winner: {journal['winner']}",f"Arena: {journal['arena_name']}"]
    for p in journal["passes"]:
        lines.append(f"Pass {p['pass_no']}: {p['result']} ({p['points_a']}–{p['points_b']})")
    lines.append(f"Match ID: {journal['id']}")
    return "\n".join(lines)[:1900]


class QATree(app_commands.CommandTree):
    def __init__(self,client,policy):
        super().__init__(client)
        self.policy = policy

    async def interaction_check(self,interaction):
        allowed = self.policy.permits(interaction.guild_id,interaction.user.id)
        if not allowed:
            await interaction.response.send_message("The Grand Lists is in private QA.",ephemeral=True)
        return allowed

    async def on_error(self,interaction,error):
        # Never include interaction arguments, tokens, DSNs or raw SQL in logs.
        LOG.warning("QA command failed (%s)",type(error).__name__)
        message = "That action could not be completed. Check your selections and try again."
        if interaction.response.is_done():
            await interaction.followup.send(message,ephemeral=True)
        else:
            await interaction.response.send_message(message,ephemeral=True)


class HostedClient(discord.Client):
    def __init__(self,policy,store,ready):
        intents = discord.Intents.none()
        intents.guilds = True
        super().__init__(intents=intents,allowed_mentions=discord.AllowedMentions.none())
        self.policy,self.store,self.ready_flag = policy,store,ready
        self.tree = QATree(self,policy)
        self.guild_scope = discord.Object(id=policy.guild)
        self._install()

    async def setup_hook(self):
        await self.tree.sync(guild=self.guild_scope)
        LOG.info("Private QA guild command sync completed")

    async def on_ready(self):
        if self.get_guild(self.policy.guild) is not None:
            self.ready_flag.set()
            LOG.info("Hosted QA gateway ready")
        else:
            self.ready_flag.clear()
            LOG.warning("Configured QA guild unavailable")

    async def on_disconnect(self):
        self.ready_flag.clear()

    async def on_resumed(self):
        if self.get_guild(self.policy.guild) is not None:
            self.ready_flag.set()

    async def on_guild_remove(self,guild):
        if guild.id==self.policy.guild:
            self.ready_flag.clear()

    async def _call(self,interaction,operation,*,resolve=True):
        # Repeat authorization in the adapter, not just command-tree routing.
        if not self.policy.permits(interaction.guild_id,interaction.user.id):
            await interaction.response.send_message("Private QA only.",ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True,thinking=True)
        def invoke():
            actor = self.store.resolve_discord(interaction.user.id).id if resolve else interaction.user.id
            return operation(actor)
        try:
            result = await asyncio.to_thread(invoke)
        except ValueError as exc:
            # Domain validation may contain supplied values; never relay arbitrary
            # ValueError text from underlying libraries or log request data.
            result = str(exc) if isinstance(exc,GameplayError) else "Invalid selection or account unavailable."
        except Exception as exc:
            LOG.warning("QA operation failed (%s)",type(exc).__name__)
            result = "The service could not complete that action. Check your profile before retrying."
        from services.hosted_playback import Cinematic,play
        if isinstance(result,Cinematic):
            try:
                await play(interaction,result)
            except Exception as exc:
                LOG.warning("Saved match presentation failed (%s)",type(exc).__name__)
                await interaction.followup.send("Match saved. Replay ID: "+str(result.journal["id"]),ephemeral=True)
        elif isinstance(result,discord.Embed):
            await interaction.followup.send(embed=result,ephemeral=True)
        else:
            await interaction.followup.send(str(result)[:1900],ephemeral=True)

    def _install(self):
        group = app_commands.Group(name="lists",description="The Grand Lists — private hosted QA")

        @group.command(name="menu",description="Show available hosted QA features")
        async def menu(it:discord.Interaction):
            from services.hosted_menu import Session
            await Session(self.policy,self.store,it.user.id).start(it)

        @group.command(name="account",description="View your permanent account identity")
        async def account(it:discord.Interaction):
            await self._call(it,lambda actor:f"Account #{actor} — one knight shared across linked platforms.")

        @group.command(name="knight",description="Create a knight with 20 attribute points")
        @app_commands.describe(stats="Strength, control, endurance, agility, resolve, tactics")
        async def knight(it:discord.Interaction,name:str,stats:str):
            await self._call(it,lambda actor:f"Knight #{self.store.create_knight(actor,name,allocation(stats,STATS))} created.")

        @group.command(name="profile",description="View your knight, stable and balances")
        async def profile(it:discord.Interaction):
            def show(actor):
                p = self.store.profile(actor)
                e = discord.Embed(title=p["name"],description=f"Knight #{p['id']}")
                e.add_field(name="Gold / yard XP",value=f"{p['gold']} / {p['xp']}")
                e.add_field(name="Attributes",value=" · ".join(f"{k}: {v}" for k,v in p["stats"].items()),inline=False)
                e.add_field(name="Stable",value=("\n".join(f"#{h['id']} {h['name']} ({h['breed']})" + (" — bound" if h['id']==p['horse_id'] else "") for h in p["horses"]) or "No horses")[:1000],inline=False)
                e.add_field(name="Equipment",value=" · ".join(p["equipment"].values())[:1000],inline=False)
                e.add_field(name="Active injuries",value=("\n".join(f"{w['key']}: {w['recovers_at']}" for w in p["injuries"]) or "None")[:1000],inline=False)
                return e
            await self._call(it,show)

        @group.command(name="horse",description="Create a horse with 24 attribute points")
        @app_commands.describe(stats="Speed, stamina, power, obedience, courage")
        async def horse(it:discord.Interaction,name:str,breed:str,stats:str):
            await self._call(it,lambda actor:f"Horse #{self.store.create_horse(actor,name,breed,allocation(stats,HORSE_STATS))} created.")

        @group.command(name="bind",description="Bind an owned horse to your knight")
        async def bind(it:discord.Interaction,horse_id:str):
            def op(actor):
                self.store.bind_horse(actor,positive_id(horse_id))
                return "Horse bound."
            await self._call(it,op)

        @group.command(name="coat",description="Choose a cosmetic horse coat")
        async def coat(it:discord.Interaction,horse_id:str,colour:str):
            def op(actor):
                self.store.set_coat(actor,positive_id(horse_id),colour.lower())
                return "Horse appearance updated."
            await self._call(it,op)

        @group.command(name="equipment",description="List catalogue items and unlock requirements")
        async def equipment(it:discord.Interaction,slot:str):
            def op(actor):
                rows = []
                for key,item in ITEMS.items():
                    if item.slot!=slot.lower():
                        continue
                    rule = UNLOCKS.get(key)
                    rows.append(key + (f" — {rule[3]} gold; {rule[2]} {rule[1]}" if rule else " — available"))
                return "\n".join(rows)[:1900] or "Unknown equipment slot."
            await self._call(it,op)

        @group.command(name="buy",description="Purchase an eligible equipment unlock")
        async def buy(it:discord.Interaction,item_key:str):
            await self._call(it,lambda actor:f"Purchased. Remaining gold: {self.store.buy_equipment(actor,item_key)}")

        @group.command(name="equip",description="Equip available or purchased gear")
        async def equip(it:discord.Interaction,slot:str,item_key:str,horse_id:str=""):
            def op(actor):
                self.store.equip(actor,slot,item_key,horse=positive_id(horse_id) if horse_id else None)
                return "Equipment updated."
            await self._call(it,op)

        @group.command(name="train",description="Joust against one of the twelve trainers")
        @app_commands.choices(trainer=[app_commands.Choice(name=n.name,value=n.key) for n in OPPONENTS],
                              arena=[app_commands.Choice(name=v.name,value=k) for k,v in ARENAS.items()])
        async def train(it:discord.Interaction,trainer:app_commands.Choice[str],arena:app_commands.Choice[str],
                        style:str="balanced",target:str="shield",manoeuvre:str="none",
                        guard:str="square",charge:str="balanced",lance_control:str="balanced",reduced_motion:bool=False):
            from services.hosted_playback import Cinematic
            await self._call(it,lambda actor:Cinematic(self.store.train(actor,trainer.value,arena.value,
                TacticPlan(style,target,manoeuvre,guard,charge,lance_control)),reduced_motion))

        @group.command(name="challenge",description="Challenge another approved QA member")
        @app_commands.choices(arena=[app_commands.Choice(name=v.name,value=k) for k,v in ARENAS.items()])
        async def challenge(it:discord.Interaction,opponent:discord.Member,arena:app_commands.Choice[str]):
            def op(actor):
                if opponent.bot or not self.policy.permits(it.guild_id,opponent.id) or opponent.id==it.user.id:
                    raise GameplayError("Choose another approved QA player.")
                target = self.store.resolve_discord(opponent.id).id
                cid = self.store.create_challenge(actor,target,arena.value)
                return f"Challenge {cid}\nBoth riders must lock tactics; opponent can find it with /lists challenges."
            await self._call(it,op)

        @group.command(name="challenges",description="List your pending challenges")
        async def challenges(it:discord.Interaction):
            def op(actor):
                with self.store.transaction() as conn:
                    kid = self.store._knight(conn,actor)[0]
                    rows = conn.execute("""SELECT c.id,ka.name,kb.name FROM challenges c
                        JOIN knights ka ON ka.id=c.challenger_id JOIN knights kb ON kb.id=c.opponent_id
                        WHERE (c.challenger_id=%s OR c.opponent_id=%s) AND c.status='pending'
                        AND c.expires_at>clock_timestamp() ORDER BY c.created_at DESC LIMIT 10""",(kid,kid))
                    return "\n".join(f"{a} vs {b}: {cid}" for cid,a,b in rows) or "No pending challenges."
            await self._call(it,op)

        @group.command(name="tactics",description="Privately lock your challenge tactics")
        async def tactics(it:discord.Interaction,challenge_id:str,style:str="balanced",target:str="shield",
                          manoeuvre:str="none",guard:str="square",charge:str="balanced",lance_control:str="balanced"):
            def op(actor):
                self.store.lock_tactics(actor,challenge_id,TacticPlan(style,target,manoeuvre,guard,charge,lance_control))
                return "Your tactics are locked and private."
            await self._call(it,op)

        @group.command(name="accept",description="Accept a challenge after both riders lock tactics")
        async def accept(it:discord.Interaction,challenge_id:str,reduced_motion:bool=False):
            from services.hosted_playback import Cinematic
            await self._call(it,lambda actor:Cinematic(self.store.accept(actor,challenge_id),reduced_motion))

        @group.command(name="decline",description="Decline or withdraw a pending challenge")
        async def decline(it:discord.Interaction,challenge_id:str):
            def op(actor):
                self.store.decline(actor,challenge_id)
                return "Challenge closed."
            await self._call(it,op)

        @group.command(name="replay",description="Read your saved match result without rerolling")
        async def replay(it:discord.Interaction,match_id:str,reduced_motion:bool=False):
            from services.hosted_playback import Cinematic
            await self._call(it,lambda actor:Cinematic(self.store.replay(actor,match_id),reduced_motion))

        @group.command(name="link_web",description="Create a private one-use website linking token")
        async def link_web(it:discord.Interaction):
            await self._call(it,lambda actor:"Website linking token (10 minutes; keep private): "+self.store.issue_link(actor)+"\nWebsite registration is not open yet.")

        @group.command(name="admin_web",description="Create a private one-use Royal Council login seal")
        async def admin_web(it:discord.Interaction):
            await self._call(it,lambda actor:"Royal Council login seal (10 minutes; keep private): "+self.store.issue_admin_login(actor)+"\nOpen /admin-login on the Grand Lists website. No Player ID required.")

        @group.command(name="link_discord",description="Redeem a token issued by your existing web account")
        async def link_discord(it:discord.Interaction,token:str):
            # Do not resolve/create a Discord account before linking.
            await self._call(it,lambda discord_id:f"Linked account #{self.store.attach_discord(token,discord_id).id}",resolve=False)

        @group.command(name="request_reset",description="Request administrator-approved web password recovery")
        async def request_reset(it:discord.Interaction):
            await self._call(it,lambda actor:f"Reset request #{self.store.request_reset(actor)}. Contact the administrator privately.")

        @group.command(name="admin",description="Private royal administration")
        async def admin(it:discord.Interaction):
            from services.royal_admin_ui import open_admin
            await open_admin(self,it)

        self.tree.add_command(group,guild=self.guild_scope)


def run_gateway(env=None):
    env = os.environ if env is None else env
    from services.qa_preflight import check
    try:
        policy,port=check(env)
    except ValueError as exc:
        # Preflight errors identify settings only, never their values.
        LOG.error("Private QA activation refused (%s)",str(exc) if str(exc).startswith(("Missing QA settings:","Operator confirmation required:")) else "invalid configuration")
        raise SystemExit("Private QA preflight failed") from None
    dsn,token=env["DATABASE_URL"],env["DISCORD_BOT_TOKEN"]
    # Artwork failure must not migrate the production schema or create an owner.
    from hosting import prepare_artwork
    prepare_artwork(env)
    if env.get("JOUST_QA_ART_SMOKE")=="true":
        from services.hosted_acceptance import render_smoke
        LOG.info("Cinematic acceptance: %s",render_smoke())
    disposable = env.get("JOUST_QA_DISPOSABLE_DB")=="true" and env.get("JOUST_QA_BACKUP_VERIFIED")!="true"
    try:
        version=initialize(dsn,disposable_qa=True) if disposable else initialize(dsn)
    except Exception as exc:
        LOG.error("QA database initialization refused (%s)",type(exc).__name__)
        raise SystemExit("QA database initialization failed") from None
    if disposable:
        LOG.warning("Disposable private QA database authorized; no production backup asserted")
    LOG.info("Hosted QA PostgreSQL schema version=%s",version)
    store=RoyalStore(dsn)
    owner=env.get("JOUST_BOOTSTRAP_ADMIN_DISCORD_ID")
    if owner:
        store.bootstrap_admin(owner)
    LOG.info("Private QA preflight passed; starting guild-scoped gateway")
    # Separate health endpoint never serves game or registration pages.
    ready = threading.Event()
    class Health(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            code = (200 if ready.is_set() else 503) if self.path=="/healthz" else 404
            import json
            body=json.dumps({"role":"discord-qa","version":VERSION,
                "ready":ready.is_set() and self.path=="/healthz","registration":False}).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    server = ThreadingHTTPServer(("0.0.0.0",port),Health)
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        HostedClient(policy,store,ready).run(token,log_handler=None)
    finally:
        ready.clear()
        server.shutdown()
        server.server_close()
