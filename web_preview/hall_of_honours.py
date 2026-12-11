"""Hall of Honours: original verified progression and cosmetic standards."""
import re
from services.banner_art import BANNER_FILES
from services.competition import TITLE_RULES,CATEGORIES
from services.tournament_awards import TOURNAMENT_ACHIEVEMENTS
from services.evolution import GOAL_RENOWN
from services.arenas import ARENAS
from services.shared_gameplay import GameplayError
from web_preview.site import esc,image
from web_preview.knight_quarters import hidden
from web_preview.tournament_hall import table

PATH="/hall/honours"
TITLES=PATH+"/titles"
EARNED=TITLES+"/earned"
TROPHIES=PATH+"/trophies"
DAILY=PATH+"/daily"
MISSIONS=PATH+"/missions"
LEADERS=PATH+"/leaderboards"
ARENAS_PATH=PATH+"/arenas"
CHRONICLE=PATH+"/chronicle"
ACTIONS={PATH+"/equip":{"seal","title"},PATH+"/claim":{"seal","goal","day"}}
PAGES=(PATH,TITLES,EARNED,TROPHIES,DAILY,MISSIONS,LEADERS,ARENAS_PATH,CHRONICLE)
LEADER=re.compile(LEADERS+r"/([a-z_]+)")
def protected(path):
    return path in PAGES or bool(LEADER.fullmatch(path))

def current_attr(selected):return ' aria-current="page"' if selected else ""

def category(path):
    m=LEADER.fullmatch(path)
    return m[1] if m else "wins"

def banner(key,name):
    if key not in BANNER_FILES:return ""
    return f'<img class="honour-banner" src="/art/banner-{esc(key)}.webp" alt="{esc(name)} banner" width="300" height="450" loading="lazy" decoding="async">'

def heading(title,copy,art="trophies"):
    return f'<section class="knight-heading">{image(art,title+" illustration",eager=True)}<div><p class="eyebrow">THE HALL OF HONOURS</p><h1>{esc(title)}</h1><p>{esc(copy)}</p></div></section>'

def form(seal,action,fields,label,disabled=False):
    inputs="".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k,v in fields.items())
    return f'<form method="post" action="{PATH}/{action}">{hidden(seal)}{inputs}<button class="royal-button"{" disabled" if disabled else ""}>{esc(label)}</button></form>'

def progress(v):
    n=max(0,int(v["progress"]));goal=max(1,int(v["required"]))
    return f'<p class="honour-progress"><progress value="{min(n,goal)}" max="{goal}" aria-label="{esc(v["name"])} progress"></progress><strong>{n}/{goal}</strong></p>'

def award_date(v):
    return f'<p class="award-date">Recorded {esc(v["awarded_at"][:10])} UTC</p>' if v.get("awarded_at") else ""

