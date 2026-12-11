"""Royal tournament hall and honorary Houses. Shared CircuitStore is authoritative."""
import re
from datetime import datetime,timezone
from services.circuit import MAX_HOUSES,MAX_MEMBERS,HOUSE_TRANSFER_HOURS,SEASON_DAYS
from services.tournaments import pending
from services.shared_circuit import uid
from services.shared_gameplay import GameplayError
from services.arenas import ARENAS
from web_preview.site import esc,image
from web_preview.knight_quarters import hidden
from web_preview.royal_stables import horse_id
from web_preview.training_yard import UUID_PATTERN

PATH="/hall/tournaments"
HOUSES="/hall/houses"
CIRCUIT=PATH+"/circuit"
CHAMPIONS=PATH+"/champions"
EVENT=re.compile(PATH+r"/event/("+UUID_PATTERN+")")
HOUSE=re.compile(HOUSES+r"/([1-9][0-9]{0,18})")
ACTIONS={PATH+"/create":{"seal","name","size","format","seeding","checkin","schedule","championship"},
    PATH+"/registration":{"seal","event","action","confirm"},
    PATH+"/marshal":{"seal","event","action","pairing","confirm"},
    HOUSES+"/action":{"seal","action","value","confirm"}}

def protected(path):
    return path in (PATH,HOUSES,CIRCUIT,CHAMPIONS) or bool(EVENT.fullmatch(path) or HOUSE.fullmatch(path))

def event_path(eid):return PATH+"/event/"+str(eid)
def form(seal,action,values,label,disabled=False):
    fields="".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k,v in values.items())
    return f'<form method="post" action="{action}">{hidden(seal)}{fields}<button class="royal-button"{" disabled" if disabled else ""}>{esc(label)}</button></form>'

def heading(title,copy,art="tournament"):
    return f'<section class="knight-heading">{image(art,title+" illustration",eager=True)}<div><p class="eyebrow">THE GRAND TOURNAMENT CIRCUIT</p><h1>{esc(title)}</h1><p>{esc(copy)}</p></div></section>'

def name_of(d,k):
    return d["names"].get(k,"Former rider") if k is not None else "Awaiting qualifier"

def create_form(seal):
    return f'''<section class="parchment knight-panel"><h2>Royal decree — create tournament</h2>
    <p>Only administrators may create, start, run or cancel an event. One active event per realm.</p>
    <form method="post" action="{PATH}/create">{hidden(seal)}
    <label>Event name<input name="name" required minlength="3" maxlength="50" placeholder="The King's Cup"></label>
    <div class="tactics-grid"><label>Riders<select name="size"><option>4</option><option>8</option></select></label>
    <label>Format<select name="format"><option value="single_elimination">Single elimination</option><option value="round_robin">Round robin</option></select></label>
    <label>Seeding<select name="seeding"><option value="random">Random</option><option value="ranked">Ranked (knockout only)</option></select></label>
    <label>Check-in<select name="checkin"><option value="yes">Required</option><option value="no">Not required</option></select></label>
    <label>Scheduled start (optional, UTC)<input type="datetime-local" name="schedule"></label>
    <label>Event type<select name="championship"><option value="no">Open tournament</option><option value="yes">Qualified circuit final</option></select></label></div>
    <p>Scheduled dates must be within 60 days. Circuit finals require ranked knockout and qualified riders.</p>
    <button class="royal-button">Open registration</button></form></section>'''

