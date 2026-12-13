/* Same-tab soundtrack preferences and playhead; no gameplay requests. */
document.querySelectorAll("[data-minstrel]").forEach(root=>{
  const q=s=>root.querySelector(s), tracks=JSON.parse(root.dataset.tracks);
  if(!tracks.length)return;
  const audio=q("audio"), play=q("[data-play]"), select=q("[data-track]"), seek=q("[data-seek]");
  const volume=q("[data-volume]"), mute=q("[data-mute]"), shuffle=q("[data-shuffle]"), repeat=q("[data-repeat]");
  const cover=q("[data-cover]"), fallback=q("[data-art-fallback]"), message=q("[data-music-status]");
  const key="grand-lists-minstrel-v2";
  let saved={};try{saved=JSON.parse(sessionStorage.getItem(key)||"{}")||{};}catch{}
  const clamp=(n,min,max,d)=>Number.isFinite(n)?Math.min(max,Math.max(min,n)):d;
  let index=Math.max(0,tracks.findIndex(t=>t.id===saved.id)), want=false, departing=false, signingOut=false, blocked=false, generation=0;
  let pendingTime=clamp(saved.time,0,86400,0);
  const fresh=Number.isFinite(saved.at)&&Date.now()-saved.at>=0&&Date.now()-saved.at<900000;
  if(!fresh||!tracks.some(t=>t.id===saved.id))pendingTime=0;
  volume.value=String(clamp(saved.volume,0,1,.30));audio.volume=Number(volume.value);audio.muted=saved.muted===true;
  shuffle.setAttribute("aria-pressed",String(saved.shuffle===true));
  repeat.value=["all","one","off"].includes(saved.repeat)?saved.repeat:"all";
  for(const t of tracks){const o=document.createElement("option");o.value=t.id;o.textContent=t.title;select.append(o);}
  function status(s){message.textContent=s;}
  function clock(t){if(!Number.isFinite(t))return "—";t=Math.max(0,Math.floor(t));return Math.floor(t/60)+":"+String(t%60).padStart(2,"0");}
  function state(){
    if(signingOut||departing)return;
    try{sessionStorage.setItem(key,JSON.stringify({id:tracks[index].id,time:pendingTime??audio.currentTime??0,
      playing:want,volume:Number(volume.value),muted:audio.muted,shuffle:shuffle.getAttribute("aria-pressed")==="true",
      repeat:repeat.value,expanded:!q(".minstrel-ledger").hidden,at:Date.now()}));}catch{}
  }
  function controls(){play.textContent=want&&!blocked?"Pause":"Play";play.setAttribute("aria-label",want&&!blocked?"Pause music":"Play music");mute.textContent=audio.muted?"Unmute":"Mute";mute.setAttribute("aria-pressed",String(audio.muted));}
  function progress(){
    const duration=audio.duration;seek.disabled=!Number.isFinite(duration)||duration<=0;
    seek.max=String(seek.disabled?1:duration);if(!seek.disabled)seek.value=String(pendingTime??audio.currentTime);
    q("[data-elapsed]").textContent=clock(pendingTime??audio.currentTime);q("[data-duration]").textContent=clock(duration);
  }
  function expanded(open){q(".minstrel-ledger").hidden=!open;q("[data-expand]").setAttribute("aria-expanded",String(open));root.classList.toggle("is-open",open);}
  function volumeLabel(){q("[data-volume-label]").textContent=Math.round(Number(volume.value)*100)+"%";}
  async function start(){
    const ticket=++generation;want=true;blocked=false;status("");controls();state();
    try{await audio.play();}
    catch(err){if(ticket!==generation||departing||!want||err.name==="AbortError")return;
      blocked=err.name==="NotAllowedError";want=blocked;controls();
      status(blocked?"Music ready — tap Play or enter a chamber.":"Music unavailable — retry Play.");state();}
  }
  function load(n,autoplay=false,time=0){
    generation++;blocked=false;want=autoplay;audio.pause();index=(n+tracks.length)%tracks.length;
    pendingTime=time>0?time:null;const t=tracks[index];select.value=t.id;q("[data-song]").textContent=t.title;
    q("[data-title]").textContent=t.title;q("[data-artist]").textContent=t.artist;
    cover.hidden=true;fallback.hidden=false;cover.removeAttribute("src");
    if(t.cover){cover.src=t.cover;cover.alt=t.title+" cover artwork";}
    audio.src=t.src;audio.preload="none";controls();progress();status("");state();
    if(autoplay)start();
  }
  function next(auto=false){
    if(auto&&repeat.value==="one"){audio.currentTime=0;start();return;}
    if(auto&&index===tracks.length-1&&repeat.value==="off"){want=false;controls();state();return;}
    if(shuffle.getAttribute("aria-pressed")==="true"&&tracks.length>1){
      let n=Math.floor(Math.random()*(tracks.length-1));if(n>=index)n++;load(n,auto||want);return;
    }
    load(index+1,auto||want);
  }
  cover.addEventListener("load",()=>{if(cover.naturalWidth){cover.hidden=false;fallback.hidden=true;}});
  cover.addEventListener("error",()=>{cover.hidden=true;fallback.hidden=false;});
  function applySeek(target){
    pendingTime=target;
    try{audio.currentTime=target;if(!audio.seeking)pendingTime=null;}
    catch{status("Seeking is unavailable for this track.");pendingTime=null;}
    progress();state();
  }
  audio.addEventListener("loadedmetadata",()=>{if(pendingTime!==null)applySeek(Math.min(pendingTime,Math.max(0,audio.duration-.1)));progress();state();});
  audio.addEventListener("seeked",()=>{pendingTime=null;progress();state();});
  audio.addEventListener("timeupdate",()=>{progress();state();});
  audio.addEventListener("playing",()=>{if(!want){audio.pause();return;}blocked=false;controls();status("");state();});
  audio.addEventListener("pause",()=>{controls();});
  audio.addEventListener("ended",()=>{if(want&&audio.ended&&!departing&&!signingOut)next(true);});
  audio.addEventListener("error",()=>{generation++;blocked=false;want=false;controls();status("This track is unavailable. Choose another or retry Play.");state();});
  play.addEventListener("click",()=>{if(!want||blocked){if(audio.error){const t=audio.currentTime;load(index,true,t);}else start();}else{generation++;blocked=false;want=false;audio.pause();controls();state();}});
  q("[data-prev]").addEventListener("click",()=>load(index-1,want));
  q("[data-next]").addEventListener("click",()=>next());
  q("[data-expand]").addEventListener("click",()=>{expanded(q(".minstrel-ledger").hidden);state();});
  q("[data-close]").addEventListener("click",()=>{expanded(false);q("[data-expand]").focus();state();});
  root.addEventListener("keydown",e=>{if(e.key==="Escape"&&!q(".minstrel-ledger").hidden){expanded(false);q("[data-expand]").focus();state();}});
  select.addEventListener("change",()=>load(tracks.findIndex(t=>t.id===select.value),want));
  seek.addEventListener("input",()=>{if(!seek.disabled){applySeek(Number(seek.value));}});
  volume.addEventListener("input",()=>{audio.volume=Number(volume.value);volumeLabel();state();});
  mute.addEventListener("click",()=>{audio.muted=!audio.muted;controls();state();});
  shuffle.addEventListener("click",()=>{shuffle.setAttribute("aria-pressed",String(shuffle.getAttribute("aria-pressed")!=="true"));state();});
  repeat.addEventListener("change",state);
  document.addEventListener("submit",e=>{if(e.target.getAttribute("action")==="/logout"){signingOut=true;generation++;want=false;blocked=false;audio.pause();try{sessionStorage.removeItem(key);}catch{}}});
  window.addEventListener("pagehide",()=>{state();departing=true;generation++;audio.pause();});
  window.addEventListener("pageshow",e=>{if(e.persisted){departing=false;want=false;blocked=false;controls();state();}});
  // Autoplay with sound is browser-dependent. Retry only a blocked automatic
  // start on a real interaction, never after the rider explicitly pauses.
  document.addEventListener("click",e=>{
    if(!blocked||!want||!e.isTrusted||root.contains(e.target)||e.target.closest('form[action="/logout"]'))return;
    start();
  },true);
  expanded(false);volumeLabel();root.hidden=false;
  document.body.classList.add("has-minstrel");
  load(index,saved.playing!==false,pendingTime);
});
