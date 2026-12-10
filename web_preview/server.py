"""Dedicated locked website role, independent of Discord gateway."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from web_preview.site import Preview,Response

CSP="default-src 'none'; img-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()
    def log_message(self,*args):
        pass
    def send_error(self,code,message=None,explain=None):
        self.close_connection=True
        self.reply(Response(code,"text/plain; charset=utf-8",b"Request unavailable"),head=getattr(self,"command",None)=="HEAD")
    def reply(self,response,head=False):
        self.send_response(response.status)
        for key,value in {
            "Content-Type":response.content_type,"Content-Length":str(len(response.body)),
            "Cache-Control":response.cache,"Content-Security-Policy":CSP,
            "Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff",
            "X-Frame-Options":"DENY","Permissions-Policy":"camera=(), microphone=(), geolocation=()",
            "X-Robots-Tag":"noindex, nofollow","Cross-Origin-Resource-Policy":"same-origin",
            "Connection":"close",
        }.items():self.send_header(key,value)
        self.end_headers()
        self.close_connection=True
        if not head:self.wfile.write(response.body)
    def do_GET(self):
        self.reply(self.server.preview.get(self.path))
    def do_HEAD(self):
        self.reply(self.server.preview.get(self.path),head=True)
    def do_POST(self):
        self.reply(Response(405,"text/plain; charset=utf-8",b"Website actions are locked."))
    do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_POST

def make_server(port,preview,*,host="0.0.0.0"):
    server=ThreadingHTTPServer((host,port),Handler)
    server.preview=preview
    return server

def run(env,port):
    import logging
    from db.migrate import initialize
    from hosting import prepare_artwork
    dsn=env.get("DATABASE_URL")
    if env.get("JOUST_ENV")=="production" and not dsn:
        raise SystemExit("DATABASE_URL required for production")
    if dsn:
        try:version=initialize(dsn)
        except Exception as exc:raise SystemExit("Website database initialization failed ("+type(exc).__name__+")") from None
        logging.info("Website shared PostgreSQL schema version=%s",version)
    prepare_artwork(env)
    preview=Preview(strict=env.get("JOUST_REQUIRE_FULL_ART")=="true")
    logging.info("The Grand Lists 2.9.9: website preview ready; accounts, gameplay and registration locked")
    with make_server(port,preview) as server:server.serve_forever()
