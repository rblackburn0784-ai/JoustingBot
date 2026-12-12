import unittest,json,tempfile,threading
from pathlib import Path
from http.client import HTTPConnection
from types import SimpleNamespace
from web_preview import minstrel
from web_preview.site import Preview
from web_preview.gates_server import make_server,AUTH_CSP
from web_preview.royal_gates import Reply

BASE="https://pub-"+"a"*32+".r2.dev"
TRACK={"id":"royal","title":"The Royal Lists","file":"tracks/royal.mp3","cover":"covers/royal.webp"}
def env(rows=None,origin=BASE):
    return {"JOUST_MUSIC_BASE_URL":origin,"JOUST_MUSIC_CATALOGUE":json.dumps([TRACK] if rows is None else rows)}

class MinstrelTests(unittest.TestCase):
    def test_disabled_and_configured(self):
        self.assertEqual(minstrel.panel(minstrel.load({})),"")
        c=minstrel.load(env())
        self.assertEqual(c.tracks[0].src,BASE+"/tracks/royal.mp3")
        self.assertIn(BASE+"/covers/royal.webp",minstrel.panel(c))
        policy=minstrel.policy(AUTH_CSP,c)
        self.assertIn("media-src 'self' "+BASE,policy)
        self.assertIn("img-src 'self' "+BASE,policy)
        self.assertIn("script-src 'self'",policy)
        self.assertNotIn("unsafe-eval",policy)

    def test_bad_catalogue(self):
        for origin in ("https://example.com",BASE+"/music",BASE+"@example.com","http://pub-"+"a"*32+".r2.dev",BASE+"; script-src *"):
            with self.subTest(origin=origin),self.assertRaises(ValueError):minstrel.load(env(origin=origin))
        for name in ("../royal.mp3","https://example.com/royal.mp3","tracks/%2e%2e/royal.mp3","tracks/royal.mp3?x","tracks/royal.wav"):
            with self.subTest(name=name),self.assertRaises(ValueError):minstrel.load(env([{**TRACK,"file":name}]))
        for rows in ([],[TRACK,TRACK],[{**TRACK,"cover":"x.svg"}],[{**TRACK,"id":"wrong id"}],[{**TRACK,"title":"\n"}]):
            with self.assertRaises(ValueError):minstrel.load(env(rows))
        with self.assertRaises(ValueError):minstrel.load({"JOUST_MUSIC_BASE_URL":BASE})
        with tempfile.TemporaryDirectory() as root:
            p=Preview(root,music_env=env(origin="https://bad.test"))
            self.assertFalse(p.music.tracks)

    def test_escape_metadata(self):
        c=minstrel.load(env([{**TRACK,"title":'<img src=x onerror="alert(1)">'}]))
        panel=minstrel.panel(c)
        self.assertNotIn('<img src=x',panel)
        self.assertIn("&lt;img",panel)

    def test_byte_ranges(self):
        data=b"0123456789"
        for header,code,value in ((None,200,data),("bytes=0-2",206,b"012"),("bytes=8-",206,b"89"),("bytes=-3",206,b"789"),("bytes=5-99",206,b"56789"),("bytes=10-",416,b""),("bytes=5-3",416,b""),("bytes=-0",416,b""),("bytes=1-2,5-6",416,b"")):
            with self.subTest(header=header):
                result=minstrel.range_bytes(data,header)
                self.assertEqual(result[:2],(code,value))
        self.assertEqual(dict(minstrel.range_bytes(data,"bytes=0-2")[2])["Content-Range"],"bytes 0-2/10")

    def test_local_range_http(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/"assets/music/realm.mp3";f.parent.mkdir(parents=True);f.write_bytes(b"0123456789")
            preview=Preview(root)
            self.assertEqual(preview.music.tracks[0].id,"realm")
            app=SimpleNamespace(origin="https://lists.example.test",preview=preview,get=lambda path,jar:Reply(preview.get(path)))
            server=make_server(0,app,host="127.0.0.1")
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                for method,range_header,expected,body in (("GET","bytes=2-5",206,b"2345"),("HEAD","bytes=2-5",206,b""),("GET","bytes=99-",416,b"")):
                    conn=HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                    try:
                        conn.request(method,"/audio/realm.mp3",headers={"Host":"lists.example.test","Range":range_header})
                        r=conn.getresponse()
                        self.assertEqual(r.status,expected);self.assertEqual(r.read(),body)
                        self.assertEqual(r.getheader("Accept-Ranges"),"bytes")
                        if expected==206:self.assertEqual(r.getheader("Content-Length"),"4")
                    finally:conn.close()
            finally:server.shutdown();server.server_close();worker.join()

if __name__=="__main__":unittest.main()
