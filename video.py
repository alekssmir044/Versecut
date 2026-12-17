"""One frame-accurate plan shared by the preview and offline renderer."""
from functools import lru_cache
import subprocess, itertools, math, tempfile, os, json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from sound import ffmpeg

ROOT=Path(__file__).resolve().parent
FACES=["BebasNeue_400Regular.ttf","Oswald_700Bold.ttf"]
STYLE={"height":1080,"fps":24,"inversion":"beat","display":"grow","font":"auto","gaps":True}
MODES={"height":{720,1080},"fps":{24,30},"inversion":{"beat","slow","dark","light"},
       "display":{"grow","word","phrase"},"font":{"auto","oswald"},"gaps":{True,False}}
def style(p):
    s={**STYLE,**{k:p[k] for k in STYLE if k in p}}
    if any(s[k] not in v for k,v in MODES.items()):raise ValueError("Неверный параметр оформления.")
    return s

@lru_cache(maxsize=96)
def face(family,size):
    return ImageFont.truetype(str(ROOT/"fonts"/FACES[family]),size)

def layout(full,mode,size=306,maxwidth=1680):
    family=int(mode=='oswald' or bool(re.search(r'[\u0400-\u052f]',full)))
    f=face(family,256)
    l,t,r,b=f.getbbox(full,anchor="ls")
    maximum=min(maxwidth*256/max(1,r-l),1.07*size*256/max(b-t,1))
    return family,max(1,math.floor(min(size,maximum)))

def title_safe(doc):
    return doc.get("title","").strip().upper()

def plan(project,params):
    st=style(params)
    fps=st["fps"]
    duration=project["duration"]
    count=max(1,math.ceil(duration*fps-1e-6))
    bpm=project["bpm"]
    tick=60/bpm if bpm else 0
    mode=st["inversion"]
    flips=[]
    if tick and mode in ("beat","slow"):
        length=max(tick,.50)
        div=max(1,math.ceil(.50/tick-1e-7))*(2 if mode=="slow" else 1)
        period=tick*div
        at=project["phase"]%period
        if at<.15: at+=period
        while at<duration:
            flips.append(round(at*fps))
            at+=period
    def index(t):return min(count,max(0,round((t+project['offset'])*fps)))
    rows=[]
    for c in project["cues"]:
        a=index(c["start"]);b=index(c["end"])
        if b<=a:continue
        ad=c["ad"]
        words=c["text"].upper().split()
        typ="ad" if ad else "lead"
        whole=" ".join(words)
        if ad:whole="("+whole+")"
        family,px=layout(whole,st['font'],132 if ad else 306,1500 if ad else 1680)
        times=c["times"]
        if st['display']=="phrase":
            rows.append([a,b,whole,typ,family,px])
            continue
        # Merge unstressed words which would otherwise last a single frame.
        p=0
        while p<len(words):
            q=p+1
            start=index(times[p])
            while q<len(words) and (index(times[q])-start<round(fps*.115)
                     or b-index(times[q])<round(fps*.115)):
                q+=1
            end=index(times[q]) if q<len(words) else b
            text=" ".join(words[p if st["display"]=="word" else 0:q])
            if ad:text="("+text+")"
            if end>start:
                rows.append([start,end,text,typ,family,px])
            p=q
    if not rows: raise ValueError("Все фразы сдвинуты за пределы трека.")
    rows.sort()
    if st['gaps'] and title_safe(project):
        title=title_safe(project)
        artist=project["artist"].strip().upper()
        previous=0
        for a,b,*_ in rows.copy()+[[count,count]]:
            if a-previous>=fps*(.7 if previous==0 else 1.7):
                if previous==0:
                    f,px=layout(title,st["font"],445,1660)
                    u,us=layout(artist or "A",st["font"],73,1620)
                    rows.append([0,a,title,"title",f,px])
                    if artist:rows.append([0,a,artist,"artist",u,us])
                else:
                    f,px=layout(title,st["font"],455,1650)
                    step=max(6,round((tick or .6)*fps))
                    for j,k in enumerate(range(previous,a,step)):
                        rows.append([k,min(a,k+step),title,"mark" if j%2==0 else "title2",f,px])
            previous=max(previous,b)
    rows.sort()
    return dict(fps=fps,frames=count,light=mode=="light",flips=flips,rows=rows)