def render(summary,d,seal,path,notice=""):
    toolbar='<section class="stable-toolbar honours-toolbar">'+"".join(f'<a class="secondary" href="{p}"{current_attr(p==path)}>{label}</a>' for p,label in ((PATH,"Honours"),(TITLES,"Standards"),(TROPHIES,"Trophies"),(DAILY,"Daily objectives"),(MISSIONS,"House missions"),(LEADERS,"Rankings"),(ARENAS_PATH,"Arena champions"),(CHRONICLE,"Chronicle")))+'</section>'
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    def page(title,copy,body,art="trophies",status=200):return heading(title,copy,art)+toolbar+message+body,status
    if not summary:return page("Hall of Honours","Your legend begins with an oath.",'<section class="parchment knight-panel"><a href="/hall/knight">Create your knight</a></section>')
    if path in (PATH,TITLES,EARNED,TROPHIES):
        titles,trophies,equipped=d["titles"],d["trophies"],d["equipped"]
        earned=sum(v["earned"] for v in titles.values())
        won=sum(v["earned"] for v in trophies.values())
        if path==PATH:
            current=titles.get(equipped)
            standard=f'{banner(equipped,current["name"])}<h3>{esc(current["name"])}</h3><p>Currently equipped</p>' if current else '<p>No title banner equipped. Earn a title to fly its colours in the lists.</p>'
            body=f'<section class="knight-metrics"><div><small>Titles earned</small><strong>{earned}/{len(titles)}</strong></div><div><small>Trophies</small><strong>{won}/{len(trophies)}</strong></div><div><small>Lifetime renown</small><strong>{d["daily"]["renown"]}</strong></div></section><div class="knight-grid"><section class="parchment knight-panel equipped-standard"><h2>Your royal standard</h2>{standard}<a href="{TITLES}">Open banner gallery ›</a></section><section class="parchment knight-panel"><h2>Chronicle of a career</h2><p>Earn titles and trophies through verified competitive play. Daily objectives grant cosmetic renown only.</p><p><a href="{TROPHIES}">Trophy cabinet ›</a></p><p><a href="{DAILY}">Daily objectives ›</a></p><p><a href="{MISSIONS}">House missions ›</a></p><p><a href="{LEADERS}">Lifetime rankings ›</a></p></section></div>'
            return page("Hall of Honours","Your deeds are written in the chronicles.",body)
        if path==TROPHIES:
            cards="".join(f'<article class="parchment knight-panel"><p class="eyebrow">{"EARNED" if v["earned"] else "LOCKED"}</p><h2>{esc(v["name"])}</h2><p>{esc(v["description"])}</p>{progress(v)}{award_date(v)}</article>' for v in trophies.values())
            return page("Trophy cabinet",f"{won}/{len(trophies)} tournament trophies earned. Honorary, not equippable.",'<div class="gear-grid">'+cards+'</div>')
        cards=[]
        for key,v in titles.items():
            if path==EARNED and not v["earned"]:continue
            chosen=key==equipped
            cards.append(f'<article class="parchment honour-card{" locked" if not v["earned"] else ""}"><div class="honour-art">{banner(key,v["name"])}</div><p class="eyebrow">{"EQUIPPED" if chosen else "EARNED" if v["earned"] else "LOCKED"}</p><h3>{esc(v["name"])}</h3><p>{esc(v["description"])}</p>{progress(v)}{award_date(v)}'+form(seal,"equip",{"title":"none" if chosen else key},"Remove banner" if chosen else "Equip banner",not v["earned"] or d["busy"])+'</article>')
        filters=f'<p><a href="{TITLES}">All {len(titles)} standards</a> · <a href="{EARNED}">Earned ({earned})</a></p>'
        if d["busy"]:filters+='<p class="decree">Resolve your current challenge before changing banners.</p>'
        return page("Royal Standard Gallery",f"{earned}/{len(titles)} titles earned. Locked artwork is a preview only.",filters+'<div class="honour-grid">'+("".join(cards) or "<p>No earned standards yet.</p>")+'</div>')
    if path==DAILY:
        cards="".join(f'<article class="parchment knight-panel"><p class="eyebrow">{"CLAIMED" if v["claimed"] else "READY" if v["earned"] else "INCOMPLETE"}</p><h2>{esc(v["name"])}</h2><p>+{v["renown"]} cosmetic renown</p>'+form(seal,"claim",{"goal":key,"day":d["date"]},"Claimed" if v["claimed"] else "Claim renown",v["claimed"] or not v["earned"])+'</article>' for key,v in d["goals"].items())
        return page("Daily objectives",f'UTC day {d["date"]} · Lifetime renown {d["renown"]}', '<p>Objectives reset at midnight UTC. Each earned objective may be claimed once per day across both entrances. No gold or combat bonuses.</p><div class="gear-grid">'+cards+'</div>',"arena-"+d["arena_key"])
    if path==LEADERS or LEADER.fullmatch(path):
        key=category(path)
        if key not in CATEGORIES:return page("Ranking unavailable","Choose a ranking category.","",status=404)
        links="".join(f'<a class="iron-link" href="{LEADERS}/{k}"{current_attr(k==key)}>{esc(label)}</a>' for k,label in CATEGORIES.items())
        rows=[(i+1,v["name"],v["detail"]) for i,v in enumerate(d)]
        return page(CATEGORIES[key],"Lifetime top ten · verified competitive and tournament records only.",'<div class="rank-menu">'+links+'</div><section class="parchment knight-panel">'+table(("Rank","Name","Record"),rows)+'</section>')
    if path==MISSIONS:
        mission=d["missions"]
        if not mission:return page("House missions","Swear allegiance to join cooperative objectives.",'<section class="parchment knight-panel"><a href="/hall/houses">Noble Houses ›</a></section>',"tournament")
        labels={"rival_bouts":"Complete one qualifying rival bout","team_turnout":"Three distinct House riders compete","rival_victories":"Win two qualifying rival bouts"}
        cards="".join(f'<article class="parchment knight-panel"><h2>{esc(label)}</h2><p>{"Complete" if mission[k]["complete"] else "In progress"}</p>{progress({"name":label,"progress":mission[k]["progress"],"required":mission[k]["goal"]})}</article>' for k,label in labels.items())
        return page("House missions",f'UTC day {mission["date"]} · Honorary cooperative objectives.', '<p>Verified tournament bouts against riders outside your House. No claimable gold, renown or combat bonuses.</p><div class="gear-grid">'+cards+'</div>',"tournament")
    if path==ARENAS_PATH:
        cards="".join(f'<article class="parchment knight-panel arena-honour">{image("arena-"+key,ARENAS[key].name)}<h2>{esc(ARENAS[key].name)}</h2>'+table(("Knight","Wins"),[(d["names"].get(v["id"],"Former rider"),v["wins"]) for v in d["arenas"].get(key,[])])+'</article>' for key in ARENAS)
        return page("Arena champions","Three verified tournament victories at an arena to qualify. Current season.",'<div class="gear-grid">'+cards+'</div>',"hero")
    if path==CHRONICLE:
        def resolve(body):
            return re.sub(r"<@(\d+)>",lambda m:d["names"].get(int(m[1]),"Former rider"),body)
        cards="".join(f'<article class="parchment knight-panel chronicle-story"><p class="eyebrow">{esc(v["day"])}</p><h2>{esc(v["title"])}</h2><p>{esc(resolve(v["body"]))}</p></article>' for v in d["chronicle"])
        return page("The Grand Lists Chronicle","Dispatches from verified tournament history.",'<section class="chronicle-masthead"><h2>THE ROYAL HERALD</h2><p>News of the lists · Crowns · Upsets · Deeds</p></section>'+ (cards or '<section class="parchment knight-panel">No dispatches yet.</section>'),"tournament")
    return page("Record unavailable","Return to the Hall of Honours.","",status=404)

def execute(store,actor,path,v):
    if path==PATH+"/equip":
        store.equip_title(actor,None if v["title"]=="none" else v["title"])
        return TITLES
    store.claim_goal(actor,v["goal"],expected_day=v["day"])
    return DAILY
