"""CPU-only integration tests for V12 Media Plan tab; no internet or GUI needed."""
import io,json,shutil,subprocess,tempfile,unittest,time
from urllib.error import HTTPError
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw
from media_plan_core_v12 import Engine,check_project
from media_plan_tab_v12 import project_layout,approve_file,pin_intro,image_search_links,import_selected_images
from smart_interview_intro import choose_intro
from auto_project_v11 import discover

class MediaTabTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)/"project"
        self.base.mkdir()
        for name in ("01 - Voice","02 - Kich Ban TXT","03 - Hinh Anh","04 - Video","05 - Interview","06 - Xuat Video"):
            (self.base/name).mkdir()
        (self.base/"01 - Voice/02 - Number 1.mp3").write_bytes(b"demo dummy voice")
        (self.base/"02 - Kich Ban TXT/02 - Number 1.txt").write_text("test text",encoding="utf-8")
        (self.base/"03 - Hinh Anh/02 - Number 1").mkdir()
        im=Image.new("RGB",(640,400),"#123444")
        ImageDraw.Draw(im).rectangle((20,50,330,250),fill="red")
        self.photo=Path(self.tmp.name)/"test.jpg";im.save(self.photo)
        self.base_layout,self.folders,self.parts=project_layout({"project_folder":str(self.base)})
        self.plan=Path(self.tmp.name)/"Media_Plan.json"
    def tearDown(self):self.tmp.cleanup()
    def run_plan(self,assets,allow_search=False,**kwargs):
        self.plan.write_text(json.dumps({"schema_version":1,"assets":assets}))
        engine=Engine(self.plan,self.base,folders=self.folders,valid_parts=self.parts,allow_search=allow_search,log=lambda _:None,**kwargs)
        counts=engine.run()
        return counts,engine
    def test_project_guard(self):
        check_project({"project":"Scottie_Pippen_test_anh_that"},Path("Scottie Pippen"))
        check_project({"target_project":"Debbie Allen"},Path("DEBBIE ALLEN"))
        check_project({"target_project":"Đỗ Khiêm"},Path("Do Khiem"))
        with self.assertRaisesRegex(ValueError,"SAI DỰ ÁN"):
            check_project({"project":"Scottie_Pippen_test_anh_that"},Path("Debbie Allen"))
        with self.assertRaises(ValueError):
            check_project({"target_project":"Debbie Allen 2"},Path("Debbie Allen"))
        with self.assertRaises(ValueError):
            check_project({},Path("Debbie Allen"))
        self.plan.write_text(json.dumps({"schema_version":1,"target_project":"wrong","assets":[{"part":2,"type":"image","source":{"kind":"local","path":str(self.photo)}}]}))
        engine=Engine(self.plan,self.base,folders=self.folders,require_project_match=True)
        with patch.object(Engine,"request",side_effect=AssertionError("No network")):
            with self.assertRaises(ValueError):engine.run()
        self.assertFalse((self.base/".auto_media_cache").exists())
        self.assertFalse(list((self.base/"03 - Hinh Anh").rglob("*.jpg")))
    def test_429_same_provider_and_persisted_cooldown(self):
        assets=[{"part":2,"type":"image","title":str(i),"source":{"kind":"direct","url":url}} for i,url in enumerate(["https://upload.wikimedia.org/first.jpg","https://commons.wikimedia.org/second.jpg","https://other.invalid/photo.jpg"])]
        def reply(url):
            if "wikimedia.org" in url:raise HTTPError(url,429,"Too many requests",{"Retry-After":"120"},None)
            return io.BytesIO(self.photo.read_bytes())
        with patch.object(Engine,"request",side_effect=reply) as request:
            counts,eng=self.run_plan(assets,allow_external=True,workers=6)
            self.assertEqual(counts,{"rate_limited":2,"ok":1})
            self.assertEqual(request.call_count,2)
        self.assertGreater(eng.host_until["wikimedia.org"],time.time()+110)
        with patch.object(Engine,"request",side_effect=AssertionError("No retries during cooldown")) as request:
            counts,_=self.run_plan(assets,allow_external=True,workers=6)
            self.assertEqual(counts,{"rate_limited":2,"existing":1})
            request.assert_not_called()
    def test_search_429_stops_same_host(self):
        assets=[{"part":2,"type":"video","source":{"kind":"commons_search","query":"different "+str(i)}} for i in range(2)]
        def reply(url):raise HTTPError(url,429,"rate limited",{},None)
        with patch.object(Engine,"request",side_effect=reply) as request:
            counts,_=self.run_plan(assets,allow_search=True,workers=6)
        self.assertEqual(counts,{"rate_limited":4,"missing":2})
        self.assertEqual(request.call_count,2)
    def test_archive_license_filter_and_independent_fallback(self):
        from media_plan_core_v12 import Engine
        self.assertIsNone(Engine.archive_license("https://creativecommons.org/licenses/by-nc/4.0/"))
        self.assertIsNone(Engine.archive_license("https://example.invalid/licenses/by/4.0/"))
        self.assertIsNotNone(Engine.archive_license("https://creativecommons.org/licenses/by-sa/4.0/"))
        lic="https://creativecommons.org/licenses/by/4.0/"
        def reply(url):
            if "wikimedia.org" in url:raise HTTPError(url,429,"Too many requests",{"Retry-After":"120"},None)
            if "api.openverse.org" in url:return io.BytesIO(b'{"results":[]}')
            if "advancedsearch.php" in url:return io.BytesIO(json.dumps({"response":{"docs":[{"identifier":"rejected","licenseurl":"https://creativecommons.org/licenses/by-nc/4.0/"},{"identifier":"public-demo","licenseurl":lic}]}}).encode())
            if "/metadata/public-demo" in url:return io.BytesIO(json.dumps({"metadata":{"mediatype":"image","licenseurl":lic,"title":"photo","creator":"photographer"},"files":[{"name":"__ia_thumb.jpg","source":"original","size":"20"},{"name":"photo.jpg","source":"original","size":"2000"}]}).encode())
            if "/download/public-demo/photo.jpg" in url:return io.BytesIO(self.photo.read_bytes())
            raise AssertionError(url)
        assets=[{"part":2,"type":"image","title":"photo","source":{"kind":"direct","url":"https://upload.wikimedia.org/photo.jpg","fallback_query":"person"}}]
        with patch.object(Engine,"request",side_effect=reply) as request:
            counts,eng=self.run_plan(assets,allow_search=True,allow_external=True)
        self.assertEqual(counts,{"rate_limited":1,"review":1})
        self.assertFalse(list((self.base/"03 - Hinh Anh").rglob("*.jpg")))
        self.assertEqual(len(list((self.base/"_AUTO_MEDIA_REVIEW").rglob("*.jpg"))),1)
        self.assertEqual([r["license"] for r in eng.rows if r["status"]=="review"],["CC BY 4.0"])
        self.assertEqual(sum("wikimedia.org" in x.args[0] for x in request.call_args_list),1)
    def test_google_getty_and_manual_import(self):
        links=image_search_links("Scottie Pippen & NBA")
        self.assertEqual(len(links),5)
        self.assertIn("q=Scottie+Pippen+%26+NBA",links["Google Ảnh"])
        self.assertIn("phrase=Scottie+Pippen+%26+NBA",links["Getty Images"])
        with self.assertRaises(ValueError):import_selected_images(self.base,self.folders,self.parts,99,[self.photo],"https://example.invalid/asset","owned")
        with self.assertRaises(ValueError):import_selected_images(self.base,self.folders,self.parts,2,[self.photo],"","owned")
        results=import_selected_images(self.base,self.folders,self.parts,2,[self.photo],"https://example.invalid/asset","permission")
        self.assertTrue(results[0][1]);self.assertEqual(Path(results[0][0]).parent.name,"02 - Number 1")
        self.assertTrue(self.photo.exists())
        self.assertIn("permission",(self.base/"AUTO_MEDIA_MANUAL_SOURCES.jsonl").read_text())
        again=import_selected_images(self.base,self.folders,self.parts,2,[self.photo],"https://example.invalid/asset","permission")
        self.assertFalse(again[0][1]);self.assertFalse(again[0][2])
    def test_search_rotates_catalogs(self):
        from media_plan_core_v12 import Engine
        another=Path(self.tmp.name)/"another.jpg"
        im=Image.new("RGB",(640,400),"#111111")
        ImageDraw.Draw(im).rectangle((320,10,630,390),fill="white");im.save(another)
        def cand(url,title):
            return {"kind":"direct","url":url,"title":title,"commons":True,"license":"CC BY 4.0"}
        with patch.object(Engine,"openverse",return_value=iter([cand("https://first.invalid/a.jpg","a"),cand("https://first.invalid/b.jpg","b")])) as op,patch.object(Engine,"archive",return_value=iter([cand("https://archive.org/download/photo/a.jpg","c")])) as ar,patch.object(Engine,"request",side_effect=lambda url:io.BytesIO((another if "archive.org" in url else self.photo).read_bytes())):
            counts,eng=self.run_plan([{"part":2,"type":"image","source":{"kind":"media_search","query":"person","count":2}}],allow_search=True,workers=2)
        self.assertEqual(counts,{"review":2})
        self.assertTrue(op.called and ar.called)
        self.assertTrue(any("archive.org" in row["source"] for row in eng.rows))
    def test_exact_source_to_real_number_and_discovery(self):
        counts,_=self.run_plan([{"part":2,"type":"image","title":"exact","source":{"kind":"local","path":str(self.photo)}}])
        self.assertEqual(counts,{"ok":1})
        paths=list((self.base/"03 - Hinh Anh/02 - Number 1").glob("*.jpg"))
        self.assertEqual(len(paths),1)
        self.assertEqual(discover(self.base)["images"],paths)
        self.assertFalse((self.base/"Images").exists())
        counts,_=self.run_plan([{"part":99,"type":"image","source":{"kind":"local","path":str(self.photo)}}])
        self.assertEqual(counts,{"missing":1})
        self.assertFalse((self.base/"03 - Hinh Anh/99").exists())
    def test_strict_search_skip(self):
        with patch.object(Engine,"request",side_effect=AssertionError("Network not permitted in strict mode")):
            counts,_=self.run_plan([{"part":2,"type":"image","source":{"kind":"commons_search","query":"someone"}}])
        self.assertEqual(counts,{"missing":1})
    def test_search_staged_review_and_explicit_promotion(self):
        item={"results":[{"title":"photo","license":"by","license_version":"4.0","url":"https://example.invalid/photo.jpg","width":640,"height":400}]}
        def reply(url):return io.BytesIO(json.dumps(item).encode() if "api.openverse.org" in url else self.photo.read_bytes())
        with patch.object(Engine,"request",side_effect=reply):
            counts,_=self.run_plan([{"part":2,"type":"image","source":{"kind":"commons_search","query":"someone"}}],True)
        self.assertEqual(counts,{"review":1})
        self.assertFalse(list((self.base/"03 - Hinh Anh").rglob("*.jpg")))
        review=next((self.base/"_AUTO_MEDIA_REVIEW/image/2").glob("*.jpg"))
        dest,added=approve_file(self.base,self.folders,review,self.parts)
        self.assertTrue(added);self.assertTrue(dest.is_file());self.assertEqual(dest.parent.name,"02 - Number 1")
        self.assertEqual(approve_file(self.base,self.folders,review,self.parts),(dest,False))
        self.assertEqual(len(discover(self.base)["images"]),1)
        with self.assertRaises(ValueError):approve_file(self.base,self.folders,self.photo,self.parts)
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg/FFprobe not available")
    def test_exact_opening_pin(self):
        media=Path(self.tmp.name)/"source.mp4"
        subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y","-f","lavfi","-i","testsrc2=size=320x240:rate=25","-f","lavfi","-i","sine=frequency=440","-t","34","-c:v","libx264","-preset","ultrafast","-c:a","aac",str(media)],check=True)
        counts,eng=self.run_plan([{"part":0,"type":"interview","source":{"kind":"local","path":str(media)},"start":2,"end":32}])
        self.assertEqual(counts,{"ok":1})
        output=pin_intro(self.base,self.folders,eng.rows)
        picked=choose_intro({"interview_folder":str(self.folders["interview"]),"interview_enabled":True,"interview_max_seconds":30},lambda _:None)
        self.assertEqual(picked["source"],str(output));self.assertEqual(picked["duration"],30);self.assertEqual(picked["source_start"],0)
        self.assertEqual(picked["selection_mode"],"media_plan_exact")
        with output.open("ab") as f:f.write(b"tampered")
        with self.assertRaises(RuntimeError):choose_intro({"interview_folder":str(self.folders["interview"]),"interview_enabled":True},lambda _:None)
    def test_legacy_layout(self):
        legacy=Path(self.tmp.name)/"legacy";legacy.mkdir();(legacy/"ảnh").mkdir();(legacy/"video").mkdir()
        _,folders,_=project_layout({"project_folder":str(legacy)})
        self.assertEqual(folders["image"].name,"ảnh");self.assertEqual(folders["video"].name,"video")
    def test_direct_video_without_timecode_is_not_downloaded(self):
        with patch.object(Engine,"request",side_effect=AssertionError("No download")):
            counts,_=self.run_plan([{"part":2,"type":"video","source":{"kind":"direct","url":"https://example.invalid/x.mp4"}}],allow_external=True)
        self.assertEqual(counts,{"missing":1})
if __name__=="__main__":unittest.main(verbosity=2)
