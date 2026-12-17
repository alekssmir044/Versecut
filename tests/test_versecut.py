"""Run from the application directory with python -m unittest discover -s tests -v."""
import contextlib, io, json, math, os, shutil, subprocess, tempfile, unittest, uuid, wave
from pathlib import Path
from unittest.mock import patch
import numpy as np
import lyrics, video, studio, sound

class CueTests(unittest.TestCase):
    def test_lrc(self):
        rows=lyrics.from_timed("[offset:100]\n[00:01.10][00:02.10]<00:01.10>Раз <00:01.40>два\n[00:03.10]Три",'.lrc',4)
        self.assertAlmostEqual(rows[0]["times"][1],1.3)
        self.assertAlmostEqual(rows[1]["times"][1],2.3)
        self.assertEqual(len(rows),3)

    def test_vtt_and_srt(self):
        for suf in [".vtt",".srt"]:
            cues=lyrics.from_timed("1\n00:00:00.000 --> 00:00:01,040\n<b>Слова</b>\n(Эхо)\n\n",suf,2)
            self.assertEqual(cues[0]['text'],'Слова')
            self.assertTrue(cues[1]['ad'])
            doc=lyrics.normalise({"cues":cues},2)
            self.assertIn('(Эхо)',lyrics.make_srt(doc))

    def test_txt_anchor(self):
        data=[dict(word=t,start=i*.3,end=(i+1)*.3) for i,t in enumerate('one two three four'.split())]
        cues,m=lyrics.align_text('[A]\none two\n(three)\nfour',data,2.)
        self.assertEqual(m,100)
        self.assertAlmostEqual(cues[1]['start'],.6)
        self.assertTrue(cues[1]["ad"])
        self.assertEqual(lyrics.anchored_pairs(["é","r","r","s"],["é","r","r","s"]),dict(enumerate(range(4))))

    def test_adlib(self):
        w=[dict(word='ooh',start=.3,end=.6,probability=.88)]
        a=[lyrics.cue('тест',0,.9)]
        b=lyrics.fill_adlibs(a,w,2)
        self.assertEqual(len(b),2);self.assertTrue(b[1]['ad'] and b[1]['review'])
        self.assertEqual(len(lyrics.fill_adlibs(b,w,2)),2)

    def test_no_blank_words_or_unsafe_times(self):
        for entry in [{"start":0,"end":1,"text":"  "},{"start":float("nan"),"end":1,"text":"a"},
                      {"start":0,"end":1,"text":"a b","times":[0,2]}]:
            with self.assertRaises(ValueError):lyrics.normalise({"cues":[entry]},2)
        with self.assertRaises(ValueError):
            lyrics.normalise({"cues":[lyrics.cue("a",0,1),lyrics.cue("b",.8,1.4)]},2)

    def test_repeated_attacks(self):
        words=[{'word':'ah','start':.2*i,'end':.2*i+.17} for i in range(20)]
        a,n=lyrics.scrub_repeats(words)
        self.assertGreater(n,0)
        self.assertEqual(lyrics.scrub_repeats(words[:4])[1],0)
        p=lyrics.normalise({"cues":lyrics.asr_cues(a,4.5)},4.5)
        self.assertGreater(len(p['cues']),0)

    def test_language_and_timing(self):
        p=lyrics.normalise(dict(title="Ролик",bpm=188,cues=[lyrics.cue("Привет мир",.8,2),
            lyrics.cue("да",1,1.4,ad=True)]),2.13)
        for fps in (24,30):
            for m in ('word','grow','phrase'):
                timeline=video.plan(p,{"display":m,"fps":fps})
                blocks=list(video.framesets(timeline))
                self.assertEqual(sum(b-a for a,b,*_ in blocks),math.ceil(fps*2.13))
                self.assertTrue(all(z[4]==1 for z in timeline['rows'] if z[3]=='lead'))
                self.assertTrue(all((y-x)>=fps*.48 for x,y in zip(timeline['flips'],timeline['flips'][1:])))
        self.assertEqual(video.plan(p,{"inversion":"dark"})["flips"],[])
        draw=video.draw([z for z in timeline['rows'] if z[3]=='lead'],False,720)
        self.assertEqual(len(draw),720*1280)
        self.assertEqual(max(draw),235)

    def test_project_offset(self):
        p=lyrics.normalise(dict(title='A',offset=.15,cues=[lyrics.cue('B',.35,1)]),1.4)
        self.assertIn('00:00:00,500',lyrics.make_srt(p))
        self.assertEqual(video.plan(p,{"fps":24})["rows"][0][0],12)
        self.assertEqual(lyrics.normalise(p,1.4),p)

    def test_clean_install_without_private_demo(self):
        with tempfile.TemporaryDirectory() as root, patch.object(studio,"HOME",Path(root)):
            ws=studio.Workspace(Path(root)/'in',Path(root)/'out')
            self.assertEqual(ws.describe()["items"],[])
            self.assertFalse(ws.busy)
            demo=Path(root)/"Example"
            demo.mkdir()
            with wave.open(str(demo/"sample.wav"),"wb") as f:
                f.setparams((1,2,16000,0,"NONE",""))
                f.writeframes(bytes(64000))
            studio.store(demo/"sample.verse.json",dict(cues=[lyrics.cue("Проверка",.2,1)]))
            ws.refresh()
            t=next(iter(ws.tracks.values()))
            self.assertTrue(t.demo)
            self.assertEqual(t.info()["duration"],2)
            self.assertEqual(len(ws.inspect(t.uid)["doc"]["cues"]),1)

