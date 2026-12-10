import tempfile,threading,unittest
from http.client import HTTPConnection
from pathlib import Path
from PIL import Image
from web_preview.site import Preview,ART,NAV,load_art
from web_preview.server import make_server

class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        root=Path(cls.tmp.name)
        for relative in set(ART.values()):
            p=root/relative;p.parent.mkdir(parents=True,exist_ok=True)
            Image.new("RGB",(160,90),"#9a7541").save(p)
        cls.preview=Preview(root,strict=True)
        cls.server=make_server(0,cls.preview,host="127.0.0.1")
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
    def request(self,method,path,body=None):
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        try:
            conn.request(method,path,body=body);r=conn.getresponse()
            return r.status,dict(r.getheaders()),r.read()
        finally:conn.close()
    def test_all_navigation_routes(self):
        for path,_ in NAV:
            with self.subTest(path=path):
                status,h,b=self.request("GET",path)
                self.assertEqual(status,200)
                self.assertIn(b'The Grand Lists',b)
                self.assertIn(b'aria-current="page"',b)
                self.assertIn("form-action 'none'",h["Content-Security-Policy"])
                self.assertEqual(h["Cache-Control"],"no-store")
                self.assertNotIn("Set-Cookie",h)
    def test_real_http_lock_and_no_path_disclosure(self):
        for path in ("/login","/register","/recover","/readyz"):
            self.assertEqual(self.request("GET",path)[0],503)
        for path in ("/api/profile","/admin","/.env","/assets/jousting/visual_mapping.json","/art/../README.md","/%2e%2e/.env","/login?token=secret"):
            s,h,b=self.request("GET",path)
            self.assertEqual(s,404);self.assertNotIn(b"secret",b)
        for method in ("POST","PATCH","PUT","DELETE"):
            self.assertEqual(self.request(method,"/register",b"secret")[0],405)
        self.assertIn(b'"registration":false',self.request("GET","/healthz")[2])
    def test_assets_and_head(self):
        for key in ART:
            s,h,b=self.request("GET","/art/"+key+".webp")
            self.assertEqual(s,200);self.assertEqual(h["Content-Type"],"image/webp")
            self.assertEqual(b[:4],b"RIFF")
        s,h,b=self.request("HEAD","/")
        self.assertEqual(s,200);self.assertEqual(b,b"")
        self.assertGreater(int(h["Content-Length"]),0)
        self.assertEqual(self.request("GET","/static/lists.css")[0],200)
    def test_strict_art(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(RuntimeError):load_art(Path(empty),strict=True)
            self.assertEqual(load_art(Path(empty)),{})
