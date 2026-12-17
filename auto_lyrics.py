"""Match a recording to a timed text, then measure timing against local vocal onsets."""
import re
from dataclasses import dataclass

import numpy as np

import lyric_import
import lyrics
import video


@dataclass
class Source:
    name: str
    text: str
    fmt: str
    artist: str = ""
    record: int = 0
    duration: float = 0


def _name(value):
    # A featured guest is optional, but a remix, edit or live version is not.
    return lyric_import._key(re.split(r"(?i)\s+[\[(]?(?:ft|feat|featuring)\.?\s+", value)[0])


def candidates(track, duration):
    tags = track.identity()
    title, artist = tags["title"], tags["artist"]
    if not _name(title):
        return []
    matches = lyric_import.search(title, artist, duration)
    result = []
    for row in matches:
        if _name(title) != _name(row["title"]):
            continue
        if artist and _name(artist) != _name(row["artist"]):
            continue
        diff = abs(row["duration"] - duration)
        if not row["duration"] or diff > (max(3, duration * .012) if artist else 1.5):
            continue
        result.append(row)
    result.sort(key=lambda r: (("word", "line", "text").index(r["sync"]),
                               abs(r["duration"] - duration)))
    return result


def _source_options(track, duration, notify, warnings, previous=None):
    if track.jamendo_asset:
        # The Jamendo source already has a creator and license. Do not substitute
        # lyrics from a different catalogue or disclose this request to LRCLIB.
        raw = track.jamendo_asset.lyrics
        if raw:
            try:
                text=lyric_import.prepare(raw)
                yield Source("Jamendo",text["text"],text["fmt"])
            except ValueError as exc:
                warnings.append(str(exc))
        return
    # Explicit sidecars are authoritative. Never replace them with a different edition.
    if track.text:
        if track.text.stat().st_size > 16_000_000:
            raise ValueError("Слишком большой файл субтитров.")
        yield Source(track.typ[1:].upper(), track.text.read_text(encoding="utf-8-sig"), track.typ)
        return
    if previous and previous.get("auto", {}).get("recordId") and previous.get("imported"):
        raw = previous["imported"]
        stats = previous["auto"]
        yield Source("LRCLIB", raw["text"], raw["fmt"], previous["project"]["artist"],
                     stats["recordId"], stats["duration"])
    notify(4, "Поиск текста с таймкодами")
    try:
        matches = candidates(track, duration)
    except ValueError as exc:
        warnings.append(str(exc))
        matches = []
    tags = track.embedded
    # Prefer word-synced versions to line-synced lyrics, with a bounded number of requests.
    for row in [r for r in matches if r["sync"] != "text"][:3]:
        notify(5, "Проверка версии LRCLIB")
        try:
            item = lyric_import.record(row["id"])
            if item["fmt"] != ".lrc":
                continue
            yield Source("LRCLIB", item["text"], item["fmt"], row["artist"], row["id"], row["duration"])
        except ValueError as exc:
            warnings.append(str(exc))
    if tags.get("sync"):
        lines = [f"[{lyric_import._stamp(ms)}]{text}" for ms, text in sorted(tags["sync"])]
        yield Source("ID3", "\n".join(lines), ".lrc")
    if tags.get("lyrics"):
        yield Source("Теги", tags["lyrics"], ".lrc" if tags.get("timed") else ".txt")
    plain = next((r for r in matches if r["sync"] == "text"), None)
    if plain:
        try:
            item = lyric_import.record(plain["id"])
            yield Source("LRCLIB", item["text"], item["fmt"], plain["artist"], plain["id"], plain["duration"])
        except ValueError as exc:
            warnings.append(str(exc))


