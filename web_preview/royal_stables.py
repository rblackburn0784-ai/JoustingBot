"""Royal Stables: shared owned mounts, cosmetic coats and daily care."""
import re
from uuid import uuid4
from services.character_rules import HORSE_STATS,HORSE_STAT_POOL,HORSE_STAT_MIN,HORSE_STAT_MAX,validate_horse_stats
from services.ui_art import horse_coat
from services.equipment import ITEMS
from services.shared_gameplay import GameplayError
from web_preview.site import esc,image,COATS
from web_preview.realm import gear_display
from web_preview.knight_quarters import hidden

PATH="/hall/stable"
NEW=PATH+"/new"
PAGE_SIZE=8
DEFAULT=dict(zip(HORSE_STATS,(5,5,5,5,4)))
ACTIONS={PATH+"/create":{"seal","name","breed","coat","request",*HORSE_STATS},
    PATH+"/bind":{"seal","horse"},PATH+"/coat":{"seal","horse","coat"},PATH+"/groom":{"seal","horse"}}
BREEDS=("Courser","Destrier","Rouncey","Palfrey","Charger")
DESCRIPTIONS={"speed":"Momentum in the charge","stamina":"Sustained effort","power":"Strength of the mount",
    "obedience":"Response to its rider","courage":"Composure under pressure"}
DETAIL=re.compile(r"/hall/stable/horse/([1-9][0-9]{0,18})")
PAGE=re.compile(r"/hall/stable/page/([1-9][0-9]{0,5})")

def protected(path):
    return path in (PATH,NEW) or DETAIL.fullmatch(path) is not None or PAGE.fullmatch(path) is not None

def horse_id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,18}",value) or int(value)>9223372036854775807:
        raise GameplayError("Horse unavailable")
    return int(value)

def detail_path(hid):
    return PATH+"/horse/"+str(hid)

def coat_of(horse):
    return horse_coat({**horse["details"],"breed":horse["breed"]})

def heading(title,copy,key="horse-chestnut"):
    return f'<section class="knight-heading">{image(key,title+" illustration",eager=True)}<div><p class="eyebrow">THE ROYAL STABLES</p><h1>{esc(title)}</h1><p>{esc(copy)}</p></div></section>'

def create_form(seal,busy):
    options="".join(f'<option value="{breed}"></option>' for breed in BREEDS)
    attrs="".join(f'<label class="attribute" for="horse-{k}"><span><strong>{k.title()}</strong><small>{DESCRIPTIONS[k]}</small></span><input id="horse-{k}" name="{k}" type="number" min="{HORSE_STAT_MIN}" max="{HORSE_STAT_MAX}" step="1" value="{DEFAULT[k]}" required></label>' for k in HORSE_STATS)
    disabled=" disabled" if busy else ""
    return f'''<section class="parchment knight-panel"><h2>Enter a mount in the stablemaster's ledger</h2><p>Creation is free under the existing game rules. A coat changes appearance, not attributes. Select the horse after creation to bind it.</p>
    <form method="post" action="{PATH}/create" data-horse-allocation>{hidden(seal)}<input type="hidden" name="request" value="{uuid4()}"><fieldset{disabled}><legend>New mount</legend>
    <label for="mount-name">Horse name</label><input id="mount-name" name="name" minlength="2" maxlength="24" required>
    <label for="mount-breed">Breed</label><input id="mount-breed" name="breed" list="breeds" minlength="2" maxlength="28" required value="Courser"><datalist id="breeds">{options}</datalist>
    <label for="mount-coat">Coat appearance</label><select id="mount-coat" name="coat"><option value="default">Breed default</option>{"".join(f'<option value="{c}">{c.title()}</option>' for c in COATS)}</select>
    <p>Allocate exactly {HORSE_STAT_POOL} points, {HORSE_STAT_MIN}–{HORSE_STAT_MAX} in each attribute.</p><div class="attribute-grid">{attrs}</div><p class="point-ledger" aria-live="polite">Total: <output data-total>{HORSE_STAT_POOL}</output> / {HORSE_STAT_POOL}</p><button type="submit" class="royal-button">Register mount</button></fieldset></form></section><script src="/static/stable.js" defer></script>'''

def coat_form(seal,hid,coat,busy):
    choices="".join(f'<label class="coat-choice">{image("horse-"+c,c.title()+" horse")}<span><input type="radio" name="coat" value="{c}"{" checked" if c==coat else ""} required> {c.title()}</span></label>' for c in COATS)
    return f'<form method="post" action="{PATH}/coat">{hidden(seal)}<input type="hidden" name="horse" value="{hid}"><fieldset{" disabled" if busy else ""}><legend>Choose coat appearance</legend><div class="coat-grid">{choices}</div><button class="royal-button">Save appearance</button></fieldset></form>'

def action(seal,hid,name,label,disabled=False):
    return f'<form method="post" action="{PATH}/{name}">{hidden(seal)}<input type="hidden" name="horse" value="{hid}"><button class="royal-button"{" disabled" if disabled else ""}>{esc(label)}</button></form>'

