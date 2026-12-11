"""Presentation-only realm entrances and equipment illustrations."""
from web_preview.site import esc,image
from services.equipment import ITEMS
CHAMBERS=(
    ("/hall/knight","knight","Knight’s Quarters","Character and battle doctrine."),
    ("/hall/stable","horse-chestnut","Royal Stables","Choose and care for your mount."),
    ("/hall/armoury","armoury","Royal Armoury","Equip your knight and horse."),
    ("/hall/training","hero","Training Yard","Practice or challenge a rival."),
    ("/hall/tournaments","tournament","Tournament Hall","Enter the Grand Circuit."),
    ("/hall/houses","tournament","Noble Houses","Swear allegiance to a House."),
    ("/hall/honours","trophies","Hall of Honours","Titles, trophies and objectives."),
    ("/hall/training/infirmary","infirmary","Infirmary","Inspect and treat wounds."),
)
ICONS={
    "lance":'<path d="M8 54 53 9 57 7 55 14 12 58Z"/><path d="m14 44 9 9"/>',
    "armour":'<path d="m20 9-13 8 7 15 6-4v27h24V28l6 4 7-15-13-8-6 8H26Z"/><path d="M20 40h24M20 47h24M32 18v22"/>',
    "helm":'<path d="M12 28a20 20 0 0 1 40 0v19L32 58 12 47Z"/><path d="M12 29h40M19 35h26M32 35v20M22 44v5M42 44v5"/>',
    "shield":'<path d="M10 9h44v24Q53 47 32 58 11 47 10 33Z"/><path d="M32 12v43M13 29h38"/>',
    "barding":'<path d="M8 19 25 11 45 13 56 24 53 50 38 45 22 52 12 43Z"/><path d="m16 22 31 4M16 32l33 5M22 43l23 1"/>',
    "saddle":'<path d="m7 21 10-10 8 14h20l8-10 5 16-9 8H14Z"/><path d="M30 39v17h11V39M25 47h16"/>',
    "bridle":'<path d="M20 9q-11 9-7 24l10 15 14-4 10-20-6-15Z"/><path d="m14 26 31 4M23 48l-3 9M37 44l9 13M27 12l-1 33"/>',
    "shoes":'<path d="M13 8h10v22q0 11 9 11t9-11V8h10v24q0 23-19 23T13 32Z"/><path d="M18 17v2M18 29v2M46 17v2M46 29v2M32 49h1"/>',
}
LABELS={"helm":"Helmet","shoes":"Horseshoes"}
def gear_icon(slot):
    return '<svg class="gear-glyph" viewBox="0 0 64 64" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round">'+ICONS.get(slot,"")+'</svg>'

def gear_display(gear,horse=None):
    links=[]
    for slot,key in gear.items():
        if slot not in ICONS:continue
        href="/hall/armoury/slot/"+slot if horse is None else "/hall/armoury/horse/"+str(horse)+"/"+slot
        name=ITEMS[key].name if key in ITEMS else "Unknown equipment"
        links.append(f'<a class="equipment-token" href="{href}">{gear_icon(slot)}<span><small>{esc(LABELS.get(slot,slot.title()))}</small><strong>{esc(name)}</strong></span><span aria-hidden="true">›</span></a>')
    return '<div class="equipment-tokens">'+"".join(links)+'</div>'

def hall(account,status,*,sound=False):
    title=status["name"] if status else account.player_id or "Rider"
    target="/hall/training" if status else "/hall/knight"
    label="Enter the Training Yard" if status else "Swear your knightly oath"
    body=f'<section class="realm-welcome">{image("hero","The royal tournament grounds",eager=True)}<div><p class="eyebrow">YOUR PLACE IN THE REALM</p><h1>The Great Hall</h1><p>Welcome, {esc(title)}.</p><a class="primary" href="{target}">{label} ›</a></div></section>'
    chambers=list(CHAMBERS)
    if account.role=="admin":chambers.append(("/hall/council","tournament","Royal Council","Restricted administration."))
    body+='<section class="realm-entrances"><h2>Choose your chamber</h2><div class="entrance-grid">'
    for path,art,name,copy in chambers:
        body+=f'<a class="entrance-card" href="{path}">{image(art,name+" illustration")}<div><h3>{esc(name)}</h3><p>{esc(copy)}</p><span>Enter chamber ›</span></div></a>'
    body+='</div></section>'
    if sound:body+='<section class="realm-audio"><h2>Music of the realm</h2><p>Optional ambient soundtrack.</p><audio controls loop preload="none" src="/audio/realm.mp3">Audio playback is unavailable in this browser.</audio></section>'
    return body
