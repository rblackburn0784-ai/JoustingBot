"""Verified lifetime honours, cosmetic daily renown and saved loadouts.

Read contracts explicitly supply PostgreSQL snapshots to legacy pure rules.
No player-editable achievement counters, legacy saves, or currency grants.
"""
from datetime import timedelta,timezone
from psycopg.types.json import Jsonb
from services import competition,circuit
from services.tournament_awards import achievement_progress
from services.evolution import GOAL_RENOWN,PRESETS
from services.economy_rules import STARTER,UNLOCKS
from services.equipment import ITEMS
from services.arenas import ARENAS
from services.shared_gameplay import GameplayError,HORSE_SLOTS
from services.shared_circuit import CircuitStore
from services.tactics import TacticPlan


def recorded_title(conn,kid):
    # Only equip_title can create a selection. Replays use this immutable
    # snapshot, never a player's subsequent selection or local Discord data.
    if kid<=0:return None
    row=conn.execute("""SELECT e.title_key FROM equipped_titles e
        JOIN achievements a ON a.knight_id=e.knight_id
        AND a.achievement_key='title:'||e.title_key WHERE e.knight_id=%s""",(kid,)).fetchone()
    return row[0] if row and row[0] in competition.TITLE_RULES else None


def verified_history(conn,realm,kid=None):
    rows=conn.execute("""SELECT m.id,m.arena_key,m.result,pa.knight_id,pb.knight_id
        FROM matches m
        JOIN match_participants pa ON pa.match_id=m.id AND pa.seat='a'
        JOIN match_participants pb ON pb.match_id=m.id AND pb.seat='b'
        LEFT JOIN challenges c ON c.id=m.challenge_id AND c.realm_id=m.realm_id
            AND c.status='resolved' AND c.challenger_id=pa.knight_id AND c.opponent_id=pb.knight_id
        LEFT JOIN tournament_bouts tb ON tb.match_id=m.id AND tb.realm_id=m.realm_id
            AND tb.red_id=pa.knight_id AND tb.blue_id=pb.knight_id
        WHERE m.realm_id=%s AND ((m.mode='competitive' AND c.id IS NOT NULL)
            OR (m.mode='tournament' AND tb.id IS NOT NULL))
            AND (%s::bigint IS NULL OR pa.knight_id=%s OR pb.knight_id=%s)
        ORDER BY m.completed_at,m.id""",(realm,kid,kid,kid))
    return {"matches":[{**r,"id":str(mid),"guild_id":realm,"mode":"challenge",
        "arena_key":arena,"a":{**r["a"],"user_id":a},"b":{**r["b"],"user_id":b}}
        for mid,arena,r,a,b in rows]}


