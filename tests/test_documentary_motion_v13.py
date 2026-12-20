import json, subprocess, tempfile, unittest
from pathlib import Path
from PIL import Image, ImageDraw
import documentary_motion_v13 as motion

class MotionTests(unittest.TestCase):
    def test_zoom_range(self):
        a,b=motion.zoom_range("Zoom in",6)
        self.assertGreater(b,a)
        self.assertLessEqual(b,1.08)
        self.assertEqual(motion.zoom_range("Zoom out",1),(1.05,1.))
        self.assertEqual(motion.zoom_range("Tĩnh",6),(1.,1.))

    def test_frame_count_and_smooth_motion(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Path(tmp); src=t/"source.png"
            im=Image.new("RGB",(320,180),"#101010")
            d=ImageDraw.Draw(im)
            d.rectangle((235,65,255,85),fill="white")
            im.save(src)
            original=src.read_bytes()
            dest=str(t/"preview.mp4")
            a,b=motion.zoom_range("Zoom in",3)
            subprocess.run(["ffmpeg","-v","error","-y","-loop","1","-framerate","30",
                            "-i",str(src),"-vf",motion.filtergraph(320,180,a,b,90),
                            "-frames:v","90","-an","-threads","2","-c:v","libx264",dest],check=True)
            info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",dest]))
            v=info["streams"][0]
            self.assertEqual(v["nb_frames"],"90")
            self.assertEqual(v["r_frame_rate"],"30/1")
            self.assertAlmostEqual(float(v["duration"]),3.,places=4)
            self.assertEqual(len(info["streams"]),1)
            # Check demonstrated physical movement, not just encoded duration.
            raw=subprocess.check_output(["ffmpeg","-v","error","-i",dest,"-vf","format=gray","-f","rawvideo","-"])
            centroids=[]
            frame_size=320*180
            for i in range(90):
                data=raw[i*frame_size:(i+1)*frame_size]
                points=[(j%320,p-120) for j,p in enumerate(data) if p>120]
                centroids.append(sum(x*w for x,w in points)/sum(w for _,w in points))
            self.assertGreater(centroids[-1]-centroids[0],1.3)
            self.assertLess(max(abs(a-b) for a,b in zip(centroids,centroids[1:])),.4)
            self.assertTrue(all(b>=a-.15 for a,b in zip(centroids,centroids[1:])))
            self.assertEqual(src.read_bytes(),original)

if __name__=="__main__": unittest.main()