@lru_cache(maxsize=96)
def glyph(text,family,size,outline):
    f=face(family,size)
    stroke=max(2,round(size*.014)) if outline else int(size>=235 and family==0)
    l,t,r,b=f.getbbox(text,anchor="ls",stroke_width=stroke)
    mask=Image.new("L",(r-l+8,b-t+8))
    ImageDraw.Draw(mask).text((4-l,4-t),text,font=f,anchor="ls",fill=0 if outline else 255,
                              stroke_width=stroke,stroke_fill=255)
    box=mask.getbbox()
    if not box:
        raise ValueError("Шрифт не может показать строку.")
    return mask.crop(box),t+box[1]-4

def draw(rows,light=False,height=1080):
    scale=height/1080
    width=height*16//9
    pic=Image.new("L",(width,height))
    for a,b,txt,typ,family,px in rows:
        size=max(1,round(px*scale))
        bit,top=glyph(txt,family,size,typ=="mark")
        mid={"title":473,"title2":533,"mark":533,"artist":762}
        if typ in mid:
            y=round(mid[typ]*scale-bit.height/2)
        else:
            baseline=round((761 if typ=="ad" else 510)*scale+(.35 if family==0 else .398)*size)
            y=baseline+top
        x=(width-bit.width)//2
        if x<0 or y<0 or y+bit.height>height:raise ValueError("Текст не помещается в кадр.")
        pic.paste(bit,(x,y))
    lut=[round(235-219*x/255 if light else 16+219*x/255) for x in range(256)]
    return pic.point(lut).tobytes()

def framesets(timeline):
    # Values are held until the next layout or palette change. No per-frame rasterisation.
    changes={0:[],timeline["frames"]:[]}
    for row in timeline["rows"]:
        changes.setdefault(row[0],[]).append(row)
        changes.setdefault(row[1],[])
    flips=set(timeline["flips"])
    for f in flips:changes.setdefault(f,[])
    indices=sorted(changes)
    current=[]; light=timeline["light"]
    for i,j in zip(indices,indices[1:]):
        if i in flips:light=not light
        current=[row for row in current if row[1]>i]+changes[i]
        yield i,j,light,current

def render(source,dest,project,params,progress,credit=None):
    st=style(params)
    timeline=plan(project,st)
    fps=timeline['fps']; total=timeline["frames"]
    height=st["height"];width=height*16//9
    args=[ffmpeg(),"-nostdin","-hide_banner","-loglevel","error","-y",
          "-f","rawvideo","-pix_fmt","yuv420p","-s",f"{width}x{height}",
          "-framerate",str(fps),"-i","pipe:0","-protocol_whitelist","file,pipe","-i",str(source),
          "-map","0:v:0","-map","1:a:0","-map_metadata","-1","-map_chapters","-1",
          "-c:v","libx264","-threads","4","-preset","veryfast","-crf","14",
          "-g",str(fps*3),"-pix_fmt","yuv420p","-color_range","tv","-colorspace","bt709",
          "-color_primaries","bt709","-color_trc","bt709","-c:a","aac","-b:a","320k","-ar","48000",
          "-metadata","title="+project["title"],"-metadata","artist="+project["artist"],
          "-movflags","+faststart","-f","mp4",str(dest)]
    if credit:
        args[-1:-1]=["-metadata","comment="+credit]
    uv=b"\x80"*(width*height//2)
    with tempfile.TemporaryFile() as log:
        child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=log)
        try:
            for i,j,light,lines in framesets(timeline):
                frame=draw(lines,light,height)+uv
                for n in range(i,j):
                    if n%12==0: progress(58+int(40*n/total),"Рендер · "+str(round(100*n/total))+"%")
                    child.stdin.write(frame)
            child.stdin.close()
            if child.wait():raise BrokenPipeError()
        except BrokenPipeError:
            child.wait()
            log.seek(0)
            raise RuntimeError("Ошибка FFmpeg. "+log.read().decode("utf8","replace")[-560:])
        finally:
            if child.poll() is None:
                child.kill();child.wait()
            if not child.stdin.closed:
                try:child.stdin.close()
                except BrokenPipeError:pass
    if dest.stat().st_size<1000:raise RuntimeError("FFmpeg вернул пустой файл.")
    progress(99,"Проверка MP4")
    chk=subprocess.run([ffmpeg(),"-nostdin","-v","error","-xerror","-sseof","-1","-i",str(dest),
        "-map","0:v:0","-map","0:a:0","-f","null","-"],capture_output=True)
    if chk.returncode:raise RuntimeError("Проверка видео и звука не прошла. "+chk.stderr.decode("utf8","replace")[-180:])
