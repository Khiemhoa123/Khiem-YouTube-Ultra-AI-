import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from auto_reframe_v123 import MODE_FIT, display_ratio, max_zoom, settings


def info(w, h, **values):
    return {"streams": [{"codec_type": "video", "width": w, "height": h, **values}],
            "format": {"duration": "10"}}


def fixture_template(root):
    root.mkdir()
    (root / "Timelines").mkdir()
    def write(path, data):
        (root / path).write_text(json.dumps(data), encoding="utf-8")
    def segment(material, canvas=False):
        return {"material_id": material, "extra_material_refs": ["canvas"] if canvas else [],
                "common_keyframes": [{"id": "kf", "keyframe_list": [{"id": "p", "values": [1]}]}],
                "clip": {"scale": {"x": 1, "y": 1}}}
    write("draft_content.json", {
        "materials": {"videos": [{"id": "v", "type": "video"}, {"id": "i", "type": "photo"}],
                      "audios": [{"id": "a", "type": "audio"}],
                      "canvases": [{"id": "canvas", "type": "canvas_color"}],
                      "transitions": []},
        "tracks": [{"segments": [segment("v", True),segment("i", True)]},
                   {"segments": [segment("a")]}],
        "canvas_config": {},
    })
    write("draft_meta_info.json", {"draft_materials": [{"value": [{"metetype": k} for k in ("music","video","photo")]}]})
    write("Timelines/project.json", {"timelines": [{}]})
    write("timeline_layout.json", {"dockItems": [{}]})
    write("draft_virtual_store.json", {"draft_virtual_store": [{}, {}]})


class AutoReframeTests(unittest.TestCase):
    def test_safe_fit_and_approved_zoom(self):
        source = "video.mp4"
        config = {"reframe_mode": MODE_FIT, "res": "1920x1080", "vz": "110"}
        self.assertIsNone(settings({}, source, info(4,3)))
        self.assertIsNone(settings(config,source,info(4,3),interview=True))
        self.assertEqual(settings(config, source, info(640,480)), {"scale":1.0,"blur":True,"approved":False})
        config["reframe_approved"] = json.dumps([source])
        expected = settings(config, source, info(1600,1000))
        self.assertAlmostEqual(expected["scale"], 10/9)
        self.assertFalse(expected["blur"])
        self.assertLessEqual(settings(config,source,info(640,480))["scale"], 1.15)
        self.assertEqual(settings(config, "OTHER.mp4", info(1920,1080))["scale"], 1.0)

    def test_unknown_geometry_and_limits(self):
        self.assertAlmostEqual(display_ratio(info(1920,1080,tags={"rotate":"90"})), 9/16)
        self.assertAlmostEqual(display_ratio(info(720,480,sample_aspect_ratio="8:9")), 4/3)
        self.assertEqual(settings({"reframe_mode":MODE_FIT},"video.mp4",{})["scale"], 1)
        for value in ("99","116","nan","inf"):
            with self.assertRaises(ValueError):
                max_zoom({"reframe_max_zoom": value})

    def test_capcut_editable_frame_and_safe_output_root(self):
        from capcut import export
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample, draft = root/"template", root/"drafts"
            fixture_template(sample)
            draft.mkdir()
            footage, voice = root/"video.mp4", root/"voice.wav"
            footage.write_bytes(b"original")
            voice.write_bytes(b"voice")
            config = dict(name="Test", sample=str(sample), draft_root=str(draft), out=str(root),
                          reframe_mode=MODE_FIT, reframe_max_zoom="115", reframe_approved="[]",
                          vz="110", iz="110", transition="Không", fps="30", res="1920x1080",
                          background="Nền trắng", blur="30")
            parts = [{"number":1,"voice":str(voice),"duration":5,
                      "clips":[{"type":"video","source":str(footage),"start":0,
                                "duration":5,"source_start":0,"effect":"Tĩnh"}]}]
            def probe(cmd, **kwargs):
                return json.dumps(info(640,480) if str(cmd[-1]).endswith(".mp4") else
                                  {"streams":[{"codec_type":"audio"}],"format":{"duration":"5"}}).encode()
            with patch("capcut.subprocess.check_output",side_effect=probe), patch("capcut.subprocess.run"):
                result = export(config, parts, lambda _: None)
                data = json.loads((result/"draft_content.json").read_text())
                video = data["tracks"][0]["segments"][0]
                self.assertEqual(video["clip"]["scale"], {"x":1.0,"y":1.0})
                self.assertEqual(data["materials"]["canvases"][0]["type"],"canvas_blur")
                self.assertEqual(footage.read_bytes(),b"original")
                with self.assertRaisesRegex(ValueError, "đang trỏ vào mẫu"):
                    export(dict(config,draft_root=str(sample)),parts,lambda _:None)

if __name__ == "__main__":
    unittest.main()
