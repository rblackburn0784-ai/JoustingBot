"""Authenticated medieval knight UI; no direct gameplay writes."""
from services.character_rules import STATS,STAT_POOL,STAT_MIN,STAT_MAX,validate_stats
from services.tactics import TacticPlan,STYLES,TARGETS,MOVES,GUARDS,CHARGE_INTENSITIES,LANCE_CONTROLS
from services.equipment import ITEMS
from services.injuries import KINDS
from web_preview.site import esc,image
from web_preview.realm import gear_display

PATH="/hall/knight"
DEFAULT=dict(zip(STATS,(4,4,3,3,3,3)))
TACTICS={"style":("Riding style",STYLES),"target":("Lance target",TARGETS),
    "manoeuvre":("Special manoeuvre",MOVES),"shield_guard":("Shield guard",GUARDS),
    "charge_intensity":("Charge intensity",CHARGE_INTENSITIES),"lance_control":("Lance grip",LANCE_CONTROLS)}
ACTIONS={PATH+"/create":{"seal","name",*STATS},PATH+"/respec":{"seal",*STATS},
    PATH+"/tactics":{"seal",*TACTICS}}
DESCRIPTIONS={"strength":"Force behind the lance","control":"Precision and alignment","endurance":"Sustained effort",
    "agility":"Balance and movement","resolve":"Defence under pressure","tactics":"Tactical execution"}
NAV=(("/hall","Great Hall"),(PATH,"My Knight"),("/hall/stable","Stables"),("/hall/armoury","Armoury"),
    ("/hall/training","Training"),("/hall/tournaments","Tournaments"),("/hall/houses","Houses"),("/hall/honours","Honours"),("/account","Account Ledger"))

def statusbar(status,seal,*,path=''):
    if status:
        summary=f'<strong>{esc(status["name"])}</strong><span>Gold <b>{status["gold"]}</b></span><span>Yard XP <b>{status["xp"]}</b></span><span>Active wounds <b>{status["injuries"]}</b></span>'
    else:summary='<strong>Unsworn rider</strong><a href="/hall/knight">Create your knight</a>'
    def selected(href):
        return ' aria-current="page"' if path==href or (href!="/hall" and path.startswith(href+"/")) else ""
    links="".join(f'<a href="{href}"{selected(href)}>{esc(label)}</a>' for href,label in NAV)
    return f'<section class="rider-status" aria-label="Player status"><div class="status-line">{summary}<form method="post" action="/logout"><input type="hidden" name="seal" value="{esc(seal)}"><button class="iron-link">Sign out</button></form></div><nav class="chamber-nav" aria-label="Player chambers">{links}</nav></section>'

def hidden(seal):
    return f'<input type="hidden" name="seal" value="{esc(seal)}">'

def stat_form(seal,stats,*,create=False,disabled=False):
    fields="".join(f'<label class="attribute" for="attr-{k}"><span><strong>{k.title()}</strong><small>{esc(DESCRIPTIONS[k])}</small></span><input id="attr-{k}" name="{k}" type="number" min="{STAT_MIN}" max="{STAT_MAX}" step="1" required value="{stats[k]}"></label>' for k in STATS)
    name='<label for="knight-name">Knight name</label><input id="knight-name" name="name" required minlength="2" maxlength="24" autocomplete="off">' if create else ""
    action="create" if create else "respec"
    label="Swear your oath" if create else "Record new allocation"
    disable=" disabled" if disabled else ""
    return f'<form class="allocation" method="post" action="{PATH}/{action}" data-allocation>{hidden(seal)}{name}<fieldset{disable}><legend>Distribute {STAT_POOL} attribute points</legend><p>Each attribute must be between {STAT_MIN} and {STAT_MAX}.</p><div class="attribute-grid">{fields}</div><p class="point-ledger" aria-live="polite">Total: <output data-total>{sum(stats.values())}</output> / {STAT_POOL}</p><button class="royal-button" type="submit">{label}</button></fieldset></form>'

def tactics_form(seal,plan,busy):
    fields=[]
    for key,(label,choices) in TACTICS.items():
        options="".join(f'<option value="{esc(k)}"{" selected" if k==plan[key] else ""}>{esc(v[0])}</option>' for k,v in choices.items())
        descriptions="".join(f'<li><strong>{esc(v[0])}</strong> — {esc(v[-1] if key in ("style","target","manoeuvre") else v[1])}</li>' for v in choices.values())
        fields.append(f'<div class="tactic-choice"><label for="tactic-{key}">{esc(label)}</label><select id="tactic-{key}" name="{key}">{options}</select><details><summary>Field notes</summary><ul>{descriptions}</ul></details></div>')
    disable=" disabled" if busy else ""
    return f'<form method="post" action="{PATH}/tactics">{hidden(seal)}<fieldset{disable}><legend>Preferred combat tactics</legend><div class="tactics-grid">{"".join(fields)}</div><button class="royal-button">Record tactics</button></fieldset></form>'

