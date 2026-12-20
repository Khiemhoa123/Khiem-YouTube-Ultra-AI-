"""Selected-window QC and scoped preview helpers for documentary editing."""
from pathlib import Path
import hashlib
import math
import subprocess
import textwrap
import os

# Near-uniform dark image, NOT black letterbox bars or an ordinary dim scene.
_DARK = bytes(1 if i <= 24 else 0 for i in range(256))
_W, _H = 96, 54

def _black(frame):
    return frame.translate(_DARK).count(1) >= len(frame) * .975

class Guard:
    def __init__(self, log):
        self.log = log
        self.results = {}

    def accepts(self, source, start, duration, crop=None):
        path = Path(source)
        key = (str(path), round(start, 6), round(duration, 6), tuple(crop) if crop else None)
        if key not in self.results:
            reason = ""
            try:
                # Sample every decoded source frame, not only CLIP's few stills.
                # Small grayscale frames keep RAM and decode output modest.
                vf = f"scale={_W}:{_H},format=gray"
                if crop:
                    l,t,r,b=map(float,crop)
                    vf=(f"crop=trunc(iw*{r-l:.9f}/2)*2:trunc(ih*{b-t:.9f}/2)*2:"
                        f"trunc(iw*{l:.9f}/2)*2:trunc(ih*{t:.9f}/2)*2,"+vf)
                run = subprocess.run(
                    ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(path),
                     "-t", str(duration), "-map", "0:v:0", "-an",
                     "-vf", vf, "-vsync", "0",
                     "-threads", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                    capture_output=True, timeout=max(25, duration * 4),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                size = _W * _H
                if run.returncode or len(run.stdout) < size or len(run.stdout) % size:
                    reason = "không đọc được hình"
                else:
                    for i in range(0, len(run.stdout), size):
                        if _black(run.stdout[i:i+size]):
                            reason = "có khung hình đen"
                            break
                    if not reason:
                        # A container's duration may be longer than its picture stream.
                        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=duration", "-of", "default=nw=1:nk=1", str(path)],
                            capture_output=True, text=True, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        try:
                            end = float(p.stdout.strip().splitlines()[0])
                            if math.isfinite(end) and start + duration > end + .015:
                                reason = "hết hình trước cuối cảnh"
                        except (ValueError, IndexError):
                            pass
            except (OSError, subprocess.SubprocessError) as e:
                reason = "lỗi giải mã: " + str(e)
            self.results[key] = not reason
            if reason:
                self.log(f"BLACK GUARD: bỏ {'khung crop của ' if crop else ''}{path.name} tại {start:.2f}s ({duration:.2f}s): {reason}.")
        return self.results[key]

    def image_ok(self, source):
        from PIL import Image, ImageOps
        key = (str(source), "image")
        if key not in self.results:
            try:
                with Image.open(source) as im:
                    gray = ImageOps.exif_transpose(im).convert("L").resize((_W, _H))
                    self.results[key] = not _black(gray.tobytes())
            except (OSError, ValueError):
                self.results[key] = False
            if not self.results[key]:
                self.log(f"BLACK GUARD: bỏ ảnh đen/hỏng {Path(source).name}.")
        return self.results[key]

def fallback_card(config, query):
    """Neutral, clearly labeled excerpt; never generate a fake historic photo."""
    from PIL import Image, ImageDraw
    from documentary_v13 import _font
    w,h=map(int,config["res"].split("x"))
    folder=Path(config["out"])/"_documentary_guard"
    folder.mkdir(parents=True,exist_ok=True)
    # An excerpt is not a verified quotation from the real subject.
    excerpt=" ".join(str(query).split()[:18]).strip()
    key=hashlib.sha256(repr((w,h,excerpt,"guard-v1")).encode()).hexdigest()[:24]
    path=folder/(key+".png")
    if not path.exists():
        im=Image.new("RGB",(w,h),"#e8e0d2")
        d=ImageDraw.Draw(im)
        d.rectangle((int(w*.07),int(h*.12),int(w*.93),int(h*.13)),fill="#947c53")
        # Avoid displaying unverified transcribed historical claims as a quote.
        d.text((w/2,h*.38),"ARCHIVAL MATERIAL",anchor="mm",font=_font(max(18,int(h*.07)),True),fill="#292c32")
        d.text((w/2,h*.54),"VISUAL UNAVAILABLE",anchor="mm",font=_font(max(16,int(h*.045))),fill="#555763")
        im.save(path)
    return path.resolve()

def scoped_inputs(voices, scripts, limit, duration_of, config):
    """Read only voice durations intersecting the requested preview window;
    truncate its last WAV and approximate TXT prefix before any AI processing."""
    remaining=float(limit)
    selected_v,selected_t={},{}
    for n,voice in sorted(voices.items()):
        if remaining<=1e-6: break
        if n not in scripts:
            raise ValueError(f"Thiếu TXT phần {n}")
        duration=duration_of(voice)
        if not math.isfinite(duration) or duration<=0:
            raise ValueError(f"Voice phần {n} không hợp lệ")
        selected_v[n],selected_t[n]=voice,scripts[n]
        if duration>remaining+1e-6:
            folder=Path(config["out"])/"_documentary_preview"
            folder.mkdir(parents=True,exist_ok=True)
            st=voice.stat(); ts=scripts[n].stat()
            k=hashlib.sha256(repr((str(voice),st.st_size,st.st_mtime_ns,
                    str(scripts[n]),ts.st_mtime_ns,remaining)).encode()).hexdigest()[:18]
            dest=folder/(f"{n}_{k}.wav")
            txt=folder/(f"{n}_{k}.txt")
            if not dest.exists():
                tmp=dest.with_suffix(".tmp.wav")
                subprocess.run(["ffmpeg","-v","error","-y","-i",str(voice),"-t",str(remaining),
                    "-vn","-c:a","pcm_s16le",str(tmp)],check=True,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                os.replace(tmp,dest)
            if not txt.exists():
                words=scripts[n].read_text(encoding="utf-8-sig").split()
                # Used only if Whisper cannot align the actual truncated audio.
                prefix=words[:max(1,math.ceil(len(words)*remaining/duration))]
                txt.write_text(" ".join(prefix),encoding="utf-8")
            selected_v[n],selected_t[n]=dest,txt
        remaining-=min(remaining,duration)
    return selected_v,selected_t
