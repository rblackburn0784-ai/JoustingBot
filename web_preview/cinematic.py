"""Read-only browser cinematics from an authorized saved match.
No database access, combat RNG or external requests. Bounded private cache.
"""
from collections import OrderedDict
from hashlib import sha256
from io import BytesIO
from threading import Lock
import json,re
from PIL import Image
from services.hosted_playback import prepare
from services import arena_intro,broadcast_art
from services.live_sprite_renderer import timeline,moment_commentary,_coat
from services.sprite_engine import AssetCatalog,_event,_scene
from services.live_banner_art import NPC_BY_ID,entrant_banner_key
from web_preview.site import esc

WIDTH,HEIGHT,COLS=640,360,5
MAX_MEDIA=7500*1024
CACHE_BYTES=24*1024*1024
PREFIX="/hall/training/match/"
MEDIA=re.compile(PREFIX+r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/media/(intro|final|pass-[1-9][0-9]?-(?:motion|still))")
class RenderBusy(Exception):pass

def banner(fighter,key):
    return entrant_banner_key(fighter,None) if fighter.user_id in NPC_BY_ID else key

def stages(journal):
    result,p=prepare(journal)
    a,b=p.fighter_a,p.fighter_b
    prefix=PREFIX+str(journal["id"])+"/media/"
    out=[{"title":"The Challengers","motion":prefix+"intro","still":prefix+"intro","frames":[2700],"outcome":0,
          "before":[0,0],"after":[0,0],"commentary":result.arena_name}]
    before=[0,0]
    for log in result.passes:
        kind,_,_=_event(log,a,b);moments=timeline(kind)
        after=[before[0]+log.points_a,before[1]+log.points_b]
        url=prefix+"pass-"+str(log.pass_no)+"-"
        out.append({"title":"Pass "+str(log.pass_no),"motion":url+"motion","still":url+"still",
            "frames":[m.duration_ms for m in moments],"outcome":next(i for i,m in enumerate(moments) if m.phase=="OUTCOME"),
            "before":before,"after":after,"commentary":log.result,
            "phases":[m.phase.title() for m in moments]})
        before=after
    out.append({"title":"The Herald's Verdict","motion":prefix+"final","still":prefix+"final",
        "frames":[0],"outcome":0,"before":before,"after":before,
        "commentary":"Honours even" if result.winner_side=="draw" else result.winner+" victorious"})
    return out

def render_media(journal,part):
    result,p=prepare(journal)
    a,b=p.fighter_a,p.fighter_b
    if part=="intro":
        data=arena_intro.render(p,banner_a=p.banner_a,banner_b=p.banner_b)
    elif part=="final":
        data=broadcast_art.final(result,p)
    else:
        match=re.fullmatch(r"pass-([1-9][0-9]?)-(motion|still)",part)
        if not match or int(match[1])>len(result.passes):raise ValueError("Media unavailable")
        n=int(match[1]);log=result.passes[n-1]
        before=(sum(x.points_a for x in result.passes[:n-1]),sum(x.points_b for x in result.passes[:n-1]))
        after=(before[0]+log.points_a,before[1]+log.points_b)
        atlas=AssetCatalog();atlas.player_coat.clear()
        ca,cb=_coat(atlas,a,p.horse_a),_coat(atlas,b,p.horse_b)
        bg=atlas.arena(p.arena_key);kind,affected,winner=_event(log,a,b)
        moments=timeline(kind);still=match[2]=="still"
        if still:moments=moments[-1:]
        cols=1 if still else COLS
        sheet=Image.new("RGB",(WIDTH*cols,HEIGHT*((len(moments)+cols-1)//cols)))
        for index,m in enumerate(moments):
            score=after if m.phase=="OUTCOME" else before
            frame=_scene(bg,atlas,a,b,ca,cb,log,m.phase,m.step,m.position,score,kind,affected,winner,
                commentary=moment_commentary(m,log,a,b,before,after,event_kind=kind),
                banner_a=banner(a,p.banner_a),banner_b=banner(b,p.banner_b),
                npc_a=a.user_id in NPC_BY_ID,npc_b=b.user_id in NPC_BY_ID)
            sheet.paste(frame.convert("RGB").resize((WIDTH,HEIGHT),Image.Resampling.LANCZOS),
                (index%cols*WIDTH,index//cols*HEIGHT))
        stream=BytesIO();sheet.save(stream,format="WEBP",quality=83,method=3);data=stream.getvalue()
        if len(data)>MAX_MEDIA:raise ValueError("Oversized cinematic")
        return "image/webp",data
    if not data or len(data)>MAX_MEDIA:raise ValueError("Media unavailable")
    return "image/png",data

class MediaCache:
    def __init__(self,renderer=render_media):
        self.renderer=renderer;self.entries=OrderedDict();self.size=0;self.lock=Lock();self.slot=Lock()
    def get(self,journal,part):
        key=(sha256(json.dumps(journal,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).digest(),part)
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key);return self.entries[key]
        if not self.slot.acquire(blocking=False):raise RenderBusy()
        try:
            with self.lock:
                if key in self.entries:
                    self.entries.move_to_end(key);return self.entries[key]
            content,data=self.renderer(journal,part)
            if len(data)>MAX_MEDIA:raise ValueError("Oversized cinematic")
            with self.lock:
                while self.entries and (self.size+len(data)>CACHE_BYTES or len(self.entries)>=32):
                    _,old=self.entries.popitem(last=False);self.size-=len(old[1])
                self.entries[key]=(content,data);self.size+=len(data)
            return content,data
        finally:self.slot.release()

def player(journal):
    try:manifest=stages(journal)
    except (ValueError,KeyError,TypeError):return '<p class="decree">Cinematic unavailable for this record. The saved result remains below.</p>'
    payload=esc(json.dumps(manifest,ensure_ascii=True,separators=(",",":")))
    a,b=journal["a"]["knight"],journal["b"]["knight"]
    return f'''<section class="cinematic" data-cinematic data-stages="{payload}" data-width="{WIDTH}" data-height="{HEIGHT}" data-cols="{COLS}">
    <div class="cinematic-title"><p class="eyebrow">THE GRAND LISTS · MATCH BROADCAST</p><h2 data-stage-title>The Challengers</h2></div>
    <div class="cinematic-score" aria-label="Current replay score"><div class="red-rider"><span>{esc(a)}</span><strong data-score-a>0</strong></div><div class="blue-rider"><span>{esc(b)}</span><strong data-score-b>0</strong></div></div>
    <div class="cinematic-view"><canvas width="{WIDTH}" height="{HEIGHT}" role="img" aria-label="Joust replay artwork"></canvas></div>
    <p class="cinematic-commentary" data-commentary aria-live="polite">Choose Play to watch the recorded joust. The complete result is available below.</p>
    <div class="cinematic-controls" hidden><button type="button" data-play>Play</button><button type="button" data-prev>Previous</button><button type="button" data-next>Next</button><button type="button" data-restart>Restart</button><button type="button" data-skip>Skip to final</button><button type="button" data-full>Full screen</button>
    <label><input type="checkbox" data-reduced> Reduced motion</label></div>
    <label class="cinematic-chapters" hidden>Chapter <select data-chapter>{"".join(f'<option value="{n}">{esc(stage["title"])}</option>' for n,stage in enumerate(manifest))}</select></label>
    <progress data-progress value="0" max="1" aria-label="Chapter progress"></progress>
    <noscript><p>Enable JavaScript for replay controls. The complete recorded score and commentary follow.</p></noscript></section><script src="/static/cinematic.js" defer></script>'''
