import hashlib
import tempfile
import unittest
from pathlib import Path
from collections import Counter
from PIL import Image, ImageDraw
from documentary_layouts_v13 import assign_layouts, ALL_LAYOUTS, PHOTO_LAYOUTS
import documentary_v13 as doc

class VisualVarietyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.dir=Path(self.tmp.name)
        self.src=self.dir/"landscape.jpg"
        im=Image.new("RGB",(400,300),(32,125,210))
        d=ImageDraw.Draw(im)
        d.rectangle((45,15,175,190), fill="#bb4d18")
        d.rectangle((220,85,390,280),fill="#c5dc25")
        im.save(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_layouts_generate_distinct_16_9_images(self):
        seen=set()
        for layout in ALL_LAYOUTS:
            out=self.dir/(layout+".png")
            doc.compose(self.src,out,layout,"1975" if layout=="event" else "Number five",
                        "Classic",(640,360))
            with Image.open(out) as im:
                self.assertEqual(im.size,(640,360),layout)
            seen.add(hashlib.sha256(out.read_bytes()).hexdigest())
        self.assertEqual(len(seen),len(ALL_LAYOUTS))
        self.assertEqual(len(PHOTO_LAYOUTS),20)
        self.assertEqual(len(ALL_LAYOUTS),24)

    def test_global_variety_and_respects_source_timing(self):
        parts=[]
        for p in range(10):
            clips=[]
            for j in range(6):
                i=p*6+j
                clips.append(dict(type="image",source=str(self.src),frames=150,
                       start=i*5,duration=5,documentary_layout="album",
                       documentary_intent="memory",effect="Zoom in"))
            parts.append(dict(number=p+1,clips=clips))
        c={"documentary_style":"Classic","documentary_variety":"Đa dạng tối đa"}
        result=assign_layouts(c,parts)
        self.assertEqual(result,assign_layouts(c,parts))
        planned=[clip for part in result for clip in part["clips"]]
        old=[clip for part in parts for clip in part["clips"]]
        layouts=[clip["documentary_layout"] for clip in planned]
        self.assertGreaterEqual(len(set(layouts)),14)
        self.assertTrue(all(a!=b for a,b in zip(layouts,layouts[1:])))
        fs=[i for i,x in enumerate(layouts) if x=="film"]
        self.assertTrue(all(b-a>=6 for a,b in zip(fs,fs[1:])))
        self.assertLessEqual(Counter(layouts)["film"],6)
        self.assertTrue(all(o["source"]==n["source"] and o["frames"]==n["frames"]
                         and o["start"]==n["start"] for o,n in zip(old,planned)))
        self.assertEqual(parts[0]["clips"][0]["documentary_layout"],"album")

    def test_titles_and_footage(self):
        c={"documentary_style":"Sports"}
        part={"clips":[dict(type="image",source=str(self.src),frames=90,duration=3,
                     documentary_layout="event",documentary_title="1975"),
                     dict(type="video",source="footage.mp4",frames=90,duration=3,effect="Tĩnh"),
                     dict(type="image",source=str(self.src),frames=90,duration=3,
                     documentary_layout="event",documentary_title="1975")]}
        clips=assign_layouts(c,[part])[0]["clips"]
        self.assertEqual(clips[0]["documentary_title"],"1975")
        self.assertEqual(clips[0]["effect"],"Tĩnh")
        self.assertEqual(clips[1],part["clips"][1])
        self.assertEqual(clips[2]["documentary_title"],"")

if __name__=="__main__": unittest.main()
