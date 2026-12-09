"""Read-only graphical smoke test, suitable for a hydrated Railway container.
No DB connection, no actual player records or rewards. Validates decoded
media and attachment limits, not subjective visual quality.
"""
from dataclasses import asdict
from io import BytesIO
from PIL import Image

from services import arena_intro,broadcast_art,ui_art
from services.arenas import ARENAS
from services.banner_art import BANNER_FILES,collection_image
from services.combat import Fighter,run_single_match
from services.economy_rules import STARTER
from services.equipment import ITEMS
from services.hosted_playback import prepare,_clip,MAX_BYTES
from services.sprite_engine import AssetCatalog


def sample(arena="royal_lists"):
    ks=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
    hs=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)
    a=Fighter(1,"Sir Acceptance","Swift",ks,hs,"lance_ash","armour_mail","barding_none")
    b=Fighter(2,"Dame Acceptance","Storm",ks,hs,"lance_ash","armour_mail","barding_none")
    result=run_single_match(a,b,arena,seed=123)
    def side(f,score,coat,banner):
        return {"user_id":f.user_id,"knight":f.knight_name,"horse":f.horse_name,
                "knight_stats":ks,"horse_stats":hs,"horse_breed":"courser",
                "gear":STARTER,"score":score,"visual_coat":coat,"banner_key":banner}
    return {"id":"synthetic-acceptance","mode":"challenge","arena_key":arena,
        "arena_name":result.arena_name,"seed":result.seed,"winner":result.winner,
        "a":side(a,result.score_a,"grey","first_lance"),"b":side(b,result.score_b,"black","iron_will"),
        "passes":[asdict(p) for p in result.passes],"injuries":[]}


def verify(data,fmt,animated=False):
    if not data or len(data)>MAX_BYTES:raise ValueError("Missing or oversized acceptance image")
    with Image.open(BytesIO(data)) as im:
        if im.format!=fmt or not 1.6<=im.width/im.height<=1.9:raise ValueError("Unexpected image format or aspect")
        frames=getattr(im,"n_frames",1)
        if animated and frames<2:raise ValueError("Missing animation")
        for n in range(frames):
            im.seek(n);im.load()
        return frames


def render_smoke():
    count=0
    gear={k:ITEMS[v].name for k,v in STARTER.items()}
    for screen in ("knight","shop","injury","tournament","tournament_history","trophy_cabinet"):
        verify(ui_art.render(screen,equipped=gear),"JPEG");count+=1
    for coat in sorted(ui_art.COATS):
        verify(ui_art.render("horse",coat=coat,equipped=gear),"JPEG");count+=1
    for key in ARENAS:
        verify(ui_art.render("arena",arena=key),"JPEG");count+=1
        result,p=prepare(sample(key))
        verify(arena_intro.render(p,banner_a=p.banner_a,banner_b=p.banner_b),"PNG");count+=1
    for title in BANNER_FILES:
        buf=BytesIO()
        collection_image(banner_key=title,preview_key=title).convert("RGB").save(buf,format="JPEG")
        verify(buf.getvalue(),"JPEG");count+=1
    result,p=prepare(sample())
    atlas=AssetCatalog();atlas.player_coat.clear()
    log=result.passes[0];after=(log.points_a,log.points_b)
    for reduced in (True,False):
        data,ms,ext=_clip(result,p,atlas,log,(0,0),after,reduced)
        verify(data,"PNG" if reduced else "GIF",not reduced);count+=1
    for side in ("a","b","draw"):
        result.winner_side=side
        result.winner=result.fighter_a if side=="a" else result.fighter_b if side=="b" else "Draw"
        verify(broadcast_art.final(result,p),"PNG");count+=1
    return {"media":count,"arenas":len(ARENAS),"coats":len(ui_art.COATS),"banners":len(BANNER_FILES)}
