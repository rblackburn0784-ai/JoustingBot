"""Web identity using existing schema 6; compatible with the pinned Discord gateway."""
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from services.royal_admin import RoyalStore
from services.identity import Account,FIELDS,IdentityError,canonical_discord_id
from services.account_security import canonical_player_id,hash_password,verify_password,new_token,token_digest

# Valid dummy hash provides comparable work for absent/suspended identities.
DUMMY_HASH=hash_password(secrets.token_urlsafe(32))

_web_session=ContextVar("web_actor_session",default=None)
_web_pair=ContextVar("web_combat_pair",default=())

class WebIdentity(RoyalStore):
    @contextmanager
    def web_actor(self,session):
        account=self.session_account(session)
        if not account:raise IdentityError("Session unavailable")
        mark=_web_session.set((account.id,token_digest(session,"session")))
        try:yield account.id
        finally:_web_session.reset(mark)

    def _account(self,conn,account_id,*,admin=False):
        account=super()._account(conn,account_id,admin=admin)
        scoped=_web_session.get()
        if scoped is not None:
            if account.id!=scoped[0]:
                if not admin and account.id in _web_pair.get():return account
                raise IdentityError("Session unavailable")
            if not conn.execute("""SELECT 1 FROM sessions
                WHERE digest=%s AND account_id=%s AND revoked_at IS NULL
                AND expires_at>clock_timestamp()""",(scoped[1],account.id)).fetchone():
                raise IdentityError("Session unavailable")
        return account

    def _admin_target(self,conn,actor,target):
        account=super()._admin_target(conn,actor,target)
        # Both rows are already locked in the original sorted order.
        self._account(conn,actor,admin=True)
        return account

    def council_metrics(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor,admin=True)
            gold,xp=conn.execute("SELECT coalesce(sum(gold),0),coalesce(sum(xp),0) FROM knight_progression").fetchone()
            sessions=conn.execute("""SELECT count(DISTINCT s.account_id) FROM sessions s JOIN accounts a ON a.id=s.account_id
                WHERE s.revoked_at IS NULL AND s.expires_at>clock_timestamp() AND a.status='active'""").fetchone()[0]
            recent=conn.execute("SELECT count(*) FROM matches WHERE completed_at>clock_timestamp()-interval '24 hours'").fetchone()[0]
            modes=dict(conn.execute("SELECT mode,count(*) FROM matches GROUP BY mode"))
            blocked=[{"account":aid,"name":name,"event":str(eid)} for aid,name,eid in conn.execute("""SELECT a.id,k.name,t.id FROM accounts a JOIN knights k ON k.account_id=a.id
                JOIN tournament_entries e ON e.knight_id=k.id JOIN tournaments t ON t.id=e.tournament_id
                WHERE a.status='suspended' AND t.status IN ('registration','active') ORDER BY a.id LIMIT 50""")]
            return {"gold":int(gold),"xp":int(xp),"sessions":sessions,"recent_matches":recent,"modes":modes,"blocked":blocked}

    def _pair(self,conn,a,b):
        scoped=_web_session.get()
        if scoped is None:return super()._pair(conn,a,b)
        if scoped[0] not in (a,b) and set(_web_pair.get())!={a,b}:raise IdentityError("Session unavailable")
        mark=_web_pair.set((a,b))
        try:return super()._pair(conn,a,b)
        finally:_web_pair.reset(mark)

    def _event_pair(self,conn,actor,a,b):
        # Only called by next_bout after selecting the persisted next pairing.
        # The caller cannot choose these account IDs. Keep original lock order;
        # the operator is checked (including session and admin role) by super.
        scoped=_web_session.get()
        if scoped is None:return super()._event_pair(conn,actor,a,b)
        if scoped[0]!=actor:raise IdentityError("Session unavailable")
        mark=_web_pair.set((a,b))
        try:return super()._event_pair(conn,actor,a,b)
        finally:_web_pair.reset(mark)

    def yard_state(self,actor):
        from datetime import timezone,timedelta
        with self.transaction() as conn:
            kid,realm,_,_=self._knight(conn,actor)
            now=self._now(conn)
            day=now.astimezone(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
            xp=conn.execute("""SELECT coalesce(sum(r.xp_delta),0) FROM match_rewards r
                JOIN matches m ON m.id=r.match_id WHERE r.knight_id=%s AND m.mode='training'
                AND m.completed_at>=%s AND m.completed_at<%s""",(kid,day,day+timedelta(days=1))).fetchone()[0]
            cooldowns={key:max(0,int((at-now).total_seconds()+0.999)) for key,at in conn.execute(
                "SELECT action_key,available_at FROM cooldowns WHERE knight_id=%s",(kid,))}
            rows=conn.execute("""SELECT c.id,ka.name,kb.name,c.status,c.expires_at,c.details->>'arena'
                FROM challenges c JOIN knights ka ON ka.id=c.challenger_id JOIN knights kb ON kb.id=c.opponent_id
                WHERE (c.challenger_id=%s OR c.opponent_id=%s)
                ORDER BY c.expires_at DESC,c.id DESC LIMIT 30""".replace("c.arena_key","c.details->>'arena'"),(kid,kid))
            challenges=[{"id":str(cid),"a":a,"b":b,"status":"expired" if status=="pending" and at<=now else status,
                "expires_at":at.isoformat(),"arena":arena} for cid,a,b,status,at,arena in rows]
            busy=bool(conn.execute("""SELECT 1 FROM challenges WHERE (challenger_id=%s OR opponent_id=%s)
                AND (status='accepted' OR (status='pending' AND expires_at>clock_timestamp())) LIMIT 1""",(kid,kid)).fetchone())
            opponents=[{"account":aid,"name":name} for aid,name in conn.execute("""SELECT a.id,k.name FROM accounts a
                JOIN knights k ON k.account_id=a.id JOIN knight_loadouts l ON l.knight_id=k.id
                WHERE a.status='active' AND a.id<>%s AND k.realm_id=%s AND l.horse_id IS NOT NULL
                ORDER BY lower(k.name),a.id LIMIT 100""",(actor,realm))]
            history=[{"id":str(mid),"mode":mode,"at":at.isoformat(),"a":r["a"]["knight"],"b":r["b"]["knight"],
                "score_a":r["a"]["score"],"score_b":r["b"]["score"]} for mid,mode,at,r in conn.execute(
                """SELECT m.id,m.mode,m.completed_at,m.result FROM matches m JOIN match_participants p ON p.match_id=m.id
                WHERE p.knight_id=%s ORDER BY m.completed_at DESC,m.id DESC LIMIT 30""",(kid,))]
            return {"xp_today":int(xp),"cooldowns":cooldowns,"challenges":challenges,"busy":busy,"opponents":opponents,"history":history}

    def yard_challenge(self,actor,cid):
        from services.shared_combat import _uuid
        with self.transaction() as conn:
            ids,a,b,row=self._challenge(conn,actor,_uuid(cid))
            seat="a" if actor==ids[0] else "b"
            plans=row[5].get("plans",{})
            match=conn.execute("SELECT id FROM matches WHERE challenge_id=%s",(_uuid(cid),)).fetchone()
            now=self._now(conn)
            return {"id":str(cid),"a":a[2],"b":b[2],"status":"expired" if row[3]=="pending" and row[4]<=now else row[3],
                "arena":row[5]["arena"],"expires_at":row[4].isoformat(),"seconds":max(0,int((row[4]-now).total_seconds()+0.999)),
                "your_seat":seat,"locked_a":"a" in plans,"locked_b":"b" in plans,"your_plan":plans.get(seat),
                "match":str(match[0]) if match else None}

    def yard_treatment(self,actor,receipt):
        from services.shared_combat import _uuid
        from services.shared_gameplay import GameplayError
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            row=conn.execute("SELECT outcome FROM injury_treatments WHERE id=%s AND knight_id=%s",(_uuid(receipt),kid)).fetchone()
            if not row:raise GameplayError("Treatment unavailable")
            return row[0]

    def yard_drill(self,actor,key):
        from services.shared_gameplay import GameplayError
        from services.drills import DRILLS
        if key not in DRILLS:raise GameplayError("Unknown drill")
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            row=conn.execute("""SELECT day,roll,bonus,target,success FROM drill_attempts
                WHERE knight_id=%s AND drill_key=%s ORDER BY day DESC LIMIT 1""",(kid,key)).fetchone()
            if not row:raise GameplayError("Drill unavailable")
            return dict(zip(("day","roll","bonus","target","success"),row))

    def knight_status(self,actor):
        with self.transaction() as conn:
            self._account(conn,actor)
            row=conn.execute("""SELECT k.name,p.gold,p.xp,
                (SELECT count(*) FROM injuries i WHERE i.knight_id=k.id AND i.recovers_at>clock_timestamp())
                FROM knights k JOIN knight_progression p ON p.knight_id=k.id
                WHERE k.account_id=%s""",(actor,)).fetchone()
            return dict(zip(("name","gold","xp","injuries"),row)) if row else None

    def knight_career(self,actor):
        from services.competition import aggregate
        from services.progression import prestige,reputation
        from services.evolution import RESPEC_COOLDOWN_DAYS
        from datetime import timedelta
        with self.transaction() as conn:
            kid,realm,_,_=self._knight(conn,actor)
            history=self._history(conn,kid,realm)
            records,_=aggregate(realm,history)
            points,tier=prestige(realm,kid,history)
            last=conn.execute("SELECT last_respec_at FROM knights WHERE id=%s",(kid,)).fetchone()[0]
            now=self._now(conn)
            available=last+timedelta(days=RESPEC_COOLDOWN_DAYS) if last else now
            busy=bool(conn.execute("""SELECT 1 FROM challenges WHERE (challenger_id=%s OR opponent_id=%s)
              AND (status='accepted' OR (status='pending' AND expires_at>clock_timestamp())) LIMIT 1""",(kid,kid)).fetchone())
            event=bool(conn.execute("""SELECT 1 FROM tournament_entries e JOIN tournaments t ON t.id=e.tournament_id
                WHERE e.knight_id=%s AND t.status IN ('registration','active')""",(kid,)).fetchone())
            return {"record":records.get(kid,{}),"prestige":points,"tier":tier,
                "reputation":reputation(realm,kid,history),"respec_at":available.isoformat(),
                "respec_ready":available<=now and not busy and not event,
                "busy":busy,"tournament":event}

    def stable_career(self,actor):
        from services.competition import aggregate
        with self.transaction() as conn:
            kid,realm,_,_=self._knight(conn,actor)
            _,horses=aggregate(realm,self._history(conn,kid,realm))
            busy=bool(conn.execute("""SELECT 1 FROM challenges WHERE (challenger_id=%s OR opponent_id=%s)
              AND (status='accepted' OR (status='pending' AND expires_at>clock_timestamp())) LIMIT 1""",(kid,kid)).fetchone())
            return {"records":{str(hid):horses.get(str(hid),{}) for (hid,) in conn.execute("SELECT id FROM horses WHERE knight_id=%s",(kid,))},"busy":busy}

    def armoury_progress(self,actor):
        from services.progression import progress
        with self.transaction() as conn:
            kid,realm,_,_=self._knight(conn,actor)
            busy=bool(conn.execute("""SELECT 1 FROM challenges WHERE (challenger_id=%s OR opponent_id=%s)
                AND (status='accepted' OR (status='pending' AND expires_at>clock_timestamp())) LIMIT 1""",(kid,kid)).fetchone())
            return {"progress":progress(realm,kid,self._history(conn,kid,realm)),"busy":busy}

    def _claim_admin_seal(self,conn,seal):
        digest=token_digest(seal,"admin-login")
        dedicated=conn.execute("SELECT 1 FROM link_tokens WHERE digest=%s AND direction='web'",(digest,)).fetchone()
        account=self._link_account(conn,seal,"web",purpose="admin-login" if dedicated else "link")
        if account.role!="admin" or not account.discord_id or (not dedicated and account.player_id is not None):
            raise IdentityError("Administrator seal unavailable")
        return account

    def owner_exists(self,owner_id):
        owner=canonical_discord_id(owner_id)
        with self.transaction() as conn:
            return bool(conn.execute("SELECT 1 FROM accounts WHERE discord_id=%s AND role='admin' AND status='active'",(owner,)).fetchone())

    def setup_owner_password(self,owner_id,seal,password):
        """Initial credential enrollment, bound to the existing verified owner.
        Never create an account, grant a role or overwrite an existing password.
        A generated internal registry alias satisfies the original schema only.
        """
        owner=canonical_discord_id(owner_id)
        hashed=hash_password(password)
        token=new_token()
        with self.transaction() as conn:
            account=self._claim_admin_seal(conn,seal)
            if account.discord_id!=owner or account.player_id is not None:
                raise IdentityError("Owner setup unavailable")
            alias="adm_"+secrets.token_hex(10)
            conn.execute("UPDATE accounts SET player_id=%s,password_hash=%s WHERE id=%s",(alias,hashed,account.id))
            conn.execute("UPDATE link_tokens SET revoked_at=clock_timestamp() WHERE account_id=%s AND consumed_at IS NULL AND revoked_at IS NULL",(account.id,))
            conn.execute("UPDATE sessions SET revoked_at=clock_timestamp() WHERE account_id=%s AND revoked_at IS NULL",(account.id,))
            conn.execute("INSERT INTO sessions(digest,account_id,expires_at) VALUES (%s,%s,clock_timestamp()+interval '7 days')",(token_digest(token,"session"),account.id))
            self._audit(conn,account.id,"owner_password_enrolled",account.id)
        return token

    def login_verified_discord(self,verified_discord_id,*,owner_id=None):
        """Only call after server-side OAuth identity verification.
        Existing active accounts only; no creation, linking or role grants.
        """
        identity=canonical_discord_id(verified_discord_id)
        token=new_token()
        with self.transaction() as conn:
            row=conn.execute("SELECT id FROM accounts WHERE discord_id=%s",(identity,)).fetchone()
            if not row:raise IdentityError("Existing invited account required")
            account=self._account(conn,row[0])
            if account.discord_id!=identity:raise IdentityError("Account unavailable")
            if owner_id and identity==owner_id and account.role!="admin":
                raise IdentityError("Owner role not provisioned")
            conn.execute("INSERT INTO sessions(digest,account_id,expires_at) VALUES (%s,%s,clock_timestamp()+interval '7 days')",(token_digest(token,"session"),account.id))
            if account.role=="admin":self._audit(conn,account.id,"admin_discord_oauth_login",account.id)
        return token,account

    def login_owner(self,owner_id,discord_id,password):
        """Direct sign-in by Discord ID and existing passphrase; no seal needed."""
        owner=canonical_discord_id(owner_id)
        try:identity=canonical_discord_id(discord_id)
        except ValueError:identity=None
        with self.transaction() as conn:
            row=conn.execute("SELECT id,password_hash FROM accounts WHERE discord_id=%s AND role='admin' AND status='active'",(owner,)).fetchone() if identity==owner else None
        candidate=row[1] if row and row[1] else DUMMY_HASH
        valid=verify_password(password,candidate)
        if not valid or not row or not row[1]:raise IdentityError("Invalid credentials")
        token=new_token()
        with self.transaction() as conn:
            account=self._account(conn,row[0],admin=True)
            current=conn.execute("SELECT password_hash FROM accounts WHERE id=%s",(account.id,)).fetchone()[0]
            if account.discord_id!=owner or current!=candidate:raise IdentityError("Invalid credentials")
            conn.execute("INSERT INTO sessions(digest,account_id,expires_at) VALUES (%s,%s,clock_timestamp()+interval '7 days')",(token_digest(token,"session"),account.id))
            self._audit(conn,account.id,"owner_password_login",account.id)
        return token

    def login_admin(self,seal):
        """Exchange a Discord-issued seal for an eight-hour admin session.

        Dedicated seals work for linked or Discord-only administrators. Legacy
        web-link seals work only for an unlinked admin on the pinned gateway.
        Failed authorization rolls back consumption. Never accept a Discord ID,
        create an account, attach credentials or grant a role here.
        """
        token=new_token()
        with self.transaction() as conn:
            account=self._claim_admin_seal(conn,seal)
            conn.execute("""INSERT INTO sessions(digest,account_id,expires_at)
                VALUES (%s,%s,clock_timestamp()+interval '8 hours')""",(token_digest(token,"session"),account.id))
            self._audit(conn,account.id,"admin_web_login",account.id)
        return token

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
            row=conn.execute("SELECT account_id FROM sessions WHERE digest=%s",(digest,)).fetchone()
            if row:
                # Same account-first order as gameplay and password resets.
                conn.execute("SELECT id FROM accounts WHERE id=%s FOR UPDATE",(row[0],))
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
