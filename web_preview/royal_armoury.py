"""Private equipment catalogue; all writes use the shared game rules."""
import re
from services.equipment import ITEMS
from services.economy_rules import STARTER,UNLOCKS
from services.evolution import PRESETS
from services.shared_gameplay import HORSE_SLOTS,GameplayError
from web_preview.site import esc,image
from web_preview.realm import gear_icon
from web_preview.knight_quarters import hidden
from web_preview.royal_stables import horse_id,coat_of

PATH="/hall/armoury"
SHOP=PATH+"/shop"
PRESET=PATH+"/presets"
SLOTS=("lance","armour","helm","shield","barding","saddle","bridle","shoes")
NAMES={"helm":"Helmet","shoes":"Horseshoes","barding":"Barding",**{k:k.title() for k in SLOTS if k not in ("helm","shoes","barding")}}
HORSE=re.compile(PATH+r"/horse/([1-9][0-9]{0,18})(?:/([a-z]+))?")
SLOT=re.compile(PATH+r"/slot/([a-z]+)")
CONFIRM=re.compile(PATH+r"/purchase/([a-z_]+)")
ACTIONS={PATH+"/buy":{"seal","item","confirm"},PATH+"/equip":{"seal","slot","item","horse"},
    PATH+"/preset":{"seal","name","action","confirm"}}

def protected(path):
    return path in (PATH,SHOP,PRESET) or any(p.fullmatch(path) for p in (HORSE,SLOT,CONFIRM))

def hpath(hid,slot=None):
    return PATH+"/horse/"+str(hid)+("/"+slot if slot else "")

def title(key):
    return ITEMS[key].name if key in ITEMS else "Unknown equipment"

def heading(name,copy,art="armoury"):
    return f'<section class="knight-heading">{image(art,name+" illustration",eager=True)}<div><p class="eyebrow">THE ROYAL ARMOURY</p><h1>{esc(name)}</h1><p>{esc(copy)}</p></div></section>'

def fields(values):
    return "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k,v in values.items())

def form(seal,action,values,label,disabled=False):
    return f'<form method="post" action="{PATH}/{action}">{hidden(seal)}{fields(values)}<button class="royal-button"{" disabled" if disabled else ""}>{esc(label)}</button></form>'

def modifiers(item):
    return {**{"Knight "+k.title():v for k,v in item.knight_stat_mods.items()},
        **{"Horse "+k.title():v for k,v in item.horse_stat_mods.items()},
        "Alignment":item.alignment_mod,"Charge":item.charge_mod,"Impact multiplier":item.impact_mult,
        "Slip modifier":item.slip_mod,"Panic resistance":item.panic_mod,"Unhorse resistance":item.unhorse_resist}

def mod_table(item,current=None):
    a=modifiers(item);b=modifiers(current) if current else {}
    rows=[]
    for k in dict.fromkeys((*a,*b)):
        default=1 if k=="Impact multiplier" else 0
        x=a.get(k,default);y=b.get(k,default)
        if x==default and y==default:continue
        delta=x-y
        value=f"{x:.2f}×" if k=="Impact multiplier" else f"{x:+d}"
        old=f"{y:.2f}×" if k=="Impact multiplier" else f"{y:+d}"
        diff=f"{delta:+.2f}" if k=="Impact multiplier" else f"{delta:+d}"
        rows.append(f'<tr><th scope="row">{esc(k)}</th>'+ (f'<td>{old}</td>' if current else "")+f'<td>{value}</td>'+ (f'<td>{diff}</td>' if current else "")+'</tr>')
    if not rows:return '<p>Neutral modifiers compared with the selected baseline.</p>'
    return '<table class="gear-comparison"><thead><tr><th>Modifier</th>'+('<th>Equipped</th>' if current else '')+'<th>Item</th>'+('<th>Change</th>' if current else '')+'</tr></thead><tbody>'+"".join(rows)+"</tbody></table>"