def _anchors(cues, words):
    expected = [(lyrics.token(word), stamp) for cue in cues if not cue["ad"]
                for word, stamp in zip(cue["text"].split(), cue["times"]) if lyrics.token(word)]
    actual = [w for w in words if not w.get("risk") and w.get("probability", 1) >= .30]
    pairs = lyrics.anchored_pairs([key for key, _ in expected], [lyrics.token(w["word"]) for w in actual])
    if not pairs:
        return len(expected), np.empty((0, 2))
    stamps = np.array([(expected[i][1], actual[j]["start"]) for i,j in pairs.items()])
    errors = stamps[:, 1] - stamps[:, 0]
    # Remove wrong occurrences of repeated words / hooks and gaps in the recognition.
    center = np.median(errors)
    keep = np.abs(errors - center) <= 1.35
    return len(expected), stamps[keep]


def sync_timed(cues, words, duration, *, strict=False):
    """Estimate a robust time map, preserving the order of words and both lanes."""
    total, pairs = _anchors(cues, words)
    count = len(pairs)
    if count < min(5, max(total, 1)) or count/max(total, 1) < (.23 if strict else .12):
        raise ValueError("Мало совпадений текста с вокалом.")
    original, heard = pairs.T
    diffs = heard - original
    median = float(np.median(diffs))
    if abs(median) > 6:
        raise ValueError("Таймкоды расходятся с вокалом больше чем на 6 секунд.")
    # Correct drift with local medians; avoid chasing individual Whisper word errors.
    reference, target = [], []
    for section in np.unique(np.floor(original / 10)):
        mask = np.floor(original / 10) == section
        if mask.sum() < 3:
            continue
        when = float(np.median(original[mask]))
        shift = float(np.median(diffs[mask]))
        if reference:
            bound = .10 * (when-reference[-1])
            prev = target[-1]-reference[-1]
            shift = float(np.clip(shift, prev-bound, prev+bound))
        reference.append(when)
        target.append(when+shift)
    if not reference:
        reference, target = [0.], [median]
    offsets = np.subtract(target, reference)
    def adjust(t):
        return round(min(duration, max(0., t + float(np.interp(t, reference, offsets)))), 4)

    corrected = []
    for cue in cues:
        start, end = adjust(cue["start"]), adjust(cue["end"])
        if end - start < .033:
            continue
        times = [min(end-.0001, adjust(t)) for t in cue["times"]]
        supported = np.any((original >= cue["start"]-2.5) & (original <= cue["end"]+2.5))
        corrected.append(lyrics.cue(cue["text"], start, end, times, cue["ad"],
                                    cue["review"] or not supported))
    if not corrected:
        raise ValueError("После синхронизации все строки оказались за границами записи.")
    residual = np.abs(diffs-np.interp(original, reference, offsets))
    stats = dict(matches=count, words=total, shiftMs=round(median*1000),
                 medianErrorMs=round(float(np.median(residual))*1000),
                 regions=len(reference))
    return corrected, stats


def _repair_compressed_lines(source, words, duration, stats):
    """A broken provider can squeeze an entire verse into its last second."""
    if source.fmt != ".lrc" or stats.get("medianErrorMs", 0) < 120:
        return None
    rows = lyrics.read_lrc(source.text, duration)
    compressed = sum(len(s.split()) for a,b,s,_ in rows if len(s.split())>=4 and (b-a)/len(s.split()) < .07)
    if compressed < max(12, .06*stats["words"]):
        return None
    text = "\n".join(row[2] for row in rows)
    aligned, percent = lyrics.align_text(text, words, duration)
    if percent < 30:
        return None
    # Re-evaluate the alternative on the same recognition. Keep provider timings
    # unless both the number of supported words and their timing improve.
    total, pairs = _anchors(aligned, words)
    if len(pairs) < stats["matches"] * 1.1:
        return None
    error = round(1000 * float(np.median(np.abs(pairs[:,1]-pairs[:,0]))))
    if error >= stats["medianErrorMs"]:
        return None
    fixed = lyrics.normalise(dict(cues=aligned), duration)["cues"]
    return fixed, dict(rebuilt=True, matchPercent=percent, words=total, matches=len(pairs),
                       medianErrorMs=error, originalErrorMs=stats["medianErrorMs"])


