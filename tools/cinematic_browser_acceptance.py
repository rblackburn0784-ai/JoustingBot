"""Hydrated real artwork plus real JS controls, with synthetic journals only."""
from pathlib import Path
from threading import Thread
from io import BytesIO
from uuid import uuid4
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from services.hosted_acceptance import sample
from services.arenas import ARENAS
from web_preview.cinematic import render_media,stages,player,WIDTH,HEIGHT,COLS
from web_preview.site import Preview,Response,ROOT,layout
from web_preview.gates_server import make_server
from web_preview.royal_gates import Reply

class Fixture:
    enabled=True
    origin="https://lists.example.test"
    def __init__(self,journal):
        self.preview=Preview(strict=True)
        self.routes={"/visual/cinematic":Response(200,"text/html; charset=utf-8",
            layout("/visual/cinematic","Cinematic acceptance",player(journal)))}
        for n,s in enumerate(stages(journal)):
            for kind in ("motion","still"):
                path=s[kind]
                if path in self.routes:continue
                content,data=render_media(journal,path.rsplit("/",1)[1])
                with Image.open(BytesIO(data)) as im:
                    im.load()
                    if 0<n<len(journal["passes"])+1:
                        expected=(WIDTH*COLS,HEIGHT*6) if kind=="motion" else (WIDTH,HEIGHT)
                        assert im.size==expected,(im.size,expected)
                self.routes[path]=Response(200,content,data,"private, no-store")
    def get(self,path,jar):
        return Reply(self.routes[path] if path in self.routes else self.preview.get(path))

def main():
    # Six intros and final variants already covered by hosted_acceptance.
    # Exercise all 5 coats via selected full-pass sheets and actual controls.
    journal=sample();journal["id"]=str(uuid4())
    fixture=Fixture(journal)
    for coat in ("bay","chestnut","white"):
        variant=sample("muddy_field");variant["a"]["visual_coat"]=coat
        kind,data=render_media(variant,"pass-1-motion")
        with Image.open(BytesIO(data)) as im:assert im.size==(WIDTH*COLS,HEIGHT*6);im.load()
    server=make_server(0,fixture,host="127.0.0.1")
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    fixture.origin="https://127.0.0.1:"+str(server.server_port)
    out=Path("website-acceptance");out.mkdir(exist_ok=True)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            for name,width,height,motion in (("desktop",1440,1000,"no-preference"),("mobile",390,844,"reduce")):
                page=browser.new_page(viewport={"width":width,"height":height},reduced_motion=motion)
                assert page.goto(base+"/visual/cinematic").status==200
                play=page.locator("[data-play]")
                expect(play).to_be_enabled()
                expect(page.locator("[data-reduced]")).to_be_checked(checked=motion=="reduce")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(out/(name+"-cinematic-intro.png")),full_page=True)
                page.locator("[data-next]").click()
                expect(play).to_be_enabled()
                expect(page.locator("[data-stage-title]")).to_have_text("Pass 1")
                if motion=="no-preference":
                    play.click();expect(play).to_have_text("Pause")
                    page.wait_for_timeout(400);play.click()
                    expect(play).to_have_text("Play")
                    value=page.locator("[data-progress]").get_attribute("value")
                    page.wait_for_timeout(300)
                    assert value==page.locator("[data-progress]").get_attribute("value")
                else:
                    expect(page.locator("[data-score-a]")).to_have_text(str(journal["passes"][0]["points_a"]))
                page.screenshot(path=str(out/(name+"-cinematic-pass.png")),full_page=True)
                page.locator("[data-skip]").click()
                expect(page.locator("[data-commentary]")).not_to_contain_text("Preparing")
                expect(page.locator("[data-score-a]")).to_have_text(str(journal["a"]["score"]))
                expect(page.locator("[data-score-b]")).to_have_text(str(journal["b"]["score"]))
                page.screenshot(path=str(out/(name+"-cinematic-final.png")),full_page=True)
                page.close()
            browser.close()
    finally:
        server.shutdown();server.server_close();thread.join()
    print("Browser cinematic media and controls passed")

if __name__=="__main__":main()
