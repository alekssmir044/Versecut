"""Jamendo tests use a temporary account, synthetic responses and silent audio."""
from io import BytesIO
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from mutagen.mp4 import MP4

import auto_lyrics
import jamendo
import sound
import studio


ROW = dict(id="42", name="Проверка", artist_name="Студия", duration=3,
           musicinfo=dict(vocalinstrumental="vocal"), lyrics="Тест звука\nПроверка записи",
           audiodownload_allowed=True, license_ccurl="http://creativecommons.org/licenses/by/3.0/",
           audiodownload="https://prod-1.storage.jamendo.com/download/track/42/flac/")


def notify(percent, message):
    pass


class Reply(BytesIO):
    def __init__(self, data=b"", status=200, location=None):
        super().__init__(data)
        self.status = status
        self.length = len(data)
        self.location = location

    def getheader(self, header):
        return self.location if header == "Location" else None


class JamendoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.client = self.root/"config"/"jamendo-client-id"
        self.enterContext(patch.object(jamendo, "CLIENT_FILE", self.client))
        self.http = self.enterContext(patch("jamendo.http.client.HTTPSConnection"))
        self.connection = self.http.return_value
        self.reply()
        self.ws = studio.Workspace(self.root/"in",self.root/"out",False)

    def reply(self, rows=None, **headers):
        data = dict(headers=headers or dict(status="success",code=0),results=rows or [])
        self.connection.getresponse.return_value = Reply(json.dumps(data).encode())

    def login(self):
        jamendo.connect(" localTestId ")
        self.http.reset_mock()

    def test_connect_and_remove(self):
        self.assertFalse(self.ws.describe()["jamendo"]["connected"])
        jamendo.connect(" localTestId ")
        self.assertEqual(self.http.call_args.args[0], "api.jamendo.com")
        path = self.connection.request.call_args.args[1]
        self.assertEqual(parse_qs(urlsplit(path).query)["limit"], ["1"])
        self.assertEqual(self.client.read_text(), "localTestId")
        self.assertEqual(stat.S_IMODE(self.client.stat().st_mode), 0o600)
        self.assertNotIn("localTestId", studio.dump(self.ws.describe()))
        self.assertTrue(self.ws.describe()["jamendo"]["connected"])
        jamendo.disconnect()
        self.assertFalse(self.client.exists())
        with self.assertRaisesRegex(ValueError, "подключите"):
            self.ws.start_jamendo("Студия","Проверка")

    def test_failures_keep_working_setting_and_never_echo_query(self):
        self.login()
        for bad in ("", None, "invalid?client_id=x", "a b c d", "a"*65):
            with self.assertRaises(ValueError):
                jamendo.connect(bad)
        self.http.assert_not_called()
        for code in (11,5):
            self.reply(status="failed",code=code,error_message="client_id=rejectedKey")
            with self.assertRaisesRegex(ValueError, "код "+str(code)) as problem:
                jamendo.connect("rejectedKey")
            self.assertNotIn("rejectedKey",str(problem.exception))
        for reply in (Reply(b"not JSON"),Reply(status=429),Reply(status=401),
                      Reply(status=302,location="https://example.org/"),Reply(b'{"headers":{}}')):
            self.http.reset_mock()
            self.connection.getresponse.return_value=reply
            with self.assertRaises(ValueError):
                jamendo.connect("rejectedKey")
            self.assertEqual(self.http.call_count,1)
            self.assertEqual(self.client.read_text(),"localTestId")

    def test_suggestions_require_grant_and_download(self):
        self.login()
        excluded = [dict(ROW,license_ccurl="https://creativecommons.org/licenses/"+name+"/4.0/")
                    for name in ("by-nd","by-sa","by-nc","by-nc-sa","by-nc-nd","by-unknown")]
        excluded.extend([dict(ROW,musicinfo={"vocalinstrumental":"instrumental"}),
                         dict(ROW,license_ccurl="https://example.org/licenses/by/4.0/"),
                         dict(ROW,license_ccurl=None),dict(ROW,audiodownload_allowed="false"),
                         dict(ROW,audiodownload_allowed=False),dict(ROW,audiodownload="",audio="stream")])
        self.reply(excluded+[ROW,dict(ROW,id="43",license_ccurl="https://creativecommons.org/publicdomain/zero/1.0/")])
        items=jamendo.suggestions()
        self.assertEqual([r["license"] for r in items],["CC BY 3.0","CC0 1.0"])
        self.assertNotIn("audiodownload",studio.dump(items))
        self.assertNotIn("localTestId",studio.dump(items))
        for row in excluded:
            with self.assertRaises(ValueError):
                jamendo._download(row,self.root/"refuse",notify)
        self.assertEqual(self.http.call_count,1)

    def test_title_artist_and_selected_id_must_match(self):
        for row in (dict(ROW,artist_name="Другая студия"),dict(ROW,name="Проверка (live)"),dict(ROW,id=43)):
            self.reply([row])
            with self.assertRaisesRegex(ValueError,"Такого трека"):
                jamendo._match("test","Студия","Проверка","42")
        self.reply([ROW])
        self.assertEqual(jamendo._match("test","студия","проверка")["id"],"42")
        params=parse_qs(urlsplit(self.connection.request.call_args.args[1]).query)
        self.assertEqual(params["artist_name"],["студия"])
        self.assertEqual(params["audiodlformat"],["flac"])
        self.assertIn("lyrics",params["include"][0])

    def test_media_requests_reject_untrusted_hosts_redirects_and_bad_sizes(self):
        for url in ("http://storage.jamendo.com/d", "https://jamendo.com.example.org/d", "https://127.0.0.1/d",
                    "https://user@storage.jamendo.com/d","https://jamendo.com:8888/d"):
            with self.assertRaises(ValueError):
                jamendo._download(dict(ROW,audiodownload=url),self.root/"unsafe",notify)
        self.http.assert_not_called()
        self.connection.getresponse.return_value=Reply(status=302, location="https://example.com/track")
        with self.assertRaises(ValueError):
            jamendo._download(ROW,self.root/"unsafe",notify)
        self.assertEqual(self.http.call_count,1)
        payload=Reply(b"bad")
        payload.length=jamendo.MAX_AUDIO+1
        self.connection.getresponse.return_value=payload
        with self.assertRaisesRegex(ValueError, "160"):
            jamendo._download(ROW,self.root/"unsafe",notify)
        self.assertFalse((self.root/"unsafe").exists())

    @staticmethod
    def silence(fmt):
        return subprocess.check_output([sound.ffmpeg(),"-nostdin","-loglevel","error","-f","lavfi",
            "-i","anullsrc=r=44100:cl=stereo","-t","3","-f",fmt,"pipe:1"])

    def test_mp3_fallback_only_if_reauthorised(self):
        self.login()
        mp3=dict(ROW,audiodownload=ROW["audiodownload"].replace("/flac/","/mp32/"))
        for changed in (dict(mp3,audiodownload_allowed=False),dict(mp3,id=43),dict(mp3,name="Иная запись")):
            self.connection.getresponse.side_effect=[Reply(status=404)]
            with patch.object(jamendo,"_api",side_effect=[[ROW],[changed]]):
                with self.assertRaisesRegex(ValueError,"не подтвердил"):
                    jamendo.acquire(self.root,"Студия","Проверка",None,notify)
        self.connection.getresponse.side_effect=[Reply(status=406), Reply(self.silence("mp3"))]
        with patch.object(jamendo,"_api",side_effect=[[ROW],[mp3]]) as api:
            asset=jamendo.acquire(self.root,"Студия","Проверка",None,notify)
        self.assertEqual(asset.credit["format"],"MP3")
        self.assertEqual(api.call_args.kwargs["id"],ROW["id"])
        self.assertEqual(api.call_args.kwargs["audiodlformat"],"mp32")
        self.assertNotIn("localTestId",str(self.connection.request.call_args))

    def test_download_refused_has_no_fallback(self):
        self.login()
        self.connection.getresponse.return_value=Reply(status=403)
        with patch.object(jamendo,"_api",return_value=[ROW]) as api:
            with self.assertRaisesRegex(ValueError,"403"):
                jamendo.acquire(self.root,"Студия","Проверка",None,notify)
        self.assertEqual(api.call_count,1)

    def test_missing_lyrics_keeps_recognition_local(self):
        asset=jamendo.Asset(self.root/"sample.flac",jamendo._public(ROW),"")
        track=studio.Track(asset.path,None,None,self.ws.out,jamendo_asset=asset)
        with patch("lyric_import.search") as lookup:
            self.assertEqual(list(auto_lyrics._source_options(track,3,notify,[])),[])
            lookup.assert_not_called()

    def test_cancel_removes_temporary_files(self):
        self.login()
        def cancel(pct,message):
            if pct>1:raise studio.Stopped()
        self.connection.getresponse.return_value=Reply(b"data")
        with patch.object(jamendo,"_api",return_value=[ROW]), self.assertRaises(studio.Stopped):
            jamendo.render(self.ws.out,self.ws.options,"Студия","Проверка",None,cancel)
        self.assertFalse(list(self.ws.out.iterdir()))

    def test_render_with_credits_and_no_raw_audio_or_credentials(self):
        self.login()
        # Writing FLAC to a regular file allows FFmpeg to fill in the duration.
        sample=self.root/"sample.flac"
        subprocess.run([sound.ffmpeg(),"-nostdin","-loglevel","error","-f","lavfi","-i",
                        "anullsrc=r=44100:cl=stereo","-t","3",str(sample)],check=True)
        self.connection.getresponse.return_value=Reply(sample.read_bytes())
        words=[dict(word=text,start=.2+i*.5,end=.55+i*.5,probability=.92)
               for i,text in enumerate(ROW["lyrics"].split())]
        params=studio.settings(dict(height=720,fps=24))
        with (patch.object(jamendo,"_api",return_value=[ROW]),patch("lyric_import.search") as search,
              patch("sound.transcribe",return_value=words)):
            mp4,credit=jamendo.render(self.ws.out,params,"Студия","Проверка",None,notify)
            search.assert_not_called()
        self.assertEqual(credit["format"],"FLAC")
        self.assertTrue(mp4.is_file())
        self.assertEqual(list(self.ws.out.iterdir()),[mp4.parent])
        self.assertEqual({p.suffix for p in mp4.parent.iterdir()},{".txt",".srt",".json",".mp4"})
        credits=mp4.with_suffix(".credits.txt").read_text()
        self.assertIn(credit["url"],credits)
        self.assertIn(credit["licenseUrl"],credits)
        self.assertEqual(MP4(mp4).tags["\xa9cmt"][0],credits.strip())
        self.assertIn("Jamendo",studio.obj(mp4.with_suffix(".verse.json"))["source"])
        for path in mp4.parent.iterdir():
            self.assertNotIn(b"localTestId",path.read_bytes())