def bracket(d,e):
    league=e["format"]=="round_robin";rounds=[]
    for i,rnd in enumerate(e["rounds"]):
        label=f"Fixture {i+1}" if league else "Final" if i==len(e["rounds"])-1 else "Semi-finals" if i==len(e["rounds"])-2 else "Quarter-finals"
        cards=[]
        for p in rnd:
            complete=p["status"]=="complete";score=p.get("score")
            riders="".join(f'<div class="bracket-rider{" advances" if complete and p["winner"]==k else ""}"><span>{esc(name_of(d,k))}</span><b>{score[j] if score is not None else "—"}</b></div>' for j,k in enumerate((p["a"],p["b"])))
            replay=f'<a href="/hall/training/match/{esc(p["record_id"])}">Watch recorded bout ›</a>' if complete and p.get("record_id") and d["kid"] in (p["a"],p["b"]) else ""
            decision=f'<p>{esc(p["tiebreak"])}</p>' if p.get("tiebreak") else ""
            cards.append(f'<article class="bracket-card"><small>{esc(ARENAS[p["arena_key"]].name)} · {"Complete" if complete else "Pending"}</small>{riders}{decision}{replay}</article>')
        rounds.append(f'<section class="bracket-round"><h3>{label}</h3>{"".join(cards)}</section>')
    body='<div class="'+("league-fixtures" if league else "tournament-bracket")+'">'+"".join(rounds)+'</div>'
    if league:
        tally={k:[0,0] for k in e["entrants"]}
        for rnd in e["rounds"]:
            for p in rnd:
                if p["status"]=="complete" and p.get("score") is not None:
                    for k in (p["a"],p["b"]):tally[k][0]+=1
                    tally[p["winner"]][1]+=1
        rows=sorted(tally.items(),key=lambda v:(-v[1][1],v[0]))
        body='<section class="parchment knight-panel"><h2>League standings</h2>'+table(("Rider","Played","Wins","Points"),[(name_of(d,k),v[0],v[1],v[1]*3) for k,v in rows])+'</section>'+body
    return body

def table(headers,rows):
    if not rows:return "<p>No verified results yet.</p>"
    return '<div class="circuit-table"><table><thead><tr>'+"".join(f'<th scope="col">{esc(h)}</th>' for h in headers)+'</tr></thead><tbody>'+"".join("<tr>"+"".join(f'<td>{esc(v)}</td>' for v in row)+"</tr>" for row in rows)+'</tbody></table></div>'

