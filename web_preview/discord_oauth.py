"""Discord authorization-code login, with bounded browser-bound one-use state."""
import base64
import hashlib
import json
import re
import secrets
from collections import OrderedDict
from dataclasses import dataclass,field
from hmac import compare_digest
from threading import Lock
from time import monotonic
from urllib.parse import urlencode,parse_qs
from urllib.request import Request,build_opener,HTTPRedirectHandler
from services.identity import canonical_discord_id

START="/auth/discord"
CALLBACK="/auth/discord/callback"
BIND="__Host-lists_oauth"
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
AUTHORIZE="https://discord.com/oauth2/authorize"
EXCHANGE="https://discord.com/api/v10/oauth2/token"
IDENTITY="https://discord.com/api/v10/users/@me"

class OAuthError(ValueError):pass

@dataclass(frozen=True)
class Config:
    client_id:str
    secret:str=field(repr=False)
    redirect:str=""

def config(env,origin):
    cid=env.get("JOUST_DISCORD_OAUTH_CLIENT_ID","")
    secret=env.get("JOUST_DISCORD_OAUTH_CLIENT_SECRET","")
    redirect=env.get("JOUST_DISCORD_OAUTH_REDIRECT_URI","")
    if not any((cid,secret,redirect)):return None
    if not cid or not 16<=len(secret)<=256 or not secret.isascii() or any(c.isspace() for c in secret) or redirect!=origin+CALLBACK:
        raise OAuthError("Discord OAuth configuration incomplete")
    return Config(canonical_discord_id(cid),secret,redirect)

def bind_cookie(value="",age=0):
    return f"{BIND}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={age}"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request_json(url,*,data=None,headers=None):
    h={"Accept":"application/json","User-Agent":"GrandLists/2.9.9l2"}
    h.update(headers or {})
    with build_opener(NoRedirect()).open(Request(url,data=data,headers=h),timeout=8) as response:
        if response.status!=200:raise OAuthError("Discord unavailable")
        raw=response.read(65537)
    if len(raw)>65536:raise OAuthError("Discord response too large")
    result=json.loads(raw)
    if not isinstance(result,dict):raise OAuthError("Discord response invalid")
    return result

class Flow:
    def __init__(self,cfg,*,clock=monotonic,request=request_json):
        self.cfg=cfg;self.clock=clock;self.request=request;self.lock=Lock();self.pending=OrderedDict()

    def start(self,previous=""):
        state=secrets.token_urlsafe(32);binding=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        with self.lock:
            now=self.clock()
            for key,row in list(self.pending.items()):
                if row[0]<=now or (previous and compare_digest(row[1],previous)):del self.pending[key]
            if len(self.pending)>=512:raise OAuthError("Too many login attempts")
            self.pending[state]=(now+300,binding,verifier)
        query=urlencode({"client_id":self.cfg.client_id,"response_type":"code","redirect_uri":self.cfg.redirect,"scope":"identify","state":state,"code_challenge":challenge,"code_challenge_method":"S256"})
        return AUTHORIZE+"?"+query,binding

    def complete(self,query,binding):
        if len(query)>4096 or not TOKEN.fullmatch(binding or ""):raise OAuthError("Login expired")
        try:
            raw=parse_qs(query,strict_parsing=True,keep_blank_values=True,max_num_fields=5)
            if any(len(v)!=1 for v in raw.values()):raise OAuthError("Invalid callback")
            state=raw.get("state",[""])[0]
            if not TOKEN.fullmatch(state):raise OAuthError("Invalid callback")
            with self.lock:
                row=self.pending.get(state)
                if not row or row[0]<=self.clock() or not compare_digest(row[1],binding):raise OAuthError("Login expired")
                del self.pending[state]
            if "error" in raw or set(raw)!={"state","code"}:raise OAuthError("Discord login cancelled")
            code=raw["code"][0]
            if not re.fullmatch(r"[A-Za-z0-9_.~-]{1,512}",code):raise OAuthError("Invalid callback")
            payload=urlencode({"client_id":self.cfg.client_id,"client_secret":self.cfg.secret,"grant_type":"authorization_code","code":code,"redirect_uri":self.cfg.redirect,"code_verifier":row[2]}).encode("ascii")
            token=self.request(EXCHANGE,data=payload,headers={"Content-Type":"application/x-www-form-urlencoded"})
            access=token.get("access_token")
            if not isinstance(access,str) or not re.fullmatch(r"[A-Za-z0-9._~-]{1,2048}",access) or str(token.get("token_type","")).lower()!="bearer" or "identify" not in str(token.get("scope","")).split():
                raise OAuthError("Discord identity not verified")
            profile=self.request(IDENTITY,headers={"Authorization":"Bearer "+access})
            return canonical_discord_id(profile.get("id"))
        except Exception:
            # Never return provider errors, codes, tokens or secrets to clients/logs.
            raise OAuthError("Discord login not completed. Start again.") from None
