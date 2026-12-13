"""Test actual browser controls with synthetic silent audio, never production songs."""
from io import BytesIO
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
import wave
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from web_preview import minstrel
from web_preview.site import Preview,Response,layout
from web_preview.gates_server import make_server
from web_preview.royal_gates import Reply
from urllib.parse import parse_qs

def wait_seek(page):
    deadline=monotonic()+10
    while not page.locator("audio").evaluate("(a)=>!a.seeking && a.currentTime>=4.8"):
        if monotonic()>=deadline:
            raise AssertionError(page.locator("audio").evaluate("(a)=>({time:a.currentTime,seeking:a.seeking,duration:a.duration})"))
        page.wait_for_timeout(50)

def main():
    buffer=BytesIO()
    with wave.open(buffer,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b"\0\0"*8000*90)
    data=buffer.getvalue()
    preview=Preview(strict=True)
    collection=minstrel.Collection((minstrel.Track("one","Royal Lists","/audio/first.wav","/art/hero.webp"),minstrel.Track("two","Castle at Dusk","/audio/realm.mp3")))
    preview.music=collection
    for path in ("/audio/first.wav","/audio/realm.mp3"):preview.routes[path]=Response(200,"audio/wav",data)
    for path in ("/hall","/hall/next-chamber","/hall/result","/hall/pause-check"):
        preview.routes[path]=Response(200,"text/html; charset=utf-8",layout(path,"Songbook acceptance",'<h1>'+path+'</h1><a id="chamber" href="/hall/next-chamber">Next chamber</a><a id="pause-chamber" href="/hall/pause-check">Pause check chamber</a><form method="post" action="/hall/act"><input name="seal" value="fixture"><button type="submit">Perform action</button></form>',private=True,music=minstrel.panel(collection)))
    posts=[]
    def post(path,jar,origin,kind,raw):
        assert path=="/hall/act" and parse_qs(raw.decode())=={"seal":["fixture"]}
        posts.append(path)
        return Reply(Response(303,"text/plain",b"Continue"),(("Location","/hall/result"),))
    fixture=SimpleNamespace(origin="https://lists.example.test",preview=preview,get=lambda path,jar:Reply(preview.get(path)),post=post)
    server=make_server(0,fixture,host="127.0.0.1");fixture.origin="https://127.0.0.1:"+str(server.server_port)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    out=Path("website-acceptance");out.mkdir(exist_ok=True)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
            for name,width,height in (("desktop",1440,1000),("mobile",390,844)):
                page=browser.new_page(viewport={"width":width,"height":height})
                assert page.goto(base+"/hall").status==200
                root=page.locator("[data-minstrel]");expect(root).to_be_visible()
                play=root.locator("[data-play]");expect(play).to_have_text("Pause",timeout=10000)
                expect(root.locator("[data-volume]")).to_have_value("0.3")
                assert abs(page.locator("audio").evaluate("(a)=>a.volume")-.3)<.01
                assert root.evaluate("(e)=>getComputedStyle(e).position")== "fixed"
                assert root.evaluate("(e)=>e.getBoundingClientRect().left")<20
                page.locator("audio").evaluate("(a)=>a.dataset.continuity='original'")
                root.locator("[data-expand]").click()
                expect(root.locator("[data-cover]")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                root.locator("[data-track]").select_option("two")
                expect(root.locator("[data-song]")).to_have_text("Castle at Dusk")
                root.locator("[data-volume]").fill("0.2")
                root.locator("[data-mute]").click()
                expect(root.locator("[data-mute]")).to_have_attribute("aria-pressed","true")
                expect(play).to_have_text("Pause",timeout=10000)
                expect(root.locator("[data-seek]")).to_be_enabled()
                root.locator("[data-seek]").fill("5")
                wait_seek(page)
                root.locator("[data-expand]").click()
                page.locator("#chamber").click()
                expect(page.locator("h1")).to_have_text("/hall/next-chamber")
                expect(page.locator("audio")).to_have_attribute("data-continuity","original")
                expect(play).to_have_text("Pause")
                wait_seek(page)
                page.locator("form button").click()
                expect(page.locator("h1")).to_have_text("/hall/result")
                expect(page.locator("audio")).to_have_attribute("data-continuity","original")
                expect(play).to_have_text("Pause")
                page.go_back()
                expect(page.locator("h1")).to_have_text("/hall/next-chamber")
                expect(page.locator("audio")).to_have_attribute("data-continuity","original")
                root.locator("[data-expand]").click()
                expect(root.locator("[data-song]")).to_have_text("Castle at Dusk")
                expect(root.locator("[data-volume]")).to_have_value("0.2")
                expect(root.locator("[data-mute]")).to_have_attribute("aria-pressed","true")
                expect(play).to_have_text("Pause",timeout=10000)
                wait_seek(page)
                play.click();expect(play).to_have_text("Play")
                assert page.locator("audio").evaluate("(a)=>a.paused")
                root.locator("[data-expand]").click()
                page.locator("#pause-chamber").click()
                expect(page.locator("h1")).to_have_text("/hall/pause-check")
                expect(page.locator("audio")).to_have_attribute("data-continuity","original")
                expect(play).to_have_text("Play")
                assert page.locator("audio").evaluate("(a)=>a.paused")
                assert page.evaluate("JSON.parse(sessionStorage.getItem('grand-lists-minstrel-v2')).playing") is False
                root.locator("[data-expand]").click()
                root.locator("[data-repeat]").select_option("one")
                root.locator("[data-shuffle]").click()
                expect(root.locator("[data-shuffle]")).to_have_attribute("aria-pressed","true")
                root.locator("[data-next]").click()
                expect(root.locator("[data-song]")).to_have_text("Royal Lists")
                page.screenshot(path=str(out/(name+"-minstrel.png")),full_page=True)
                page.close()
            assert len(posts)==2,posts
            browser.close()
    finally:server.shutdown();server.server_close();thread.join()
    print("Minstrel autoplay, floating cabinet, continuous GET/POST/back navigation and pause persistence passed")
if __name__=="__main__":main()