class HonoursStore(CircuitStore):
    def _honours(self,conn,kid,realm):
        td,_=self._snapshot(conn,realm)
        hist=verified_history(conn,realm,kid)
        titles=competition.title_progress(realm,kid,hist,td)
        trophies=achievement_progress(realm,kid,td,hist)
        for prefix,group in (("title:",titles),("trophy:",trophies)):
            for key,entry in group.items():
                if entry["earned"]:
                    conn.execute("""INSERT INTO achievements(knight_id,achievement_key)
                        VALUES (%s,%s) ON CONFLICT DO NOTHING""",(kid,prefix+key))
        # Persist original earned date; don't grant rewards on repeated reads.
        earned={key:at.isoformat() for key,at in conn.execute(
            "SELECT achievement_key,awarded_at FROM achievements WHERE knight_id=%s",(kid,))}
        for prefix,group in (("title:",titles),("trophy:",trophies)):
            for key,entry in group.items():
                entry["awarded_at"]=earned.get(prefix+key)
        return {"titles":titles,"trophies":trophies,"equipped":recorded_title(conn,kid)}

    def honours(self,actor):
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            return self._honours(conn,kid,realm)

    def equip_title(self,actor,key):
        if key is not None and (not isinstance(key,str) or key not in competition.TITLE_RULES):
            raise GameplayError("Unknown title.")
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            self._idle(conn,kid)
            if key is None:
                conn.execute("DELETE FROM equipped_titles WHERE knight_id=%s",(kid,))
                return
            if not self._honours(conn,kid,realm)["titles"][key]["earned"]:
                raise GameplayError("You have not earned that title.")
            conn.execute("""INSERT INTO equipped_titles(knight_id,title_key) VALUES (%s,%s)
                ON CONFLICT(knight_id) DO UPDATE SET title_key=EXCLUDED.title_key,equipped_at=clock_timestamp()""",(kid,key))

    def _daily(self,conn,kid,realm,now):
        day=now.astimezone(timezone.utc).date()
        start=now.astimezone(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        arena=list(ARENAS)[(day.toordinal()+realm)%len(ARENAS)]
        rows=conn.execute("""SELECT m.mode,m.arena_key FROM matches m
            JOIN match_participants p ON p.match_id=m.id AND p.knight_id=%s
            WHERE m.realm_id=%s AND m.completed_at>=%s AND m.completed_at<%s
              AND (m.mode='training' OR (m.mode='competitive' AND EXISTS
              (SELECT 1 FROM challenges c WHERE c.id=m.challenge_id AND c.status='resolved'))
              OR (m.mode='tournament' AND EXISTS (SELECT 1 FROM tournament_bouts b WHERE b.match_id=m.id)))""",
              (kid,realm,start,start+timedelta(days=1))).fetchall()
        counts={"training":any(mode=="training" for mode,_ in rows),
            "challenge":any(mode in ("competitive","tournament") for mode,_ in rows),
            "arena":any(key==arena for _,key in rows)}
        claims={key for (key,) in conn.execute("SELECT goal_key FROM daily_claims WHERE knight_id=%s AND day=%s",(kid,day))}
        renown=conn.execute("SELECT coalesce(sum(renown),0) FROM daily_claims WHERE knight_id=%s",(kid,)).fetchone()[0]
        names={"training":"Complete one Training Yard joust","challenge":"Complete one accepted player challenge","arena":"Joust on "+ARENAS[arena].name}
        return {"date":day.isoformat(),"arena_key":arena,"renown":renown,"goals":{
            key:{"name":names[key],"earned":counts[key],"claimed":key in claims,"renown":amount}
            for key,amount in GOAL_RENOWN.items()}}

    def daily(self,actor):
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            return self._daily(conn,kid,realm,self._now(conn))

    def claim_goal(self,actor,key,*,expected_day=None):
        if not isinstance(key,str) or key not in GOAL_RENOWN:raise GameplayError("Unknown objective.")
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            now=self._now(conn)
            if expected_day is not None and expected_day!=now.astimezone(timezone.utc).date().isoformat():
                raise GameplayError("Objective day has changed; refresh the ledger.")
            goal=self._daily(conn,kid,realm,now)["goals"][key]
            if not goal["earned"]:raise GameplayError("Complete the objective first.")
            if goal["claimed"]:raise GameplayError("Already claimed today.")
            conn.execute("INSERT INTO daily_claims VALUES (%s,%s,%s,%s,%s)",
                (kid,now.astimezone(timezone.utc).date(),key,GOAL_RENOWN[key],now))
            return self._daily(conn,kid,realm,now)

    def presets(self,actor):
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            return {n:{"horse_id":hid,"gear":g,"tactics":t} for n,hid,g,t in conn.execute(
                "SELECT name,horse_id,gear,tactics FROM loadout_presets WHERE knight_id=%s",(kid,))}

    def preset_action(self,actor,name,action):
        if not isinstance(name,str) or name not in PRESETS or action not in ("save","apply","delete"):
            raise GameplayError("Invalid preset selection.")
        with self.transaction() as conn:
            kid=self._knight(conn,actor)[0]
            self._idle(conn,kid)
            if action=="delete":
                if not conn.execute("DELETE FROM loadout_presets WHERE knight_id=%s AND name=%s RETURNING name",(kid,name)).fetchone():
                    raise GameplayError("No saved preset.")
                return
            mount,gear=conn.execute("SELECT horse_id,equipment FROM knight_loadouts WHERE knight_id=%s",(kid,)).fetchone()
            if not mount:raise GameplayError("Bind a horse first.")
            horse=self._owned_horse(conn,kid,mount)[3]
            details=self._progression(conn,kid)[2]
            if action=="save":
                gear={**STARTER,**gear,**horse.get("gear",{})}
                plan=TacticPlan(**details.get("preferred_tactics",{}))
            else:
                row=conn.execute("SELECT horse_id,gear,tactics FROM loadout_presets WHERE knight_id=%s AND name=%s",(kid,name)).fetchone()
                if not row or row[0]!=mount:raise GameplayError("Save a preset for this bound horse first.")
                gear=row[1];plan=TacticPlan(**row[2])
            owned=self._owned_items(conn,kid)
            if set(gear)!=set(STARTER) or any(k not in ITEMS or ITEMS[k].slot!=s or (k in UNLOCKS and k not in owned) for s,k in gear.items()):
                raise GameplayError("Preset contains unavailable equipment.")
            if action=="save":
                conn.execute("""INSERT INTO loadout_presets VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT(knight_id,name) DO UPDATE SET horse_id=EXCLUDED.horse_id,gear=EXCLUDED.gear,tactics=EXCLUDED.tactics""",
                    (kid,name,mount,Jsonb(gear),Jsonb(plan.as_dict())))
            else:
                conn.execute("UPDATE knight_loadouts SET equipment=%s WHERE knight_id=%s",(Jsonb({s:k for s,k in gear.items() if s not in HORSE_SLOTS}),kid))
                conn.execute("UPDATE horses SET details=%s WHERE id=%s",(Jsonb({**horse,"gear":{s:k for s,k in gear.items() if s in HORSE_SLOTS}}),mount))
                conn.execute("UPDATE knight_progression SET details=details || %s WHERE knight_id=%s",(Jsonb({"preferred_tactics":plan.as_dict()}),kid))

    def leaderboard(self,actor,category):
        with self.transaction() as conn:
            kid,realm,*_=self._knight(conn,actor)
            return competition.ranked(realm,category,verified_history(conn,realm))

    def circuit_extras(self,actor):
        with self.transaction() as conn:
            realm=self._realm(conn);kid=self._knight(conn,actor)[0]
            td,hist=self._snapshot(conn,realm)
            now=self._now(conn)
            season=circuit.season_number(now)
            house=conn.execute("SELECT house_id FROM house_members WHERE knight_id=%s",(kid,)).fetchone()
            return {"chronicle":circuit.chronicle(realm,tournaments=td,history=hist),
                "arenas":circuit.arena_champions(realm,season,tournaments=td,history=hist)["arenas"] if season else {},
                "missions":circuit.house_missions(realm,str(house[0]),now=now,tournaments=td,history=hist) if house else None}