def availability(key,profile,state):
    if key not in UNLOCKS:return "Available without purchase",True,True,0,""
    _,metric,required,cost=UNLOCKS[key]
    amount=state["progress"].get(metric,0)
    owned=key in profile["unlocks"]
    req=f'{metric.replace("_"," ").title()}: {amount}/{required}'
    if owned:return "Owned",True,True,cost,req
    eligible=amount>=required and profile["gold"]>=cost
    return ("Ready to purchase" if eligible else "Locked — earn requirement" if amount<required else "Locked — insufficient gold"),False,eligible,cost,req

def item_card(item,profile,state,seal,*,slot=None,horse=None,current=None):
    status,owned,eligible,cost,req=availability(item.key,profile,state)
    equipped=current==item.key
    note="Equipped" if equipped else status
    body=f'<article class="parchment gear-item"><div class="equipment-emblem">{gear_icon(item.slot)}</div><p class="eyebrow">{esc(note)}</p><h3>{esc(item.name)}</h3><p>{esc(item.description)}</p>'
    body+=mod_table(item,ITEMS.get(current))
    if req:body+=f'<p class="gear-requirement">{esc(req)} · {cost} gold</p>'
    if slot and owned:
        body+=form(seal,"equip",{"slot":slot,"item":item.key,"horse":horse or "none"},"Equipped" if equipped else "Equip item",state["busy"] or equipped)
    elif not owned:
        body+=f'<a class="iron-link" href="{PATH}/purchase/{item.key}">Inspect purchase · {cost} gold</a>'
    return body+"</article>"

def slots(gear,horse=None):
    selected=[s for s in SLOTS if (s in HORSE_SLOTS)==(horse is not None)]
    return '<div class="gear-slots">'+"".join(f'<a class="iron-link" href="{hpath(horse,s) if horse is not None else PATH+"/slot/"+s}">{gear_icon(s)}<small>{esc(NAMES[s])}</small><strong>{esc(title(gear.get(s,STARTER[s])))}</strong><span>Inspect ›</span></a>' for s in selected)+"</div>"

