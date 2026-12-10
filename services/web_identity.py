"""Web identity using existing schema 6; compatible with the pinned Discord gateway."""
import secrets
from services.royal_admin import RoyalStore
from services.identity import Account,FIELDS,IdentityError
from services.account_security import canonical_player_id,hash_password,verify_password,new_token,token_digest

# Valid dummy hash provides comparable work for absent/suspended identities.
DUMMY_HASH=hash_password(secrets.token_urlsafe(32))

class WebIdentity(RoyalStore):
    def login(self,player_id,password):
        login=canonical_player_id(player_id)
        with self.transaction() as conn:
            row=conn.execute("SELECT id,password_hash,status FROM accounts WHERE player_id=%s",(login,)).fetchone()
        candidate=row[1] if row and row[2]=="active" else DUMMY_HASH
        valid=verify_password(password,candidate)
        if not valid or not row or row[2]!="active":raise IdentityError("Invalid credentials")
        token=new_token()
        with self.transaction() as conn:
            account=self._account(conn,row[0])
            current=conn.execute("SELECT password_hash FROM accounts WHERE id=%s",(account.id,)).fetchone()[0]
            if current!=candidate:raise IdentityError("Invalid credentials")
            conn.execute("INSERT INTO sessions(digest,account_id,expires_at) VALUES (%s,%s,clock_timestamp()+interval '7 days')",
                (token_digest(token,"session"),account.id))
        return token

    def session_account(self,token):
        try:digest=token_digest(token,"session")
        except ValueError:return None
        with self.transaction() as conn:
            row=conn.execute("""SELECT a.id,a.player_id,a.discord_id,a.role,a.status
                FROM sessions s JOIN accounts a ON a.id=s.account_id
                WHERE s.digest=%s AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()
                  AND a.status='active'""",(digest,)).fetchone()
            return Account(*row) if row else None

    def logout(self,token):
        try:digest=token_digest(token,"session")
        except ValueError:return
        with self.transaction() as conn:
            conn.execute("UPDATE sessions SET revoked_at=clock_timestamp() WHERE digest=%s AND revoked_at IS NULL",(digest,))

    def anonymous_recovery(self,player_id):
        try:login=canonical_player_id(player_id)
        except ValueError:return
        with self.transaction() as conn:
            row=conn.execute("SELECT id FROM accounts WHERE player_id=%s AND status='active' AND role='player' FOR UPDATE",(login,)).fetchone()
            if not row:return
            conn.execute("""INSERT INTO reset_requests(account_id)
                SELECT %s WHERE NOT EXISTS(SELECT 1 FROM reset_requests WHERE account_id=%s
                  AND (state='pending' OR requested_at>clock_timestamp()-interval '5 minutes'))
                ON CONFLICT DO NOTHING""",(row[0],row[0]))

    def linked_summary(self,session):
        """Read only the knight attached to this currently valid session."""
        try:digest=token_digest(session,"session")
        except ValueError:raise IdentityError("Session unavailable") from None
        with self.transaction() as conn:
            row=conn.execute("""SELECT a.id,a.player_id,a.discord_id,a.role,a.status,k.name
                FROM sessions s JOIN accounts a ON a.id=s.account_id
                LEFT JOIN knights k ON k.account_id=a.id
                WHERE s.digest=%s AND s.revoked_at IS NULL AND s.expires_at>clock_timestamp()
                AND a.status='active'""",(digest,)).fetchone()
            if not row:raise IdentityError("Session unavailable")
            return {"account":Account(*row[:5]),"knight":row[5]}

    def issue_discord_seal(self,session,password):
        """Reauthenticate and issue a link under the account lock."""
        digest=token_digest(session,"session")
        with self.transaction() as conn:
            row=conn.execute("SELECT account_id FROM sessions WHERE digest=%s",(digest,)).fetchone()
            if not row:raise IdentityError("Session unavailable")
            account=self._account(conn,row[0])
            valid=conn.execute("""SELECT 1 FROM sessions WHERE digest=%s AND account_id=%s
                AND revoked_at IS NULL AND expires_at>clock_timestamp()""",(digest,account.id)).fetchone()
            if not valid or not account.player_id or account.discord_id:raise IdentityError("Link unavailable")
            hashed=conn.execute("SELECT password_hash FROM accounts WHERE id=%s",(account.id,)).fetchone()[0]
            if not verify_password(password,hashed):raise IdentityError("Passphrase not accepted")
            conn.execute("""UPDATE link_tokens SET revoked_at=clock_timestamp()
                WHERE account_id=%s AND direction='discord' AND consumed_at IS NULL AND revoked_at IS NULL""",(account.id,))
            token=new_token()
            conn.execute("""INSERT INTO link_tokens(digest,account_id,direction,expires_at)
                VALUES (%s,%s,'discord',clock_timestamp()+interval '10 minutes')""",(token_digest(token,"link"),account.id))
            return token
