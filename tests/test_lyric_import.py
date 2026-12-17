"""Offline test cases for HTML, LRCLIB and applying lyrics to a local project."""
import contextlib
import io
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
import wave

import lyric_fetch
from lyric_fetch import Page
import lyric_import
import lyric_page
import lyrics
import studio


class CatalogueTests(unittest.TestCase):
    def test_rank_by_identity_duration_then_sync(self):
        track = dict(trackName="Север", artistName="Группа А", duration=91, hasPlainLyrics=True)
        payload = [dict(track, id=1), dict(track, id=2, duration=99, hasSyncedLyrics=True),
                   dict(track, id=3, duration=92, hasWordSync=True),
                   dict(track, id=4, hasSyncedLyrics=True), dict(track, id=5, instrumental=True),
                   dict(track, id=6, trackName="Север (live)", hasWordSync=True)]
        with patch("lyric_import._api", return_value=payload) as lookup:
            matches = lyric_import.search("север", "Группа А", 91)
        self.assertEqual([m["id"] for m in matches], [3, 4, 1, 2, 6])
        self.assertIn("artist_name=", lookup.call_args.args[0])

    def test_fallback_and_empty(self):
        with patch("lyric_import._api", side_effect=[[], []]) as lookup:
            self.assertEqual(lyric_import.search("Название", "Автор"), [])
        self.assertIn("?q=", lookup.call_args.args[0])
        with self.assertRaises(ValueError):
            lyric_import.search(" ")

    def test_word_start_and_end_times(self):
        raw = """lines:
- text: Первый тест
  start_ms: 205
  end_ms: 1610
  words:
    - {text: Первый, start_ms: 205}
    - {text: тест, start_ms: 1015}
- text: Ещё строка
  start_ms: 2010
  end_ms: 4800
"""
        payload = dict(hasWordSync=True, lyricsfile=raw, syncedLyrics="[00:00]fallback")
        with patch("lyric_import._api", return_value=payload) as lookup:
            result = lyric_import.from_url("https://lrclib.net/tracks/21?foo=bar")
        lookup.assert_called_once_with("get/21")
        cues = lyrics.from_timed(result["text"], result["fmt"], 5.)
        self.assertEqual(cues[0]["times"], [.205, 1.015])
        self.assertEqual(cues[0]["end"], 1.61)
        self.assertEqual(cues[1]["end"], 4.8)

    def test_bad_word_sync_falls_back_to_lines(self):
        row = dict(hasWordSync=True, lyricsfile="lines: &x [*x]", syncedLyrics="[00:01]время")
        with patch("lyric_import._api", return_value=row):
            self.assertEqual(lyric_import.record(27)["text"], row["syncedLyrics"])
        with self.assertRaises(ValueError):
            lyric_import.record("../local")

    def test_plain_or_no_words(self):
        with patch("lyric_import._api", side_effect=[{"plainLyrics": "Строка"}, {"instrumental": True}]):
            self.assertEqual(lyric_import.record(1)["fmt"], ".txt")
            with self.assertRaises(ValueError):
                lyric_import.record(2)


