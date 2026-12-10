"""PostgreSQL gameplay foundation. Trusted account IDs only; no public routes.

All writes serialize on the active account row, then its knight. Future
combat writers must use the same locking order. Existing local JSON is not
read or written. The combat journal, rewards and recovery mutations are
intentionally not implemented in this slice.
"""
from __future__ import annotations

from psycopg.types.json import Jsonb

from services.character_rules import (
    validate_name, validate_stats, validate_horse_stats, validate_text, NAME_RE, BREED_RE,
)
from services.economy_rules import STARTER, UNLOCKS
from services.equipment import ITEMS
from services.identity import IdentityStore, REALM_SLUG
from services.progression import progress
from services.tactics import TacticPlan

HORSE_SLOTS = frozenset(("barding", "saddle", "bridle", "shoes"))
COATS = frozenset(("bay", "black", "chestnut", "grey", "white"))


class GameplayError(ValueError):
    pass


class GameplayStore(IdentityStore):
    def _knight(self, conn, actor):
        self._account(conn, actor)
        row = conn.execute("""SELECT id,realm_id,name,attributes FROM knights
            WHERE account_id=%s FOR UPDATE""", (actor,)).fetchone()
        if not row:
            raise GameplayError("Create your knight first")
        return row

    def _owned_horse(self, conn, knight, horse):
        if type(horse) is not int or horse <= 0:
            raise GameplayError("Horse unavailable")
        row = conn.execute("""SELECT id,name,breed,details FROM horses
            WHERE id=%s AND knight_id=%s FOR UPDATE""", (horse,knight)).fetchone()
        if not row:
            raise GameplayError("Horse unavailable")
        return row

    def _idle(self, conn, knight):
        if conn.execute("""SELECT 1 FROM challenges
            WHERE (challenger_id=%s OR opponent_id=%s)
              AND (status='accepted' OR (status='pending' AND expires_at>clock_timestamp()))
            LIMIT 1""", (knight,knight)).fetchone():
            raise GameplayError("Finish your current challenge first")

    def create_knight(self, actor: int, name: str, stats: dict) -> int:
        name = validate_name(name)
        validate_stats(stats)
        with self.transaction() as conn:
            self._account(conn, actor)
            if conn.execute("SELECT 1 FROM knights WHERE account_id=%s",(actor,)).fetchone():
                raise GameplayError("You already own a knight")
            realm = conn.execute("SELECT id FROM realms WHERE slug=%s",(REALM_SLUG,)).fetchone()
            if not realm:
                raise GameplayError("Game realm unavailable")
            kid = conn.execute("""INSERT INTO knights(account_id,realm_id,name,attributes)
                VALUES (%s,%s,%s,%s) RETURNING id""",(actor,realm[0],name,Jsonb(stats))).fetchone()[0]
            conn.execute("INSERT INTO knight_progression(knight_id) VALUES (%s)",(kid,))
            conn.execute("INSERT INTO knight_loadouts(knight_id,equipment) VALUES (%s,%s)",
                         (kid,Jsonb({s:k for s,k in STARTER.items() if s not in HORSE_SLOTS})))
            return kid

    def create_horse(self, actor: int, name: str, breed: str, stats: dict, *, coat=None, request_id=None) -> int:
        name = validate_text(name, NAME_RE, "Name")
        breed = validate_text(breed, BREED_RE, "Breed")
        validate_horse_stats(stats)
        if coat is not None and (not isinstance(coat,str) or coat not in COATS):
            raise GameplayError("Unknown coat")
        if request_id is not None:
            from uuid import UUID
            try:request_id=str(UUID(request_id))
            except (TypeError,ValueError,AttributeError):raise GameplayError("Invalid stable request") from None
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            self._idle(conn,kid)
            # One receipt per submitted web creation form, scoped to this knight.
            # Discord callers retain the original free creation contract.
            if request_id is not None:
                previous=conn.execute("SELECT id FROM horses WHERE knight_id=%s AND details->>'creation_request'=%s",(kid,request_id)).fetchone()
                if previous:return previous[0]
            details={"stats":stats,"gear":{s:STARTER[s] for s in HORSE_SLOTS}}
            if coat is not None:details["visual_coat"]=coat
            if request_id is not None:details["creation_request"]=request_id
            return conn.execute("""INSERT INTO horses(knight_id,name,breed,details)
                VALUES (%s,%s,%s,%s) RETURNING id""",
                (kid,name,breed,Jsonb(details))).fetchone()[0]

    def bind_horse(self, actor: int, horse: int) -> None:
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            self._idle(conn,kid)
            self._owned_horse(conn,kid,horse)
            conn.execute("UPDATE knight_loadouts SET horse_id=%s WHERE knight_id=%s",(horse,kid))

    def set_coat(self, actor: int, horse: int, coat: str) -> None:
        if not isinstance(coat,str) or coat not in COATS:
            raise GameplayError("Unknown coat")
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            self._idle(conn,kid)
            row = self._owned_horse(conn,kid,horse)
            conn.execute("UPDATE horses SET details=%s WHERE id=%s",
                (Jsonb({**row[3],"visual_coat":coat}),horse))

    def _progression(self, conn, kid):
        row = conn.execute("SELECT gold,xp,details FROM knight_progression WHERE knight_id=%s FOR UPDATE",(kid,)).fetchone()
        if not row:
            raise GameplayError("Progression unavailable")
        return row

    def _owned_items(self, conn, kid):
        return {row[0] for row in conn.execute("SELECT item_key FROM inventory WHERE knight_id=%s",(kid,))}

    def _history(self, conn, kid, realm):
        """Convert trusted completed competitive journals to the legacy read contract.

        Only relational participants, not caller-supplied IDs, identify riders.
        Future combat service must persist server-generated a/b score, gear,
        horse/name, and passes in this format. Training and tournament records
        do not count here until their precise parity contract is implemented.
        """
        records = []
        rows = conn.execute("""SELECT m.id,m.arena_key,m.result,pa.knight_id,pb.knight_id
            FROM matches m
            JOIN match_participants mine ON mine.match_id=m.id AND mine.knight_id=%s
            JOIN match_participants pa ON pa.match_id=m.id AND pa.seat='a'
            JOIN match_participants pb ON pb.match_id=m.id AND pb.seat='b'
            LEFT JOIN challenges c ON c.id=m.challenge_id AND c.realm_id=m.realm_id
                AND c.status='resolved' AND c.challenger_id=pa.knight_id AND c.opponent_id=pb.knight_id
            LEFT JOIN tournament_bouts tb ON tb.match_id=m.id AND tb.realm_id=m.realm_id AND tb.red_id=pa.knight_id AND tb.blue_id=pb.knight_id
            WHERE m.realm_id=%s AND ((m.mode='competitive' AND c.id IS NOT NULL) OR (m.mode='tournament' AND tb.id IS NOT NULL))""",(kid,realm))
        for mid,arena,result,a,b in rows:
            if not isinstance(result,dict) or not isinstance(result.get("passes"),list):
                raise GameplayError("Match journal unavailable")
            sides = {}
            for seat,uid in (("a",a),("b",b)):
                raw = result.get(seat)
                if not isinstance(raw,dict) or type(raw.get("score")) is not int or raw["score"]<0:
                    raise GameplayError("Match journal unavailable")
                sides[seat] = {**raw,"user_id":uid}
            records.append({**result,"id":str(mid),"guild_id":realm,"mode":"challenge",
                "arena_key":arena,"passes":result["passes"],**sides})
        return {"matches":records}

    def buy_equipment(self, actor: int, key: str) -> int:
        if not isinstance(key,str) or key not in UNLOCKS or key not in ITEMS:
            raise GameplayError("This item is not a purchasable unlock")
        _,field,required,cost = UNLOCKS[key]
        with self.transaction() as conn:
            kid,realm,_,_ = self._knight(conn,actor)
            self._idle(conn,kid)
            gold,_,_ = self._progression(conn,kid)
            if key in self._owned_items(conn,kid):
                raise GameplayError("You already own this item")
            if progress(realm,kid,self._history(conn,kid,realm))[field] < required:
                raise GameplayError("Equipment requirement not met")
            if gold < cost:
                raise GameplayError("Not enough gold")
            conn.execute("INSERT INTO inventory(knight_id,item_key,quantity) VALUES (%s,%s,1)",(kid,key))
            return conn.execute("UPDATE knight_progression SET gold=gold-%s WHERE knight_id=%s RETURNING gold",(cost,kid)).fetchone()[0]

    def equip(self, actor: int, slot: str, key: str, *, horse: int | None = None) -> None:
        if not isinstance(slot,str) or not isinstance(key,str) or slot not in STARTER or key not in ITEMS or ITEMS[key].slot != slot:
            raise GameplayError("Equipment does not fit that slot")
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            self._idle(conn,kid)
            if key in UNLOCKS and key not in self._owned_items(conn,kid):
                raise GameplayError("Unlock this item first")
            if slot in HORSE_SLOTS:
                row = self._owned_horse(conn,kid,horse)
                details = row[3]
                gear = {**details.get("gear",{}),slot:key}
                conn.execute("UPDATE horses SET details=%s WHERE id=%s",(Jsonb({**details,"gear":gear}),horse))
            else:
                if horse is not None:
                    raise GameplayError("Knight equipment does not belong to a horse")
                conn.execute("""UPDATE knight_loadouts SET equipment=equipment || %s
                    WHERE knight_id=%s""",(Jsonb({slot:key}),kid))

    def set_tactics(self, actor: int, plan: TacticPlan) -> None:
        if not isinstance(plan,TacticPlan):
            raise GameplayError("Invalid tactics")
        checked = TacticPlan(**plan.as_dict())
        with self.transaction() as conn:
            kid = self._knight(conn,actor)[0]
            self._idle(conn,kid)
            self._progression(conn,kid)
            conn.execute("UPDATE knight_progression SET details=details || %s WHERE knight_id=%s",
                         (Jsonb({"preferred_tactics":checked.as_dict()}),kid))

    def profile(self, actor: int) -> dict:
        with self.transaction() as conn:
            kid,realm,name,stats = self._knight(conn,actor)
            gold,xp,details = self._progression(conn,kid)
            mount,gear = conn.execute("SELECT horse_id,equipment FROM knight_loadouts WHERE knight_id=%s",(kid,)).fetchone()
            horses = [{"id":hid,"name":n,"breed":b,"details":d} for hid,n,b,d in
                conn.execute("SELECT id,name,breed,details FROM horses WHERE knight_id=%s ORDER BY id",(kid,))]
            from services.shared_care import bond_state, drill_state, db_now, next_support
            now = db_now(conn)
            for horse in horses:
                horse["bond"] = bond_state(conn,kid,horse["id"],now)
            injuries = [{"id":iid,"key":key,"recovers_at":at.isoformat(),"details":d} for iid,key,at,d in
                conn.execute("SELECT id,injury_key,recovers_at,details FROM injuries WHERE knight_id=%s AND recovers_at>clock_timestamp() ORDER BY recovers_at",(kid,))]
            return {"id":kid,"realm_id":realm,"name":name,"stats":stats,"gold":gold,"xp":xp,
                "horse_id":mount,"equipment":gear,"horses":horses,"unlocks":sorted(self._owned_items(conn,kid)),
                "injuries":injuries,"drills":drill_state(conn,kid,now),"support_ready":bool(next_support(conn,kid,now)),"tactics":details.get("preferred_tactics",TacticPlan().as_dict())}
