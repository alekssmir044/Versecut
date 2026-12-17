"""All timestamps in a .verse.json project are seconds, before the global offset."""
from bisect import bisect_left
import difflib
import html
import json
import re
import math
import unicodedata
import numpy as np

def finite(x):
    v=float(x)
    if not math.isfinite(v):
        raise ValueError("Время должно быть числом.")
    return v

def clean(s):
    return " ".join(unicodedata.normalize("NFC",str(s)).split())

def token(x):
    return "".join(c for c in x.casefold() if c.isalnum())

def distribute(words,start,end):
    weights=np.array([.4+max(1,len(token(w)))**.59 for w in words])
    return [round(float(x),4) for x in start+np.r_[0.,np.cumsum(weights)[:-1]]/sum(weights)*(end-start)]

def cue(text,start,end,times=None,ad=False,review=False):
    text=clean(text)
    words=text.split()
    if not words: raise ValueError("Пустая строка.")
    if times is None or len(times)!=len(words):
        times=distribute(words,start,end)
    return dict(text=text,start=round(start,4),end=round(end,4),times=times,
                ad=bool(ad),review=bool(review))

def normalise(project,duration):
    bpm=finite(project.get('bpm',0))
    if bpm and not 30<=bpm<=320:
        raise ValueError("Укажите темп от 30 до 320 BPM или 0 для отключения.")
    offset=finite(project.get("offset",0))
    if abs(offset)>30: raise ValueError("Общий сдвиг ограничен 30 секундами.")
    phase=finite(project.get("phase",0))
    if abs(phase)>10: raise ValueError("Первый удар должен быть в пределах 10 секунд.")
    result=dict(version=1,title=clean(project.get("title",""))[:150],
                artist=clean(project.get("artist",""))[:180],
                source=clean(project.get("source","Редактор"))[:120],
                duration=duration,bpm=bpm,phase=phase,offset=offset,
                notes=[clean(m)[:300] for m in project.get("notes",[])[:15]],cues=[])
    if not isinstance(project.get("cues"),list) or len(project['cues'])>30000:
        raise ValueError("Неверная разметка.")
    for idx,row in enumerate(project['cues']):
        a=finite(row["start"]); b=finite(row["end"])
        text=clean(row["text"])
        if not text or len(text)>500 or not 0<=a<duration or b-a<.032 or b>duration+.10:
            raise ValueError(f"Строка {idx+1} · проверьте текст и границы {a:.2f}–{b:.2f} с.")
        b=min(duration,b)
        stamps=[round(finite(x),4) for x in row.get("times",[])]
        if stamps and (len(stamps)!=len(text.split()) or abs(stamps[0]-a)>.002 or
                       any(s<t for t,s in zip(stamps,stamps[1:])) or stamps[-1]>=b):
            raise ValueError(f"Строка {idx+1} · проверьте время появления каждого слова.")
        result['cues'].append(cue(text,a,b,stamps or None,row.get('ad'),row.get('review')))
    result['cues'].sort(key=lambda c:(c['start'],c['ad']))
    if not result['cues']: raise ValueError("Нет строк для монтажа.")
    for is_ad in (False,True):
        lane=[c for c in result['cues'] if c['ad']==is_ad]
        for a,b in zip(lane,lane[1:]):
            if a["end"]>b["start"]+.003:
                raise ValueError(f"Пересечение на {b['start']:.2f} с. Сдвиньте фразу или включите «Эдлиб».")
    return result

def split_row(row,limit=3):
    words=row["text"].split()
    ts=row["times"]
    stop=row['end']
    out=[]
    p=0
    while p<len(words):
        q=min(len(words),p+limit)
        while q-p>1 and len(" ".join(words[p:q]))>16:q-=1
        for i in range(p,q-1):
            if words[i][-1] in "?!.,…" and ts[i+1]-ts[p]>.3:
                q=i+1
                break
        while q<len(words) and (ts[q]-ts[p]<.22 or stop-ts[q]<.17 or ts[q]==ts[q-1]):q+=1
        if q<len(words) and (ts[q]-ts[q-1])<.11 and q>p+1 and ts[q-1]-ts[p]>.22 and ts[q-1]>ts[q-2]+.08:
            q-=1
        a=ts[p]; b=ts[q] if q<len(words) else stop
        if b-a>=.033:
            out.append(cue(" ".join(words[p:q]),a,b,ts[p:q],row['ad'],row['review']))
        p=q
    return out

