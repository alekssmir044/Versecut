"""Audio analysis for timing. The original file is always used for the export."""
import functools
import os
import shutil
import subprocess
import math
import numpy as np

SR = 16000

@functools.lru_cache(maxsize=1)
def ffmpeg():
    path = os.environ.get("VERSE_FFMPEG")
    if path:
        return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (RuntimeError, ImportError):
        if shutil.which("ffmpeg"):
            return shutil.which("ffmpeg")
        raise RuntimeError("Установите imageio-ffmpeg или FFmpeg.")

def decode(path, vocal=False):
    command = [ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist","file,pipe", "-i",
               str(path), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SR)]
    if vocal:
        command += ["-af", "highpass=f=115"]
    p = subprocess.run(command + ["-f", "f32le", "pipe:1"], capture_output=True)
    if p.returncode or len(p.stdout) < 4 * SR // 4:
        raise ValueError("Не удалось прочитать звук. " + p.stderr.decode("utf-8", "replace")[-240:])
    return np.nan_to_num(np.frombuffer(p.stdout, "<f4"), copy=True)

def analyse(x):
    length = len(x) / SR
    # 10 ms energy envelope, plus a multi-band spectral flux onset curve.
    cuts = min(1600, max(32,round(length*80)))
    edges = np.linspace(0, len(x), cuts, endpoint=False, dtype=int)
    rms = np.sqrt(np.add.reduceat(x*x,edges)/np.diff(np.r_[edges,len(x)]))
    wave = .9*rms+.1*np.maximum.reduceat(np.abs(x),edges)
    wave = np.round(100*np.sqrt(np.clip(wave / max(.001, np.percentile(wave,98)),0,1))).astype(int)
    frames = np.lib.stride_tricks.sliding_window_view(x, 512)[::160]
    window = np.hanning(512).astype("f")
    bands = []
    for p in range(0, len(frames), 1800):
        f = np.abs(np.fft.rfft(frames[p:p+1800]*window,axis=1))
        bands.append(np.add.reduceat(f, [1,4,8,18,33,60,95,140,200],axis=1))
    energy = np.log1p(np.concatenate(bands))
    flux = np.maximum(np.diff(energy,axis=0),0)
    onset = flux.sum(axis=1) + 1.4*flux[:,0]
    onset = np.minimum(onset, np.percentile(onset,99.4))
    tempo,phase,certainty = 0,0,0
    if len(onset)>330 and onset.std()>.002:
        y = onset-onset.mean()
        n = 1 << (len(y)*2-1).bit_length()
        ac = np.fft.irfft(np.abs(np.fft.rfft(y,n))**2,n)[:310]
        ac /= max(1e-7, ac[0])
        # Weighted tempo candidates and their harmonics, then refine against the full track.
        vals = np.arange(67,190,.025)
        period = 6000/vals
        score = sum(np.interp(period*h, np.arange(len(ac)),ac)*k
                    for h,k in [(1,1.),(2,.75),(3,.4),(4,.5),(.5,.2)])
        score *= np.exp(-.5*(np.log(vals/114)/.54)**2)
        est = vals[score.argmax()]
        count = min(9000,len(onset))
        ix = np.argpartition(onset,-max(1,count//12))[-max(1,count//12):]
        ix = np.sort(ix)
        # Sub-frame phase by a circular weighted mean at several possible subdivisions.
        best = (-1,None,None)
        for cand in np.arange(math.floor(est)-3, math.ceil(est)+3.02,.025):
            z = np.exp(2j*np.pi*(ix+2.0)*cand/6000)
            w = onset[ix]
            quality = abs(z@w)+.8*abs((z*z)@w)+.45*abs((z**4)@w)
            if quality>best[0]:
                best=(quality,cand,z@w)
        tempo = round(float(best[1]),2)
        if abs(tempo-round(tempo))<.075: tempo=round(tempo)
        phase = (np.angle(best[2])/(2*np.pi)*60/tempo)
        certainty = float(score.max())
        # Drum patterns can be syncopated. Keep the strongest phase near zero on grid-aligned masters.
        if abs(phase)<.065: phase=0.
        if certainty<.10: tempo,phase=0,0
    return dict(duration=round(length,5), bpm=tempo, phase=round(float(phase),4),
                wave=wave.tolist(), strength=round(certainty,3))

def emphasise(x, bpm):
    """Suppress repeating accompaniment in the mono analysis signal, in bounded blocks."""
    if not bpm or len(x)/SR < 12:
        return x
    per = SR*60/bpm*4
    width = int(round(per))
    pos = np.rint(np.arange(math.ceil(len(x)/per))*per).astype(int)
    if len(pos) < 5: return x
    # Keep neighbouring bar edges continuous.
    pad = 768
    xs = np.pad(x,(pad,width+pad+4))
    out = np.zeros_like(xs)
    norm = np.zeros_like(xs)
    window = np.sqrt(np.maximum(0, np.hanning(768))).astype('f')
    for k in range(0,len(pos),16):
        rows=pos[k:k+16]
        m=np.stack([xs[i:i+width+pad*2] for i in rows])
        spec=np.fft.rfft(np.lib.stride_tricks.sliding_window_view(m,768,axis=1)[:,::192,:]*window,axis=-1)
        mag=np.abs(spec)
        ref = np.median(mag,axis=0) if len(rows)>=4 else 0.
        mask=.24+.76*np.maximum(0,1-.93*ref/(mag+1e-6))
        mask[:,:,:6] *= .30
        parts = np.fft.irfft(spec*mask,axis=-1)*window
        for j,start in enumerate(rows):
            for offset,vals in enumerate(parts[j]):
                at=start+offset*192
                out[at:at+768]+=vals
                norm[at:at+768]+=window**2
    result=out[pad:pad+len(x)]/np.maximum(1e-6,norm[pad:pad+len(x)])
    return np.ascontiguousarray(np.clip(result*1.6,-1,1),dtype='f')

_MODEL = None
_MODEL_NAME = None

def transcribe(x, model_name, language, notify=lambda p,s:None):
    """Local OpenAI Whisper, with separate language detection for each window."""
    global _MODEL, _MODEL_NAME
    if model_name not in {"base","small","tiny","turbo"}:
        raise ValueError("Выберите модель Whisper.")
    if language not in {"auto","en","es","ru","fr","de","it","pt","en-es","ru-en"}:
        raise ValueError("Неизвестный язык.")
    try:
        import whisper, torch
    except ImportError as exc:
        raise RuntimeError("Для аудио без таймкодов нужен OpenAI Whisper. Запустите Start.command или установите speech.txt.") from exc
    torch.set_num_threads(max(1,min(4,os.cpu_count() or 1)))
    if _MODEL_NAME != model_name:
        notify(8,"Загрузка Whisper " + model_name)
        _MODEL_NAME, _MODEL = None, None
        _MODEL = whisper.load_model(model_name,device="cpu",download_root=os.environ.get("VERSE_MODELS") or None)
        _MODEL_NAME = model_name
    dur=len(x)/SR
    step=24
    count=max(1,math.ceil(dur/step))
    items=[]
    for k in range(count):
        notify(12+round(43*k/count),f"Распознавание · фрагмент {k+1} из {count}")
        start=k*step
        left=start
        right=min(dur,start+step)
        clip=x[round(left*SR):round(right*SR)]
        if np.max(np.abs(clip))<.002: continue
        choices=language.split("-") if language!="auto" else ["en","ru","es","fr","it","de","pt"]
        if len(choices)>1:
            with torch.inference_mode():
                mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(clip),n_mels=_MODEL.dims.n_mels)
                _,probs=_MODEL.detect_language(mel)
            chosen=max(choices,key=lambda lang:probs.get(lang,0))
        else:
            chosen=choices[0]
        def decode_window(sound,lang):
            return _MODEL.transcribe(sound,language=lang,task="transcribe",word_timestamps=True,
                 fp16=False,condition_on_previous_text=False,verbose=None,temperature=0.,
                 hallucination_silence_threshold=1.8, no_speech_threshold=.76)
        r=decode_window(clip,chosen)
        # A long instrumental introduction can hide the first line. Re-check the tail once.
        if k==0 and len(clip)>=16*SR and len(r.get("text","").strip())<4:
            left=right-12.0
            clip=x[round(left*SR):round(right*SR)]
            r=decode_window(clip,chosen)
        for seg in r["segments"]:
            if seg.get("no_speech_prob",0)>.88 and seg.get("avg_logprob",0)<-1:
                continue
            ws=seg.get("words",[])
            for wi,w in enumerate(ws):
                a=left+w["start"]; b=min(dur,left+w["end"])
                text=w["word"].strip()
                if not text or not start<=(a+b)/2<start+step or a>=dur:continue
                if items and k and items[-1]["word"].casefold()==text.casefold() and abs(items[-1]["start"]-a)<.10:continue
                if items and a<items[-1]["start"]:continue
                if np.max(np.abs(x[max(0,int(a*SR)):max(1,int(b*SR))]),initial=0)<.001 and b-a>.06:continue
                items.append({"word":text,"start":round(float(a),3),"end":round(float(max(a+.035,b)),3),
                  "probability":round(float(w.get("probability",.35)),3),"lang":chosen,
                  "break":wi==len(ws)-1,"risk":bool(seg.get("compression_ratio",0)>2.4 or b-a>1.6)})
    if not items:
        raise ValueError("Не нашёл разборчивого вокала. Проверьте язык, добавьте вокальную дорожку или файл с таймкодами.")
    return items
