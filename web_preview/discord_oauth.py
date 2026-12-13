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
from urllib.error import HTTPError
from services.identity import canonical_discord_id

START="/auth/discord"
CALLBACK="/auth/discord/callback"
BIND="__Host-lists_oauth"
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
AUTHORIZE="https://discord.com/oauth2/authorize"
EXCHANGE="https://discord.com/api/v10/oauth2/token"
IDENTITY="https://discord.com/api/v10/users/@me"

class OAuthError(ValueError):
    # Only fixed identifiers are exposed; never echo provider payloads.
    def __init__(self,reason="unavailable"):
        self.reason=reason if reason in {
            "configuration","capacity","missing-cookie","malformed-callback",
            "expired-state","binding-mismatch","cancelled","exchange-rejected",
            "exchange-unavailable","invalid-token","identity-rejected",
            "identity-unavailable","invalid-identity","unavailable"
        } else "unavailable"
        super().__init__(self.reason)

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
        raise OAuthError("configuration")
    return Config(canonical_discord_id(cid),secret,redirect)

def bind_cookie(value="",age=0):
    return f"{BIND}={value}; Path=/; Secure; HttpOnly; SameSite=Lax; Max-Age={age}"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request_json(url,*,data=None,headers=None):
    h={"Accept":"application/json","User-Agent":"GrandLists/2.9.9l3"}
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
        previous=previous if TOKEN.fullmatch(previous or "") else ""
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        with self.lock:
            now=self.clock()
            for key,row in list(self.pending.items()):
                if row[0]<=now or (previous and compare_digest(row[1],previous)):del self.pending[key]
            if len(self.pending)>=512:raise OAuthError("capacity")
            self.pending[state]=(now+300,binding,verifier)
        query=urlencode({"client_id":self.cfg.client_id,"response_type":"code","redirect_uri":self.cfg.redirect,"scope":"identify","state":state,"code_challenge":challenge,"code_challenge_method":"S256"})
        return AUTHORIZE+"?"+query,binding

    def complete(self,query,binding):
        if not TOKEN.fullmatch(binding or ""):raise OAuthError("missing-cookie")
        if len(query)>4096:raise OAuthError("malformed-callback")
        try:
            raw=parse_qs(query,strict_parsing=True,keep_blank_values=True,max_num_fields=8)
        except ValueError:raise OAuthError("malformed-callback") from None
        if any(len(v)!=1 for v in raw.values()):raise OAuthError("malformed-callback")
        state=raw.get("state",[""])[0]
        if not TOKEN.fullmatch(state):raise OAuthError("malformed-callback")
        with self.lock:
            row=self.pending.get(state)
            if not row or row[0]<=self.clock():raise OAuthError("expired-state")
            if not compare_digest(row[1],binding):raise OAuthError("binding-mismatch")
            del self.pending[state]
        if "error" in raw:raise OAuthError("cancelled")
        # A provider may include additional metadata; it never supplies identity,
        # roles, a redirect destination, or credentials used by this application.
        # If an RFC 9207 issuer is returned, accept only Discord's origin.
        if "code" not in raw or ("iss" in raw and raw["iss"][0] not in ("https://discord.com","https://discord.com/")):
            raise OAuthError("malformed-callback")
        code=raw["code"][0]
        if not 1<=len(code)<=512 or not code.isascii() or any(ord(c)<33 or ord(c)>126 for c in code):
            raise OAuthError("malformed-callback")
        # Discord documents HTTP Basic client authentication for code exchange.
        # Keep the same S256 PKCE verifier and exact configured redirect.
        basic=base64.b64encode((self.cfg.client_id+":"+self.cfg.secret).encode("ascii")).decode("ascii")
        payload=urlencode({"grant_type":"authorization_code","code":code,"redirect_uri":self.cfg.redirect,"code_verifier":row[2]}).encode("ascii")
        try:
            token=self.request(EXCHANGE,data=payload,headers={"Content-Type":"application/x-www-form-urlencoded","Authorization":"Basic "+basic})
        except HTTPError as exc:
            raise OAuthError("exchange-rejected" if 400<=exc.code<500 and exc.code!=429 else "exchange-unavailable") from None
        except Exception:raise OAuthError("exchange-unavailable") from None
        if not isinstance(token,dict):raise OAuthError("invalid-token")
        access=token.get("access_token")
        if not isinstance(access,str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,2048}={0,8}",access) or str(token.get("token_type","")).lower()!="bearer" or "identify" not in str(token.get("scope","")).split():
            raise OAuthError("invalid-token")
        try:
            profile=self.request(IDENTITY,headers={"Authorization":"Bearer "+access})
        except HTTPError as exc:
            raise OAuthError("identity-rejected" if 400<=exc.code<500 and exc.code!=429 else "identity-unavailable") from None
        except Exception:raise OAuthError("identity-unavailable") from None
        try:return canonical_discord_id(profile.get("id"))
        except (ValueError,AttributeError,TypeError):raise OAuthError("invalid-identity") from None
