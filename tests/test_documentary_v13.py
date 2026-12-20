import json, subprocess, tempfile, unittest
from pathlib import Path
from PIL import Image, ImageDraw
import app
import documentary_v13 as doc
from pre_export_qa_v11 import validate

def ffmpeg(*args):
    subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True)

class DirectorTests(unittest.TestCase):
    def test_variable_beats_exact(self):
        txt="I played in a game. It was 1975, and I remember the old days. Number five was my choice."
        words=txt.split()
        aligned=[(i*.38,(i+1)*.38,w) for i,w in enumerate(words)]
        beats=doc.build_beats(txt,aligned,300,30)
        self.assertEqual(beats[0]["start"],0)
        self.assertEqual(beats[-1]["end"],300)
        self.assertTrue(all(a["end"]==b["start"] for a,b in zip(beats,beats[1:])))
        self.assertGreater(len({b["end"]-b["start"] for b in beats}),1)
        self.assertTrue(all(b["alignment"]=="whisper" for b in beats))

    def test_estimated_and_unsupported_title(self):
        self.assertEqual(doc.build_beats("We remember the old days.",[],180,30)[0]["alignment"],"estimated")
        result=doc.build_beats("This was 1975.",[(0,3,"1988.")],90,30)
        self.assertFalse(result[0]["title"])
        self.assertEqual(doc._classify("That was nineteen seventy-five.") ,("event","1975"))

    def test_choice_not_fixed(self):
        v=("video",90,(1,)); i=("image",90,(1,))
        self.assertEqual(doc.choose_option([v,i],{"intent":"action"},0,0,300,0,.5)[0],"video")
        self.assertEqual(doc.choose_option([v,i],{"intent":"event"},0,0,300,0,.5)[0],"image")

    def test_all_templates_dimensions(self):
        with tempfile.TemporaryDirectory() as t:
            t=Path(t); src=t/"portrait.png"
            Image.new("RGB",(320,700),"#4466cc").save(src)
            for kind in ("album","film","archive","rank","event","stat","profile"):
                dest=t/(kind+".png")
                doc.compose(src,dest,kind,"1975" if kind=="event" else "Number five", "Sports",(960,540))
                with Image.open(dest) as im: self.assertEqual(im.size,(960,540))

    def test_large_foreground_preserves_all_corners(self):
        # A 4:3 archival image should occupy almost the entire frame height,
        # yet all four corner markers must survive without cropping.
        with tempfile.TemporaryDirectory() as t:
            t=Path(t); src=t/"large.png"
            im=Image.new("RGB",(400,300),(21,140,230))
            d=ImageDraw.Draw(im)
            for x,y in ((0,0),(380,0),(0,280),(380,280)):
                d.rectangle((x,y,x+19,y+19),fill=(245,19,38))
            im.save(src)
            for layout,minimum in (("film",.83),("archive",.90),("album",.85)):
                dest=t/(layout+".png")
                doc.compose(src,dest,layout,"","Classic",(960,540))
                with Image.open(dest) as frame:
                    pixels=frame.load()
                    coords=[(x,y) for y in range(frame.height) for x in range(frame.width)
                            if pixels[x,y]==(245,19,38)]
                    self.assertTrue(coords,layout)
                    ys=[p[1] for p in coords]; xs=[p[0] for p in coords]
                    self.assertGreater((max(ys)-min(ys)+1)/frame.height,minimum)
                    for xx in (min(xs),max(xs)):
                        for yy in (min(ys),max(ys)):
                            self.assertTrue(any(abs(x-xx)<6 and abs(y-yy)<6 for x,y in coords),layout)

    def test_plan_and_mp4(self):
        with tempfile.TemporaryDirectory() as root:
            t=Path(root)
            for p in ("voice","txt","images/1","videos/1","out"):
                (t/p).mkdir(parents=True)
            ffmpeg("-f","lavfi","-i","sine=frequency=440:duration=13","-c:a","pcm_s16le",t/"voice/1.wav")
            (t/"txt/1.txt").write_text("I played in that game. I remember the year 1975 vividly. Number five was unforgettable. My family remembers the old days.",encoding="utf-8")
            for j in range(6):
                im=Image.new("RGB",(500 if j%2 else 800,700 if j%2 else 400),(30+j*25,60,100))
                d=ImageDraw.Draw(im)
                import random
                rng=random.Random(j)
                for z in range(24):
                    x=rng.randrange(im.width); y=rng.randrange(im.height)
                    d.rectangle((x,y,x+40,y+70),fill=(rng.randrange(255),rng.randrange(255),rng.randrange(255)))
                im.save(t/"images/1"/f"archival_photo_{j}.jpg")
            ffmpeg("-f","lavfi","-i","testsrc2=size=640x360:rate=30:duration=8","-c:v","libx264","-pix_fmt","yuv420p",t/"videos/1/game.mp4")
            c={k:str(t/k) for k in ("voice","txt","images","videos","out")}
            c.update(name="test",fps="30",res="640x360",ai=False,align=False,gpu=False,
                     speed="Smart",smart_timeline="1",min_video_percent="0",target_video_percent="50",
                     effects=["Zoom in","Zoom out"],documentary_mode=True,documentary_style="Sports",
                     iz="105",vz="100",background="Nền mờ",blur="20",transition="Không",
                     reframe_mode="Tự căn khung",reframe_approved="[]")
            parts=app.plan(c,lambda _:None)
            clips=parts[0]["clips"]
            self.assertEqual(sum(q["frames"] for q in clips),390)
            self.assertTrue(all(q.get("documentary_intent") for q in clips))
            self.assertTrue(any(q["type"]=="image" for q in clips))
            self.assertTrue(any(q["type"]=="video" for q in clips))
            self.assertTrue(all(abs(a["start"]+a["duration"]-b["start"])<1e-6 for a,b in zip(clips,clips[1:])))
            validate(parts,c,lambda _:None)
            preview=doc.preview(c,parts,lambda _:None,seconds=6)
            self.assertEqual(sum(q["frames"] for p in preview for q in p["clips"]),180)
            from documentary_layouts_v13 import assign_layouts
            result=doc.materialize(c,assign_layouts(c,parts),lambda _:None)
            self.assertTrue(all(Path(q["source"]).exists() for p in result for q in p["clips"]))
            app.render(c,result,lambda _:None,lambda _:None)
            info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(t/"out/test.mp4")]))
            self.assertAlmostEqual(float(info["format"]["duration"]),13,delta=.12)
            self.assertEqual({q["codec_type"] for q in info["streams"]},{"video","audio"})

if __name__=="__main__": unittest.main()
