"""Jamendo read API for local, non-commercial video trials. No streaming fallback."""
from contextlib import closing
from dataclasses import dataclass
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlencode, urljoin, urlsplit

import mutagen

from lyric_import import label, _key


CLIENT_FILE = Path.home()/".config"/"versecut"/"jamendo-client-id"
API = "api.jamendo.com"
HEADERS = {"User-Agent": "Versecut/1.0", "Accept-Encoding": "identity"}
MAX_JSON = 4 * 1024 * 1024
MAX_AUDIO = 160 * 1024 * 1024
FORMATS = {"flac": ".flac", "mp32": ".mp3"}


def configured():
    return CLIENT_FILE.is_file() and not CLIENT_FILE.is_symlink()


def _validate_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{4,64}", value.strip()):
        raise ValueError("Введите Client ID приложения Jamendo без пробелов.")
    return value.strip()


def _client_id():
    if not configured():
        raise ValueError("Сначала подключите Jamendo в окне «Найти трек».")
    return _validate_id(CLIENT_FILE.read_text(encoding="utf8"))


def _api(client_id, **params):
    # Do not follow redirects for requests containing an app credential.
    query = urlencode(dict(client_id=client_id, format="json", **params))
    try:
        with closing(http.client.HTTPSConnection(API, timeout=16)) as conn:
            conn.request("GET", "/v3.0/tracks/?"+query, headers=HEADERS)
            with conn.getresponse() as response:
                if response.status in (401,403):
                    raise ValueError("Jamendo отказал в доступе. Проверьте Client ID и статус приложения.")
                if response.status == 429:
                    raise ValueError("Достигнут лимит запросов Jamendo. Попробуйте позже.")
                if response.status != 200:
                    raise ValueError(f"Jamendo вернул HTTP {response.status}. Попробуйте позже.")
                body = response.read(MAX_JSON+1)
                if len(body)>MAX_JSON:
                    raise ValueError("Ответ Jamendo слишком большой. Уточните запрос.")
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise ValueError("Не удалось прочитать ответ Jamendo.") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("Нет соединения с Jamendo. Проверьте сеть и повторите попытку.") from None
    status = payload.get("headers") if isinstance(payload, dict) else None
    if not isinstance(status,dict):
        raise ValueError("Неожиданный ответ Jamendo.")
    code = str(status.get("code",""))
    if code=="11":
        raise ValueError("Jamendo приостановил приложение (код 11). Проверьте его статус в кабинете разработчика.")
    if status.get("status")!="success" or code!="0":
        # Jamendo's free-form error_message may echo the original query.
        number = f" (код {code})" if re.fullmatch(r"\d{1,4}",code) else ""
        raise ValueError(f"Jamendo отклонил запрос{number}. Проверьте Client ID и настройки приложения.")
    rows = payload.get("results")
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        raise ValueError("Jamendo не вернул список треков.")
    return rows


def connect(client_id):
    value = _validate_id(client_id)
    _api(value, limit=1)
    # Never persist an unverified replacement or put it in a project/backup.
    CLIENT_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CLIENT_FILE.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(value.encode("ascii"))
            stream.flush()
            os.fchmod(stream.fileno(),0o600)
            os.replace(tmp,CLIENT_FILE)
        finally:
            tmp.unlink(missing_ok=True)


def disconnect():
    CLIENT_FILE.unlink(missing_ok=True)


def _license(url):
    # Only unported BY and CC0 for this trial. No ND, SA, NC or ambiguous grants.
    if not isinstance(url,str):
        return None
    match = re.fullmatch(r"https?://(?:www\.)?creativecommons\.org/"
                         r"(licenses/by/(?:2\.0|2\.5|3\.0|4\.0)|publicdomain/zero/1\.0)/?",url.strip())
    if not match:
        return None
    path = match[1]
    name = "CC0 1.0" if path.startswith("publicdomain/") else "CC BY "+path.split("/")[-1]
    return name, "https://creativecommons.org/"+path+"/"


