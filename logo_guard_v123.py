"""Sampled corner-overlay screening for ordinary video cutaways.

Selects alternative source segments and optionally returns sampled overlay bounds
for authorized per-shot reframing. Never alters source media or an interview.
Detection is sampled and cannot certify rights.
"""
from functools import lru_cache
from collections import OrderedDict
from pathlib import Path
import hashlib
import math
import subprocess

MODE_OFF = "Tắt"
MODE_AUTO = "Tự dò logo góc"
MODE_AVOID = "Tránh logo mẫu"
CORNERS = ("trên trái", "trên phải", "dưới trái", "dưới phải")
MAX_REF_BYTES = 20 * 1024 * 1024
SCORE_THRESHOLD = 0.84


def enabled(config):
    return config.get("logo_mode", MODE_OFF) in (MODE_AUTO, MODE_AVOID)


def requires_reference(config):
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

    def detect(self, frame, return_box=False):
        import numpy as np
        height, width = frame.shape
        rh, rw = max(8, int(height * .38)), max(8, int(width * .38))
        if height < rh or width < rw:
            return None
        shape, templates = self._prepare(width, rh, rw)
        if not templates:
            return None
        best = (0.0, "", None)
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
                    yy, xx = np.unravel_index(int(score.argmax()), score.shape)
                    box = ((x+xx)/width,(y+yy)/height,(x+xx+w)/width,(y+yy+h)/height)
                    best = (value, corner, box)
            if best[0] >= SCORE_THRESHOLD:
                hit = (best[1], min(1.0, best[0]))
                return (*hit,best[2]) if return_box else hit
        return None


