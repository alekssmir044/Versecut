"""Local workspace and resumable single-worker batch engine."""
from pathlib import Path
from dataclasses import dataclass
import subprocess, json, threading, re, os, sys, copy, time, uuid, hashlib, unicodedata, traceback, contextlib, tempfile
from collections import Counter
import sound, lyrics, video, metadata, lyric_import, auto_lyrics
import jamendo

HOME=Path(__file__).resolve().parent
EXTS=('.mp3','.flac','.wav','.m4a','.aac','.opus','.ogg','.aiff','.aif','.mp4','.webm')
TEXT=('.verse.json','.lrc','.srt','.vtt','.json','.txt')
PRESET=dict(**video.STYLE,model="small",language="auto",focus=False,adlibs=False,autoQueue=True)
VERSION="1.0.0"
def settings(data):
    value={**PRESET,**{k:v for k,v in data.items() if k in PRESET}}
    video.style(value)
    if value['model'] not in ('small','base','tiny','turbo') or value['language'] not in ('auto','en','es','ru','fr','de','pt','it','en-es','ru-en'):
        raise ValueError("Укажите модель и язык.")
    value['focus']=bool(value.get('focus'))
    value['adlibs']=bool(value.get('adlibs'))
    value['autoQueue']=bool(value.get('autoQueue'))
    return value

def norm(s):return unicodedata.normalize("NFC",s)
def key(s):return norm(s).casefold()
def write(p,data):
    p.parent.mkdir(exist_ok=True,parents=True)
    tmp=p.parent/(".tmp-"+uuid.uuid4().hex)
    try:
        tmp.write_text(data,encoding="utf8")
        os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)

