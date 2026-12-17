"use strict";
const $=id=>document.getElementById(id);
const svg={
search:'<circle cx="10.7" cy="10.7" r="6.8"/><path d="m16 16 5 5"/>',
chain:'<path d="M10 13a5 5 0 0 0 7 .5l3-3a5 5 0 1 0-7-7l-1.5 1.5M14 11a5 5 0 0 0-7-.5l-3 3a5 5 0 1 0 7 7L12 19"/>',
back:'<path d="m14 5-7 7 7 7"/>',
help:'<circle cx="12" cy="12" r="9"/><path d="M9.4 9a2.6 2.6 0 1 1 4.4 1.9c-1.2.8-1.8 1-1.8 2.9m0 2.9v.1"/>',
sliders:'<path d="M4 7h10m4 0h2M4 17h3m4 0h9"/><circle cx="16" cy="7" r="2.4"/><circle cx="9" cy="17" r="2.4"/>',
up:'<path d="M12 16V3m-5 5 5-5 5 5M4 14v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5"/>',
down:'<path d="M12 3v13m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
folder:'<path d="M3 7V5a1 1 0 0 1 1-1h6l2 2h8a1 1 0 0 1 1 1v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Zm0 3h18"/>',
refresh:'<path d="M20 10A8 8 0 0 0 6 6L3 9m0-5v5h5m-4 5a8 8 0 0 0 14 4l3-3m0 5v-5h-5"/>',
plus:'<path d="M5 12h14M12 5v14"/>',minus:'<path d="M5 12h14"/>',
stop:'<rect x="5" y="5" width="14" height="14" rx="2" fill="currentColor"/>',
power:'<path d="M12 3v9M6 6a8.5 8.5 0 1 0 12 0"/>',
pencil:'<path d="m4 16-1 5 5-1L21 7a2.7 2.7 0 0 0-4-4L4 16Zm10-10 4 4"/>',
prev:'<path d="M3 11a9 9 0 1 1 2 7m-2-7V6m0 5h5"/><text x="9.3" y="15.8" font-size="10" font-weight="700" stroke="none" fill="currentColor">5</text>',
next:'<path d="M21 11a9 9 0 1 0-2 7m2-7V6m0 5h-5"/><text x="9.3" y="15.8" font-size="10" font-weight="700" stroke="none" fill="currentColor">5</text>',
play:'<path d="M6 3.5Q6 2 7.8 3l13 8q1.5 1 0 2l-13 8Q6 22 6 20.5Z" fill="currentColor" stroke="none"/>',
pause:'<path d="M8 5v14M16 5v14" stroke-width="4"/>',
sound:'<path d="M3 9h4l5-4v14l-5-4H3zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>',
mute:'<path d="M3 9h4l5-4v14l-5-4H3zm13 0 6 6m0-6-6 6"/>',
full:'<path d="M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5"/>',
frame:'<rect x="2" y="5" width="20" height="14" rx="2"/>',
tempo:'<path d="M3 13h4l3-9 4 16 3-10 1 3h3"/>',
lines:'<path d="M4 5h16M4 10h11M4 15h16M4 20h9"/>',
palette:'<path d="m5 17 10-10 3 3L8 20l-5 1 2-4ZM18 2v4m-2-2h4M6 5v6M3 8h6m10 6v5m-2.5-2.5h5"/>',
flag:'<path d="M5 21V4c5-4 8 4 15 0v11c-6 3-10-4-15-1"/>',
undo:'<path d="M4 10h11a6 5 0 0 1 0 10h-4M9 5l-5 5 5 5"/>',
air:'<path d="M3 10v4m4-9v14m5-16v18m5-15v12m4-9v6" stroke-width="2.1"/>',
check:'<path d="m4 12 5 5L20 6"/>',x:'<path d="m6 6 12 12m0-12L6 18"/>',
keys:'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.2M10 9h.2M14 9h.2M18 9h.2M6 12h.2M10 12h.2M14 12h.2M18 12h.2M8 15h8"/>'
};
const icon=n=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round">'+(svg[n]||svg.lines)+'</svg>';
document.querySelectorAll('[data-i]').forEach(e=>e.insertAdjacentHTML('afterbegin',icon(e.dataset.i)));
const escapeHTML=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const time=t=>{t=Math.max(0,Math.floor(t||0));return Math.floor(t/60)+':'+String(t%60).padStart(2,'0')};
const stamp=t=>{let k=Math.max(0,Math.round(t*100));return time(k/100)+'.'+String(k%100).padStart(2,'0')};
const plural=n=>n%100>=11&&n%100<=14?'фраз':n%10===1?'фраза':n%10>=2&&n%10<=4?'фразы':'фраз';
const suffix=s=>s.split('.').pop().toUpperCase();
const media=$('source'), canvas=$('video'), ctx=canvas.getContext('2d'), wave=$('wave'), modal=$('dialog');
let ws={items:[],settings:{},last:{}}, uid='', info=null, doc=null, plan=null, onlyChecks=false, currentFrame=-1, cacheKey=null, trackSeq=0, selectedRows=[], activeKey='', toastTimer, importing=false, changing=false, drag=false, anim=0, manualScroll=0, pendingLoad=false;
const current=()=>ws.items.find(x=>x.id===uid);
const busy=()=>ws.busy||importing||changing;
const tell=(m,bad=false)=>{clearTimeout(toastTimer);$('toast').textContent=m;$('toast').hidden=false;$('toast').classList.toggle('bad',bad);toastTimer=setTimeout(()=>$('toast').hidden=true,bad?7000:3400)};
async function api(path,body){
 const r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'X-Versecut':'local','Content-Type':'application/json'},body:JSON.stringify(body)});
 const d=await r.json();if(!r.ok)throw new Error(d.error||'Ошибка запроса');return d;
}
function click(id,fn){$(id).onclick=async(e)=>{try{await fn(e)}catch(err){tell(err.message,true)}}}
function openBox(title,content,actions,confirm){
 $('dialogTitle').textContent=title;$('fields').innerHTML=content;$('actions').innerHTML=actions||'';$('error').textContent='';
 $('form').onsubmit=async e=>{e.preventDefault();if(!confirm)return;
  const ok=$('actions').querySelector('[type=submit]');if(ok)ok.disabled=true;
  try{if(await confirm()!==false)modal.close()}catch(err){$('error').textContent=err.message}finally{if(ok)ok.disabled=false}};
 if(!modal.open)modal.showModal();
}
const accept=(text='Сохранить')=>'<button class="primary" type="submit">'+text+'</button>';
click('close',()=>modal.close());modal.addEventListener('click',e=>{if(e.target===modal&&!$('close').disabled){const b=modal.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)modal.close()}});
const num=(id,label,val,step='.001')=>'<label>'+label+'<input id="'+id+'" type="number" step="'+step+'" required value="'+Number(val.toFixed(4))+'"></label>';
function updateButtons(){
 const noedit=busy()||pendingLoad;
 for(const id of ['meta','earlier','later','shift','newCue','undo'])$(id).disabled=noedit||!doc||(id==='undo'&&!info?.undo);
 $('saveAs').disabled=!doc;
 $('lyricsImport').disabled=noedit||!current();
 $('autoQueue').disabled=noedit||ws.settings.autoQueue===undefined;
 $('findSong').disabled=noedit;
 if($('firstTrack'))$('firstTrack').disabled=noedit;
 if($('firstJamendo'))$('firstJamendo').disabled=noedit;
 $('runQueue').disabled=noedit||!ws.items.some(item=>!item.demo);
 if($('findLyrics'))$('findLyrics').disabled=noedit;
 for(const id of ['config','export','quit','scan','add','resetStyle'])$(id).disabled=noedit||(id==='export'&&ws.items.length===0);
 for(const e of $('stylePane').querySelectorAll('input,select'))e.disabled=noedit;
 $('download').hidden=!(info?.ready&&!busy());
 for(const id of ['play','prev','next','speed','sound','full'])$(id).disabled=!info;
 $('flags').disabled=!doc;
 $('stop').disabled=ws.stopping;
}
function drawQueue(){
 $('total').textContent=ws.items.length;
 const sc=$('tracks').scrollTop;
 $('tracks').innerHTML=ws.items.map((x,k)=>{
  const active=x.id===uid, showMessage=['working','error','queued','stopped'].includes(x.status);
  const desc=showMessage?x.message:(x.ready?'Готово':(x.demo?'Демо':x.source))+(x.duration?' · '+time(x.duration):' · '+suffix(x.filename))+(x.review&&!x.demo?' · ⚑ '+x.review:'');
  const iconName=x.status==='error'?'flag':x.ready?'check':x.status==='working'||active?'air':x.prepared?'lines':'';
  return '<button class="entry '+(active?'active ':'')+x.status+'" data-id="'+x.id+'" title="'+escapeHTML(x.filename+' · '+desc)+'"><span class="number">'+String(k+1).padStart(2,'0')+'</span><span class="detail"><strong>'+escapeHTML(x.name)+'</strong><small>'+escapeHTML(desc)+'</small></span>'+(iconName?icon(iconName):'')+(x.status==='working'?'<span class="bar" style="width:'+x.progress+'%"></span>':'')+'</button>';
 }).join('');
 $('tracks').scrollTop=sc;
 $('tracks').querySelectorAll('button').forEach(e=>e.onclick=()=>switchTo(e.dataset.id));
 const job=ws.jamendo?.job;
 const running=job?.status==='working'?job:ws.items.find(i=>i.status==='working');
 $('jamendoResult').hidden=!job;
 if(job){
  $('jamendoName').textContent=job.artist+' — '+job.title;
  $('jamendoMessage').textContent=job.message+(job.credit?' · '+job.credit.format:'');
  $('jamendoMessage').classList.toggle('danger',job.status==='error');
  $('jamendoFiles').hidden=job.status!=='done';
  if(job.credit){
   $('jamendoPage').href=job.credit.url;
   $('jamendoLicense').href=job.credit.licenseUrl;
   $('jamendoLicense').textContent=job.credit.license;
  }
 }
 $('progress').hidden=!ws.busy;
 if(ws.busy){
  let n=ws.last.done+ws.last.skipped+ws.last.errors;
  $('progCount').textContent=(ws.stopping?'Остановка…':n+' / '+ws.last.total);
  $('progress').querySelector('.meter div').style.width=(100*n+(running?.progress||0))/Math.max(1,ws.last.total)+'%';
  $('progLabel').textContent=running?.message||'Подготовка';
 }
 $('queueHint').hidden=ws.busy;
 if(!ws.busy&&ws.last.total)$('queueHint').textContent='Готово '+ws.last.done+' · Пропущено '+ws.last.skipped+' · Ошибок '+ws.last.errors;
 else $('queueHint').textContent=ws.settings.autoQueue?'После добавления треков студия найдёт слова в LRCLIB, сверит их с вокалом и сохранит MP4.':'Добавьте треки в Inbox и обновите очередь. Для автосборки нажмите ▶.';
 updateButtons();
}
function applySettings(){
 const v=ws.settings;
 $('autoQueue').checked=!!v.autoQueue;
 ['display','inversion','height','font'].forEach(k=>$(k).value=v[k]);
 $('rate').value=v.fps;$('gaps').checked=v.gaps;
 $('dimensions').innerHTML=icon('frame')+(v.height===1080?'1920 × 1080':'1280 × 720');
 $('fps').textContent=v.fps+' FPS';
}
function label(){
 let item=current();if(!item)return;
 $('song').textContent=doc?.title||item.name;
 $('artist').textContent=doc?.artist||item.filename;
 $('demo').hidden=!item.demo;
 $('bpm').innerHTML=icon('tempo')+(doc?.bpm??info?.info?.bpm??'–')+' BPM';
 const offset=Math.round((doc?.offset||0)*1000);
 $('shift').textContent=(offset>0?'+':'')+offset+' мс';
 $('footText').textContent=doc?(doc.source+' · '+doc.cues.length+' '+plural(doc.cues.length)):(item.vocals?'Есть дорожка вокала':item.filename);
 $('dur').textContent=time(info?.info?.duration);
 const length=info?.info?.duration||0;
 $('wave').setAttribute('aria-valuemax',String(length));
 const n=length>180?6:4;
 $('scale').innerHTML=Array.from({length:n+1},(_,j)=>'<span>'+time(j*length/n)+'</span>').join('');
}
async function refresh(choose=false){
 const old=ws;ws=await api('state');
 $('connection').textContent='Локальная студия';applySettings();
 if(!ws.items.length){
   if(choose||uid||!$('firstTrack')){
    media.pause();media.removeAttribute('src');media.load();uid='';doc=info=plan=null;trackSeq++;
    $('wait').hidden=$('demo').hidden=true;$('song').textContent='Ваше первое видео';
    $('artist').textContent='Добавьте аудиофайл или найдите запись в каталоге';
    $('bpm').textContent='– BPM';$('dur').textContent='0:00';$('shift').textContent='0 мс';
    $('scale').replaceChildren();$('footText').textContent='';$('flags').textContent='Нет разметки';
    $('lyrics').innerHTML='<div class="empty">'+icon('air')+'<h3>С чего начать</h3><p>Откройте запись с компьютера или подключите Jamendo для поиска по исполнителю и названию.</p><button class="primary" id="firstTrack">Добавить файлы</button><button class="secondary" id="firstJamendo">Открыть Jamendo</button></div>';
    click('firstTrack',()=>$('add').click());click('firstJamendo',()=>{$('findSong').click();$('fromJamendo')?.click()});
    drawVideo(0,true);drawWave();
   }
   drawQueue();
   if(old.busy&&!ws.busy&&ws.last.action==='jamendo')tell(ws.jamendo.job.message,!!ws.last.errors);
   return;
 }
 if(choose||!current()){
   await switchTo(current()?.id||ws.items[0]?.id);return;
 }
 const progressChanged=ws.rev!==old.rev&&old.busy;
 const needsView=progressChanged&&ws.last.action!=='jamendo'&&(!ws.busy||!info?.doc&&current().prepared);
 if(needsView)pendingLoad=true;
 drawQueue();
 if(progressChanged){
   if(needsView)await loadView(false);
   if(!ws.busy){
    if(ws.last.action==='jamendo')return tell(ws.jamendo.job.message,!!ws.last.errors);
    const failed=ws.items.find(x=>x.status==='error');
    tell((ws.last.total===1&&failed)?failed.message:(ws.last.stopped?'Очередь остановлена. Обработано ':'Очередь завершена. Обработано ')+ws.last.done+', пропущено '+ws.last.skipped+', ошибок '+ws.last.errors,!!ws.last.errors);
   }
 }
}
async function switchTo(next){
 if(!next||changing)return;
 media.pause();onlyChecks=false;uid=next;doc=info=plan=null;activeKey='';cacheKey='';currentFrame=-1;
 media.src='audio?id='+encodeURIComponent(uid);media.playbackRate=Number($('speed').value);media.load();
 drawQueue();label();drawLyrics();drawVideo(0,true);drawWave();await loadView(true);
}
async function loadView(reset){
 const seq=++trackSeq;
 if(reset)$('wait').hidden=false;
 pendingLoad=true;updateButtons();
 try{
  const data=await api('view?id='+encodeURIComponent(uid));
  if(seq!==trackSeq)return;
  useView(data);
  if(reset){const st=await api('state');if(seq===trackSeq){ws=st;drawQueue()}}
 }catch(err){
  if(seq===trackSeq){tell(err.message,true);drawLyrics(err.message)}
 }finally{
  if(seq===trackSeq){pendingLoad=false;$('wait').hidden=true;updateButtons()}
 }
}
function useView(data){
 info=data;doc=data.doc;plan=data.plan;currentFrame=-1;cacheKey=null;
 label();drawLyrics();drawVideo(media.currentTime||0,true);drawWave();updateButtons();
}
function drawVideo(t,force=false){
 const f=plan?Math.min(plan.frames-1,Math.max(0,Math.floor(t*plan.fps+.0001))):0;
 if(!force&&f===currentFrame)return;
 currentFrame=f;
 let light=false,live=[];
 if(plan){
  light=plan.flips.filter(p=>p<=f).length%2? !plan.light:plan.light;
  live=plan.rows.filter(r=>r[0]<=f&&f<r[1]);
 }else{live=[[0,1,(current()?.name||'VERSECUT').toUpperCase(),'title2',0,260]]}
 const key=light+'|'+live.map(r=>r.join('-')).join('|');
 if(force||key!==cacheKey){
  cacheKey=key;
  ctx.fillStyle=light?'#fff':'#000';ctx.fillRect(0,0,1920,1080);
  ctx.fillStyle=ctx.strokeStyle=light?'#000':'#fff';ctx.textAlign='center';ctx.textBaseline='alphabetic';
  for(const [, ,txt,kind,fam,size] of live){
   ctx.font=size+'px '+(fam?'Oswald':'Bebas')+', Inter, sans-serif';
   const m=ctx.measureText(txt);
   const mid={title:473,artist:762,mark:533,title2:533};
   const y=mid[kind]?mid[kind]+(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2:(kind==='ad'?761:510)+(fam?.398:.35)*size;
   if(kind==='mark'){ctx.lineWidth=Math.round(size*.028);ctx.strokeText(txt,960,y,1710)}
   else ctx.fillText(txt,960,y,1710);
  }
 }
 markLine(t);
}
const wctx=wave.getContext('2d');
function drawWave(){
 const dpr=Math.min(2,window.devicePixelRatio||1),w=wave.clientWidth,h=wave.clientHeight;
 if(!w||!h)return;
 if(wave.width!==Math.round(w*dpr)||wave.height!==Math.round(h*dpr)){wave.width=Math.round(w*dpr);wave.height=Math.round(h*dpr)}
 wctx.setTransform(dpr,0,0,dpr,0,0);wctx.clearRect(0,0,w,h);
 const points=info?.info?.wave||[], pct=(media.currentTime||0)/(info?.info?.duration||1);
 const n=Math.floor(w/3),cursor=pct*w;
 for(let i=0;i<n;i++){
   const ix=Math.floor(i*points.length/n),end=Math.max(ix+1,Math.floor((i+1)*points.length/n));
   let avg=0;for(let j=ix;j<end;j++)avg+=(points[j]||0)**2;
   const val=Math.sqrt(avg/(end-ix))/100;
   const height=Math.max(2,(h-10)*Math.pow(val,2.55));
   wctx.fillStyle=(i*3<cursor)?'#cfff56':'#74777f';wctx.fillRect(i*3+1,Math.round((h-height)/2),1.8,Math.round(height));
 }
 wctx.fillStyle='#d0ff56';wctx.fillRect(Math.max(0,Math.min(w-1,cursor)),0,1.5,h);
 wctx.beginPath();wctx.moveTo(cursor-4,0);wctx.lineTo(cursor+4,0);wctx.lineTo(cursor,6);wctx.fill();
}
function now(){
 const t=media.currentTime||0;$('pos').textContent=time(t);
 wave.setAttribute('aria-valuenow',String(t));drawVideo(t);drawWave();
}
function loop(){now();if(!media.paused)anim=requestAnimationFrame(loop)}
function seek(t){if(!info)return;media.currentTime=Math.min(info.info.duration,Math.max(0,t));currentFrame=-1;manualScroll=0;activeKey='';now()}
async function toggle(){
 if(!info)return;
 if(media.paused){try{await media.play()}catch{tell('Браузер не прочитал аудио. Для предпросмотра используйте MP3, WAV или M4A.',true)}}
 else media.pause()
}
media.onplay=()=>{$('play').innerHTML=icon('pause');cancelAnimationFrame(anim);loop()};
media.onpause=()=>{$('play').innerHTML=icon('play');cancelAnimationFrame(anim);now()};
media.onseeked=now;media.onloadedmetadata=now;
click('play',toggle);click('viewer',toggle);click('prev',()=>seek(media.currentTime-5));click('next',()=>seek(media.currentTime+5));
click('sound',()=>{media.muted=!media.muted;$('sound').innerHTML=icon(media.muted?'mute':'sound')});
click('full',async()=>{if(document.fullscreenElement)await document.exitFullscreen();else if($('viewer').requestFullscreen)await $('viewer').requestFullscreen();else tell('Полноэкранный режим недоступен в этом браузере.')});
$('speed').onchange=()=>media.playbackRate=Number($('speed').value);
function seekX(e){const b=wave.getBoundingClientRect();if(info)seek((e.clientX-b.x)/b.width*info.info.duration)}
wave.onpointerdown=e=>{drag=true;wave.setPointerCapture(e.pointerId);seekX(e)};wave.onpointermove=e=>{if(drag)seekX(e)};wave.onpointerup=wave.onpointercancel=()=>drag=false;
window.addEventListener('resize',drawWave);
function showLyricsImport(mode='search'){
 if(typeof openLyricsImport!=='function')return tell('Закройте студию и откройте Start.command для обновления.',true);
 openLyricsImport(mode);
}
click('lyricsImport',()=>showLyricsImport());
function drawLyrics(problem=''){
 const dest=$('lyrics');
 const count=doc?.cues.filter(c=>c.review).length||0;
 if(!count)onlyChecks=false;
 $('flags').innerHTML=icon(count?'flag':'check')+(count?'Проверить · '+count:(doc?'Без отметок':'Нет разметки'));
 $('flags').className='flag '+(count?'':'clear')+(onlyChecks?' on':'');
 $('flags').title='Показать только сомнительные фразы';
 selectedRows=[];activeKey='';manualScroll=0;
 if(!doc){
  dest.innerHTML='<div class="empty">'+icon('air')+'<h3>'+(problem?'Проверьте файл':'Разметка трека')+'</h3><p>'+escapeHTML(problem||(current()?.status==='error'?current().message:(info?.info?.embedded?'Найден текст в тегах аудиофайла. Сопоставим его с голосом.':'Выберите язык распознавания или добавьте субтитры с тем же именем.')))+'</p><button id="prepare" class="primary" '+(ws.busy?'disabled':'')+'>'+(ws.busy?'В обработке':'Подготовить текст')+'</button></div>';
  click('prepare',()=>startJob([uid],'prepare'));
  if(!ws.busy&&current()?.filename&&!current().demo){
    dest.firstChild.insertAdjacentHTML('beforeend','<button id="findLyrics" class="secondary" type="button" '+(pendingLoad||busy()?'disabled':'')+'>'+icon('search')+'Импорт текста</button>');
    click('findLyrics',()=>showLyricsImport());
  }
  return;
 }
 const list=doc.cues.map((c,i)=>[c,i]).filter(([c])=>!onlyChecks||c.review);
 dest.innerHTML=(doc.notes?.length?'<div class="hint" style="padding:8px 12px 13px;font-size:12px">'+doc.notes.map(escapeHTML).join(' ')+'</div>':'')+list.map(([c,i])=>'<div tabindex="0" role="button" class="cueRow'+(c.ad?' ad':'')+(c.review?' review':'')+'" data-n="'+i+'"><span class="stamp">'+stamp(c.start+doc.offset)+'</span><span class="words">'+(c.ad?'(':'')+escapeHTML(c.text.toUpperCase())+(c.ad?')':'')+'</span><button title="Изменить фразу" aria-label="Изменить фразу" class="icon">'+icon('pencil')+'</button></div>').join('');
 dest.querySelectorAll('.cueRow').forEach(el=>{
  const i=Number(el.dataset.n),c=doc.cues[i];selectedRows.push([el,c,i]);
  el.onclick=()=>{seek(Math.round((c.start+doc.offset)*plan.fps)/plan.fps+.001)};el.ondblclick=()=>editCue(i);
  el.onkeydown=e=>{if(e.key==='Enter')editCue(i)};
  el.querySelector('button').onclick=e=>{e.stopPropagation();editCue(i)};
 });
 markLine(media.currentTime||0);
}
$('lyrics').onwheel=$('lyrics').ontouchstart=()=>manualScroll=Date.now()+3200;
function markLine(t){
 if(!doc)return;
 t+=.5/(plan?.fps||24)-doc.offset;
 const entries=selectedRows.filter(([,c])=>c.start<=t&&t<c.end);
 const k=entries.map(r=>r[2]).join(',');
 if(k===activeKey)return;
 activeKey=k;
 $('lyrics').querySelectorAll('.in').forEach(el=>el.classList.remove('in'));
 entries.forEach(([el])=>el.classList.add('in'));
 if(entries.length&&Date.now()>manualScroll&&$('textPane').hidden===false){
  const dest=$('lyrics'), y=entries[0][0].getBoundingClientRect().top-dest.getBoundingClientRect().top;
  if(y<4||y>dest.clientHeight-75)dest.scrollTop+=y-dest.clientHeight*.32;
 }
}
click('flags',()=>{if(doc?.cues.some(c=>c.review)){onlyChecks=!onlyChecks;drawLyrics();$('lyrics').scrollTop=0}});
function tabs(appearance){
 $('stylePane').hidden=!appearance;$('textPane').hidden=appearance;
 $('textTab').classList.toggle('selected',!appearance);$('styleTab').classList.toggle('selected',appearance);
 activeKey='';markLine(media.currentTime);
}
click('textTab',()=>tabs(false));click('styleTab',()=>tabs(true));
async function save(next,undo=false){
 if(busy())throw new Error('Дождитесь завершения обработки.');
 changing=true;updateButtons();
 try{const view=await api(undo?'undo':'save',{id:uid,doc:next});useView(view);await refresh();tell(undo?'Предыдущая версия восстановлена':'Разметка сохранена')}
 finally{changing=false;updateButtons()}
}
function editCue(index){
 if(!doc||busy())return tell('Остановите очередь перед изменением текста.');
 media.pause();
 const exists=index!==null;
 const start=Math.max(0,Math.min(info.info.duration-.1,media.currentTime-doc.offset));
 const c=exists?doc.cues[index]:{start,end:Math.min(info.info.duration,start+.85),text:'',ad:false,times:[],review:false};
 const fields='<label>Текст фразы<input id="editText" maxlength="180" required value="'+escapeHTML(c.text)+'"></label>'+
 '<div class="row">'+num('editStart','Начало, с',c.start,'any')+num('editEnd','Конец, с',c.end,'any')+'</div>'+
 '<label>Начало слов, с<input id="times" class="timesInput" placeholder="Распределить автоматически" value="'+c.times.join(' ')+'"></label>'+
 '<p>По одному числу на слово. Если поле пустое, время распределится по длине слов.</p>'+
 '<div class="row"><label class="check"><input id="ad" type="checkbox" '+(c.ad?'checked':'')+'>Эдлиб</label><label class="check"><input id="review" type="checkbox" '+(c.review?'checked':'')+'>Проверить</label></div>';
 const actions=(exists?'<button type="button" id="remove" class="delete">Удалить</button><div class="push"></div>':'')+accept();
 openBox(exists?'Изменить фразу':'Новая фраза',fields,actions,async()=>{
  const d=structuredClone(doc);
  const text=$('editText').value.trim().replace(/\s+/g,' '),a=Number($('editStart').value),b=Number($('editEnd').value);
  let times=$('times').value.trim().split(/\s+/).filter(Boolean).map(n=>Number(n.replace(',','.')));
  if(times.length&&times.length!==text.split(' ').length)throw new Error('Число таймкодов не совпадает с количеством слов.');
  if(times.some(v=>!Number.isFinite(v)))throw new Error('Используйте секунды с десятичной точкой.');
  const changed={text,start:a,end:b,times,ad:$('ad').checked,review:$('review').checked};
  if(exists)d.cues[index]=changed;else d.cues.push(changed);
  await save(d);seek(Math.round((a+doc.offset)*plan.fps)/plan.fps+.001);
 });
 const auto=()=>{$('times').value=''};
 $('editStart').oninput=auto;$('editEnd').oninput=auto;
 $('editText').oninput=()=>{if($('editText').value.trim().split(/\s+/).length!==c.times.length)auto()};
 if(exists)$('remove').onclick=async()=>{const d=structuredClone(doc);d.cues.splice(index,1);try{await save(d);modal.close()}catch(err){$('error').textContent=err.message}};
}
click('undo',()=>save(null,true));click('newCue',()=>editCue(null));
function shiftTime(ms){return save({...doc,offset:Math.round((doc.offset+ms/1000)*10000)/10000})}
click('earlier',()=>shiftTime(-50));click('later',()=>shiftTime(50));
function meta(){
 if(!doc)return;
 openBox('Трек и синхронизация','<label>Название<input id="newTitle" value="'+escapeHTML(doc.title)+'"></label><label>Исполнитель<input id="newArtist" value="'+escapeHTML(doc.artist)+'"></label><div class="row">'+num('newBpm','Темп, BPM',doc.bpm,'any')+num('newPhase','Фаза бита, с',doc.phase,'any')+'</div>'+num('newShift','Сдвиг всего текста, мс',doc.offset*1000,'any')+'<p>Положительный сдвиг показывает слова позже. Нулевой темп отключает инверсию.</p>',accept(),()=>save({...doc,title:$('newTitle').value,artist:$('newArtist').value,bpm:+$('newBpm').value,phase:+$('newPhase').value,offset:+$('newShift').value/1000}));
}
click('meta',meta);click('shift',meta);
async function setSettings(changes){
 ws=await api('settings',{...ws.settings,...changes});applySettings();drawQueue();if(current())await loadView(false)
}
for(const k of ['display','inversion','height','rate','font','gaps']){
 $(k).onchange=async()=>{try{await setSettings({[k==='rate'?'fps':k]:k==='gaps'?$(k).checked:['height','rate'].includes(k)?Number($(k).value):$(k).value})}catch(e){tell(e.message,true);applySettings()}};
}
click('resetStyle',()=>setSettings({display:'grow',inversion:'beat',height:1080,fps:24,font:'auto',gaps:true}));
click('config',()=>{
 const v=ws.settings;
 openBox('Распознавание','<label>Модель OpenAI Whisper<select id="model"><option value="tiny">Tiny · пробный прогон</option><option value="base">Base · быстрее</option><option value="small">Small · подробнее</option><option value="turbo">Turbo · требует больше памяти</option></select></label>'+
 '<label>Язык вокала<select id="lang"><option value="auto">Авто · 7 языков</option><option value="en-es">Английский + испанский</option><option value="ru-en">Русский + английский</option><option value="ru">Русский</option><option value="en">Английский</option><option value="es">Испанский</option><option value="de">Немецкий</option><option value="fr">Французский</option><option value="it">Итальянский</option><option value="pt">Португальский</option></select></label>'+
 '<label class="check"><input type="checkbox" id="adlibs">Искать эдлибы для SRT, LRC, TXT</label><label class="check"><input type="checkbox" id="focus">Ослабить повторяющийся бит для анализа</label><p>Для всех новых треков. Аудио остаётся на компьютере. При первом распознавании нужна сеть для загрузки модели.</p><p>LRC или SRT имеют приоритет. Поиск эдлибов дополнительно запускает распознавание. Ручная разметка защищена от автоматической замены. Для отдельного вокала добавьте файл с окончанием <b>.vocals.wav</b>.</p>',accept(),()=>setSettings({model:$('model').value,language:$('lang').value,focus:$('focus').checked,adlibs:$('adlibs').checked}));
 $('model').value=v.model;$('lang').value=v.language;$('focus').checked=v.focus;$('adlibs').checked=v.adlibs;
});
async function startJob(ids,action,regenerate=false,automatic=ws.settings.autoQueue&&!regenerate){
 if(busy())return;
 ws=await api('start',{ids,action,regenerate,automatic});drawQueue();drawLyrics();if(!ws.busy)await loadView(false);
}
click('runQueue',async()=>{
 if(ws.settings.autoQueue===undefined)throw new Error('Перезапустите студию через Start.command.');
 media.pause();
 await startJob(ws.items.filter(item=>!item.demo).map(item=>item.id),'export',false,true);
});
$('autoQueue').onchange=async()=>{
 try{
  const enabled=$('autoQueue').checked;
  await setSettings({autoQueue:enabled});
  tell(enabled?'Новые загрузки запустят сборку всей очереди':'Автосборка при загрузке отключена');
 }catch(err){applySettings();tell(err.message,true)}
};
click('jamendoFolder',()=>api('open',{location:'jamendo'}));
const compactQueue=matchMedia('(max-width:1000px)');
function placeJamendoCard(){
 if(compactQueue.matches)document.querySelector('.workspace').prepend($('jamendoResult'));
 else $('tracks').before($('jamendoResult'));
}
compactQueue.addEventListener('change',placeJamendoCard);
placeJamendoCard();
click('findSong',()=>{
 media.pause();
 let remote=false,editing=false,selected=null,waiting=false;
 const block=e=>{if(waiting)e.preventDefault()};
 const show=(useJamendo,change=false)=>{
  remote=useJamendo;editing=remote&&(change||!ws.jamendo?.connected);
  $('error').textContent='';$('jamendoKey').value='';
  $('fromLibrary').setAttribute('aria-pressed',String(!remote));
  $('fromJamendo').setAttribute('aria-pressed',String(remote));
  $('jamendoSetup').hidden=!editing;$('jamendoKey').required=editing;
  $('cancelJamendoChange').hidden=!ws.jamendo?.connected;
  $('jamendoOptions').hidden=$('jamendoAccount').hidden=!remote||editing;
  $('jamendoTerms').hidden=!remote;$('libraryOptions').hidden=remote;
  $('songIdentity').hidden=editing;
  $('songArtist').required=$('songTitle').required=!editing;
  $('actions').querySelector('button').textContent=editing?'Проверить и сохранить':'Найти и собрать MP4';
  if(remote&&!ws.jamendo)$('error').textContent='Перезапустите Versecut через Start.command, чтобы подключить Jamendo.';
  (editing?$('jamendoKey'):$('songArtist')).focus();
 };
 async function waitForSong(message,fn){
  if(waiting)return false;
  const wait=$('songLoading'),ok=$('actions').querySelector('button');
  wait.textContent=message;wait.hidden=false;$('error').textContent='';
  $('close').disabled=ok.disabled=waiting=true;$('fields').inert=true;
  try{return await fn()}
  finally{
   $('close').disabled=ok.disabled=waiting=false;wait.hidden=true;$('fields').inert=false;
  }
 }
 openBox('Найти трек',$('songDialog').innerHTML,accept(),async()=>{
  if(ws.settings.autoQueue===undefined||remote&&!ws.jamendo)throw new Error('Перезапустите студию через Start.command.');
  if(editing){
   const clientId=$('jamendoKey').value.trim();
   $('jamendoKey').value='';
   await waitForSong('Проверяем Client ID…',async()=>{
    const result=await api('jamendo/connect',{clientId});
    ws.jamendo.connected=result.connected;
   });
   show(true);return false;
  }
  const artist=$('songArtist').value.trim(),title=$('songTitle').value.trim();
  if(!artist||!title)throw new Error('Заполните оба поля.');
  return waitForSong('Ищем запись…',async()=>{
   importing=true;updateButtons();
   try{
    if(remote){
     ws=await api('jamendo/render',{artist,title,trackId:selected});
     drawQueue();tell('Ищем запись в Jamendo');
    }else{
     const found=await api('song',{artist,title});
     ws=found.state;await switchTo(found.selected);tell('Трек найден. Готовим видео');
    }
   }finally{importing=false;updateButtons()}
  });
 });
 modal.addEventListener('cancel',block);
 const keyInput=$('jamendoKey');
 modal.addEventListener('close',()=>{keyInput.value='';modal.removeEventListener('cancel',block)},{once:true});
 $('fromLibrary').onclick=()=>show(false);
 $('fromJamendo').onclick=()=>show(true);
 $('changeJamendo').onclick=()=>show(true,true);
 $('cancelJamendoChange').onclick=()=>show(true);
 $('songIdentity').oninput=()=>{selected=null};
 $('forgetJamendo').onclick=async()=>{
  try{
   await waitForSong('Отключаем Jamendo…',()=>api('jamendo/disconnect',{}));
   ws.jamendo.connected=false;selected=null;$('jamendoList').replaceChildren();$('jamendoList').hidden=true;show(true);
  }catch(err){$('error').textContent=err.message}
 };
 $('browseJamendo').onclick=async()=>{
  const list=$('jamendoList');
  try{
   const data=await waitForSong('Проверяем доступные записи…',()=>api('jamendo/suggestions',{}));
   list.replaceChildren();list.hidden=false;
   if(!data.items.length)list.textContent='Подходящих записей в подборке нет. Попробуйте поиск по названию.';
   for(const item of data.items){
    const row=document.createElement('div'),button=document.createElement('button'),link=document.createElement('a');
    button.type='button';button.textContent=item.artist+' — '+item.title;
    button.onclick=()=>{
     $('songArtist').value=item.artist;$('songTitle').value=item.title;selected=item.id;list.hidden=true;
    };
    link.href=item.url;link.target='_blank';link.rel='noopener noreferrer';link.textContent='Jamendo ↗';
    row.append(button,link);list.append(row);
   }
  }catch(err){$('error').textContent=err.message}
 };
 show(!!ws.jamendo?.connected);
 const archive=$('archiveSong');
 $('archiveChoice').ontoggle=async e=>{
  if(!e.target.open||archive.options.length>1)return;
  try{
   const items=await api('catalogue');
   for(const [title,year,artists] of items){
    const option=new Option(artists[0]+' — '+title+' ('+year+')',title);
    option.dataset.artist=artists[0];archive.add(option);
   }
  }catch{$('error').textContent='Не удалось открыть каталог. Перезапустите студию.'}
 };
 archive.onchange=()=>{
  if(!archive.value)return;
  selected=null;
  $('songTitle').value=archive.value;$('songArtist').value=archive.selectedOptions[0].dataset.artist;
 };
});
click('export',()=>{
 const multi=ws.items.length>1;
 const option=(value,text,sub,on=false)=>'<label class="option"><input type="radio" name="scope" value="'+value+'" '+(on?'checked':'')+'><span><b>'+text+'</b><span class="sub">'+escapeHTML(sub)+'</span></span></label>';
 const one=option('one','Текущий трек',current().filename,true);
 const all=multi?option('all','Вся очередь · '+ws.items.length,'Готовые видео будут пропущены'):'';
 openBox('Экспорт',one+all+'<label>Результат<select id="action"><option value="export">MP4 + SRT + проект</option><option value="prepare">Только разметка для проверки</option></select></label><p>16:9 · '+ws.settings.height+'p · '+ws.settings.fps+' FPS. Готовые файлы появятся в Output. Исправленная версия заменит предыдущий экспорт трека.</p>'+
 (['beat','slow'].includes(ws.settings.inversion)?'<p class="warning">В ролике меняется яркость всего экрана. Для постоянного фона выберите «Оформление».</p>':''),
 accept('Запустить'),()=>startJob(document.querySelector('input[name=scope]:checked').value==='all'?ws.items.map(i=>i.id):[uid],$('action').value,false,ws.settings.autoQueue));
});
click('stop',async()=>{ws=await api('cancel',{});drawQueue();tell('Остановка после текущего фрагмента')});
click('saveAs',()=>{
 openBox('Разметка трека','<a download class="secondary link" href="json?id='+uid+'">Проект .verse.json с таймкодами слов</a><a class="secondary link" download href="srt?id='+uid+'">Субтитры .srt по фразам</a><p>Для повторного импорта положите проект рядом с аудио и сохраните одинаковые имена файлов.</p><button id="rebuild" class="secondary" type="button">Заново прочитать исходники</button>');
 if(info?.imported){
   const original=info.imported;
   const button=document.createElement('button');
   button.type='button';button.className='secondary';
   button.textContent='Скачать импортированный текст '+original.fmt;
   button.onclick=()=>{
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([original.text],{type:'text/plain;charset=UTF-8'}));
    link.download=current().name+original.fmt;
    link.click();setTimeout(()=>URL.revokeObjectURL(link.href),30000);
   };
   $('rebuild').before(button);
 }
 if(!busy()&&!current()?.demo){
   $('fields').insertAdjacentHTML('beforeend','<button class="secondary" type="button" id="paste">Вставить текст или выбрать файл</button>');
   click('paste',()=>{modal.close();showLyricsImport('local')});
 }
 $('rebuild').disabled=busy();$('rebuild').onclick=()=>openBox('Обновить разметку','<p>Текущие правки заменятся разметкой из исходников. Если субтитров нет, локальное распознавание запустится заново.</p>',accept('Обновить'),()=>startJob([uid],'prepare',true));
});
click('download',()=>{const a=document.createElement('a');a.download='';a.href='mp4?id='+uid;a.click()});
click('out',()=>api('open',{location:'out'}));click('openIn',()=>api('open',{location:'in'}));
click('scan',async()=>{ws=await api('scan',{automatic:true});await refresh(true);tell(ws.busy?'Началась сборка очереди':'Очередь обновлена')});
click('add',()=>$('files').click());
async function importFiles(files){
 if(busy()||!files.length)return;
 media.pause();importing=true;updateButtons();
 const errors=[];let success=0;
 try{
  for(const [i,f] of Array.from(files).entries()){
   $('queueHint').textContent='Копирование '+(i+1)+' / '+files.length;
   const r=await fetch('upload?name='+encodeURIComponent(f.name),{method:'POST',headers:{'X-Versecut':'local'},body:f});
   if(!r.ok)errors.push((await r.json()).error);else success++;
  }
  ws=await api('scan',{automatic:success>0});await refresh(true);
  tell('Добавлено файлов — '+success+(ws.busy?'. Собираем видео':'')+(errors.length?'. Пропущено — '+errors.length+'. '+errors[0]:''),!!errors.length);
 }catch(e){tell(e.message,true)}finally{importing=false;$('files').value='';updateButtons()}
}
$('files').onchange=e=>importFiles(e.target.files);
window.ondragover=e=>{e.preventDefault();if(!busy()&&!$('lyricDialog').open)$('overlay').hidden=false};window.ondragleave=e=>{if(!e.relatedTarget)$('overlay').hidden=true};
window.ondrop=e=>{e.preventDefault();$('overlay').hidden=true;if(!$('lyricDialog').open)importFiles(e.dataTransfer.files)};
click('help',()=>openBox('Как начать','<p><b>1. Добавьте треки.</b> С включённой «Автосборкой MP4» перетащите файлы в окно или добавьте их в Inbox и нажмите ↻. Студия найдёт текст, сверит его с вокалом и создаст видео. Через «Найти трек» можно выбрать запись по названию и исполнителю.</p><p><b>2. Для ручного режима</b> выключите автосборку. Откройте «Текст» → «Импорт». Найдите песню, укажите ссылку или вставьте текст. Сверьте длительность и нажмите «Применить». Без таймкодов Versecut сопоставит слова с вокалом через Whisper.</p><p><b>3. Проверьте слова.</b> Нажмите на строку для перехода. Карандаш открывает редактор. Янтарная точка означает, что фразу стоит перепроверить.</p><p><b>4. Откройте папку результатов.</b> После ручной правки используйте «Экспорт». Не закрывайте окно терминала во время обработки.</p><p>Versecut 1.0 · локальный режим</p>'));
click('shortcuts',()=>openBox('Клавиши','<div class="keys"><b>Пробел</b><span>Пуск или пауза</span><b>← / →</b><span>На 5 секунд</span><b>Shift + ← / →</b><span>На один кадр</span><b>F</b><span>Во весь экран</span><b>M</b><span>Звук</span><b>Esc</b><span>Закрыть окно</span></div>'));
document.onkeydown=e=>{
 if(modal.open||$('lyricDialog').open||e.ctrlKey||e.altKey||e.metaKey||e.target.matches('input,select,textarea'))return;
 if(e.code==='Space'){e.preventDefault();toggle()}
 if(e.code==='ArrowLeft'||e.code==='ArrowRight'){e.preventDefault();media.pause();seek(media.currentTime+(e.code==='ArrowLeft'?-1:1)*(e.shiftKey?1/ws.settings.fps:5))}
 if(e.code==='KeyF')$('full').click();
 if(e.code==='KeyM')$('sound').click();
};
let closed=false;
click('quit',()=>openBox('Закрыть студию','<p>Разметка и результаты останутся в папке приложения. Для повторного запуска откройте Start.command.</p>',accept('Закрыть'),async()=>{await api('quit',{});closed=true;media.pause();$('connection').textContent='Студия закрыта';document.querySelector('main').inert=true;tell('Сервер остановлен. Можно закрыть вкладку.')}));
async function poll(){
 if(!closed&&ws.busy&&!importing&&!changing){
  try{await refresh()}catch(e){$('connection').textContent='Нет связи с приложением'}
 }
 if(!closed)setTimeout(poll,1050);
}
async function init(){
 try{
  await Promise.all([document.fonts.load('120px Bebas'),document.fonts.load('120px Oswald')]);
  await refresh(true);poll();
  if(location.hash==='#jamendo'&&!busy()){
   $('findSong').click();$('fromJamendo')?.click();
   history.replaceState(null,'',location.pathname);
  }
 }catch(e){$('connection').textContent='Ошибка запуска';tell(e.message,true)}
}
init();
