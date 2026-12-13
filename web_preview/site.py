"""Explicit public preview routes; no player data or gameplay mutations."""
from dataclasses import dataclass
from html import escape
from io import BytesIO
from pathlib import Path
from PIL import Image
from services.asset_distribution import safe_path
from services.asset_health import BASE
from services.arenas import ARENAS
from services.banner_art import BANNER_FILES

VERSION="2.9.9l5"
ROOT=Path(__file__).resolve().parent
NAV=(("/", "The Lists"),("/knight","Knight"),("/stable","Stables"),
     ("/armoury","Armoury"),("/arenas","Arenas"),("/training","Training"),
     ("/tournaments","Tournaments"),("/honours","Honours"))
COATS=("bay","black","chestnut","grey","white")
ART={
    "hero":"assets/jousting/arenas/royal_lists.png",
    "knight":"assets/ui/knight.png",
    "armoury":"assets/ui/shop.png",
    "infirmary":"assets/ui/injury_ward.png",
    "tournament":"assets/ui/tournament.png",
    "trophies":"assets/ui/trophy_cabinet.png",
    **{"banner-"+k:"assets/title_banners/"+filename for k,filename in BANNER_FILES.items()},
    **{"horse-"+c:"assets/ui/horse_"+c+".png" for c in COATS},
    **{"arena-"+k:"assets/jousting/arenas/"+k+".png" for k in ARENAS},
}
TILES=(
    ("/knight","knight","01","The Knight's Quarters","Forge your identity, allocate attributes and prepare for the lists."),
    ("/stable","horse-chestnut","02","Royal Stables","Choose a mount, manage equipment and build a trusted bond."),
    ("/armoury","armoury","03","The Armoury","Discover lances, shields, armour and equipment unlocks."),
    ("/arenas","hero","04","The Arenas","Six distinct battlegrounds with their own terrain and atmosphere."),
    ("/training","infirmary","05","Training & Care","Practice with NPC trainers, master drills and recover from injuries."),
    ("/tournaments","tournament","06","Tournament Hall","Enter the brackets, represent your House and rise through the Circuit."),
    ("/honours","trophies","07","Hall of Honours","Earn titles, collect standards and pursue personal milestones."),
)
PAGES={
    "/knight":("The Knight's Quarters","Your legend begins here","knight",
        (("Create your knight","One permanent knight per account. Allocate 20 points across strength, control, endurance, agility, resolve and tactics."),
         ("Prepare for battle","Choose your equipment and preferred tactics. Your career persists across linked Discord and web access."),
         ("Develop your character","Track your career, honorary standards and earned titles."))),
    "/stable":("Royal Stables","A rider is only as strong as their partnership","horse-chestnut",
        (("Choose your horse","Five horse coat appearances and a shared stable. Horse attributes matter in the lists."),
         ("Build a bond","Groom and compete to grow trust in your mount."),
         ("Equip your mount","Select saddles, bridles, barding and horseshoes in the private game."))),
    "/armoury":("The Armoury","Steel, timber and craftsmanship","armoury",
        (("Knight equipment","Lances, helms, shields and armour from the original catalogue."),
         ("Horse equipment","Improve your loadout by selecting suitable equipment for your mount."),
         ("Earn your upgrades","Existing gold prices, requirements and ownership checks remain in the shared engine."))),
    "/arenas":("The Arenas","Six fields of honour","hero",
        (("Different conditions","Arena terrain affects the original jousting combat calculations."),
         ("Cinematic encounters","The hosted game records match journals and supports animated passes and scorecards."))),
    "/training":("Training & Infirmary","Practice, recover, return","infirmary",
        (("Training Yard","Challenge twelve NPC trainers. Training earns limited yard XP, not gold."),
         ("Specialist drills","Practice accuracy, seat, defence and horsemanship for cosmetic mastery."),
         ("Injury care","Injuries persist until recovery. Doctors offer treatments with different costs and risks."))),
    "/tournaments":("Tournament Hall","Compete for the glory of your House","tournament",
        (("Tournament brackets","Four- or eight-rider knockout and round-robin events, run by administrators."),
         ("Noble Houses","Found or join a House and contribute to shared standings."),
         ("Grand Circuit","Forty-two-day seasons, tournament points and a championship history."))),
    "/honours":("Hall of Honours","A legacy worth remembering","trophies",
        (("Royal standards","Thirty achievement titles with original banner artwork."),
         ("Trophy cabinet","Earn tournament honours from verified competitive records."),
         ("Daily objectives","Complete daily tasks for cosmetic renown. No extra gold or combat power."))),
}
ACCESS={
    "/login":("Enter the Lists","Account access is not open","Player ID and password login will arrive in the next release."),
    "/register":("Invitation registration","Registration is locked","A private, single-use invitation will be required. No email address will be needed."),
    "/recover":("Account recovery","Recovery is not open","Password recovery will require administrator approval and a single-use reset token."),
}