def dump(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':'))
def obj(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
def store(p,data):write(p,dump(data)+"\n")
def sha(x):return hashlib.sha256(x.encode()).hexdigest()
def fstat(p):return f"{p.name}/{p.stat().st_mtime_ns}/{p.stat().st_size}" if p else ""
def names(stem):
    stem=re.sub(r"^\s*\d{1,3}[.)]\s+", "",norm(stem))
    stem=re.sub(r"^\d{1,3}\s+[–—-]\s+(?=.+\s+[–—-]\s+)", "",stem)
    a=re.split(r"\s+[–—-]\s+",stem,maxsplit=1)
    return (a[1],a[0]) if len(a)==2 else (a[0],"")
def pretty(p):
    s=re.sub(r'[\x00-\x1f\\/:*?"<>|]+','_',norm(p))[:82].strip(". ")
    return s or 'Untitled'

@dataclass
class Track:
    audio: Path
    text: Path|None
    vocal: Path|None
    output: Path
    demo: bool=False
    jamendo_asset: jamendo.Asset|None=None

    @property
    def uid(self):return sha(norm(str(self.audio.absolute())))[:16]
    @property
    def cache(self):return self.output/".work"/self.uid
    @property
    def sign(self):return sha("|".join(fstat(p) for p in (self.audio,self.text,self.vocal)))
    @property
    def label(self):
        if self.jamendo_asset:
            c=self.jamendo_asset.credit
            return pretty(c["artist"]+" - "+c["title"])[:50]+" · Jamendo"
        return norm(self.audio.stem)
    @property
    def typ(self):
        if not self.text:return ''
        return next(k for k in TEXT if key(self.text.name).endswith(k))
    @property
    def dst(self):return self.output/(pretty(self.label)+" · "+self.uid[:6])
    def product(self,ext):return self.dst/(pretty(self.label)+ext)
    @property
    def embedded(self):
        return metadata.read(self.audio,fstat(self.audio))
    def identity(self):
        if self.jamendo_asset:
            return {k:self.jamendo_asset.credit[k] for k in ("title","artist")}
        title,artist=names(self.label)
        tags=self.embedded
        return dict(title=tags.get('title') or title,artist=tags.get('artist') or artist)
    @property
    def needs_asr(self):
        if self.typ:return self.typ==".txt"
        tag=self.embedded
        return not (tag.get('sync') or tag.get("timed"))
    def uses_asr(self,params):
        return self.needs_asr or (params['adlibs'] and self.typ in (".srt",".lrc",".vtt"))
    def signature(self,params):
        return (self.recognition_key(params) if self.uses_asr(params) else "sidecar")+("-ad" if self.typ and params["adlibs"] else "")
    def info(self):
        tag=sha("wave2"+fstat(self.audio))
        p=self.cache/"audio.json"
        if p.exists():
            m=obj(p)
            if m.get("hash")==tag:return m
        x=sound.decode(self.audio)
        m=sound.analyse(x);m["hash"]=tag
        store(p,m)
        return m
    def saved(self):
        p=self.cache/"current.json"
        if p.exists():
            r=obj(p)
            if r["sign"]==self.sign:return r
        return None
    def same(self,saved,params):
        if saved and saved.get('auto') and not saved['manual']:
            return saved.get('alignment')==self.alignment_key(params)
        return saved and (saved['manual'] or saved.get('asr')==self.signature(params))
    def alignment_key(self,params):
        return sha(dump(["vocal-sync-1",self.recognition_key(params),params['adlibs']]))
    def recognition_key(self,params):
        return sha(dump([fstat(self.audio),fstat(self.vocal),params['model'],params['language'],params['focus'],VERSION,"window24"]))
    def update(self,doc,params,manual=False,remember_old=True,incoming=None,auto=None):
        doc=lyrics.normalise(doc,self.info()['duration'])
        path=self.cache/"current.json"
        if remember_old and path.exists():
            write(self.cache/"previous.json",path.read_text(encoding="utf8"))
        saved=dict(sign=self.sign,project=doc,manual=manual,asr=self.signature(params))
        if incoming:saved["imported"]=incoming
        if auto:saved.update(auto=auto,alignment=self.alignment_key(params))
        store(path,saved)
        return doc
    def restore(self):
        path=self.cache/"previous.json"
        if not path.exists():raise ValueError("Нет сохранённой предыдущей версии.")
        older=obj(path)
        if older["sign"]!=self.sign:raise ValueError("Исходные файлы изменились.")
        current=self.cache/"current.json"
        existing=obj(current)
        store(current,older);store(path,existing)
        return older['project']
    def recognise(self,params,notify,regenerate,info,doc):
        dur=info['duration']
        location=self.cache/("asr-"+self.recognition_key(params)[:18]+".json")
        if not regenerate and location.exists():
            words=obj(location)
        else:
            notify(5,"Подготовка вокала")
            x=sound.decode(self.vocal or self.audio,True)
            if abs(len(x)/sound.SR-dur)>.35:
                raise ValueError("Вокальная дорожка и исходный микс должны совпадать по длине и старту.")
            if params['focus'] and not self.vocal:
                x=sound.emphasise(x,info["bpm"])
            words=sound.transcribe(x,params['model'],params['language'],notify)
            store(location,words)
        ws,blocked=lyrics.scrub_repeats(words)
        if blocked:doc["notes"].append("Убраны длинные зацикленные повторы распознавания. Проверьте повторяющиеся фразы и проигрыши.")
        return ws
    def get(self,params,notify,regenerate=False,incoming=None):
        previous=self.saved()
        if not incoming and not regenerate and self.same(previous,params):
            return previous['project']
        notify(2,"Анализ аудио")
        info=self.info();dur=info["duration"]
        tags=self.embedded
        doc=dict(**self.identity(),bpm=info["bpm"],phase=info["phase"],notes=[],offset=0)
        typ=incoming["fmt"] if incoming else self.typ
        if incoming and previous:
            for k in ("title","artist","bpm","phase","offset"):
                doc[k]=previous["project"][k]
        if not incoming and self.text and self.text.stat().st_size>16_000_000:
            raise ValueError("Слишком большой файл субтитров.")
        if not typ and tags.get("sync"):
            stamps=sorted(tags['sync'])
            entries=[]
            for i,(ms,words) in enumerate(stamps):
                a=ms/1000
                b=min(dur,stamps[i+1][0]/1000 if i+1<len(stamps) else a+1.2)
                if b-a>=.04:entries.extend(lyrics.split_row(lyrics.cue(words,a,b)))
            doc.update(source="Встроенные таймкоды ID3",cues=entries)
        elif not typ and tags.get("timed"):
            doc.update(source="Встроенный LRC",cues=lyrics.from_timed(tags['lyrics'],".lrc",dur))
        elif typ in (".verse.json",".json"):
            note=obj(self.text)
            if "cues" in note:
                doc.update(note)
                if not self.demo:doc["source"]="Разметка JSON"
            elif 'segments' in note:
                words=[w for seg in note["segments"] for w in seg.get("words",[])]
                if words:
                    ws,n=lyrics.scrub_repeats(words)
                    doc.update(source="Whisper JSON",cues=lyrics.asr_cues(ws,dur))
                else:
                    rows=[]
                    for seg in note["segments"]:
                        rows+=lyrics.split_row(lyrics.cue(seg["text"],float(seg["start"]),float(seg["end"])))
                    doc.update(source="JSON · по строкам",cues=rows)
            else:raise ValueError("Нужен проект Versecut или JSON с сегментами Whisper.")
        elif typ in (".srt",".vtt",".lrc"):
            notify(12,"Чтение субтитров")
            lines=incoming["text"] if incoming else self.text.read_text(encoding='utf-8-sig')
            doc.update(source=typ[1:].upper(),cues=lyrics.from_timed(lines,typ,dur))
            if typ!='.lrc' or not re.search(r'<\d+:\d+[^>]*>\S',lines):
                doc["notes"].append("Исходные таймкоды заданы по строкам. Время слов внутри строк рассчитано приблизительно.")
        else:
            ws=self.recognise(params,notify,regenerate,info,doc)
            if typ==".txt" or tags.get("lyrics"):
                if incoming:text=incoming["text"]
                else:text=self.text.read_text(encoding='utf-8-sig') if typ==".txt" else tags["lyrics"]
                origin="TXT" if typ==".txt" else "Текст из тегов"
                try:
                    aligned,match=lyrics.align_text(text,ws,dur)
                    doc.update(cues=aligned,source=origin+" + Whisper")
                    doc["notes"].append(f"Совпало слов с исходным текстом — {match}%. Остальные таймкоды рассчитаны по соседним словам.")
                except ValueError:
                    if typ==".txt":raise
                    doc["notes"].append("Встроенный текст не совпал с записью. Использовано только распознавание.")
            if 'cues' not in doc:
                doc.update(cues=lyrics.asr_cues(ws,dur),source="Whisper "+params['model'])
            rows=doc['cues']
            quiet=[(a,b) for a,b in zip([0]+[row["end"] for row in rows],[row["start"] for row in rows]+[dur]) if b-a>=7.]
            if quiet:
                doc["notes"].append("Без текста более 7 с — "+", ".join(f"{a:.0f}–{b:.0f} с" for a,b in quiet[:6])+".")
            doc['notes'].append("Проверьте начало, проигрыши, быстрые фразы и подпевки. Распознавание может пропустить или добавить слова.")
        if params["adlibs"] and typ in (".srt",".lrc",".vtt",".txt"):
            if typ!=".txt":ws=self.recognise(params,notify,regenerate,info,doc)
            old=len(doc['cues'])
            doc['cues']=lyrics.fill_adlibs(doc['cues'],ws,dur)
            doc["notes"].append("Кандидаты в эдлибы для проверки — "+str(len(doc['cues'])-old)+".")
        if not doc['bpm']:doc['notes'].append("Не удалось уверенно определить темп. Укажите BPM вручную для смены фона.")
        if not doc.get('cues'):raise ValueError("Разметка пустая. Проверьте язык или добавьте SRT/LRC.")
        if incoming:
            doc["source"]=incoming["source"]+" · "+doc["source"]
            doc=lyrics.normalise(doc,dur)
            video.plan(doc,params)
        notify(56,"Сохранение разметки")
        return self.update(doc,params,manual=bool(incoming),incoming=incoming)
    def result_key(self,doc,params):
        return sha(dump([VERSION,self.sign,doc,video.style(params)]))
    def ready(self,doc,params):
        receipt=self.cache/"export.json"
        if not receipt.exists():return False
        info=obj(receipt)
        return info.get("id")==self.result_key(doc,params) and all(
            self.product(ext).is_file() and fstat(self.product(ext))==stamp for ext,stamp in info['files'].items())
    def export(self,doc,params,notify,force=False):
        if not force and self.ready(doc,params):return "Пропущен · уже готов"
        self.dst.mkdir(parents=True,exist_ok=True)
        tmp=self.dst/(".render-"+uuid.uuid4().hex+".mp4")
        target=self.product(".mp4")
        before=self.sign
        try:
            if self.jamendo_asset:
                video.render(self.audio,tmp,doc,params,notify,credit=self.jamendo_asset.attribution())
            else:video.render(self.audio,tmp,doc,params,notify)
            if self.sign!=before:raise ValueError("Исходники изменились во время рендера.")
            write(self.product(".srt"),"\ufeff"+lyrics.make_srt(doc))
            write(self.product(".verse.json"),json.dumps(doc,indent=2,ensure_ascii=False)+"\n")
            os.replace(tmp,target)
            store(self.cache/"export.json",dict(id=self.result_key(doc,params),
                files={ext:fstat(self.product(ext)) for ext in (".mp4",".srt",".verse.json")}))
        finally:tmp.unlink(missing_ok=True)
        return "Готово"

def discover(root,out,demo=False):
    if not root.is_dir():return []
    tracks=[]
    for base,dirs,fn in os.walk(root):
        parent=Path(base)
        dirs[:]=[d for d in dirs if not d.startswith('.') and d!='__MACOSX'
                 and not (parent/d).is_symlink() and (parent/d).resolve()!=out.resolve()]
        paths=[parent/f for f in sorted(fn) if not f.startswith('.') and not (parent/f).is_symlink()]
        table={key(p.name):p for p in paths}
        for p in paths:
            if key(p.suffix) not in EXTS or key(p.stem).endswith('.vocals'):continue
            stem=key(p.stem)
            side=next((table[stem+t] for t in TEXT if stem+t in table),None)
            vocal=next((table[stem+'.vocals'+t] for t in EXTS if stem+'.vocals'+t in table),None)
            tracks.append(Track(p,side,vocal,out,demo))
    return sorted(tracks,key=lambda t:key(t.label))

class Stopped(Exception):
    pass

class Workspace:
    def __init__(self,folder,out,example=True):
        self.folder=folder.resolve();self.out=out.resolve()
        self.folder.mkdir(parents=True,exist_ok=True);self.out.mkdir(exist_ok=True,parents=True)
        self.lock=threading.RLock()
        self.example=example
        self.config=self.out/".work"/"prefs.json"
        self.options=settings(obj(self.config) if self.config.exists() else {})
        self.tracks={}
        self.busy=False;self.cancel=threading.Event()
        self.jobs={};self.last={};self.inc=0
        self.jamendo_job=None
        self.jamendo_mp4=None
        self.refresh()
    def writable(self):
        if self.busy:raise ValueError("Дождитесь завершения очереди или остановите её.")
    def refresh(self):
        with self.lock:
            self.writable()
            a=discover(self.folder,self.out)
            if self.example and not a:a=discover(HOME/"Example",self.out,True)
            self.tracks={t.uid:t for t in a}
            self.inc+=1
    def scan(self,automatic=False):
        with self.lock:
            self.refresh()
            self.jobs.clear()
            ids=[t.uid for t in self.tracks.values() if not t.demo]
            if automatic and ids and self.options['autoQueue']:
                self.start(ids,"export",automatic=True)
    def by_name(self,title,artist):
        import recordings
        t=recordings.find(self,title,artist)
        with self.lock:
            self.start([t.uid],"export",automatic=True)
            return dict(selected=t.uid,state=self.describe())
    def start_jamendo(self,artist,title,track_id=None):
        with self.lock:
            self.writable()
            if not jamendo.configured():raise ValueError("Сначала подключите Jamendo.")
            artist,title=lyric_import.label(artist),lyric_import.label(title)
            if not artist or not title:raise ValueError("Введите название и исполнителя.")
            self.busy=True
            self.cancel.clear()
            self.jobs.clear()
            self.jamendo_mp4=None
            self.last=dict(total=1,done=0,skipped=0,errors=0,action="jamendo")
            self.jamendo_job=dict(status="working",artist=artist,title=title,message="Поиск в Jamendo",progress=0)
            self.inc+=1
            threading.Thread(target=self._run_jamendo,args=(artist,title,track_id),daemon=True).start()
            return self.describe()
    def _run_jamendo(self,artist,title,track_id):
        def notify(progress,message):
            if self.cancel.is_set():raise Stopped()
            with self.lock:self.jamendo_job.update(progress=progress,message=message)
        result=None
        try:
            result,credit=jamendo.render(self.out,self.options,artist,title,track_id,notify)
            fields=dict(status="done",credit=credit,message="Видео готово",progress=100)
            category="done"
        except Stopped:
            fields,category=dict(status="stopped",message="Сборка остановлена"),"stopped"
        except (ValueError,RuntimeError) as exc:
            fields,category=dict(status="error",message=str(exc)[:350]),"errors"
        except Exception:
            fields,category=dict(status="error",message="Сборка Jamendo прервана. Проверьте сеть и свободное место."),"errors"
        with self.lock:
            self.jamendo_job.update(fields)
            self.jamendo_mp4=result
            self.last[category]=1
            self.busy=False
            self.inc+=1
    def track(self,uid):
        if uid not in self.tracks:raise ValueError("Выберите трек.")
        return self.tracks[uid]
    def configure(self,config):
        with self.lock:
            self.writable()
            self.options=settings(config)
            self.jobs.clear()
            store(self.config,self.options)
            self.inc+=1
    def describe(self):
        with self.lock:
            entries=[]
            for t in self.tracks.values():
                current=self.jobs.get(t.uid)
                c=dict(id=t.uid,name=t.label,filename=norm(t.audio.name),demo=t.demo,
                       source=t.typ[1:].upper() or "Аудио",side=t.typ,vocals=bool(t.vocal),
                       status="pending",progress=0,message="В очереди",ready=False,prepared=False,review=0)
                try:
                    d=t.cache/"summary.json"
                    fields={}
                    if d.is_file():
                        fields=obj(d)
                        if fields.get('sign')==t.sign:c.update(fields["data"])
                    elif t.demo:c.update(source="Демо",message="Ручная разметка")
                    if c['prepared']:c.update(status='review' if c['review'] else 'prepared',message="Размечен")
                    matches=c['ready'] and (fields.get("alignment")==t.alignment_key(self.options) if fields.get("alignment")
                             else fields.get("asr")==t.signature(self.options))
                    if c['ready'] and t.product(".mp4").is_file() and fields.get("style")==video.style(self.options) and (fields.get("manual") or matches):
                        c.update(status="done",message="Готово",progress=100)
                    else:c['ready']=False
                except (OSError,ValueError,KeyError):pass
                if current:c.update(current)
                entries.append(c)
            return dict(items=entries,busy=self.busy,rev=self.inc,last=self.last,settings=self.options,
                        jamendo=dict(connected=jamendo.configured(),job=copy.deepcopy(self.jamendo_job)),
                        stopping=self.cancel.is_set() and self.busy)
    def summary(self,t,doc):
        data=dict(prepared=True,source=doc['source'],duration=doc['duration'],
                  ready=t.ready(doc,self.options),review=sum(c['review'] for c in doc['cues']))
        saved=t.saved() or {}
        store(t.cache/"summary.json",dict(data=data,sign=t.sign,style=video.style(self.options),manual=saved.get("manual"),
                                          alignment=saved.get("alignment"),asr=t.signature(self.options)))
    def inspect(self,uid):
        t=self.track(uid)
        saved=t.saved()
        if not saved and not self.busy and not t.uses_asr(self.options):
            with self.lock:
                self.writable()
                doc=t.get(self.options,lambda *a:None)
                self.summary(t,doc)
        elif saved:doc=saved['project']
        else:doc=None
        info=t.info()
        if t.typ=="" and doc is None and t.embedded.get("lyrics"):info["embedded"]=True
        return dict(info=info,doc=doc,lookup=t.identity(),imported=(saved or {}).get("imported"),
                    plan=video.plan(doc,self.options) if doc else None,
                    ready=bool(doc and (not saved or t.same(saved,self.options)) and t.ready(doc,self.options)),undo=(t.cache/"previous.json").exists())
    def edit(self,uid,doc,restore=False):
        with self.lock:
            self.writable()
            t=self.track(uid)
            if restore:d=t.restore()
            else:
                d=lyrics.normalise(doc,t.info()['duration'])
                video.plan(d,self.options)
                d=t.update(d,self.options,True,incoming=(t.saved() or {}).get("imported"))
            self.summary(t,d)
            self.jobs.pop(uid,None)
            self.inc+=1
            return self.inspect(uid)
    def import_lyrics(self,uid,text,source="",hint="",sync=False):
        incoming=lyric_import.prepare(text,source,hint)
        return self.start([uid],"prepare",sync=sync,incoming=incoming)
    def start(self,ids,action,force=False,sync=False,regenerate=False,incoming=None,automatic=False):
        with self.lock:
            self.writable()
            if action not in ("prepare","export"):raise ValueError("Неверная команда.")
            todo=[self.track(i) for i in dict.fromkeys(ids)]
            if not todo:raise ValueError("Добавьте хотя бы один трек.")
            if incoming and (len(todo)!=1 or todo[0].demo or action!="prepare"):
                raise ValueError("Для импорта выберите свой трек в очереди.")
            self.busy=True;self.cancel.clear();self.inc+=1
            self.jobs={t.uid:dict(status="queued",message="Ожидает",progress=0) for t in todo}
            self.last=dict(total=len(todo),done=0,skipped=0,errors=0,action=action,automatic=automatic)
        args=(todo,action,force,regenerate,sync,incoming,automatic)
        if sync:return self.run(*args)
        threading.Thread(target=self.run,args=args,daemon=True).start()
    def run(self,todo,action,force,regenerate,sync,incoming=None,automatic=False):
        report=[]
        try:
            for i,t in enumerate(todo):
                if self.cancel.is_set():break
                def notify(n,s):
                    if self.cancel.is_set():raise Stopped()
                    with self.lock:self.jobs[t.uid]=dict(progress=n,status="working",message=s)
                if sync:print(f"[{i+1}/{len(todo)}] {t.audio.name}",flush=True)
                start=time.monotonic()
                try:
                    notify(1,"Загрузка")
                    if automatic:
                        doc=auto_lyrics.build(t,self.options,notify,force=force)
                    else:doc=t.get(self.options,notify,regenerate,incoming)
                    self.summary(t,doc)
                    msg=t.export(doc,self.options,notify,force) if action=="export" else "Размечен"
                    self.summary(t,doc)
                    state="done" if action=="export" else "prepared"
                    category="skipped" if msg.startswith("Пропущен") else "done"
                except Stopped:
                    state,msg,category="stopped","Остановлено","stopped"
                except Exception as exc:
                    msg=str(exc) or type(exc).__name__
                    state,category="error","errors"
                    if sync:traceback.print_exc()
                with self.lock:
                    self.jobs[t.uid]=dict(status=state,message=msg,progress=100 if state in ('prepared','done') else 0)
                    self.last[category]=self.last.get(category,0)+1
                    self.inc+=1
                if sync:print("  "+msg,flush=True)
                entry=dict(file=norm(t.audio.name),status=state,message=msg,seconds=round(time.monotonic()-start,2))
                if category in ("skipped","done"):
                    entry.update(source=doc["source"],phrases=len(doc["cues"]),sync=(t.saved() or {}).get("auto"))
                report.append(entry)
                store(self.out/"batch-report.json",report)
        finally:
            with self.lock:
                self.jobs={k:v for k,v in self.jobs.items() if v["status"] not in ("queued","working")}
                self.busy=False;self.inc+=1
        return self.last
