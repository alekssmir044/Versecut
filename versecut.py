#!/usr/bin/env python3
import argparse, contextlib, json, sys, os, secrets, mimetypes, shutil, re, subprocess, threading, webbrowser, urllib.parse
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
from studio import HOME, VERSION, PRESET, Workspace, TEXT, EXTS, settings, key, norm, video, lyrics, dump, sound
import lyric_import, jamendo

def browse(path):
    if sys.platform=="darwin":subprocess.Popen(["open",str(path)])
    elif os.name=="nt":os.startfile(str(path))
    else:subprocess.Popen(["xdg-open",str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

class Handler(BaseHTTPRequestHandler):
    server_version="Versecut"
    def log_message(self,*args):pass
    def headers_for(self,mime,length,code=200,extra=None):
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(length))
        self.send_header("Cache-Control","private, no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'self'; form-action 'none'")
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers()
    def reply(self,p,code=200):
        body=dump(p).encode()
        self.headers_for("application/json; charset=utf-8",len(body),code)
        if self.command!="HEAD":self.wfile.write(body)
    def send_path(self,path,download=False):
        if not path.is_file() or path.is_symlink():return self.reply({"error":"Файл не найден."},404)
        mime=({".js":"text/javascript",".srt":"text/plain; charset=utf-8",".m4a":"audio/mp4",
               ".mp3":"audio/mpeg",".flac":"audio/flac",".ttf":"font/ttf"}).get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        size=path.stat().st_size
        first,last=0,size-1
        code=200;h={"Accept-Ranges":"bytes"}
        if download:h["Content-Disposition"]="attachment; filename*=UTF-8''"+urllib.parse.quote(path.name)
        rng=re.fullmatch(r"bytes=(\d*)-(\d*)",self.headers.get("Range",""))
        if rng and (rng[1] or rng[2]):
            if rng[1]:first=int(rng[1]);last=min(last,int(rng[2])) if rng[2] else last
            elif rng[2]:first=max(0,size-int(rng[2]))
            if first>last:
                self.headers_for(mime,0,416,{"Content-Range":f"bytes */{size}"});return
            h["Content-Range"]=f"bytes {first}-{last}/{size}"
            code=206
        self.headers_for(mime,last-first+1,code,h)
        if self.command!="HEAD":
            with path.open("rb") as f:
                f.seek(first)
                left=last+1-first
                while left>0:
                    chunk=f.read(min(131072,left))
                    if not chunk:break
                    self.wfile.write(chunk);left-=len(chunk)
    def upload(self,ws,query):
        name=norm(query.get("name",[""])[0])
        if not name or len(name.encode())>250 or name.startswith(".") or "/" in name or "\\" in name or any(ord(c)<32 for c in name):
            raise ValueError("Недопустимое имя файла.")
        if not key(name).endswith(EXTS+TEXT):raise ValueError("Формат не поддерживается.")
        size=int(self.headers["Content-Length"])
        if not 0<size<=2**31:raise ValueError("Ожидается файл до 2 ГБ.")
        with ws.lock:
            ws.writable()
            base=ws.folder
            owner=query.get("track",[""])[0]
            if owner:
                track=ws.track(owner)
                if track.demo or track.text or name!=track.label+".txt" or not track.audio.resolve().is_relative_to(ws.folder):
                    raise ValueError("Выберите собственный трек без текста.")
                base=track.audio.parent
            target=base/name
            if any(key(x.name)==key(name) for x in base.iterdir()):
                raise ValueError(name+" уже есть в Inbox. Копия пропущена.")
            tmp=base/(".incoming-"+secrets.token_hex(12))
            try:
                with tmp.open('xb') as out:
                    while size>0:
                        data=self.rfile.read(min(512*1024,size))
                        if not data:raise ValueError("Загрузка прервана.")
                        out.write(data);size-=len(data)
                try:os.link(tmp,target)
                except FileExistsError:raise ValueError("Файл уже есть в Inbox.")
                except OSError:
                    with target.open("xb") as dst, tmp.open("rb") as src:shutil.copyfileobj(src,dst)
            finally:tmp.unlink(missing_ok=True)
        self.reply({"ok":True})
    def route(self):
        address=f"127.0.0.1:{self.server.server_port}"
        url=urllib.parse.urlsplit(self.path)
        prefix=self.server.prefix
        if (self.headers.get("Host")!=address or not url.path.startswith(prefix)
            or (self.headers.get("Origin") not in (None,"http://"+address))
            or self.headers.get("Sec-Fetch-Site")=="cross-site"):
            return self.reply({"error":"Нет доступа."},403)
        path=url.path[len(prefix):]
        query=urllib.parse.parse_qs(url.query)
        ws=self.server.ws
        if self.command in ("GET","HEAD"):
            if path in ("","index.html","style.css","app.js","import.js","icon.svg"):
                return self.send_path(HOME/"web"/(path or "index.html"))
            if path.startswith('fonts/') and re.fullmatch(r"fonts/[\w-]+\.ttf",path):
                return self.send_path(HOME/path)
            if path=='state':return self.reply(ws.describe())
            if path=="jamendo/mp4":
                video_path=ws.jamendo_mp4
                if not video_path:return self.reply({"error":"Нет готового видео Jamendo."},404)
                return self.send_path(video_path,True)
            if path=='catalogue':
                from recordings import catalogue
                return self.reply(sorted([row[:3] for row in catalogue().values()],key=lambda row:row[2][0].casefold()))
            if path in ('view','audio','mp4','srt','json'):
                uid=query.get("id",[""])[0]
                t=ws.track(uid)
                if path=="view":return self.reply(ws.inspect(uid))
                if path=="audio":return self.send_path(t.audio)
                if path=="mp4":return self.send_path(t.product(".mp4"),True)
                project=ws.inspect(uid)['doc']
                if not project:raise ValueError("Сначала подготовьте текст.")
                payload=("\ufeff"+lyrics.make_srt(project) if path=="srt" else json.dumps(project,ensure_ascii=False,indent=2)).encode()
                suffix='.srt' if path=='srt' else '.verse.json'
                self.headers_for("application/octet-stream",len(payload),extra={"Content-Disposition":"attachment; filename*=UTF-8''"+urllib.parse.quote(t.label+suffix)})
                if self.command!='HEAD':self.wfile.write(payload)
                return
        else:
            if self.headers.get("X-Versecut")!="local":return self.reply({"error":"Ошибка сеанса."},403)
            if path=="upload":return self.upload(ws,query)
            length=int(self.headers.get("Content-Length",0))
            if path.startswith("jamendo/") and length>4096:raise ValueError("Слишком большой запрос Jamendo.")
            if length<0 or length>16_000_000:raise ValueError("Слишком большой проект.")
            data=json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(data,dict):raise ValueError("Нужен объект JSON.")
            uid=data.get('id')
            if path=="jamendo/connect":
                ws.writable()
                jamendo.connect(data.get("clientId"))
                return self.reply({"connected":True})
            if path=="jamendo/disconnect":
                ws.writable()
                jamendo.disconnect()
                return self.reply({"connected":False})
            if path=="jamendo/suggestions":
                return self.reply({"items":jamendo.suggestions()})
            if path=="jamendo/render":
                return self.reply(ws.start_jamendo(data.get("artist"),data.get("title"),data.get("trackId")))
            if path=="lyrics/search":
                duration=ws.track(uid).info()["duration"]
                return self.reply(dict(results=lyric_import.search(data.get("title"),data.get("artist"),duration)))
            elif path=="lyrics/record":return self.reply(lyric_import.record(data.get("recordId")))
            elif path=="lyrics/url":return self.reply(lyric_import.from_url(data.get("url")))
            elif path=="lyrics/import":
                ws.import_lyrics(uid,data.get("text"),data.get("source"),data.get("hint"))
            elif path=="song":
                return self.reply(ws.by_name(data.get("title"),data.get("artist")))
            elif path=="start":
                ws.start(data["ids"],data["action"],regenerate=bool(data.get("regenerate")),
                         automatic=bool(data.get("automatic")) and not data.get("regenerate"))
            elif path=="cancel":ws.cancel.set()
            elif path=="scan":ws.scan(bool(data.get("automatic")))
            elif path=="save":return self.reply(ws.edit(uid,data["doc"]))
            elif path=="undo":return self.reply(ws.edit(uid,None,True))
            elif path=="settings":ws.configure(data)
            elif path=="open":
                folder=ws.folder if data.get('location')=='in' else ws.out
                if data.get('location')=='jamendo' and ws.jamendo_mp4:folder=ws.jamendo_mp4.parent
                if uid and ws.track(uid).dst.is_dir():folder=ws.track(uid).dst
                browse(folder)
            elif path=='quit':
                ws.writable()
                self.reply({'ok':True})
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            else:return self.reply({"error":"Неизвестная команда."},404)
            return self.reply(ws.describe())
        self.reply({"error":"Не найдено."},404)
    def serve(self):
        try:self.route()
        except (ConnectionResetError,BrokenPipeError):pass
        except Exception as exc:self.reply({"error":str(exc) or type(exc).__name__},400)
    do_GET=do_POST=do_HEAD=serve

def main():
    arg=argparse.ArgumentParser(prog="Versecut",description="Локальная сборка lyric-видео")
    arg.add_argument('command',nargs='?',choices=['studio','batch'],default='studio')
    arg.add_argument('--input',type=Path,default=HOME/'Inbox')
    arg.add_argument('--output',type=Path,default=HOME/'Output')
    arg.add_argument('--port',type=int,default=0)
    arg.add_argument('--no-browser',action='store_true')
    arg.add_argument('--force',action='store_true',help="Пересобрать готовые MP4")
    arg.add_argument('--prepare',action='store_true',help="Сделать только разметку")
    arg.add_argument('--auto',action=argparse.BooleanOptionalAction,default=None,
                     help="Искать текст и синхронизировать с вокалом для всех треков")
    arg.add_argument('--model',choices=['tiny','base','small','turbo'])
    arg.add_argument('--language',choices=['auto','en','ru','es','en-es','ru-en','pt','de','fr','it'])
    arg.add_argument('--height',choices=[720,1080],type=int)
    arg.add_argument('--fps',choices=[24,30],type=int)
    arg.add_argument('--inversion',choices=['beat','slow','dark','light'])
    arg.add_argument('--display',choices=['grow','phrase','word'])
    arg.add_argument('--focus',action='store_true',default=None)
    arg.add_argument('--adlibs',action='store_true',default=None)
    arg.add_argument('--version',action='version',version=VERSION)
    opts=arg.parse_args()
    if opts.input.resolve()==opts.output.resolve():arg.error("Папки должны отличаться.")
    if not opts.input.is_dir() and opts.input!=HOME/'Inbox':arg.error("Входная папка не найдена.")
    ws=Workspace(opts.input,opts.output,example=opts.command=='studio')
    supplied={k:v for k,v in vars(opts).items() if k in PRESET and v is not None}
    if supplied:ws.options=settings({**ws.options,**supplied})
    if opts.command=='batch':
        if not ws.tracks:arg.error("Добавьте аудио в папку Inbox.")
        r=ws.start(list(ws.tracks),"prepare" if opts.prepare else "export",opts.force,True,
                   automatic=ws.options["autoQueue"] if opts.auto is None else opts.auto)
        print(f"Готово {r['done']} · пропущено {r['skipped']} · ошибок {r['errors']}")
        return int(bool(r['errors']))
    with ThreadingHTTPServer(("127.0.0.1",opts.port),Handler) as srv:
        srv.ws=ws;srv.prefix="/"+secrets.token_urlsafe(24)+"/"
        url=f"http://127.0.0.1:{srv.server_port}{srv.prefix}"
        print("Versecut "+VERSION+"\n"+url+"\nОставьте это окно открытым. Для остановки нажмите Ctrl+C.",flush=True)
        if not opts.no_browser:webbrowser.open(url)
        try:srv.serve_forever()
        except KeyboardInterrupt:pass
        finally:ws.cancel.set()
    return 0

if __name__=="__main__":sys.exit(main())
