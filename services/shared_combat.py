"""Trusted PostgreSQL combat operations; no public HTTP/Discord adapter yet.

All player mutations lock accounts in ascending order, then their knights.
Challenges, journals, rewards, cooldowns and injury events commit atomically.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta, timezone
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from services.arenas import ARENAS
from services.combat import Fighter, run_single_match
from services.economy_rules import STARTER, GOLD_PER_JOUST, GOLD_WIN_BONUS, GOLD_DRAW_BONUS
from services.injuries import make_events, PENALTY_CAP
from services.shared_gameplay import GameplayError
from services.shared_care import CareStore, bond_state, next_support
from services.tactics import TacticPlan
from services.training import (opponent, adaptive_tactics, TRAIN_COOLDOWN_SECONDS,
    TRAIN_XP_PER_BOUT, TRAIN_DAILY_XP_CAP)

ENGINE_VERSION = "2.9.6a"
CHALLENGE_TIMEOUT = 240
CHALLENGE_COOLDOWN = 30


def _uuid(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise GameplayError("Match or challenge unavailable") from None


def _plan(plan):
    if not isinstance(plan, TacticPlan):
        raise GameplayError("Invalid tactics")
    return TacticPlan(**plan.as_dict())


class CombatStore(CareStore):
    def _pair(self, conn, a, b):
        if type(a) is not int or type(b) is not int or a <= 0 or b <= 0 or a == b:
            raise GameplayError("Invalid opponent")
        ids = sorted((a,b))
        for actor in ids:
            self._account(conn,actor)
        rows = {actor:self._knight(conn,actor) for actor in ids}
        if rows[a][1] != rows[b][1]:
            raise GameplayError("Different game realms")
        return rows[a],rows[b]

    def _challenge(self, conn, actor, challenge):
        # Discover immutable participants without a row lock, then acquire
        # account/knight locks in the same order as challenge creation.
        row = conn.execute("""SELECT ka.account_id,kb.account_id
            FROM challenges c JOIN knights ka ON ka.id=c.challenger_id
            JOIN knights kb ON kb.id=c.opponent_id WHERE c.id=%s""",(challenge,)).fetchone()
        if not row or type(actor) is not int or actor not in row:
            raise GameplayError("Challenge unavailable")
        a,b = self._pair(conn,*row)
        current = conn.execute("""SELECT realm_id,challenger_id,opponent_id,status,
            expires_at,details FROM challenges WHERE id=%s FOR UPDATE""",(challenge,)).fetchone()
        if not current or current[:3] != (a[1],a[0],b[0]):
            raise GameplayError("Challenge unavailable")
        return row,a,b,current

    def _now(self, conn):
        return conn.execute("SELECT clock_timestamp()").fetchone()[0]

    def _pending(self, conn, row):
        if row[3] != "pending" or row[4] <= self._now(conn):
            raise GameplayError("Challenge is no longer open")

    def _cooldown(self, conn, kid, action, seconds):
        now = self._now(conn)
        row = conn.execute("SELECT available_at FROM cooldowns WHERE knight_id=%s AND action_key=%s",(kid,action)).fetchone()
        if row and row[0] > now:
            raise GameplayError("Action is on cooldown")
        conn.execute("""INSERT INTO cooldowns(knight_id,action_key,available_at)
            VALUES (%s,%s,%s) ON CONFLICT(knight_id,action_key)
            DO UPDATE SET available_at=EXCLUDED.available_at""",(kid,action,now+timedelta(seconds=seconds)))

    def _fighter(self, conn, knight, *, competitive=False):
        kid,realm,name,stats = knight
        mount,gear = conn.execute("SELECT horse_id,equipment FROM knight_loadouts WHERE knight_id=%s",(kid,)).fetchone()
        if not mount:
            raise GameplayError("Both riders need a bound horse")
        hid,horse_name,breed,details = self._owned_horse(conn,kid,mount)
        gear = {**STARTER,**gear,**details.get("gear",{})}
        wounds = conn.execute("""SELECT details FROM injuries WHERE knight_id=%s
            AND recovers_at>clock_timestamp() ORDER BY recovers_at DESC,id DESC""",(kid,)).fetchall()
        effective = dict(stats)
        affected = set()
        for (wound,) in wounds:
            stat = wound.get("stat")
            if len(affected) >= PENALTY_CAP:
                break
            if stat in effective and stat not in affected:
                effective[stat] = max(1,effective[stat]-1)
                affected.add(stat)
        support = next_support(conn,kid,self._now(conn)) if competitive else None
        if support and affected:
            # Preserve the original stat allocation order, not JSONB key order.
            from services.character_rules import STATS
            first = next(stat for stat in STATS if stat in affected)
            effective[first] = stats[first]
        bond = bond_state(conn,kid,hid,self._now(conn))
        fighter = Fighter(kid,name,horse_name,effective,details["stats"],
            gear["lance"],gear["armour"],gear["barding"],breed,
            bond_bonus=bond["obedience_bonus"],
            **{slot+"_key":gear[slot] for slot in ("helm","shield","saddle","bridle","shoes")})
        side = {"user_id":kid,"knight":name,"horse":horse_name,"horse_id":str(hid),
            "horse_breed":breed,"horse_stats":details["stats"],"knight_stats":dict(stats),
            "effective_knight_stats":effective,"visual_coat":details.get("visual_coat"),
            "gear":gear,"already_injured":bool(wounds),"bond_bonus":bond["obedience_bonus"],"support_token":support}
        return fighter,side

    def create_challenge(self, actor: int, opponent_account: int, arena: str, *, request_id=None) -> UUID:
        if not isinstance(arena,str) or arena not in ARENAS:
            raise GameplayError("Unknown arena")
        request=str(_uuid(request_id)) if request_id is not None else None
        with self.transaction() as conn:
            a,b = self._pair(conn,actor,opponent_account)
            if request:
                previous=conn.execute("SELECT id,opponent_id,details FROM challenges WHERE challenger_id=%s AND details->>'web_request'=%s",(a[0],request)).fetchone()
                if previous:
                    if previous[1]!=b[0] or previous[2]["arena"]!=arena:raise GameplayError("Request already used")
                    return previous[0]
            self._idle(conn,a[0])
            self._idle(conn,b[0])
            self._fighter(conn,a)
            self._fighter(conn,b)
            self._cooldown(conn,a[0],"challenge",CHALLENGE_COOLDOWN)
            cid = uuid4()
            conn.execute("""INSERT INTO challenges(id,realm_id,challenger_id,opponent_id,status,expires_at,details)
                VALUES (%s,%s,%s,%s,'pending',clock_timestamp()+interval '240 seconds',%s)""",
                (cid,a[1],a[0],b[0],Jsonb({"arena":arena,"plans":{},**({"web_request":request} if request else {})})))
            return cid

    def challenge_view(self, actor: int, challenge) -> dict:
        cid = _uuid(challenge)
        with self.transaction() as conn:
            ids,a,b,row = self._challenge(conn,actor,cid)
            seat = "a" if actor == ids[0] else "b"
            plans = row[5].get("plans",{})
            status = "expired" if row[3]=="pending" and row[4]<=self._now(conn) else row[3]
            return {"id":str(cid),"status":status,"arena":row[5].get("arena"),
                "expires_at":row[4].isoformat(),"your_seat":seat,
                "locked_a":"a" in plans,"locked_b":"b" in plans,"your_plan":plans.get(seat)}

    def lock_tactics(self, actor: int, challenge, plan: TacticPlan) -> None:
        cid,plan = _uuid(challenge),_plan(plan)
        with self.transaction() as conn:
            ids,a,b,row = self._challenge(conn,actor,cid)
            self._pending(conn,row)
            seat = "a" if actor == ids[0] else "b"
            details = row[5]
            plans = dict(details.get("plans",{}))
            if seat in plans:
                raise GameplayError("Tactics already locked")
            plans[seat] = plan.as_dict()
            conn.execute("UPDATE challenges SET details=%s WHERE id=%s",
                (Jsonb({**details,"plans":plans}),cid))

    def decline(self, actor: int, challenge) -> None:
        cid = _uuid(challenge)
        with self.transaction() as conn:
            ids,a,b,row = self._challenge(conn,actor,cid)
            self._pending(conn,row)
            conn.execute("UPDATE challenges SET status='declined' WHERE id=%s",(cid,))

    def _run(self, conn, realm, mode, arena, a, b, plan_a, plan_b, *, challenge=None, tournament=None):
        fa,sa = a
        fb,sb = b
        # Server generates both the match ID and unpredictable combat seed.
        mid = UUID(tournament["id"]) if tournament else uuid4()
        result = run_single_match(fa,fb,arena,seed=tournament["seed"] if tournament else None,tactics_a=plan_a,tactics_b=plan_b)
        now = self._now(conn)
        sa = {**sa,"score":result.score_a,"tactics":plan_a.as_dict()}
        sb = {**sb,"score":result.score_b,"tactics":plan_b.as_dict()}
        journal = {"id":str(mid),"timestamp":now.isoformat(),"guild_id":realm,
            "mode":"challenge" if mode in ("competitive","tournament") else "training",
            "arena_key":arena,"arena_name":result.arena_name,"seed":result.seed,
            "winner":result.winner,"a":sa,"b":sb,"passes":[asdict(p) for p in result.passes]}
        if tournament:
            journal.update(tournament_id=tournament["tournament_id"],intro_event_type=tournament["event_type"])
            for side,kid in (("a",fa.user_id),("b",fb.user_id)):
                house=conn.execute("SELECT house_id FROM house_members WHERE knight_id=%s",(kid,)).fetchone()
                journal[side]["house_id"]=str(house[0]) if house else None
        from services.shared_honours import recorded_title
        for side,kid in (("a",fa.user_id),("b",fb.user_id)):
            journal[side]["banner_key"] = recorded_title(conn,kid)
        journal["injuries"] = make_events(journal)
        conn.execute("""INSERT INTO matches(id,realm_id,challenge_id,mode,seed,arena_key,engine_version,result,completed_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (mid,realm,challenge,mode,result.seed,arena,ENGINE_VERSION,Jsonb(journal),now))
        participants = [("a",fa.user_id)] if mode=="training" else [("a",fa.user_id),("b",fb.user_id)]
        for seat,kid in participants:
            conn.execute("INSERT INTO match_participants(match_id,realm_id,knight_id,seat) VALUES (%s,%s,%s,%s)",(mid,realm,kid,seat))
            other = "b" if seat=="a" else "a"
            gold,xp = 0,0
            if mode in ("competitive","tournament"):
                own,foe = journal[seat]["score"],journal[other]["score"]
                gold = GOLD_PER_JOUST + (GOLD_WIN_BONUS if own>foe else GOLD_DRAW_BONUS if own==foe else 0)
                conn.execute("""UPDATE injury_treatments SET consumed_match=%s WHERE knight_id=%s
                    AND support_ready AND consumed_match IS NULL""",(mid,kid))
            else:
                day = now.astimezone(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
                earned = conn.execute("""SELECT COALESCE(sum(r.xp_delta),0) FROM match_rewards r
                    JOIN matches m ON m.id=r.match_id WHERE r.knight_id=%s
                    AND m.mode='training' AND m.completed_at>=%s AND m.completed_at<%s""",
                    (kid,day,day+timedelta(days=1))).fetchone()[0]
                xp = min(TRAIN_XP_PER_BOUT,max(0,TRAIN_DAILY_XP_CAP-int(earned)))
            conn.execute("INSERT INTO match_rewards(match_id,knight_id,gold_delta,xp_delta) VALUES (%s,%s,%s,%s)",(mid,kid,gold,xp))
            changed = conn.execute("UPDATE knight_progression SET gold=gold+%s,xp=xp+%s WHERE knight_id=%s",(gold,xp,kid))
            if changed.rowcount != 1:
                raise GameplayError("Progression unavailable")
        for event in journal["injuries"]:
            conn.execute("""INSERT INTO injuries(knight_id,injury_key,inflicted_at,recovers_at,details)
                VALUES (%s,%s,%s,%s,%s)""",(event["user_id"],event["key"],
                    event["started_at"],event["expires_at"],Jsonb(event)))
        return journal

    def accept(self, actor: int, challenge) -> dict:
        cid = _uuid(challenge)
        with self.transaction() as conn:
            ids,a,b,row = self._challenge(conn,actor,cid)
            if actor != ids[1]:
                raise GameplayError("Only the challenged rider can accept")
            if row[3]=="resolved":
                saved = conn.execute("SELECT result FROM matches WHERE challenge_id=%s",(cid,)).fetchone()
                if not saved:
                    raise GameplayError("Match unavailable")
                return saved[0]
            self._pending(conn,row)
            details = row[5]
            plans = details.get("plans",{})
            if set(plans)!={"a","b"}:
                raise GameplayError("Both riders must lock tactics")
            journal = self._run(conn,a[1],"competitive",details["arena"],
                self._fighter(conn,a,competitive=True),self._fighter(conn,b,competitive=True),TacticPlan(**plans["a"]),
                TacticPlan(**plans["b"]),challenge=cid)
            conn.execute("UPDATE challenges SET status='resolved' WHERE id=%s",(cid,))
            return journal

    def train(self, actor: int, npc_key: str, arena: str, plan: TacticPlan, *, request_id=None) -> dict:
        plan = _plan(plan)
        if not isinstance(npc_key,str) or not isinstance(arena,str) or arena not in ARENAS:
            raise GameplayError("Unknown trainer or arena")
        npc = opponent(npc_key)
        if not npc:
            raise GameplayError("Unknown trainer")
        request=str(_uuid(request_id)) if request_id is not None else None
        with self.transaction() as conn:
            knight = self._knight(conn,actor)
            kid,realm = knight[:2]
            if request:
                row=conn.execute("""SELECT m.result FROM matches m JOIN match_participants p ON p.match_id=m.id
                    WHERE p.knight_id=%s AND m.mode='training' AND m.result->>'web_request'=%s""",(kid,request)).fetchone()
                if row:
                    saved=row[0]
                    if saved["arena_key"]!=arena or saved["b"]["knight"]!=npc.name or saved["a"]["tactics"]!=plan.as_dict():
                        raise GameplayError("Request already used")
                    return saved
            self._idle(conn,kid)
            player = self._fighter(conn,knight)
            self._cooldown(conn,kid,"training",TRAIN_COOLDOWN_SECONDS)
            history = {"matches":[row[0] for row in conn.execute("""SELECT m.result FROM matches m
                JOIN match_participants p ON p.match_id=m.id WHERE p.knight_id=%s
                AND m.realm_id=%s AND m.mode='training' ORDER BY m.completed_at,m.id""",(kid,realm))]}
            nf = npc.fighter()
            ns = {"user_id":nf.user_id,"knight":nf.knight_name,"horse":nf.horse_name,
                "horse_breed":nf.horse_breed,"horse_stats":nf.horse_stats,
                "knight_stats":nf.knight_stats,"gear":{**STARTER,"lance":nf.lance_key,
                    "armour":nf.armour_key,"barding":nf.barding_key}}
            journal=self._run(conn,realm,"training",arena,player,(nf,ns),plan,
                adaptive_tactics(npc,realm,kid,history))
            if request:
                journal["web_request"]=request
                conn.execute("UPDATE matches SET result=%s WHERE id=%s",(Jsonb(journal),_uuid(journal["id"])))
            return journal

    def replay(self, actor: int, match) -> dict:
        mid = _uuid(match)
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            row = conn.execute("""SELECT m.result FROM matches m JOIN match_participants p
                ON p.match_id=m.id WHERE m.id=%s AND p.knight_id=%s""",(mid,kid)).fetchone()
            if not row:
                raise GameplayError("Match unavailable")
            return row[0]
