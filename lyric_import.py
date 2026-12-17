"""Lyrics-only inputs. Nothing here reads or uploads the user's recording."""
import json
import re
import unicodedata
from urllib.parse import urlencode

import yaml

from lyric_fetch import fetch, split_url


def label(value):
    return " ".join(value.split())[:200] if isinstance(value, str) else ""


def prepare(text, source="", hint=""):
    """Detect again on the server after edits, regardless of the suggested file name."""
    if not isinstance(text, str) or "\0" in text or re.search(r"[\ud800-\udfff]", text):
        raise ValueError("Нужен текст песни или файл субтитров.")
    text = unicodedata.normalize("NFC", text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not text or not any(c.isalnum() for c in text):
        raise ValueError("Добавьте текст песни.")
    if len(text) > 500_000 or text.count("\n") > 20_000 or max(map(len, text.splitlines())) > 10000:
        raise ValueError("Слишком большой текст. Выберите одну песню.")
    if text.startswith("WEBVTT"):
        fmt = ".vtt"
    elif re.search(r"(?m)^\s*\d+:\d+.*?-->", text):
        fmt = ".srt"
    elif re.search(r"(?m)^\s*\[\d+:\d+(?:[.:]\d{1,3})?\]", text):
        fmt = ".lrc"
    elif hint in (".srt", ".lrc", ".vtt") or "-->" in text or re.search(r"(?m)^\s*\[\d+:", text):
        raise ValueError("Проверьте формат таймкодов. Для обычного текста уберите отметки времени.")
    else:
        fmt = ".txt"
    if fmt == ".txt" and not re.sub(r"(?m)^\s*\[.*?\]\s*$", "", text).strip():
        raise ValueError("В тексте есть только заголовки. Добавьте строки песни.")
    if fmt == ".lrc" and (text.count("[") > 10000 or sum(line.count("[")*len(line) for line in text.splitlines()) > 2_000_000):
        raise ValueError("Слишком много отметок времени в LRC.")
    return dict(text=text, fmt=fmt, source=label(source)[:64] or "Импорт")


def _api(path):
    page = fetch("https://lrclib.net/api/" + path)
    if page.mime != "application/json":
        raise ValueError("LRCLIB не вернул данные. Попробуйте позднее.")
    try:
        return json.loads(page.content)
    except (ValueError, RecursionError):
        raise ValueError("Не удалось прочитать ответ LRCLIB.") from None


def _metadata(row):
    duration = row.get("duration")
    return dict(title=label(row.get("trackName")), artist=label(row.get("artistName")),
                album=label(row.get("albumName")),
                duration=duration if isinstance(duration, (int, float)) and 0 < duration <= 86400 else 0)


def _key(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s.casefold()) if c.isalnum())


def search(title, artist="", duration=0):
    title, artist = label(title), label(artist)
    if not title:
        raise ValueError("Укажите название песни.")
    params = {"track_name": title, "artist_name": artist} if artist else {"q": title}
    rows = _api("v2/search?" + urlencode(params))
    if not rows and artist:
        rows = _api("v2/search?" + urlencode({"q": artist+" "+title}))
    if not isinstance(rows, list):
        raise ValueError("Неожиданный ответ поиска LRCLIB.")
    results = []
    for row in rows[:20]:
        if not isinstance(row, dict) or row.get("instrumental") or not isinstance(row.get("id"), int):
            continue
        sync = ("word" if row.get("hasWordSync") else "line" if row.get("hasSyncedLyrics")
                else "text" if row.get("hasPlainLyrics") else None)
        if sync:
            results.append(dict(_metadata(row), id=row["id"], sync=sync))

    def rank(item):
        delta = abs(item["duration"]-duration) if duration and item["duration"] else (1000 if duration else 0)
        return (_key(item["title"]) != _key(title), bool(artist and _key(artist) not in _key(item["artist"])),
                delta > 2, delta > 8, ("word", "line", "text").index(item["sync"]), delta)

    return sorted(results, key=rank)


