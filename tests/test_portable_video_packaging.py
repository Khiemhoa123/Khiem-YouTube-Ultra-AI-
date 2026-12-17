"""Small offline regression test for the existing updater's multipart layout."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import make_portable_release as release

class PortableVideoPackagingTest(unittest.TestCase):
    def test_video_tools_are_included_without_replacing_models_or_ffmpeg(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "portable"
            output = root / "release"
            for name in ("KhiemYoutube.exe", "KhiemUpdater.exe",
                         "khiem_settings.json", "_internal/khiem_channels.json", "_internal/khiem_recovery.json", "_internal/tools/deno.exe",
                         "_internal/tools/yt-dlp.exe", "_internal/tools/ffmpeg/ffmpeg.exe",
                         "_internal/models/clip/config.json", "_internal/runtime.dll"):
                f = source / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(name.encode())
            with patch.multiple(release, SOURCE=source, OUTPUT=output, PART_SIZE=512):
                with patch.object(release, "say", lambda _: None):
                    release.main()
            manifest = json.loads((output / "portable_manifest.json").read_text())
            payload = b"".join((output / part["name"]).read_bytes() for part in manifest["parts"])
            with zipfile.ZipFile(io.BytesIO(payload)) as z:
                self.assertEqual(set(z.namelist()), {
                    "KhiemYoutube.exe", "_internal/tools/deno.exe",
                    "_internal/tools/yt-dlp.exe", "_internal/runtime.dll"
                })
            (source / "_internal/tools/deno.exe").unlink()
            with patch.multiple(release, SOURCE=source, OUTPUT=output):
                with self.assertRaisesRegex(RuntimeError, "deno"):
                    release.main()

if __name__ == "__main__":
    unittest.main()
