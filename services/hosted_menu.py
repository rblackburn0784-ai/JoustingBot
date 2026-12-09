"""Single-message private QA menus for shared PostgreSQL gameplay.

Presentation only. No legacy JSON saves, no direct reward or combat writes.
Each action reauthorizes the Discord subject and resolves the account.
"""
from __future__ import annotations

import asyncio
import io
import logging
from uuid import uuid4
from services.drills import DRILLS
from services.competition import CATEGORIES
from services.evolution import PRESETS
from services.banner_art import collection_image
from services.tournaments import pending
from services.injuries import TREATMENTS
from dataclasses import dataclass, field

import discord

from services import ui_art
from services.arenas import ARENAS
from services.character_rules import STATS, HORSE_STATS
from services.economy_rules import STARTER, UNLOCKS
from services.equipment import ITEMS
from services.shared_gameplay import GameplayError, HORSE_SLOTS
from services.tactics import TacticPlan, STYLES, TARGETS, MOVES, GUARDS, CHARGE_INTENSITIES, LANCE_CONTROLS
from services.training import OPPONENTS

LOG = logging.getLogger("joust.menu")
PAGE_SIZE = 20
VERSION = "2.9.8g6a"
FUTURE = ("Public website access",)


def item_names(gear):
    return {slot: ITEMS[key].name for slot,key in gear.items() if key in ITEMS}


def horse_coat(horse):
    return ui_art.horse_coat({**horse["details"], "breed":horse["breed"]})


def permitted(session,it,revision):
    return (session.owner == it.user.id and session.policy.permits(it.guild_id,it.user.id)
            and session.revision == revision)


def safe_error(exc):
    if isinstance(exc,GameplayError):
        return str(exc)[:200]
    if isinstance(exc,ValueError):
        return "Invalid selection or account unavailable."
    LOG.warning("Hosted menu action failed (%s)",type(exc).__name__)
    return "Service error. Check your profile before retrying."