def _stamp(ms):
    minutes, rest = divmod(ms, 60000)
    return f"{minutes:02}:{rest//1000:02}.{rest%1000:03}"


def _enhanced_lrc(raw):
    """Turn Lyricsfile word starts into editable enhanced LRC, without guessing missing words."""
    if not isinstance(raw, str) or len(raw) > 750_000:
        return ""
    try:
        # Lyricsfile needs plain data, never YAML aliases or custom object constructors.
        if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(raw, Loader=yaml.SafeLoader)):
            return ""
        rows = yaml.safe_load(raw)["lines"]
        out = []
        for line in rows:
            start, end = line["start_ms"], line.get("end_ms")
            if not isinstance(start, int) or not 0 <= start <= 86_400_000:
                return ""
            text = " ".join(line["text"].split())
            words = line.get("words") or []
            if words and len(words) == len(text.split()):
                stamps = [word.get("start_ms") for word in words]
                if (all(isinstance(t, int) and start <= t < (end or 86_400_000) for t in stamps)
                        and stamps == sorted(stamps)):
                    text = " ".join(f"<{_stamp(t)}>{w}" for t, w in zip(stamps, text.split()))
            if text and isinstance(end, int) and start < end <= 86_400_000:
                text += f"<{_stamp(end)}>"
            out.append(f"[{_stamp(start)}]{text}")
        return "\n".join(out)
    except (yaml.YAMLError, TypeError, ValueError, KeyError, AttributeError, RecursionError):
        return ""


def record(record_id):
    if not re.fullmatch(r"[1-9][0-9]{0,11}", str(record_id)):
        raise ValueError("Неверный номер записи LRCLIB.")
    row = _api(f"get/{record_id}")
    if not isinstance(row, dict) or row.get("instrumental"):
        raise ValueError("У этой записи нет текста.")
    enhanced = _enhanced_lrc(row.get("lyricsfile")) if row.get("hasWordSync") else ""
    text = enhanced or row.get("syncedLyrics") or row.get("plainLyrics")
    if not text:
        raise ValueError("У этой записи нет текста.")
    return dict(prepare(text, "LRCLIB"), **_metadata(row))


def from_url(url):
    from lyric_page import extract

    url = url.strip() if isinstance(url, str) else ""
    parts, host, _ = split_url(url)
    match = re.fullmatch(r"/(?:tracks|api/get)/(\d+)/?", parts.path)
    if host in ("lrclib.net", "www.lrclib.net") and match:
        return record(match[1])
    page = fetch(url)
    parts, host, _ = split_url(page.url)
    body = page.text()
    if page.mime in ("text/html", "application/xhtml+xml") or re.match(r"(?i)\s*<(?:!doctype|html\b)", body):
        text, title, artist = extract(body, host)
        if text:
            return dict(prepare(text, host), title=title, artist=artist)
        if title:
            return dict(title=title, artist=artist, source=host, text="")
        raise ValueError("На странице не найден текст песни. Попробуйте поиск или вставьте слова вручную.")
    if page.mime == "application/json":
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict):
            for key in ("syncedLyrics", "plainLyrics", "lyrics"):
                if isinstance(data.get(key), str) and data[key].strip():
                    return dict(prepare(data[key], host), **_metadata(data))
        raise ValueError("В ответе JSON нет текста песни.")
    ext = "." + parts.path.rsplit(".", 1)[-1].lower()
    if page.mime in ("text/plain", "text/vtt", "text/srt", "text/lrc", "text/x-lrc",
                     "application/x-subrip", "application/lrc", "application/x-lrc", "audio/x-lrc") or (
            ext in (".txt", ".srt", ".vtt", ".lrc") and page.mime == "application/octet-stream"):
        return prepare(body, host, ext)
    raise ValueError("Ожидается страница песни или прямая ссылка на TXT, LRC, SRT или VTT.")
