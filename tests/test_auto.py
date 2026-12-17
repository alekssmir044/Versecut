"""Offline regression cases for automatic matching, syncing and batch export."""
import contextlib
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import wave

import auto_lyrics
import lyrics
import recordings
import studio


SAMPLE = "Первая проверка записи вторая проверка звука"
LRC = ("[00:00.10]<00:00.10>Первая <00:00.40>проверка <00:00.70>записи<00:01.00>\n"
       "[00:01.10]<00:01.10>вторая <00:01.40>проверка <00:01.70>звука<00:02.00>")
MATCH = dict(title="Песня", artist="Автор", duration=3, id=42, sync="word")


def voice():
    return [dict(word=text, start=t+.2, end=t+.4, probability=.95)
            for text,t in zip(SAMPLE.split(), (.1,.4,.7,1.1,1.4,1.7))]


def silence(path, rate=16000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setparams((1,2,rate,0,"NONE",""))
        f.writeframes(bytes(3*2*rate))


class AutoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.audio = self.root/"in"/"02 - Автор - Песня.wav"
        silence(self.audio)
        self.ws = studio.Workspace(self.audio.parent,self.root/"out",False)
        self.track = next(iter(self.ws.tracks.values()))
        self.ws.options["height"]=720

    def run_job(self, action="export"):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return self.ws.start(list(self.ws.tracks),action,sync=True,automatic=True)

    def test_title_normalization_and_cover_filter(self):
        self.assertEqual(self.track.identity(),dict(title="Песня",artist="Автор"))
        self.assertEqual(studio.names("01. Группа — Название"),("Название","Группа"))
        self.assertEqual(studio.names("50 Cent - 21 Questions"),("21 Questions","50 Cent"))
        rows = [dict(MATCH, artist="Другой"), dict(MATCH,duration=32),
                dict(MATCH,title="Песня (Live)"),dict(MATCH,id=2,sync="line"), MATCH]
        with patch("lyric_import.search",return_value=rows):
            self.assertEqual([m["id"] for m in auto_lyrics.candidates(self.track,3)], [42,2])

    def test_offset_matches_vocal(self):
        cues=lyrics.from_timed(LRC,".lrc",3)
        aligned,stats=auto_lyrics.sync_timed(cues, voice(), 3)
        self.assertEqual(stats["shiftMs"],200)
        self.assertEqual([t for cue in aligned for t in cue["times"]],[.3,.6,.9,1.3,1.6,1.9])
        self.assertEqual(aligned[-1]["end"],2.2)
        with self.assertRaises(ValueError):
            auto_lyrics.sync_timed(cues, [dict(w,word="другое") for w in voice()],3)

    def test_damaged_compressed_timing(self):
        tokens=[f"слово{i}" for i in range(40)]
        words=[dict(word=w,start=.2+i*.3,end=.45+i*.3) for i,w in enumerate(tokens)]
        lines = [f"[00:{n:02}.00]"+" ".join(tokens[i:i+8])+f"<00:{n:02}.32>"
                 for n,i in enumerate(range(0,40,8))]
        source=auto_lyrics.Source("LRCLIB","\n".join(lines),".lrc")
        result=auto_lyrics._repair_compressed_lines(source,words,14,dict(medianErrorMs=300,words=40,matches=16))
        self.assertTrue(result[1]["rebuilt"])
        self.assertGreater(result[0][-1]["end"],11)

    def test_automatic_export_and_resume(self):
        with (patch("lyric_import.search",return_value=[MATCH]) as lookup,
              patch("lyric_import.record",return_value=dict(fmt=".lrc",text=LRC)),
              patch("sound.transcribe",return_value=voice()) as asr):
            self.assertEqual(self.run_job()["done"],1)
            self.assertEqual(self.run_job()["skipped"],1)
            self.assertEqual(lookup.call_count,1)
            self.assertEqual(asr.call_count,1)
            self.assertTrue(self.ws.describe()["items"][0]["ready"])
            self.ws.options["fps"]=30
            self.assertEqual(self.run_job()["done"],1)
            self.assertEqual(lookup.call_count,1)
            for suffix in (".mp4",".verse.json",".srt"):
                self.assertTrue(self.track.product(suffix).is_file())
            doc=self.track.saved()
            self.assertEqual(doc["auto"]["matches"],6)
            self.assertEqual(doc["imported"]["text"],LRC)
            self.assertEqual(doc["project"]["cues"][0]["start"],.3)
            self.ws.options["language"]="ru"
            self.assertFalse(self.ws.describe()["items"][0]["ready"])
            self.assertEqual(self.run_job("prepare")["done"],1)
            self.assertEqual(lookup.call_count,1)

    def test_wrong_record_is_not_applied(self):
        wrong=LRC.replace("проверка","лишние").replace("записи","фразы").replace("звука","слова")
        with (patch("lyric_import.search",return_value=[MATCH]),
              patch("lyric_import.record",return_value=dict(fmt=".lrc",text=wrong)),
              patch("sound.transcribe",return_value=voice())):
            self.assertEqual(self.run_job("prepare")["done"],1)
        self.assertTrue(self.track.saved()["auto"]["transcribed"])
        self.assertNotIn("imported",self.track.saved())

    def test_offline_fallback_and_isolated_failure(self):
        (self.audio.parent/"bad.mp3").write_bytes(b"")
        self.ws.refresh()
        with (patch("lyric_import.search",side_effect=ValueError("Нет сети")),
              patch("sound.transcribe",return_value=voice())):
            result=self.run_job("prepare")
        self.assertEqual((result["done"],result["errors"]),(1,1))
        self.assertIn("Whisper",self.track.saved()["project"]["source"])

    def test_manual_edits_and_sidecars_have_priority(self):
        self.audio.with_suffix(".lrc").write_text(LRC,encoding="utf8")
        self.ws.refresh()
        with (patch("lyric_import.search",side_effect=AssertionError("no network")),
              patch("sound.transcribe",return_value=voice())):
            self.assertEqual(self.run_job("prepare")["done"],1)
            project=self.ws.inspect(self.track.uid)["doc"]
            project["title"]="Ручная правка"
            self.ws.edit(self.track.uid,project)
            self.ws.options["model"]="base"
            with patch("sound.transcribe",side_effect=AssertionError("no ASR")):
                self.assertEqual(self.run_job("prepare")["done"],1)
        self.assertEqual(self.ws.inspect(self.track.uid)["doc"],project)
        self.assertEqual(self.audio.with_suffix(".lrc").read_text(encoding="utf8"), LRC)

    def test_scan_triggers_once_per_batch(self):
        silence(self.audio.parent/"second.wav")
        with patch.object(self.ws,"start") as start:
            self.ws.scan(automatic=True)
            start.assert_called_once_with(list(self.ws.tracks),"export",automatic=True)
            self.assertEqual(len(self.ws.tracks),2)
            self.ws.options["autoQueue"]=False
            self.ws.scan(automatic=True)
            self.ws.scan()
            self.assertEqual(start.call_count,1)

    def test_best_uploaded_quality(self):
        better=self.audio.parent/"copies"/self.audio.name
        silence(better,44100)
        with patch("recordings._download",side_effect=AssertionError("no remote request")):
            match=recordings.find(self.ws,"Песня","Автор")
        self.assertEqual(match.audio,better.resolve())

    def test_unavailable_title_does_not_trigger_music_download(self):
        with patch("recordings._download") as download, self.assertRaises(ValueError):
            recordings.find(self.ws,"Нет трека","Тест")
        download.assert_not_called()
        with self.assertRaises(ValueError):
            recordings._download("../", self.root/"unexpected")

    def test_manifest_and_download_integrity(self):
        catalogue=recordings.catalogue()
        self.assertGreater(len(catalogue),3000)
        self.assertTrue(all(n.isdigit() and 1900<=r[1]<=1922 and r[2] and r[3]>0 and len(r[4])==32
                            for n,r in catalogue.items()))
        payload=self.audio.read_bytes()
        record=["Test",1912,["Vocalist"],len(payload),hashlib.md5(payload,usedforsecurity=False).hexdigest()]
        with (patch("recordings.catalogue",return_value={"42":record}),
              patch("recordings.http.client.HTTPSConnection") as connection):
            def response():
                stream=io.BytesIO(payload)
                stream.status=200
                stream.length=len(payload)
                return stream
            connection.return_value.getresponse.side_effect=response
            recordings._download("42",self.root/"copy.wav")
            self.assertEqual((self.root/"copy.wav").read_bytes(),payload)
            record[-1]="f"*32
            with self.assertRaises(ValueError):
                recordings._download("42",self.root/"invalid.wav")


if __name__=="__main__":
    unittest.main()
