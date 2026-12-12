"""Trusted administrative and account recovery services.
Actor identity must come from verified gateway/session, never user input.
No email, automatic account merges, passwords or bearer secrets in audits.
"""
from datetime import timedelta
from uuid import UUID
from psycopg.types.json import Jsonb
from services.account_security import canonical_player_id,hash_password,new_token,token_digest
from services.identity import IdentityError,canonical_discord_id,FIELDS,Account
from services.shared_honours import HonoursStore
from services.shared_gameplay import GameplayError
from services.character_rules import validate_stats
from services.progression import standard_info
from services.economy_rules import STANDARDS
from services.evolution import RESPEC_COOLDOWN_DAYS

BOOTSTRAP_LOCK=298005


def integer(value):
    if type(value) is not int or not 0<value<2**63:
        raise IdentityError("Invalid identifier")
    return value


class RoyalStore(HonoursStore):
    def bootstrap_admin(self,verified_operator_discord_id):
        """Offline/operator-configured initial owner only. Never a slash command."""
        discord=canonical_discord_id(verified_operator_discord_id)
        with self.transaction() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)",(BOOTSTRAP_LOCK,))
            current=conn.execute("SELECT id,discord_id,status FROM accounts WHERE role='admin'").fetchall()
            if current:
                if len(current)==1 and current[0][1]==discord and current[0][2]=="active":
                    return current[0][0]
                raise IdentityError("Administrator already provisioned; operator review required")
            conn.execute("INSERT INTO accounts(discord_id) VALUES (%s) ON CONFLICT(discord_id) DO NOTHING",(discord,))
            row=conn.execute(f"SELECT {FIELDS} FROM accounts WHERE discord_id=%s FOR UPDATE",(discord,)).fetchone()
            account=self._active(row)
            conn.execute("UPDATE accounts SET role='admin' WHERE id=%s",(account.id,))
            self._audit(conn,account.id,"initial_admin_provisioned",account.id)
            return account.id

    def issue_admin_login(self,actor):
        """Only a verified gateway administrator may mint a dedicated login seal."""
        token=new_token()
        with self.transaction() as conn:
            account=self._account(conn,actor,admin=True)
            if not account.discord_id:raise IdentityError("Administrator seal unavailable")
            # Separate digest purpose prevents redemption as a linking token.
            conn.execute("""UPDATE link_tokens SET revoked_at=clock_timestamp()
                WHERE account_id=%s AND direction='web' AND consumed_at IS NULL
                AND revoked_at IS NULL""",(account.id,))
            conn.execute("""INSERT INTO link_tokens(digest,account_id,direction,expires_at)
                VALUES (%s,%s,'web',clock_timestamp()+interval '10 minutes')""",
                (token_digest(token,"admin-login"),account.id))
            self._audit(conn,account.id,"admin_login_seal_issued",account.id)
        return token

    def admin_overview(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            counts={}
            for name in ("accounts","knights","horses","matches","tournaments","houses","invitations","reset_requests"):
                # Fixed allowlist only.
                counts[name]=conn.execute("SELECT count(*) FROM "+name).fetchone()[0]
            counts["pending_resets"]=conn.execute("SELECT count(*) FROM reset_requests WHERE state='pending'").fetchone()[0]
            counts["suspended"]=conn.execute("SELECT count(*) FROM accounts WHERE status='suspended'").fetchone()[0]
            counts["schema"]=conn.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]
            return counts

    def admin_players(self,actor,after=0):
        if type(after) is not int or after<0:raise IdentityError("Invalid cursor")
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            return [{"id":a,"player_id":p,"discord_id":d,"role":role,"status":s,"knight":k}
                for a,p,d,role,s,k in conn.execute("""SELECT a.id,a.player_id,a.discord_id,a.role,a.status,k.name
                FROM accounts a LEFT JOIN knights k ON k.account_id=a.id
                WHERE a.id>%s ORDER BY a.id LIMIT 20""",(after,))]

    def inspect_player(self,actor,target):
        integer(target)
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            row=conn.execute("""SELECT a.id,a.player_id,a.discord_id,a.role,a.status,k.id,k.name,p.gold,p.xp
                FROM accounts a LEFT JOIN knights k ON k.account_id=a.id
                LEFT JOIN knight_progression p ON p.knight_id=k.id WHERE a.id=%s""",(target,)).fetchone()
            if not row:raise IdentityError("Account unavailable")
            return dict(zip(("id","player_id","discord_id","role","status","knight_id","knight","gold","xp"),row))

    def _admin_target(self,conn,actor,target):
        integer(actor);integer(target)
        if actor==target:raise IdentityError("Cannot perform this operation on yourself")
        rows={}
        for aid in sorted((actor,target)):
            row=conn.execute(f"SELECT {FIELDS} FROM accounts WHERE id=%s FOR UPDATE",(aid,)).fetchone()
            if not row:raise IdentityError("Account unavailable")
            rows[aid]=Account(*row)
        if rows[actor].role!="admin" or rows[actor].status!="active" or rows[target].role=="admin":
            raise IdentityError("Administrator required; administrator accounts protected")
        return rows[target]

    def _revoke(self,conn,target,*,resets=True):
        conn.execute("UPDATE sessions SET revoked_at=clock_timestamp() WHERE account_id=%s AND revoked_at IS NULL",(target,))
        conn.execute("UPDATE link_tokens SET revoked_at=clock_timestamp() WHERE account_id=%s AND revoked_at IS NULL AND consumed_at IS NULL",(target,))
        if resets:
            conn.execute("UPDATE password_reset_tokens SET revoked_at=clock_timestamp() WHERE account_id=%s AND revoked_at IS NULL AND consumed_at IS NULL",(target,))

    def set_suspended(self,actor,target,suspended):
        if type(suspended) is not bool:raise IdentityError("Invalid state")
        with self.transaction() as conn:
            account=self._admin_target(conn,actor,target)
            status="suspended" if suspended else "active"
            if account.status==status:return
            conn.execute("UPDATE accounts SET status=%s WHERE id=%s",(status,target))
            if suspended:
                self._revoke(conn,target)
                conn.execute("""UPDATE reset_requests SET state='cancelled',decided_by=%s,decided_at=clock_timestamp()
                    WHERE account_id=%s AND state='pending'""",(actor,target))
                conn.execute("""UPDATE challenges SET status='cancelled' WHERE status IN ('pending','accepted')
                    AND (challenger_id IN (SELECT id FROM knights WHERE account_id=%s)
                    OR opponent_id IN (SELECT id FROM knights WHERE account_id=%s))""",(target,target))
            self._audit(conn,actor,"account_"+status,target)

    def revoke_access(self,actor,target):
        with self.transaction() as conn:
            self._admin_target(conn,actor,target)
            self._revoke(conn,target)
            self._audit(conn,actor,"access_tokens_revoked",target)

    def admin_invites(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            return [{"ref":str(ref),"recipient":recipient,"expires":expiry.isoformat(),"state":state}
                for ref,recipient,expiry,state in conn.execute("""SELECT admin_ref,recipient_reference,expires_at,
                CASE WHEN consumed_at IS NOT NULL THEN 'used' WHEN revoked_at IS NOT NULL THEN 'revoked'
                WHEN expires_at<=clock_timestamp() THEN 'expired' ELSE 'open' END
                FROM invitations ORDER BY created_at DESC LIMIT 20""")]

    def revoke_invite_ref(self,actor,reference):
        try:ref=UUID(str(reference))
        except (ValueError,TypeError):raise IdentityError("Invalid invitation reference") from None
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            if not conn.execute("""UPDATE invitations SET revoked_at=clock_timestamp() WHERE admin_ref=%s
                AND consumed_at IS NULL AND revoked_at IS NULL RETURNING admin_ref""",(ref,)).fetchone():
                raise IdentityError("Invitation unavailable")
            self._audit(conn,actor,"invite_revoked")

    def request_reset(self,actor):
        """Verified account only; anonymous web request adapter comes later."""
        with self.transaction() as conn:
            account=self._account(conn,actor)
            if not account.player_id:raise IdentityError("No web password on this account")
            pending=conn.execute("SELECT id FROM reset_requests WHERE account_id=%s AND state='pending'",(actor,)).fetchone()
            if pending:return pending[0]
            recent=conn.execute("""SELECT 1 FROM reset_requests WHERE account_id=%s
                AND requested_at>clock_timestamp()-interval '5 minutes'""",(actor,)).fetchone()
            if recent:raise IdentityError("Please allow five minutes between requests")
            return conn.execute("INSERT INTO reset_requests(account_id) VALUES (%s) RETURNING id",(actor,)).fetchone()[0]

    def reset_queue(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            return [{"id":rid,"account":aid,"player_id":p,"requested":at.isoformat()} for rid,aid,p,at in conn.execute(
                """SELECT r.id,a.id,a.player_id,r.requested_at FROM reset_requests r JOIN accounts a ON a.id=r.account_id
                WHERE r.state='pending' ORDER BY r.requested_at LIMIT 20""")]

    def decide_reset(self,actor,request,approve,*,identity_verified=False):
        integer(request)
        if type(approve) is not bool or (approve and identity_verified is not True):
            raise IdentityError("Verify identity out of band before approving")
        with self.transaction() as conn:
            ref=conn.execute("SELECT account_id FROM reset_requests WHERE id=%s",(request,)).fetchone()
            if not ref:raise IdentityError("Reset request unavailable")
            target=ref[0]
            account=self._admin_target(conn,actor,target)
            if account.status!="active" or not account.player_id:raise IdentityError("Account unavailable")
            row=conn.execute("SELECT state FROM reset_requests WHERE id=%s FOR UPDATE",(request,)).fetchone()
            if not row or row[0]!="pending":raise IdentityError("Reset already decided")
            conn.execute("UPDATE reset_requests SET state=%s,decided_by=%s,decided_at=clock_timestamp() WHERE id=%s",
                ("approved" if approve else "denied",actor,request))
            token=None
            if approve:
                conn.execute("UPDATE password_reset_tokens SET revoked_at=clock_timestamp() WHERE account_id=%s AND consumed_at IS NULL AND revoked_at IS NULL",(target,))
                token=new_token()
                conn.execute("""INSERT INTO password_reset_tokens(digest,request_id,account_id,expires_at)
                    VALUES (%s,%s,%s,clock_timestamp()+interval '30 minutes')""",(token_digest(token,"reset"),request,target))
            self._audit(conn,actor,"reset_approved" if approve else "reset_denied",target)
            return token

    def redeem_reset(self,token,password):
        """Future HTTPS POST adapter must provide CSRF and rate limiting."""
        digest=token_digest(token,"reset")
        hashed=hash_password(password)
        with self.transaction() as conn:
            row=conn.execute("SELECT account_id FROM password_reset_tokens WHERE digest=%s",(digest,)).fetchone()
            if not row:raise IdentityError("Reset unavailable")
            target=row[0]
            self._account(conn,target)
            used=conn.execute("""WITH stamp AS (SELECT clock_timestamp() AS at)
                UPDATE password_reset_tokens SET consumed_at=stamp.at FROM stamp
                WHERE digest=%s AND consumed_at IS NULL AND revoked_at IS NULL AND expires_at>stamp.at
                RETURNING account_id""",(digest,)).fetchone()
            if not used:raise IdentityError("Reset unavailable")
            conn.execute("UPDATE accounts SET password_hash=%s WHERE id=%s",(hashed,target))
            self._revoke(conn,target)
            conn.execute("""UPDATE reset_requests SET state='cancelled',decided_by=%s,decided_at=clock_timestamp()
                WHERE account_id=%s AND state='pending'""",(target,target))
            self._audit(conn,target,"password_reset_completed",target)

    def audit_recent(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            return [{"at":at.isoformat(),"actor":a,"action":act,"subject":sub} for at,a,act,sub in conn.execute(
                "SELECT created_at,actor_id,action,subject_id FROM admin_audit ORDER BY id DESC LIMIT 20")]

    def diagnostics(self,actor):
        result=self.admin_overview(actor)
        from services.asset_health import audit_assets
        report=audit_assets()
        return {**result,"art_present":report["present"],"art_expected":report["expected"],"art_invalid":len(report["errors"])}

    def respec(self,actor,stats):
        validate_stats(stats)
        with self.transaction() as conn:
            # Same realm-before-account order as tournament registration.
            realm=self._realm(conn)
            kid,_,_,current=self._knight(conn,actor)
            self._idle(conn,kid)
            if current==stats:raise GameplayError("No changes to allocation.")
            if conn.execute("""SELECT 1 FROM tournament_entries e JOIN tournaments t ON t.id=e.tournament_id
                WHERE e.knight_id=%s AND t.status IN ('registration','active')""",(kid,)).fetchone():
                raise GameplayError("Leave or finish your tournament before reallocating.")
            last=conn.execute("SELECT last_respec_at FROM knights WHERE id=%s",(kid,)).fetchone()[0]
            now=self._now(conn)
            if last and now<last+timedelta(days=RESPEC_COOLDOWN_DAYS):
                raise GameplayError("Respec has a 14-day cooldown.")
            conn.execute("UPDATE knights SET attributes=%s,last_respec_at=%s WHERE id=%s",(Jsonb(stats),now,kid))

    def standard(self,actor,key=None):
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            details=self._progression(conn,kid)[2]
            history=self._history(conn,kid,realm)
            choices={k:standard_info(realm,kid,k,history) for k in STANDARDS}
            if key is not None:
                self._idle(conn,kid)
                if not isinstance(key,str) or key not in choices or not choices[key]["earned"]:
                    raise GameplayError("Standard not earned.")
                conn.execute("UPDATE knight_progression SET details=details || %s WHERE knight_id=%s",(Jsonb({"standard":key}),kid))
                details["standard"]=key
            return {"selected":details.get("standard","none"),"choices":choices}
