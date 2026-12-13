"""Invitation-only HTTP adapter. Public guide remains read-only.
Explicit QA activation, exact origin, bounded forms and single-process throttling.
Tokens are never placed in HTTP query strings; invitation links use fragments.
"""
from collections import OrderedDict,deque
from dataclasses import dataclass
from http.cookies import SimpleCookie,CookieError
from hmac import compare_digest
from threading import Lock
from time import monotonic
from urllib.parse import parse_qs,urlsplit
import re
import secrets
import logging

from web_preview.site import Preview,Response,layout,esc,hero
from services.identity import IdentityError,canonical_discord_id
from web_preview import knight_quarters as quarters
from web_preview import royal_stables as stables
from web_preview import royal_armoury as armoury
from web_preview import training_yard as yard
from web_preview import cinematic
from web_preview import tournament_hall as tourney
from web_preview import hall_of_honours as honour
from web_preview import royal_council as council
from web_preview import realm,minstrel,discord_oauth
from services.account_security import new_token,canonical_player_id

SESSION="__Host-lists_session"
CSRF="__Host-lists_seal"
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
AUTH_PATHS={"/admin-password","/admin-setup","/admin-login","/login","/register","/recover","/reset","/logout","/link-web","/link-discord"}
PROTECTED={"/hall","/account","/hall/knight","/hall/stable","/hall/armoury","/hall/training","/hall/tournaments","/hall/honours"}
GENERIC_RECOVERY="If the account is eligible, your request has been placed before the Crown. Contact an administrator privately to verify your identity."

def origin_check(origin):
    u=urlsplit(origin)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.port is not None or u.path or u.query or u.fragment or origin!="https://"+u.hostname:
        raise ValueError("A canonical HTTPS origin is required")
    return origin

class Throttle:
    """Bounded, conservative global and identity windows; no proxy-IP trust."""
    def __init__(self,clock=monotonic):
        self.clock=clock;self.lock=Lock();self.global_hits=deque();self.keys=OrderedDict()
    def allow(self,key):
        now=self.clock();cut=now-300
        with self.lock:
            while self.global_hits and self.global_hits[0]<=cut:self.global_hits.popleft()
            if len(self.global_hits)>=90:return False
            self.global_hits.append(now)
            bucket=self.keys.setdefault(key,deque())
            self.keys.move_to_end(key)
            while bucket and bucket[0]<=cut:bucket.popleft()
            if len(bucket)>=8:return False
            bucket.append(now)
            while len(self.keys)>512:self.keys.popitem(last=False)
            return True

def cookies(raw):
    try:
        jar=SimpleCookie();jar.load(raw or "")
        return {k:v.value for k,v in jar.items()}
    except CookieError:return {}

def cookie(name,value,max_age):
    return f"{name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={max_age}"

def form_field(name,label,kind="text",autocomplete="off",maximum=128):
    return f'<label for="{name}">{esc(label)}</label><input id="{name}" name="{name}" type="{kind}" autocomplete="{autocomplete}" maxlength="{maximum}" required>'

def panel(title,copy,inside):
    return '<section class="registry"><div class="registry-art"><div class="registry-caption"><span>✦</span><p>BY DECREE OF THE CROWN</p><h2>The Royal Gates</h2><p>Honour • Skill • Glory</p></div></div><div class="parchment"><p class="eyebrow">THE HERALD’S REGISTRY</p><h1>'+esc(title)+'</h1><p>'+esc(copy)+'</p>'+inside+'</div></section>'

def seal_field(seal):
    return f'<input type="hidden" name="seal" value="{esc(seal)}">'

@dataclass(frozen=True)
class Reply:
    response:Response
    headers:tuple=()

