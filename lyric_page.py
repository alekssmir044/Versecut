"""Extract visible words or track metadata from a static HTML document."""
import json
import re

from bs4 import BeautifulSoup, Comment, NavigableString


def _short(value):
    if isinstance(value, list) and value:
        value = value[0]
    if isinstance(value, dict):
        value = value.get("name")
    return " ".join(value.split())[:200] if isinstance(value, str) else ""


def _linked_data(soup):
    title = artist = ""
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            doc = json.loads(node.string or "")
        except (ValueError, RecursionError):
            continue
        stack = [doc]
        while stack:
            entry = stack.pop()
            if isinstance(entry, list):
                stack.extend(reversed(entry))
            if not isinstance(entry, dict):
                continue
            stack.extend(v for v in entry.values() if isinstance(v, (list, dict)))
            if entry.get("@type") in ("MusicRecording", "MusicComposition") or "lyrics" in entry:
                title = title or _short(entry.get("name"))
                artist = artist or _short(entry.get("byArtist") or entry.get("artist") or entry.get("author"))
                value = entry.get("lyrics")
                if isinstance(value, list) and value:
                    value = value[0]
                if isinstance(value, dict):
                    value = value.get("text")
                if isinstance(value, str) and value.strip() and not value.startswith(("http:", "https:")):
                    return re.sub(r"(?i)<br\s*/?>", "\n", value).strip(), title, artist
    return "", title, artist


def _metadata(soup, host, title, artist):
    meta = {str(m.get("property") or m.get("name")).lower(): _short(m["content"])
            for m in soup.select("meta[content]")}
    heading = meta.get("og:title") or (_short(soup.title.get_text(strip=True)) if soup.title else "")
    description = meta.get("og:description", "")
    artist = artist or meta.get("music:musician", "") or meta.get("music:artist", "")
    if artist.startswith(("http:", "https:", "spotify:")):
        artist = ""
    if host.endswith(".spotify.com") or host.startswith("music.yandex."):
        fields = re.split(r"\s+[·•]\s+", description, 1)
        if len(fields) == 2:
            artist = artist or fields[0]
    if host == "music.apple.com":
        match = (re.fullmatch(r"(.+) by (.+) on Apple Music", heading)
                 or re.fullmatch(r"Песня «(.+)» \((.+)\) в Apple Music", heading))
        if match:
            return _short(title or match[1]), _short(artist or match[2])
    if heading:
        heading = heading.replace("\u200e", "").split(" | ")[0]
        # Music links commonly carry only a title and artist in the initial HTML.
        match = re.match(r"(.+?) (?:[-–—] )?(?:song (?:(?:and|with) lyrics )?by|песня исполнителя) (.+?)(?: [-–—] Apple Music)?$", heading, re.I)
        if match:
            title, artist = title or match[1], artist or match[2]
        elif host.startswith("music.yandex."):
            if not meta.get("og:title") and heading.startswith("Яндекс Музыка"):
                return "", ""
            title = title or re.split(r" (?:слушать|[-–—] Яндекс)", heading, 1, re.I)[0]
            if not artist and " — " in title:
                title, artist = title.split(" — ", 1)
        elif host.endswith(".spotify.com") or meta.get("og:type") in ("music.song", "song"):
            title = title or re.split(r" - (?:song|песня)", heading, flags=re.I)[0]
        elif re.search(r"\blyrics\b|текст песни|текст и перевод", heading, re.I):
            heading = re.sub(r"(?i)^(?:текст песни|lyrics)[:\s]+|(?:\s*[-–—|:]?\s*)(?:lyrics|текст песни|текст и перевод)\b.*$", "", heading)
            pair = re.split(r"\s+[-–—]\s+", heading, 1)
            if len(pair) == 2:
                artist, title = artist or pair[0], title or pair[1]
            else:
                title = title or heading
    return _short(title), _short(artist)


