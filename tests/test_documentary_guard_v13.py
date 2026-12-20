import tempfile
import unittest
import subprocess
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import app
from documentary_guard_v13 import Guard
from documentary_layouts_v13 import assign_layouts

def ff(*args):
    subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True)

class GuardTests(unittest.TestCase):
    def test_detect_interior_black_and_valid_other_window(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"mixed.mp4"
            ff("-f","lavfi","-i","color=white:s=320x180:r=30:d=4",
               "-vf","drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='between(t,1,1.10)'",
               "-c:v","libx264","-pix_fmt","yuv420p",p)
            guard=Guard(lambda _:None)
            self.assertFalse(guard.accepts(p,0,2))
            self.assertTrue(guard.accepts(p,2,1.5))
            self.assertFalse(guard.accepts(p,3.5,1))
    def test_scoped_preview_and_black_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for x in ("voice","txt","images/1","videos/1","images/2","videos/2","out"):
                (p/x).mkdir(parents=True)
            ff("-f","lavfi","-i","sine=frequency=440:duration=75","-c:a","pcm_s16le",p/"voice/1.wav")
            # Reading later audio or TXT would fail, proving preview excludes it.
            (p/"voice/2.wav").write_bytes(b"broken audio")
            (p/"txt/2.txt").write_text("")
            (p/"txt/1.txt").write_text("A musician played on stage. "*100)
            ff("-f","lavfi","-i","color=black:s=160x90:r=30:d=12","-c:v","libx264",p/"videos/1/black.mp4")
            (p/"videos/2/bad.mp4").write_bytes(b"broken video")
            c={k:str(p/k) for k in ("voice","txt","images","videos","out")}
            c.update(name="guard",fps="30",res="640x360",ai=False,align=False,gpu=False,
                speed="Smart",smart_timeline="1",min_video_percent="0",target_video_percent="50",
                effects=["Zoom in"],documentary_mode=True,documentary_style="Classic",
                iz="105",vz="100",background="Nền mờ",transition="Không",_preview_seconds=60)
            log=[]
            parts=app.plan(c,log.append)
            self.assertEqual(len(parts),1)
            self.assertAlmostEqual(parts[0]["duration"],60,places=2)
            self.assertEqual(sum(x["frames"] for x in parts[0]["clips"]),1800)
            self.assertTrue(all(x["type"]=="image" and x.get("guard_prepared") for x in parts[0]["clips"]))
            self.assertTrue(any("khung hình đen" in x for x in log))
            self.assertFalse(any("Phần 2" in x for x in log))
            result=assign_layouts(c,parts)
            self.assertTrue(all(x.get("guard_prepared") and not x.get("documentary_layout") for x in result[0]["clips"]))

if __name__=="__main__":
    unittest.main()