def render(profile,career,seal,notice=""):
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    if not profile:
        return '<section class="knight-heading">'+image("knight","Knight’s quarters",eager=True)+'<div><p class="eyebrow">THE KNIGHTLY REGISTRY</p><h1>Swear your oath</h1><p>One knight. One career. Make your place in the realm.</p></div></section><section class="parchment knight-panel">'+message+stat_form(seal,DEFAULT,create=True)+'</section><script src="/static/knight.js" defer></script>'
    record=career["record"]
    stats=[("Prestige",career["prestige"]),("Reputation",career["reputation"])]
    metrics="".join(f'<div><small>{esc(k)}</small><strong>{v}</strong></div>' for k,v in stats)
    career_rows="".join(f'<div><dt>{esc(label)}</dt><dd>{record.get(key,0)}</dd></div>' for key,label in (("jousts","Competitive jousts"),("wins","Victories"),("losses","Defeats"),("draws","Draws"),("lance_breaks","Lance breaks"),("unhorsings","Unhorsings")))
    bars="".join(f'<div class="attribute-meter"><span>{k.title()}</span><meter min="0" max="{STAT_MAX}" value="{profile["stats"][k]}">{profile["stats"][k]}</meter><b>{profile["stats"][k]}/{STAT_MAX}</b></div>' for k in STATS)
    equipment="".join(f'<div><dt>{esc(slot.title())}</dt><dd>{esc(ITEMS[item].name if item in ITEMS else item)}</dd></div>' for slot,item in profile["equipment"].items())
    horse=next((h for h in profile["horses"] if h["id"]==profile["horse_id"]),None)
    injuries="".join(f'<li><strong>{esc(KINDS.get(i["key"],(i["key"],))[0])}</strong> — {esc(i["details"].get("severity","wound"))}; recovers <time datetime="{esc(i["recovers_at"])}">{esc(i["recovers_at"][:16].replace("T"," "))} UTC</time></li>' for i in profile["injuries"]) or "<li>No active wounds.</li>"
    reason="Active challenge or registered tournament prevents reallocation." if career["busy"] or career["tournament"] else ("Reallocation available now." if career["respec_ready"] else "Available after "+career["respec_at"][:16].replace("T"," ")+" UTC.")
    return f'''<section class="knight-heading">{image("knight","Knight's quarters",eager=True)}<div><p class="eyebrow">THE KNIGHT'S QUARTERS</p><h1>{esc(profile["name"])}</h1><p>{esc(career["tier"])} · {"Mounted" if horse else "Awaiting a mount"}</p></div></section>
    {message}<section class="knight-metrics career-metrics" aria-label="Career summary">{metrics}</section>
    <div class="knight-grid"><section class="parchment knight-panel"><h2>Attributes</h2>{bars}<details><summary>Reallocate attributes</summary><p>One reallocation every 14 days. {esc(reason)}</p>{stat_form(seal,profile["stats"],disabled=not career["respec_ready"])}</details></section>
    <section class="parchment knight-panel"><h2>Chronicle of deeds</h2><p>Verified competitive matches and tournament bouts only. NPC training is not ranked.</p><dl class="ledger">{career_rows}</dl></section>
    <section class="parchment knight-panel"><h2>Arms &amp; mount</h2>{gear_display(profile["equipment"])}<p>Bound horse: {esc(horse["name"] if horse else "None")}</p><a href="/hall/armoury">Armoury</a> · <a href="/hall/stable">Royal Stables</a></section>
    <section class="parchment knight-panel"><h2>Infirmary record</h2><ul>{injuries}</ul><a href="/hall/training/infirmary">Visit the infirmary ›</a></section></div>
    <section class="parchment knight-panel"><h2>Battle doctrine</h2><p>Preferences are shared with Discord. Active challenges protect the locked tactics.</p>{tactics_form(seal,profile["tactics"],career["busy"])}</section><script src="/static/knight.js" defer></script>'''

def execute(store,actor,path,values):
    if path.endswith("/tactics"):
        store.set_tactics(actor,TacticPlan(**{k:values[k] for k in TACTICS}))
    else:
        stats={k:int(values[k]) for k in STATS if values[k].isascii() and values[k].isdigit() and len(values[k])==1}
        validate_stats(stats)
        if path.endswith("/create"):store.create_knight(actor,values["name"],stats)
        else:store.respec(actor,stats)
