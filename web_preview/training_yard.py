"""Authenticated jousting and care pages. Every action uses the shared store."""
import re
from uuid import uuid4,UUID
from services.training import OPPONENTS,TRAIN_DAILY_XP_CAP,TRAIN_XP_PER_BOUT,TRAIN_COOLDOWN_SECONDS
from services.arenas import ARENAS
from services.drills import DRILLS
from services.injuries import KINDS,TREATMENTS
from services.tactics import TacticPlan,label
from services.shared_gameplay import GameplayError
from web_preview.site import esc,image
from web_preview.knight_quarters import TACTICS,hidden
from web_preview.royal_stables import horse_id
from web_preview.cinematic import player as cinematic_player

PATH="/hall/training"
CHALLENGES=PATH+"/challenges"
DRILL=PATH+"/drills"
CARE=PATH+"/infirmary"
HISTORY=PATH+"/history"
UUID_PATTERN=r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
DETAIL=re.compile(PATH+r"/challenge/("+UUID_PATTERN+")")
MATCH=re.compile(PATH+r"/match/("+UUID_PATTERN+")")
RECEIPT=re.compile(PATH+r"/treatment/("+UUID_PATTERN+")")
DRILL_RESULT=re.compile(PATH+r"/drill/([a-z]+)")
ACTIONS={PATH+"/train":{"seal","npc","arena","request",*TACTICS},
    PATH+"/issue":{"seal","opponent","arena","request"},PATH+"/lock":{"seal","challenge",*TACTICS},
    PATH+"/accept":{"seal","challenge"},PATH+"/decline":{"seal","challenge"},
    PATH+"/attempt":{"seal","drill"},PATH+"/treat":{"seal","injury","provider","request","confirm"}}

def protected(path):
    return path in (PATH,CHALLENGES,DRILL,CARE,HISTORY) or any(p.fullmatch(path) for p in (DETAIL,MATCH,RECEIPT,DRILL_RESULT))

def heading(title,copy,art="hero"):
    return f'<section class="knight-heading">{image(art,title+" illustration",eager=True)}<div><p class="eyebrow">THE TRAINING YARD</p><h1>{esc(title)}</h1><p>{esc(copy)}</p></div></section>'

def field(name,value):
    return f'<input type="hidden" name="{esc(name)}" value="{esc(value)}">'

def button(seal,action,values,text,disabled=False):
    return f'<form method="post" action="{PATH}/{action}">{hidden(seal)}{"".join(field(k,v) for k,v in values.items())}<button class="royal-button"{" disabled" if disabled else ""}>{esc(text)}</button></form>'

def tactics(plan):
    return '<div class="tactics-grid">'+"".join(f'<label class="tactic-choice">{esc(title)}<select name="{key}">'+
        "".join(f'<option value="{esc(k)}"{" selected" if k==plan.get(key) else ""}>{esc(v[0])}</option>' for k,v in choices.items())+'</select><details><summary>Field notes</summary><ul>'+
        "".join(f'<li>{esc(v[0])} — {esc(v[-1] if key in ("style","target","manoeuvre") else v[1])}</li>' for v in choices.values())+'</ul></details></label>' for key,(title,choices) in TACTICS.items())+'</div>'

def arenas():
    return '<div class="yard-arenas">'+"".join(f'<label class="coat-choice">{image("arena-"+k,a.name)}<span><input type="radio" name="arena" value="{k}"{" checked" if k=="royal_lists" else ""} required> {esc(a.name)}</span><p>{esc(a.description)}</p></label>' for k,a in ARENAS.items())+'</div>'

def result(journal):
    a,b=journal["a"],journal["b"]
    title="Draw" if a["score"]==b["score"] else (a if a["score"]>b["score"] else b)["knight"]+" victorious"
    passes="".join(f'<article class="parchment knight-panel"><h3>Pass {p["pass_no"]} — {esc(p["category"].replace("_"," ").title())}</h3><p>{esc(p["result"])}</p><p>{esc(p.get("arena_line",""))}</p><p>{esc(p.get("gear_line",""))}</p><strong>{p["points_a"]} : {p["points_b"]}</strong><ul>{"".join("<li>"+esc(n)+"</li>" for n in p.get("notes",[]))}</ul></article>' for p in journal["passes"])
    wounds="".join(f'<li>{esc(KINDS.get(w["key"],(w["key"],))[0])} · {esc(w.get("severity",""))}</li>' for w in journal.get("injuries",[])) or "<li>No recorded injuries.</li>"
    return f'<section class="joust-score"><div><small>RED</small><h2>{esc(a["knight"])}</h2><strong>{a["score"]}</strong></div><div><small>BLUE</small><h2>{esc(b["knight"])}</h2><strong>{b["score"]}</strong></div></section><section class="parchment knight-panel"><h2>{esc(title)}</h2><p>{esc(journal["arena_name"])} · {"NPC training" if journal["mode"]=="training" else "Competitive joust"}</p><p>Recorded result. Viewing this chronicle never rerolls combat or grants rewards.</p><h3>Recorded wounds</h3><ul>{wounds}</ul></section>'+passes

