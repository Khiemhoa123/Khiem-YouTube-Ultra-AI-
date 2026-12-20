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
        self.black_ranges = {}
        self.stream_duration = {}
        self.backend = "blackdetect"
        self.decode_errors = set()
        self.backend_reported = False

    @staticmethod
    def _run(args, timeout):
        return subprocess.run(args,capture_output=True,timeout=timeout,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))

    @staticmethod
    def _diagnostic(run):
        detail=run.stderr.decode("utf-8",errors="replace")
        lines=[x.strip() for x in detail.splitlines() if any(k in x.lower() for k in
            ("error","invalid","failed","not found","unrecognized","could not","unable","unsupported"))]
        if not lines: lines=[x.strip() for x in detail.splitlines()[-4:]]
        return f"FFmpeg exit={run.returncode}; " + (" | ".join(lines[-3:])[-450:] or "không có stderr")

    @staticmethod
    def _video_filter(duration,crop):
        # Trim before QC so a black frame after the chosen interval doesn't
        # falsely reject a good source window.
        prefix=f"setpts=PTS-STARTPTS,trim=duration={duration:.6f},"
        if crop:
            l,t,r,b=map(float,crop)
            prefix+=(f"crop=trunc(iw*{r-l:.9f}/2)*2:trunc(ih*{b-t:.9f}/2)*2:"
                     f"trunc(iw*{l:.9f}/2)*2:trunc(ih*{t:.9f}/2)*2,")
        return prefix+f"scale={_W}:{_H}"

    def _blackdetect(self,path,start,duration,crop):
        import re
        vf=self._video_filter(duration,crop)+",format=yuv420p,blackdetect=d=0:pix_th=0.09:pic_th=0.975"
        run=self._run(["ffmpeg","-hide_banner","-nostdin","-v","info","-nostats",
            "-ss",str(start),"-i",str(path),"-t",str(duration),"-map","0:v:0","-an","-sn","-dn",
            "-filter_threads","1","-vf",vf,"-progress","pipe:1","-f","null","-"],
            max(25,duration*4))
        progress=run.stdout.decode("utf-8",errors="replace")
        count=max([int(x) for x in re.findall(r"(?m)^frame=\s*(\d+)\s*$",progress)] or [0])
        if run.returncode or count<=0:
            raise ValueError(self._diagnostic(run)+f"; frame={count}")
        detail=run.stderr.decode("utf-8",errors="replace")
        hits=re.findall(r"black_start:([-+0-9.eE]+)\s+black_end:([-+0-9.eE]+)",detail)
        ranges=[(float(a),float(b)) for a,b in hits]
        return bool(ranges),ranges,count

    def _pgm(self,path,start,duration,crop):
        # Different output path: avoids the Windows rawvideo encoder entirely.
        # Old FFmpeg uses -vsync; newer builds prefer -fps_mode.
        vf=self._video_filter(duration,crop)+",format=gray"
        last=""
        for flags in (["-fps_mode","passthrough"],["-vsync","0"]):
            run=self._run(["ffmpeg","-hide_banner","-nostdin","-v","error",
                "-ss",str(start),"-i",str(path),"-t",str(duration),"-map","0:v:0","-an","-sn","-dn",
                "-filter_threads","1","-vf",vf,*flags,"-threads:v","1","-c:v","pgm",
                "-f","image2pipe","pipe:1"],max(25,duration*4))
            if run.returncode or not run.stdout:
                last=self._diagnostic(run);continue
            try:
                from logo_guard_v123 import _frames_from_pgm
                frames=list(_frames_from_pgm(run.stdout))
                if not frames: raise ValueError("PGM không có frame")
                dark=[_black(frame.tobytes()) for frame in frames]
                # Cache only wholly dark windows, with an interior margin.
                return any(dark),[(0,duration)] if all(dark) else [],len(frames)
            except (ValueError,ImportError) as exc:
                last=str(exc)
        raise ValueError(last or "PGM không đọc được frame")

    def _decode(self,path,start,duration,crop):
        order=(self.backend,"pgm" if self.backend=="blackdetect" else "blackdetect")
        errors=[]
        for method in order:
            try:
                result=(self._blackdetect if method=="blackdetect" else self._pgm)(path,start,duration,crop)
                if method!=self.backend:
                    self.log(f"BLACK GUARD: đổi bộ đọc {self.backend} → {method}; đọc được {result[2]} frame. Lỗi bộ cũ: {errors[-1]}")
                    self.backend=method
                if not self.backend_reported:
                    self.log(f"BLACK GUARD: bộ đọc {method} OK, {result[2]} frame ({duration:.2f}s).")
                    self.backend_reported=True
                return result
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                errors.append(f"{method}: {str(exc)[-450:]}")
        raise ValueError(" | ".join(errors))

    def accepts(self, source, start, duration, crop=None):
        path=Path(source)
        key=(str(path),round(start,6),round(duration,6),tuple(crop) if crop else None)
        if key in self.results: return self.results[key]
        region=(str(path),tuple(crop) if crop else None)
        if any(a<=start+1e-8 and b>=start+duration-1e-8
               for a,b in self.black_ranges.get(region,())):
            self.results[key]=False
            return False
        reason=""
        decoding_error=False
        try:
            black,ranges,count=self._decode(path,start,duration,crop)
            if black:
                reason="có khung hình đen"
                # Only reuse the secure interior of timed dark runs: exclude
                # transition/seek rounding and last-frame uncertainty.
                for a,b in ranges:
                    lo=start+max(0,a)+.12;hi=start+min(duration,b)-.12
                    if hi>lo: self.black_ranges.setdefault(region,[]).append((lo,hi))
            else:
                pathkey=str(path)
                if pathkey not in self.stream_duration:
                    try:
                        p=self._run(["ffprobe","-v","error","-select_streams","v:0",
                            "-show_entries","stream=duration","-of","default=nw=1:nk=1",str(path)],15)
                        self.stream_duration[pathkey]=float(p.stdout.decode().strip().splitlines()[0])
                    except (ValueError,IndexError,OSError,subprocess.SubprocessError):
                        self.stream_duration[pathkey]=None
                end=self.stream_duration[pathkey]
                if end is not None and math.isfinite(end) and start+duration>end+.015:
                    reason="hết hình trước cuối cảnh"
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            reason="không đọc được hình bằng cả hai bộ giải mã: "+str(exc)
            decoding_error=True
        self.results[key]=not reason
        if reason:
            if not decoding_error or region not in self.decode_errors:
                self.log(f"BLACK GUARD: bỏ {'khung crop của ' if crop else ''}{path.name} tại {start:.2f}s ({duration:.2f}s): {reason}.")
            if decoding_error:
                self.decode_errors.add(region)
                if len(self.decode_errors)==3:
                    self.log("BLACK GUARD CẢNH BÁO: nhiều nguồn cùng không giải mã được; kiểm tra FFmpeg/stderr ở các dòng trên. Không kết luận nguồn bị đen.")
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
