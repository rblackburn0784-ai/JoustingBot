"""Royal Gates HTTPS-origin HTTP adapter behind Railway ingress."""
import logging
import json
import socket
from http.server import ThreadingHTTPServer
from threading import BoundedSemaphore
from web_preview.server import Handler,CSP
from web_preview.site import Preview,Response
from web_preview.royal_gates import Gates,Reply,cookies
from web_preview import minstrel,discord_oauth
from urllib.parse import urlsplit

AUTH_CSP=(CSP+"; media-src 'self'; connect-src 'self'").replace("form-action 'none'","form-action 'self'; script-src 'self'")

class GatesHandler(Handler):
    def dispatch(self,post=False,head=False):
        try:
            app=self.server.gates
            if self.path=="/healthz" and not post:
                self.deliver(Reply(Response(200,"application/json",json.dumps({"status":"ok","version":"2.9.9l5","gameplay":bool(getattr(app,"enabled",False)),"invitation_only":True}).encode())),head);return
            if self.headers.get("Host")!=app.origin.removeprefix("https://"):
                self.deliver(Reply(Response(403,"text/plain",b"Unknown host")),head);return
            jar=cookies(self.headers.get("Cookie"))
            route=urlsplit(self.path)
            if route.path in (discord_oauth.START,discord_oauth.CALLBACK):
                if post or head or len(self.path)>4608 or route.fragment or route.netloc or route.scheme:
                    reply=Reply(Response(405,"text/plain",b"Action unavailable"))
                elif route.path==discord_oauth.START:
                    reply=app.discord_start(jar) # Ignore bounded tracking query; no redirect input is used.
                else:reply=app.discord_callback(route.query,jar)
            elif post:
                if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length",[]))!=1:
                    self.deliver(Reply(Response(400,"text/plain",b"Invalid request")));return
                raw=self.headers.get("Content-Length","")
                if not raw.isascii() or not raw.isdigit() or len(raw)>4 or int(raw)>4096:
                    self.deliver(Reply(Response(413,"text/plain",b"Request too large")));return
                reply=app.post(self.path,jar,self.headers.get("Origin"),self.headers.get("Content-Type"),self.rfile.read(int(raw)))
            elif self.path in ("/static/seal.js","/static/knight.js","/static/stable.js","/static/cinematic.js","/static/minstrel.js","/static/chambers.js","/static/minstrel-v299l5.js","/static/chambers-v299l5.js"):
                from web_preview.site import ROOT
                filename=self.path.rsplit("/",1)[1]
                filename={"minstrel-v299l5.js":"minstrel.js","chambers-v299l5.js":"chambers.js"}.get(filename,filename)
                reply=Reply(Response(200,"text/javascript; charset=utf-8",(ROOT/filename).read_bytes(),"public, max-age=3600" if "-v299l5" in self.path else "no-cache"))
            elif self.path=="/audio/realm.mp3" and self.path in app.preview.routes:
                r=app.preview.routes[self.path]
                code,data,headers=minstrel.range_bytes(r.body,self.headers.get("Range"))
                reply=Reply(Response(code,r.content_type,data,r.cache),headers)
            else:reply=app.get(self.path,jar)
            self.deliver(reply,head)
        except Exception as exc:
            logging.warning("Royal Gates request failed (%s)",type(exc).__name__)
            self.deliver(Reply(Response(503,"text/plain; charset=utf-8",b"The registry is temporarily unavailable")),head)

    def deliver(self,reply,head=False):
        r=reply.response
        self.send_response(r.status)
        collection=getattr(getattr(self.server.gates,"preview",None),"music",minstrel.Collection())
        for k,v in (("Content-Type",r.content_type),("Content-Length",str(len(r.body))),
            ("Cache-Control",r.cache),("Content-Security-Policy",minstrel.policy(AUTH_CSP,collection)),
            ("Referrer-Policy","no-referrer"),("X-Content-Type-Options","nosniff"),
            ("X-Frame-Options","DENY"),("Strict-Transport-Security","max-age=31536000"),
            ("Permissions-Policy","camera=(), microphone=(), geolocation=()"),
            ("X-Robots-Tag","noindex, nofollow"),("Cross-Origin-Resource-Policy","same-origin"),("Connection","close"))+reply.headers:
            self.send_header(k,v)
        self.end_headers();self.close_connection=True
        if not head:self.wfile.write(r.body)
    def do_GET(self):self.dispatch()
    def do_HEAD(self):self.dispatch(head=True)
    def do_POST(self):self.dispatch(post=True)
    # Parent aliases for other methods retain the locked 405 handler.

class BoundedServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,*args):
        self.slots=BoundedSemaphore(16)
        super().__init__(*args)
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()

class DualStackServer(BoundedServer):
    address_family=socket.AF_INET6

    def server_bind(self):
        # Railway health checks and ingress may connect over private IPv6.
        # Explicitly accept IPv4-mapped connections on the same socket.
        self.socket.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
        super().server_bind()

def make_server(port,gates,host="::"):
    cls=DualStackServer if ":" in host else BoundedServer
    server=cls((host,port),GatesHandler);server.gates=gates
    return server

def run(env,port):
    from db.migrate import initialize
    from hosting import prepare_artwork
    from services.web_identity import WebIdentity
    dsn=env.get("DATABASE_URL")
    if not dsn:raise SystemExit("Database required")
    origin=env.get("JOUST_WEB_ORIGIN","")
    from web_preview.royal_gates import origin_check
    origin_check(origin)
    initialize(dsn);prepare_artwork(env)
    store=WebIdentity(dsn)
    owner=env.get("JOUST_OWNER_DISCORD_ID") or None
    if owner:
        from services.identity import canonical_discord_id
        owner=canonical_discord_id(owner)
        logging.info("Configured owner already provisioned as active administrator: %s",store.owner_exists(owner))
    oauth=None
    try:
        cfg=discord_oauth.config(env,origin)
        if cfg:oauth=discord_oauth.Flow(cfg)
    except ValueError:logging.warning("Discord OAuth configuration incomplete; existing logins remain available")
    logging.info("Discord OAuth configured: %s",bool(oauth))
    gates=Gates(Preview(strict=env.get("JOUST_REQUIRE_FULL_ART")=="true",music_env=env),store,origin,
        enabled=env.get("JOUST_WEB_ACCOUNTS_ENABLED")=="true",owner_id=owner,oauth=oauth)
    with make_server(port,gates) as server:
        logging.info("Grand Lists Royal Minstrel 2.9.9l5 listening on port %s; accounts=%s; private combat enabled",server.server_port,gates.enabled)
        server.serve_forever()
