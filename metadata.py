"""Read only local ID3, MP4 and Vorbis fields. No catalogue requests or file mutations."""
from functools import lru_cache
import re

@lru_cache(maxsize=256)
def read(path,revision):
    try:
        import mutagen
        track=mutagen.File(path)
        if not track or not track.tags:return {}
        tags=track.tags
        def pick(*keys):
            for k in keys:
                v=tags.get(k)
                if v is None:continue
                if hasattr(v,"text"):v=v.text
                if isinstance(v,(tuple,list)):v=v[0] if v else ""
                if isinstance(v,str) and v.strip():return v.strip().strip("\x00")
            return ""
        title=pick('TIT2','©nam','title')
        artist=pick('TPE1','©ART','artist')
        data={'title':title,'artist':artist}
        lyrics=pick('syncedlyrics','synced lyrics','lyrics','unsyncedlyrics','©lyr','TXXX:LYRICS','TXXX:SYNCEDLYRICS')
        if hasattr(tags,'getall'):
            for f in tags.getall("SYLT"):
                if f.type==1 and f.format==2 and f.text:
                    data["sync"]=[(int(t),str(text)) for text,t in f.text if t>=0 and str(text).strip()]
                    return data
            for f in tags.getall("USLT"):
                if f.text.strip():lyrics=f.text.strip();break
        if lyrics and len(lyrics)<500000:
            data["lyrics"]=lyrics.replace("\r\n","\n").replace("\r","\n")
            data["timed"]=bool(re.search(r'\[\d+:\d+(?:[.:]\d+)?\]',lyrics))
        return data
    except Exception:
        # Malformed metadata must not prevent a decodable stream from being processed.
        return {}