def build(track, params, notify, *, force=False):
    saved = track.saved()
    if track.demo or track.typ in (".verse.json", ".json") or (saved and saved["manual"]):
        notify(3, "Используем сохранённую разметку")
        return track.get(params, notify)
    if saved and saved.get("auto") and track.same(saved, params) and not force:
        return saved["project"]
    initial_sign = track.sign
    notify(2, "Анализ трека")
    info = track.info()
    duration = info["duration"]
    doc = dict(**track.identity(), bpm=info["bpm"], phase=info["phase"], offset=0, notes=[])
    warnings = []
    options = _source_options(track, duration, notify, warnings, None if force else saved)
    first = next(options, None)
    words = []
    try:
        words = track.recognise(params, notify, False, info, doc)
    except (ValueError, RuntimeError, OSError) as exc:
        if not first or first.fmt == ".txt":
            raise
        doc["notes"].append("Вокал не удалось распознать. " + str(exc)[:160])
    notify(55, "Сверка текста с вокалом")
    source = first
    stats = {}
    incoming = None
    while source:
        try:
            if source.fmt == ".txt":
                cues, percent = lyrics.align_text(source.text, words, duration)
                if source.record and percent < 26:
                    raise ValueError("Версия текста не совпала с записью.")
                stats = dict(matchPercent=percent)
                note = f"С вокалом совпало {percent}% слов. Остальные отметки интерполированы."
            else:
                cues = lyrics.from_timed(source.text, source.fmt, duration)
                if words:
                    cues, stats = sync_timed(cues, words, duration, strict=bool(source.record and not doc["artist"]))
                    repair = _repair_compressed_lines(source, words, duration, stats)
                    if repair:
                        cues, stats = repair
                        note = (f"В источнике слишком короткие строки. Время пересчитано по вокалу. "
                                f"Совпало {stats['matchPercent']}% слов, остальные отметки интерполированы.")
                    else:
                        note = (f"Сверено слов с вокалом — {stats['matches']} из {stats['words']}. "
                                f"Медианный сдвиг {stats['shiftMs']:+d} мс.")
                elif source.record and not doc["artist"]:
                    raise ValueError("Без исполнителя нужно подтверждение по вокалу.")
                else:
                    stats = dict(timingOnly=True)
                    note = "Сохранены исходные таймкоды без сверки. Проверьте синхронизацию."
                    for cue in cues:cue["review"]=True
            if params["adlibs"] and words:
                cues = lyrics.fill_adlibs(cues, words, duration)
            cues = lyrics.normalise({"cues":cues}, duration)["cues"]
        except ValueError as exc:
            if track.text:
                # An explicit timestamped file wins over low-confidence transcription.
                if source.fmt == ".txt":
                    raise
                cues = lyrics.from_timed(source.text, source.fmt, duration)
                for cue in cues:cue["review"]=True
                note = f"{exc} Сохранены таймкоды файла."
                stats = dict(timingOnly=True)
            else:
                warnings.append(str(exc))
                source = next(options, None)
                continue
        doc["artist"] = doc["artist"] or source.artist
        doc["source"] = source.name + (" + вокал" if not stats.get("timingOnly") else " · таймкоды")
        doc["cues"] = cues
        doc["notes"].append(note)
        if source.record:
            incoming = dict(text=source.text, fmt=source.fmt, source="LRCLIB")
            stats.update(recordId=source.record, duration=source.duration)
        break
    if not source:
        if not words:
            raise ValueError("Нет подходящего текста и не удалось распознать вокал.")
        doc.update(source="Whisper "+params["model"], cues=lyrics.asr_cues(words, duration))
        doc["notes"].append((warnings[-1]+" " if warnings else "") +
                            "Нет подтверждённой версии. Текст получен из вокала, проверьте слова.")
        stats = dict(transcribed=True)
    if track.jamendo_asset:
        doc["notes"].insert(0,track.jamendo_asset.attribution())
        if not source:doc["source"]="Jamendo · "+doc["source"]
    doc = lyrics.normalise(doc, duration)
    video.plan(doc, params)
    notify(57, "Сохранение синхронизации")
    if initial_sign != track.sign:
        raise ValueError("Исходные файлы изменились во время синхронизации.")
    return track.update(doc, params, incoming=incoming, auto=stats)
