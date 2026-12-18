"""Reference-logo screening for ordinary video cutaways.

Only selects alternative source segments. Never erases marks, alters source media,
or modifies an interview. Detection is sampled and cannot certify rights.
"""
from functools import lru_cache
from collections import OrderedDict
from pathlib import Path
import hashlib
import math
import subprocess

MODE_OFF = "Tắt"
MODE_AVOID = "Tránh logo mẫu"
CORNERS = ("trên trái", "trên phải", "dưới trái", "dưới phải")
MAX_REF_BYTES = 20 * 1024 * 1024
SCORE_THRESHOLD = 0.84


def enabled(config):
    return config.get("logo_mode", MODE_OFF) == MODE_AVOID


def reference_digest(config):
    """Validate the template and bind cached timelines to its actual contents."""
    path = Path(str(config.get("logo_reference", ""))).expanduser()
    if not path.is_file():
        raise ValueError("LỌC LOGO: Chọn ảnh chụp đã cắt sát logo mẫu (PNG/JPG).")
    if path.stat().st_size > MAX_REF_BYTES:
        raise ValueError("LỌC LOGO: Ảnh logo mẫu tối đa 20 MB.")
    _load_reference(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_reference(path):
    from PIL import Image
    import numpy as np
    try:
        with Image.open(path) as image:
            if image.width < 8 or image.height < 8:
                raise ValueError("Ảnh logo quá nhỏ (tối thiểu 8 x 8 px).")
            if image.width * image.height > 16_000_000:
                raise ValueError("Ảnh logo quá lớn. Chỉ chọn phần logo được cắt sát.")
            if "A" in image.getbands() and image.getchannel("A").getextrema()[0] < 255:
                raise ValueError("Hãy dùng ảnh chụp logo trên video, không dùng ảnh nền trong suốt.")
            image = image.convert("L")
            image.thumbnail((480, 480))
            if float(np.asarray(image).std()) < 5:
                raise ValueError("Ảnh logo mẫu thiếu chi tiết.")
            return image.copy()
    except (OSError, ValueError) as exc:
        raise ValueError("LỌC LOGO: " + str(exc)) from exc


def _frames_from_pgm(data):
    """Parse concatenated binary PGM frames emitted by FFmpeg."""
    import numpy as np
    pos = 0
    while pos < len(data):
        # FFmpeg's pgm encoder emits the three header lines without comments.
        end = data.find(b"\n", pos)
        if end < 0 or data[pos:end].strip() != b"P5":
            raise ValueError("Khung mẫu PGM không hợp lệ.")
        dims_end = data.find(b"\n", end + 1)
        level_end = data.find(b"\n", dims_end + 1)
        if dims_end < 0 or level_end < 0:
            raise ValueError("Khung mẫu PGM bị thiếu.")
        w, h = map(int, data[end + 1:dims_end].split())
        if not 1 <= w <= 480 or not 1 <= h <= 270 or data[dims_end + 1:level_end].strip() != b"255":
            raise ValueError("Kích thước khung mẫu không hợp lệ.")
        pos = level_end + 1
        size = w * h
        if len(data) - pos < size:
            raise ValueError("Khung mẫu PGM bị cắt.")
        yield np.frombuffer(data, dtype=np.uint8, count=size, offset=pos).reshape(h, w)
        pos += size


def _window_sum(values, h, w):
    return values[h:, w:] - values[:-h, w:] - values[h:, :-w] + values[:-h, :-w]


class ReferenceMatcher:
    """Normalized template correlation over four corners, several logo sizes."""
    def __init__(self, reference):
        self.reference = reference
        self._templates = OrderedDict()

    def _prepare(self, frame_width, roi_h, roi_w):
        import numpy as np
        from PIL import Image
        key = (frame_width, roi_h, roi_w)
        if key in self._templates:
            self._templates.move_to_end(key)
            return self._templates[key]
        # Slightly larger FFT dimensions allow linear (not circular) correlation.
        shape = (2 * roi_h - 1, 2 * roi_w - 1)
        aspect = self.reference.height / self.reference.width
        widths = set()
        width = max(8, frame_width * .025)
        while width <= min(roi_w, frame_width * .29):
            widths.add(round(width))
            width *= 1.12
        widths.add(min(roi_w, max(8, self.reference.width)))
        prepared = []
        for w in sorted(widths):
            h = max(8, round(w * aspect))
            if h > roi_h or w > roi_w:
                continue
            template = np.asarray(self.reference.resize((w, h), Image.Resampling.BILINEAR),
                                  dtype=np.float64)
            template -= template.mean()
            norm_sq = float((template * template).sum())
            if norm_sq < 1e-6:
                continue
            transformed = np.fft.rfft2(template[::-1, ::-1], s=shape, axes=(-2, -1))
            prepared.append((h, w, norm_sq, transformed))
        self._templates[key] = shape, prepared
        if len(self._templates) > 6:
            self._templates.popitem(last=False)
        return shape, prepared

    def detect(self, frame):
        import numpy as np
        height, width = frame.shape
        rh, rw = max(8, int(height * .38)), max(8, int(width * .38))
        if height < rh or width < rw:
            return None
        shape, templates = self._prepare(width, rh, rw)
        if not templates:
            return None
        best = (0.0, "")
        for corner, y, x in zip(CORNERS, (0, 0, height-rh, height-rh),
                                 (0, width-rw, 0, width-rw)):
            roi = frame[y:y+rh, x:x+rw].astype(np.float64)
            transformed = np.fft.rfft2(roi, s=shape, axes=(-2, -1))
            summed = np.pad(roi.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
            squared = np.pad((roi * roi).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
            for h, w, norm_sq, template in templates:
                windows = _window_sum(summed, h, w)
                variances = np.maximum(_window_sum(squared, h, w) - windows**2 / (h*w), 0)
                product = np.fft.irfft2(transformed * template, s=shape, axes=(-2, -1))
                product = product[h-1:rh, w-1:rw]
                score = np.divide(product, np.sqrt(norm_sq * variances),
                                  out=np.zeros_like(product), where=variances > 1e-6)
                value = float(score.max())
                if value > best[0]:
                    best = (value, corner)
            if best[0] >= SCORE_THRESHOLD:
                return best[1], min(1.0, best[0])
        return None


class LogoGuard:
    def __init__(self, config, log):
        path = Path(str(config["logo_reference"])).expanduser()
        self.matcher = ReferenceMatcher(_load_reference(path))
        self.log = log
        self.probe = lru_cache(maxsize=1024)(self._probe)
        self.reported = set()
        log("LỌC LOGO: Dò ảnh mẫu ở bốn góc, chỉ chọn cảnh thay thế; không sửa watermark hay video nguồn.")

    def _read_frames(self, source, start, duration, single=False):
        vf = "scale=480:270:force_original_aspect_ratio=decrease,format=gray"
        if not single:
            vf = "fps=1:start_time=0," + vf
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(start),
                "-i", source, "-t", str(duration), "-an", "-sn", "-dn",
                "-vf", vf, "-threads", "1"]
        if single:
            args += ["-frames:v", "1"]
        else:
            args += ["-frames:v", str(max(1, math.ceil(duration) + 1))]
        args += ["-c:v", "pgm", "-f", "image2pipe", "pipe:1"]
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=25, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                check=True)
        return list(_frames_from_pgm(result.stdout))

    def _probe(self, source, start, duration):
        try:
            frames = self._read_frames(source, start, duration)
            if not frames:
                frames = self._read_frames(source, start, duration, single=True)
            if not frames:
                return "unknown", "Không đọc được khung hình"
            for frame in frames:
                hit = self.matcher.detect(frame)
                if hit:
                    corner, score = hit
                    return "matched", f"góc {corner}, khớp mẫu {score:.0%}"
            return "clean", ""
        except Exception as exc:
            return "unknown", str(exc)[-180:]

    def accepts(self, source, start, duration):
        key = (str(Path(source).resolve()), round(float(start), 4), round(float(duration), 4))
        status, detail = self.probe(*key)
        if status != "clean" and key not in self.reported:
            self.reported.add(key)
            self.log(f"LỌC LOGO: Bỏ cảnh {Path(source).name} @ {start:.2f}s: {detail}")
        return status == "clean"


def choose_candidate(candidates, alternatives, duration, guard):
    """Try ranked candidate starts, then alternative clean starts in free gaps."""
    for item in sorted(candidates, reverse=True):
        score, gap, tie, source, digest, start = item
        if guard.accepts(source, start, duration):
            return item
        for other in alternatives.get(source, ()):
            if abs(other - start) <= .001:
                continue
            if guard.accepts(source, other, duration):
                return score, gap, tie, source, digest, other
    return None