class Gates:
    def __init__(self,preview,store,origin,*,enabled=False,owner_id=None,oauth=None):
        self.preview=preview;self.store=store;self.origin=origin_check(origin);self.enabled=enabled
        self.owner_id=canonical_discord_id(owner_id) if owner_id else None
        self.oauth=oauth
        self.oauth_throttle=Throttle()
        self.throttle=Throttle()
        self.play_throttle=Throttle()
        self.cinematic_cache=cinematic.MediaCache()

    def page(self,path,title,body,status=200,headers=(),*,private=False):
        music=minstrel.panel(self.preview.music) if private and status<400 and (path=="/hall" or path.startswith("/hall/")) and not path.startswith("/hall/council") else ""
        return Reply(Response(status,"text/html; charset=utf-8",layout(path,title,body,private=private,music=music)),headers)

    def redirect(self,path,headers=()):
        return Reply(Response(303,"text/plain; charset=utf-8",b"Continue"),(("Location",path),)+headers)

    def seal(self,jar):
        old=jar.get(CSRF,"")
        if TOKEN.fullmatch(old):return old,()
        token=new_token()
        return token,(("Set-Cookie",cookie(CSRF,token,3600)),)

    def discord_start(self,jar):
        if not self.enabled or not self.oauth:return self.page("/login","Discord sign-in unavailable",'<p>Discord sign-in has not been configured.</p><a href="/login">Return to login</a>',503)
        if not self.oauth_throttle.allow("discord-start"):return self.page("/login","Try again",'<p>Too many sign-in attempts. Try again in five minutes.</p>',429)
        try:url,binding=self.oauth.start(jar.get(discord_oauth.BIND,""))
        except ValueError:return self.page("/login","Try again",'<p>Unable to begin Discord sign-in.</p>',429)
        return self.redirect(url,(("Set-Cookie",discord_oauth.bind_cookie(binding,300)),))

    def discord_callback(self,query,jar):
        clear=(("Set-Cookie",discord_oauth.bind_cookie()),)
        if not self.enabled or not self.oauth:return self.page("/login","Discord sign-in unavailable",'<p>Discord sign-in unavailable.</p><a href="/login">Return to login</a>',503,clear)
        try:
            identity=self.oauth.complete(query,jar.get(discord_oauth.BIND,""))
            token,account=self.store.login_verified_discord(identity,owner_id=self.owner_id)
        except (IdentityError,ValueError) as exc:
            reason=exc.reason if isinstance(exc,discord_oauth.OAuthError) else "account-not-approved"
            logging.warning("Discord OAuth refused: %s",reason)
            messages={
                "missing-cookie":"The browser did not return the temporary sign-in cookie. Start again in the same normal browser tab, with cookies enabled.",
                "expired-state":"The sign-in attempt expired or was already used. Start again.",
                "binding-mismatch":"This callback belongs to a different browser sign-in attempt. Start again in one tab.",
                "cancelled":"Discord sign-in was cancelled.",
                "exchange-rejected":"Discord refused the token exchange. Check the Jousting Bot OAuth client credentials and exact redirect URI.",
                "exchange-unavailable":"Discord token exchange is temporarily unavailable.",
                "invalid-token":"Discord did not return a valid identity access token.",
                "identity-rejected":"Discord refused the identity lookup.",
                "identity-unavailable":"Discord identity lookup is temporarily unavailable.",
                "invalid-identity":"Discord did not return a valid account identity.",
                "account-not-approved":"Discord verified your identity, but this account does not have approved access to the realm."
            }
            message=messages.get(reason,"The Discord sign-in response was invalid. Start again.")
            return self.page("/login","Discord sign-in not completed",'<section class="parchment knight-panel"><h1>Discord sign-in not completed</h1><p>'+esc(message)+'</p><p>Reference: <code>'+esc(reason)+'</code></p><a class="primary" href="/auth/discord">Try Discord sign-in again</a> · <a href="/login">Other login methods</a></section>',403,clear)
        self.store.logout(jar.get(SESSION,""))
        destination="/hall/council" if account.role=="admin" else "/hall"
        # Serve a same-origin landing page after the cross-site callback.
        # SameSite=Strict session cookies will then work on the next click.
        headers=clear+(("Set-Cookie",cookie(SESSION,token,604800)),("Set-Cookie",cookie(CSRF,new_token(),3600)))
        return self.page("/login","Discord identity verified",'<section class="parchment knight-panel"><h1>Discord identity verified</h1><p>Your existing account has been authenticated.</p><a class="primary" href="'+destination+'">Continue to '+("the Royal Council" if account.role=="admin" else "the Great Hall")+' ›</a></section>',200,headers)

    def form(self,path,jar,notice="",status=200):
        seal,headers=self.seal(jar)
        fields=seal_field(seal)
        if path=="/login":
            title="Enter the Lists";copy="Present your name and passphrase to the herald."
            fields+=form_field("player_id","Player ID",autocomplete="username",maximum=24)+form_field("password","Passphrase","password","current-password")
            action="Enter the Lists";links='<a href="/register">Claim your invitation</a> · <a href="/recover">Forgot your passphrase?</a> · <a href="/link-web">Already ride on Discord?</a> · <a href="/admin-login">Administrator entrance</a>'
        elif path=="/admin-password":
            title="Royal Council — owner login";copy="Sign in with your Discord ID and your private administrator passphrase. No linking seal required for repeat visits."
            fields+=form_field("discord_id","Discord ID",autocomplete="username",maximum=20)+form_field("password","Administrator passphrase","password","current-password")
            action="Enter the Royal Council";links='<a href="/admin-setup">First-time password setup</a> · <a href="/admin-login">Discord seal entrance</a> · <a href="/login">Player login</a>'
        elif path=="/admin-setup":
            title="Set your owner passphrase";copy="One-time enrollment for the configured, already-verified Discord administrator. Request a private /lists link_web seal in Discord (or /lists admin_web on the newer gateway). Choose your own passphrase. If you already have website credentials, use that passphrase at owner login instead."
            fields+=form_field("token","Private Discord administrator seal","password",maximum=43)+form_field("password","New passphrase (15–128 characters)","password","new-password")+form_field("confirm","Confirm passphrase","password","new-password")
            action="Set passphrase and enter";links='<a href="/admin-password">Return to owner login</a>'
        elif path=="/admin-login":
            title="Royal Council entrance";copy="Use your verified Discord administrator account. In the approved Discord server, request a private seal with /lists admin_web if available, or /lists link_web for a Discord-only administrator. Paste it here within ten minutes. No Player ID, passphrase or knight is required."
            fields+=form_field("token","Private Discord administrator seal","password",maximum=43)
            action="Enter the Royal Council";links='<a href="/login">Return to player login</a><script src="/static/seal.js" defer></script>'
        elif path=="/link-web":
            title="Unite your realm";copy="Already a Discord rider? Use /lists link_web in the private test server. This adds website credentials to your existing account, not a second knight."
            fields+=form_field("token","Private linking seal",maximum=43)+form_field("player_id","Player ID (3–24 letters, digits, underscores)",autocomplete="username",maximum=24)+form_field("password","Passphrase (15–128 characters)","password","new-password")+form_field("confirm","Confirm passphrase","password","new-password")
            action="Unite my account";links='<a href="/login">Already linked? Enter the Lists</a><script src="/static/seal.js" defer></script>'
        elif path=="/link-discord":
            title="Bind your Discord identity";copy="Confirm your passphrase to create a private ten-minute linking seal. Do not run /lists menu before redeeming it on Discord."
            fields+=form_field("password","Current passphrase","password","current-password")
            action="Issue linking seal";links='<a href="/account">Return to your ledger</a>'
        elif path=="/register":
            title="Claim your place";copy="By royal invitation only. No email or Discord account required."
            fields+=form_field("token","Heraldic invitation",maximum=43)+form_field("player_id","Player ID (3–24 letters, digits, underscores)",autocomplete="username",maximum=24)+form_field("password","Passphrase (15–128 characters)","password","new-password")+form_field("confirm","Confirm passphrase","password","new-password")
            action="Seal the registry";links='<a href="/login">Already registered?</a><script src="/static/seal.js" defer></script>'
        elif path=="/recover":
            title="Recover your passphrase";copy="The steward must verify your claim before a new passphrase may be set."
            fields+=form_field("player_id","Player ID",autocomplete="username",maximum=24)
            action="Petition the Crown";links='<a href="/reset">Already have a reset seal?</a> · <a href="/login">Return to the gates</a>'
        else:
            title="Redeem your recovery seal";copy="Use the single-use seal provided privately by an administrator."
            fields+=form_field("token","Recovery seal",maximum=43)+form_field("password","New passphrase (15–128 characters)","password","new-password")+form_field("confirm","Confirm passphrase","password","new-password")
            action="Record new passphrase";links='<a href="/login">Return to the gates</a><script src="/static/seal.js" defer></script>'
        if self.owner_id and path in ("/login","/admin-login"):
            links+=' · <a href="/admin-password">Owner password login</a>'
        body=(f'<p role="status" class="decree">{esc(notice)}</p>' if notice else "")+f'<form method="post" action="{path}">{fields}<button class="royal-button" type="submit">{action}</button></form><p class="registry-links">{links}</p>'
        if self.oauth and path in ("/login","/admin-login","/admin-password","/admin-setup"):
            body='<p><a class="primary" href="/auth/discord">Sign in with Discord</a></p><p>Use your existing Discord account. No Player ID or linking seal required.</p>'+body
        return self.page(path,title,panel(title,copy,body),status,headers)

    def get(self,path,jar):
        if match:=cinematic.MEDIA.fullmatch(path):return self.cinematic_media(jar,match[1],match[2])
        protected=path in PROTECTED or stables.protected(path) or armoury.protected(path) or yard.protected(path) or tourney.protected(path) or honour.protected(path) or council.protected(path)
        if not self.enabled or not (path in AUTH_PATHS or protected):
            if (path in AUTH_PATHS or protected) and not self.enabled:
                return self.page(path,"Gates closed",panel("The gates are closed","Private website QA is not yet enabled.",'<a href="/">Return to the realm</a>'),503)
            return Reply(self.preview.get(path))
        if path=="/logout":return self.redirect("/hall")
        if path in ("/admin-password","/admin-setup") and not self.owner_id:
            return Reply(Response(404,"text/plain; charset=utf-8",b"Entrance unavailable"))
        if path in ("/admin-login","/admin-password"):
            account=self.store.session_account(jar.get(SESSION,""))
            if account and account.role=="admin":return self.redirect("/hall/council")
        if path=="/login" and self.store.session_account(jar.get(SESSION,"")):return self.redirect("/hall")
        if path in ("/link-web","/link-discord"):
            account=self.store.session_account(jar.get(SESSION,""))
            if path=="/link-web" and account:return self.redirect("/account")
            if path=="/link-discord" and not account:return self.redirect("/login")
            if path=="/link-discord" and account.discord_id:return self.redirect("/account")
        if path in AUTH_PATHS:return self.form(path,jar)
        account=self.store.session_account(jar.get(SESSION,""))
        if not account:return self.redirect("/login")
        if council.protected(path):return self.council_page(jar,path)
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            status=self.store.knight_status(actor)
        bar=quarters.statusbar(status,seal,path=path)
        if path==quarters.PATH:
            return self.knight_page(jar)
        if stables.protected(path):return self.stable_page(jar,path)
        if armoury.protected(path):return self.armoury_page(jar,path)
        if yard.protected(path):return self.yard_page(jar,path)
        if tourney.protected(path):return self.tourney_page(jar,path)
        if honour.protected(path):return self.honour_page(jar,path)
        name=esc(account.player_id or "Rider")
        menu="".join(f'<a class="iron-link" href="/hall/{key}">{label}</a>' for key,label in (("knight","My Knight"),("stable","Royal Stables"),("armoury","Armoury"),("training","Training Yard"),("tournaments","Tournament Hall"),("houses","Noble Houses"),("honours","Hall of Honours")))
        logout=f'<form method="post" action="/logout">{seal_field(seal)}<button class="royal-button">Leave the Lists</button></form>'
        if account.role=="admin":menu+='<a class="iron-link" href="/hall/council">Royal Council</a>'
        if path=="/account":
            summary=self.store.linked_summary(jar.get(SESSION,""))
            link='<p>Discord: Linked. Both entrances lead to the same account.</p>' if summary["account"].discord_id else '<p>Discord: Not linked. Entirely optional.</p><a class="iron-link" href="/link-discord">Bind Discord identity</a>'
            body=f'<h2>Account Ledger</h2><p>Player ID: <strong>{name}</strong></p><p>Knight: {esc(summary["knight"] or "Not yet created")}</p>{link}<p>Account role: {esc(account.role)}</p><a href="/hall">Return to the hall</a>'
        elif path=="/hall":
            return self.page(path,"The Great Hall",bar+realm.hall(account,status),headers=headers,private=True)
        else:
            label=path.rsplit("/",1)[1].title()
            body=f'<h2>{esc(label)}</h2><p>This chamber is being prepared. This chamber’s gameplay opens in a later release.</p><a href="/hall">Return to the hall</a>'
        return self.page(path,"Player Hall",bar+panel("The Great Hall","Your private knightly registry.",body),headers=headers,private=True)

    def knight_page(self,jar,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            profile=self.store.profile(actor) if summary else None
            career=self.store.knight_career(actor) if summary else None
        return self.page(quarters.PATH,"Knight's Quarters",quarters.statusbar(summary,seal,path=quarters.PATH)+quarters.render(profile,career,seal,notice),status,headers,private=True)

    def stable_page(self,jar,path=stables.PATH,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            profile=self.store.profile(actor) if summary else None
            career=self.store.stable_career(actor) if summary else None
        body,code=stables.render(profile,career,seal,path,notice)
        return self.page(path,"Royal Stables",quarters.statusbar(summary,seal,path=path)+body,status if status!=200 else code,headers,private=True)

    def armoury_page(self,jar,path=armoury.PATH,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            profile=self.store.profile(actor) if summary else None
            state=self.store.armoury_progress(actor) if summary else None
            presets=self.store.presets(actor) if summary else {}
        body,code=armoury.render(profile,state,presets,seal,path,notice)
        return self.page(path,"Royal Armoury",quarters.statusbar(summary,seal,path=path)+body,status if status!=200 else code,headers,private=True)

    def cinematic_media(self,jar,mid,part):
        # Authorize every request, even when the media cache is warm.
        if not self.enabled:return Reply(Response(503,"text/plain",b"Unavailable"))
        try:
            with self.store.web_actor(jar.get(SESSION,"")) as actor:
                journal=self.store.replay(actor,mid)
        except IdentityError:return Reply(Response(401,"text/plain",b"Sign in required"))
        except ValueError:return Reply(Response(404,"text/plain",b"Media unavailable"))
        try:
            content,data=self.cinematic_cache.get(journal,part)
        except cinematic.RenderBusy:return Reply(Response(503,"text/plain",b"Renderer busy"),(("Retry-After","3"),))
        except (ValueError,KeyError,TypeError,OSError):return Reply(Response(404,"text/plain",b"Media unavailable"))
        # Recheck authorization after a potentially long render.
        try:
            with self.store.web_actor(jar.get(SESSION,"")) as actor:
                self.store.replay(actor,mid)
        except (IdentityError,ValueError):return Reply(Response(401,"text/plain",b"Sign in required"))
        return Reply(Response(200,content,data,"private, no-store"))

    def yard_page(self,jar,path=yard.PATH,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            profile=self.store.profile(actor) if summary else None
            state=self.store.yard_state(actor) if summary else None
            detail=None
            if not summary and any(pattern.fullmatch(path) for pattern in (yard.DETAIL,yard.MATCH,yard.RECEIPT,yard.DRILL_RESULT)):
                return self.page(path,"Record unavailable",quarters.statusbar(summary,seal,path=path)+'<p>Record unavailable. <a href="/hall/training">Return to the yard</a></p>',404,headers,private=True)
            if summary:
                try:
                    if m:=yard.DETAIL.fullmatch(path):detail=self.store.yard_challenge(actor,m[1])
                    elif m:=yard.MATCH.fullmatch(path):detail=self.store.replay(actor,m[1])
                    elif m:=yard.RECEIPT.fullmatch(path):detail=self.store.yard_treatment(actor,m[1])
                    elif m:=yard.DRILL_RESULT.fullmatch(path):detail=self.store.yard_drill(actor,m[1])
                except ValueError:
                    return self.page(path,"Record unavailable",quarters.statusbar(summary,seal,path=path)+'<p>Record unavailable. <a href="/hall/training">Return to the yard</a></p>',404,headers,private=True)
        body,code=yard.render(profile,state,seal,path,detail,notice)
        return self.page(path,"Training Yard",quarters.statusbar(summary,seal,path=path)+body,status if status!=200 else code,headers,private=True)

    def tourney_page(self,jar,path=tourney.PATH,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            match=tourney.EVENT.fullmatch(path)
            try:detail=self.store.circuit_view(actor,match[1] if match else None)
            except ValueError:return self.page(path,"Tournament unavailable",quarters.statusbar(summary,seal,path=path)+'<p>Record unavailable. <a href="/hall/tournaments">Tournament Hall</a></p>',404,headers,private=True)
        body,code=tourney.render(detail,seal,path,notice)
        return self.page(path,"Tournament Hall",quarters.statusbar(summary,seal,path=path)+body,status if status!=200 else code,headers,private=True)

    def honour_page(self,jar,path=honour.PATH,notice="",status=200):
        seal,headers=self.seal(jar)
        with self.store.web_actor(jar.get(SESSION,"")) as actor:
            summary=self.store.knight_status(actor)
            detail=None
            if summary:
                if path in (honour.PATH,honour.TITLES,honour.EARNED,honour.TROPHIES):
                    detail=self.store.honours(actor)
                    if path==honour.PATH:detail["daily"]=self.store.daily(actor)
                    detail["busy"]=self.store.armoury_progress(actor)["busy"]
                elif path==honour.DAILY:detail=self.store.daily(actor)
                elif path==honour.LEADERS or honour.LEADER.fullmatch(path):
                    key=honour.category(path)
                    detail=self.store.leaderboard(actor,key) if key in honour.CATEGORIES else []
                else:
                    detail=self.store.circuit_extras(actor)
                    detail["names"]=self.store.circuit_view(actor)["names"]
        body,code=honour.render(summary,detail,seal,path,notice)
        return self.page(path,"Hall of Honours",quarters.statusbar(summary,seal,path=path)+body,status if status!=200 else code,headers,private=True)

    def council_page(self,jar,path=council.PATH,notice="",status=200):
        account=self.store.session_account(jar.get(SESSION,""))
        if not account:return self.redirect("/login")
        if account.role!="admin":return self.page(path,"Restricted chamber",'<p>Administrator access required.</p>',403,private=True)
        seal,headers=self.seal(jar)
        try:
            with self.store.web_actor(jar.get(SESSION,"")) as actor:
                if path==council.PATH:detail={"overview":self.store.admin_overview(actor),"metrics":self.store.council_metrics(actor)}
                elif m:=council.PLAYER.fullmatch(path):detail=self.store.inspect_player(actor,stables.horse_id(m[1]))
                elif path==council.PLAYERS or council.CURSOR.fullmatch(path):
                    m=council.CURSOR.fullmatch(path)
                    detail=self.store.admin_players(actor,stables.horse_id(m[1]) if m else 0)
                elif path==council.INVITES:detail=self.store.admin_invites(actor)
                elif path==council.RESETS:detail=self.store.reset_queue(actor)
                elif path==council.AUDIT:detail=self.store.audit_recent(actor)
                else:detail=self.store.diagnostics(actor)
        except (IdentityError,ValueError):
            return self.page(path,"Record unavailable",'<p>Restricted record unavailable.</p>',404,headers,private=True)
        return self.page(path,"Royal Council",council.render(detail,seal,path,notice),status,headers,private=True)

    def post(self,path,jar,origin,content_type,raw):
        if not self.enabled or path not in AUTH_PATHS|quarters.ACTIONS.keys()|stables.ACTIONS.keys()|armoury.ACTIONS.keys()|yard.ACTIONS.keys()|tourney.ACTIONS.keys()|honour.ACTIONS.keys()|council.ACTIONS.keys():
            return Reply(Response(405,"text/plain; charset=utf-8",b"Action unavailable"))
        if origin!=self.origin or content_type!="application/x-www-form-urlencoded" or len(raw)>4096:
            return Reply(Response(403,"text/plain; charset=utf-8",b"Request refused"))
        try:
            values=parse_qs(raw.decode("utf-8",errors="strict"),strict_parsing=True,keep_blank_values=True,max_num_fields=10)
            if any(len(v)!=1 for v in values.values()):raise ValueError()
            v={k:items[0] for k,items in values.items()}
            expected=council.ACTIONS.get(path) or honour.ACTIONS.get(path) or tourney.ACTIONS.get(path) or yard.ACTIONS.get(path) or armoury.ACTIONS.get(path) or stables.ACTIONS.get(path) or quarters.ACTIONS.get(path) or {"/admin-password":{"seal","discord_id","password"},"/admin-setup":{"seal","token","password","confirm"},"/admin-login":{"seal","token"},"/login":{"seal","player_id","password"},"/register":{"seal","token","player_id","password","confirm"},
                "/recover":{"seal","player_id"},"/reset":{"seal","token","password","confirm"},"/logout":{"seal"},"/link-web":{"seal","token","player_id","password","confirm"},"/link-discord":{"seal","password"}}[path]
            if set(v)!=expected:raise ValueError()
        except (UnicodeError,ValueError):
            return Reply(Response(400,"text/plain; charset=utf-8",b"Invalid form"))
        seal=jar.get(CSRF,"")
        if not TOKEN.fullmatch(seal) or not TOKEN.fullmatch(v["seal"]) or not compare_digest(seal,v["seal"]):
            return Reply(Response(403,"text/plain; charset=utf-8",b"Invalid registry seal"))
        if path in ("/admin-password","/admin-setup"):
            if not self.owner_id:return Reply(Response(404,"text/plain; charset=utf-8",b"Entrance unavailable"))
            if not self.throttle.allow("owner-password"):
                return self.form(path,jar,"Too many attempts. Try again in five minutes.",429)
            try:
                if path=="/admin-setup":
                    if v["password"]!=v["confirm"]:raise IdentityError("Passphrases do not match")
                    token=self.store.setup_owner_password(self.owner_id,v["token"],v["password"])
                else:token=self.store.login_owner(self.owner_id,v["discord_id"],v["password"])
            except (IdentityError,ValueError):
                return self.form(path,jar,"Credentials not accepted. Use your existing passphrase or a fresh private administrator seal for first-time setup.",400)
            self.store.logout(jar.get(SESSION,""))
            return self.redirect("/hall/council",(("Set-Cookie",cookie(SESSION,token,604800)),("Set-Cookie",cookie(CSRF,new_token(),3600))))
        if path in council.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if account.role!="admin":return self.page(path,"Restricted chamber",'<p>Administrator access required.</p>',403,private=True)
            if not self.play_throttle.allow("council:"+str(account.id)):
                return self.council_page(jar,notice="Too many requests. Try again in five minutes.",status=429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    destination,token,kind=council.execute(self.store,actor,path,v)
            except (IdentityError,ValueError):
                return self.council_page(jar,notice="Action refused. Check the record and confirm the request.",status=400)
            if token:return self.page(path,"Private seal",council.secret_receipt(token,kind,self.origin),private=True)
            return self.redirect(destination)
        if path in honour.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            fallback=honour.DAILY if path.endswith("/claim") else honour.TITLES
            if not self.play_throttle.allow(str(account.id)):
                return self.honour_page(jar,fallback,"Too many requests. Try again in five minutes.",429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    destination=honour.execute(self.store,actor,path,v)
            except IdentityError:return self.redirect("/login")
            except ValueError as exc:return self.honour_page(jar,fallback,str(exc),400)
            return self.redirect(destination)
        if path in tourney.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if path in (tourney.PATH+"/create",tourney.PATH+"/marshal") and account.role!="admin":
                return self.tourney_page(jar,notice="Only a royal administrator may perform this action.",status=403)
            fallback=tourney.HOUSES if path.startswith(tourney.HOUSES) else tourney.PATH
            if not self.play_throttle.allow(str(account.id)):
                return self.tourney_page(jar,fallback,"Too many requests. Try again in five minutes.",429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    destination=tourney.execute(self.store,actor,path,v)
            except IdentityError:return self.tourney_page(jar,fallback,"Action unavailable.",403)
            except ValueError as exc:return self.tourney_page(jar,fallback,str(exc),400)
            return self.redirect(destination)
        if path in yard.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if not self.play_throttle.allow(str(account.id)):
                return self.yard_page(jar,notice="Too many requests. Try again in five minutes.",status=429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    destination=yard.execute(self.store,actor,path,v)
            except IdentityError:return self.redirect("/login")
            except ValueError as exc:return self.yard_page(jar,yard.CHALLENGES if path.endswith(("/issue","/lock","/accept","/decline")) else yard.CARE if path.endswith("/treat") else yard.DRILL if path.endswith("/attempt") else yard.PATH,str(exc),400)
            return self.redirect(destination)
        if path in armoury.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if not self.play_throttle.allow(str(account.id)):
                return self.armoury_page(jar,notice="Too many requests. Try again in five minutes.",status=429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    destination=armoury.execute(self.store,actor,path,v)
            except IdentityError:return self.redirect("/login")
            except ValueError as exc:return self.armoury_page(jar,notice=str(exc),status=400)
            return self.redirect(destination)
        if path in stables.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if not self.play_throttle.allow(str(account.id)):
                return self.stable_page(jar,notice="Too many requests. Try again in five minutes.",status=429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    hid=stables.execute(self.store,actor,path,v)
            except IdentityError:return self.redirect("/login")
            except ValueError as exc:
                return self.stable_page(jar,stables.NEW if path.endswith("/create") else stables.PATH,str(exc),400)
            return self.redirect(stables.detail_path(hid))
        if path in quarters.ACTIONS:
            account=self.store.session_account(jar.get(SESSION,""))
            if not account:return self.redirect("/login")
            if not self.play_throttle.allow(str(account.id)):
                return self.knight_page(jar,"Too many requests. Try again in five minutes.",429)
            try:
                with self.store.web_actor(jar.get(SESSION,"")) as actor:
                    quarters.execute(self.store,actor,path,v)
            except IdentityError:return self.redirect("/login")
            except ValueError as exc:return self.knight_page(jar,str(exc),400)
            return self.redirect(quarters.PATH)
        if path=="/logout":
            self.store.logout(jar.get(SESSION,""))
            return self.redirect("/login",(("Set-Cookie",cookie(SESSION,"",0)),("Set-Cookie",cookie(CSRF,"",0))))
        if path in ("/link-web","/link-discord"):
            account=self.store.session_account(jar.get(SESSION,""))
            if path=="/link-web" and account:return self.redirect("/account")
            if path=="/link-discord" and not account:return self.redirect("/login")
        try:key=path+":"+canonical_player_id(v.get("player_id",""))
        except ValueError:key=path+":other"
        if not self.throttle.allow(key):
            return self.form(path,jar,"Too many petitions. Try again in five minutes.",429)
        try:
            if path=="/link-discord":
                token=self.store.issue_discord_seal(jar.get(SESSION,""),v["password"])
                body='<p class="decree">Keep this seal private. In the approved Discord server, run <strong>/lists link_discord</strong> and paste the seal into its token field. It expires in ten minutes.</p><p class="link-seal"><code>'+esc(token)+'</code></p><p>Do not create another account in Discord first. If your Discord identity already belongs to a different account, contact the administrator. No accounts will be merged.</p><a href="/account">Return to your ledger</a>'
                return self.page(path,"Linking seal",panel("Your heraldic seal","One account, one knight.",body))
            if path=="/admin-login":
                token=self.store.login_admin(v["token"])
                self.store.logout(jar.get(SESSION,""))
                return self.redirect("/hall/council",(("Set-Cookie",cookie(SESSION,token,28800)),("Set-Cookie",cookie(CSRF,new_token(),3600))))
            if path=="/login":
                token=self.store.login(v["player_id"],v["password"])
                self.store.logout(jar.get(SESSION,""))
                return self.redirect("/hall",(("Set-Cookie",cookie(SESSION,token,604800)),("Set-Cookie",cookie(CSRF,new_token(),3600))))
            if path=="/recover":
                self.store.anonymous_recovery(v["player_id"])
                return self.form(path,jar,GENERIC_RECOVERY)
            if v["password"]!=v["confirm"]:
                return self.form(path,jar,"The passphrases do not match.",400)
            if path=="/link-web":
                self.store.attach_web(v["token"],v["player_id"],v["password"])
                return self.form("/login",jar,"Your original account and knight are preserved. Sign in with your new credentials.")
            if path=="/register":
                self.store.redeem_invite(v["token"],v["player_id"],v["password"])
                return self.form("/login",jar,"Your place in the registry is secured. Sign in to enter.")
            self.store.redeem_reset(v["token"],v["password"])
            return self.form("/login",jar,"Your new passphrase is recorded. Sign in again.")
        except (IdentityError,ValueError):
            message={"/admin-login":"Administrator seal not accepted. Request a fresh private Discord seal.","/login":"Player ID or passphrase not accepted.","/register":"Invitation or registration details not accepted. Check the invitation, Player ID and passphrase.","/reset":"Recovery seal or new passphrase not accepted.","/recover":GENERIC_RECOVERY,"/link-web":"Linking seal or credentials not accepted. Request a fresh seal from Discord; conflicting accounts cannot be merged.","/link-discord":"Unable to issue a seal. Check your passphrase and account status."}[path]
            return self.form(path,jar,message,200 if path=="/recover" else 400)