def esc(x):
    return escape(str(x),quote=True)

def image(key,alt,*,eager=False):
    if key not in ART:raise ValueError("Unknown illustration")
    loading="eager" if eager else "lazy"
    return f'<img src="/art/{esc(key)}.webp" alt="{esc(alt)}" width="1280" height="720" loading="{loading}" decoding="async">'

def active(path,href):
    return ' aria-current="page"' if path==href else ""

def layout(path,title,body,*,private=False,music=""):
    nav="".join(f'<a href="{href}"{active(path,href)}>{esc(label)}</a>' for href,label in NAV)
    navigation="" if private else f'<nav aria-label="Realm navigation">{nav}</nav>'
    entrance="/hall" if private else "/login"
    entrance_label="Great Hall" if private else "Enter the Lists"
    account_link="/account" if private else "/login"
    return (f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>{esc(title)} | The Grand Lists</title>
<link rel="stylesheet" href="/static/lists-v299l5.css"></head><body>
<a class="skip" href="#main">Skip to content</a>
<header class="masthead"><div class="topbar">
<a class="brand" href="/"><span class="crest" aria-hidden="true">♜</span><span><small>BY HONOUR AND LANCE</small><strong>The Grand Lists</strong></span></a>
<a class="access" href="{entrance}">{entrance_label} <span aria-hidden="true">›</span></a></div>
{navigation}</header>
<main id="main" class="wrap">{body}</main>
<footer><div><strong>The Grand Lists</strong><span>Honour • Skill • Glory</span></div><p>v{VERSION} · Grand Lists Acceptance · Private QA</p><a href="{account_link}">Account access</a></footer>
{music}
</body></html>''').encode("utf-8")

def hero(title,kicker,key,copy):
    return f'<section class="hero">{image(key,title+" illustration",eager=True)}<div class="hero-copy"><p class="eyebrow">{esc(kicker)}</p><h1>{esc(title)}</h1><p>{esc(copy)}</p><a class="primary" href="/login">Enter the Lists</a><a class="secondary" href="/arenas">Explore the realm</a></div></section>'

def tile(href,key,num,title,desc):
    return f'<a class="tile" href="{href}"><div class="tile-art">{image(key,title+" illustration")}</div><div class="tile-body"><p class="eyebrow">CHAPTER {num}</p><h3>{esc(title)}</h3><p>{esc(desc)}</p><span class="arrow">Explore <span aria-hidden="true">›</span></span></div></a>'

def home():
    return layout("/","Welcome",hero("Ride for honour.\nFight for glory.","A MEDIEVAL JOUSTING REALM","hero","Forge your knight, raise your standard and ride into the Grand Lists.")+
        '''<section class="notice" aria-label="Development status"><span class="seal" aria-hidden="true">✦</span><div><strong>By decree of the Crown</strong><p>Explore the realm and its knightly orders. Access is by private invitation when enabled; private QA riders can manage their knight and joust; tournaments, Noble Houses and honours are available.</p></div><a href="/register">Invitation access ›</a></section>
<section class="realm"><div class="section-heading"><p class="eyebrow">DISCOVER THE REALM</p><h2>Choose your path</h2><p>Explore the halls, stables and arenas that will form your adventure.</p></div><div class="grid">'''+
        "".join(tile(*t) for t in TILES)+'''</div></section>
<section class="pledge"><h2>One knight. One career.</h2><p>Standalone website accounts are invitation-only, with optional Discord linking and shared progress. No email required.</p><a class="secondary" href="/login">Enter the registry ›</a></section>''')

def guide(path):
    title,subtitle,key,sections=PAGES[path]
    cards="".join(f'<article class="feature"><h3>{esc(a)}</h3><p>{esc(b)}</p></article>' for a,b in sections)
    extra=""
    if path=="/arenas":
        extra='<h2>Fields of honour</h2><div class="gallery">'+"".join(
            f'<figure>{image("arena-"+k,a.name)}<figcaption>{esc(a.name)}</figcaption></figure>' for k,a in ARENAS.items())+"</div>"
    elif path=="/stable":
        extra='<h2>Coat gallery</h2><div class="gallery">'+"".join(
            f'<figure>{image("horse-"+c,c.title()+" horse")}<figcaption>{esc(c.title())}</figcaption></figure>' for c in COATS)+"</div>"
    return layout(path,title,hero(title,"THE GRAND LISTS",key,subtitle)+
        '<div class="notice"><span class="seal" aria-hidden="true">✦</span><div><strong>Realm guide</strong><p>This is an illustrated preview, not your live character or inventory. Sign in to your private account to enter playable chambers.</p></div></div>'+
        '<section class="realm"><div class="feature-grid">'+cards+"</div>"+extra+"</section>")

def access_page(path):
    title,heading,copy=ACCESS[path]
    return layout(path,title,f'<section class="gate"><p class="eyebrow">THE ROYAL GATES</p><h1>{esc(heading)}</h1><p>{esc(copy)}</p><p>No credentials are accepted by this preview.</p><div class="gate-links"><a class="secondary" href="/">Return to the Lists</a><a href="/register">Invitation registration</a><a href="/recover">Password recovery</a></div></section>')

@dataclass(frozen=True)
class Response:
    status:int
    content_type:str
    body:bytes
    cache:str="no-store"

def load_art(root=BASE,*,strict=False):
    images={}
    for key,relative in ART.items():
        try:
            path=safe_path(root,relative)
            with Image.open(path) as src:
                if src.format!="PNG" or not 0<src.width<=8192 or not 0<src.height<=8192:
                    raise ValueError("Invalid illustration")
                src.load()
                is_banner=key.startswith("banner-")
                picture=src.convert("RGBA" if is_banner else "RGB")
                picture.thumbnail((420,630) if is_banner else (1280,720),Image.Resampling.LANCZOS)
                buf=BytesIO()
                picture.save(buf,format="WEBP",quality=84,method=4)
            data=buf.getvalue()
            if not 0<len(data)<=2_000_000:raise ValueError("Invalid preview size")
            images[f"/art/{key}.webp"]=data
        except (OSError,ValueError):
            if strict:raise RuntimeError("Missing or invalid curated illustration: "+key) from None
    return images

class Preview:
    def __init__(self,root=BASE,*,strict=False,music_env=None):
        from web_preview import minstrel
        import logging
        try:self.music=minstrel.load(music_env or {})
        except (ValueError,TypeError):
            logging.warning("Soundtrack configuration rejected; music disabled")
            self.music=minstrel.Collection()
        self.routes={"/":Response(200,"text/html; charset=utf-8",home())}
        self.routes.update({p:Response(200,"text/html; charset=utf-8",guide(p)) for p in PAGES})
        self.routes.update({p:Response(503,"text/html; charset=utf-8",access_page(p)) for p in ACCESS})
        css=(ROOT/"lists.css").read_bytes()
        self.routes["/static/lists.css"]=Response(200,"text/css; charset=utf-8",css,"no-cache")
        self.routes["/static/lists-v299l5.css"]=Response(200,"text/css; charset=utf-8",css,"public, max-age=3600")
        self.routes.update({p:Response(200,"image/webp",b,"public, max-age=3600") for p,b in load_art(root,strict=strict).items()})
        self.routes["/healthz"]=Response(200,"application/json",b'{"status":"ok","version":"2.9.9","role":"website-preview","gameplay":false,"registration":false}')
        self.routes["/readyz"]=Response(503,"application/json",b'{"status":"not_ready","gameplay":false,"registration":false}')
        # Optional local soundtrack: fixed filename, bounded memory, no remote fetch.
        audio=Path(root)/"assets"/"music"/"realm.mp3"
        if not any(p.is_symlink() for p in (audio,audio.parent,audio.parent.parent)) and audio.is_file() and 0<audio.stat().st_size<=8*1024*1024:
            self.routes["/audio/realm.mp3"]=Response(200,"audio/mpeg",audio.read_bytes(),"public, max-age=3600")
        if not self.music.tracks and "/audio/realm.mp3" in self.routes:
            self.music=minstrel.Collection((minstrel.Track("realm","Music of the Realm","/audio/realm.mp3"),))
        self.routes["/robots.txt"]=Response(200,"text/plain; charset=utf-8",b"User-agent: *\nDisallow: /\n")
        self.missing=Response(404,"text/html; charset=utf-8",layout("","Page unavailable",'<section class="gate"><h1>Beyond the realm</h1><p>That page is not available.</p><a class="secondary" href="/">Return to the Lists</a></section>'))
    def get(self,path):
        return self.routes.get(path,self.missing)