def scrub_repeats(words):
    """Suppress long decode loops; leave short hooks and genuine repeated lines intact."""
    out=[]; suppressed=0; i=0
    before=len(words)
    words=[z for z in words if 0<len(z['word'].strip())<=54 and not re.search(r"(.{1,14})\1{8}",z['word'].strip())]
    suppressed+=before-len(words)
    keys=[token(z['word']) for z in words]
    while i<len(words):
        jump=0
        for width in range(1,7):
            j=i+width
            while j+width<=len(words) and keys[i:i+width]==keys[j:j+width] and words[j]['start']-words[j-1]['end']<.65:
                j+=width
            repeats=(j-i)//width
            if (width==1 and repeats>=10) or (width>1 and repeats>=6 and j-i>=16):
                for word in words[i:i+min(4,width*2)]:
                    out.append(dict(word,risk=True))
                suppressed+=j-i-min(4,width*2)
                jump=j-i
                break
        if not jump:out.append(words[i])
        i+=jump or 1
    return out,suppressed

def asr_cues(words,duration):
    out=[]
    pending=[]
    def flush(boundary):
        if not pending:return
        a=pending[0]["start"]
        b=min(duration,boundary,max(a+.24,pending[-1]["end"]+.055,pending[-1]["start"]+.12))
        text=clean(" ".join(z['word'] for z in pending))
        stamps=[w['start'] for w in pending]
        if any(j<i for i,j in zip(stamps,stamps[1:])):stamps=sorted(stamps)
        bad=any(w.get('probability',1)<.5 or w.get('risk') for w in pending)
        if b-a>.06 and text and token(text):
            ad=bool(re.fullmatch(r'[\(\[].+[\)\]]',text))
            if ad:text=text[1:-1].strip()
            if len(pending)==1 and token(text) in ADLIBS and b-a<.92:
                ad=True;bad=True
            if text:
                row=cue(text,a,b,stamps if stamps[-1]<b else None,ad,bad)
                out.extend(split_row(row))
        pending.clear()
    for i,w in enumerate(words):
        z=clean(w['word'])
        if not z: continue
        t=finite(w['start'])
        if t<0 or t>=duration-.035:continue
        if pending and (t-pending[-1]['end']>.36 or (pending[-1].get("break") and t-pending[0]['start']>.40)
                        or (t-pending[0]['start']>.65 and len(pending)>=5)):
            flush(t)
        pending.append(dict(w,word=z))
    flush(duration)
    return out

def timecode(s):
    p=s.strip().replace(",",".").split(":")
    return sum(finite(v)*60**i for i,v in enumerate(p[::-1]))

def read_srt(s):
    s=s.replace("\r\n","\n").replace("\r","\n")
    pat=re.compile(r"(?m)^[ \t]*(\d+(?::\d+){1,2}[.,]\d+)\s+-->\s+(\d+(?::\d+){1,2}[.,]\d+)[^\n]*\n")
    ans=[]
    boundaries=list(pat.finditer(s))
    for index,hit in enumerate(boundaries):
        stop=boundaries[index+1].start() if index+1<len(boundaries) else len(s)
        block=s[hit.end():stop]
        chunk=re.split(r"\n[ \t]*\n",block,1)[0]
        if chunk==block and index+1<len(boundaries):
            chunk=re.sub(r"\n[ \t]*\d+[ \t]*\n\Z","\n",chunk)
        lines=[html.unescape(re.sub(r"<[^>]*>","",l)).strip() for l in chunk.splitlines()]
        text=clean(" ".join(lines))
        if text:ans.append((timecode(hit[1]),timecode(hit[2]),text,None))
    return ans

STAMP=r"\d+:\d+(?:[.:]\d{1,3})?"
def lrc_time(t):
    if t.count(':')==2:
        a,b=t.rsplit(':',1)
        return timecode(a+'.'+b)
    return timecode(t)

def read_lrc(s,duration):
    match=re.search(r'\[offset:([+-]?\d+)\]',s,re.I)
    off=(int(match[1])/1000 if match else 0)
    events=[]
    for line in s.splitlines():
        times=re.findall(r"\[("+STAMP+r")\]",line)
        if not times:continue
        body=re.sub(r"\["+STAMP+r"\]","",line).strip()
        tagged=re.findall(r"<("+STAMP+r")>([^<]*)",body)
        plain=clean(re.sub(r"<"+STAMP+r">","",body))
        first=lrc_time(times[0])
        prefix=body.partition("<")[0].split()
        for stamp in times:
            initial=lrc_time(stamp)-off
            tags=stop=None
            if tagged:
                tags=[initial]*len(prefix)+[round(initial+lrc_time(t)-first,4) for t,wd in tagged for _ in wd.split()]
                if not tagged[-1][1].strip():
                    stop=round(initial+lrc_time(tagged[-1][0])-first,4)
            events.append((initial,plain,tags,stop))
    events.sort(key=lambda z:z[0])
    rows=[]
    j=0
    for i,(a,t,ts,stop) in enumerate(events):
        if not t or re.fullmatch(r"\[.+?\]", t):continue
        j=max(i+1,j)
        while j<len(events) and events[j][0]<=a:j+=1
        boundary=events[j][0] if j<len(events) else duration
        if not stop or stop<=a or (ts and stop<=ts[-1]):
            stop=a+max(2.6,.64*len(t.split()),(max(ts)-a+.55) if ts else 0)
        end=min(boundary,stop)
        rows.append((a,end,t,ts))
    return rows

