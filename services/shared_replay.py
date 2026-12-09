"""Read-only adapter from PostgreSQL journal to the existing animation engine."""
from types import SimpleNamespace
from services.arenas import ARENAS
from services.balance import PASSES_PER_MATCH
from services.broadcast import make_frames
from services.combat import Fighter, PassLog
from services.economy_rules import STARTER
from services.equipment import ITEMS


def replay_inputs(journal):
    arena = journal["arena_key"]
    if arena not in ARENAS:
        raise ValueError("Unknown replay arena")
    fighters = []
    for seat in ("a","b"):
        side = journal[seat]
        gear = {**STARTER,**side["gear"]}
        for slot,key in gear.items():
            if slot not in STARTER or key not in ITEMS or ITEMS[key].slot!=slot:
                raise ValueError("Invalid replay gear")
        fighter = Fighter(side["user_id"],side["knight"],side["horse"],
            side.get("effective_knight_stats",side["knight_stats"]),side["horse_stats"],
            gear["lance"],gear["armour"],gear["barding"],side["horse_breed"],
            bond_bonus=side.get("bond_bonus",0),
            **{slot+"_key":gear[slot] for slot in ("helm","shield","saddle","bridle","shoes")})
        fighters.append(fighter)
    logs = [PassLog(**p) for p in journal["passes"]]
    if not 1<=len(logs)<=PASSES_PER_MATCH or [p.pass_no for p in logs]!=list(range(1,len(logs)+1)):
        raise ValueError("Invalid replay pass order")
    if any(type(v) is not int or v<0 for p in logs for v in (p.points_a,p.points_b)):
        raise ValueError("Invalid replay points")
    a,b = journal["a"]["score"],journal["b"]["score"]
    if (sum(p.points_a for p in logs),sum(p.points_b for p in logs))!=(a,b):
        raise ValueError("Replay totals do not match journal")
    expected = fighters[0].knight_name if a>b else fighters[1].knight_name if b>a else "Draw"
    if journal["winner"]!=expected:
        raise ValueError("Replay winner does not match journal")
    result = SimpleNamespace(fighter_a=fighters[0].knight_name,
        fighter_b=fighters[1].knight_name,score_a=a,score_b=b,winner=expected,
        passes=logs,arena_name=journal["arena_name"],seed=journal["seed"])
    return result,*fighters,arena


def playback_frames(journal):
    result,a,b,arena = replay_inputs(journal)
    return make_frames(result,arena_key=arena)


def render_saved(journal,*,catalog=None,max_kib=7500):
    # Only call after CombatStore.replay authorization. No legacy guild
    # lookup: titles are not yet part of the hosted authoritative journal.
    from services.sprite_engine import render_match_media
    result,a,b,arena = replay_inputs(journal)
    return render_match_media(result,a,b,arena,out_stem=journal["id"],
        catalog=catalog,coat_a=journal["a"].get("visual_coat"),
        coat_b=journal["b"].get("visual_coat"),max_kib=max_kib,guild_id=None)
