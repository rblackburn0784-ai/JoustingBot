"""Trusted server-side identity operations; not an HTTP or Discord adapter.

Callers MUST establish authenticated actor/account identity or verify a Discord
interaction/OAuth subject before invoking these functions. No untrusted IDs may
be forwarded as proof of identity. No email collection, no implicit merges.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import re

import psycopg
from psycopg import sql

from services.account_security import canonical_player_id, hash_password, new_token, token_digest
from db.migrate import DEFAULT_SCHEMA

DISCORD_MAX = 2**64 - 1
REALM_SLUG = "grand-lists"


class IdentityError(ValueError):
    """Safe domain failure, without credentials or SQL details."""


@dataclass(frozen=True)
class Account:
    id: int
    player_id: str | None
    discord_id: str | None
    role: str
    status: str


FIELDS = "id,player_id,discord_id,role,status"


def canonical_discord_id(value: str | int) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise IdentityError("Invalid Discord identity")
    raw = str(value)
    if not re.fullmatch(r"[1-9][0-9]{0,19}", raw) or int(raw) > DISCORD_MAX:
        raise IdentityError("Invalid Discord identity")
    return raw


class IdentityStore:
    def __init__(self, dsn: str, *, schema: str = DEFAULT_SCHEMA):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
            raise IdentityError("Invalid schema")
        self._dsn = dsn
        self._schema = schema

    @contextmanager
    def transaction(self):
        try:
            with psycopg.connect(self._dsn, connect_timeout=5) as conn:
                conn.execute("SET LOCAL lock_timeout = '10s'")
                conn.execute("SET LOCAL statement_timeout = '15s'")
                conn.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(self._schema)))
                yield conn
        except psycopg.IntegrityError:
            raise IdentityError("Identity or invitation already in use, or invalid") from None

    @staticmethod
    def _active(row):
        if not row or row[4] != "active":
            raise IdentityError("Account unavailable")
        return Account(*row)

    def _account(self, conn, account_id, *, admin=False):
        if type(account_id) is not int or account_id <= 0:
            raise IdentityError("Account unavailable")
        row = conn.execute(f"SELECT {FIELDS} FROM accounts WHERE id=%s FOR UPDATE", (account_id,)).fetchone()
        account = self._active(row)
        if admin and account.role != "admin":
            raise IdentityError("Administrator required")
        return account

    @staticmethod
    def _audit(conn, actor, action, subject=None):
        conn.execute("INSERT INTO admin_audit(actor_id,action,subject_id) VALUES (%s,%s,%s)", (actor,action,subject))

    def resolve_discord(self, verified_discord_id: str | int) -> Account:
        """Only use verified gateway/OAuth identity. Creates no knight."""
        discord_id = canonical_discord_id(verified_discord_id)
        with self.transaction() as conn:
            conn.execute("INSERT INTO accounts(discord_id) VALUES (%s) ON CONFLICT(discord_id) DO NOTHING", (discord_id,))
            row = conn.execute(f"SELECT {FIELDS} FROM accounts WHERE discord_id=%s FOR UPDATE", (discord_id,)).fetchone()
            return self._active(row)

    def get_account(self, authenticated_account_id: int) -> Account:
        with self.transaction() as conn:
            return self._account(conn, authenticated_account_id)

    def realm_id(self) -> int:
        with self.transaction() as conn:
            row = conn.execute("SELECT id FROM realms WHERE slug=%s", (REALM_SLUG,)).fetchone()
            if not row:
                raise IdentityError("Game realm unavailable")
            return row[0]

    def issue_invite(self, authenticated_admin_id: int, recipient_reference: str) -> str:
        """Return plaintext token once; delivery/HTTPS link composition belongs to adapter."""
        if not isinstance(recipient_reference, str):
            raise IdentityError("Invalid recipient reference")
        reference = recipient_reference.strip()
        if not 1 <= len(reference) <= 200 or any(ord(c) < 32 or ord(c) == 127 for c in reference):
            raise IdentityError("Invalid recipient reference")
        token = new_token()
        digest = token_digest(token, "invite")
        with self.transaction() as conn:
            self._account(conn, authenticated_admin_id, admin=True)
            conn.execute("""INSERT INTO invitations(digest,issued_by,recipient_reference,expires_at)
                            VALUES (%s,%s,%s,now()+interval '7 days')""",
                         (digest, authenticated_admin_id, reference))
            self._audit(conn, authenticated_admin_id, "invite_issued")
        return token

    def revoke_invite(self, authenticated_admin_id: int, digest: str) -> None:
        """Admin dashboard uses stored digest as row identifier, never raw token."""
        with self.transaction() as conn:
            self._account(conn, authenticated_admin_id, admin=True)
            row = conn.execute("""UPDATE invitations SET revoked_at=clock_timestamp()
                WHERE digest=%s AND revoked_at IS NULL AND consumed_at IS NULL RETURNING digest""", (digest,)).fetchone()
            if not row:
                raise IdentityError("Invitation unavailable")
            self._audit(conn, authenticated_admin_id, "invite_revoked")

    def redeem_invite(self, token: str, player_id: str, password: str) -> Account:
        # HTTP adapter must enforce throttling, CSRF and body-size limits before calling.
        digest = token_digest(token, "invite")
        login = canonical_player_id(player_id)
        hashed = hash_password(password)
        with self.transaction() as conn:
            row = conn.execute("""SELECT digest FROM invitations WHERE digest=%s
                    AND consumed_at IS NULL AND revoked_at IS NULL FOR UPDATE""", (digest,)).fetchone()
            if not row:
                raise IdentityError("Invitation unavailable")
            account = self._active(conn.execute(f"""INSERT INTO accounts(player_id,password_hash)
                    VALUES (%s,%s) RETURNING {FIELDS}""", (login, hashed)).fetchone())
            # Capture one database timestamp after acquiring row lock. Expiration or
            # duplicate login rolls back both account insert and token consumption.
            claim = conn.execute("""WITH stamp AS (SELECT clock_timestamp() AS at)
                UPDATE invitations SET consumed_at=stamp.at,consumed_by=%s FROM stamp
                WHERE digest=%s AND expires_at>stamp.at AND consumed_at IS NULL
                AND revoked_at IS NULL RETURNING digest""", (account.id,digest)).fetchone()
            if not claim:
                raise IdentityError("Invitation unavailable")
            self._audit(conn, account.id, "invite_redeemed", account.id)
            return account

    def issue_link(self, authenticated_account_id: int) -> str:
        """A single-use 10-minute challenge for adding a missing login method."""
        token = new_token()
        with self.transaction() as conn:
            account = self._account(conn, authenticated_account_id)
            if account.player_id is not None and account.discord_id is not None:
                raise IdentityError("Both login methods are already linked")
            direction = "discord" if account.discord_id is None else "web"
            conn.execute("""INSERT INTO link_tokens(digest,account_id,direction,expires_at)
                VALUES (%s,%s,%s,now()+interval '10 minutes')""",
                (token_digest(token,"link"),account.id,direction))
        return token

    def _link_account(self, conn, token, direction, *, purpose="link"):
        digest = token_digest(token, purpose)
        row = conn.execute("""SELECT account_id FROM link_tokens WHERE digest=%s
            AND direction=%s AND consumed_at IS NULL AND revoked_at IS NULL""",
            (digest,direction)).fetchone()
        if not row:
            raise IdentityError("Link unavailable")
        account = self._account(conn, row[0])
        claimed = conn.execute("""WITH stamp AS (SELECT clock_timestamp() AS at)
            UPDATE link_tokens SET consumed_at=stamp.at FROM stamp
            WHERE digest=%s AND expires_at>stamp.at AND consumed_at IS NULL
            AND revoked_at IS NULL RETURNING digest""", (digest,)).fetchone()
        if not claimed:
            raise IdentityError("Link unavailable")
        return account

    def attach_discord(self, token: str, verified_discord_id: str | int) -> Account:
        """Proof of Discord control comes from verified gateway/OAuth, never a form."""
        discord_id = canonical_discord_id(verified_discord_id)
        with self.transaction() as conn:
            account = self._link_account(conn, token, "discord")
            if account.discord_id is not None or account.player_id is None:
                raise IdentityError("Link unavailable")
            updated = self._active(conn.execute(f"""UPDATE accounts SET discord_id=%s
                WHERE id=%s RETURNING {FIELDS}""", (discord_id,account.id)).fetchone())
            self._audit(conn, account.id, "discord_linked", account.id)
            return updated

    def attach_web(self, token: str, player_id: str, password: str) -> Account:
        """Bearer token issued only from authenticated Discord account; never overwrites."""
        login = canonical_player_id(player_id)
        hashed = hash_password(password)
        with self.transaction() as conn:
            account = self._link_account(conn, token, "web")
            if account.player_id is not None or account.discord_id is None:
                raise IdentityError("Link unavailable")
            updated = self._active(conn.execute(f"""UPDATE accounts SET player_id=%s,password_hash=%s
                WHERE id=%s RETURNING {FIELDS}""", (login,hashed,account.id)).fetchone())
            self._audit(conn, account.id, "web_linked", account.id)
            return updated

    def knight_id(self, authenticated_account_id: int) -> int | None:
        with self.transaction() as conn:
            account = self._account(conn, authenticated_account_id)
            row = conn.execute("SELECT id FROM knights WHERE account_id=%s", (account.id,)).fetchone()
            return row[0] if row else None
