"""PostgreSQL tournament and House service. Realm mutations serialize before
account locks; no local JSON writes, caller-provided seed or winner."""
from datetime import timedelta
from itertools import combinations
import random
import secrets
from uuid import UUID,uuid4
from psycopg.types.json import Jsonb
from services.shared_combat import CombatStore
from services.shared_gameplay import GameplayError
from services.tactics import TacticPlan
from services.arenas import ARENAS
from services.tournaments import tie_winner,pending
from services import circuit


def uid(value):
    try:
        return UUID(str(value))
    except (ValueError,TypeError):
        raise GameplayError("Event or pairing unavailable.") from None


def name_check(value,maximum):
    if not isinstance(value,str) or any(ord(ch)<32 or ch in "<>@#" for ch in value):
        raise GameplayError("Invalid name.")
    name=" ".join(value.split())
    if not 3<=len(name)<=maximum:
        raise GameplayError(f"Name must be 3–{maximum} characters.")
    return name


class CircuitStore(CombatStore):
    def _realm(self,conn):
        return conn.execute("SELECT id FROM realms WHERE slug='grand-lists' FOR NO KEY UPDATE").fetchone()[0]

    def _event(self,conn,realm,event):
        row=conn.execute("SELECT status,details FROM tournaments WHERE id=%s AND realm_id=%s FOR UPDATE",(uid(event),realm)).fetchone()
        if not row:
            raise GameplayError("Tournament unavailable.")
        return {**row[1],"status":"running" if row[0]=="active" else row[0]}

    def _save(self,conn,item):
        conn.execute("UPDATE tournaments SET status=%s,details=%s WHERE id=%s",
            ("active" if item["status"]=="running" else item["status"],Jsonb(item),uid(item["id"])))

    def _snapshot(self,conn,realm):
        events=[{**d,"status":"running" if s=="active" else s} for s,d in conn.execute(
            "SELECT status,details FROM tournaments WHERE realm_id=%s AND status IN ('active','completed')",(realm,))]
        history=[row[0] for row in conn.execute("""SELECT m.result FROM matches m
            JOIN tournament_bouts b ON b.match_id=m.id AND b.realm_id=m.realm_id
            JOIN match_participants a ON a.match_id=m.id AND a.seat='a' AND a.knight_id=b.red_id
            JOIN match_participants z ON z.match_id=m.id AND z.seat='b' AND z.knight_id=b.blue_id
            WHERE m.realm_id=%s AND m.mode='tournament'""",(realm,))]
        return ({"guilds":{str(realm):{"active":next((e for e in events if e["status"]=="running"),None),
            "history":[e for e in events if e["status"]=="completed"]}}},{"matches":history})

    def _standings(self,conn,realm):
        td,hist=self._snapshot(conn,realm)
        season=circuit.season_number(self._now(conn))
        if season is None:
            return {"standings":[],"house_standings":[],"champions":[],"season":None}
        standings=circuit.seasonal_standings(realm,season,tournaments=td,history=hist)
        window=standings["season"]
        names={str(i):n for i,n in conn.execute("SELECT id,name FROM houses WHERE realm_id=%s",(realm,))}
        tally={str(i):{"id":str(i),"name":n,"points":0,"wins":0} for i,n in conn.execute("SELECT id,name FROM houses WHERE realm_id=%s AND archived_at IS NULL",(realm,))}
        for pair in circuit.verified_results(realm,td,hist):
            if not circuit.utc(window["start"])<=pair["when"]<circuit.utc(window["end"]):
                continue
            row=pair["journal"]; a,b=row["a"],row["b"]
            if a.get("house_id")==b.get("house_id"):
                continue
            for side,other in ((a,b),(b,a)):
                hid=side.get("house_id")
                if not hid:continue
                entry=tally.setdefault(hid,{"id":hid,"name":names.get(hid,"Former House"),"points":0,"wins":0})
                win=pair["pairing"]["winner"]==side["user_id"]
                entry["wins"]+=int(win)
                entry["points"]+=1+(3+int(bool(other.get("house_id"))) if win else 0)
        return {**standings,"house_standings":sorted(tally.values(),key=lambda a:(-a["points"],-a["wins"],a["name"].casefold(),a["id"])),
                "champions":circuit.champions_hall(realm,tournaments=td,history=hist)}

    def create_event(self,actor,name,size,format="single_elimination",seeding="random",checkin=False,scheduled_at=None,championship=False):
        name=name_check(name,50)
        if type(size) is not int or size not in (4,8) or format not in ("single_elimination","round_robin") or seeding not in ("random","ranked") or type(checkin) is not bool or type(championship) is not bool:
            raise GameplayError("Invalid tournament settings.")
        if format=="round_robin" and seeding!="random":
            raise GameplayError("Ranked seeding is for knockout events.")
        with self.transaction() as conn:
            realm=self._realm(conn);self._account(conn,actor,admin=True)
            now=self._now(conn)
            if conn.execute("SELECT 1 FROM tournaments WHERE realm_id=%s AND status IN ('registration','active')",(realm,)).fetchone():
                raise GameplayError("Finish the current tournament first.")
            schedule=None
            if scheduled_at:
                try:when=circuit.utc(scheduled_at)
                except ValueError:raise GameplayError("Use a timezone-aware ISO start time.") from None
                if not now<when<=now+timedelta(days=60):
                    raise GameplayError("Scheduled start must be within 60 days.")
                schedule=when.isoformat()
            qualifiers=None
            if championship:
                if format!="single_elimination" or seeding!="ranked":
                    raise GameplayError("Circuit finals require ranked knockout.")
                qualifiers=[a["user_id"] for a in self._standings(conn,realm)["standings"] if a["points"]>=7][:size]
                if len(qualifiers)!=size:raise GameplayError("Not enough season-qualified riders.")
            eid=uuid4()
            item={"id":str(eid),"guild_id":realm,"name":name,"size":size,"format":format,"seeding":seeding,
                "require_checkin":checkin,"scheduled_at":schedule,"championship":championship,"qualified_entrants":qualifiers,
                "season":circuit.season_number(now) if championship else None,"created_by":actor,"created_at":now.isoformat(),
                "seed":secrets.randbelow(2**31-1)+1,"status":"registration","entrants":[],"checked_in":[],"rounds":[],"champion":None}
            conn.execute("INSERT INTO tournaments(id,realm_id,name,status,details) VALUES (%s,%s,%s,'registration',%s)",(eid,realm,name,Jsonb(item)))
            self._audit(conn,actor,"tournament_created")
            return str(eid)

    def registration(self,actor,event,action):
        with self.transaction() as conn:
            realm=self._realm(conn);knight=self._knight(conn,actor);kid=knight[0]
            item=self._event(conn,realm,event)
            if item["status"]!="registration":raise GameplayError("Registration is closed.")
            entrants=item["entrants"];checked=item["checked_in"]
            if action=="join":
                if kid in entrants or len(entrants)>=item["size"]:raise GameplayError("Already registered or tournament full.")
                if item["qualified_entrants"] is not None and kid not in item["qualified_entrants"]:raise GameplayError("Not qualified for this final.")
                self._fighter(conn,knight)
                entrants.append(kid)
                conn.execute("INSERT INTO tournament_entries(tournament_id,realm_id,knight_id) VALUES (%s,%s,%s)",(uid(event),realm,kid))
            elif action=="leave":
                if kid not in entrants:raise GameplayError("Not registered.")
                entrants.remove(kid)
                if kid in checked:checked.remove(kid)
                conn.execute("DELETE FROM tournament_entries WHERE tournament_id=%s AND knight_id=%s",(uid(event),kid))
            elif action=="checkin":
                if kid not in entrants or not item["require_checkin"] or kid in checked:raise GameplayError("Check-in unavailable.")
                checked.append(kid)
            else:raise GameplayError("Invalid registration action.")
            self._save(conn,item)

    def start_event(self,actor,event):
        with self.transaction() as conn:
            realm=self._realm(conn);self._account(conn,actor,admin=True)
            item=self._event(conn,realm,event)
            players=list(item["entrants"])
            if item["status"]!="registration" or len(players)!=item["size"]:raise GameplayError("Full open registration required.")
            if item["require_checkin"] and set(players)!=set(item["checked_in"]):raise GameplayError("All riders must check in.")
            if item["scheduled_at"] and self._now(conn)<circuit.utc(item["scheduled_at"]):raise GameplayError("Scheduled time has not arrived.")
            rng=random.Random(item["seed"])
            if item["seeding"]=="ranked":
                if item["championship"]:
                    ranking=list(item["qualified_entrants"])
                else:
                    scores={}
                    for k in players:
                        scores[k]=sum(1 for a in self._history(conn,k,realm)["matches"] if (a["a"]["user_id"]==k and a["a"]["score"]>a["b"]["score"]) or (a["b"]["user_id"]==k and a["b"]["score"]>a["a"]["score"]))
                    ranking=sorted(players,key=lambda k:(-scores[k],k))
                item["seeding_order"]=ranking
                players=[ranking[i] for i in ((0,3,1,2) if len(players)==4 else (0,7,3,4,1,6,2,5))]
            else:rng.shuffle(players)
            def pairing(a,b):
                return {"id":str(uuid4()),"a":a,"b":b,"status":"pending","seed":rng.randrange(1,2**31),
                    "arena_key":rng.choice(tuple(ARENAS)),"winner":None,"record_id":None,"tiebreak":None}
            if item["format"]=="round_robin":
                rounds=[[pairing(a,b)] for a,b in combinations(players,2)]
            else:
                rounds=[[pairing(players[i],players[i+1]) for i in range(0,len(players),2)]]
                count=len(players)//2
                while count>=2:
                    rounds.append([pairing(None,None) for _ in range(count//2)])
                    count//=2
            item.update(rounds=rounds,status="running",started_at=self._now(conn).isoformat())
            self._save(conn,item);self._audit(conn,actor,"tournament_started")

    def cancel_event(self,actor,event):
        with self.transaction() as conn:
            realm=self._realm(conn);self._account(conn,actor,admin=True)
            item=self._event(conn,realm,event)
            if item["status"] not in ("registration","running") or conn.execute("SELECT 1 FROM tournament_bouts WHERE tournament_id=%s",(uid(event),)).fetchone():
                raise GameplayError("Cannot cancel after a completed bout.")
            item.update(status="cancelled",cancelled_at=self._now(conn).isoformat())
            self._save(conn,item);self._audit(conn,actor,"tournament_cancelled")

    def _event_pair(self,conn,actor,a,b):
        """Lock only server-selected participants and operator in account order."""
        for aid in sorted({actor,a,b}):self._account(conn,aid,admin=aid==actor)
        return self._pair(conn,a,b)

    def next_bout(self,actor,event,pairing_id):
        pid=uid(pairing_id)
        with self.transaction() as conn:
            realm=self._realm(conn)
            item=self._event(conn,realm,event)
            prior=conn.execute("SELECT m.result FROM tournament_bouts b JOIN matches m ON m.id=b.match_id WHERE b.id=%s AND b.tournament_id=%s",(pid,uid(event))).fetchone()
            if prior:
                self._account(conn,actor,admin=True);return prior[0]
            selection=pending(item)
            if item["status"]!="running" or not selection or selection["match"]["id"]!=str(pid):
                raise GameplayError("This is not the next ready pairing.")
            p=selection["match"];a,b=p["a"],p["b"]
            accounts=dict(conn.execute("SELECT id,account_id FROM knights WHERE id IN (%s,%s)",(a,b)).fetchall())
            if len(accounts)!=2:raise GameplayError("Rider unavailable.")
            ka,kb=self._event_pair(conn,actor,accounts[a],accounts[b])
            self._idle(conn,a);self._idle(conn,b)
            def tactics(k):
                details=self._progression(conn,k)[2]
                return TacticPlan(**details.get("preferred_tactics",{}))
            final=item["format"]=="single_elimination" and selection["round"]==len(item["rounds"])-1
            journal=self._run(conn,realm,"tournament",p["arena_key"],self._fighter(conn,ka,competitive=True),
                self._fighter(conn,kb,competitive=True),tactics(a),tactics(b),tournament={
                    "id":p["id"],"seed":p["seed"],"tournament_id":item["id"],
                    "event_type":"TOURNAMENT FINAL" if final else "TOURNAMENT MATCH"})
            sa,sb=journal["a"]["score"],journal["b"]["score"]
            winner=a if sa>sb else b if sb>sa else tie_winner(a,b,p["seed"])
            p.update(winner=winner,record_id=str(pid),status="complete",completed_at=journal["timestamp"],
                     tiebreak="seeded marshal decision" if sa==sb else None)
            journal.update(advancing_knight_id=winner,tournament_tiebreak=p["tiebreak"])
            conn.execute("UPDATE matches SET result=%s WHERE id=%s",(Jsonb(journal),pid))
            ri,mi=selection["round"],selection["index"]
            conn.execute("INSERT INTO tournament_bouts VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",(pid,uid(event),realm,ri,mi,a,b,winner,pid))
            if item["format"]=="round_robin":
                if all(x["status"]=="complete" for rnd in item["rounds"] for x in rnd):
                    scores={k:0 for k in item["entrants"]}
                    for rnd in item["rounds"]:
                        for x in rnd:scores[x["winner"]]+=3
                    ordered=sorted(scores,key=lambda k:(-scores[k],k))
                    item.update(champion=ordered[0],status="completed",standings=[{"user_id":k,"points":scores[k],"wins":scores[k]//3} for k in ordered])
            elif final:item.update(champion=winner,status="completed")
            else:item["rounds"][ri+1][mi//2]["a" if mi%2==0 else "b"]=winner
            if item["status"]=="completed":item["completed_at"]=journal["timestamp"]
            self._save(conn,item);self._audit(conn,actor,"tournament_bout_completed")
            return journal

    def _house_transfer(self,conn,kid,destination):
        row=conn.execute("SELECT house_id,departed_at FROM house_departures WHERE knight_id=%s",(kid,)).fetchone()
        if row and row[0]!=destination and self._now(conn)<row[1]+timedelta(hours=circuit.HOUSE_TRANSFER_HOURS):
            raise GameplayError("House transfers have a 24-hour cooldown. Return to the previous House instead.")

    def house_action(self,actor,action,value=None):
        with self.transaction() as conn:
            realm=self._realm(conn);kid=self._knight(conn,actor)[0]
            self._idle(conn,kid)
            row=conn.execute("SELECT h.id,h.details FROM house_members m JOIN houses h ON h.id=m.house_id WHERE m.knight_id=%s",(kid,)).fetchone()
            if action in ("create","join"):
                if row:raise GameplayError("Leave your current House first.")
                if action=="create":
                    self._house_transfer(conn,kid,None)
                    name=name_check(value,32)
                    if conn.execute("SELECT count(*) FROM houses WHERE realm_id=%s AND archived_at IS NULL",(realm,)).fetchone()[0]>=circuit.MAX_HOUSES:raise GameplayError("Maximum Houses reached.")
                    hid=conn.execute("INSERT INTO houses(realm_id,name,details) VALUES (%s,%s,%s) RETURNING id",(realm,name,Jsonb({"captain":kid}))).fetchone()[0]
                else:
                    if type(value) is not int or value<=0:raise GameplayError("House unavailable.")
                    hid=value
                    self._house_transfer(conn,kid,hid)
                    if not conn.execute("SELECT 1 FROM houses WHERE id=%s AND realm_id=%s AND archived_at IS NULL",(hid,realm)).fetchone():raise GameplayError("House unavailable.")
                    if conn.execute("SELECT count(*) FROM house_members WHERE house_id=%s",(hid,)).fetchone()[0]>=circuit.MAX_MEMBERS:raise GameplayError("House roster full.")
                conn.execute("INSERT INTO house_members VALUES (%s,%s,%s,clock_timestamp())",(kid,realm,hid))
            elif action=="leave":
                if not row:raise GameplayError("You are not in a House.")
                hid,details=row
                count=conn.execute("SELECT count(*) FROM house_members WHERE house_id=%s",(hid,)).fetchone()[0]
                if details["captain"]==kid and count>1:raise GameplayError("Transfer captaincy first.")
                conn.execute("DELETE FROM house_members WHERE knight_id=%s",(kid,))
                conn.execute("INSERT INTO house_departures VALUES (%s,%s,%s,clock_timestamp()) ON CONFLICT(knight_id) DO UPDATE SET house_id=EXCLUDED.house_id,departed_at=EXCLUDED.departed_at",(kid,realm,hid))
                if count==1:conn.execute("UPDATE houses SET archived_at=clock_timestamp() WHERE id=%s",(hid,))
            elif action=="transfer":
                if not row or row[1]["captain"]!=kid or type(value) is not int or value==kid:raise GameplayError("Only the captain may transfer to another member.")
                if not conn.execute("SELECT 1 FROM house_members WHERE knight_id=%s AND house_id=%s",(value,row[0])).fetchone():raise GameplayError("Choose a current member.")
                conn.execute("UPDATE houses SET details=details || %s WHERE id=%s",(Jsonb({"captain":value}),row[0]))
            else:raise GameplayError("Invalid House action.")

    def circuit_view(self,actor,event_id=None):
        with self.transaction() as conn:
            realm=self._realm(conn)
            account=self._account(conn,actor)
            kidrow=conn.execute("SELECT id FROM knights WHERE account_id=%s",(actor,)).fetchone()
            kid=kidrow[0] if kidrow else None
            if event_id is None:
                row=conn.execute("SELECT status,details FROM tournaments WHERE realm_id=%s AND status IN ('registration','active')",(realm,)).fetchone()
            else:
                row=conn.execute("SELECT status,details FROM tournaments WHERE realm_id=%s AND id=%s",(realm,uid(event_id))).fetchone()
                if not row:raise GameplayError("Tournament unavailable.")
            event=None
            if row:
                event={**row[1],"status":"running" if row[0]=="active" else row[0]}
                event.pop("seed",None)
                event.pop("created_by",None)
                scores={str(mid):(j["a"]["score"],j["b"]["score"]) for mid,j in conn.execute("""SELECT b.id,m.result
                    FROM tournament_bouts b JOIN matches m ON m.id=b.match_id AND m.realm_id=b.realm_id
                    JOIN match_participants a ON a.match_id=m.id AND a.seat='a' AND a.knight_id=b.red_id
                    JOIN match_participants z ON z.match_id=m.id AND z.seat='b' AND z.knight_id=b.blue_id
                    WHERE b.tournament_id=%s AND b.realm_id=%s AND m.mode='tournament'""",(uid(event["id"]),realm))}
                for rnd in event["rounds"]:
                    for p in rnd:
                        p.pop("seed",None)
                        p["score"]=scores.get(p["id"]) if p["status"]=="complete" else None
            houses=[{"id":i,"name":n,"captain":d["captain"],"members":[{"id":k,"name":name} for k,name in conn.execute(
                "SELECT k.id,k.name FROM house_members m JOIN knights k ON k.id=m.knight_id WHERE m.house_id=%s ORDER BY k.id",(i,))]}
                for i,n,d in conn.execute("SELECT id,name,details FROM houses WHERE realm_id=%s AND archived_at IS NULL ORDER BY name",(realm,))]
            names=dict(conn.execute("SELECT id,name FROM knights WHERE realm_id=%s",(realm,)))
            return {"admin":account.role=="admin","kid":kid,"event":event,"houses":houses,"names":names,
                **self._standings(conn,realm)}