def _eligible(row):
    meta = row.get("musicinfo") or {}
    return (row.get("audiodownload_allowed") is True and isinstance(row.get("audiodownload"),str)
            and bool(row["audiodownload"].strip()) and _license(row.get("license_ccurl")) is not None
            and re.fullmatch(r"[1-9][0-9]{0,11}",str(row.get("id"))) is not None
            and bool(label(row.get("artist_name")) and label(row.get("name")))
            and isinstance(meta,dict) and meta.get("vocalinstrumental")!="instrumental")


def _public(row):
    license_name, license_url = _license(row["license_ccurl"])
    return dict(id=str(row["id"]), title=label(row["name"]), artist=label(row["artist_name"]),
                license=license_name, licenseUrl=license_url,
                url="https://www.jamendo.com/track/"+str(row["id"]))


def suggestions():
    rows = _api(_client_id(), limit=30, type="single albumtrack", include="musicinfo",
                order="popularity_month", vocalinstrumental="vocal", ccnd="false",
                ccsa="false", ccnc="false", audiodlformat="flac")
    return [_public(r) for r in rows if _eligible(r)][:10]


def _match(client, artist, title, track_id=None):
    params = dict(limit=20, type="single albumtrack", include="musicinfo lyrics", audiodlformat="flac")
    if track_id is not None:
        if not re.fullmatch(r"[1-9][0-9]{0,11}", str(track_id)):
            raise ValueError("Неверный идентификатор записи Jamendo.")
        params["id"]=track_id
    else:
        params.update(name=title, artist_name=artist)
    rows = _api(client, **params)
    exact = [r for r in rows if _key(label(r.get("artist_name")))==_key(artist)
             and _key(label(r.get("name")))==_key(title)
             and (track_id is None or str(r.get("id"))==str(track_id))]
    if not exact:
        raise ValueError("Такого трека нет в результатах Jamendo. Проверьте имя и название или выберите пример.")
    usable = [r for r in exact if _eligible(r)]
    if not usable:
        raise ValueError("Нет подходящей версии. Нужны вокал, разрешённое скачивание и лицензия CC BY или CC0.")
    return max(usable, key=lambda r:bool(label(r.get("lyrics"))))


def _media_url(url):
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme!="https" or parsed.port not in (None,443) or parsed.username is not None
                or not re.fullmatch(r"(?:[a-z0-9-]+\.)*jamendo\.com",host)
                or "\\" in url or len(url)>4096 or re.search(r"[\x00-\x20\x7f]",url)):
            raise ValueError
    except (UnicodeError, ValueError):
        raise ValueError("Jamendo вернул неподдерживаемый адрес загрузки.") from None
    return host, (parsed.path or "/")+("?"+parsed.query if parsed.query else "")


class FormatUnavailable(ValueError):
    pass


def _download(row, destination, notify):
    if not _eligible(row):
        raise ValueError("Jamendo не разрешил загрузку этой версии.")
    url = row["audiodownload"]
    deadline = time.monotonic()+120
    try:
        for _ in range(5):
            host, path = _media_url(url)
            with closing(http.client.HTTPSConnection(host,timeout=18)) as conn:
                conn.request("GET",path,headers=HEADERS)
                with conn.getresponse() as response:
                    if response.status in (301,302,303,307,308) and response.getheader("Location"):
                        url=urljoin(url,response.getheader("Location"))
                        continue
                    if response.status in (404,406):
                        raise FormatUnavailable("Формат недоступен в Jamendo.")
                    if response.status!=200:
                        raise ValueError(f"Загрузка Jamendo отклонена (HTTP {response.status}).")
                    size=response.length
                    if size is not None and not 0<size<=MAX_AUDIO:
                        raise ValueError("Размер аудио Jamendo должен быть от 1 байта до 160 МБ.")
                    with destination.open("xb") as out:
                        while block:=response.read(128*1024):
                            if out.tell()+len(block)>MAX_AUDIO or time.monotonic()>deadline:
                                raise ValueError("Превышен размер или время загрузки Jamendo.")
                            out.write(block)
                            notify(2+int(10*out.tell()/size) if size else 4,"Загрузка из Jamendo")
                        if size is not None and out.tell()!=size:
                            raise ValueError("Запись Jamendo загружена не полностью.")
                    return
    except (OSError, http.client.HTTPException, UnicodeError):
        raise ValueError("Ошибка соединения при загрузке аудио Jamendo.") from None
    raise ValueError("Слишком много перенаправлений при загрузке Jamendo.")


