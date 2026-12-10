"""v2.9.8 Railway foundation: health-only, deliberately not a game API."""
from __future__ import annotations

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from typing import Mapping

VERSION = "2.9.8g6b"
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
    if os.environ.get("JOUST_ROLE") == "discord-qa":
        from services.hosted_discord import run_gateway
        run_gateway()
        return
    if os.environ.get("JOUST_ROLE") == "website-gates":
        from web_preview.gates_server import run
        settings=Settings.from_env({**os.environ,"JOUST_ROLE":"foundation"})
        run(os.environ,settings.port)
        return
    if os.environ.get("JOUST_ROLE") == "website-preview":
        from web_preview.server import run
        settings=Settings.from_env({**os.environ,"JOUST_ROLE":"foundation"})
        run(os.environ,settings.port)
        return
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
    prepare_artwork(os.environ)
    if os.environ.get("JOUST_QA_ART_SMOKE")=="true":
        from services.hosted_acceptance import render_smoke
        LOG.info("Cinematic acceptance: %s",render_smoke())
    LOG.info("Jousting %s: %s foundation; gameplay and registration disabled",
             VERSION, settings.environment)
    with ThreadingHTTPServer(("0.0.0.0", settings.port), Handler) as server:
        server.serve_forever()


def prepare_artwork(env):
    from services.asset_health import audit_assets, BASE
    origin = env.get("JOUST_ASSET_BASE_URL")
    pin = env.get("JOUST_ASSET_MANIFEST_SHA256")
    if origin or pin:
        if not origin or not pin:
            raise SystemExit("Both artwork origin and manifest checksum are required")
        from services.asset_distribution import hydrate, AssetDownloadError
        try:
            art = hydrate(BASE,origin,pin)
        except Exception as exc:
            detail = str(exc) if isinstance(exc,AssetDownloadError) else type(exc).__name__
            LOG.error("Artwork hydration failed: %s", detail)
            if env.get("JOUST_REQUIRE_FULL_ART")=="true":
                raise SystemExit("Required artwork unavailable") from None
            LOG.warning("Continuing with bundled artwork and text fallbacks")
        else:
            LOG.info("Artwork cache: downloaded=%s cached=%s",art["downloaded"],art["cached"])
    report = audit_assets()
    LOG.info("Graphics: %s/%s installed; missing=%s invalid=%s",
             report["present"],report["expected"],report["missing"],len(report["errors"]))
    if env.get("JOUST_REQUIRE_FULL_ART")=="true" and not report["ready_for_full_graphics"]:
        raise SystemExit("Full artwork required but unavailable")


if __name__ == "__main__":
    main()