def render(d,seal,path,notice=""):
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    toolbar='<section class="stable-toolbar">'+"".join(f'<a class="secondary" href="{p}">{label}</a>' for p,label in ((PATH,"Tournament Hall"),(HOUSES,"Noble Houses"),(CIRCUIT,"Grand Circuit"),(CHAMPIONS,"Champions Hall")))+'</section>'
    def page(title,copy,body,art="tournament",status=200):return heading(title,copy,art)+toolbar+message+body,status
    kid=d["kid"];e=d["event"];admin=d["admin"]
    if path==CIRCUIT:
        season=d.get("season")
        desc=f'{season["name"]} · {season["start"][:10]} to {season["end"][:10]} UTC (end exclusive)' if season else "No active season"
        rows=[(i+1,r["name"],r["played"],r["wins"],r["points"]) for i,r in enumerate(d["standings"])]
        houses=[(i+1,r["name"],r["wins"],r["points"]) for i,r in enumerate(d["house_standings"])]
        return page("The King's Circuit",desc,f'<section class="parchment knight-panel"><h2>Rider standings</h2><p>{SEASON_DAYS}-day seasons. Verified tournament results only. 2 participation points, 5 for a win, 10 for a crown and 3 for a knockout runner-up.</p>{table(("Rank","Knight","Played","Wins","Points"),rows)}</section><section class="parchment knight-panel"><h2>House standings</h2><p>1 participation, 3 victory, 1 rival-House victory bonus. Intra-House bouts do not score. No combat or gold bonuses.</p>{table(("Rank","House","Wins","Points"),houses)}</section>')
    if path==CHAMPIONS:
        cards="".join(f'<article class="parchment knight-panel"><p class="eyebrow">{esc(c["date"])} · SEASON {esc(c["season"])}</p><h2>{esc(c["name"])}</h2><p>Champion: <strong>{esc(name_of(d,c["champion"]))}</strong></p><p>{c["size"]} riders · {esc(c["format"].replace("_"," "))}</p><a href="{event_path(c["event_id"])}">Inspect completed tournament ›</a></article>' for c in d["champions"])
        return page("Hall of Champions","Verified tournament crowns and recorded history.",'<div class="gear-grid">'+(cards or '<p>No verified champions yet.</p>')+'</div>',"trophies")
    if path==HOUSES or HOUSE.fullmatch(path):
        mine=next((h for h in d["houses"] if any(m["id"]==kid for m in h["members"])),None)
        if match:=HOUSE.fullmatch(path):
            h=next((h for h in d["houses"] if h["id"]==int(match[1])),None)
            if not h:return page("House unavailable","Return to the roster.","",status=404)
            body=f'<section class="parchment knight-panel"><h2>{esc(h["name"])}</h2><p>Captain: {esc(name_of(d,h["captain"]))} · {len(h["members"])}/{MAX_MEMBERS} members</p><ul>'+"".join(f'<li>{esc(m["name"])}{" · Captain" if m["id"]==h["captain"] else ""}</li>' for m in h["members"])+'</ul>'
            if kid and not mine:body+=form(seal,HOUSES+"/action",{"action":"join","value":h["id"],"confirm":"yes"},"Swear allegiance",len(h["members"])>=MAX_MEMBERS)
            if mine and mine["id"]==h["id"]:
                if h["captain"]==kid and len(h["members"])>1:
                    opts="".join(f'<option value="{m["id"]}">{esc(m["name"])}</option>' for m in h["members"] if m["id"]!=kid)
                    body+=f'<form method="post" action="{HOUSES}/action">{hidden(seal)}<input type="hidden" name="action" value="transfer"><input type="hidden" name="confirm" value="yes"><label>New captain<select name="value">{opts}</select></label><button class="royal-button">Transfer captaincy</button></form>'
                body+=f'<details><summary>Leave House</summary><p>Transfer cooldown: {HOUSE_TRANSFER_HOURS} hours. A last member leaving archives the House.</p>'+form(seal,HOUSES+"/action",{"action":"leave","value":"","confirm":"yes"},"Confirm departure",h["captain"]==kid and len(h["members"])>1)+'</details>'
            return page(h["name"],"The noble roster.",body+'</section>')
        cards="".join(f'<a class="house-standard" href="{HOUSES}/{h["id"]}"><span class="house-crest" aria-hidden="true">✦</span><h3>{esc(h["name"])}</h3><p>{len(h["members"])}/{MAX_MEMBERS} members</p><p>Captain: {esc(name_of(d,h["captain"]))}</p></a>' for h in d["houses"])
        body=f'<section class="parchment knight-panel"><h2>Your allegiance</h2><p>{esc(mine["name"]) if mine else "No House sworn."} One membership per knight, maximum {MAX_HOUSES} Houses. Houses are honorary, not stat bonuses.</p>'
        if mine:body+=f'<a href="{HOUSES}/{mine["id"]}">Manage your House ›</a>'
        elif kid:body+=f'<form method="post" action="{HOUSES}/action">{hidden(seal)}<input type="hidden" name="action" value="create"><input type="hidden" name="confirm" value="yes"><label>House name<input name="value" minlength="3" maxlength="32" required></label><button class="royal-button">Found a Noble House</button></form>'
        else:body+='<a href="/hall/knight">Create your knight first</a>'
        return page("Noble Houses","Swear allegiance and compete for your banner.",body+'</section><div class="house-grid">'+cards+'</div>')
    body='<section class="parchment knight-panel"><p>Joining consents to marshal-run bouts using your saved preferred tactics, equipment and injuries. <a href="/hall/knight">Manage battle doctrine</a> before entering.</p></section>'
    if not e:
        return page("Tournament Hall","The royal lists await their next competition.",body+'<section class="parchment knight-panel"><h2>No active tournament</h2><p>Visit the Champions Hall for past events.</p></section>'+(create_form(seal) if admin else ""))
    eid=e["id"];registered=kid in e["entrants"];ready=pending(e) if e["status"]=="running" else None
    meta=f'{esc(e["format"].replace("_"," ").title())} · {esc(e["seeding"].title())} seeding · {len(e["entrants"])}/{e["size"]} riders'
    body+=f'<section class="parchment knight-panel"><p class="eyebrow">{esc(e["status"].title())}</p><h2>{esc(e["name"])}</h2><p>{meta}</p>'
    if e.get("scheduled_at"):body+=f'<p>Scheduled start: {esc(e["scheduled_at"])} UTC</p>'
    if e.get("championship"):body+='<p>Qualified circuit final.</p>'
    body+='<ul>'+"".join(f'<li>{esc(name_of(d,k))}{" · Checked in" if k in e["checked_in"] else ""}</li>' for k in e["entrants"])+'</ul>'
    if e["status"]=="registration":
        qualified=e["qualified_entrants"] is None or kid in e["qualified_entrants"]
        body+=form(seal,PATH+"/registration",{"event":eid,"action":"join","confirm":"yes"},"Enter tournament",not kid or registered or not qualified or len(e["entrants"])>=e["size"])
        body+=form(seal,PATH+"/registration",{"event":eid,"action":"leave","confirm":"yes"},"Withdraw",not registered)
        if e["require_checkin"]:body+=form(seal,PATH+"/registration",{"event":eid,"action":"checkin","confirm":"yes"},"Check in",not registered or kid in e["checked_in"])
    if e.get("champion") is not None:body+=f'<h3>Champion: {esc(name_of(d,e["champion"]))}</h3>'
    body+="</section>"
    if admin and e["status"] in ("registration","running"):
        body+='<section class="parchment knight-panel"><h2>Royal Marshal</h2>'
        if e["status"]=="registration":
            full=len(e["entrants"])==e["size"] and (not e["require_checkin"] or set(e["entrants"])==set(e["checked_in"]))
            body+=form(seal,PATH+"/marshal",{"event":eid,"action":"start","pairing":"","confirm":"yes"},"Start tournament",not full)
        if ready:body+=form(seal,PATH+"/marshal",{"event":eid,"action":"bout","pairing":ready["match"]["id"],"confirm":"yes"},"Run next recorded bout")
        if not any(p["status"]=="complete" for rnd in e["rounds"] for p in rnd):body+='<details><summary>Cancel tournament</summary>'+form(seal,PATH+"/marshal",{"event":eid,"action":"cancel","pairing":"","confirm":"yes"},"Confirm cancellation")+'</details>'
        body+="</section>"
    if e["rounds"]:body+=bracket(d,e)
    return page("Tournament Hall","From first challenge to the royal crown.",body)

