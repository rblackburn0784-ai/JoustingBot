/* Keep the single audio element mounted while the server renders each chamber.
   No client-side gameplay, cached private pages, automatic POST retries, or
   authentication bypass. Native navigation remains available without scripts. */
(()=>{
  const radio=document.querySelector("[data-minstrel]");
  if(!radio)return;
  const allowedScripts=new Set(["/static/knight.js","/static/stable.js","/static/cinematic.js"]);
  const eligible=url=>url.origin===location.origin&&!url.search&&!url.hash&&(url.pathname==="/hall"||url.pathname.startsWith("/hall/")||url.pathname==="/account");
  let busy=false;
  const notice=document.createElement("div");notice.className="chamber-request-status";notice.setAttribute("role","status");notice.hidden=true;
  document.body.append(notice);
  function show(message){notice.textContent=message;notice.hidden=!message;}
  function currentMain(){return document.querySelector("main#main");}
  function fullGet(url){location.assign(url.href);}
  async function swap(url,options={},mode="push"){
    if(busy)return;
    busy=true;show("Entering chamber…");currentMain()?.setAttribute("aria-busy","true");
    const post=options.method==="POST";
    try{
      const response=await fetch(url.href,{...options,credentials:"same-origin",cache:"no-store",redirect:"follow"});
      const target=new URL(response.url||url.href,location.href);
      if(target.origin!==location.origin)throw Error("Unexpected destination");
      if(!eligible(target)){
        // Login expiry or another auth boundary: leave the private shell.
        // Only a safe GET redirect is followed; a POST is never repeated.
        if(!post||response.redirected){fullGet(target);return;}
        throw Error("Unrecognised action response");
      }
      if(!response.headers.get("Content-Type")?.includes("text/html")){
        if(!post){fullGet(target);return;}
        throw Error("Action response unavailable");
      }
      const html=await response.text();
      const doc=new DOMParser().parseFromString(html,"text/html");
      const next=doc.querySelector("main#main");
      const header=doc.querySelector(".masthead"),footer=doc.querySelector("footer");
      if(!next||!header||!footer||!doc.querySelector("[data-minstrel]")){
        if(!post||response.redirected){fullGet(target);return;}
        throw Error("Action response unavailable");
      }
      // Only known first-party page initializers may execute in the mounted
      // document. The music and navigation scripts are deliberately untouched.
      const scripts=[...next.querySelectorAll("script")].map(s=>s.getAttribute("src")).filter(s=>allowedScripts.has(s));
      next.querySelectorAll("script").forEach(s=>s.remove());
      document.dispatchEvent(new Event("realm:leave"));
      currentMain().replaceWith(document.importNode(next,true));
      document.querySelector(".masthead").replaceWith(document.importNode(header,true));
      document.querySelector("footer").replaceWith(document.importNode(footer,true));
      document.title=doc.title;
      // Never add a POST receipt URL to browser history; it cannot be replayed.
      // Successful PRG redirects are ordinary GET locations.
      if(mode==="push"&&(!post||response.redirected)&&target.href!==location.href)history.pushState({realm:true},"",target.href);
      for(const src of new Set(scripts)){
        await new Promise(resolve=>{
          const script=document.createElement("script");script.src=src;script.onload=()=>{script.remove();resolve();};script.onerror=()=>{script.remove();show("A page control failed to load. Refresh if needed.");resolve();};
          document.body.append(script);
        });
      }
      window.scrollTo(0,0);
      const main=currentMain();main.setAttribute("tabindex","-1");main.focus({preventScroll:true});
      if(response.status>=500)show("The realm is temporarily unavailable.");else show("");
    }catch{
      if(!post){fullGet(url);return;}
      // An interrupted mutation may already have committed. Never retry it
      // automatically or allow a second click while the first is in flight.
      show("The action response could not be received. Check your current record before retrying.");
    }finally{busy=false;currentMain()?.removeAttribute("aria-busy");}
  }
  document.addEventListener("click",e=>{
    const a=e.target.closest?.("a[href]");
    if(!a||e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||a.hasAttribute("download")||a.target&&a.target!=="_self")return;
    const url=new URL(a.href,location.href);
    if(!eligible(url))return;
    e.preventDefault();if(!busy)swap(url);
  });
  document.addEventListener("submit",e=>{
    const form=e.target;
    if(e.defaultPrevented||!(form instanceof HTMLFormElement)||form.method.toLowerCase()!=="post"||form.target&&form.target!=="_self")return;
    const url=new URL(form.action,location.href);
    if(!eligible(url)||form.enctype!=="application/x-www-form-urlencoded")return;
    e.preventDefault();if(busy)return;
    const fields=new FormData(form,e.submitter||undefined);
    if([...fields.values()].some(v=>typeof v!=="string")){show("This form requires normal navigation.");return;}
    swap(url,{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams(fields).toString()});
  });
  window.addEventListener("popstate",()=>{
    const url=new URL(location.href);
    if(busy||!eligible(url)){location.reload();return;}
    swap(url,{},"pop");
  });
})();
