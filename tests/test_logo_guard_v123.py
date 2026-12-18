import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from logo_guard_v123 import (
    LogoGuard, ReferenceMatcher, _frames_from_pgm, choose_candidate,
    enabled, requires_reference, reference_digest, detect_persistent_overlay, MODE_AUTO, MODE_AVOID,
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


def moving_frames(corner=None, seed=31):
    rng = np.random.default_rng(seed)
    frames = []
    for _ in range(5):
        ar = rng.integers(30, 160, size=(270, 480), dtype=np.uint8)
        if corner is not None:
            im = Image.fromarray(ar)
            draw = ImageDraw.Draw(im)
            x = 10 if "trái" in corner else 415
            y = 10 if "trên" in corner else 235
            draw.rectangle((x, y, x+48, y+22), fill=20, outline=240, width=2)
            draw.line((x+5, y+17, x+18, y+4, x+30, y+17), fill=237, width=3)
            draw.rectangle((x+32, y+5, x+42, y+8), fill=210)
            draw.rectangle((x+31, y+13, x+42, y+17), fill=210)
            ar = np.asarray(im)
        frames.append(ar)
    return frames


def translucent_frames(corner=None, alpha=.22, seed=10):
    rng = np.random.default_rng(seed)
    result = []
    for _ in range(8):
        background = Image.fromarray(rng.integers(25, 170, size=(15,24), dtype=np.uint8))
        background = background.resize((480,270), Image.Resampling.BILINEAR)
        if corner:
            coords = {"dưới phải": (386,222), "trên trái": (8,7),
                      "mép trên": (200,8), "mép dưới": (190,228)}
            x,y = coords[corner]
            mask = Image.new("L", background.size)
            draw = ImageDraw.Draw(mask)
            font = ImageFont.load_default(size=16)
            draw.text((x,y), "ARCHIVE", font=font, fill=int(255*alpha))
            draw.text((x+5,y+16), "footage", font=font, fill=int(255*alpha))
            background = Image.composite(Image.new("L", background.size, 245), background, mask)
        result.append(np.asarray(background))
    return result


class LogoGuardTests(unittest.TestCase):
    def test_default_off_and_validate_reference(self):
        self.assertFalse(enabled({}))
        self.assertTrue(enabled({"logo_mode": MODE_AVOID}))
        self.assertTrue(enabled({"logo_mode": MODE_AUTO}))
        self.assertFalse(requires_reference({"logo_mode": MODE_AUTO}))
        self.assertTrue(requires_reference({"logo_mode": MODE_AVOID}))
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

    def test_auto_corner_modes_without_reference(self):
        for corner in ("trên trái", "trên phải", "dưới trái", "dưới phải"):
            self.assertEqual(detect_persistent_overlay(moving_frames(corner)), corner)
        self.assertIsNone(detect_persistent_overlay(moving_frames()))
        # A static scene is insufficient evidence; a straight letterbox
        # boundary alone must not be mistaken for graphic/logo.
        frame = moving_frames()[0]
        self.assertIsNone(detect_persistent_overlay([frame] * 5))
        frames = moving_frames()
        for f in frames:
            f[:25, :] = 0
            f[-25:, :] = 0
        self.assertIsNone(detect_persistent_overlay(frames))
        self.assertIsNone(detect_persistent_overlay(frames[:2]))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_auto_real_video_no_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, corner in (("marked", "dưới phải"), ("plain", None)):
                folder = root / name
                folder.mkdir()
                for i, frame in enumerate(moving_frames(corner)):
                    Image.fromarray(frame).save(folder / f"{i:02}.png")
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-framerate", "1",
                     "-i", str(folder / "%02d.png"), "-c:v", "libx264",
                     "-crf", "17", "-pix_fmt", "yuv420p", "-threads", "1",
                     str(root / (name + ".mp4"))],
                    check=True, capture_output=True,
                )
            logs = []
            guard = LogoGuard({"logo_mode": MODE_AUTO}, logs.append)
            self.assertFalse(guard.accepts(root / "marked.mp4", 0, 5), logs)
            self.assertTrue(guard.accepts(root / "plain.mp4", 0, 5), logs)
            self.assertTrue(any("nghi có" in line for line in logs))
            # Re-export with the same candidate within one analysis reuses its result.
            before = guard.probe.cache_info().hits
            self.assertTrue(guard.accepts(root / "plain.mp4", 0, 5))
            self.assertGreater(guard.probe.cache_info().hits, before)

    def test_translucent_text_at_corners_and_edges(self):
        for corner in ("dưới phải", "trên trái", "mép trên", "mép dưới"):
            self.assertEqual(detect_persistent_overlay(translucent_frames(corner)), corner)
        self.assertIsNone(detect_persistent_overlay(translucent_frames()))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
    def test_translucent_encoded_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, frame in enumerate(translucent_frames("dưới phải")):
                Image.fromarray(frame).save(root / f"{i:02}.png")
            source = root / "translucent.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", "2",
                            "-i", str(root / "%02d.png"), "-c:v", "libx264",
                            "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "1", str(source)],
                            check=True, capture_output=True)
            guard = LogoGuard({"logo_mode": MODE_AUTO}, lambda _: None)
            self.assertFalse(guard.accepts(source, 0, 4))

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
            guard = LogoGuard({"logo_mode": MODE_AVOID, "logo_reference": str(root / "logo.png")}, logs.append)
            source = root / "marked.mp4"
            original = source.read_bytes()
            self.assertFalse(guard.accepts(source, 0, 2), logs)
            self.assertTrue(guard.accepts(root / "plain.mp4", 0, 2), logs)
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(guard.accepts(root / "missing.mp4", 0, 2))
            self.assertTrue(any("Bỏ cảnh" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
