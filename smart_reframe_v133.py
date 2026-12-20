"""Opt-in, per-shot bounded reframing of authorized video only.

The original media is never edited. The same normalized crop is exported as
editable CapCut scale/position and implemented by FFmpeg for previews.
"""
from functools import lru_cache
from pathlib import Path
import math
import json
import subprocess
from auto_reframe_v123 import MODE_SMART, approved_files, source_key, max_zoom, display_ratio

def enabled(c):
    return c.get("reframe_mode")==MODE_SMART

def _pad(box, dx, dy):
    l,t,r,b=box
    return (max(0,l-dx),max(0,t-dy),min(1,r+dx),min(1,b+dy))

def _overlap(a,b):
    return min(a[2],b[2])-max(a[0],b[0])>1e-8 and min(a[3],b[3])-max(a[1],b[1])>1e-8

def _inside(inner,outer):
    return all([inner[0]>=outer[0]-1e-8,inner[1]>=outer[1]-1e-8,
                inner[2]<=outer[2]+1e-8,inner[3]<=outer[3]+1e-8])

def crop_candidates(ratio,target,max_scale,logos,faces=(),face_detector=False):
    """Yield minimal zoom, least movement candidate first.
    Boxes are normalized left/top/right/bottom on the actual source."""
    if not (ratio>0 and target>0 and 1<=max_scale<=1.2):
        return
    dw,dh=min(1,ratio/target),min(1,target/ratio)
    required=max(1/dw,1/dh,1.05)
    # Conservative central safety region even if face detection misses a face.
    protect=[(.20,.12,.80,.86),*[_pad(b,.035,.045) for b in faces]]
    marks=[_pad(b,.012,.015) for b in logos]
    if not marks:
        return
    if not face_detector:
        # Optional OpenCV not available: avoid aggressive zoom or panning.
        max_scale=min(max_scale,1.15)
    if required>max_scale+1e-9:
        return
    scales=sorted(set([required,max_scale]+[i/100 for i in range(math.ceil(required*100),math.floor(max_scale*100)+1)]))
    for z in scales:
        cw,ch=min(1,1/(dw*z)),min(1,1/(dh*z))
        mx,my=1-cw,1-ch
        def clip(v,m):return max(0,min(m,v))
        xs={0,mx,mx/2}
        ys={0,my,my/2}
        for l,t,r,b in marks:
            xs.update((clip(r,mx),clip(l-cw,mx)))
            ys.update((clip(b,my),clip(t-ch,my)))
        for x,y in sorted(((x,y) for x in xs for y in ys),
                          key=lambda p: (abs(p[0]-mx/2)+abs(p[1]-my/2),p)):
            if not face_detector and (abs(x-mx/2)>.045 or abs(y-my/2)>.045):
                continue
            box=(x,y,x+cw,y+ch)
            if any(_overlap(box,b) for b in marks) or not all(_inside(b,box) for b in protect):
                continue
            yield dict(scale=z,crop=list(box),
                transform={"x":2*z*dw*(.5-x-cw/2),
                           "y":2*z*dh*(y+ch/2-.5)},
                face_detector=face_detector)

def _crop_samples(frames,box):
    from PIL import Image
    import numpy as np
    x,y,r,b=box
    result=[]
    for frame in frames:
        h,w=frame.shape
        im=Image.fromarray(frame)
        # Keep sample geometry consistent with actual output crop.
        im=im.crop((round(w*x),round(h*y),round(w*r),round(h*b)))
        im=im.resize((480,270),Image.Resampling.BILINEAR)
        result.append(np.asarray(im))
    return result

def _face_boxes(frames):
    # Optional local OpenCV detector; no upload, no new model downloaded.
    try:
        import cv2
        classifier=cv2.CascadeClassifier(str(Path(cv2.data.haarcascades)/"haarcascade_frontalface_default.xml"))
        if classifier.empty(): return [],False
    except (ImportError,AttributeError,OSError):
        return [],False
    result=[]
    try:
        for frame in frames:
            h,w=frame.shape
            for x,y,bw,bh in classifier.detectMultiScale(frame,scaleFactor=1.1,minNeighbors=4,minSize=(20,20)):
                # Include forehead/hair and an extra buffer around the face.
                result.append((max(0,(x-bw*.18)/w),max(0,(y-bh*.32)/h),
                               min(1,(x+bw*1.18)/w),min(1,(y+bh*1.18)/h)))
        return result,True
    except Exception:
        return [],False

