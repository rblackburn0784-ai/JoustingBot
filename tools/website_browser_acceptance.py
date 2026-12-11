"""Run against hydrated original artwork in disposable browser CI."""
from pathlib import Path
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright
from web_preview.site import Preview,NAV,Response,layout,ROOT
from web_preview.knight_quarters import render,statusbar,DEFAULT
from services.tactics import TacticPlan
from services.economy_rules import STARTER
from web_preview.server import make_server
from web_preview import royal_stables as stable
from web_preview import royal_armoury as armoury
from web_preview import training_yard as yard
from web_preview import tournament_hall as tourney
from web_preview import hall_of_honours as honour
from web_preview import royal_council as council
from uuid import uuid4
from types import SimpleNamespace
from web_preview import realm

def check_images(page,label,path):
    # Poll locator evaluation from Python, not wait_for_function's string eval.
    # Keep production CSP unchanged and require every image to decode.
    page.locator("img").evaluate_all("(images) => images.forEach(i => i.loading = 'eager')")
    deadline=monotonic()+45
    while True:
        images=page.locator("img").evaluate_all("(imgs) => imgs.map(i=>({src:i.src,complete:i.complete,width:i.naturalWidth}))")
        if all(i["complete"] and i["width"]>0 for i in images):return
        if monotonic()>=deadline:raise AssertionError((label,path,images))
        page.wait_for_timeout(100)

