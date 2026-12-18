import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from logo_guard_v123 import (
    LogoGuard, ReferenceMatcher, _frames_from_pgm, choose_candidate,
    enabled, reference_digest, MODE_AVOID,
)


def reference_image():
    image = Image.new("L", (52, 24), 25)
    draw = ImageDraw.Draw(image)
    draw.rectangle((1, 1, 50, 22), outline=245, width=2)
    draw.polygon([(5, 18), (16, 4), (25, 18)], fill=230)
    draw.rectangle((30, 4, 44, 10), fill=170)
    draw.rectangle((32, 14, 46, 19), fill=210)
    return image


def frame_with_logo(reference, corner):
    rng = np.random.default_rng(21)
    frame = rng.integers(40, 180, size=(270, 480), dtype=np.uint8)
    if corner:
        logo = np.asarray(reference)
        height, width = logo.shape
        x = 8 if "trái" in corner else frame.shape[1]-width-8
        y = 9 if "trên" in corner else frame.shape[0]-height-9
        frame[y:y+height, x:x+width] = logo
    return frame


class LogoGuardTests(unittest.TestCase):
    def test_default_off_and_validate_reference(self):
        self.assertFalse(enabled({}))
        self.assertTrue(enabled({"logo_mode": MODE_AVOID}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ref.png"
            with self.assertRaises(ValueError):
                reference_digest({"logo_reference": str(path)})
            reference_image().save(path)
            first = reference_digest({"logo_reference": str(path)})
            Image.fromarray(255 - np.asarray(reference_image())).save(path)
            self.assertNotEqual(first, reference_digest({"logo_reference": str(path)}))

    def test_match_four_corners_and_clean_frame(self):
        ref = reference_image()
        matcher = ReferenceMatcher(ref)
        for corner in ("trên trái", "trên phải", "dưới trái", "dưới phải"):
            hit = matcher.detect(frame_with_logo(ref, corner))
            self.assertIsNotNone(hit, corner)
            self.assertEqual(hit[0], corner)
        self.assertIsNone(matcher.detect(frame_with_logo(ref, None)))

    def test_ranked_candidates_use_clean_alternative(self):
        class Guard:
            def accepts(self, source, start, duration):
                return source == "b" or start == 10
        first = (3, 1, 0, "a", "has-a", 0)
        second = (2, 1, 0, "b", "has-b", 0)
        self.assertEqual(choose_candidate([first, second], {"a": [0, 10]}, 5, Guard()),
                         (3, 1, 0, "a", "has-a", 10))
        self.assertEqual(choose_candidate([first, second], {}, 5, Guard()), second)
        self.assertIsNone(choose_candidate([first], {}, 5, Guard()))

    def test_pgm_frames_and_binary_header(self):
        payload = b"P5\n2 2\n255\n" + bytes([10, 255, 44, 12])
        frames = list(_frames_from_pgm(payload * 2))
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0].tolist(), [[10, 255], [44, 12]])
        with self.assertRaises(ValueError):
            list(_frames_from_pgm(payload[:-1]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_real_encoded_clip_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = reference_image()
            ref.save(root / "logo.png")
            for name, corner in (("marked", "dưới phải"), ("plain", None)):
                Image.fromarray(frame_with_logo(ref, corner)).save(root / (name + ".png"))
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i",
                     str(root / (name + ".png")), "-t", "2", "-vf", "format=yuv420p",
                     "-c:v", "libx264", "-threads", "1", str(root / (name + ".mp4"))],
                    check=True, capture_output=True,
                )
            logs = []
            guard = LogoGuard({"logo_reference": str(root / "logo.png")}, logs.append)
            source = root / "marked.mp4"
            original = source.read_bytes()
            self.assertFalse(guard.accepts(source, 0, 2), logs)
            self.assertTrue(guard.accepts(root / "plain.mp4", 0, 2), logs)
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(guard.accepts(root / "missing.mp4", 0, 2))
            self.assertTrue(any("Bỏ cảnh" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
