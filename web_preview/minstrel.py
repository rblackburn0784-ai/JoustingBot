"""Optional public soundtrack catalogue; no server-side remote fetching."""
from dataclasses import dataclass
from html import escape
import json
import re

ORIGIN=re.compile(r"https://pub-[a-f0-9]{32}\.r2\.dev")
IDENT=re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
FILENAME=re.compile(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+){0,3}\.[a-z0-9]+")
@dataclass(frozen=True)
class Track:
    id:str
    title:str
    src:str
    cover:str=""
    artist:str="The Minstrel's Collection"

@dataclass(frozen=True)
class Collection:
    tracks:tuple=()
    origin:str=""

def load(env):
    base=env.get("JOUST_MUSIC_BASE_URL","").rstrip("/")
    raw=env.get("JOUST_MUSIC_CATALOGUE","")
    if not base and not raw:return Collection()
    if not ORIGIN.fullmatch(base) or not 0<len(raw)<=24576:raise ValueError("Invalid soundtrack configuration")
    rows=json.loads(raw)
    if not isinstance(rows,list) or not 1<=len(rows)<=30:raise ValueError("Invalid soundtrack catalogue")
    tracks=[];seen=set()
    def label(value):
        if not isinstance(value,str) or not 1<=len(value.strip())<=90 or any(ord(c)<32 or ord(c)==127 for c in value):
            raise ValueError("Invalid soundtrack label")
        return value.strip()
    def filename(value,extensions):
        if not isinstance(value,str) or len(value)>200 or not FILENAME.fullmatch(value) or value.rsplit(".",1)[-1] not in extensions:
            raise ValueError("Invalid soundtrack filename")
        return base+"/"+value
    for row in rows:
        if not isinstance(row,dict) or not {"id","title","file"}<=row.keys() or row.keys()-{"id","title","file","cover","artist"}:
            raise ValueError("Invalid soundtrack track")
        key=row["id"]
        if not isinstance(key,str) or not IDENT.fullmatch(key) or key in seen:raise ValueError("Invalid track ID")
        seen.add(key)
        tracks.append(Track(key,label(row["title"]),filename(row["file"],{"mp3"}),
            filename(row["cover"],{"png","jpg","jpeg","webp"}) if "cover" in row else "",
            label(row.get("artist","The Minstrel's Collection"))))
    return Collection(tuple(tracks),base)

def policy(csp,collection):
    if not collection.origin:return csp
    if not ORIGIN.fullmatch(collection.origin):raise ValueError("Invalid soundtrack origin")
    return csp.replace("img-src 'self'","img-src 'self' "+collection.origin).replace("media-src 'self'","media-src 'self' "+collection.origin)

def panel(collection):
    if not collection.tracks:return ""
    payload=escape(json.dumps([t.__dict__ for t in collection.tracks],ensure_ascii=True,separators=(",",":")),quote=True)
    return f'''<section class="minstrel" data-minstrel data-tracks="{payload}" hidden aria-label="The Royal Minstrel">
    <div class="minstrel-bar"><button type="button" class="minstrel-play-dial" data-play aria-label="Play music">Play</button>
    <div class="minstrel-grille" aria-hidden="true">♫</div><div class="minstrel-now"><small>THE ROYAL MINSTREL <span>♜</span></small><strong data-song>Music of the realm</strong></div>
    <button type="button" class="minstrel-open" data-expand aria-expanded="false" aria-controls="minstrel-ledger"><span aria-hidden="true">♬</span>Songbook</button></div>
    <div class="minstrel-ledger" id="minstrel-ledger" hidden>
    <header class="minstrel-cabinet-head"><div><small>BY HONOUR AND LANCE</small><h2>The Royal Minstrel</h2><p>Music from the courts and lists</p></div><button type="button" data-close aria-label="Close songbook">×</button></header>
    <div class="minstrel-cabinet-grille" aria-hidden="true"><span>♜ · ROYAL COLLECTION · ♜</span></div>
    <div class="minstrel-record"><div class="minstrel-art"><span data-art-fallback aria-hidden="true">♫</span><img data-cover hidden alt=""></div><div><small>NOW PLAYING</small><h3 data-title>Music of the realm</h3><p data-artist></p></div></div>
    <div class="minstrel-tuning" aria-hidden="true"><span>COURT</span><span>THE LISTS</span><span>REALM</span><i></i></div>
    <div class="minstrel-details"><label for="minstrel-track">Songbook</label><select id="minstrel-track" data-track></select>
    <div class="minstrel-transport"><button type="button" data-prev aria-label="Previous track">‹‹ Previous</button><button type="button" data-next aria-label="Next track">Next ››</button></div>
    <div class="minstrel-position"><label for="minstrel-seek">Track position</label><input id="minstrel-seek" type="range" min="0" max="1" step="0.1" value="0" disabled data-seek><div class="minstrel-time"><span data-elapsed>0:00</span><span data-duration>—</span></div></div>
    <div class="minstrel-settings"><label>Volume <output data-volume-label>30%</output><input type="range" min="0" max="1" step=".05" value=".30" data-volume></label><button type="button" data-mute aria-pressed="false">Mute</button><button type="button" data-shuffle aria-pressed="false">Shuffle</button><label>Repeat <select data-repeat><option value="all">Collection</option><option value="one">Track</option><option value="off">Off</option></select></label></div>
    </div></div><p data-music-status class="minstrel-status" role="status"></p><audio preload="none"></audio>
    </section><script src="/static/minstrel-v299l5.js" defer></script><script src="/static/chambers-v299l5.js" defer></script>'''

def range_bytes(data,header):
    if header is None:return 200,data,(("Accept-Ranges","bytes"),)
    total=len(data)
    m=re.fullmatch(r"bytes=([0-9]{0,12})-([0-9]{0,12})",header)
    invalid=(416,b"",(("Accept-Ranges","bytes"),("Content-Range",f"bytes */{total}")))
    if not m or not total or not (m[1] or m[2]):return invalid
    if not m[1]:
        suffix=int(m[2])
        if not suffix:return invalid
        first=max(0,total-suffix);last=total-1
    else:
        first=int(m[1]);last=min(total-1,int(m[2])) if m[2] else total-1
    if first>=total or last<first:return invalid
    return 206,data[first:last+1],(("Accept-Ranges","bytes"),("Content-Range",f"bytes {first}-{last}/{total}"))