def from_timed(s,typ,duration):
    entries=read_lrc(s,duration) if typ==".lrc" else read_srt(s)
    items=[]
    for a,b,t,ts in entries:
        a=max(0.,a);b=min(b,duration)
        if b-a<.06:continue
        main=clean(re.sub(r"\([^()]*\)","",t))
        backs=clean(" ".join(re.findall(r"\(([^()]*)\)",t)))
        if not main and not backs:continue
        if backs and ts and len(ts)==len(t.split()) and ts==sorted(ts) and a<=ts[0] and ts[-1]<b:
            spans=list(re.finditer(r"\([^()]*\)",t))
            mask=[any(h.start()<=m.start()<h.end() for h in spans) for m in re.finditer(r"\S+",t)]
            lead=[v for v,ad in zip(ts,mask) if not ad]
            echo=[v for v,ad in zip(ts,mask) if ad]
            if len(lead)==len(main.split()) and len(echo)==len(backs.split()):
                if main:items.append(cue(main,lead[0],b,lead))
                items.append(cue(backs,echo[0],b,echo,ad=True,review=bool(main)))
                continue
        if main:
            valid=ts and len(ts)==len(main.split()) and a<=ts[0]<b and ts==sorted(ts) and ts[-1]<b
            items.append(cue(main,ts[0] if valid else a,b,ts if valid else None))
        if backs:items.append(cue(backs,max(a,b-min(1.25,.28*len(backs.split())+.22)) if main else a,b,ad=True,review=bool(main)))
    result=[]
    for ad in [False,True]:
        lane=sorted((c for c in items if c['ad']==ad),key=lambda c:c['start'])
        for i,c in enumerate(lane):
            if i+1<len(lane) and c["end"]>lane[i+1]['start']:
                b=lane[i+1]['start']
                if b-c["start"]<.06:raise ValueError("Одновременные строки. Объедините их и укажите эдлиб в скобках.")
                c=cue(c['text'],c['start'],b,ad=ad,review=True)
            result.extend(split_row(c))
    if not result:raise ValueError("Нет строк с подходящими таймкодами. Проверьте формат и длительность.")
    return result

def anchored_pairs(keys,hyp):
    """Local word matches with a distance penalty for jumps to unrelated choruses."""
    n,m=len(keys),len(hyp)
    if n*m>14_000_000:
        raise ValueError("Слишком большой текст. Разделите его на треки или добавьте готовую разметку.")
    if n==0 or m==0:return {}
    vocab={word:k for k,word in enumerate(set(hyp+keys))}
    dst=np.array([vocab[z] for z in hyp])
    # Semi-global sequence alignment. Runs of unmatched words are allowed between anchors.
    table=np.zeros((n+1,m+1),dtype=np.float32)
    j=np.arange(m+1,dtype=np.float32)
    table[0]=-.48*j
    for i,word in enumerate(keys,1):
        prev=table[i-1]
        now=table[i]
        now[0]=-.48*i
        score=np.where(dst==vocab[word],1.8 if len(word)>2 else 1.15,-.70)
        now[1:]=np.maximum(prev[1:]-.48,prev[:-1]+score)
        now[:]=np.maximum.accumulate(now+.48*j)-.48*j
    pairs={};i,j=n,m
    while i and j:
        equal=keys[i-1]==hyp[j-1]
        diag=table[i-1,j-1]+((1.8 if len(keys[i-1])>2 else 1.15) if equal else -.70)
        if diag>=max(table[i-1,j]-.48,table[i,j-1]-.48)-.001:
            i-=1;j-=1
            if equal and keys[i]: pairs[i]=j
        elif table[i-1,j]>table[i,j-1]:i-=1
        else:j-=1
    return dict(sorted(pairs.items()))