class Batch(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.root=Path(self.folder.name)
        self.src=self.root/'in';self.src.mkdir()
        self.dst=self.root/'out'
        self.sample=self.src/'тест.wav'
        with wave.open(str(self.sample),"wb") as f:
            f.setparams((1,2,44100,0,"NONE",""))
            f.writeframes(bytes(2*round(1.52*44100)))
        self.sample.with_suffix(".lrc").write_text("[00:00.05]TEST\n[00:00.32]SECOND LINE",encoding="utf-8")
    def tearDown(self):self.folder.cleanup()
    def workspace(self):
        ws=studio.Workspace(self.src,self.dst,False)
        ws.configure({'height':720})
        return ws
    def work(self,ws,step='export'):
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            return ws.start(list(ws.tracks),step,sync=True)
    def test_retry_and_preserve_edits(self):
        ws=self.workspace()
        status=self.work(ws);self.assertEqual(status["done"],1)
        t=next(iter(ws.tracks.values()))
        self.assertTrue(t.product('.mp4').stat().st_size>5000)
        self.assertEqual(self.work(ws)['skipped'],1)
        proj=ws.inspect(t.uid)['doc'];proj["title"]="Edit"
        ws.edit(t.uid,proj)
        self.assertFalse(ws.inspect(t.uid)['ready'])
        self.assertEqual(ws.inspect(t.uid)['doc']['title'],'Edit')
        ws.edit(t.uid,None,True);self.assertTrue(ws.inspect(t.uid)['ready'])
        t.product('.srt').unlink()
        self.assertEqual(self.work(ws)['done'],1)
    def test_skip_bad_and_voice(self):
        (self.src/'bad.mp3').write_bytes(b"")
        shutil.copy(self.sample,self.src/'тест.vocals.wav')
        ws=self.workspace()
        self.assertEqual(len(ws.tracks),2)
        status=self.work(ws,'prepare')
        self.assertEqual((status['done'],status['errors']),(1,1))
    def test_one_hundred_entries(self):
        for i in range(99):
            (self.src/(str(i)+'.wav')).touch()
        self.assertEqual(len(self.workspace().tracks),100)
    def test_sidecar_priority(self):
        self.sample.with_suffix('.txt').write_text('no',encoding='utf-8')
        ws=self.workspace()
        t=next(iter(ws.tracks.values()))
        self.assertEqual(t.typ,'.lrc')
        with patch.object(sound,'transcribe',side_effect=AssertionError('unexpected ASR')):
            self.assertEqual(self.work(ws,'prepare')['done'],1)
    def test_optional_echo(self):
        ws=self.workspace()
        ws.configure({'adlibs':True})
        with patch.object(sound,"transcribe",return_value=[dict(word="uh",start=.62,end=1,probability=.8)]):
            self.assertEqual(self.work(ws,'prepare')['done'],1)
        doc=ws.inspect(next(iter(ws.tracks)))['doc']
        self.assertEqual(sum(c['ad'] for c in doc['cues']),1)

    def test_embedded_lyrics(self):
        try:from mutagen.id3 import ID3,USLT,TIT2,TPE1
        except ImportError:self.skipTest("mutagen")
        p=self.src/'copy.mp3'
        subprocess.run([sound.ffmpeg(),'-v','error','-i',str(self.sample),str(p)],check=True)
        id3=ID3()
        id3.add(TIT2(encoding=3,text=['Test track']))
        id3.add(TPE1(encoding=3,text=['Versecut']))
        id3.add(USLT(encoding=3,lang="eng",desc="",text="[00:00.05]TEST\n[00:00.32]SECOND LINE"))
        id3.save(p)
        w=self.workspace()
        t=next(t for t in w.tracks.values() if t.audio.name==p.name)
        self.assertFalse(t.needs_asr)
        v=w.inspect(t.uid)
        self.assertEqual(v['doc']['title'],'Test track')
        self.assertEqual(v['doc']['source'],'Встроенный LRC')

    def test_cancel_no_partial_video(self):
        w=self.workspace()
        t=next(iter(w.tracks.values()))
        doc=t.get(w.options,lambda *a:None)
        def stop(progress,message):
            if progress>=58:raise studio.Stopped()
        with self.assertRaises(studio.Stopped):t.export(doc,w.options,stop)
        self.assertFalse(t.product('.mp4').exists())
        self.assertEqual(list(t.dst.glob('.render-*')),[])

if __name__=='__main__':unittest.main()