def render(profile,state,presets,seal,path,notice=""):
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    if not profile:return heading("Royal Armoury","Equip your knight for the lists.")+message+'<section class="parchment knight-panel"><h2>Swear your oath first</h2><a href="/hall/knight">Create your knight</a></section>',200
    toolbar=f'<section class="stable-toolbar"><a class="secondary" href="{PATH}">Equipment</a><a class="secondary" href="{SHOP}">Merchant</a><a class="secondary" href="{PRESET}">Loadout presets</a></section>'
    if state["busy"]:message+='<p class="decree">Finish your active challenge before changing equipment or purchasing.</p>'
    def page(name,copy,body,art="armoury",status=200):
        return heading(name,copy,art)+toolbar+message+body,status
    if path==SHOP:
        cards="".join(item_card(ITEMS[k],profile,state,seal) for k in UNLOCKS)
        return page("The Merchant's Ledger","Spend only earned gold. Purchases do not auto-equip.",'<div class="gear-grid">'+cards+'</div>')
    if match:=CONFIRM.fullmatch(path):
        key=match[1]
        if key not in UNLOCKS:return page("Item unavailable","Return to the merchant.","",status=404)
        item=ITEMS[key];status,owned,eligible,cost,req=availability(key,profile,state)
        body=f'<section class="parchment knight-panel"><h2>{esc(item.name)}</h2><p>{esc(item.description)}</p>{mod_table(item)}<p>{esc(req)}</p><p>{esc(status)}</p><p>Price: <strong>{cost} gold</strong>. Current balance: {profile["gold"]} gold.</p>'
        if eligible and not owned:body+=f'<p>Balance after purchase: {profile["gold"]-cost} gold. Unlocks the item; does not equip it.</p>'
        body+=form(seal,"buy",{"item":key,"confirm":"yes"},"Confirm purchase",owned or not eligible or state["busy"])+f'<a href="{SHOP}">Cancel</a></section>'
        return page("Confirm the bargain","The merchant records every purchase.",body)
    if path==PRESET:
        cards=[]
        for name,label in PRESETS.items():
            p=presets.get(name);bound=profile["horse_id"]
            saved=p is not None;matches=saved and p["horse_id"]==bound
            body=f'<section class="parchment knight-panel"><h2>{esc(label)}</h2>'
            if saved:
                mount=next((h["name"] for h in profile["horses"] if h["id"]==p["horse_id"]),"Unavailable mount")
                body+=f'<p>Saved for {esc(mount)}.</p><dl class="ledger">'+"".join(f'<div><dt>{esc(NAMES.get(k,k))}</dt><dd>{esc(title(v))}</dd></div>' for k,v in p["gear"].items())+'</dl>'
            else:body+="<p>Empty preset.</p>"
            body+=form(seal,"preset",{"name":name,"action":"save","confirm":"yes"},"Replace with current loadout" if saved else "Save current loadout",state["busy"] or not bound)
            body+=form(seal,"preset",{"name":name,"action":"apply","confirm":"yes"},"Apply saved loadout",state["busy"] or not matches)
            body+=form(seal,"preset",{"name":name,"action":"delete","confirm":"yes"},"Delete preset",state["busy"] or not saved)
            cards.append(body+"</section>")
        return page("The Loadout Ledger","Presets save gear and preferred tactics for the bound horse. Applying requires that same mount.",'<div class="gear-grid">'+"".join(cards)+'</div>')
    horse=None;slot=None;gear=profile["equipment"];art="knight"
    if match:=HORSE.fullmatch(path):
        horse=next((h for h in profile["horses"] if h["id"]==int(match[1])),None)
        if not horse:return page("Mount unavailable","Return to your armoury.","",status=404)
        slot=match[2];gear=horse["details"].get("gear",{});art="horse-"+coat_of(horse)
        if slot is not None and slot not in HORSE_SLOTS:return page("Slot unavailable","Return to your armoury.","",status=404)
        if slot is None:return page(horse["name"],"Choose an equipment slot.",slots(gear,horse["id"]),art)
    elif match:=SLOT.fullmatch(path):
        slot=match[1]
        if slot not in SLOTS or slot in HORSE_SLOTS:return page("Slot unavailable","Return to your armoury.","",status=404)
    if slot:
        current=gear.get(slot,STARTER[slot])
        cards="".join(item_card(item,profile,state,seal,slot=slot,horse=horse["id"] if horse else None,current=current) for item in ITEMS.values() if item.slot==slot)
        return page(NAMES[slot],f'Currently equipped: {title(current)}. Positive and negative modifiers are shown without assuming every increase is beneficial.','<div class="gear-grid">'+cards+'</div>',art)
    horses="".join(f'<a class="iron-link" href="{hpath(h["id"])}">{esc(h["name"])}{" · Active mount" if h["id"]==profile["horse_id"] else ""} ›</a>' for h in profile["horses"][:50])
    body='<section class="parchment knight-panel"><h2>Knight equipment</h2>'+slots(gear)+'</section><section class="parchment knight-panel"><h2>Horse equipment</h2><div class="gear-slots">'+horses+'</div><p>Choose any owned horse from your <a href="/hall/stable">Royal Stables</a> to inspect its tack.</p></section>'
    return page("Royal Armoury","Inspect your gear, compare trade-offs and visit the merchant.",body)

def execute(store,actor,path,v):
    if path==PATH+"/buy":
        if v["confirm"]!="yes":raise GameplayError("Confirm purchase first.")
        store.buy_equipment(actor,v["item"])
        return SHOP
    if path==PATH+"/equip":
        hid=None if v["horse"]=="none" else horse_id(v["horse"])
        store.equip(actor,v["slot"],v["item"],horse=hid)
        return hpath(hid,v["slot"]) if hid is not None else PATH+"/slot/"+v["slot"]
    if v["confirm"]!="yes":raise GameplayError("Confirm preset action first.")
    store.preset_action(actor,v["name"],v["action"])
    return PRESET
