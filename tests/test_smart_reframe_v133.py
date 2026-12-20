import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image,ImageDraw
import numpy as np
from smart_reframe_v133 import crop_candidates,SmartReframe,valid_plan,preview_filter,_crop_samples
from logo_guard_v123 import ReferenceMatcher,detect_persistent_overlay
from documentary_guard_v13 import Guard
import capcut

def ff(*args):
    subprocess.run(["ffmpeg","-v","error","-y",*map(str,args)],check=True)

def template(folder):
    folder.mkdir()
    (folder/"Timelines").mkdir()
    def seg(id_,image=False):
        return {"material_id":id_,"extra_material_refs":[],"clip":{"scale":{"x":1,"y":1},
            "transform":{"x":0,"y":0}},"common_keyframes":[{"keyframe_list":[{}]}] if image else []}
    d={"tracks":[{"segments":[seg("vid"),seg("img",True)]},{"segments":[seg("aud")]}],
       "materials":{"videos":[{"id":"vid","type":"video"},{"id":"img","type":"photo"}],
                    "audios":[{"id":"aud","type":"music"}]},"canvas_config":{}}
    files={"draft_content.json":d,"draft_meta_info.json":{"draft_materials":[{"value":[
        {"metetype":"music"},{"metetype":"photo"},{"metetype":"video"}]}]},
        "Timelines/project.json":{"timelines":[{}]},"timeline_layout.json":{"dockItems":[{}]},
        "draft_virtual_store.json":{"draft_virtual_store":[{},{}]}}
    for name,obj in files.items():
        (folder/name).write_text(json.dumps(obj))