def main():
    output=Path("website-acceptance");output.mkdir(exist_ok=True)
    preview=Preview(strict=True)
    # Synthetic visual fixtures only; never add these routes in production.
    profile={"name":"Sir Acceptance","gold":125,"xp":27,"stats":DEFAULT,
        "equipment":STARTER,"horse_id":None,"horses":[],"injuries":[],"tactics":TacticPlan().as_dict()}
    career={"record":{"jousts":5,"wins":3,"losses":2},"prestige":11,"reputation":5,"tier":"Lancer",
        "respec_ready":True,"respec_at":"2026-12-10T00:00:00+00:00","busy":False,"tournament":False}
    seal="a"*43
    for path,p,c in (("/visual/create",None,None),("/visual/knight",profile,career)):
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Knight acceptance",
            statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":0} if p else None,seal)+render(p,c,seal),private=True))
    preview.routes["/static/knight.js"]=Response(200,"text/javascript; charset=utf-8",(ROOT/"knight.js").read_bytes())
    horse={"id":1,"name":"Storm","breed":"Destrier","details":{"stats":stable.DEFAULT,"gear":{k:STARTER[k] for k in ("saddle","bridle","barding","shoes")},"visual_coat":"black"},
        "bond":{"score":42,"rank":"Trusted Partner","matches":12,"obedience_bonus":1,"can_groom":True}}
    stable_profile={**profile,"horses":[horse],"horse_id":1}
    for path,real in (("/visual/stable",stable.PATH),("/visual/mount",stable.detail_path(1)),("/visual/new-mount",stable.NEW)):
        body,status=stable.render(stable_profile,{"busy":False,"records":{}},seal,real)
        assert status==200
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Stable acceptance",
            statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":0},seal)+body,private=True))
    preview.routes["/static/stable.js"]=Response(200,"text/javascript; charset=utf-8",(ROOT/"stable.js").read_bytes())
    gear_profile={**stable_profile,"unlocks":["helm_watchful"]}
    for path,real in (("/visual/armoury",armoury.PATH),("/visual/merchant",armoury.SHOP),("/visual/lances",armoury.PATH+"/slot/lance"),("/visual/tack",armoury.hpath(1,"barding")),("/visual/purchase",armoury.PATH+"/purchase/bridle_training"),("/visual/presets",armoury.PRESET)):
        body,status=armoury.render(gear_profile,{"busy":False,"progress":{"jousts":8}}, {},seal,real)
        assert status==200
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Armoury acceptance",
            statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":0},seal)+body,private=True))
    yard_profile={**gear_profile,"drills":{"mastery":3,"completed":0,"available":list(yard.DRILLS)},"support_ready":False,
        "injuries":[{"id":1,"key":"jarred_wrist","recovers_at":"2026-12-12T00:00:00+00:00","details":{"severity":"moderate"}}]}
    yard_state={"busy":False,"cooldowns":{},"xp_today":3,"opponents":[{"account":2,"name":"Sir Rival"}],"challenges":[],"history":[]}
    for path,real in (("/visual/yard",yard.PATH),("/visual/challenges",yard.CHALLENGES),("/visual/drills",yard.DRILL),("/visual/infirmary",yard.CARE)):
        body,status=yard.render(yard_profile,yard_state,seal,real)
        assert status==200
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Yard acceptance",
            statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":1},seal)+body,private=True))
    eid=str(uuid4())
    p=lambda a,b,done:{"id":str(uuid4()),"a":a,"b":b,"status":"complete" if done else "pending","arena_key":"royal_lists","winner":a if done else None,"record_id":str(uuid4()) if done else None,"tiebreak":None,"score":(5,3) if done else None}
    event={"id":eid,"name":"Royal Acceptance Cup","size":4,"format":"single_elimination","seeding":"ranked","status":"running",
        "entrants":[1,2,3,4],"checked_in":[1,2,3,4],"require_checkin":True,"qualified_entrants":None,
        "champion":None,"rounds":[[p(1,2,True),p(3,4,False)],[p(1,None,False)]]}
    td={"admin":True,"kid":1,"event":event,"names":{1:"Sir Acceptance",2:"Lady Ash",3:"Sir Oak",4:"Lady Vale"},
        "houses":[{"id":1,"name":"House Lion","captain":1,"members":[{"id":1,"name":"Sir Acceptance"},{"id":2,"name":"Lady Ash"}]}],
        "season":{"name":"The King's Circuit","start":"2026-11-18","end":"2026-12-30"},
        "standings":[{"name":"Sir Acceptance","played":1,"wins":1,"points":7}],
        "house_standings":[{"name":"House Lion","wins":1,"points":4}],
        "champions":[{"date":"2026-12-10","season":1,"name":"Royal Acceptance Cup","champion":1,"size":4,"format":"single_elimination","event_id":eid}]}
    for path,real in (("/visual/tournament",tourney.PATH),("/visual/houses",tourney.HOUSES),("/visual/house-roster",tourney.HOUSES+"/1"),("/visual/circuit",tourney.CIRCUIT),("/visual/champions",tourney.CHAMPIONS),("/visual/create-event",tourney.PATH)):
        body,status=tourney.render({**td,"event":None} if path.endswith("create-event") else td,seal,real)
        assert status==200
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Circuit acceptance",statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":0},seal)+body,private=True))
    titles={k:{"name":v[0],"description":v[1],"progress":v[3] if k=="first_lance" else 0,"required":v[3],"earned":k=="first_lance","awarded_at":"2026-12-10T00:00:00+00:00" if k=="first_lance" else None} for k,v in honour.TITLE_RULES.items()}
    trophies={k:{"name":v[0],"description":v[1],"progress":0,"required":v[3],"earned":False} for k,v in honour.TOURNAMENT_ACHIEVEMENTS.items()}
    daily={"date":"2026-12-11","renown":3,"arena_key":"royal_lists","goals":{k:{"name":k.title(),"earned":k=="training","claimed":False,"renown":v} for k,v in honour.GOAL_RENOWN.items()}}
    hd={"titles":titles,"trophies":trophies,"equipped":"first_lance","daily":daily,"busy":False}
    extra={"names":td["names"],"arenas":{"royal_lists":[{"id":1,"wins":3}]},"chronicle":[{"day":"2026-12-10","title":"A royal crown","body":"<@1> claims the crown."}],"missions":{"date":"2026-12-11",**{k:{"progress":0,"goal":1,"complete":False} for k in ("rival_bouts","team_turnout","rival_victories")}}}
    for path,real,data in (("/visual/honours",honour.PATH,hd),("/visual/standards",honour.TITLES,hd),("/visual/trophies",honour.TROPHIES,hd),("/visual/daily",honour.DAILY,daily),("/visual/missions",honour.MISSIONS,extra),("/visual/rankings",honour.LEADERS,[{"name":"Sir Acceptance","detail":"5"}]),("/visual/arena-champions",honour.ARENAS_PATH,extra),("/visual/chronicle",honour.CHRONICLE,extra)):
        body,status=honour.render({"name":profile["name"]},data,seal,real)
        assert status==200
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Honours acceptance",statusbar({"name":profile["name"],"gold":125,"xp":27,"injuries":0},seal)+body,private=True))
    player={"id":1,"player_id":"acceptance_rider","discord_id":None,"role":"player","status":"active","knight":"Sir Acceptance","gold":125,"xp":27}
    council_data={"overview":{"accounts":4,"knights":3,"matches":12,"suspended":1,"pending_resets":1},"metrics":{"sessions":2,"recent_matches":4,"gold":125,"xp":27,"modes":{"training":5,"competitive":7},"blocked":[]}}
    for path,real,data in (("/visual/council",council.PATH,council_data),("/visual/players",council.PLAYERS,[player]),("/visual/player",council.PLAYERS+"/1",player),("/visual/invites",council.INVITES,[{"ref":str(uuid4()),"recipient":"Acceptance tester","expires":"2026-12-18","state":"open"}]),("/visual/recovery",council.RESETS,[{"id":1,"player_id":"acceptance_rider","requested":"2026-12-11"}]),("/visual/audit",council.AUDIT,[{"at":"2026-12-11","actor":1,"action":"invite_issued","subject":None}]),("/visual/diagnostics",council.DIAG,{"schema":6,"art_present":126,"art_expected":126,"art_invalid":0})):
        body=council.render(data,seal,real)
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Council acceptance",body,private=True))
    for role in ("player","admin"):
        path="/visual/hall-"+role
        status={"name":"Sir Acceptance","gold":125,"xp":27,"injuries":0}
        body=statusbar(status,seal,path="/hall")+realm.hall(SimpleNamespace(role=role,player_id="acceptance"),status)
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Great Hall",body,private=True))
    server=make_server(0,preview,host="127.0.0.1")
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for label,width,height in (("desktop",1440,1000),("mobile",390,844)):
                page=browser.new_page(viewport={"width":width,"height":height},reduced_motion="reduce")
                for path,_ in NAV:
                    errors=[]
                    def on_failure(response):
                        if response.status>=400 and response.request.resource_type in ("image","stylesheet"):
                            errors.append(response.status)
                    page.on("response",on_failure)
                    assert page.goto(base+path).status==200
                    check_images(page,label,path)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(label,path,"horizontal overflow")
                    assert not errors
                    page.remove_listener("response",on_failure)
                    if path in ("/","/stable","/arenas"):
                        page.screenshot(path=str(output/(label+"-"+(path.strip("/") or "home")+".png")),full_page=True)
                assert page.goto(base+"/login").status==503
                assert page.locator("form").count()==0
                # Locked preview CSP intentionally disables script execution.
                # Inspect the responsive HTML; real actions tested in PG suite.
                for path in ("/visual/create","/visual/knight"):
                    assert page.goto(base+path).status==200
                    check_images(page,label,path)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(label,path)
                    assert page.locator("[data-allocation]").count()==1
                    page.screenshot(path=str(output/(label+"-"+path.rsplit("/",1)[1]+".png")),full_page=True)
                for path in ("/visual/stable","/visual/mount","/visual/new-mount","/visual/armoury","/visual/merchant","/visual/lances","/visual/tack","/visual/purchase","/visual/presets","/visual/yard","/visual/challenges","/visual/drills","/visual/infirmary","/visual/tournament","/visual/houses","/visual/house-roster","/visual/circuit","/visual/champions","/visual/create-event","/visual/honours","/visual/standards","/visual/trophies","/visual/daily","/visual/missions","/visual/rankings","/visual/arena-champions","/visual/chronicle","/visual/council","/visual/players","/visual/player","/visual/invites","/visual/recovery","/visual/audit","/visual/diagnostics","/visual/hall-player","/visual/hall-admin"):
                    assert page.goto(base+path).status==200
                    check_images(page,label,path)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(label,path)
                    page.screenshot(path=str(output/(label+"-"+path.rsplit("/",1)[1]+".png")),full_page=True)
                page.close()
            browser.close()
        print("Desktop and mobile website browser acceptance passed")
    finally:
        server.shutdown();server.server_close();thread.join()
if __name__=="__main__":main()
