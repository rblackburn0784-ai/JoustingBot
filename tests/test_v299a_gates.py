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
                        self.assertIn(b"2.9.9c",response.read())
                    finally:conn.close()
        finally:
            server.shutdown();server.server_close();thread.join()
