"""Find supplied masters or an identified public-domain National Jukebox recording."""
from contextlib import closing
from functools import lru_cache
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time

import mutagen

from lyric_import import _key, label


INDEX = Path(__file__).with_name("public_recordings.json")
ARCHIVE = "data.labs.loc.gov"
LIMIT = 96 * 1024 * 1024


@lru_cache(maxsize=1)
def catalogue():
    return json.loads(INDEX.read_text(encoding="utf8"))


def quality(path):
    """Prefer lossless, then actual audio information, never file size or an upsample."""
    try:
        audio = mutagen.File(path)
        info = audio.info
    except (OSError, mutagen.MutagenError, AttributeError):
        return (0, 0, 0, 0)
    lossless = (path.suffix.casefold() in {".flac", ".wav", ".aif", ".aiff"} or
                getattr(info, "codec", "") == "alac")
    rate = getattr(info, "sample_rate", 0) or 0
    bits = getattr(info, "bits_per_sample", 0) or 0
    bitrate = getattr(info, "bitrate", 0) or 0
    return (2 if lossless else 1, bits if lossless else bitrate, rate, bitrate)


def _download(number, tmp):
    # The recording ID is resolved against the bundled, reviewed manifest. Neither
    # host nor media path is supplied by the browser or a search provider.
    if not re.fullmatch(r"[0-9]+", number) or number not in catalogue():
        raise ValueError("Запись не входит в открытый каталог.")
    _, year, _, size, checksum = catalogue()[number]
    if not 1900 <= year <= 1922 or not 0 < size <= LIMIT:
        raise ValueError("Проверьте дату или размер записи в каталоге.")
    path = f"/jukebox/audio/jukebox-{number}_1.mp3"
    digest = hashlib.md5(usedforsecurity=False)  # file checksum provided by LOC
    deadline = time.monotonic() + 65
    with closing(http.client.HTTPSConnection(ARCHIVE, timeout=20)) as conn:
        conn.request("GET", path, headers={"User-Agent": "Versecut/1.0", "Accept-Encoding": "identity"})
        with conn.getresponse() as response:
            if response.status != 200 or response.length not in (None, size):
                raise ValueError(f"Архив не вернул полный файл (HTTP {response.status}).")
            with tmp.open("xb") as out:
                while block := response.read(128*1024):
                    if out.tell()+len(block) > size or time.monotonic() > deadline:
                        raise ValueError("Не удалось загрузить архивную запись целиком.")
                    digest.update(block)
                    out.write(block)
    if tmp.stat().st_size!=size or digest.hexdigest()!=checksum or quality(tmp)[0]==0:
        raise ValueError("Архивная запись не прошла проверку целостности.")


def _archive(ws, title, artist):
    import studio
    numbers = [n for n, (song, _, singers, _, _) in catalogue().items()
               if _key(song)==_key(title) and _key(artist) in {_key(s) for s in singers}]
    candidates = []
    errors = []
    with tempfile.TemporaryDirectory(prefix=".archive-", dir=ws.folder) as folder:
        for number in numbers:
            try:
                tmp = Path(folder)/(number+".mp3")
                _download(number, tmp)
                candidates.append((quality(tmp), number, tmp))
            except (ValueError, OSError, http.client.HTTPException) as exc:
                errors.append(str(exc))
        if not candidates:
            if errors:
                raise ValueError("Ошибка при проверке каталога National Jukebox. " + errors[0][:160])
            raise ValueError("Такой записи нет в Inbox или открытом каталоге. Добавьте аудиофайл трека.")
        _, number, best = max(candidates)
        # A separate directory prevents same-title sidecars from being used by mistake.
        with ws.lock:
            ws.writable()
            base = ws.folder/("National Jukebox "+number)
            base.mkdir(exist_ok=True)
            if base.is_symlink() or base.resolve().parent != ws.folder:
                raise ValueError("Проверьте папку для загрузки.")
            dest = base/(studio.pretty(artist)[:52]+" - "+studio.pretty(title)[:52]+best.suffix)
            if len(dest.name.encode()) > 245:
                raise ValueError("Слишком длинное название файла.")
            try:
                os.link(best,dest)
            except FileExistsError:
                raise ValueError("В папке уже есть одноимённый файл. Обновите очередь.") from None
            ws.refresh()
            return next(t for t in ws.tracks.values() if t.audio == dest)


def find(ws, title, artist):
    title, artist = label(title), label(artist)
    if not _key(title) or not _key(artist):
        raise ValueError("Укажите исполнителя и название записи.")
    with ws.lock:
        ws.writable()
        ws.refresh()
        matches = []
        unnamed = []
        for track in ws.tracks.values():
            if track.demo:
                continue
            info = track.identity()
            if _key(info["title"]) != _key(title):
                continue
            name=info["artist"]
            if not name:
                name=(track.saved() or {}).get("project",{}).get("artist", "")
            if not name:
                unnamed.append(track)
            if _key(name)==_key(artist):
                matches.append(track)
        if matches:
            return max(matches, key=lambda t: quality(t.audio))
    # Untagged uploads often have just a song title. Confirm the requested artist
    # by title and duration instead of selecting an arbitrary cover of the song.
    if unnamed:
        from auto_lyrics import candidates
        for track in sorted(unnamed, key=lambda t:quality(t.audio), reverse=True):
            try:
                rows = candidates(track, track.info()["duration"])
            except ValueError:
                continue
            if {_key(r["artist"].removesuffix(" - Topic")) for r in rows}=={_key(artist)}:
                return track
    return _archive(ws,title,artist)