class LinkTests(unittest.TestCase):
    def parse(self, s, host="example.org"):
        return lyric_page.extract(s, host)

    def test_annotated_sections_and_repeats(self):
        body = """<title>Автор — Заголовок Lyrics | Genius</title><nav>Главная</nav>
                <div data-lyrics-container="true"><a>Раз</a> и <b>два</b><br/>Три &amp; четыре
                <span data-exclude-from-selection="true">Реклама</span></div>
                <div data-lyrics-container="true">Раз и два<br/>Три &amp; четыре</div>"""
        text, title, artist = self.parse(body)
        self.assertEqual((title, artist), ("Заголовок", "Автор"))
        self.assertEqual(text.splitlines(), ["Раз и два", "Три & четыре"]*2)

    def test_json_ld(self):
        body = """<script type="application/ld+json">{"@graph":[{"@type":"MusicRecording",
            "name":"Запись","byArtist":{"name":"Автор"},"lyrics":{"text":"Здесь<br>текст"}}]}</script>"""
        self.assertEqual(self.parse(body), ("Здесь\nтекст", "Запись", "Автор"))

    def test_markup_and_unlabelled_blocks(self):
        self.assertEqual(self.parse('<div itemprop="lyrics"><p>Один</p><p>Два</p></div>')[0], "Один\nДва")
        self.assertEqual(self.parse("<div>1<br>2<br>3<br>4</div>")[0], "1\n2\n3\n4")
        self.assertEqual(self.parse('<div id="lyrics"><script>alert(1)</script>До<br>После</div>')[0], "До\nПосле")
        self.assertEqual(self.parse("<main><p>Sign in to see the lyrics</p></main>")[0], "")

    def test_streaming_services_never_return_short_previews(self):
        for domain, title, desc in (("open.spotify.com", "Трек", "Группа · Альбом · 2025"),
                                    ("music.yandex.ru", "Трек", "Группа • Трек • 2025"),
                                    ("music.apple.com", "Песня «Трек» (Группа) в Apple Music", ""),
                                    ("music.apple.com", "Трек by Группа on Apple Music", "")):
            page = f'<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}"><div id="lyrics">Фрагмент</div>'
            self.assertEqual(self.parse(page, domain), ("", "Трек", "Группа"))

    def test_direct_text_and_json(self):
        url = "https://example.org/files/song.lrc"
        page = Page(url, "application/octet-stream", "[00:02.03]Запись".encode("cp1251"))
        with patch("lyric_import.fetch", return_value=page):
            self.assertEqual(lyric_import.from_url(url)["text"], "[00:02.03]Запись")
        data = Page(url, "application/json", json.dumps({"syncedLyrics": "[00:02]OK"}).encode())
        with patch("lyric_import.fetch", return_value=data):
            self.assertEqual(lyric_import.from_url(url)["fmt"], ".lrc")

    def test_no_false_text_on_blocked_or_missing_page(self):
        url = "https://example.org/track"
        for reply in (Page(url,"text/html",b"<main>Login</main>"),
                      Page(url,"application/json",b'{"error":"denied"}'),
                      Page(url,"application/octet-stream",b"\0\0")):
            with patch("lyric_import.fetch", return_value=reply), self.assertRaises(ValueError):
                lyric_import.from_url(url)

    def test_private_targets_and_redirects(self):
        with patch("lyric_fetch.socket.create_connection") as connect:
            for url in ("file:///etc/passwd", "ftp://example.org/song", "https://a:b@example.org",
                        "http://localhost:8000", "https://example.org:8080", "http://127.0.0.1",
                        "http://[::1]/", "http://[::ffff:127.0.0.1]", "http://10.0.0.3", "http://169.254.169.254/"):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    lyric_fetch.fetch(url)
            fake = [(socket.AF_INET, 1, 6, '', (ip, 80)) for ip in ('1.1.1.1', '192.168.1.1')]
            with patch("lyric_fetch.socket.getaddrinfo", return_value=fake), self.assertRaises(ValueError):
                lyric_fetch.fetch("http://example.org")
            real = lyric_fetch._request
            def redirect(url, deadline):
                if url == "https://example.org/":
                    return 302, {"Location": "https://127.0.0.1/"}, None
                return real(url, deadline)
            with patch("lyric_fetch._request", side_effect=redirect), self.assertRaises(ValueError):
                lyric_fetch.fetch("https://example.org/")
            connect.assert_not_called()

    def test_retry_after(self):
        with patch("lyric_fetch._next_request", 0), patch("lyric_fetch._request", return_value=(429, {"Retry-After":"5"}, None)) as get:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    lyric_fetch.fetch("https://lrclib.net/api/get/11")
            get.assert_called_once()


class ApplyTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.src = self.root/"in"
        self.src.mkdir()
        self.audio = self.src/"Автор - Пример.wav"
        with wave.open(str(self.audio), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", ""))
            file.writeframes(bytes(5*16000*2))
        self.side = self.audio.with_suffix(".lrc")
        self.side.write_text("[00:01]Было", encoding="utf8")
        self.ws = studio.Workspace(self.src, self.root/"out", example=False)
        self.uid = next(iter(self.ws.tracks))

    def apply(self, text):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return self.ws.import_lyrics(self.uid, text, "Предпросмотр", sync=True)

    def test_change_with_undo_and_reopen(self):
        initial = self.ws.inspect(self.uid)
        self.assertEqual(initial["lookup"], {"artist":"Автор", "title":"Пример"})
        doc = initial["doc"]
        doc.update(title="Новое имя", offset=.25)
        self.ws.edit(self.uid, doc)
        with patch("sound.transcribe", side_effect=AssertionError("unneeded ASR")):
            self.assertEqual(self.apply("[00:00.25]Стало")["done"], 1)
        self.assertEqual(self.side.read_text(encoding="utf8"), "[00:01]Было")
        reopened = studio.Workspace(self.src, self.root/"out")
        new = reopened.inspect(self.uid)
        self.assertEqual(new["doc"]["title"], "Новое имя")
        self.assertEqual(new["doc"]["offset"], .25)
        self.assertEqual(new["doc"]["cues"][0]["text"], "Стало")
        self.assertTrue(new["undo"])
        self.assertEqual(reopened.edit(self.uid, None, True)["doc"], doc)

    def test_failed_import_keeps_saved_version(self):
        old = self.ws.inspect(self.uid)["doc"]
        self.assertEqual(self.apply("[09:00]Вне трека")["errors"], 1)
        with patch("sound.transcribe", return_value=[]):
            self.assertEqual(self.apply("Другие слова")["errors"], 1)
        self.assertEqual(self.ws.inspect(self.uid)["doc"], old)

    def test_plain_text_alignment_and_headers(self):
        words = [dict(word=w, start=i*.5, end=i*.5+.3) for i,w in enumerate("Первый тест второй тест".split())]
        with patch("sound.transcribe", return_value=words):
            self.assertEqual(self.apply("\ufeff[Куплет]\r\nПервый тест\r\nвторой тест")["done"], 1)
        doc = self.ws.inspect(self.uid)["doc"]
        self.assertIn("Whisper", doc["source"])
        self.assertEqual([c["text"] for c in doc["cues"]], ["Первый тест", "второй тест"])

    def test_preserve_source_after_edit_and_batch_prepare(self):
        original = "[00:00.12]Импорт"
        with patch("lyric_import.fetch", side_effect=AssertionError("offline")):
            self.assertEqual(self.apply(original)["done"], 1)
            doc = self.ws.inspect(self.uid)["doc"]
            doc["cues"][0]["text"] = "Правка"
            self.ws.edit(self.uid, doc)
            self.ws.refresh()
            fresh = self.ws.track(self.uid).get(self.ws.options, lambda *a: None)
            self.assertEqual(fresh["cues"][0]["text"], "Правка")
            self.assertEqual(self.ws.inspect(self.uid)["imported"]["text"], original)

    def test_srt_without_empty_separator(self):
        text = "1\n00:00:00,300 --> 00:00:01,200\nПервая\n2\n00:00:01,300 --> 00:00:02,200\nВторая"
        self.assertEqual(self.apply(text)["done"], 1)
        doc = self.ws.inspect(self.uid)["doc"]
        self.assertEqual([c["text"] for c in doc["cues"]], ["Первая", "Вторая"])

    def test_subtitles_and_adlib(self):
        for header in ("", "WEBVTT\r\n\r\n"):
            text = header+"1\r\n00:00:00,123 --> 00:00:01,100\r\nТекст\r\n\r\n2\r\n00:01.200 --> 00:02.400\r\nДалее"
            self.assertEqual(self.apply(text)["done"], 1)
            self.assertEqual([c["start"] for c in self.ws.inspect(self.uid)["doc"]["cues"]], [.123, 1.2])
        self.assertEqual(self.apply("[00:00.40]Раз <00:00.60>два <00:01.20>(эхо)<00:01.90>")["done"], 1)
        lead, echo = self.ws.inspect(self.uid)["doc"]["cues"]
        self.assertEqual(lead["times"], [.4, .6])
        self.assertTrue(echo["ad"])
        self.assertEqual(echo["times"], [1.2])

    def test_demo_and_invalid_input(self):
        for value in (" ", "[Припев]", "\x00mp3", "[00:foo]"):
            with self.assertRaises(ValueError):
                self.apply(value)
        self.ws.track(self.uid).demo = True
        with self.assertRaises(ValueError):
            self.apply("[00:00]Демо")


if __name__ == "__main__":
    unittest.main()