def render(profile,state,seal,path,detail=None,notice=""):
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    toolbar='<section class="stable-toolbar">'+"".join(f'<a class="secondary" href="{p}">{n}</a>' for p,n in ((PATH,"Practice"),(CHALLENGES,"Challenges"),(DRILL,"Drills"),(CARE,"Infirmary"),(HISTORY,"Match chronicle")))+'</section>'
    def page(name,copy,body,art="hero",status=200):
        return heading(name,copy,art)+toolbar+message+body,status
    if not profile:return page("Training Yard","Swear your oath first.",'<section class="parchment knight-panel"><a href="/hall/knight">Create your knight</a></section>')
    busy=state["busy"];mounted=bool(profile["horse_id"])
    if path==HISTORY:
        rows="".join(f'<li><a href="{PATH}/match/{m["id"]}">{esc(m["a"])} vs {esc(m["b"])} · {m["score_a"]}:{m["score_b"]}</a> — {esc(m["mode"])} · {esc(m["at"][:16].replace("T"," "))} UTC</li>' for m in state["history"])
        return page("Match chronicle","Your latest 30 recorded jousts.",'<section class="parchment knight-panel"><ul>'+ (rows or "<li>No recorded jousts.</li>")+'</ul></section>')
    if MATCH.fullmatch(path):
        return page("The Herald's Verdict","Recorded pass-by-pass result.",cinematic_player(detail)+result(detail),"arena-"+detail["arena_key"])
    if RECEIPT.fullmatch(path):
        return page("Treatment receipt","The physician's record.",f'<section class="parchment knight-panel"><h2>{esc(detail["provider"])}</h2><p>{"Successful treatment" if detail["success"] else "Treatment failed"}. {detail["cost"]} gold spent.</p><p>Recovery reduced by {detail["hours_reduced"]:.1f} hours. Balance after treatment: {detail["gold"]} gold.</p><p>Recovery: {esc(detail["recovers_at"][:16].replace("T"," "))} UTC.</p><p>{"Support granted for the next eligible competitive match within 24 hours." if detail["support_ready"] else "No support granted."}</p></section>',"infirmary")
    if DRILL_RESULT.fullmatch(path):
        name=DRILLS[DRILL_RESULT.fullmatch(path)[1]][0]
        return page(name,"Recorded specialist drill.",f'<section class="parchment knight-panel"><h2>{"Success" if detail["success"] else "Try again another day"}</h2><p>{detail["roll"]} + {detail["bonus"]} = {detail["roll"]+detail["bonus"]} (target {detail["target"]})</p><p>Date: {esc(detail["day"])} UTC. Cosmetic mastery only.</p></section>')
    if path==DRILL:
        d=profile["drills"]
        cards="".join(f'<article class="parchment knight-panel"><h2>{esc(v[0])}</h2><p>{esc(v[4])}</p><p>{esc(v[1].title())} + {esc(v[2].title())} + d20; target {v[3]}.</p>'+button(seal,"attempt",{"drill":k},"Attempt drill" if k in d["available"] else "Attempted today",busy or not mounted or k not in d["available"])+'</article>' for k,v in DRILLS.items())
        return page("Specialist drills",f'Mastery {d["mastery"]} · {d["completed"]}/4 attempted today. Resets at midnight UTC.','<div class="gear-grid">'+cards+'</div>')
    if path==CARE:
        cards=[]
        for wound in profile["injuries"]:
            choices=[]
            for k,v in TREATMENTS.items():
                choices.append(f'<article class="gear-item"><h3>{esc(v["name"])}</h3><p>{esc(v["description"])} {v["cost"]} gold; up to {v["hours"]} hours; {v["failure"]}% failure risk. Gold spent even on failure.</p><details><summary>Confirm treatment</summary>'+button(seal,"treat",{"injury":wound["id"],"provider":k,"request":str(uuid4()),"confirm":"yes"},f'Pay {v["cost"]} gold',busy or profile["gold"]<v["cost"])+'</details></article>')
            cards.append(f'<section class="parchment knight-panel"><h2>{esc(KINDS.get(wound["key"],(wound["key"],))[0])}</h2><p>Recovers {esc(wound["recovers_at"][:16].replace("T"," "))} UTC. Severity: {esc(wound["details"].get("severity",""))}.</p><div class="gear-grid">{"".join(choices)}</div></section>')
        return page("The Infirmary","Treat wounds or allow natural recovery.",f'<section class="parchment knight-panel"><p>Balance: {profile["gold"]} gold. Minimum remaining recovery: 3 hours. {"Competitive medical support ready." if profile["support_ready"] else "No medical support ready."}</p></section>'+("".join(cards) or '<section class="parchment knight-panel">No active wounds.</section>'),"infirmary")
    if DETAIL.fullmatch(path):
        d=detail;cid=d["id"];own=d["your_seat"];locked=d["locked_"+own]
        body=f'<section class="parchment knight-panel"><h2>{esc(d["a"])} vs {esc(d["b"])}</h2><p>{esc(ARENAS[d["arena"]].name)} · {esc(d["status"].title())}</p><p>Red: {"Locked" if d["locked_a"] else "Not locked"} · Blue: {"Locked" if d["locked_b"] else "Not locked"}</p>'
        if d["match"]:body+=f'<a href="{PATH}/match/{d["match"]}">Read recorded result ›</a>'
        if d["status"]=="pending":
            body+=f'<p>Expires in {d["seconds"]} seconds. Refresh to check opponent readiness.</p><a href="{path}">Refresh challenge</a>'
            if not locked:
                body+=f'<form method="post" action="{PATH}/lock">{hidden(seal)}{field("challenge",cid)}{tactics(profile["tactics"])}<button class="royal-button">Lock private tactics</button></form>'
            else:body+=f'<p>Your locked tactics: {esc(label(TacticPlan(**d["your_plan"])))}</p>'
            if own=="b":body+=button(seal,"accept",{"challenge":cid},"Accept and joust",not(d["locked_a"] and d["locked_b"]))
            body+=button(seal,"decline",{"challenge":cid},"Close challenge")
        return page("Private challenge","Only your own tactics are visible before resolution.",body+"</section>","arena-"+d["arena"])
    if path==CHALLENGES:
        entries="".join(f'<li><a href="{PATH}/challenge/{d["id"]}">{esc(d["a"])} vs {esc(d["b"])}</a> · {esc(d["status"])}</li>' for d in state["challenges"]) or "<li>No challenges.</li>"
        opts="".join(f'<option value="{o["account"]}">{esc(o["name"])}</option>' for o in state["opponents"])
        ready=mounted and not busy and not state["cooldowns"].get("challenge") and bool(opts)
        body=f'<section class="parchment knight-panel"><h2>Issue a challenge</h2><p>Both riders need a bound horse and must lock tactics. Only the challenged rider accepts. Invitation expires in 240 seconds.</p><p>Challenge cooldown: {state["cooldowns"].get("challenge",0)} seconds.</p><form method="post" action="{PATH}/issue">{hidden(seal)}{field("request",uuid4())}<fieldset{" disabled" if not ready else ""}><legend>Choose opponent and arena</legend><label>Opponent<select name="opponent" required>{opts}</select></label>{arenas()}<button class="royal-button">Issue challenge</button></fieldset></form></section><section class="parchment knight-panel"><h2>Your challenges</h2><ul>{entries}</ul></section>'
        return page("The Jousting Lists","Challenge another rider across Discord or web.",body)
    trainers="".join(f'<label class="trainer-choice"><input type="radio" name="npc" value="{n.key}"{" checked" if n.level==1 else ""} required><span><small>LEVEL {n.level} · {esc(n.title)}</small><strong>{esc(n.name)}</strong><p>{esc(n.personality)} Mount: {esc(n.horse_name)}.</p></span></label>' for n in OPPONENTS)
    ready=mounted and not busy and not state["cooldowns"].get("training")
    body=f'<section class="parchment knight-panel"><h2>Practice joust</h2><p>{TRAIN_XP_PER_BOUT} yard XP per bout, {TRAIN_DAILY_XP_CAP} per UTC day. No gold or competitive credit; injuries possible.</p><p>Today: {state["xp_today"]}/{TRAIN_DAILY_XP_CAP} XP · cooldown: {state["cooldowns"].get("training",0)} seconds.</p><p>{"Bind a horse in the Royal Stables first." if not mounted else "Resolve your pending challenge first." if busy else "Choose your opponent, arena and tactics."}</p><form method="post" action="{PATH}/train">{hidden(seal)}{field("request",uuid4())}<fieldset{" disabled" if not ready else ""}><legend>Twelve training opponents</legend><div class="trainer-grid">{trainers}</div><h3>Choose the field</h3>{arenas()}<h3>Choose your tactics</h3>{tactics(profile["tactics"])}<button class="royal-button">Ride into the lists</button></fieldset></form></section>'
    return page("Training Yard","Practice your lance and seat before competing.",body)

