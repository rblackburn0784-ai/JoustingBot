"""Verify public soundtrack files with bounded range GETs."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError
from web_preview.minstrel import load

BASE="https://pub-11fe51c9f4d54957a5ab45913cdd49d1.r2.dev"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def check(path,audio):
    try:
        with build_opener(NoRedirect()).open(Request(BASE+"/"+path,headers={"Range":"bytes=0-63","User-Agent":"GrandLists-Soundtrack-Acceptance/1"}),timeout=15) as r:
            data=r.read(64);kind=r.headers.get_content_type()
            if audio:
                ok=r.status==206 and kind in ("audio/mpeg","audio/mp3") and (data.startswith(b"ID3") or (len(data)>=2 and data[0]==255 and data[1]&224==224))
            else:ok=r.status in (200,206) and kind=="image/webp" and data.startswith(b"RIFF") and data[8:12]==b"WEBP"
            return ok,f"{path}: HTTP {r.status} {kind} {'OK' if ok else 'INVALID'}"
    except HTTPError as e:return False,f"{path}: HTTP {e.code}"
    except Exception as e:return False,f"{path}: {type(e).__name__}"

def main():
    rows=json.loads(Path("assets/music/royal_soundtrack.json").read_text())
    load({"JOUST_MUSIC_BASE_URL":BASE,"JOUST_MUSIC_CATALOGUE":json.dumps(rows)})
    jobs=[(r[k],k=="file") for r in rows for k in ("file","cover")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda job:check(*job),jobs))
    for _,msg in results:print(msg)
    print(f"Verified {sum(ok for ok,_ in results)}/{len(results)} media objects")
    if not all(ok for ok,_ in results):
        alternatives={
            "royal_lists":["the_royal_lists","royal_list","royal-lists"],
            "steeds_of_the_crown":["steeds_of_crown","the_steeds_of_the_crown","steeds_of_the_king"],
            "making_of_a_knight":["the_making_of_a_knight","making_of_knight","the_making_of_knight"],
            "thunder_of_the_lances":["thunder_of_lances","the_thunder_of_the_lances","thunder_of_the_lance","thunder_of_lance"],
        }
        candidates=["tracks/"+name+".mp3" for r in rows if not results[rows.index(r)*2][0] for name in alternatives.get(r["id"],[])]
        with ThreadPoolExecutor(max_workers=4) as pool:
            for ok,message in pool.map(lambda path:check(path,True),candidates):
                if ok:print("ALTERNATE FOUND",message)
        raise SystemExit("Soundtrack paths or content headers need correction")
if __name__=="__main__":main()
