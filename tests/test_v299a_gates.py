import os,unittest,uuid,tempfile,threading
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode
from PIL import Image
from web_preview.site import Preview,ART
from web_preview.royal_gates import Gates,Throttle,SESSION,CSRF,GENERIC_RECOVERY
from web_preview.gates_server import make_server
from services.web_identity import WebIdentity
from services.identity import IdentityError
from services.account_security import new_token
from db.migrate import migrate
import psycopg
from psycopg import sql

ORIGIN="https://lists.example.test"
PW="acceptance passphrase 123"

class ThrottleTests(unittest.TestCase):
    def test_limits_and_expiry(self):
        now=[0];t=Throttle(lambda:now[0])
        for _ in range(8):self.assertTrue(t.allow("login:one"))
        self.assertFalse(t.allow("login:one"))
        now[0]=301
        self.assertTrue(t.allow("login:one"))

@unittest.skipUnless(os.environ.get("JOUST_TEST_DATABASE_URL"),"isolated PostgreSQL required")
class GatesTests(unittest.TestCase):
    def setUp(self):
        self.dsn=os.environ["JOUST_TEST_DATABASE_URL"]
        self.schema="test_"+uuid.uuid4().hex
        migrate(self.dsn,schema=self.schema)
        self.addCleanup(self.drop)
        self.store=WebIdentity(self.dsn,schema=self.schema)
        self.admin=self.store.bootstrap_admin(101)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        for rel in set(ART.values()):
            p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);Image.new("RGB",(160,90)).save(p)
        self.app=Gates(Preview(root,strict=True),self.store,ORIGIN,enabled=True)
        self.server=make_server(0,self.app,host="127.0.0.1")
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
        self.jar={}

    def drop(self):
        with psycopg.connect(self.dsn) as conn:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(self.schema)))
    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,method,path,data=None,origin=ORIGIN):
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        headers={"Host":"lists.example.test","Cookie":"; ".join(f"{k}={v}" for k,v in self.jar.items())}
        if data is not None:
            headers.update({"Origin":origin,"Content-Type":"application/x-www-form-urlencoded"})
        try:
            conn.request(method,path,body=urlencode(data) if data is not None else None,headers=headers)
            r=conn.getresponse();body=r.read();headers=r.getheaders()
            for k,v in headers:
                if k.lower()=="set-cookie":
                    self.assertIn("Secure",v);self.assertIn("HttpOnly",v);self.assertIn("SameSite=Strict",v)
                    name,value=v.split(";",1)[0].split("=",1)
                    if value:self.jar[name]=value
                    else:self.jar.pop(name,None)
            return r.status,dict(headers),body
        finally:conn.close()
    def post(self,path,**data):
        return self.request("POST",path,{"seal":self.jar.get(CSRF,""),**data})
    def test_full_invitation_login_recovery(self):
        self.assertEqual(self.request("GET","/hall")[0],303)
        self.assertEqual(self.request("GET","/register")[0],200)
        invite=self.store.issue_invite(self.admin,"Website QA")
        values={"token":invite,"player_id":"new_rider","password":PW,"confirm":PW}
        self.assertEqual(self.request("POST","/register",{"seal":self.jar[CSRF],**values},origin="https://evil.test")[0],403)
        self.assertEqual(self.request("POST","/register",{"seal":new_token(),**values})[0],403)
        self.assertEqual(self.post("/register",**values)[0],200)
        self.assertEqual(self.post("/register",**{**values,"player_id":"second"})[0],400)
        self.assertEqual(self.post("/login",player_id="new_rider",password="wrong passphrase 123")[0],400)
        self.assertEqual(self.post("/login",player_id="new_rider",password=PW)[0],303)
        old=self.jar[SESSION]
        self.assertIn(b"new_rider",self.request("GET","/hall")[2])
        self.assertIn(b"Not linked",self.request("GET","/account")[2])
        self.assertEqual(self.request("GET","/hall/knight")[0],200)
        self.assertEqual(self.request("POST","/hall/knight",{"seal":self.jar[CSRF]})[0],405)
        self.assertEqual(self.post("/logout")[0],303)
        self.assertIsNone(self.store.session_account(old))
        self.assertEqual(self.request("GET","/account")[0],303)
        self.request("GET","/recover")
        a=self.post("/recover",player_id="new_rider")
        b=self.post("/recover",player_id="no_such_rider")
        self.assertEqual((a[0],b[0]),(200,200))
        self.assertIn(GENERIC_RECOVERY.encode(),a[2]);self.assertIn(GENERIC_RECOVERY.encode(),b[2])
        self.assertEqual(len(self.store.reset_queue(self.admin)),1)
        rid=self.store.reset_queue(self.admin)[0]["id"]
        reset=self.store.decide_reset(self.admin,rid,True,identity_verified=True)
        previous=self.store.login("new_rider",PW)
        new="replacement passphrase 123"
        self.assertEqual(self.post("/reset",token=reset,password=new,confirm=new)[0],200)
        self.assertIsNone(self.store.session_account(previous))
        self.assertEqual(self.post("/reset",token=reset,password=new,confirm=new)[0],400)
        self.assertEqual(self.post("/login",player_id="new_rider",password=new)[0],303)
        account=self.store.session_account(self.jar[SESSION])
        self.store.set_suspended(self.admin,account.id,True)
        self.assertEqual(self.request("GET","/hall")[0],303)

    def test_locked_and_bad_paths(self):
        self.app.enabled=False
        self.assertEqual(self.request("GET","/login")[0],503)
        self.assertEqual(self.request("GET","/hall")[0],503)
        self.assertEqual(self.request("POST","/register",{})[0],405)
        self.assertEqual(self.request("GET","/register?token=secret")[0],404)
        self.assertEqual(self.request("GET","/.env")[0],404)
        self.assertEqual(self.request("GET","/healthz")[0],200)

    def test_discord_rider_retains_knight_and_admin(self):
        actor=self.admin
        knight=self.store.create_knight(actor,"Royal Rider",dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3))
        token=self.store.issue_link(actor)
        self.request("GET","/link-web")
        values={"token":token,"player_id":"royal_rider","password":PW,"confirm":PW}
        self.assertEqual(self.post("/link-web",**values)[0],200)
        self.assertEqual(self.post("/link-web",**{**values,"player_id":"other_rider"})[0],400)
        self.assertEqual(self.post("/login",player_id="royal_rider",password=PW)[0],303)
        session=self.store.session_account(self.jar[SESSION])
        self.assertEqual(session.id,actor);self.assertEqual(session.role,"admin")
        self.assertEqual(self.store.knight_id(session.id),knight)
        self.assertIn(b"Royal Rider",self.request("GET","/account")[2])
        self.assertEqual(self.request("GET","/link-web")[0],303)
        self.assertEqual(self.request("GET","/link-discord")[0],303)

    def test_web_rider_optional_discord_and_conflicts(self):
        account=self.store.redeem_invite(self.store.issue_invite(self.admin,"Web rider"),"web_rider",PW)
        knight=self.store.create_knight(account.id,"Web Knight",dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3))
        self.assertEqual(self.request("GET","/link-discord")[0],303)
        self.request("GET","/login")
        self.assertEqual(self.post("/link-discord",password=PW)[0],303)
        self.assertEqual(self.post("/login",player_id="web_rider",password=PW)[0],303)
        self.assertEqual(self.post("/link-discord",password="incorrect passphrase 123")[0],400)
        import re
        def issue():
            status,_,body=self.post("/link-discord",password=PW)
            self.assertEqual(status,200)
            return re.search(rb"<code>([A-Za-z0-9_-]{43})</code>",body).group(1).decode()
        old=issue();token=issue()
        with self.assertRaises(IdentityError):self.store.attach_discord(old,102)
        with self.assertRaises(IdentityError):self.store.attach_discord(token,101)
        # Failed conflicting link must not consume the valid seal.
        linked=self.store.attach_discord(token,102)
        self.assertEqual(linked.id,account.id)
        self.assertEqual(self.store.resolve_discord(102).id,account.id)
        self.assertEqual(self.store.knight_id(account.id),knight)
        with self.assertRaises(IdentityError):self.store.attach_discord(token,103)
        self.assertIn(b"Discord: Linked",self.request("GET","/account")[2])

    def test_link_expiration_and_suspension(self):
        account=self.store.redeem_invite(self.store.issue_invite(self.admin,"Another rider"),"another",PW)
        token=self.store.login("another",PW)
        seal=self.store.issue_discord_seal(token,PW)
        with self.store.transaction() as conn:
            conn.execute("UPDATE link_tokens SET created_at=now()-interval '20 minutes', expires_at=now()-interval '10 minutes' WHERE account_id=%s",(account.id,))
        with self.assertRaises(IdentityError):self.store.attach_discord(seal,102)
        self.store.set_suspended(self.admin,account.id,True)
        with self.assertRaises(IdentityError):self.store.issue_discord_seal(token,PW)

    def test_knight_web_and_discord_share_one_record(self):
        from services.character_rules import STATS
        from services.tactics import TacticPlan
        account=self.store.redeem_invite(self.store.issue_invite(self.admin,"Knight fixture"),"knight_fixture",PW)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="knight_fixture",password=PW)[0],303)
        self.assertIn(b"Swear your oath",self.request("GET","/hall/knight")[2])
        stats=dict(zip(STATS,(4,4,3,3,3,3)))
        create="/hall/knight/create"
        self.assertEqual(self.post(create,name="Sir Test",**{**stats,"strength":8})[0],400)
        self.assertIsNone(self.store.knight_id(account.id))
        self.assertEqual(self.post(create,name="Sir Test",**stats)[0],303)
        kid=self.store.knight_id(account.id)
        self.assertEqual(self.post(create,name="Second knight",**stats)[0],400)
        self.assertEqual(self.store.knight_id(account.id),kid)
        body=self.request("GET","/hall/knight")[2]
        for label in (b"Sir Test",b"Chronicle of deeds",b"Arms &amp; mount",b"Infirmary record",b"Battle doctrine"):
            self.assertIn(label,body)
        seal=self.store.issue_discord_seal(self.jar[SESSION],PW)
        self.store.attach_discord(seal,102)
        actor=self.store.resolve_discord(102).id
        self.assertEqual(actor,account.id)
        self.assertEqual(self.store.profile(actor)["id"],kid)
        changed={**stats,"strength":3,"agility":4}
        self.assertEqual(self.post("/hall/knight/respec",**changed)[0],303)
        self.assertEqual(self.store.profile(actor)["stats"],changed)
        self.assertEqual(self.post("/hall/knight/respec",**stats)[0],400)
        plan=TacticPlan(style="cautious",shield_guard="low")
        self.assertEqual(self.post("/hall/knight/tactics",**plan.as_dict())[0],303)
        self.assertEqual(self.store.profile(actor)["tactics"],plan.as_dict())
        self.store.set_tactics(actor,TacticPlan(style="aggressive"))
        self.assertIn(b'value="aggressive" selected',self.request("GET","/hall/knight")[2])
        self.assertIn(b"Sir Test",self.request("GET","/hall/stable")[2])

    def test_knight_mutation_session_recheck_and_forgery(self):
        from services.character_rules import STATS
        stats=dict(zip(STATS,(4,4,3,3,3,3)))
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,"Knight security"),"knight_security",PW)
        self.request("GET","/login")
        self.assertEqual(self.post("/hall/knight/create",name="Anonymous",**stats)[0],303)
        self.assertEqual(self.post("/login",player_id="knight_security",password=PW)[0],303)
        payload={"seal":self.jar[CSRF],"name":"Forged",**stats}
        self.assertEqual(self.request("POST","/hall/knight/create",payload,origin="https://other.test")[0],403)
        self.assertEqual(self.post("/hall/knight/create",name="Forged",actor_id=self.admin,**stats)[0],400)
        self.assertIsNone(self.store.knight_id(acct.id))
        token=self.jar[SESSION]
        with self.store.web_actor(token) as actor:
            self.store.logout(token)
            with self.assertRaises(IdentityError):self.store.create_knight(actor,"Revoked",stats)
        self.assertIsNone(self.store.knight_id(acct.id))
        self.assertEqual(self.post("/hall/knight/create",name="Revoked",**stats)[0],303)

    def test_royal_stables_shared_mounts(self):
        from services.character_rules import STATS,HORSE_STATS
        from services.shared_gameplay import GameplayError
        from uuid import uuid4
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,"Stable fixture"),"stable_fixture",PW)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="stable_fixture",password=PW)[0],303)
        self.assertIn(b"Swear your knightly oath",self.request("GET","/hall/stable")[2])
        self.store.create_knight(acct.id,"Stable Rider",dict(zip(STATS,(4,4,3,3,3,3))))
        stats=dict(zip(HORSE_STATS,(5,5,5,5,4)))
        self.assertIn(b"Register mount",self.request("GET","/hall/stable/new")[2])
        values={"name":"Storm","breed":"Destrier","coat":"white","request":str(uuid4()),**stats}
        self.assertEqual(self.post("/hall/stable/create",**{**values,"speed":10})[0],400)
        self.assertEqual(self.post("/hall/stable/create",**values)[0],303)
        self.assertEqual(self.post("/hall/stable/create",**values)[0],303)
        profile=self.store.profile(acct.id)
        self.assertEqual(len(profile["horses"]),1)
        hid=profile["horses"][0]["id"]
        self.assertEqual(profile["horses"][0]["details"]["visual_coat"],"white")
        path="/hall/stable/horse/"+str(hid)
        body=self.request("GET",path)[2]
        for label in (b"Storm",b"Mount attributes",b"Coat gallery",b"Mount's chronicle"):
            self.assertIn(label,body)
        self.assertEqual(self.post("/hall/stable/bind",horse=hid)[0],303)
        self.assertEqual(self.post("/hall/stable/coat",horse=hid,coat="grey")[0],303)
        self.assertEqual(self.post("/hall/stable/groom",horse=hid)[0],303)
        self.assertEqual(self.post("/hall/stable/groom",horse=hid)[0],400)
        profile=self.store.profile(acct.id)
        self.assertEqual(profile["horse_id"],hid)
        self.assertEqual(profile["horses"][0]["details"]["stats"],stats)
        self.assertEqual(profile["horses"][0]["details"]["visual_coat"],"grey")
        self.assertEqual(profile["horses"][0]["bond"]["score"],3)
        seal=self.store.issue_discord_seal(self.jar[SESSION],PW)
        self.store.attach_discord(seal,102)
        actor=self.store.resolve_discord(102).id
        self.assertEqual(actor,acct.id)
        with self.assertRaises(GameplayError):self.store.groom(actor,hid)
        second=self.store.create_horse(actor,"Silver","Palfrey",stats)
        self.store.bind_horse(actor,second)
        self.assertIn(b"Active: Silver",self.request("GET","/hall/stable")[2])

    def test_stable_ownership_and_session_bound_actions(self):
        from services.character_rules import STATS,HORSE_STATS
        from uuid import uuid4
        self.store.create_knight(self.admin,"Admin Rider",dict(zip(STATS,(4,4,3,3,3,3))))
        other=self.store.create_horse(self.admin,"Private Mount","Courser",dict(zip(HORSE_STATS,(5,5,5,5,4))))
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,"Ownership fixture"),"stable_guard",PW)
        self.store.create_knight(acct.id,"Guard Rider",dict(zip(STATS,(4,4,3,3,3,3))))
        self.request("GET","/login")
        self.assertEqual(self.request("GET","/hall/stable/horse/"+str(other))[0],303)
        self.assertEqual(self.post("/login",player_id="stable_guard",password=PW)[0],303)
        status,_,body=self.request("GET","/hall/stable/horse/"+str(other))
        self.assertEqual(status,404)
        self.assertNotIn(b"Private Mount",body)
        self.assertEqual(self.request("GET","/hall/stable/horse/9999999999999999999")[0],404)
        for action in ("bind","groom","coat"):
            payload={"horse":other}
            if action=="coat":payload["coat"]="black"
            self.assertEqual(self.post("/hall/stable/"+action,**payload)[0],400)
        self.assertEqual(self.request("POST","/hall/stable/groom",{"seal":self.jar[CSRF],"horse":other},origin="https://evil.test")[0],403)
        self.assertEqual(self.post("/hall/stable/bind",horse=other,actor_id=self.admin)[0],400)
        self.assertEqual(self.store.profile(self.admin)["horses"][0]["bond"]["score"],0)
        self.assertIsNone(self.store.profile(acct.id)["horse_id"])
        token=self.jar[SESSION]
        self.store.logout(token)
        self.assertEqual(self.post("/hall/stable/create",name="Revoked",breed="Courser",coat="default",request=str(uuid4()),**dict(zip(HORSE_STATS,(5,5,5,5,4))))[0],303)

    def test_armoury_equipment_and_presets(self):
        from services.character_rules import STATS,HORSE_STATS
        from services.shared_gameplay import GameplayError
        from services.tactics import TacticPlan
        ks=dict(zip(STATS,(4,4,3,3,3,3)));hs=dict(zip(HORSE_STATS,(5,5,5,5,4)))
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,"Armoury fixture"),"armoury_fixture",PW)
        self.store.create_knight(acct.id,"Armoury Rider",ks)
        hid=self.store.create_horse(acct.id,"Storm","Courser",hs)
        self.store.bind_horse(acct.id,hid)
        self.store.create_knight(self.admin,"Other Rider",ks)
        other=self.store.create_horse(self.admin,"Private Mount","Courser",hs)
        self.request("GET","/login")
        self.assertEqual(self.request("GET","/hall/armoury/shop")[0],303)
        self.assertEqual(self.post("/login",player_id="armoury_fixture",password=PW)[0],303)
        self.assertIn(b"Heavy War Lance",self.request("GET","/hall/armoury/slot/lance")[2])
        self.assertIn(b"Alignment",self.request("GET","/hall/armoury/slot/lance")[2])
        self.assertEqual(self.request("GET","/hall/armoury/horse/"+str(other))[0],404)
        self.assertEqual(self.post("/hall/armoury/equip",slot="lance",item="lance_heavy",horse="none")[0],303)
        self.assertEqual(self.post("/hall/armoury/equip",slot="barding",item="barding_leather",horse=hid)[0],303)
        self.assertEqual(self.post("/hall/armoury/preset",name="balanced",action="save",confirm="yes")[0],303)
        self.store.equip(acct.id,"lance","lance_ash")
        self.store.set_tactics(acct.id,TacticPlan(style="aggressive"))
        self.assertEqual(self.post("/hall/armoury/preset",name="balanced",action="apply",confirm="yes")[0],303)
        p=self.store.profile(acct.id)
        self.assertEqual(p["equipment"]["lance"],"lance_heavy")
        self.assertEqual(p["horses"][0]["details"]["gear"]["barding"],"barding_leather")
        self.assertEqual(p["tactics"],TacticPlan().as_dict())
        self.assertEqual(self.post("/hall/armoury/equip",slot="barding",item="barding_steel",horse=other)[0],400)
        self.assertEqual(self.post("/hall/armoury/equip",slot="shield",item="lance_ash",horse="none")[0],400)
        self.assertEqual(self.post("/hall/armoury/equip",slot="helm",item="helm_watchful",horse="none")[0],400)
        second=self.store.create_horse(acct.id,"Second","Courser",hs)
        self.store.bind_horse(acct.id,second)
        self.assertEqual(self.post("/hall/armoury/preset",name="balanced",action="apply",confirm="yes")[0],400)
        self.assertEqual(self.store.profile(self.admin)["horses"][0]["details"]["gear"]["barding"],"barding_none")

    def test_armoury_purchase_earned_unlock_and_replay(self):
        from services.character_rules import STATS,HORSE_STATS
        from services.tactics import TacticPlan
        ks=dict(zip(STATS,(4,4,3,3,3,3)));hs=dict(zip(HORSE_STATS,(5,5,5,5,4)))
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,"Merchant fixture"),"merchant_fixture",PW)
        for actor,name in ((acct.id,"Merchant Rider"),(self.admin,"Opponent")):
            self.store.create_knight(actor,name,ks)
            self.store.bind_horse(actor,self.store.create_horse(actor,"Mount","Courser",hs))
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="merchant_fixture",password=PW)[0],303)
        self.assertEqual(self.post("/hall/armoury/buy",item="helm_watchful",confirm="yes")[0],400)
        for _ in range(6):
            cid=self.store.create_challenge(acct.id,self.admin,"royal_lists")
            self.store.lock_tactics(acct.id,cid,TacticPlan())
            self.store.lock_tactics(self.admin,cid,TacticPlan())
            self.store.accept(self.admin,cid)
            with self.store.transaction() as conn:
                conn.execute("UPDATE cooldowns SET available_at=now()-interval '1 second'")
        gold=self.store.profile(acct.id)["gold"]
        self.assertGreaterEqual(gold,70)
        self.assertIn(b"Ready to purchase",self.request("GET","/hall/armoury/purchase/helm_watchful")[2])
        self.assertEqual(self.post("/hall/armoury/buy",item="helm_watchful",confirm="no")[0],400)
        self.assertEqual(self.post("/hall/armoury/buy",item="helm_watchful",confirm="yes",price=0)[0],400)
        self.assertEqual(self.post("/hall/armoury/buy",item="helm_watchful",confirm="yes")[0],303)
        self.assertEqual(self.post("/hall/armoury/buy",item="helm_watchful",confirm="yes")[0],400)
        p=self.store.profile(acct.id)
        self.assertEqual(p["gold"],gold-70)
        self.assertIn("helm_watchful",p["unlocks"])
        self.assertEqual(p["equipment"]["helm"],"helm_plain")
        self.assertEqual(self.post("/hall/armoury/equip",slot="helm",item="helm_watchful",horse="none")[0],303)
        self.assertEqual(self.store.profile(acct.id)["equipment"]["helm"],"helm_watchful")
        self.assertEqual(self.request("POST","/hall/armoury/buy",{"seal":self.jar[CSRF],"item":"helm_watchful","confirm":"yes"},origin="https://evil.test")[0],403)
        self.store.logout(self.jar[SESSION])
        self.assertEqual(self.post("/hall/armoury/equip",slot="helm",item="helm_plain",horse="none")[0],303)
        self.assertEqual(self.store.profile(acct.id)["equipment"]["helm"],"helm_watchful")

    def yard_player(self,name,discord=None):
        from services.character_rules import STATS,HORSE_STATS
        acct=self.store.redeem_invite(self.store.issue_invite(self.admin,name),name,PW)
        self.store.create_knight(acct.id,name,dict(zip(STATS,(4,4,3,3,3,3))))
        self.store.bind_horse(acct.id,self.store.create_horse(acct.id,"Mount","Courser",dict(zip(HORSE_STATS,(5,5,5,5,4)))))
        if discord:self.store.attach_discord(self.store.issue_discord_seal(self.store.login(name,PW),PW),discord)
        return acct.id

    def test_yard_training_replay_and_drill(self):
        from services.tactics import TacticPlan
        from services.shared_gameplay import GameplayError
        from unittest.mock import patch
        actor=self.yard_player("yard_rider")
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="yard_rider",password=PW)[0],303)
        body=self.request("GET","/hall/training")[2]
        self.assertIn(b"The Black Knight",body)
        values={"npc":"osric","arena":"royal_lists","request":str(uuid.uuid4()),**TacticPlan().as_dict()}
        status,h,_=self.post("/hall/training/train",**values)
        self.assertEqual(status,303);match=h["Location"]
        self.assertIn(b"Pass 1",self.request("GET",match)[2])
        self.assertEqual(self.post("/hall/training/train",**values)[1]["Location"],match)
        self.assertEqual(self.post("/hall/training/train",**{**values,"request":str(uuid.uuid4())})[0],400)
        self.assertEqual(self.store.profile(actor)["gold"],0)
        self.assertEqual(self.store.profile(actor)["xp"],3)
        self.assertEqual(self.store.yard_state(actor)["xp_today"],3)
        self.assertIn(match.encode(),self.request("GET","/hall/training/history")[2])
        with patch("services.shared_care.secrets.randbelow",return_value=19):
            status,h,_=self.post("/hall/training/attempt",drill="accuracy")
        self.assertEqual(status,303)
        self.assertIn(b"Success",self.request("GET",h["Location"])[2])
        with self.assertRaises(GameplayError):self.store.run_drill(actor,"accuracy")
        self.assertEqual(self.store.profile(actor)["xp"],3)
        self.assertEqual(self.store.profile(actor)["drills"]["mastery"],1)
        with self.store.transaction() as conn:
            conn.execute("UPDATE cooldowns SET available_at=now()-interval '1 second'")
        self.assertEqual(self.post("/hall/training/train",**values)[1]["Location"],match)
        self.assertEqual(self.store.profile(actor)["xp"],3)

    def test_yard_cross_interface_challenge_and_private_tactics(self):
        from services.tactics import TacticPlan
        from services.royal_admin import RoyalStore
        web=self.yard_player("web_jouster")
        discord=self.yard_player("discord_jouster",102)
        stranger=self.yard_player("other_jouster")
        gateway=RoyalStore(self.dsn,schema=self.schema)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="web_jouster",password=PW)[0],303)
        self.assertIn(b"discord_jouster",self.request("GET","/hall/training/challenges")[2])
        values={"opponent":discord,"arena":"royal_lists","request":str(uuid.uuid4())}
        status,h,_=self.post("/hall/training/issue",**values)
        self.assertEqual(status,303);path=h["Location"];cid=path.rsplit("/",1)[1]
        self.assertEqual(self.post("/hall/training/issue",**values)[1]["Location"],path)
        self.assertEqual(self.post("/hall/training/accept",challenge=cid)[0],400)
        gateway.lock_tactics(discord,cid,TacticPlan(style="aggressive",manoeuvre="reckless_charge"))
        with self.store.web_actor(self.jar[SESSION]) as actor:
            self.assertIsNone(self.store.yard_challenge(actor,cid)["your_plan"])
            with self.assertRaises(IdentityError):self.store.profile(discord)
        self.assertEqual(self.post("/hall/training/lock",challenge=cid,**TacticPlan().as_dict())[0],303)
        journal=gateway.accept(discord,cid)
        match="/hall/training/match/"+journal["id"]
        self.assertEqual(self.request("GET",match)[0],200)
        self.assertEqual(gateway.accept(discord,cid),journal)
        self.assertEqual(len(self.store.yard_state(web)["history"]),1)
        self.assertGreaterEqual(self.store.profile(web)["gold"],12)
        self.jar={}
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="other_jouster",password=PW)[0],303)
        self.assertEqual(self.request("GET",path)[0],404)
        self.assertEqual(self.request("GET",match)[0],404)
        self.assertEqual(self.post("/hall/training/accept",challenge=cid)[0],400)

    def test_yard_web_accept_and_infirmary_receipt(self):
        from services.tactics import TacticPlan
        from psycopg.types.json import Jsonb
        from unittest.mock import patch
        from services.royal_admin import RoyalStore
        a=self.yard_player("red_jouster",102);b=self.yard_player("blue_jouster")
        gateway=RoyalStore(self.dsn,schema=self.schema)
        cid=gateway.create_challenge(a,b,"royal_lists")
        gateway.lock_tactics(a,cid,TacticPlan())
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="blue_jouster",password=PW)[0],303)
        self.assertEqual(self.post("/hall/training/lock",challenge=cid,**TacticPlan().as_dict())[0],303)
        status,h,_=self.post("/hall/training/accept",challenge=cid)
        self.assertEqual(status,303);match=h["Location"]
        gold=self.store.profile(b)["gold"]
        self.assertEqual(self.post("/hall/training/accept",challenge=cid)[1]["Location"],match)
        self.assertEqual(self.store.profile(b)["gold"],gold)
        kid=self.store.knight_id(b)
        with self.store.transaction() as conn:
            # Isolated care fixture; not a gameplay currency-granting endpoint.
            conn.execute("UPDATE knight_progression SET gold=100 WHERE knight_id=%s",(kid,))
            injury=conn.execute("""INSERT INTO injuries(knight_id,injury_key,inflicted_at,recovers_at,details)
                VALUES (%s,'jarred_wrist',now(),now()+interval '48 hours',%s) RETURNING id""",
                (kid,Jsonb({"stat":"control","severity":"moderate"}))).fetchone()[0]
        self.assertIn(b"Private Doctor",self.request("GET","/hall/training/infirmary")[2])
        values={"injury":injury,"provider":"private_doctor","request":str(uuid.uuid4()),"confirm":"yes"}
        with patch("services.shared_care.secrets.randbelow",side_effect=[99,0]):
            status,h,_=self.post("/hall/training/treat",**values)
        self.assertEqual(status,303);receipt=h["Location"]
        self.assertIn(b"Successful treatment",self.request("GET",receipt)[2])
        self.assertEqual(self.post("/hall/training/treat",**values)[1]["Location"],receipt)
        self.assertEqual(self.store.profile(b)["gold"],45)
        self.assertEqual(self.request("POST","/hall/training/treat",{"seal":self.jar[CSRF],**values},origin="https://evil.test")[0],403)
        self.store.logout(self.jar[SESSION])
        self.assertEqual(self.request("GET",receipt)[0],303)

    def test_cinematic_media_participant_authorization(self):
        from services.tactics import TacticPlan
        from web_preview.cinematic import MediaCache,RenderBusy
        from unittest.mock import Mock
        actor=self.yard_player("cinema_rider")
        other=self.yard_player("cinema_stranger")
        journal=self.store.train(actor,"osric","royal_lists",TacticPlan())
        match="/hall/training/match/"+journal["id"]
        media=match+"/media/intro"
        renderer=Mock(return_value=("image/png",b"fixture"))
        self.app.cinematic_cache=MediaCache(renderer)
        self.assertEqual(self.request("GET",media)[0],401)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="cinema_rider",password=PW)[0],303)
        self.assertIn(b"data-cinematic",self.request("GET",match)[2])
        status,headers,body=self.request("GET",media)
        self.assertEqual((status,body),(200,b"fixture"))
        self.assertEqual(headers["Cache-Control"],"private, no-store")
        self.assertEqual(self.request("GET",media)[0],200)
        self.assertEqual(renderer.call_count,1)
        self.assertEqual(self.request("GET",match+"/media/../../intro")[0],404)
        self.assertEqual(self.request("POST",media,{})[0],405)
        self.jar={}
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="cinema_stranger",password=PW)[0],303)
        self.assertEqual(self.request("GET",media)[0],404)
        self.assertEqual(renderer.call_count,1)
        self.assertEqual(self.store.profile(actor)["xp"],3)
        self.assertEqual(self.store.profile(other)["xp"],0)
        self.jar={}
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="cinema_rider",password=PW)[0],303)
        self.store.logout(self.jar[SESSION])
        self.assertEqual(self.request("GET",media)[0],401)
        self.assertEqual(renderer.call_count,1)

    def tournament_admin_login(self):
        self.store.attach_web(self.store.issue_link(self.admin),"royal_marshal",PW)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="royal_marshal",password=PW)[0],303)

    def test_tournament_web_marshal_and_shared_knockout(self):
        from services.royal_admin import RoyalStore
        from services.tournaments import pending
        gateway=RoyalStore(self.dsn,schema=self.schema)
        riders=[self.yard_player("rider_"+str(n)) for n in range(4)]
        self.tournament_admin_login()
        values={"name":"King's Cup","size":"4","format":"single_elimination","seeding":"ranked","checkin":"yes","schedule":"","championship":"no"}
        status,headers,_=self.post("/hall/tournaments/create",**values)
        self.assertEqual(status,303);path=headers["Location"];eid=path.rsplit("/",1)[1]
        for rider in riders:
            gateway.registration(rider,eid,"join")
            gateway.registration(rider,eid,"checkin")
        self.assertEqual(self.post("/hall/tournaments/marshal",event=eid,action="start",pairing="",confirm="yes")[0],303)
        first=None
        for _ in range(3):
            e=gateway.circuit_view(self.admin)["event"]
            pairing=pending(e)["match"]["id"]
            status,_,_=self.post("/hall/tournaments/marshal",event=eid,action="bout",pairing=pairing,confirm="yes")
            self.assertEqual(status,303)
            if first is None:first=pairing
        e=self.store.circuit_view(self.admin,eid)["event"]
        self.assertEqual(e["status"],"completed")
        self.assertIn(e["champion"],e["entrants"])
        self.assertIn(b"Champion:",self.request("GET",path)[2])
        self.assertIn(b"King&#x27;s Cup",self.request("GET","/hall/tournaments/champions")[2])
        self.assertEqual(self.post("/hall/tournaments/marshal",event=eid,action="bout",pairing=first,confirm="yes")[0],303)
        self.assertEqual(sum(len(self.store.yard_state(a)["history"]) for a in riders),6)
        self.assertEqual(self.request("GET","/hall/training/match/"+first)[0],404)
        self.jar={}
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="rider_0",password=PW)[0],303)
        self.assertEqual(self.post("/hall/tournaments/create",**values)[0],403)
        self.assertEqual(self.post("/hall/tournaments/marshal",event=eid,action="bout",pairing=first,confirm="yes")[0],403)
        with self.store.web_actor(self.jar[SESSION]) as actor:
            with self.assertRaises(IdentityError):self.store.next_bout(actor,eid,first)
        self.assertIn(b"Watch recorded bout",self.request("GET",path)[2])

    def test_tournament_round_robin_web_and_checkin(self):
        from services.royal_admin import RoyalStore
        from services.tournaments import pending
        gateway=RoyalStore(self.dsn,schema=self.schema)
        riders=[self.yard_player("league_"+str(n)) for n in range(4)]
        self.tournament_admin_login()
        values={"name":"Winter League","size":"4","format":"round_robin","seeding":"random","checkin":"no","schedule":"","championship":"no"}
        status,h,_=self.post("/hall/tournaments/create",**values)
        self.assertEqual(status,303);eid=h["Location"].rsplit("/",1)[1]
        for rider in riders:gateway.registration(rider,eid,"join")
        self.assertEqual(self.post("/hall/tournaments/marshal",event=eid,action="start",pairing="",confirm="yes")[0],303)
        for _ in range(6):
            pairing=pending(gateway.circuit_view(self.admin)["event"])["match"]["id"]
            self.assertEqual(self.post("/hall/tournaments/marshal",event=eid,action="bout",pairing=pairing,confirm="yes")[0],303)
        e=self.store.circuit_view(self.admin,eid)["event"]
        self.assertEqual(e["status"],"completed")
        self.assertEqual(len(e["rounds"]),6)
        self.assertEqual(sum(x["points"] for x in e["standings"]),18)
        self.assertIn(b"League standings",self.request("GET","/hall/tournaments/event/"+eid)[2])

    def test_house_web_membership_transfer_and_cooldown(self):
        from services.royal_admin import RoyalStore
        gateway=RoyalStore(self.dsn,schema=self.schema)
        a=self.yard_player("house_captain");b=self.yard_player("house_member");c=self.yard_player("house_rival")
        gateway.house_action(c,"create","House Raven")
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="house_captain",password=PW)[0],303)
        self.assertEqual(self.post("/hall/houses/action",action="create",value="House Lion",confirm="yes")[0],303)
        state=gateway.circuit_view(a)
        lion=next(x for x in state["houses"] if x["name"]=="House Lion")
        raven=next(x for x in state["houses"] if x["name"]=="House Raven")
        gateway.house_action(b,"join",lion["id"])
        self.assertEqual(self.post("/hall/houses/action",action="leave",value="",confirm="yes")[0],400)
        self.assertEqual(self.post("/hall/houses/action",action="transfer",value=gateway.knight_id(c),confirm="yes")[0],400)
        self.assertEqual(self.post("/hall/houses/action",action="transfer",value=gateway.knight_id(b),confirm="yes")[0],303)
        self.assertEqual(self.post("/hall/houses/action",action="leave",value="",confirm="yes")[0],303)
        self.assertEqual(self.post("/hall/houses/action",action="join",value=raven["id"],confirm="yes")[0],400)
        self.assertEqual(self.post("/hall/houses/action",action="join",value=lion["id"],confirm="yes")[0],303)
        self.assertIn(b"house_member",self.request("GET","/hall/houses/"+str(lion["id"]))[2])
        self.assertEqual(self.request("POST","/hall/houses/action",{"seal":self.jar[CSRF],"action":"leave","value":"","confirm":"yes"},origin="https://evil.test")[0],403)
        self.assertEqual(self.request("GET","/hall/tournaments/circuit")[0],200)

    def test_honours_gallery_and_shared_title(self):
        from services.royal_admin import RoyalStore
        from services.tactics import TacticPlan
        from services.competition import TITLE_RULES
        from services.banner_art import BANNER_FILES
        a=self.yard_player("honours_rider");b=self.yard_player("honours_rival")
        gateway=RoyalStore(self.dsn,schema=self.schema)
        self.request("GET","/login")
        self.assertEqual(self.request("GET","/hall/honours/titles")[0],303)
        self.assertEqual(self.post("/login",player_id="honours_rider",password=PW)[0],303)
        body=self.request("GET","/hall/honours/titles")[2]
        self.assertEqual(body.count(b'class="honour-banner"'),30)
        for key in BANNER_FILES:
            self.assertIn(("/art/banner-"+key+".webp").encode(),body)
            self.assertEqual(self.request("GET","/art/banner-"+key+".webp")[0],200)
        self.assertEqual(self.post("/hall/honours/equip",title="first_lance")[0],400)
        self.assertEqual(self.post("/hall/honours/equip",title="unknown")[0],400)
        # Tournament entry is a deterministic earned title, independent of rolls.
        extra=[self.yard_player("honours_extra_"+str(n)) for n in range(2)]
        eid=gateway.create_event(self.admin,"Honours Cup",4)
        for actor in [a,b,*extra]:gateway.registration(actor,eid,"join")
        gateway.start_event(self.admin,eid)
        self.assertTrue(gateway.honours(a)["titles"]["lists_initiate"]["earned"])
        self.assertEqual(self.post("/hall/honours/equip",title="lists_initiate")[0],303)
        self.assertEqual(gateway.honours(a)["equipped"],"lists_initiate")
        self.assertIn(b"EQUIPPED",self.request("GET","/hall/honours/titles/earned")[2])
        gateway.equip_title(a,None)
        self.assertIsNone(self.store.honours(a)["equipped"])
        self.assertIn(b"Trophy cabinet",self.request("GET","/hall/honours/trophies")[2])
        self.assertEqual(self.request("GET","/hall/honours/leaderboards/unknown")[0],404)
        self.assertEqual(self.request("GET","/hall/honours/arenas")[0],200)
        self.assertEqual(self.request("GET","/hall/honours/chronicle")[0],200)

    def test_honours_daily_claims_and_house_missions(self):
        from services.royal_admin import RoyalStore
        from services.shared_gameplay import GameplayError
        from services.tactics import TacticPlan
        a=self.yard_player("renown_rider")
        gateway=RoyalStore(self.dsn,schema=self.schema)
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="renown_rider",password=PW)[0],303)
        day=self.store.daily(a)["date"]
        self.assertEqual(self.post("/hall/honours/claim",goal="training",day=day)[0],400)
        gateway.train(a,"osric","royal_lists",TacticPlan())
        self.assertEqual(self.post("/hall/honours/claim",goal="training",day="2000-01-01")[0],400)
        self.assertEqual(self.post("/hall/honours/claim",goal="training",day=day)[0],303)
        with self.assertRaises(GameplayError):gateway.claim_goal(a,"training")
        self.assertEqual(self.post("/hall/honours/claim",goal="training",day=day)[0],400)
        self.assertEqual(gateway.daily(a)["renown"],3)
        self.assertEqual(gateway.profile(a)["gold"],0)
        self.assertEqual(self.request("POST","/hall/honours/claim",{"seal":self.jar[CSRF],"goal":"arena","day":day},origin="https://evil.test")[0],403)
        self.assertIn(b"Swear allegiance",self.request("GET","/hall/honours/missions")[2])
        gateway.house_action(a,"create","House Renown")
        self.assertIn(b"Three distinct House riders",self.request("GET","/hall/honours/missions")[2])
        self.store.logout(self.jar[SESSION])
        self.assertEqual(self.post("/hall/honours/equip",title="none")[0],303)

    def test_council_player_denial_and_session_recheck(self):
        player=self.yard_player("council_player")
        self.request("GET","/login")
        self.assertEqual(self.request("GET","/hall/council")[0],303)
        self.assertEqual(self.post("/login",player_id="council_player",password=PW)[0],303)
        for path in ("","/players","/invitations","/recovery","/audit","/diagnostics","/players/"+str(self.admin)):
            self.assertEqual(self.request("GET","/hall/council"+path)[0],403)
        self.assertNotIn(b'href="/hall/council"',self.request("GET","/hall")[2])
        self.assertEqual(self.post("/hall/council/invitations/issue",recipient="Forged",confirm="yes")[0],403)
        self.assertEqual(self.post("/hall/council/players/access",target=self.admin,action="suspend",confirm="yes")[0],403)
        self.jar={}
        self.tournament_admin_login()
        self.assertIn(b'href="/hall/council"',self.request("GET","/hall")[2])
        self.assertEqual(self.request("GET","/hall/council")[0],200)
        self.assertIn(b"council_player",self.request("GET","/hall/council/players")[2])
        self.assertEqual(self.post("/hall/council/players/access",target=self.admin,action="suspend",confirm="yes")[0],400)
        token=self.jar[SESSION]
        with self.store.web_actor(token) as actor:
            self.store.logout(token)
            with self.assertRaises(IdentityError):self.store.set_suspended(actor,player,True)
        self.assertEqual(self.store.inspect_player(self.admin,player)["status"],"active")
        self.assertEqual(self.request("GET","/hall/council")[0],303)

    def test_council_invitation_receipt_and_revocation(self):
        import re
        self.tournament_admin_login()
        self.assertEqual(self.request("POST","/hall/council/invitations/issue",{"seal":self.jar[CSRF],"recipient":"QA","confirm":"yes"},origin="https://evil.test")[0],403)
        status,headers,body=self.post("/hall/council/invitations/issue",recipient="Private tester",confirm="yes")
        self.assertEqual(status,200);self.assertEqual(headers["Cache-Control"],"no-store")
        raw=re.search(rb"/register#([A-Za-z0-9_-]{43})",body)[1].decode()
        ledger=self.request("GET","/hall/council/invitations")[2]
        self.assertIn(b"Private tester",ledger);self.assertNotIn(raw.encode(),ledger)
        ref=self.store.admin_invites(self.admin)[0]["ref"]
        self.assertEqual(self.post("/hall/council/invitations/revoke",reference=ref,confirm="yes")[0],303)
        with self.assertRaises(IdentityError):self.store.redeem_invite(raw,"revoked_tester",PW)
        audit=self.request("GET","/hall/council/audit")[2]
        self.assertNotIn(raw.encode(),audit)
        self.assertIn(b"invite revoked",audit)

    def test_council_recovery_and_suspension(self):
        import re
        player=self.yard_player("recovery_rider")
        session=self.store.login("recovery_rider",PW)
        rid=self.store.request_reset(player)
        self.tournament_admin_login()
        self.assertIn(b"recovery_rider",self.request("GET","/hall/council/recovery")[2])
        values={"request":rid,"decision":"approve","verified":"no","confirm":"yes"}
        self.assertEqual(self.post("/hall/council/recovery/decide",**values)[0],400)
        status,headers,body=self.post("/hall/council/recovery/decide",**{**values,"verified":"yes"})
        self.assertEqual(status,200);self.assertEqual(headers["Cache-Control"],"no-store")
        raw=re.search(rb"/reset#([A-Za-z0-9_-]{43})",body)[1].decode()
        self.assertNotIn(raw.encode(),self.request("GET","/hall/council/audit")[2])
        self.assertEqual(self.post("/hall/council/recovery/decide",**{**values,"verified":"yes"})[0],400)
        self.store.redeem_reset(raw,"replacement acceptance phrase")
        self.assertIsNone(self.store.session_account(session))
        fresh=self.store.login("recovery_rider","replacement acceptance phrase")
        self.assertEqual(self.post("/hall/council/players/access",target=player,action="suspend",confirm="yes")[0],303)
        self.assertIsNone(self.store.session_account(fresh))
        self.assertEqual(self.store.inspect_player(self.admin,player)["status"],"suspended")
        self.assertEqual(self.post("/hall/council/players/access",target=player,action="reactivate",confirm="yes")[0],303)
        self.assertEqual(self.store.inspect_player(self.admin,player)["status"],"active")
        self.assertIsNotNone(self.store.knight_id(player))
        self.assertEqual(self.request("GET","/hall/council/diagnostics")[0],200)

    def test_immersive_hall_and_loadout_navigation(self):
        player=self.yard_player("realm_rider")
        self.request("GET","/login")
        self.assertEqual(self.post("/login",player_id="realm_rider",password=PW)[0],303)
        status,_,body=self.request("GET","/hall")
        self.assertEqual(status,200)
        self.assertEqual(body.count(b'class="entrance-card"'),8)
        self.assertIn(b'href="/hall/training/infirmary"',body)
        self.assertNotIn(b'href="/hall/council"',body)
        self.assertNotIn(b"<audio",body)
        self.assertIn(b'href="/hall" aria-current="page"',body)
        knight=self.request("GET","/hall/knight")[2]
        self.assertIn(b'class="equipment-token"',knight)
        self.assertIn(b'href="/hall/armoury/slot/lance"',knight)
        self.assertIn(b'href="/hall/knight" aria-current="page"',knight)
        self.assertEqual(self.request("GET","/audio/realm.mp3")[0],404)
        self.assertEqual(self.store.profile(player)["gold"],0)

    def test_minstrel_authenticated_chambers_and_public_exclusion(self):
        import json
        from web_preview import minstrel
        bucket="https://pub-"+"a"*32+".r2.dev"
        self.app.preview.music=minstrel.load({"JOUST_MUSIC_BASE_URL":bucket,
            "JOUST_MUSIC_CATALOGUE":json.dumps([{"id":"royal","title":"Royal Lists","file":"tracks/royal.mp3"}])})
        self.yard_player("minstrel_rider")
        self.assertNotIn(b"data-minstrel",self.request("GET","/")[2])
        self.assertNotIn(b"data-minstrel",self.request("GET","/login")[2])
        self.assertEqual(self.post("/login",player_id="minstrel_rider",password=PW)[0],303)
        for path in ("/hall","/hall/knight","/hall/training","/hall/honours"):
            status,headers,body=self.request("GET",path)
            self.assertEqual(status,200)
            self.assertEqual(body.count(b"data-minstrel "),1)
            self.assertIn(b"/static/minstrel-v299l5.js",body)
            self.assertIn(b"/static/chambers-v299l5.js",body)
            self.assertIn(b"/static/lists-v299l5.css",body)
            self.assertIn("media-src 'self' "+bucket,headers["Content-Security-Policy"])
        self.assertIn(b"data-minstrel",self.request("GET","/account")[2])
        self.assertEqual(self.request("GET","/static/minstrel.js")[0],200)
        self.assertEqual(self.request("GET","/static/chambers.js")[0],200)
        self.assertEqual(self.request("GET","/static/minstrel-v299l5.js")[0],200)
        self.assertEqual(self.request("GET","/static/chambers-v299l5.js")[0],200)
        self.assertEqual(self.request("GET","/static/lists-v299l5.css")[0],200)
        self.jar={}
        self.tournament_admin_login()
        self.assertIn(b"data-minstrel",self.request("GET","/hall/council")[2])
    def test_admin_discord_only_entrance_no_player_id(self):
        from services.royal_admin import RoyalStore
        gateway=RoyalStore(self.dsn,schema=self.schema)
        legacy=gateway.issue_link(self.admin)
        status,headers,body=self.request("GET","/admin-login")
        self.assertEqual(status,200)
        self.assertNotIn(b'name="player_id"',body)
        self.assertNotIn(b'name="password"',body)
        self.assertEqual(self.request("POST","/admin-login",{"seal":self.jar[CSRF],"token":legacy},origin="https://evil.test")[0],403)
        self.assertEqual(self.post("/admin-login",token=legacy,discord_id="101")[0],400)
        status,headers,_=self.post("/admin-login",token=legacy)
        self.assertEqual(status,303);self.assertEqual(headers["Location"],"/hall/council")
        account=self.store.session_account(self.jar[SESSION])
        self.assertEqual(account.id,self.admin)
        self.assertEqual(account.role,"admin");self.assertIsNone(account.player_id)
        self.assertIsNone(self.store.knight_id(self.admin))
        self.assertEqual(self.request("GET","/hall/council")[0],200)
        self.assertIn(b'action="/logout"',self.request("GET","/hall/council")[2])
        self.assertEqual(self.post("/logout")[0],303)
        self.request("GET","/admin-login")
        self.assertEqual(self.post("/admin-login",token=legacy)[0],400)
        self.assertEqual(self.post("/admin-login",token="101")[0],400)
        self.assertEqual(self.request("GET","/hall/council")[0],303)

    def test_admin_seal_role_expiry_and_purpose(self):
        from services.royal_admin import RoyalStore
        from services.account_security import token_digest
        gateway=RoyalStore(self.dsn,schema=self.schema)
        normal=gateway.resolve_discord(102).id
        player_seal=gateway.issue_link(normal)
        with self.assertRaises(IdentityError):gateway.issue_admin_login(normal)
        with self.assertRaises(IdentityError):self.store.login_admin(player_seal)
        # Refused admin redemption must not consume the ordinary linking seal.
        gateway.attach_web(player_seal,"ordinary_player",PW)
        gateway.attach_web(gateway.issue_link(self.admin),"existing_admin",PW)
        seal=gateway.issue_admin_login(self.admin)
        with self.assertRaises(IdentityError):gateway.attach_web(seal,"other_admin",PW)
        session=self.store.login_admin(seal)
        account=self.store.session_account(session)
        self.assertEqual(account.player_id,"existing_admin")
        self.assertEqual(account.id,self.admin)
        with self.assertRaises(IdentityError):self.store.login_admin(seal)
        old=gateway.issue_admin_login(self.admin)
        expired=gateway.issue_admin_login(self.admin)
        with self.assertRaises(IdentityError):self.store.login_admin(old)
        with self.store.transaction() as conn:
            conn.execute("UPDATE link_tokens SET created_at=now()-interval '20 minutes', expires_at=now()-interval '10 minutes' WHERE digest=%s",(token_digest(expired,"admin-login"),))
        with self.assertRaises(IdentityError):self.store.login_admin(expired)
        with self.store.transaction() as conn:
            conn.execute("UPDATE sessions SET created_at=now()-interval '9 hours', expires_at=now()-interval '1 hour' WHERE digest=%s",(token_digest(session,"session"),))
        self.assertIsNone(self.store.session_account(session))

    def test_admin_seal_concurrent_redemption(self):
        from concurrent.futures import ThreadPoolExecutor
        seal=self.store.issue_admin_login(self.admin)
        barrier=threading.Barrier(2)
        def claim(_):
            barrier.wait()
            try:return self.store.login_admin(seal)
            except IdentityError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:tokens=list(pool.map(claim,range(2)))
        self.assertEqual(sum(t is not None for t in tokens),1)
        self.assertEqual(self.store.session_account(next(t for t in tokens if t)).id,self.admin)
    def test_owner_password_permanent_access(self):
        from services.royal_admin import RoyalStore
        gateway=RoyalStore(self.dsn,schema=self.schema)
        self.assertEqual(self.request("GET","/admin-password")[0],404)
        self.app.owner_id="101"
        self.assertTrue(self.store.owner_exists("101"))
        player=gateway.resolve_discord(102).id
        self.assertFalse(self.store.owner_exists("102"))
        normal=gateway.issue_link(player)
        owner=gateway.issue_link(self.admin)
        self.request("GET","/admin-setup")
        self.assertEqual(self.post("/admin-setup",token=normal,password=PW,confirm=PW)[0],400)
        self.assertEqual(self.post("/admin-setup",token=owner,password=PW,confirm="mismatch")[0],400)
        self.assertEqual(self.request("POST","/admin-setup",{"seal":self.jar[CSRF],"token":owner,"password":PW,"confirm":PW},origin="https://evil.test")[0],403)
        status,h,_=self.post("/admin-setup",token=owner,password=PW,confirm=PW)
        self.assertEqual(status,303);self.assertEqual(h["Location"],"/hall/council")
        account=self.store.session_account(self.jar[SESSION])
        self.assertEqual(account.id,self.admin);self.assertEqual(account.discord_id,"101")
        self.assertEqual(account.role,"admin")
        self.assertIsNone(self.store.knight_id(self.admin))
        self.assertEqual(self.request("GET","/hall/council")[0],200)
        self.post("/logout")
        self.request("GET","/admin-password")
        self.assertEqual(self.post("/admin-password",discord_id="101",password="wrong private passphrase")[0],400)
        self.assertEqual(self.post("/admin-password",discord_id="102",password=PW)[0],400)
        self.assertEqual(self.post("/admin-password",discord_id="101")[0],400)
        self.assertEqual(self.post("/admin-password",discord_id="101",password=PW)[0],303)
        self.assertEqual(self.store.session_account(self.jar[SESSION]).id,self.admin)
        self.assertEqual(self.post("/admin-setup",token=owner,password=PW,confirm=PW)[0],400)
        with self.store.transaction() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM accounts").fetchone()[0],2)
        self.assertEqual(self.request("GET","/hall/council")[0],200)

    def test_owner_existing_credentials_and_no_overwrite(self):
        from services.royal_admin import RoyalStore
        gateway=RoyalStore(self.dsn,schema=self.schema)
        gateway.attach_web(gateway.issue_link(self.admin),"existing_owner",PW)
        seal=gateway.issue_admin_login(self.admin)
        with self.assertRaises(IdentityError):self.store.setup_owner_password("101",seal,"different passphrase 123")
        with self.assertRaises(IdentityError):self.store.login_owner("102","101",PW)
        token=self.store.login_owner("101","101",PW)
        self.assertEqual(self.store.session_account(token).player_id,"existing_owner")
        self.assertEqual(self.store.session_account(self.store.login_admin(seal)).id,self.admin)
        with self.store.transaction() as conn:
            conn.execute("UPDATE accounts SET role='player' WHERE id=%s",(self.admin,))
        with self.assertRaises(IdentityError):self.store.login_owner("101","101",PW)
    def test_verified_discord_oauth_existing_accounts_only(self):
        self.assertEqual(self.store.owner_exists("101"),True)
        self.app.owner_id="101"
        normal=self.store.resolve_discord(102)
        token,account=self.store.login_verified_discord("101",owner_id="101")
        self.assertEqual(account.id,self.admin)
        self.assertEqual(account.role,"admin")
        self.assertIsNone(account.player_id)
        self.assertIsNone(self.store.knight_id(self.admin))
        self.assertEqual(self.store.session_account(token).id,self.admin)
        token,account=self.store.login_verified_discord("102",owner_id="101")
        self.assertEqual(account.id,normal.id)
        self.assertEqual(account.role,"player")
        with self.assertRaises(IdentityError):self.store.login_verified_discord("103",owner_id="101")
        with self.assertRaises(IdentityError):self.store.login_verified_discord("102",owner_id="102")
        self.store.set_suspended(self.admin,normal.id,True)
        with self.assertRaises(IdentityError):self.store.login_verified_discord("102",owner_id="101")

    def test_discord_callback_http(self):
        from web_preview.discord_oauth import Flow,Config,EXCHANGE,BIND
        from urllib.parse import urlsplit,parse_qs
        from http.cookies import SimpleCookie
        cfg=Config("12345","test-secret-not-real",ORIGIN+"/auth/discord/callback")
        self.app.oauth=Flow(cfg,request=lambda url,**kw:{"access_token":"fake","token_type":"Bearer","scope":"identify"} if url==EXCHANGE else {"id":"101"})
        self.app.owner_id="101"
        self.assertIn(b"Sign in with Discord",self.request("GET","/login")[2])
        # OAuth's temporary binding cookie must be Lax for the external redirect;
        # the ordinary session and CSRF cookies remain Strict.
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            conn.request("GET","/auth/discord",headers={"Host":"lists.example.test"})
            r=conn.getresponse();r.read()
            self.assertEqual(r.status,303)
            state=parse_qs(urlsplit(r.getheader("Location")).query)["state"][0]
            binding=SimpleCookie();binding.load(r.getheader("Set-Cookie"))
            self.assertEqual(binding[BIND]["samesite"],"Lax")
            self.assertTrue(binding[BIND]["secure"])
            self.jar[BIND]=binding[BIND].value
        finally:conn.close()
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            conn.request("GET","/auth/discord/callback?code=test&state="+state,headers={"Host":"lists.example.test","Cookie":BIND+"="+self.jar[BIND]})
            r=conn.getresponse();body=r.read()
            self.assertEqual(r.status,200)
            self.assertIn(b'href="/hall/council"',body)
            for k,v in r.getheaders():
                if k.lower()=="set-cookie":
                    c=SimpleCookie();c.load(v)
                    if SESSION in c:
                        self.assertEqual(c[SESSION]["samesite"],"Strict")
                        self.jar[SESSION]=c[SESSION].value
        finally:conn.close()
        self.assertEqual(self.request("GET","/hall/council")[0],200)
        self.assertIsNone(self.store.session_account(self.jar[SESSION]).player_id)

class IngressTests(unittest.TestCase):
    def test_default_listener_accepts_ipv4_and_ipv6(self):
        from types import SimpleNamespace
        import socket
        self.assertTrue(socket.has_ipv6,"Hosted Linux must support IPv6")
        server=make_server(0,SimpleNamespace())
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            for host in ("127.0.0.1","::1"):
                with self.subTest(host=host):
                    conn=HTTPConnection(host,server.server_port,timeout=5)
                    try:
                        conn.request("GET","/healthz")
                        response=conn.getresponse()
                        self.assertEqual(response.status,200)
                        self.assertIn(b"2.9.9l5",response.read())
                    finally:conn.close()
        finally:
            server.shutdown();server.server_close();thread.join()