def execute(store,actor,path,v):
    action=path.rsplit("/",1)[1]
    if action=="train":
        j=store.train(actor,v["npc"],v["arena"],TacticPlan(**{k:v[k] for k in TACTICS}),request_id=v["request"])
        return PATH+"/match/"+j["id"]
    if action=="issue":
        cid=store.create_challenge(actor,horse_id(v["opponent"]),v["arena"],request_id=v["request"])
        return PATH+"/challenge/"+str(cid)
    if action=="lock":
        store.lock_tactics(actor,v["challenge"],TacticPlan(**{k:v[k] for k in TACTICS}))
        return PATH+"/challenge/"+str(UUID(v["challenge"]))
    if action=="accept":
        return PATH+"/match/"+store.accept(actor,v["challenge"])["id"]
    if action=="decline":
        store.decline(actor,v["challenge"]);return CHALLENGES
    if action=="attempt":
        store.run_drill(actor,v["drill"]);return PATH+"/drill/"+v["drill"]
    if action=="treat":
        if v["confirm"]!="yes":raise GameplayError("Confirm treatment first")
        store.treat(actor,horse_id(v["injury"]),v["provider"],v["request"])
        return PATH+"/treatment/"+str(UUID(v["request"]))
    raise GameplayError("Unknown yard action")
