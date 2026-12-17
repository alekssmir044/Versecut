"use strict";

// The preview is private to this dialog. Only Apply schedules work on a track.
const openLyricsImport=(()=>{
 const box=$('lyricDialog'), editor=$('lyricContent'), modes=box.querySelectorAll('[data-mode]');
 const drafts=new Map();
 let track,mode,selection,local,seq=0,applying=false;
 function message(text='',style=''){
  const el=$('importStatus');
  el.hidden=!text;el.className=style;el.textContent=text;
 }
 function updateEditor(){
  const value=editor.value.trim();
  const fmt=/^WEBVTT/.test(value)?'VTT':/^\s*\d+:\d+.*?-->/m.test(value)?'SRT':
   /^\s*\[\d+:\d+(?:[.:]\d{1,3})?\]/m.test(value)?'LRC':'TXT';
  const words=fmt==='LRC'&&/<\d+:\d+[^>]*>\S/.test(value);
  $('textKind').textContent=value?fmt+' · '+(words?'По словам':fmt==='TXT'?'Без таймкодов':'По строкам'):'';
  $('importApply').disabled=!value||track.demo||applying;
  $('importApply').lastChild.textContent=doc?'Заменить текст':'Применить';
  const asr=fmt==='TXT'||ws.settings.adlibs;
  $('importExplain').textContent=(mode==='link'?'Проверьте, что текст полный. ':'')+(fmt==='TXT'?'Whisper сопоставит слова с вокалом.':
   asr?'Время из файла. Whisper проверит эдлибы.':'Используем таймкоды из текста.')+
   (doc?' Прежнюю разметку можно вернуть стрелкой отмены.':'');
 }
 function preview(item){
  selection=item;
  $('importEntry').hidden=true;
  $('importPreview').hidden=false;
  $('localActions').hidden=mode!=='local';
  $('selection').hidden=mode==='local';
  $('selectedVersion').textContent=[item.artist,item.title].filter(Boolean).join(' — ')||item.source;
  $('importFilename').textContent=local.filename||'TXT, LRC, SRT, VTT';
  const delta=item.duration&&track.duration?Math.round((item.duration-track.duration)*10)/10:0;
  $('durationNote').hidden=Math.abs(delta)<=2;
  $('durationNote').textContent='Длительность отличается на '+Math.abs(delta)+' с. Проверьте версию трека и синхронизацию.';
  editor.value=item.text;editor.scrollTop=0;updateEditor();
 }
 function setMode(next){
  if(applying)return;
  ++seq;mode=next;selection=null;message();
  for(const btn of modes)btn.setAttribute('aria-pressed',String(btn.dataset.mode===mode));
  $('importSearch').hidden=mode!=='search';
  $('importLink').hidden=mode!=='link';
  $('importMatches').hidden=mode!=='search'||!$('matchList').childElementCount;
  $('importPreview').hidden=true;$('importEntry').hidden=false;
  if(mode==='local')preview(local);
  box.querySelectorAll('button[type=submit],#matchList button').forEach(b=>b.disabled=false);
  if(box.open)(mode==='local'?editor:mode==='link'?$('lookupUrl'):$('lookupTitle')).focus();
 }
 function clearResults(){
  $('importMatches').hidden=true;$('matchList').replaceChildren();
 }
 async function request(path,args,loading,done){
  const ticket=++seq;
  const controls=box.querySelectorAll('button[type=submit],#matchList button');
  controls.forEach(b=>b.disabled=true);message(loading,'loading');
  try{
   const data=await api('lyrics/'+path,{id:track.id,...args});
   if(ticket!==seq||!box.open)return;
   message();done(data);
  }catch(err){
   if(ticket===seq)message(err.message==='Неизвестная команда.'?'Перезапустите студию через Start.command, чтобы включить импорт.':err.message,'danger');
  }finally{
   if(ticket===seq)controls.forEach(b=>b.disabled=false);
  }
 }
 function results({results}){
  clearResults();
  if(!results.length)return message('Совпадений нет. Уточните название, попробуйте ссылку или вставьте текст.');
  $('importMatches').hidden=false;
  $('importCount').textContent=results.length;
  for(const item of results){
   const btn=document.createElement('button');
   btn.type='button';btn.className='match';
   btn.innerHTML='<span class="matchDetails"><strong></strong><small></small></span><span class="matchSync"></span><span class="matchLength"></span>';
   btn.querySelector('strong').textContent=item.title;
   btn.querySelector('small').textContent=[item.artist,item.album].filter(Boolean).join(' · ');
   btn.querySelector('.matchSync').textContent={word:'По словам',line:'По строкам',text:'Текст'}[item.sync];
   btn.querySelector('.matchSync').dataset.sync=item.sync;
   btn.querySelector('.matchLength').textContent=item.duration?time(item.duration):'—';
   btn.title=[item.artist,item.title,item.album].filter(Boolean).join(' · ');
   btn.onclick=()=>request('record',{recordId:item.id},'Получаем текст…',preview);
   $('matchList').append(btn);
  }
 }
 $('importSearch').onsubmit=e=>{
  e.preventDefault();clearResults();
  request('search',{title:$('lookupTitle').value.trim(),artist:$('lookupArtist').value.trim()},'Ищем в LRCLIB…',results);
 };
 $('importLink').onsubmit=e=>{
  e.preventDefault();
  request('url',{url:$('lookupUrl').value.trim()},'Читаем страницу…',data=>{
   if(data.text)return preview(data);
   clearResults();setMode('search');
   $('lookupTitle').value=data.title;$('lookupArtist').value=data.artist||'';
   message('Страница отдала только сведения о песне. Проверьте поля и нажмите «Найти».');
  });
 };
 $('importSearch').oninput=()=>{++seq;message();clearResults();$('importSearch').querySelector('button').disabled=false};
 $('importLink').oninput=()=>{++seq;message();$('importLink').querySelector('button').disabled=false};
 async function readFile(file){
  if(!file||applying)return;
  setMode('local');
  if(!/\.(txt|lrc|vtt|srt)$/i.test(file.name))return message('Выберите TXT, LRC, SRT или VTT. Проекты JSON добавляются вместе с аудио в очередь.','danger');
  if(file.size>2_000_000)return message('Выберите файл меньше 2 МБ.','danger');
  const ticket=++seq;
  try{
   const bytes=await file.arrayBuffer();
   if(ticket!==seq||!box.open)return;
   const head=new Uint8Array(bytes,0,Math.min(2,bytes.byteLength));
   const encoding=head[0]===255&&head[1]===254?'utf-16le':head[0]===254&&head[1]===255?'utf-16be':'utf-8';
   let text;
   try{text=new TextDecoder(encoding,{fatal:true}).decode(bytes)}
   catch{text=new TextDecoder('windows-1251').decode(bytes)}
   if(!text.trim()||text.includes('\0')||text.length>500000)throw new Error('Выберите непустой текстовый файл до 500 000 символов.');
   local={text,source:'Файл',filename:file.name,hint:'.'+file.name.split('.').pop().toLowerCase()};
   drafts.set(track.id,local);preview(local);
  }catch(err){message(err.message,'danger')}
 }
 $('pickText').onclick=()=>$('localLyrics').click();
 $('localLyrics').onchange=e=>{readFile(e.target.files[0]);e.target.value=''};
 box.ondragover=e=>e.preventDefault();
 box.ondrop=e=>{
  if(e.dataTransfer.files.length){e.preventDefault();readFile(e.dataTransfer.files[0])}
 };
 editor.oninput=()=>{
  message();updateEditor();
  if(mode==='local'){
   local.text=editor.value;
   local.hint='';
   if(!local.text){local.source='Вставка';local.hint='';local.filename='';$('importFilename').textContent='TXT, LRC, SRT, VTT'}
   drafts.set(track.id,local);
  }
 };
 $('importApply').onclick=async()=>{
  if(applying||!selection||track.demo||busy()||track.id!==uid)return;
  const data={id:track.id,text:editor.value,source:selection.source,hint:selection.hint||''};
  applying=true;updateEditor();$('importClose').disabled=true;editor.readOnly=true;
  try{
   ws=await api('lyrics/import',data);
   drafts.set(track.id,{...data,submitted:true,filename:selection.filename||''});
   box.close();drawQueue();drawLyrics();
   if(!ws.busy){
    await loadView(false);
    if(current()?.status==='error')tell(current().message,true);
    else tell('Текст применён');
   }else tell('Готовим разметку для трека');
  }catch(err){if(box.open)message(err.message,'danger');else tell(err.message,true)}
  finally{applying=false;$('importClose').disabled=false;editor.readOnly=false;updateEditor()}
 };
 for(const button of modes)button.onclick=()=>setMode(button.dataset.mode);
 $('importBack').onclick=()=>setMode(mode);
 $('importClose').onclick=()=>box.close();
 box.oncancel=e=>{if(applying)e.preventDefault()};
 box.onclose=()=>{++seq;clearResults();editor.value='';selection=null};
 return (initial='search')=>{
  if(busy()||pendingLoad||!current())return;
  media.pause();
  track={...current(),duration:info?.info?.duration||0};
  if(drafts.get(uid)?.submitted&&track.status!=='error'&&track.status!=='stopped')drafts.delete(uid);
  local=drafts.get(uid)||{...info?.imported,text:info?.imported?.text||'',source:info?.imported?.source||'Вставка'};
  $('lookupArtist').value=doc?.artist||info?.lookup?.artist||'';
  $('lookupTitle').value=doc?.title||info?.lookup?.title||track.name;
  $('lookupUrl').value='';
  $('importTrack').textContent=track.filename;
  $('importDuration').textContent=track.duration?time(track.duration):'';
  $('importDemo').hidden=!track.demo;
  box.showModal();setMode(initial);
 };
})();