def render(profile,career,seal,path,notice=""):
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    if not profile:
        return heading("Royal Stables","Every rider needs a faithful mount.")+message+'<section class="parchment knight-panel"><h2>Swear your knightly oath first</h2><p>Create your knight before entering a mount in the ledger.</p><a href="/hall/knight">Knight’s Quarters</a></section>',200
    busy=career["busy"]
    if busy:
        message+='<p class="decree">A pending or accepted challenge locks stable changes until resolved.</p>'
    if path==NEW:
        return heading("Choose your steed","A companion for the long road.")+message+'<p><a href="/hall/stable">Return to the stable</a></p>'+create_form(seal,busy),200
    if match:=DETAIL.fullmatch(path):
        hid=int(match[1])
        h=next((h for h in profile["horses"] if h["id"]==hid),None)
        if not h:return heading("Horse unavailable","Return to your own stable.")+'<p><a href="/hall/stable">Royal Stables</a></p>',404
        coat=coat_of(h);bond=h["bond"];active=hid==profile["horse_id"]
        stats="".join(f'<div class="attribute-meter"><span>{k.title()}</span><meter min="0" max="10" value="{h["details"]["stats"][k]}"></meter><b>{h["details"]["stats"][k]}/10</b></div>' for k in HORSE_STATS)
        gear="".join(f'<div><dt>{esc(k.title())}</dt><dd>{esc(ITEMS[v].name if v in ITEMS else v)}</dd></div>' for k,v in sorted(h["details"].get("gear",{}).items()))
        record=career["records"].get(str(hid),{})
        rows="".join(f'<div><dt>{label}</dt><dd>{record.get(k,0)}</dd></div>' for k,label in (("jousts","Competitive jousts"),("wins","Victories"),("clean_jousts","Clean jousts"),("refusals","Refusals"),("slips","Slips")))
        return heading(h["name"],h["breed"]+" · "+coat.title()+(" · Active mount" if active else " · In the stable"),"horse-"+coat)+message+f'''<p><a href="{PATH}">‹ All owned horses</a></p><div class="knight-grid">
        <section class="parchment knight-panel"><h2>Mount attributes</h2>{stats}<p>Bond bonus: +{bond["obedience_bonus"]} obedience.</p>{action(seal,hid,"bind","Active mount" if active else "Bind as active mount",busy or active)}</section>
        <section class="parchment knight-panel"><h2>Stablemaster's care</h2><p><strong>{esc(bond["rank"])}</strong> · {bond["score"]}/100</p><meter class="bond-meter" min="0" max="100" value="{bond["score"]}"></meter><p>+3 daily grooming, +2 per completed joust, maximum 100. Trusted Partner at 40 gives +1 obedience. Grooming resets at midnight UTC.</p>{action(seal,hid,"groom","Groom horse" if bond["can_groom"] else "Groomed today",busy or not bond["can_groom"])}</section>
        <section class="parchment knight-panel"><h2>Equipment</h2>{gear_display(h["details"].get("gear",{}),hid)}<p><a href="/hall/armoury/horse/{hid}">Manage this horse’s equipment ›</a></p></section>
        <section class="parchment knight-panel"><h2>Mount's chronicle</h2><dl class="ledger">{rows}<div><dt>All completed jousts (bond)</dt><dd>{bond["matches"]}</dd></div></dl><p>Competitive records exclude NPC training.</p></section></div>
        <section class="parchment knight-panel"><h2>Coat gallery</h2><p>Appearance only; the original breed and attributes remain.</p>{coat_form(seal,hid,coat,busy)}</section>''',200
    horses=profile["horses"];count=len(horses);last=max(1,(count+PAGE_SIZE-1)//PAGE_SIZE)
    page=min(last,int(PAGE.fullmatch(path)[1])) if PAGE.fullmatch(path) else 1
    cards=[]
    for h in horses[(page-1)*PAGE_SIZE:page*PAGE_SIZE]:
        coat=coat_of(h);active=h["id"]==profile["horse_id"]
        cards.append(f'<a class="tile horse-card" href="{detail_path(h["id"])}"><div class="tile-art">{image("horse-"+coat,h["name"]+" coat illustration")}</div><div class="tile-body"><p class="eyebrow">{"ACTIVE MOUNT" if active else "STABLE RECORD"}</p><h3>{esc(h["name"])}</h3><p>{esc(h["breed"])} · {coat.title()}</p><p>Bond {h["bond"]["score"]}/100 · {esc(h["bond"]["rank"])}</p><span class="arrow">Inspect mount ›</span></div></a>')
    active=next((h for h in horses if h["id"]==profile["horse_id"]),None)
    pagination=f'<nav class="stable-pages" aria-label="Stable pages">{f"<a href='{PATH}/page/{page-1}'>Previous</a>" if page>1 else ""}<span>Page {page} of {last}</span>{f"<a href='{PATH}/page/{page+1}'>Next</a>" if page<last else ""}</nav>'
    return heading("Royal Stables",f"{count} owned mounts · Active: "+(active["name"] if active else "None"))+message+f'<section class="stable-toolbar"><a class="primary" href="{NEW}">Register a new mount</a>'+ (f'<a class="secondary" href="{detail_path(active["id"])}">Inspect active mount</a>' if active else "")+'</section>'+('<div class="grid stable-grid">'+"".join(cards)+"</div>"+pagination if cards else '<section class="parchment knight-panel"><h2>Your stalls await</h2><p>Register your first horse, then bind it as your active mount.</p></section>'),200

def execute(store,actor,path,v):
    if path==PATH+"/create":
        stats={k:int(v[k]) for k in HORSE_STATS if re.fullmatch(r"(?:[1-9]|10)",v[k])}
        validate_horse_stats(stats)
        return store.create_horse(actor,v["name"],v["breed"],stats,coat=None if v["coat"]=="default" else v["coat"],request_id=v["request"])
    hid=horse_id(v["horse"])
    if path==PATH+"/bind":store.bind_horse(actor,hid)
    elif path==PATH+"/coat":store.set_coat(actor,hid,v["coat"])
    elif path==PATH+"/groom":store.groom(actor,hid)
    else:raise GameplayError("Unknown stable action")
    return hid