@dataclass
class Asset:
    path: Path
    credit: dict
    lyrics: str

    def attribution(self):
        c=self.credit
        return (f"{c['artist']} — {c['title']}\nJamendo · {c['url']}\n"
                f"{c['license']} · {c['licenseUrl']}\n"
                "Versecut · Вокал синхронизирован с текстом и видеорядом. Звук перекодирован в AAC.")


def acquire(folder, artist, title, track_id, notify):
    artist, title = label(artist), label(title)
    if not _key(artist) or not _key(title):
        raise ValueError("Укажите исполнителя и название песни.")
    client = _client_id()
    notify(1,"Поиск и проверка лицензии Jamendo")
    row = _match(client, artist, title, track_id)
    original = _public(row)
    for fmt, suffix in FORMATS.items():
        if fmt=="mp32":
            # A missing FLAC is not permission to stream. Recheck the exact MP3.
            rows=_api(client, id=original["id"], type="single albumtrack", include="musicinfo lyrics",
                      audiodlformat="mp32",limit=1)
            if not rows or not _eligible(rows[0]) or _public(rows[0])!=original:
                raise ValueError("Jamendo не подтвердил доступность MP3.")
            row=rows[0]
        path=folder/("source"+suffix)
        try:
            _download(row,path,notify)
        except FormatUnavailable:
            if fmt=="flac":
                continue
            raise
        try:
            audio=mutagen.File(path)
            seconds=float(audio.info.length)
            expected=float(row["duration"])
            valid_format=audio.mime[0] in (("audio/flac","audio/x-flac") if fmt=="flac" else ("audio/mpeg","audio/mp3"))
        except (AttributeError, KeyError, TypeError, ValueError, OSError, mutagen.MutagenError):
            raise ValueError("Jamendo вернул нечитаемый аудиофайл.") from None
        if not valid_format or not 0<expected<=1800 or not abs(seconds-expected)<=2:
            raise ValueError("Формат или длительность файла не совпали с карточкой Jamendo.")
        words=row.get("lyrics")
        return Asset(path,dict(original,format=suffix[1:].upper()),words.strip() if isinstance(words,str) else "")
    raise FormatUnavailable("Jamendo не вернул аудиозапись.")


def render(output, options, artist, title, track_id, notify):
    """Keep the source and recognition cache only for the duration of one render."""
    import studio
    import auto_lyrics
    with tempfile.TemporaryDirectory(prefix=".jamendo-",dir=output) as temp:
        root = Path(temp)
        asset = acquire(root, artist, title, track_id, notify)
        credit = asset.credit
        track = studio.Track(asset.path, None, None, root/"render", jamendo_asset=asset)
        def stage(percent, message):
            notify(13+round(percent*.85), message)
        project = auto_lyrics.build(track, options, stage)
        track.export(project, options, stage)
        studio.write(track.product(".credits.txt"),asset.attribution()+"\n")
        notify(99,"Сохранение видео")
        dest = output/track.dst.name
        # Each render has an independent, randomly assigned working directory.
        # Never replace a user's existing export or leave partially copied files.
        track.dst.rename(dest)
        return dest/track.product(".mp4").name, credit