class SmartReframe:
    def __init__(self,c,log,legacy=None):
        from logo_guard_v123 import LogoGuard, MODE_AUTO
        self.c=c
        self.log=log
        self.approved=approved_files(c)
        self.legacy=legacy
        # Existing filter retains its old meaning. Auto mode on authorized
        # clips still works when the standalone logo filter is disabled.
        self.detector=legacy or (LogoGuard(dict(c,logo_mode=MODE_AUTO),log) if self.approved else None)
        self.inspect=lru_cache(maxsize=512)(self._inspect)
        self.ratio=lru_cache(maxsize=256)(self._ratio)
        if not self.approved:
            log("SMART REFRAME: chưa chọn video có quyền chỉnh khung; giữ chế độ fit an toàn.")
        else:
            log(f"SMART REFRAME: {len(self.approved)} video đã xác nhận quyền; zoom tối đa {max_zoom(c)*100:.0f}%.")

    @staticmethod
    def key(src,start,duration):
        return str(Path(src).resolve()),round(float(start),6),round(float(duration),6)

    def decision(self,src,start,duration):
        if source_key(src) not in self.approved:
            return ("ok",None) if self.legacy is None or self.legacy.accepts(src,start,duration) else ("reject",None)
        return self.inspect(*self.key(src,start,duration))

    def _ratio(self,source):
        run=subprocess.run(["ffprobe","-v","error","-show_streams","-of","json",source],
                           capture_output=True,timeout=12,check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return display_ratio(json.loads(run.stdout))

    def _inspect(self,src,start,duration):
        from logo_guard_v123 import detect_persistent_overlay
        try:
            frames=self.detector._read_frames(src,start,duration)
            if not frames:
                return "fallback",None
            if self.detector.auto:
                hit=detect_persistent_overlay(frames,return_box=True)
                boxes=[hit[1]] if hit else []
            else:
                boxes=[hit[2] for f in frames if (hit:=self.detector.matcher.detect(f,return_box=True))]
            if not boxes:
                return "ok",None
            faces,detected=_face_boxes(frames)
            h,w=frames[0].shape
            ratio=self.ratio(src)
            # Unusual SAR/rotation or sample geometry must not map incorrectly
            # between source pixels and native CapCut coordinates.
            if ratio is None or abs(ratio/(w/h)-1)>.025:
                self.log(f"SMART REFRAME: {Path(src).name}: tỷ lệ hiển thị chưa chắc chắn, giữ khung gốc.")
                return "fallback",None
            rw,rh=map(float,self.c.get("res","1920x1080").split("x"))
            for i,plan in enumerate(crop_candidates(ratio,rw/rh,max_zoom(self.c),boxes,faces,detected)):
                if i>=24: break
                cropped=_crop_samples(frames,plan["crop"])
                if self.detector.auto:
                    remains=detect_persistent_overlay(cropped)
                else:
                    remains=any(self.detector.matcher.detect(f) for f in cropped)
                if remains: continue
                self.log(f"SMART REFRAME: {Path(src).name} @ {start:.2f}s zoom {plan['scale']*100:.1f}%"
                         + (f", bảo vệ {len(faces)} vùng mặt trên mẫu." if faces else
                            ", bảo vệ vùng trung tâm (không thấy mặt trên mẫu)." if detected else
                            ", bảo vệ vùng trung tâm (thiếu OpenCV)."))
                return "ok",plan
            self.log(f"SMART REFRAME: {Path(src).name} @ {start:.2f}s không có khung an toàn; ưu tiên cảnh khác, có thể giữ nguyên logo.")
            return "fallback",None
        except Exception as exc:
            self.log(f"SMART REFRAME: {Path(src).name}: kiểm tra không hoàn tất; giữ nguyên hình. {str(exc)[-180:]}")
            return "fallback",None

    def planned(self,src,start,duration):
        if source_key(src) not in self.approved: return None
        return self.inspect(*self.key(src,start,duration))[1]

def valid_plan(c,source,plan,interview=False):
    """Defensive authorization validation repeated at export."""
    if not plan or interview or not enabled(c) or source_key(source) not in approved_files(c):
        return None
    try:
        z=float(plan["scale"]); l,t,r,b=map(float,plan["crop"])
        x,y=(float(plan["transform"][k]) for k in ("x","y"))
        if not (1<=z<=max_zoom(c)+1e-8 and 0<=l<r<=1+1e-8 and 0<=t<b<=1+1e-8
                and r-l>=1/z-0.001 and b-t>=1/z-0.001
                and math.isfinite(x) and math.isfinite(y) and abs(x)<=.21 and abs(y)<=.21):
            return None
        return plan
    except (KeyError,TypeError,ValueError):
        return None

def preview_filter(plan,w,h,fps):
    l,t,r,b=plan["crop"]
    return (f"crop=trunc(iw*{r-l:.9f}/2)*2:trunc(ih*{b-t:.9f}/2)*2:"
            f"trunc(iw*{l:.9f}/2)*2:trunc(ih*{t:.9f}/2)*2,"
            f"scale={w}:{h}:flags=lanczos,setsar=1,fps={fps},"
            "tpad=stop_mode=clone:stop_duration=0.15")