def execute(store,actor,path,v):
    if path==PATH+"/create":
        if v["size"] not in ("4","8") or v["checkin"] not in ("yes","no") or v["championship"] not in ("yes","no"):raise GameplayError("Invalid tournament settings")
        schedule=None
        if v["schedule"]:
            try:
                schedule=datetime.strptime(v["schedule"],"%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).isoformat()
            except ValueError:raise GameplayError("Use the UTC date and time field") from None
        eid=store.create_event(actor,v["name"],int(v["size"]),v["format"],v["seeding"],v["checkin"]=="yes",schedule,v["championship"]=="yes")
        return event_path(eid)
    if v["confirm"]!="yes":raise GameplayError("Confirm the action first")
    if path==PATH+"/registration":
        store.registration(actor,v["event"],v["action"]);return event_path(uid(v["event"]))
    if path==PATH+"/marshal":
        action=v["action"]
        if action=="start" and not v["pairing"]:store.start_event(actor,v["event"])
        elif action=="cancel" and not v["pairing"]:store.cancel_event(actor,v["event"])
        elif action=="bout":store.next_bout(actor,v["event"],v["pairing"])
        else:raise GameplayError("Invalid marshal action")
        return event_path(uid(v["event"]))
    action=v["action"]
    value=horse_id(v["value"]) if action in ("join","transfer") else v["value"] if action=="create" else None
    store.house_action(actor,action,value)
    return HOUSES