def page_rows(rows,page,size=PAGE_SIZE):
    last = max(0,(len(rows)-1)//size)
    page = min(max(0,page),last)
    return rows[page*size:(page+1)*size],page,last


@dataclass
class Session:
    policy: object
    store: object
    owner: int
    revision: int = 0
    reduced_motion: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def actor(self):
        return self.store.resolve_discord(self.owner).id

    def profile(self,actor):
        if self.store.knight_id(actor) is None:
            return None
        return self.store.profile(actor)

    def challenges(self,actor):
        with self.store.transaction() as conn:
            kid = self.store._knight(conn,actor)[0]
            return list(conn.execute("""SELECT c.id,ka.name,kb.name FROM challenges c
                JOIN knights ka ON ka.id=c.challenger_id JOIN knights kb ON kb.id=c.opponent_id
                WHERE (c.challenger_id=%s OR c.opponent_id=%s) AND c.status='pending'
                AND c.expires_at>clock_timestamp() ORDER BY c.created_at DESC LIMIT 25""",(kid,kid)))

    async def start(self,it):
        if not permitted(self,it,self.revision):
            await it.response.send_message("Private QA only.",ephemeral=True)
            return
        await it.response.defer(ephemeral=True,thinking=True)
        try:
            await self.show(it,"home",{})
        except Exception as exc:
            LOG.warning("Menu open failed (%s)",type(exc).__name__)
            await it.edit_original_response(content="Account or service unavailable. Reopen /lists menu when ready.",embed=None,view=None,attachments=[])

    async def show(self,it,page,state,notice=""):
        # A fresh view supersedes every previous control, including open modals.
        actor = await asyncio.to_thread(self.actor)
        profile = await asyncio.to_thread(self.profile,actor)
        rows = await asyncio.to_thread(self.challenges,actor) if page=="challenges" and profile else []
        detail = await asyncio.to_thread(self.store.challenge_view,actor,state["cid"]) if page=="challenge" and profile else None
        if page in ("tournaments","houses","circuit","champions"):
            detail = await asyncio.to_thread(self.store.circuit_view,actor)
        if page.startswith("admin"):
            detail=await asyncio.to_thread(self.store.admin_overview,actor)
            if page=="admin_players":
                detail=await asyncio.to_thread(self.store.admin_players,actor,state.get("after",0))
            elif page=="admin_player":
                detail=await asyncio.to_thread(self.store.inspect_player,actor,state["target"])
            elif page=="admin_invites":
                detail=await asyncio.to_thread(self.store.admin_invites,actor)
            elif page=="admin_resets":
                detail=await asyncio.to_thread(self.store.reset_queue,actor)
            elif page=="admin_audit":
                detail=await asyncio.to_thread(self.store.audit_recent,actor)
            elif page=="admin_health":
                detail=await asyncio.to_thread(self.store.diagnostics,actor)
        if profile:
            if page=="standards":
                detail=await asyncio.to_thread(self.store.standard,actor)
            elif page in ("titles","trophies"):
                detail=await asyncio.to_thread(self.store.honours,actor)
            elif page=="daily":
                detail=await asyncio.to_thread(self.store.daily,actor)
            elif page=="presets":
                detail=await asyncio.to_thread(self.store.presets,actor)
            elif page=="leaderboard":
                detail=await asyncio.to_thread(self.store.leaderboard,actor,state.get("category","wins"))
            elif page in ("chronicle","arena_champions","missions"):
                detail=await asyncio.to_thread(self.store.circuit_extras,actor)
        self.revision += 1
        view = Menu(self,self.revision,page,state,profile,rows,detail)
        embed = view.embed
        if notice:
            # Show the operation outcome first, before lengthy collections.
            embed.insert_field_at(0,name="Update",value=str(notice)[:500],inline=False)
            view.trim_embed()
        payload = None
        if view.art:
            try:
                if view.art.get("screen")=="title_gallery":
                    def gallery():
                        buf=io.BytesIO()
                        collection_image(**{k:v for k,v in view.art.items() if k!="screen"}).convert("RGB").save(buf,format="JPEG",quality=90)
                        return buf.getvalue()
                    payload=await asyncio.to_thread(gallery)
                else:
                    payload = await asyncio.to_thread(ui_art.render,**view.art)
            except Exception as exc:
                LOG.warning("Menu art unavailable (%s)",type(exc).__name__)
        attachments = []
        if payload and len(payload)<=7_500_000:
            attachments.append(discord.File(io.BytesIO(payload),filename="lists_menu.jpg"))
            embed.set_image(url="attachment://lists_menu.jpg")
        try:
            await it.edit_original_response(content=None,embed=embed,view=view,attachments=attachments)
        finally:
            for attachment in attachments:attachment.close()

    async def act(self,it,revision,page,state,operation=None):
        if not permitted(self,it,revision) or self.lock.locked():
            await it.response.send_message("This menu is busy, expired or belongs to another player. Reopen /lists menu if needed.",ephemeral=True)
            return
        async with self.lock:
            if not permitted(self,it,revision):
                await it.response.send_message("Menu expired.",ephemeral=True)
                return
            # Component and component-origin modal submissions update their
            # original message rather than sending another menu.
            await it.response.defer(thinking=False)
            self.revision += 1
            notice = ""
            if operation:
                try:
                    def invoke():
                        return operation(self.actor())
                    notice = await asyncio.to_thread(invoke) or ""
                except Exception as exc:
                    notice = safe_error(exc)
            from services.hosted_playback import Cinematic,play
            if isinstance(notice,Cinematic):
                self.revision += 1
                # Re-enable navigation only after the last saved pass.
                result_view=Menu(self,self.revision,"result",{"id":notice.journal["id"]},None)
                try:
                    await play(it,Cinematic(notice.journal,self.reduced_motion),view=result_view)
                except Exception as exc:
                    LOG.warning("Saved match presentation failed (%s)",type(exc).__name__)
                    await self.show(it,"home",{},"Match saved. Use /lists replay with ID "+str(notice.journal["id"]))
                return
            try:
                await self.show(it,page,state,notice)
            except Exception as exc:
                LOG.warning("Menu refresh failed (%s)",type(exc).__name__)
                await it.followup.send((notice+"\n" if notice else "")+"Reopen /lists menu to refresh your state.",ephemeral=True)


class Form(discord.ui.Modal):
    def __init__(self,view,title,fields,operation,page,state):
        super().__init__(title=title,timeout=180)
        self.menu,self.operation,self.page,self.state = view,operation,page,state
        self.fields = {}
        for key,label,placeholder,default,length in fields:
            control = discord.ui.TextInput(label=label,placeholder=placeholder,
                default=default,max_length=length,required=True)
            self.fields[key] = control
            self.add_item(control)

    async def on_submit(self,it):
        values = {k:str(v.value) for k,v in self.fields.items()}
        await self.menu.session.act(it,self.menu.revision,self.page,self.state,
            lambda actor:self.operation(actor,values))

    async def on_error(self,it,error):
        LOG.warning("Menu form failed (%s)",type(error).__name__)
        if not it.response.is_done():
            await it.response.send_message("Form unavailable. Reopen /lists menu.",ephemeral=True)


class Menu(discord.ui.View):
    def __init__(self,session,revision,page,state,profile,rows=(),detail=None):
        super().__init__(timeout=240)
        self.session,self.revision,self.page,self.state = session,revision,page,dict(state)
        self.profile,self.rows,self.detail = profile,rows,detail
        self.art = None
        self.embed = discord.Embed(title="The Grand Lists",colour=0xB78B48)
        self.embed.set_footer(text="Private hosted QA • "+VERSION)
        self.build()
        self.trim_embed()

    def trim_embed(self):
        # Discord rejects empty fields and oversized aggregate embeds. Keep
        # the underlying records intact; long collections have their own pages.
        self.embed.title=(self.embed.title or "The Grand Lists")[:256]
        remaining=5500-len(self.embed.title)-len(self.embed.footer.text or "")
        self.embed.description=(self.embed.description or "")[:min(4000,remaining)] or None
        remaining-=len(self.embed.description or "")
        fields=list(self.embed.fields)
        self.embed.clear_fields()
        for f in fields[:25]:
            name=(f.name or "Details")[:256]
            if remaining<len(name)+1:break
            value=(f.value or "None")[:min(1024,remaining-len(name))]
            self.embed.add_field(name=name,value=value,inline=f.inline)
            remaining-=len(name)+len(value)

    async def interaction_check(self,it):
        if permitted(self.session,it,self.revision) and not self.session.lock.locked():
            return True
        await it.response.send_message("This menu is busy, expired or not yours.",ephemeral=True)
        return False

    async def on_error(self,it,error,item):
        LOG.warning("Menu control failed (%s)",type(error).__name__)
        if not it.response.is_done():
            await it.response.send_message("Menu unavailable. Reopen /lists menu.",ephemeral=True)

    def button(self,label,page=None,state=None,operation=None,*,row=3,style=discord.ButtonStyle.secondary,disabled=False):
        control = discord.ui.Button(label=label,row=row,style=style,disabled=disabled)
        async def callback(it):
            await self.session.act(it,self.revision,page or self.page,self.state if state is None else state,operation)
        control.callback = callback
        self.add_item(control)

    def form(self,label,title,fields,operation,page,state,*,row=2):
        control = discord.ui.Button(label=label,row=row,style=discord.ButtonStyle.primary)
        async def callback(it):
            if not permitted(self.session,it,self.revision) or self.session.lock.locked():
                await it.response.send_message("Menu expired.",ephemeral=True)
                return
            await it.response.send_modal(Form(self,title,fields,operation,page,state))
        control.callback = callback
        self.add_item(control)

    def select(self,label,options,action,*,row=0):
        if not options:
            return
        control = discord.ui.Select(placeholder=label,options=[
            discord.SelectOption(label=str(name)[:100],value=str(key),description=str(desc)[:100] or None)
            for name,key,desc in options],row=row)
        async def callback(it):
            # Read this component's selected value synchronously before yielding.
            page,state,operation = action(control.values[0])
            await self.session.act(it,self.revision,page,state,operation)
        control.callback = callback
        self.add_item(control)

    def text(self,title,description):
        self.embed.title = title
        self.embed.description = description[:4000]

    def home(self):
        self.button("Main Menu","home",{},row=4,style=discord.ButtonStyle.success)

    def go(self,page,**state):
        return page,state,None

    def pager(self,page,last):
        self.button("Previous",state={**self.state,"page":page-1},row=3,disabled=page==0)
        self.button("Next",state={**self.state,"page":page+1},row=3,disabled=page==last)

    def create_form(self,horse=False):
        from services.hosted_discord import allocation
        fields = [("name","Name","Your character name",None,24)]
        if horse:
            fields.append(("breed","Breed","Courser, Destrier, Rouncey, Palfrey, Charger",None,28))
        fields.append(("stats","Speed, stamina, power, obedience, courage" if horse else "Str, control, end, agility, resolve, tactics",
                       "5,5,5,5,4" if horse else "4,4,3,3,3,3",None,100))
        def create(actor,values):
            if horse:
                self.session.store.create_horse(actor,values["name"],values["breed"],allocation(values["stats"],HORSE_STATS))
                return "Horse created. Select it in the stable to bind."
            self.session.store.create_knight(actor,values["name"],allocation(values["stats"],STATS))
            return "Knight created."
        self.form("Create horse" if horse else "Create knight","Create your horse" if horse else "Create your knight",
                  fields,create,"stable" if horse else "knight",{})

    def build(self):
        p,s,store = self.profile,self.state,self.session.store
        if self.page=="home":
            self.text("🏰 The Grand Lists — Main Menu",
                ("Welcome, "+p["name"]+f". Gold: **{p['gold']}** • Yard XP: **{p['xp']}**"
                 if p else "Welcome, rider. Create your knight before entering the Lists.")
                +"\nChoose a section below. Progress is shared with the future website.")
            pages = [("Knight","knight"),("Royal Stables","stable"),("Equipment","gear"),("Shop","shop"),
                ("Arenas","arenas"),("Training Yard","training"),("Challenges","challenges"),
                ("Infirmary","injuries"),("Match replay","replay"),("Account","account"),("Tournaments","tournaments"),("Noble Houses","houses"),("Grand Circuit","circuit"),("Honours","titles"),("Daily goals","daily"),("Presets","presets"),("Leaderboards","leaderboard"),("Coming soon","future")]
            for i,(label,page) in enumerate(pages):
                self.button(label,page,{},row=i//5)
            def toggle(actor):
                self.session.reduced_motion = not self.session.reduced_motion
                return "Reduced motion "+("enabled." if self.session.reduced_motion else "disabled.")
            self.button("Motion: reduced" if self.session.reduced_motion else "Motion: animated","home",{},toggle,row=3)
            self.art = {"screen":"arena","arena":"royal_lists"}
            return
        self.home()
        if self.page.startswith("admin"):
            self.admin_page()
            return
        if self.page=="result":
            self.button("Replay match","result",s,lambda actor:self.result_notice(store.replay(actor,s["id"])),row=2)
            return
        if self.page=="future":
            self.text("Under development","\n".join("• "+name for name in FUTURE)+"\nThese features are not yet available in hosted QA.")
            self.art = {"screen":"tournament"}
            return
        if self.page in ("tournaments","houses","circuit","champions"):
            self.circuit_page()
            return
        if self.page=="tournament_cancel":
            self.text("Cancel tournament?","Only events without a completed bout may be cancelled.")
            self.button("Confirm cancellation","tournaments",{},lambda actor:store.cancel_event(actor,s["event"]) or "Event cancelled.",row=2)
            self.button("Back","tournaments",{},row=3)
            return
        if self.page=="account":
            self.text("Account","Your verified Discord identity maps to one permanent account.\nUse /lists link_web to request a private website linking token. Use /lists request_reset for verified recovery. Website endpoints are not open yet. Administrators use /lists admin.")
            return
        if self.page=="arenas":
            arena = s.get("arena","royal_lists")
            self.text("Arenas",ARENAS[arena].name)
            self.art = {"screen":"arena","arena":arena}
            self.select("Choose arena",[(a.name,k,"") for k,a in ARENAS.items()],lambda v:self.go("arenas",arena=v))
            return
        if self.page=="knight":
            self.art = {"screen":"knight"}
            if not p:
                self.text("Knight's Quarters","Allocate exactly 20 points across six attributes (1–8 each).")
                self.create_form()
            else:
                self.text(p["name"],"\n".join(f"**{key.title()}**: {p['stats'][key]}" for key in STATS)
                          +f"\nGold: {p['gold']} • Yard XP: {p['xp']}")
                self.art["equipped"] = item_names(p["equipment"])
                self.button("Equipment","gear",{},row=2)
                self.button("Royal Stables","stable",{},row=2)
                self.button("Standards","standards",{},row=2)
                from services.hosted_discord import allocation
                self.form("Reallocate stats","Reallocate knight stats",[("stats","20 points; 1–8 each","Strength, control, endurance, agility, resolve, tactics",",".join(str(p["stats"][k]) for k in STATS),100)],
                    lambda actor,v:store.respec(actor,allocation(v["stats"],STATS)) or "Stats updated; 14-day cooldown.","knight",{},row=3)
            return
        if not p:
            self.text("Create a knight first","You need a knight to enter this section.")
            self.button("Knight's Quarters","knight",{},row=2)
            return
        if self.page=="standards":
            d=self.detail or {"choices":{},"selected":"none"}
            self.text("Progression Standards","Original honorary text standards, separate from achievement banners.")
            for key,v in d["choices"].items():
                self.embed.add_field(name=v["name"],value=f"{v['progress']}/{v['required']}"+(" • selected" if key==d["selected"] else ""),inline=False)
            self.select("Equip an earned standard",[(v["name"],k,"") for k,v in d["choices"].items() if v["earned"]],
                lambda v:("standards",{},lambda actor:store.standard(actor,v) and "Standard updated."))
            return
        if self.page in ("titles","trophies","daily","presets","leaderboard","chronicle","arena_champions","missions"):
            self.honours_page()
            return
        if self.page=="stable":
            horses,page,last = page_rows(p["horses"],s.get("page",0))
            self.text("Royal Stables",f"{len(p['horses'])} owned horses. Select a horse to inspect it.")
            self.select("Choose horse",[(h["name"],h["id"],h["breed"]+(" • bound" if h["id"]==p["horse_id"] else "")) for h in horses],
                lambda v:self.go("horse",horse=int(v)))
            self.create_form(True)
            self.pager(page,last)
            return
        if self.page=="horse":
            horse = next((h for h in p["horses"] if h["id"]==s.get("horse")),None)
            if not horse:
                self.text("Horse unavailable","Return to the stable.")
                self.button("Stable","stable",{},row=2)
                return
            hid = horse["id"]
            self.text(horse["name"],horse["breed"]+" • "+horse_coat(horse).title()+"\n"+
                "\n".join(f"**{k.title()}**: {horse['details']['stats'][k]}" for k in HORSE_STATS))
            self.art = {"screen":"horse","coat":horse_coat(horse),"equipped":item_names(horse["details"].get("gear",{}))}
            self.select("Choose coat",[(c.title(),c,"Appearance only") for c in sorted(ui_art.COATS)],
                lambda v:("horse",s,lambda actor:store.set_coat(actor,hid,v) or "Appearance updated."))
            self.button("Bind horse","horse",s,lambda actor:store.bind_horse(actor,hid) or "Horse bound.",row=2,disabled=p["horse_id"]==hid)
            self.button("Horse equipment","gear",{"horse":hid},row=2)
            bond = horse.get("bond",{})
            self.embed.add_field(name="Bond",value=f"{bond.get('score',0)}/100 — {bond.get('rank','New Bond')}\n+1 obedience at 40 bond; +3 grooming/day, +2 per completed joust.",inline=False)
            self.button("Groom horse","horse",s,lambda actor:f"Groomed. Bond: {store.groom(actor,hid)['score']}/100.",row=3,disabled=not bond.get("can_groom",True))
            self.button("Stable","stable",{},row=3)
            return
        if self.page in ("gear","shop"):
            shop = self.page=="shop"
            slots = list(STARTER)
            selected = s.get("slot")
            chosen = s.get("key")
            hid = s.get("horse",p["horse_id"])
            horse = next((h for h in p["horses"] if h["id"]==hid),None)
            if not shop and selected in HORSE_SLOTS and horse:
                self.art = {"screen":"horse","coat":horse_coat(horse),"equipped":item_names(horse["details"].get("gear",{})),"focus":selected}
            else:
                self.art = {"screen":"shop" if shop else "knight"}
                if not shop:
                    self.art.update(equipped=item_names(p["equipment"]),focus=selected)
            self.text("Armoury Shop" if shop else "Equipment",f"Gold: **{p['gold']}**. Select a category, then an item. Purchases never auto-equip.")
            self.select("Equipment category",[(k.title(),k,"") for k in slots],
                lambda v:self.go(self.page,slot=v,horse=hid),row=0)
            options = [(i.name,k,("Owned" if k in p["unlocks"] else f"{UNLOCKS[k][3]} gold" if k in UNLOCKS else "Available"))
                for k,i in ITEMS.items() if i.slot==selected and (not shop or k in UNLOCKS)]
            self.select("Choose item",options[:25],lambda v:self.go(self.page,slot=selected,horse=hid,key=v),row=1)
            if chosen in ITEMS and ITEMS[chosen].slot==selected:
                item = ITEMS[chosen]
                info = item.description
                if chosen in UNLOCKS:
                    _,metric,needed,cost = UNLOCKS[chosen]
                    info += f"\nRequires {needed} {metric.replace('_',' ')}; costs {cost} gold."
                self.embed.add_field(name=item.name,value=info,inline=False)
                if shop and chosen in UNLOCKS:
                    self.button("Buy item","shop",s,lambda actor:f"Purchased. Gold remaining: {store.buy_equipment(actor,chosen)}",row=2,
                                style=discord.ButtonStyle.primary,disabled=chosen in p["unlocks"])
                elif not shop:
                    self.button("Equip item","gear",s,lambda actor:store.equip(actor,selected,chosen,horse=hid if selected in HORSE_SLOTS else None) or "Equipment updated.",row=2,
                                disabled=(chosen in UNLOCKS and chosen not in p["unlocks"]) or (selected in HORSE_SLOTS and horse is None))
            self.button("Equipment" if shop else "Visit shop","gear" if shop else "shop",{},row=3)
            return
        if self.page=="injuries":
            self.text("Infirmary",f"Gold: **{p['gold']}**. Choose an active injury and doctor. Treatments can fail; minimum natural recovery is three hours.")
            self.art={"screen":"injury"}
            wounds=[w for w in p["injuries"] if "id" in w]
            chosen=next((w for w in wounds if w["id"]==s.get("injury")),None)
            self.embed.add_field(name="Active injuries",value=("\n".join(f"{w['key'].replace('_',' ').title()} ({w['details'].get('severity','unknown')}) — {w['recovers_at']}" for w in wounds) or "None")[:1000],inline=False)
            self.select("Choose injury",[(w["key"].replace("_"," ").title(),w["id"],w["recovers_at"]) for w in wounds[:25]],
                lambda v:self.go("injuries",injury=int(v)),row=0)
            if chosen:
                self.select("Choose doctor",[(v["name"],k,f"{v['cost']} gold; up to {v['hours']}h recovery reduction") for k,v in TREATMENTS.items()],
                    lambda v:self.go("injuries",injury=chosen["id"],provider=v),row=1)
                provider=s.get("provider")
                if provider in TREATMENTS:
                    tier=TREATMENTS[provider]
                    token=uuid4()
                    self.embed.add_field(name=tier["name"],value=f"{tier['cost']} gold • {tier['failure']}% failure risk • up to {tier['hours']}h reduction. Gold is spent even if treatment fails.",inline=False)
                    def treat(actor):
                        result=store.treat(actor,chosen["id"],provider,token)
                        return f"{'Treatment successful' if result['success'] else 'Treatment failed'}. {result['hours_reduced']:.1f}h reduced; {result['gold']} gold remains." + (" One-bout relief ready." if result["support_ready"] else "")
                    self.button("Confirm treatment","injuries",{},treat,row=2,style=discord.ButtonStyle.primary,disabled=p["gold"]<tier["cost"])
            if p.get("support_ready"):
                self.embed.add_field(name="Relief",value="One eligible competitive bout within 24 hours; no stacking.",inline=False)
            return
        if self.page=="drills":
            status=p.get("drills",{"mastery":0,"available":list(DRILLS),"completed":0})
            self.text("Specialist Training",f"Mastery: **{status['mastery']}** • {status['completed']}/4 attempted today (UTC). Cosmetic mastery only.")
            self.art={"screen":"arena","arena":"royal_lists"}
            for key,(label,ks,hs,target,desc) in DRILLS.items():
                self.embed.add_field(name=label,value=f"{desc} Target {target}: {ks} + {hs} + d20.",inline=False)
                def run(actor,k=key):
                    result=store.run_drill(actor,k)
                    return f"{result['name']}: {result['score']}/{result['target']} — {'Success' if result['success'] else 'Failed'}. Mastery {result['mastery']}."
                self.button(label,"drills",{},run,row=2,disabled=key not in status["available"] or not p["horse_id"])
            self.button("Training Yard","training",{},row=3)
            return
        if self.page=="training":
            arena=s.get("arena","royal_lists")
            npc=s.get("npc",OPPONENTS[0].key)
            self.text("Training Yard","Choose a trainer and arena. 3 yard XP per bout, 30 XP/day, no gold. 120-second cooldown; injuries possible.")
            self.art={"screen":"arena","arena":arena}
            self.select("Trainer",[(n.name,n.key,f"Level {n.level} • {n.title}") for n in OPPONENTS],lambda v:self.go("training",arena=arena,npc=v),row=0)
            self.select("Arena",[(a.name,k,"") for k,a in ARENAS.items()],lambda v:self.go("training",arena=v,npc=npc),row=1)
            self.embed.add_field(name="Selected",value=f"{next(n.name for n in OPPONENTS if n.key==npc)} — {ARENAS[arena].name}")
            self.tactic_form("Train with tactics","training",s,lambda actor,plan:self.result_notice(store.train(actor,npc,arena,plan)))
            self.button("Specialist drills","drills",{},row=3)
            return
        if self.page=="challenges":
            self.text("Jousting Lists","Issue a challenge or open a pending challenge. Both riders must lock private tactics before the opponent accepts.")
            self.select("Pending challenges",[(f"{a} vs {b}",cid,"") for cid,a,b in self.rows],lambda v:self.go("challenge",cid=v))
            self.button("New challenge","new_challenge",{},row=2)
            self.button("Refresh","challenges",{},row=2)
            return
        if self.page=="new_challenge":
            arena = s.get("arena","royal_lists")
            target = s.get("target")
            self.text("Issue a challenge",f"Arena: {ARENAS[arena].name}\nOpponent: {s.get('target_name','Not selected')}")
            self.art={"screen":"arena","arena":arena}
            picker=discord.ui.UserSelect(placeholder="Choose an approved QA opponent",row=0)
            async def pick(it):
                member=picker.values[0]
                if member.bot or member.id==self.session.owner or not self.session.policy.permits(it.guild_id,member.id):
                    await it.response.send_message("Choose another approved QA member.",ephemeral=True)
                    return
                await self.session.act(it,self.revision,"new_challenge",{**s,"target":member.id,"target_name":member.display_name if isinstance(member,discord.Member) else member.name})
            picker.callback=pick
            self.add_item(picker)
            self.select("Arena",[(a.name,k,"") for k,a in ARENAS.items()],lambda v:("new_challenge",{**s,"arena":v},None),row=1)
            def issue(actor):
                if not self.session.policy.permits(self.session.policy.guild,target):
                    raise GameplayError("Opponent unavailable.")
                account=store.resolve_discord(target).id
                cid=store.create_challenge(actor,account,arena)
                return "Challenge issued: "+str(cid)+". Both riders can open it from their challenges menu."
            self.button("Issue challenge","challenges",{},issue,row=2,style=discord.ButtonStyle.primary,disabled=target is None)
            self.button("Back","challenges",{},row=3)
            return
        if self.page=="challenge":
            d=self.detail
            self.text("Challenge",f"{ARENAS[d['arena']].name} • {d['status'].title()}\nRed locked: {d['locked_a']} • Blue locked: {d['locked_b']}\nYour tactics: "+("locked" if d["your_plan"] else "not selected"))
            self.art={"screen":"arena","arena":d["arena"]}
            if d["status"]=="pending":
                if not d["your_plan"]:
                    self.tactic_form("Lock private tactics","challenge",s,lambda actor,plan:store.lock_tactics(actor,s["cid"],plan) or "Tactics locked.")
                self.button("Accept","challenges",{},lambda actor:self.result_notice(store.accept(actor,s["cid"])),row=3,style=discord.ButtonStyle.primary,
                    disabled=d["your_seat"]!="b" or not (d["locked_a"] and d["locked_b"]))
                self.button("Decline","challenges",{},lambda actor:store.decline(actor,s["cid"]) or "Challenge closed.",row=3)
            self.button("Refresh","challenge",s,row=3)
            self.button("Back","challenges",{},row=3)
            return
        if self.page=="replay":
            self.text("Match Replay","Enter a match ID from a completed joust. Only your own recorded matches can be retrieved.")
            self.form("Find match","Replay a saved match",[("id","Match ID","UUID from match recap",None,36)],
                lambda actor,values:self.result_notice(store.replay(actor,values["id"])),"replay",{})
            return
        self.text("Unavailable","Return to the main menu.")

    def admin_page(self):
        d=self.detail
        s=self.state
        store=self.session.store
        self.text("Royal Administration","Private administrator controls. Keep invitation and reset tokens private.")
        if self.page!="admin":self.button("Administration","admin",{},row=4)
        if self.page=="admin":
            for k in ("accounts","knights","matches","pending_resets","suspended","schema"):
                self.embed.add_field(name=k.replace("_"," ").title(),value=str(d[k]))
            for j,(label,page) in enumerate((("Players","admin_players"),("Invitations","admin_invites"),("Password resets","admin_resets"),("Audit history","admin_audit"),("Diagnostics","admin_health"),("Tournaments","tournaments"))):
                self.button(label,page,{},row=j//4)
        elif self.page=="admin_players":
            self.select("Choose account",[(f"#{v['id']} {v['player_id'] or v['knight'] or 'Discord account'}",v["id"],v["status"]+" • "+v["role"]) for v in d],lambda v:self.go("admin_player",target=int(v)))
            self.button("First page","admin_players",{},row=2)
            self.button("Next page","admin_players",{"after":d[-1]["id"] if d else 0},row=2,disabled=len(d)<20)
        elif self.page=="admin_player":
            for k,v in d.items():
                self.embed.add_field(name=k.replace("_"," ").title(),value=str(v) if v is not None else "—")
            if d["role"]!="admin":
                self.form("Suspend" if d["status"]=="active" else "Reactivate","Confirm account status",[("confirm","Type CONFIRM","CONFIRM",None,7)],
                    lambda actor,v:self.confirm(v,lambda:store.set_suspended(actor,d["id"],d["status"]=="active")),"admin_player",s)
                self.form("Revoke access tokens","Confirm token revocation",[("confirm","Type CONFIRM","CONFIRM",None,7)],
                    lambda actor,v:self.confirm(v,lambda:store.revoke_access(actor,d["id"])),"admin_player",s,row=3)
        elif self.page=="admin_invites":
            self.text("Single-use invitations","Seven-day expiry. Website registration remains locked; issue live invitations only when the website is ready.")
            self.form("Issue invitation","Create invitation",[("ref","Unique recipient reference","Private nickname or reference",None,200)],
                lambda actor,v:"Copy privately now: "+store.issue_invite(actor,v["ref"]),"admin_invites",{})
            for v in d[:8]:
                self.embed.add_field(name=v["recipient"][:80],value=f"{v['state']} • {v['ref']}\n{v['expires']}",inline=False)
            self.form("Revoke invitation","Revoke unused invitation",[("ref","Invitation reference UUID","Copy from list",None,36)],
                lambda actor,v:store.revoke_invite_ref(actor,v["ref"]) or "Invitation revoked.","admin_invites",{},row=3)
        elif self.page=="admin_resets":
            self.text("Password recovery","Approve only after independently confirming the player's identity. Reset token expires after 30 minutes.")
            for v in d[:10]:
                self.embed.add_field(name=f"Request #{v['id']}: {v['player_id']}",value=f"Account #{v['account']} • {v['requested']}",inline=False)
            def approve(actor,v):
                if v["confirm"]!="VERIFIED":raise GameplayError("Identity confirmation required.")
                token=store.decide_reset(actor,int(v["id"]),True,identity_verified=True)
                return "Send privately to verified player: "+token
            self.form("Approve reset","Approve verified recovery",[("id","Request number","1",None,19),("confirm","Type VERIFIED after identity check","VERIFIED",None,8)],approve,"admin_resets",{})
            self.form("Deny reset","Deny password reset",[("id","Request number","1",None,19)],
                lambda actor,v:store.decide_reset(actor,int(v["id"]),False) or "Request denied.","admin_resets",{},row=3)
        elif self.page=="admin_audit":
            self.text("Administrator Audit","\n".join(f"{v['at'][:19]} • {v['action']} • #{v['actor']} → #{v['subject']}" for v in d) or "No events yet.")
        else:
            self.text("Service Diagnostics","Current database and local artwork audit. Database maintenance is restricted to the offline operator.")
            for k,v in d.items():self.embed.add_field(name=k.replace("_"," ").title(),value=str(v))

    @staticmethod
    def confirm(values,operation):
        if values["confirm"]!="CONFIRM":raise GameplayError("Confirmation required.")
        operation()
        return "Administrative action completed."

    def honours_page(self):
        d=self.detail
        s=self.state
        store=self.session.store
        if self.page=="titles":
            d=d or {"titles":{},"equipped":None}
            titles=d["titles"]
            rows,page,last=page_rows(list(titles.items()),s.get("page",0))
            chosen=s.get("key")
            entry=titles.get(chosen)
            self.text("Royal Standard Gallery",f"{sum(v['earned'] for v in titles.values())}/{len(titles)} titles earned. Select a title to inspect its banner.")
            self.art={"screen":"title_gallery","banner_key":d["equipped"],"preview_key":chosen,"preview_locked":bool(entry and not entry["earned"])}
            self.select("Choose title",[(v["name"],k,f"{v['progress']}/{v['required']}"+(" • earned" if v["earned"] else "")) for k,v in rows],lambda v:self.go("titles",key=v,page=page))
            if entry:
                self.embed.add_field(name=entry["name"],value=f"{entry['description']} — {entry['progress']}/{entry['required']}",inline=False)
                self.button("Equip banner","titles",s,lambda actor:store.equip_title(actor,chosen) or "Title equipped.",row=2,disabled=not entry["earned"])
            self.button("Remove banner","titles",s,lambda actor:store.equip_title(actor,None) or "Banner removed.",row=2,disabled=d["equipped"] is None)
            self.pager(page,last)
            self.button("Trophies","trophies",{},row=3)
        elif self.page=="trophies":
            self.art={"screen":"trophy_cabinet"}
            trophies=(d or {}).get("trophies",{})
            self.text("Trophy Cabinet",f"{sum(v['earned'] for v in trophies.values())}/{len(trophies)} earned. Trophies are honorary, not equippable.")
            for v in trophies.values():
                self.embed.add_field(name=("🏆 " if v["earned"] else "🔒 ")+v["name"],value=f"{v['description']} ({v['progress']}/{v['required']})",inline=False)
            self.button("Titles","titles",{},row=3)
        elif self.page=="daily":
            d=d or {"date":"","renown":0,"goals":{}}
            self.text("Daily Objectives",f"UTC day: {d['date']} • Lifetime cosmetic renown: **{d['renown']}**")
            self.art={"screen":"arena","arena":d.get("arena_key","royal_lists")}
            for key,v in d["goals"].items():
                status="Claimed" if v["claimed"] else "Ready" if v["earned"] else "Incomplete"
                self.embed.add_field(name=v["name"],value=f"{v['renown']} renown • {status}",inline=False)
                self.button("Claim "+key,"daily",{},lambda actor,k=key:f"Renown: {store.claim_goal(actor,k)['renown']}",row=2,disabled=v["claimed"] or not v["earned"])
        elif self.page=="presets":
            d=d or {}
            chosen=s.get("name","balanced")
            self.text("Equipment Presets","Save your current gear, bound horse and tactics. A preset can only be applied to its original bound horse.")
            self.art={"screen":"knight","equipped":item_names(self.profile["equipment"])}
            self.select("Choose preset",[(label,k,"Saved" if k in d else "Empty") for k,label in PRESETS.items()],lambda v:self.go("presets",name=v))
            self.embed.add_field(name=PRESETS[chosen],value=f"Saved for horse #{d[chosen]['horse_id']}" if chosen in d else "Empty slot")
            for action in ("save","apply","delete"):
                self.button(action.title(),"presets",s,lambda actor,a=action:store.preset_action(actor,chosen,a) or "Preset updated.",row=2,
                    disabled=(action!="save" and chosen not in d) or (action=="save" and not self.profile["horse_id"]) or (action=="apply" and chosen in d and d[chosen]["horse_id"]!=self.profile["horse_id"]))
        elif self.page=="leaderboard":
            category=s.get("category","wins")
            self.text(CATEGORIES[category],"Verified competitive and tournament records only.\n"+"\n".join(f"{i+1}. {v['name']} — {v['detail']}" for i,v in enumerate(d or [])))
            self.select("Category",[(label,k,"") for k,label in CATEGORIES.items()],lambda v:self.go("leaderboard",category=v))
        elif self.page=="chronicle":
            self.text("Grand Circuit Chronicle","Verified tournament headlines.")
            for item in (d or {}).get("chronicle",[]):
                # Legacy headline bodies contain Discord mentions; hosted IDs
                # are internal knight IDs, never Discord mention targets.
                import re
                body=re.sub(r"<@(\d+)>",r"Knight #\1",item["body"])
                self.embed.add_field(name=item["title"],value=item["day"]+" — "+body,inline=False)
        elif self.page=="arena_champions":
            self.text("Arena Champions","Minimum three verified tournament victories at an arena.")
            for key,entries in (d or {}).get("arenas",{}).items():
                self.embed.add_field(name=ARENAS[key].name,value="\n".join(f"Knight #{v['id']} — {v['wins']} wins" for v in entries) or "No qualifier",inline=False)
        else:
            mission=(d or {}).get("missions")
            self.text("House Missions","Honorary daily cooperative goals. No claimable gold or combat bonuses.")
            if not mission:
                self.embed.add_field(name="Membership",value="Join a Noble House first.")
            else:
                for key in ("rival_bouts","team_turnout","rival_victories"):
                    v=mission[key]
                    self.embed.add_field(name=key.replace("_"," ").title(),value=f"{v['progress']}/{v['goal']}"+(" ✓" if v["complete"] else ""),inline=False)

    def circuit_page(self):
        d=self.detail or {"event":None,"houses":[],"names":{},"kid":None,"admin":False,"standings":[],"champions":[]}
        store=self.session.store
        kid=d["kid"]
        names=d["names"]
        name=lambda k:names.get(k,f"Knight #{k}")
        if self.page=="tournaments":
            self.art={"screen":"tournament"}
            self.text("Tournament Hall","Joining consents to admin-run bouts using saved preferred tactics. Injuries, gear and competitive rewards apply.")
            self.button("Champions Hall","champions",{},row=3)
            self.button("Grand Circuit","circuit",{},row=3)
            if kid:
                self.tactic_form("Preferred tactics","tournaments",{},lambda actor,plan:store.set_tactics(actor,plan) or "Tournament tactics saved.")
            e=d["event"]
            if not e:
                if d["admin"]:
                    fields=[("name","Event name","King's Cup",None,50),("size","Size: 4 or 8","4","4",1),
                        ("format","knockout or league","knockout","knockout",8),("seeding","random or ranked","random","random",6),
                        ("checkin","Check-in required: yes or no","no","no",3)]
                    def create(actor,v):
                        fmt={"knockout":"single_elimination","league":"round_robin"}.get(v["format"].lower())
                        if v["checkin"].lower() not in ("yes","no"):raise GameplayError("Use yes or no for check-in.")
                        store.create_event(actor,v["name"],int(v["size"]),fmt,v["seeding"].lower(),v["checkin"].lower()=="yes")
                        return "Tournament created."
                    self.form("Create event","Create tournament",fields,create,"tournaments",{})
                self.embed.add_field(name="Status",value="No active event.")
                return
            eid=e["id"]
            self.embed.add_field(name=e["name"],value=f"{e['status'].title()} • {len(e['entrants'])}/{e['size']} riders • {e['format'].replace('_',' ')}",inline=False)
            if e["entrants"]:
                self.embed.add_field(name="Entrants",value=" · ".join(name(k)+(" ✓" if k in e["checked_in"] else "") for k in e["entrants"]),inline=False)
            if e["status"]=="registration":
                for label,action,disabled in (("Join","join",kid is None or kid in e["entrants"] or len(e["entrants"])>=e["size"]),("Withdraw","leave",kid not in e["entrants"]),("Check in","checkin",not e["require_checkin"] or kid not in e["entrants"] or kid in e["checked_in"])):
                    self.button(label,"tournaments",{},lambda actor,a=action:store.registration(actor,eid,a) or "Registration updated.",row=1,disabled=disabled)
                if d["admin"]:self.button("Start","tournaments",{},lambda actor:store.start_event(actor,eid) or "Event started.",row=2,disabled=len(e["entrants"])!=e["size"] or (e["require_checkin"] and set(e["checked_in"])!=set(e["entrants"])))
            else:
                lines=[f"R{i+1}.{j+1}: {name(p['a']) if p['a'] else 'TBD'} vs {name(p['b']) if p['b'] else 'TBD'}"+(f" — {name(p['winner'])} advances" if p["winner"] else "") for i,rnd in enumerate(e["rounds"]) for j,p in enumerate(rnd)]
                # A league has up to 28 fixtures; paginate instead of truncating.
                part,page,last=page_rows(lines,self.state.get("page",0),size=8)
                self.embed.add_field(name=f"Bracket / fixtures ({page+1}/{last+1})",value="\n".join(part) or "No fixtures",inline=False)
                ready=pending(e)
                if ready and d["admin"]:
                    self.button("Run next bout","tournaments",{},lambda actor:self.result_notice(store.next_bout(actor,eid,ready["match"]["id"])),row=2)
                self.pager(page,last)
            if d["admin"] and not any(p["status"]=="complete" for rnd in e["rounds"] for p in rnd):
                self.button("Cancel event","tournament_cancel",{"event":eid},row=2)
            return
        if self.page=="houses":
            self.text("Noble Houses","Honorary Houses. One membership per knight, maximum 12 Houses and 50 members each.")
            self.button("House missions","missions",{},row=3)
            self.art={"screen":"tournament"}
            mine=next((h for h in d["houses"] if any(m["id"]==kid for m in h["members"])),None)
            selected=next((h for h in d["houses"] if h["id"]==self.state.get("house")),None)
            self.select("Inspect House",[(h["name"],h["id"],f"{len(h['members'])} members") for h in d["houses"]],lambda v:self.go("houses",house=int(v)))
            if selected:
                self.embed.add_field(name=selected["name"],value=f"Captain: {name(selected['captain'])} • {len(selected['members'])} members\n"+" · ".join(m["name"] for m in selected["members"])[:800],inline=False)
                if kid and not mine:self.button("Join House","houses",{},lambda actor:store.house_action(actor,"join",selected["id"]) or "Joined House.",row=2)
            if kid and not mine:
                self.form("Found House","Found a Noble House",[("name","House name","House of the Lion",None,32)],
                    lambda actor,v:store.house_action(actor,"create",v["name"]) or "House founded.","houses",{},row=2)
            if mine:
                self.embed.add_field(name="Your House",value=mine["name"])
                self.button("Leave House","houses",{},lambda actor:store.house_action(actor,"leave") or "House left.",row=2)
                if mine["captain"]==kid and len(mine["members"])>1:
                    self.form("Transfer captain","Transfer captaincy",[("id","Member knight ID","See roster IDs",None,19)],
                        lambda actor,v:store.house_action(actor,"transfer",int(v["id"])) or "Captaincy transferred.","houses",{},row=2)
                    self.embed.add_field(name="Member IDs",value=" · ".join(f"{m['name']} #{m['id']}" for m in mine["members"])[:1000],inline=False)
            return
        if self.page=="champions":
            self.art={"screen":"trophy_cabinet"}
            self.text("Hall of Champions","\n".join(f"{a['name']} — {name(a['champion'])} ({a['date']})" for a in d["champions"]) or "No verified champions yet.")
            self.button("Tournament Hall","tournaments",{},row=3)
            return
        self.art={"screen":"tournament"}
        self.text("Grand Circuit","42-day seasons. Verified tournament bouts only; no additional gold or power.")
        self.button("Chronicle","chronicle",{},row=3)
        self.button("Arena champions","arena_champions",{},row=3)
        self.embed.add_field(name="Rider standings",value="\n".join(f"{i+1}. {a['name']} — {a['points']} pts" for i,a in enumerate(d["standings"][:10])) or "No results yet.",inline=False)
        self.embed.add_field(name="House standings",value="\n".join(f"{i+1}. {a['name']} — {a['points']} pts" for i,a in enumerate(d.get("house_standings",[])[:10])) or "No results yet.",inline=False)
        self.button("Champions Hall","champions",{},row=3)

    @staticmethod
    def result_notice(journal):
        from services.hosted_playback import Cinematic
        return Cinematic(journal)

    def tactic_form(self,label,page,state,operation):
        def submit(actor,values):
            advanced=[v.strip().lower() for v in values["advanced"].split(",")]
            if len(advanced)!=3:
                raise GameplayError("Enter guard, charge and lance control.")
            plan=TacticPlan(values["style"].strip().lower(),values["target"].strip().lower(),
                values["move"].strip().lower(),*advanced)
            return operation(actor,plan)
        self.embed.add_field(name="Tactical options",value="Style: "+", ".join(STYLES)+"\nTarget: "+", ".join(TARGETS)+"\nMove: "+", ".join(MOVES)+"\nGuard: "+", ".join(GUARDS)+"\nCharge: "+", ".join(CHARGE_INTENSITIES)+"\nLance: "+", ".join(LANCE_CONTROLS),inline=False)
        self.form(label,"Choose private tactics",[
            ("style","Style: cautious / balanced / aggressive","balanced","balanced",20),
            ("target","Target: shield / lance / rider","shield","shield",20),
            ("move","Manoeuvre (use none for no move)","precision_strike, shield_brace, etc.","none",30),
            ("advanced","Guard, charge, lance control","square, balanced, balanced","square, balanced, balanced",80),
        ],submit,page,state,row=2)