def _block(node):
    # Inline annotation links are part of the line. Only block elements and <br> break it.
    pieces = []
    for item in node.descendants:
        if isinstance(item, Comment):
            continue
        if isinstance(item, NavigableString):
            pieces.append(str(item))
        elif item.name in ("br", "div", "p", "li", "section", "tr", "h3", "h4"):
            pieces.append("\n")
    lines = [" ".join(line.replace("\u200b", "").split()) for line in "".join(pieces).splitlines()]
    lines = [line for line in lines if line and not re.fullmatch(
        r"(?i)(?:you might also like|\d*embed|lyrics|текст песни|advertisement|реклама|перевод)", line)]
    return "\n".join(lines)


def _lyrics(soup):
    for node in soup.select("script,style,noscript,iframe,button,nav,footer,aside,form,svg,template,"
                            "[hidden],[aria-hidden=true],[data-exclude-from-selection=true],"
                            ".advertisement,.ads,.ad-container,.share,.tooltip,.lyrics-credits"):
        node.decompose()
    for node in soup.select("[style]"):
        if node.attrs and re.search(r"(?:display:\s*none|visibility:\s*hidden)", node.get("style", ""), re.I):
            node.decompose()
    # Providers such as Genius split one song into several annotated sections.
    for selector in ('[data-lyrics-container]:not([data-lyrics-container="false"])', '[data-testid="lyrics-line"]',
                     '.lyrics__content__ok', '.lyrics__content__error', '.lyric-line', '.lyrics-line',
                     '.song-lyrics__paragraph', '.verse[data-verse]'):
        parts = [_block(node) for node in soup.select(selector)]
        if any(parts):
            return "\n".join(filter(None, parts))
    for selector in ('[itemprop="lyrics"] [itemprop="text"]', '[itemprop="lyrics"]', '#lyrics-body-text',
                     '#songLyricsDiv', '#lyric-original', '#lyrics', '.lyrics', '.lyricbox', '.lyric-body',
                     '.songtext', '.song-text', '.song_text', '.lyrics-body', '.lyrics__content',
                     '.track-lyrics', '.songLyrics', '.lyric-content', '.lyrics-content', '.lyrics-text',
                     '.lyrics__text', '.lyric-text', '#songtext', '#song-text', '#lyric', '#text-pesni'):
        nodes = soup.select(selector, limit=100)
        if nodes:
            parts = [_block(node) for node in nodes]
            if any(parts):
                return "\n".join(filter(None, parts))
    # Last resort for other websites, including old pages with an unlabelled <div>.
    # Never offer an entire document, a list of links or a login screen as lyrics.
    candidates = []
    for node in soup.select("pre, article, div, section, p, td, blockquote", limit=4000):
        marker = " ".join([node.get("id", ""), *node.get("class", [])]).lower()
        marked = bool(re.search(r"lyric|song.?text|song.?words|pesn[iy]|tekst.?pes|paroles|letra", marker))
        if not (marked or node.name == "pre" or node.find("br", recursive=False)):
            continue
        if len(node.find_all("a", limit=5)) >= 5:
            continue
        text = _block(node)
        lines = text.splitlines()
        if len(lines) < (2 if marked or node.name == "pre" else 4):
            continue
        if len(text)/len(lines) > 125 or re.search(r"(?i)captcha|access denied|enable javascript|sign in to|войдите в", text):
            continue
        candidates.append((marked, len(lines), text))
        if len(candidates) >= 60:
            break
    return max(candidates)[2] if candidates else ""


def extract(body, host):
    soup = BeautifulSoup(body, "html.parser")
    data, title, artist = _linked_data(soup)
    title, artist = _metadata(soup, host, title, artist)
    # Streaming services may publish only a few sample lines, even in JSON-LD.
    if host == "music.apple.com" or host.endswith(".spotify.com") or host.startswith("music.yandex."):
        return "", title, artist
    return data or _lyrics(soup), title, artist