class SmartReframeTests(unittest.TestCase):
    def test_geometry_and_face_constraints(self):
        for box in ((.01,.01,.075,.06),(.925,.01,.99,.06),(.01,.94,.075,.99),(.925,.94,.99,.99)):
            plan=next(crop_candidates(16/9,16/9,1.2,[box],[],True))
            self.assertLessEqual(plan["scale"],1.2)
            l,t,r,b=plan["crop"]
            self.assertTrue(r<=box[0] or l>=box[2] or b<=box[1] or t>=box[3])
            self.assertTrue(l<=.2 and t<=.12 and r>=.8 and b>=.86)
            self.assertAlmostEqual(plan["transform"]["x"],2*plan["scale"]*(.5-(l+r)/2))
            self.assertAlmostEqual(plan["transform"]["y"],2*plan["scale"]*((t+b)/2-.5))
        self.assertFalse(list(crop_candidates(16/9,16/9,1.2,[(0,0,.2,.2)],[],True)))
        self.assertFalse(list(crop_candidates(4/3,16/9,1.2,[(0,0,.05,.05)],[],True)))
        # A detected face close to the left and upper edges must not be cut.
        self.assertFalse(list(crop_candidates(16/9,16/9,1.2,[(0,0,.07,.07)],[(.01,.01,.22,.3)],True)))


    def test_auto_detector_expands_beyond_first_detected_fragment(self):
        frames=[]
        for i in range(6):
            im=Image.new("L",(480,270),70+28*i)
            d=ImageDraw.Draw(im)
            d.rectangle((3,3,35,20),fill=20)
            d.line([(8,16),(8,7),(14,12),(20,7),(20,16)],fill=240,width=2)
            d.ellipse((23,7,31,15),outline=240,width=2)
            frames.append(np.asarray(im))
        hit=detect_persistent_overlay(frames,return_box=True)
        self.assertIsNotNone(hit)
        self.assertGreaterEqual(hit[1][3],21/270)
        plan=next(p for p in crop_candidates(16/9,16/9,1.2,[hit[1]],[],False)
                  if not detect_persistent_overlay(_crop_samples(frames,p["crop"])))
        self.assertLessEqual(plan["scale"],1.15)
        self.assertTrue(all(cropped.std()==0 for cropped in _crop_samples(frames,plan["crop"])))

    def test_reference_detection_and_native_capcut_export(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            src=p/"authorized.mp4"; voice=p/"voice.wav"; ref=p/"ref.png"
            # A genuine test fixture with an entirely original artificial mark.
            rng=np.random.default_rng(7)
            mark=(rng.integers(0,2,(24,44),dtype=np.uint8)*255)
            Image.fromarray(mark).save(ref)
            gray=np.full((270,480),110,dtype=np.uint8)
            gray[3:27,3:47]=mark
            Image.fromarray(gray).save(p/"still.png")
            ff("-loop","1","-framerate","30","-i",p/"still.png","-t","2","-c:v","libx264","-pix_fmt","yuv420p",src)
            ff("-f","lavfi","-i","sine=frequency=440:duration=2","-c:a","pcm_s16le",voice)
            (p/"drafts").mkdir();(p/"out").mkdir();template(p/"sample")
            c=dict(reframe_mode="Căn khung thông minh",smart_reframe_approved=json.dumps([str(src)]),
                reframe_max_zoom="120",logo_mode="Tránh logo mẫu",logo_reference=str(ref),
                res="480x270",fps="30",name="smart",out=str(p/"out"),sample=str(p/"sample"),
                draft_root=str(p/"drafts"),iz="105",vz="100",background="Nền mờ",blur="20",
                transition="Không",documentary_mode=True)
            from logo_guard_v123 import LogoGuard
            log=[]
            guard=SmartReframe(c,log.append,LogoGuard(c,log.append))
            with patch("smart_reframe_v133._face_boxes",return_value=([],True)):
                state,plan=guard.decision(src,0,1.9)
            self.assertEqual(state,"ok",log)
            self.assertIsNotNone(plan,log)
            self.assertIsNotNone(valid_plan(c,src,plan))
            self.assertIsNone(valid_plan(dict(c,smart_reframe_approved="[]"),src,plan))
            self.assertIsNone(valid_plan(c,src,plan,True))
            self.assertTrue(Guard(log.append).accepts(src,0,1.9,crop=plan["crop"]))
            # Verify actual preview filter removes our test mark, not just metadata.
            ff("-i",src,"-vf",preview_filter(plan,480,270,30),"-frames:v","1",p/"cropped.png")
            with Image.open(p/"cropped.png") as im:
                self.assertLess(np.asarray(im.convert("L")).std(),5)
            old=src.read_bytes()
            parts=[dict(number=1,voice=str(voice),duration=1.9,clips=[dict(type="video",
                source=str(src),source_start=0,start=0,duration=1.9,frames=57,
                effect="Tĩnh",smart_reframe=plan)])]
            path=capcut.export(c,parts,log.append)
            data=json.loads((path/"draft_content.json").read_text())
            seg=data["tracks"][0]["segments"][0]
            self.assertEqual(seg["clip"]["scale"]["x"],plan["scale"])
            self.assertEqual(seg["clip"]["transform"],plan["transform"])
            self.assertEqual(src.read_bytes(),old)
            self.assertEqual(data["materials"]["videos"][0]["path"],str(src.resolve()))
            # No authorization => legacy filtering only; never a smart plan.
            unapproved=SmartReframe(dict(c,smart_reframe_approved="[]"),log.append)
            self.assertEqual(unapproved.decision(src,0,1.9),("ok",None))
            import app,shutil
            for folder in ("voice","txt","images/1","videos/1"):
                (p/folder).mkdir(parents=True)
            vp=p/"videos/1/authorized.mp4"
            shutil.copyfile(src,vp);shutil.copyfile(voice,p/"voice/1.wav")
            (p/"txt/1.txt").write_text("I played on stage.",encoding="utf-8")
            config=dict(c,voice=str(p/"voice"),txt=str(p/"txt"),images=str(p/"images"),
                videos=str(p/"videos"),smart_reframe_approved=json.dumps([str(vp)]),
                ai=False,align=False,gpu=False,speed="Smart",smart_timeline="1",
                min_video_percent="0",target_video_percent="100",effects=["Tĩnh"])
            with patch("smart_reframe_v133._face_boxes",return_value=([],True)):
                planned=app.plan(config,log.append)
            self.assertEqual(planned[0]["clips"][0]["type"],"video")
            self.assertTrue(planned[0]["clips"][0].get("smart_reframe"),log)
            app.render(config,planned,log.append,lambda _:None)
            self.assertTrue((p/"out/smart.mp4").is_file())


if __name__=="__main__":unittest.main()