ADLIBS=set("yeah yea huh woah whoa oh mm mhm mmm yah uh ah ayy ay ey hey ha woo ooh ahh shh brr skrrt эй ой ага угу эх йо а ае е еа у о".split())

def fill_adlibs(cues,words,duration):
    """Conservative candidates from the user's own recording, always flagged for review."""
    out=list(cues)
    for w in words:
        t=token(w["word"])
        if t not in ADLIBS or w.get("probability",0)<.53 or w.get('risk'):continue
        a=max(0,w['start']);b=min(duration,max(a+.24,min(a+.82,w['end']+.05)))
        if b-a<.12:continue
        window=[c for c in out if a-.38<c['end'] and b+.38>c['start']]
        if any(c['ad'] or any(t==token(s) for s in c['text'].split()) for c in window):continue
        out.append(cue(w["word"].strip('()[] '),a,b,ad=True,review=True))
    return sorted(out,key=lambda x:x['start'])

def align_text(s,words,duration):
    # Monotonic matching with a gap penalty. Repeated choruses are not deduplicated.
    lines=[clean(l) for l in s.splitlines() if clean(l) and not re.fullmatch(r'\[.+?\]',clean(l))]
    ref=[w for l in lines for w in l.split()]
    keys=[token(w) for w in ref]
    hyp=[token(w['word']) for w in words]
    if not keys:raise ValueError("Пустой текст.")
    pairs=anchored_pairs(keys,hyp)
    if not pairs:raise ValueError("Не удалось сопоставить слова с аудиодорожкой.")
    if len(pairs)<min(3,len(keys)) or len(pairs)/len(keys)<.14:
        raise ValueError("TXT почти не совпал с вокалом. Проверьте язык и версию текста или приложите LRC/SRT.")
    anchors=list(pairs)
    onsets=[words[pairs[p]]['start'] for p in anchors]
    if anchors[0]>0:
        onsets.insert(0,max(0,onsets[0]-anchors[0]*.32)); anchors.insert(0,0)
    onsets.append(min(duration,words[pairs[anchors[-1]]]['end']+.35*(len(keys)-1-anchors[-1])+.1))
    anchors.append(len(keys))
    approx=np.interp(np.arange(len(keys)+1),anchors,onsets)
    n=len(keys)
    # Keep valid editing intervals even around clipped or repeated syllables.
    dt=min(.065,duration/(2*n))
    approx=np.maximum.accumulate(approx-np.arange(n+1)*dt)+np.arange(n+1)*dt
    approx=np.minimum(approx,duration-(n-np.arange(n+1))*dt)
    result=[]
    p=0
    for line in lines:
        q=p+len(line.split())
        a=float(approx[p]);b=min(float(approx[q]),float(approx[q-1])+.86)
        check=sum(i in pairs for i in range(p,q))<.75*(q-p)
        if q-1 in pairs:b=min(b,max(approx[q-1]+.15,words[pairs[q-1]]["end"]+.10))
        spans=[(m.start(),m.end()) for m in re.finditer(r"\([^()]*\)",line)]
        mask=[any(a0<=m.start()<b0 for a0,b0 in spans) for m in re.finditer(r"\S+",line)]
        for ad in [False,True]:
            included=[i+p for i,v in enumerate(mask) if v==ad]
            if not included:continue
            txt=" ".join(ref[i].strip("()") for i in included).strip()
            at=[float(approx[i]) for i in included]
            if txt and b-at[0]>.033:result.extend(split_row(cue(txt,at[0],b,at,ad,check or (ad and not all(mask)))))
        p=q
    return result,round(100*len(pairs)/len(keys))

def make_srt(project):
    events=[]
    offset=project['offset']
    for c in project['cues']:
        a=round(max(0,c['start']+offset)*1000)
        b=round(min(project['duration'],c['end']+offset)*1000)
        if b>a:events.append((a,b,c['text'],c['ad']))
    cuts=sorted(set(t for entry in events for t in entry[:2]))
    def stamp(t):
        m,ms=divmod(t,60000)
        return f'{m//60:02}:{m%60:02}:{ms//1000:02},{ms%1000:03}'
    buf=[]; active=[];i=0
    for a,b in zip(cuts,cuts[1:]):
        while i<len(events) and events[i][0]<=a:
            active.append(events[i]);i+=1
        active=[r for r in active if r[1]>a]
        if not active:continue
        block="\n".join("("+tx+")" if ad else tx for _,_,tx,ad in sorted(active,key=lambda z:z[3]))
        buf.append(f'{len(buf)+1}\n{stamp(a)} --> {stamp(b)}\n{block}\n')
    return "\n".join(buf)