def detect_persistent_overlay(frames, return_box=False):
    """Conservative cue: stable two-direction edges amid changing corner pixels.

    It is not a generic logo classifier. A static scene or a one-direction
    letterbox edge does not provide enough evidence for a logo candidate.
    """
    import numpy as np
    if len(frames) < 3:
        return None
    if len({frame.shape for frame in frames}) != 1:
        raise ValueError("Kích thước khung mẫu không nhất quán.")
    stack = np.stack(frames).astype(np.int16)
    _, height, width = stack.shape
    if height < 40 or width < 40:
        return None

    spread = stack.max(axis=0) - stack.min(axis=0)
    stable = spread <= 19
    motion = spread >= 30
    # Compare gradients at the same pixel across all sampled times. A logo
    # often retains sharp edges while footage behind or near it changes.
    dx = np.abs(np.diff(stack, axis=2, append=stack[:, :, -1:]))
    dy = np.abs(np.diff(stack, axis=1, append=stack[:, -1:, :]))
    edge_x = stable & (dx.min(axis=0) >= 18) & (np.median(dx, axis=0) >= 28)
    edge_y = stable & (dy.min(axis=0) >= 18) & (np.median(dy, axis=0) >= 28)
    # A translucent overlay may vary in brightness with the background while
    # keeping the polarity and position of its edges. Inspect that signal too.
    def faint_edges(gradient):
        median = np.median(gradient, axis=0)
        agreement = np.maximum((gradient >= 3).mean(axis=0), (gradient <= -3).mean(axis=0))
        strength = np.abs(gradient.sum(axis=0)) / np.maximum(1, np.abs(gradient).sum(axis=0))
        return (np.abs(median) >= 6) & (agreement >= .8) & (strength >= .75)

    faint_x = faint_edges(np.diff(stack, axis=2, append=stack[:, :, -1:]))
    faint_y = faint_edges(np.diff(stack, axis=1, append=stack[:, -1:, :]))
    margin = max(2, min(height, width) // 90)
    for mask in (edge_x, edge_y, faint_x, faint_y):
        mask[:margin, :] = mask[-margin:, :] = False
        mask[:, :margin] = mask[:, -margin:] = False

    rh, rw = max(12, int(height * .36)), max(12, int(width * .36))
    # Corners and center of each edge. Avoid searching the central subject
    # area: ordinary faces, clothes and props can be stationary there.
    regions = (
        *zip(CORNERS, (0, 0, height-rh, height-rh), (0, width-rw, 0, width-rw)),
        ("mép trên", 0, (width-rw)//2),
        ("mép dưới", height-rh, (width-rw)//2),
        ("mép trái", (height-rh)//2, 0),
        ("mép phải", (height-rh)//2, width-rw),
    )
    def locate(ex_all, ey_all, faint=False):
        for corner, y0, x0 in regions:
            ex = ex_all[y0:y0+rh, x0:x0+rw]
            ey = ey_all[y0:y0+rh, x0:x0+rw]
            combined = ex | ey
            total = int(combined.sum())
            if total < 18:
                continue
            # Compact corner graphics and small horizontal text overlays.
            for raw_h, raw_w in ((.045,.085), (.065,.105), (.105,.17), (.16,.24)):
                wh, ww = max(10, round(height*raw_h)), max(14, round(width*raw_w))
                if wh > rh or ww > rw:
                    continue
                step_y, step_x = max(2, wh//4), max(2, ww//4)
                ys = sorted(set(range(0, rh-wh+1, step_y)) | {rh-wh})
                xs = sorted(set(range(0, rw-ww+1, step_x)) | {rw-ww})
                for y in ys:
                    for x in xs:
                        xm = ex[y:y+wh, x:x+ww]
                        ym = ey[y:y+wh, x:x+ww]
                        count = int((xm | ym).sum())
                        area = wh * ww
                        if count < max(18, (.065 if faint else .03)*area) or count > .5*area:
                            continue
                        if xm.sum() < 8 or ym.sum() < 8:
                            continue
                        if faint:
                            # Dispersed background texture is not a compact
                            # graphic, even when random gradients agree.
                            surround_density = (total-count) / max(1, rh*rw-area)
                            if count/area < 2.1*surround_density + .025:
                                continue
                        py, px = max(6, wh//2), max(6, ww//2)
                        around = motion[max(0,y0+y-py):min(height,y0+y+wh+py),
                                        max(0,x0+x-px):min(width,x0+x+ww+px)]
                        if around.size and around.mean() >= .24:
                            if return_box:
                                # A small qualifying window may see only a
                                # fragment of a larger mark. Expand through
                                # nearby persistent pixels before fitting.
                                # A large connected static object is deliberately
                                # rejected later by the bounded zoom solver.
                                evidence=(stable | ex_all | ey_all)[y0:y0+rh,x0:x0+rw]
                                grown=np.zeros((rh,rw),dtype=bool)
                                grown[y:y+wh,x:x+ww]=combined[y:y+wh,x:x+ww]
                                for _ in range(rh+rw):
                                    p=np.pad(grown,2)
                                    adjacent=(p[2:-2,2:-2] | p[:-4,2:-2] | p[4:,2:-2]
                                              | p[2:-2,:-4] | p[2:-2,4:]
                                              | p[1:-3,2:-2] | p[3:-1,2:-2]
                                              | p[2:-2,1:-3] | p[2:-2,3:-1])
                                    nxt=grown | (evidence & adjacent)
                                    if np.array_equal(nxt,grown): break
                                    grown=nxt
                                yy,xx=np.nonzero(grown)
                                left=min(x,int(xx.min())) if xx.size else x
                                top=min(y,int(yy.min())) if yy.size else y
                                right=max(x+ww,int(xx.max())+1) if xx.size else x+ww
                                bottom=max(y+wh,int(yy.max())+1) if yy.size else y+wh
                                return corner,((x0+left)/width,(y0+top)/height,
                                    (x0+right)/width,(y0+bottom)/height)
                            return corner
        return None

    hard = locate(edge_x, edge_y)
    if hard:
        return hard
    return locate(faint_x | edge_x, faint_y | edge_y, faint=True)


class LogoGuard:
    def __init__(self, config, log):
        self.auto = not requires_reference(config)
        self.matcher = None
        if not self.auto:
            path = Path(str(config["logo_reference"])).expanduser()
            self.matcher = ReferenceMatcher(_load_reference(path))
        self.log = log
        self.probe = lru_cache(maxsize=1024)(self._probe)
        self.reported = set()
        if self.auto:
            log("LỌC LOGO: Tự dò ước tính đồ họa, chữ và logo bán trong suốt cố định ở góc/mép khung. Không cần ảnh mẫu.")
        else:
            log("LỌC LOGO: Dò ảnh mẫu ở bốn góc, chỉ chọn cảnh thay thế; không sửa watermark hay video nguồn.")

    def _read_frames(self, source, start, duration, single=False):
        vf = "scale=480:270:force_original_aspect_ratio=decrease,format=gray"
        sample_rate = (3 if duration < 3 else 2) if self.auto else 1
        if not single:
            vf = f"fps={sample_rate}:start_time=0," + vf
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(start),
                "-i", source, "-t", str(duration), "-an", "-sn", "-dn",
                "-vf", vf, "-threads", "1"]
        if single:
            args += ["-frames:v", "1"]
        else:
            args += ["-frames:v", str(max(1, math.ceil(duration * sample_rate) + 1))]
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
            if self.auto:
                if len(frames) < 3:
                    # Do not mislabel very short candidates as logo-free.
                    return "uncertain", "Đoạn ngắn, chưa đủ khung để tự dò logo"
                corner = detect_persistent_overlay(frames)
                if corner:
                    return "matched", f"nghi có đồ họa/logo cố định: {corner}"
                return "clean", ""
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
            action = "Cần xem lại" if status == "uncertain" else "Bỏ cảnh"
            self.log(f"LỌC LOGO: {action} {Path(source).name} @ {start:.2f}s: {detail}")
        return status in ("clean", "uncertain")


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
