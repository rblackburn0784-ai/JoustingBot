import unittest
from urllib.parse import urlsplit,parse_qs
from web_preview.discord_oauth import Config,Flow,OAuthError,config,EXCHANGE,IDENTITY
ORIGIN="https://lists.example.test"
CFG=Config("12345","test-secret-not-real",ORIGIN+"/auth/discord/callback")

class DiscordOAuthTests(unittest.TestCase):
    def test_configuration(self):
        self.assertIsNone(config({},ORIGIN))
        with self.assertRaises(ValueError):config({"JOUST_DISCORD_OAUTH_CLIENT_ID":"123"},ORIGIN)
        self.assertEqual(config({"JOUST_DISCORD_OAUTH_CLIENT_ID":CFG.client_id,"JOUST_DISCORD_OAUTH_CLIENT_SECRET":CFG.secret,"JOUST_DISCORD_OAUTH_REDIRECT_URI":CFG.redirect},ORIGIN),CFG)
        self.assertNotIn(CFG.secret,repr(CFG))
    def test_state_pkce_and_replay(self):
        calls=[]
        def request(url,**kw):
            calls.append((url,kw))
            return {"access_token":"fake_access","token_type":"Bearer","scope":"identify"} if url==EXCHANGE else {"id":"101"}
        f=Flow(CFG,request=request)
        url,binding=f.start()
        params=parse_qs(urlsplit(url).query)
        self.assertEqual(params["scope"],["identify"])
        self.assertEqual(params["code_challenge_method"],["S256"])
        self.assertNotIn(CFG.secret,url)
        q="code=fakecode&state="+params["state"][0]
        with self.assertRaises(OAuthError):f.complete(q,"a"*43)
        self.assertEqual(calls,[])
        self.assertEqual(f.complete(q,binding),"101")
        self.assertEqual([x[0] for x in calls],[EXCHANGE,IDENTITY])
        self.assertIn(b"code_verifier=",calls[0][1]["data"])
        self.assertTrue(calls[0][1]["headers"]["Authorization"].startswith("Basic "))
        self.assertNotIn(b"client_secret",calls[0][1]["data"])
        with self.assertRaises(OAuthError):f.complete(q,binding)
    def test_expiration_cancel_and_duplicate(self):
        now=[0]
        f=Flow(CFG,clock=lambda:now[0],request=lambda *a,**k:self.fail("provider called"))
        url,b=f.start();s=parse_qs(urlsplit(url).query)["state"][0];now[0]=301
        with self.assertRaises(OAuthError):f.complete("code=x&state="+s,b)
        url,b=f.start();s=parse_qs(urlsplit(url).query)["state"][0]
        with self.assertRaises(OAuthError):f.complete("code=x&state="+s+"&state="+s,b)
        with self.assertRaises(OAuthError):f.complete("error=access_denied&state="+s,b)
        with self.assertRaises(OAuthError):f.complete("code=x&state="+s,b)
    def test_safe_failure_reasons_and_provider_metadata(self):
        from urllib.error import HTTPError
        def fail(url,**kw):
            raise HTTPError(url,401,"private provider payload",{},None)
        f=Flow(CFG,request=fail)
        url,b=f.start();state=parse_qs(urlsplit(url).query)["state"][0]
        query="code=x&state="+state
        with self.assertRaisesRegex(OAuthError,"missing-cookie"):f.complete(query,"")
        with self.assertRaisesRegex(OAuthError,"binding-mismatch"):f.complete(query,"a"*43)
        with self.assertRaisesRegex(OAuthError,"exchange-rejected"):f.complete(query,b)
        with self.assertRaisesRegex(OAuthError,"expired-state"):f.complete(query,b)
        f=Flow(CFG,request=lambda url,**kw:{"access_token":"a+b/c=","token_type":"Bearer","scope":"identify"} if url==EXCHANGE else {"id":"101"})
        url,b=f.start();state=parse_qs(urlsplit(url).query)["state"][0]
        self.assertEqual(f.complete("code=x&state="+state+"&scope=identify",b),"101")

    def test_unverified_provider_response(self):
        f=Flow(CFG,request=lambda *a,**k:{"access_token":"x","token_type":"Bearer","scope":"email"})
        url,b=f.start();s=parse_qs(urlsplit(url).query)["state"][0]
        with self.assertRaises(OAuthError):f.complete("code=x&state="+s,b)

if __name__=="__main__":unittest.main()
