"""PostgreSQL care and drills, preserving the original rules.
No legacy persistence, client time, or client RNG. All mutations acquire the
same account/knight locks as combat. Treatment request IDs are idempotent.
"""
from datetime import timedelta, timezone
import secrets
from uuid import UUID
from psycopg.types.json import Jsonb

from services.shared_gameplay import GameplayStore, GameplayError
from services.drills import DRILLS
from services.injuries import TREATMENTS, MIN_RECOVERY_HOURS, SUPPORT_WINDOW_HOURS


def db_now(conn):
    return conn.execute("SELECT clock_timestamp()").fetchone()[0]


def bond_state(conn,kid,hid,now):
    care,groomed=conn.execute("""SELECT count(*),coalesce(bool_or(day=%s),false)
        FROM horse_grooming WHERE horse_id=%s""",(now.astimezone(timezone.utc).date(),hid)).fetchone()
    matches=conn.execute("""SELECT count(*) FROM matches m JOIN match_participants p
        ON p.match_id=m.id WHERE p.knight_id=%s AND m.mode IN ('training','competitive','tournament')
        AND m.result->p.seat->>'horse_id'=%s""",(kid,str(hid))).fetchone()[0]
    care=min(100,care*3)
    score=min(100,care+matches*2)
    rank=("Legendary Companion" if score>=80 else "Trusted Partner" if score>=40 else "Familiar" if score>=15 else "New Bond")
    return {"score":score,"rank":rank,"matches":matches,"care_points":care,
            "obedience_bonus":int(score>=40),"can_groom":not groomed}


def drill_state(conn,kid,now):
    day=now.astimezone(timezone.utc).date()
    attempts={r[0] for r in conn.execute("SELECT drill_key FROM drill_attempts WHERE knight_id=%s AND day=%s",(kid,day))}
    mastery=conn.execute("SELECT count(*) FROM drill_attempts WHERE knight_id=%s AND success",(kid,)).fetchone()[0]
    return {"today":day.isoformat(),"completed":len(attempts),"available":[k for k in DRILLS if k not in attempts],"mastery":mastery}


def next_support(conn,kid,now):
    row=conn.execute("""SELECT t.id FROM injury_treatments t JOIN injuries i
        ON i.id=t.injury_id AND i.knight_id=t.knight_id
        WHERE t.knight_id=%s AND t.support_ready AND t.consumed_match IS NULL
        AND i.recovers_at>%s AND t.treated_at<=%s AND t.treated_at>=%s
        ORDER BY t.treated_at DESC,t.id DESC LIMIT 1""",
        (kid,now,now,now-timedelta(hours=SUPPORT_WINDOW_HOURS))).fetchone()
    return str(row[0]) if row else None


class CareStore(GameplayStore):
    def groom(self,actor,horse):
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            self._idle(conn,kid)
            self._owned_horse(conn,kid,horse)
            now=db_now(conn)
            row=conn.execute("""INSERT INTO horse_grooming(horse_id,day,groomed_at)
                VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING horse_id""",
                (horse,now.astimezone(timezone.utc).date(),now)).fetchone()
            if not row:
                raise GameplayError("This horse has already been groomed today (UTC).")
            return bond_state(conn,kid,horse,now)

    def run_drill(self,actor,key):
        if not isinstance(key,str) or key not in DRILLS:
            raise GameplayError("Unknown specialist drill.")
        with self.transaction() as conn:
            kid,_,_,stats=self._knight(conn,actor)
            self._idle(conn,kid)
            mount=conn.execute("SELECT horse_id FROM knight_loadouts WHERE knight_id=%s",(kid,)).fetchone()[0]
            if not mount:
                raise GameplayError("Bind a horse before entering the drill yard.")
            horse=self._owned_horse(conn,kid,mount)[3]
            now=db_now(conn)
            day=now.astimezone(timezone.utc).date()
            label,ks,hs,target,desc=DRILLS[key]
            roll=secrets.randbelow(20)+1
            bonus=stats[ks]+horse["stats"][hs]
            success=roll+bonus>=target
            row=conn.execute("""INSERT INTO drill_attempts
                (knight_id,day,drill_key,attempted_at,roll,bonus,target,success)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING drill_key""",
                (kid,day,key,now,roll,bonus,target,success)).fetchone()
            if not row:
                raise GameplayError("This drill has already been attempted today (UTC).")
            state=drill_state(conn,kid,now)
            return {"name":label,"roll":roll,"bonus":bonus,"score":roll+bonus,"target":target,
                    "success":success,"mastery_awarded":int(success),"mastery":state["mastery"],
                    "remaining_today":len(state["available"])}

    def treat(self,actor,injury,provider,request_id):
        if type(injury) is not int or injury<=0 or not isinstance(provider,str) or provider not in TREATMENTS:
            raise GameplayError("Choose an owned injury and a valid provider.")
        try:
            token=UUID(str(request_id))
        except (ValueError,TypeError):
            raise GameplayError("Invalid treatment request.") from None
        tier=TREATMENTS[provider]
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            previous=conn.execute("SELECT knight_id,injury_id,provider,outcome FROM injury_treatments WHERE id=%s",(token,)).fetchone()
            if previous:
                if previous[:3]!=(kid,injury,provider):
                    raise GameplayError("Treatment request unavailable.")
                return previous[3]
            self._idle(conn,kid)
            now=db_now(conn)
            row=conn.execute("""SELECT recovers_at,details FROM injuries
                WHERE id=%s AND knight_id=%s FOR UPDATE""",(injury,kid)).fetchone()
            if not row:
                raise GameplayError("Injury unavailable.")
            remaining=(row[0]-now).total_seconds()/3600
            if remaining<=MIN_RECOVERY_HOURS:
                raise GameplayError("Recovery is nearly complete. Allow it to finish naturally.")
            gold=self._progression(conn,kid)[0]
            if gold<tier["cost"]:
                raise GameplayError(f"{tier['name']} costs {tier['cost']} gold.")
            success=secrets.randbelow(100)>=tier["failure"]
            support=success and secrets.randbelow(100)<tier["support"]
            hours=min(tier["hours"],remaining-MIN_RECOVERY_HOURS) if success else 0
            expiry=max(now+timedelta(hours=MIN_RECOVERY_HOURS),row[0]-timedelta(hours=hours))
            balance=conn.execute("UPDATE knight_progression SET gold=gold-%s WHERE knight_id=%s RETURNING gold",(tier["cost"],kid)).fetchone()[0]
            conn.execute("UPDATE injuries SET recovers_at=%s WHERE id=%s",(expiry,injury))
            outcome={"provider":tier["name"],"success":success,"hours_reduced":hours,
                "support_ready":support,"cost":tier["cost"],"gold":balance,"recovers_at":expiry.isoformat()}
            conn.execute("""INSERT INTO injury_treatments(id,knight_id,injury_id,provider,treated_at,
                cost,success,hours_reduced,support_ready,outcome) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (token,kid,injury,provider,now,tier["cost"],success,hours,support,Jsonb(outcome)))
            return outcome
