/* One decoded sheet at a time. No client-side combat or reward requests. */
document.querySelectorAll("[data-cinematic]").forEach(root=>{
  const q=s=>root.querySelector(s), stages=JSON.parse(root.dataset.stages);
  const w=Number(root.dataset.width), h=Number(root.dataset.height), cols=Number(root.dataset.cols);
  const canvas=q("canvas"), ctx=canvas.getContext("2d"), reduced=q("[data-reduced]");
  if(!ctx)return;
  const preference=matchMedia("(prefers-reduced-motion: reduce)");
  reduced.checked=preference.matches;
  let stage=0, elapsed=0, last=null, running=false, loaded=null, raf=0, generation=0, loading=false;
  const play=q("[data-play]"), progress=q("[data-progress]"), commentary=q("[data-commentary]");
  q(".cinematic-controls").hidden=false; q(".cinematic-chapters").hidden=false;
  if(!root.requestFullscreen)q("[data-full]").hidden=true;
  function status(text){if(commentary.textContent!==text)commentary.textContent=text;}
  function score(pair){q("[data-score-a]").textContent=pair[0];q("[data-score-b]").textContent=pair[1];}
  function stop(){running=false;cancelAnimationFrame(raf);last=null;play.textContent="Play";}
  function duration(){return reduced.checked&&stages[stage].frames.length>1?1400:stages[stage].frames.reduce((a,b)=>a+b,0);}
  function draw(){
    if(!loaded)return;
    const s=stages[stage];let n=0,t=elapsed;
    while(n<s.frames.length-1&&t>=s.frames[n]){t-=s.frames[n];n++;}
    const motion=s.frames.length>1&&!reduced.checked;
    ctx.clearRect(0,0,w,h);
    if(motion)ctx.drawImage(loaded,n%cols*w,Math.floor(n/cols)*h,w,h,0,0,w,h);
    else ctx.drawImage(loaded,0,0,w,h);
    const outcome=reduced.checked||n>=s.outcome;
    score(outcome?s.after:s.before);
    status(outcome?s.commentary:(s.phases?.[n]||s.title));
    progress.value=duration()?Math.min(1,elapsed/duration()):1;
  }
  function tick(now){
    if(!running)return;
    if(last!==null)elapsed+=Math.min(250,now-last);
    last=now;draw();
    if(elapsed>=duration()){
      if(stage===stages.length-1){stop();return;}
      load(stage+1,true);return;
    }
    raf=requestAnimationFrame(tick);
  }
  function start(){if(!loaded||loading)return;if(stage===stages.length-1){stop();return;}running=true;last=null;play.textContent="Pause";raf=requestAnimationFrame(tick);}
  function load(index,autoplay=false){
    stop();const ticket=++generation;stage=Math.max(0,Math.min(stages.length-1,index));elapsed=0;loaded=null;loading=true;
    const s=stages[stage];q("[data-stage-title]").textContent=s.title;q("[data-chapter]").value=String(stage);
    q("[data-prev]").disabled=stage===0;q("[data-next]").disabled=stage===stages.length-1;
    play.disabled=true;progress.value=0;score(s.before);ctx.clearRect(0,0,w,h);status("Preparing the arena artwork…");
    const img=new Image();img.onload=()=>{
      if(ticket!==generation)return;
      loaded=img;loading=false;play.disabled=stage===stages.length-1;draw();
      if(autoplay)start();
    };
    img.onerror=()=>{
      if(ticket!==generation)return;
      loading=false;loaded=null;play.disabled=false;play.textContent="Retry";
      status("Artwork unavailable or renderer busy. Retry, choose another chapter, or read the recorded result below.");
    };
    img.src=reduced.checked?s.still:s.motion;
  }
  play.addEventListener("click",()=>{if(running){stop();return;}if(!loaded){load(stage,true);return;}start();});
  q("[data-prev]").addEventListener("click",()=>load(stage-1));
  q("[data-next]").addEventListener("click",()=>load(stage+1));
  q("[data-restart]").addEventListener("click",()=>load(0,!reduced.checked));
  q("[data-skip]").addEventListener("click",()=>load(stages.length-1));
  q("[data-chapter]").addEventListener("change",e=>load(Number(e.target.value)));
  reduced.addEventListener("change",()=>load(stage));
  const preferenceChanged=e=>{reduced.checked=e.matches;load(stage);};
  preference.addEventListener?.("change",preferenceChanged);
  q("[data-full]").addEventListener("click",async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await root.requestFullscreen();}catch{status("Full screen is unavailable on this device.");}});
  const visibilityChanged=()=>{if(document.hidden)stop();};
  document.addEventListener("visibilitychange",visibilityChanged);
  document.addEventListener("realm:leave",()=>{stop();generation++;loaded=null;document.removeEventListener("visibilitychange",visibilityChanged);preference.removeEventListener?.("change",preferenceChanged);},{once:true});
  load(0,false);
});
