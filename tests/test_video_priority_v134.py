import shutil
import sys
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import app
from documentary_v13 import choose_option, available_starts

def ff(*args):
    subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True)

class VideoPriorityTests(unittest.TestCase):
    def test_target_beats_image_score_and_max_streak(self):
        fps=30; step=150; target=12*step
        opts=[("video",step,(-.8,)),("image",step,(100,))]
        pos=frames=streak=0
        kinds=[]
        while pos<target:
            kind,nf,_=choose_option(opts,{"intent":"memory"},frames,pos,target,.3,.6,streak,99999)
            kinds.append(kind)
            if kind=="video":
                frames+=nf;streak=0
            else:streak+=1
            pos+=nf
        self.assertGreaterEqual(frames/target,.55)
        self.assertLessEqual(frames/target,.7)
        self.assertNotIn("iiii", "".join(x[0] for x in kinds))
        self.assertEqual(choose_option(opts,{"intent":"action"},0,0,target,0,0)[0],"image")
        self.assertEqual(choose_option(opts,{"intent":"event"},0,0,target,.3,.6,0,150)[0],"video")
        self.assertEqual(choose_option([opts[1]],{"intent":"action"},0,0,target,.3,.6)[0],"image")

    def test_other_unused_gaps_and_positions(self):
        starts=available_starts([(0,12),(20,24)],0,rich=True)
        self.assertTrue({0,6,12,3,9,20,22,24}.issubset(starts))
        self.assertTrue(all(0<=x<=12 or 20<=x<=24 for x in starts))

    def test_real_video_not_lost_after_eight_higher_ranked_black_sources(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            for name in ("voice","txt","images/1","videos/1","out"): (p/name).mkdir(parents=True)
            ff("-f","lavfi","-i","sine=frequency=440:duration=3","-c:a","pcm_s16le",p/"voice/1.wav")
            txt="I remember the historic music performance and the audience."
            (p/"txt/1.txt").write_text(txt,encoding="utf-8")
            black=p/"videos/1/remember_historic_music_performance_audience_0.mp4"
            ff("-f","lavfi","-i","color=black:s=160x90:r=30:d=3.2","-c:v","libx264",black)
            for i in range(1,9): shutil.copyfile(black,p/f"videos/1/remember_historic_music_performance_audience_{i}.mp4")
            bright=p/"videos/1/other.mp4"
            ff("-f","lavfi","-i","testsrc2=size=160x90:rate=30:duration=4","-c:v","libx264",bright)
            Image.new("RGB",(160,90),"#333399").save(p/"images/1/remember_historic_music_performance_audience.jpg")
            c={k:str(p/k) for k in ("voice","txt","images","videos","out")}
            c.update(name="video_priority",fps="30",res="640x360",ai=True,align=False,gpu=False,
                     speed="Smart",smart_timeline="1",min_video_percent="30",target_video_percent="60",
                     effects=["Tĩnh"],documentary_mode=True,documentary_style="Classic",
                     iz="105",vz="100",background="Nền mờ",transition="Không",logo_mode="Tắt")
            log=[]
            class FakeSemantic:
                def __init__(self,*_):pass
                def score(self,kind,*_):return -1 if kind=="video" else 1
            # CLIP samples fail for every video (e.g. a decoder/model issue),
            # the original source and all Black Guard checks remain real.
            with patch.dict(sys.modules,{"semantic":SimpleNamespace(Semantic=FakeSemantic)}):
                parts=app.plan(c,log.append)
            self.assertEqual(parts[0]["clips"][0]["type"],"video",log)
            self.assertEqual(Path(parts[0]["clips"][0]["source"]),bright)
            self.assertEqual(parts[0]["clips"][0]["visual_match_method"],"metadata_only")
            self.assertGreaterEqual(sum(x["duration"] for x in parts[0]["clips"] if x["type"]=="video"),.9)
            self.assertTrue(any("khung hình đen" in line for line in log),log)
            self.assertTrue(any("CLIP không đọc mẫu" in line for line in log),log)
            self.assertTrue(any("VIDEO PRIORITY phần 1:" in line for line in log))

if __name__=="__main__":unittest.main()
