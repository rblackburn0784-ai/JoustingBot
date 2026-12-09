"""v2.9.8 Railway foundation: health-only, deliberately not a game API."""
from __future__ import annotations

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from typing import Mapping

VERSION = "2.9.8a"
LOG = logging.getLogger("joust.hosting")


@dataclass(frozen=True)
class Settings:
    environment: str
    port: int

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        environment = env.get("JOUST_ENV", "development")
        if environment not in {"development", "staging", "production"}:
            raise ValueError("Invalid JOUST_ENV")
        # Until the shared transactional store is complete no hosted gameplay
        # process may start via this entry point, even if a token is supplied.
        if env.get("JOUST_ROLE", "foundation") != "foundation":
            raise ValueError("Hosted gameplay is disabled until database cutover")
        raw_port = env.get("PORT", "8080")
        if not raw_port.isascii() or not raw_port.isdigit() or len(raw_port) > 5:
            raise ValueError("Invalid PORT")
        port = int(raw_port)
        if not 1 <= port <= 65535:
            raise ValueError("Invalid PORT")
        return cls(environment, port)


def response_for(path: str) -> tuple[int, dict]:
    if path == "/healthz":
        return 200, {"status": "ok", "version": VERSION, "role": "foundation",
                     "gameplay": False, "registration": False}
    if path in {"/", "/readyz"}:
        return 503, {"status": "not_ready", "version": VERSION,
                     "message": "Game and registration are not open."}
    return 404, {"status": "not_found"}


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_args):
        # Never log paths, queries, headers or future invite/reset secrets.
        pass

    def do_GET(self):
        status, payload = response_for(self.path)
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env(os.environ)
    dsn = os.environ.get("DATABASE_URL")
    if settings.environment == "production" and not dsn:
        raise SystemExit("DATABASE_URL required for production")
    if dsn:
        from db.migrate import initialize
        try:
            version = initialize(dsn)
        except Exception as exc:
            raise SystemExit(f"Database initialization failed ({type(exc).__name__})") from None
        LOG.info("PostgreSQL schema version=%s", version)
    LOG.info("Jousting %s: %s foundation; gameplay and registration disabled",
             VERSION, settings.environment)
    with ThreadingHTTPServer(("0.0.0.0", settings.port), Handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
