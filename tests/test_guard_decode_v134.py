import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from documentary_guard_v13 import Guard
from semantic import sample_times

def ff(*args):
    subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True)

class DecodeTests(unittest.TestCase):
    def test_fallback_to_pgm_on_decoder_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"valid.mp4"
            ff("-f","lavfi","-i","testsrc2=size=160x90:rate=30:duration=2","-c:v","libx264",p)
            log=[];guard=Guard(log.append)
            with patch.object(guard,"_blackdetect",side_effect=ValueError("FFmpeg exit=1; simulated unsupported filter")):
                self.assertTrue(guard.accepts(p,0,1),log)
            self.assertEqual(guard.backend,"pgm")
            self.assertTrue(any("đổi bộ đọc" in x for x in log))
            black=Path(td)/"black.mp4"
            ff("-f","lavfi","-i","color=black:s=160x90:r=30:d=1","-c:v","libx264",black)
            self.assertFalse(guard.accepts(black,0,.8),log)

    def test_single_end_frame_black_and_clean_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"flash.mp4"
            ff("-f","lavfi","-i","color=white:s=160x90:r=30:d=1",
                "-vf","drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable='eq(n,29)'",
                "-c:v","libx264",p)
            log=[];guard=Guard(log.append)
            self.assertTrue(guard.accepts(p,0,.8),log)
            self.assertFalse(guard.accepts(p,0,1),log)
            self.assertEqual(guard.backend,"blackdetect")

    def test_both_readers_fail_with_real_error_not_fake_black(self):
        log=[];guard=Guard(log.append)
        with patch.object(guard,"_blackdetect",side_effect=ValueError("FFmpeg exit=1; backend A")),patch.object(guard,"_pgm",side_effect=ValueError("FFmpeg exit=2; backend B")):
            self.assertFalse(guard.accepts("dummy.mp4",0,2))
            self.assertFalse(guard.accepts("dummy.mp4",1,1))
        self.assertEqual(len(log),1)
        self.assertIn("backend A",log[0]);self.assertIn("backend B",log[0])
        self.assertNotIn("có khung hình đen",log[0])

    def test_clip_samples_stay_inside_even_short_shot(self):
        for mode in ("Fast","Smart","Deep"):
            for start,length in ((13.7,.3),(13.7,1.2),(3.1,8),(0,.05)):
                times=sample_times("video",start,length,mode)
                self.assertTrue(times)
                self.assertTrue(all(start<=x<start+length for x in times),times)
        self.assertEqual(sample_times("image",0,5,"Smart"),[0.0])

if __name__=="__main__":unittest.main()
