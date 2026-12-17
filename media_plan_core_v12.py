"""Media Plan nhập tư liệu cho Khiêm YouTube V12, không thay đổi bộ dựng."""
from __future__ import annotations
import argparse, csv, hashlib, html, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unicodedata
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode, urlparse, quote
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from PIL import Image, ImageOps

VERSION = "12.1.3-fast-video-beta"
NETWORK_TIMEOUT = 12
IMAGE_LIMIT = 30 * 1024 * 1024
SEARCH_VIDEO_LIMIT = 80 * 1024 * 1024
AUTO_CLIP_SECONDS = 8
MAX_BYTES = 1024 * 1024 * 1024
USER_AGENT = "KhiemYouTubeAutoMedia/12.0 (media sourcing; personal desktop tool)"
SEARCH_KINDS = ("commons_search","media_search")
FOLDERS = {"image": "03 - Hinh Anh", "video": "04 - Video", "interview": "05 - Interview"}
Image.MAX_IMAGE_PIXELS = 60_000_000

class Cancelled(Exception): pass
class RateLimited(Exception): pass

def project_tokens(value):
    value=unicodedata.normalize("NFKD",str(value or "").casefold().replace("đ","d"))
    value="".join(c for c in value if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+",value,flags=re.UNICODE)

def check_project(plan, base):
    """Require an explicit folder identity or a matching legacy project prefix."""
    actual=Path(base).name
    explicit=plan.get("target_project")
    label=explicit if explicit is not None else plan.get("project")
    if not isinstance(label,str) or not label.strip():
        raise ValueError(f"Media Plan thiếu tên dự án. Thêm target_project: {actual!r} vào JSON sau khi kiểm tra đúng nội dung.")
    expected=project_tokens(label); selected=project_tokens(actual)
    match=bool(expected and selected and expected==selected)
    if explicit is None and len("".join(selected))>=8:
        match=match or expected[:len(selected)]==selected
    if not match:
        raise ValueError(f"SAI DỰ ÁN: Media Plan dành cho {label!r}, nhưng đang chọn {actual!r}. Chọn đúng dự án hoặc đúng JSON. Chưa tải/ghi bất kỳ tư liệu nào.")


def safe(s):
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", str(s)).strip("_")[:70] or "media"

def seconds(value):
    if isinstance(value, bool): raise ValueError("Timecode không hợp lệ")
    if isinstance(value, (int, float)): n = float(value)
    elif isinstance(value, str):
        bits = value.strip().split(":")
        if not 1 <= len(bits) <= 3 or any(not re.fullmatch(r"\d+(?:\.\d+)?", b) for b in bits): raise ValueError(f"Timecode không hợp lệ: {value}")
        if len(bits) > 1 and any(float(x) >= 60 for x in bits[1:]): raise ValueError(f"Timecode không hợp lệ: {value}")
        n = 0.0
        for v in bits: n = n * 60 + float(v)
    else: raise ValueError("Timecode không hợp lệ")
    if not 0 <= n <= 86400: raise ValueError("Timecode ngoài khoảng 0–24 giờ")
    return n

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()

def key(value): return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:18]
def strip_html(s): return html.unescape(re.sub(r"<[^>]+>", "", str(s or ""))).strip()
def is_https(s):
    p = urlparse(str(s))
    return p.scheme == "https" and bool(p.hostname) and not p.username and not p.password

def load_plan(path):
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("schema_version") != 1: raise ValueError("Thiếu schema_version: 1")
    assets = plan.get("assets")
    if not isinstance(assets, list) or not assets: raise ValueError("assets phải là danh sách có ít nhất một mục")
    if len(assets) > 500: raise ValueError("Tối đa 500 mục mỗi lần chạy")
    for i,a in enumerate(assets,1):
        if not isinstance(a,dict): raise ValueError(f"Mục {i}: cần object")
        if a.get("type") not in FOLDERS: raise ValueError(f"Mục {i}: type phải là image, video hoặc interview")
        if not re.fullmatch(r"0|[1-9]\d{0,2}", str(a.get("part", ""))): raise ValueError(f"Mục {i}: part phải là số nguyên 0–999")
        src = a.get("source")
        if not isinstance(src,dict) or src.get("kind") not in ("local", "direct", "youtube", *SEARCH_KINDS): raise ValueError(f"Mục {i}: source.kind không hợp lệ")
        kind = src["kind"]
        field = {"local":"path", "direct":"url", "youtube":"url", "commons_search":"query","media_search":"query"}[kind]
        if not isinstance(src.get(field),str) or not src[field].strip(): raise ValueError(f"Mục {i}: thiếu source.{field}")
        if "fallback_query" in src and (kind!="direct" or a["type"]!="image" or not isinstance(src["fallback_query"],str) or not src["fallback_query"].strip()):raise ValueError(f"Mục {i}: fallback_query chỉ dùng cho ảnh direct")
        if kind in ("direct","youtube") and not is_https(src["url"]): raise ValueError(f"Mục {i}: chỉ nhận URL HTTPS")
        if kind == "youtube":
            host = urlparse(src["url"]).hostname
            if host not in ("youtube.com","www.youtube.com","m.youtube.com","youtu.be"): raise ValueError(f"Mục {i}: link YouTube không hợp lệ")
            if a["type"] == "image": raise ValueError(f"Mục {i}: không lấy ảnh từ link YouTube")
        if a["type"] != "image" and ("start" in a or "end" in a):
            if not ("start" in a and "end" in a) or seconds(a["end"]) <= seconds(a["start"]): raise ValueError(f"Mục {i}: end phải lớn hơn start")
        if kind == "youtube" and not ("start" in a and "end" in a): raise ValueError(f"Mục {i}: YouTube cần start và end")
        if kind in SEARCH_KINDS:
            count = src.get("count",1)
            if not isinstance(count,int) or isinstance(count,bool) or not 1 <= count <= 20: raise ValueError(f"Mục {i}: count từ 1–20")
            if a["type"] == "interview": raise ValueError(f"Mục {i}: interview cần nguồn đã xác định")
    return plan

class Engine:
    def __init__(self, plan_path, output, allow_external=False, log=print, cancel=None, workers=4, event=None, folders=None, allow_search=False, valid_parts=None, require_project_match=False, fast_youtube=False):
        self.plan_path = Path(plan_path).resolve()
        self.output = Path(output).resolve()
        self.allow_external = allow_external
        self.allow_search = allow_search
        self.require_project_match = require_project_match
        self.fast_youtube = fast_youtube
        self.valid_parts = None if valid_parts is None else set(valid_parts)
        self.folders = {k:Path(v).resolve() for k,v in (folders or {k:self.output/name for k,name in FOLDERS.items()}).items()}
        self.review_root = self.output / "_AUTO_MEDIA_REVIEW"
        self.log = log
        self.cancel = cancel or threading.Event()
        self.cache = self.output / ".auto_media_cache"
        self.rows = []
        self.identities = {}
        self.hashes = set()
        self.image_hashes = []
        self.review_hashes=set()
        self.review_image_hashes=[]
        self.workers = max(1,min(6,int(workers)))
        self.event = event or (lambda *args:None)
        self.lock = threading.RLock()
        self.source_locks = {}
        self.ident_locks = {}
        self.network = threading.BoundedSemaphore(self.workers)
        self.encoders = threading.BoundedSemaphore(2)
        self.provider_cooldown = {}
        self.host_locks={}
        self.host_last={}
        self.cooldown_file=self.cache/"host_cooldown.json"
        try:
            raw=json.loads(self.cooldown_file.read_text(encoding="utf-8"))
            self.host_until={k:float(v) for k,v in raw.items() if float(v)>time.time()}
        except (OSError,ValueError,TypeError,AttributeError):
            self.host_until={}

        self.group_done = 0
        self.group_counts = {}
        self.group_total = 0
    def keyed_lock(self,mapping,name):
        with self.lock:
            return mapping.setdefault(name,threading.Lock())
    def update(self,n,state,detail=""):
        self.event(n,state,detail)
    def relative(self,path):
        path=Path(path).resolve()
        return str(path.relative_to(self.output)) if path.is_relative_to(self.output) else str(path)
    def export_folder(self,kind,part,review=False):
        with self.lock:
            root=(self.review_root/kind) if review else self.folders[kind]
            root.mkdir(parents=True,exist_ok=True)
            candidates=[]
            for x in root.iterdir():
                m=re.match(r"^(\d+)",x.name)
                if x.is_dir() and m and int(m[1])==int(part):candidates.append(x)
            if len(candidates)>1:raise ValueError(f"Trùng thư mục số {part} trong {root}")
            target=candidates[0] if candidates else root/str(part)
            target.mkdir(exist_ok=True)
            if target.resolve().parent != root.resolve():raise ValueError("Thư mục Number phải nằm trực tiếp trong thư mục tư liệu")
            return target
    def identity(self,a,src):
        source_identity=src.get("url") or str((self.plan_path.parent / src.get("path","")).resolve())
        end=seconds(a["end"]) if "end" in a else ("auto_8s" if src.get("search_video") else None)
        return key([a["type"],"review" if src.get("commons") else "selected",source_identity,seconds(a["start"]) if "start" in a else None,end])

    def check(self):
        if self.cancel.is_set(): raise Cancelled()
    def run_command(self, args, limit=180):
        self.check()
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
        started=time.monotonic()
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw) as p:
            try:
                while True:
                    self.check()
                    if time.monotonic()-started>limit: raise TimeoutError(f"Xử lý quá {limit}s, đã bỏ qua để tiếp tục")
                    try: out, err = p.communicate(timeout=0.5); break
                    except subprocess.TimeoutExpired: pass
            except (Cancelled,TimeoutError):
                p.terminate()
                try: p.communicate(timeout=3)
                except subprocess.TimeoutExpired: p.kill(); p.communicate()
                raise
        if p.returncode: raise RuntimeError((err or out).decode(errors="replace").strip()[-1400:] or f"Lỗi {p.returncode}")
        return out.decode(errors="replace")
    def run_youtube_command(self,args,n,limit=150):
        """Stream real yt-dlp status without blocking the UI or guessing percentages."""
        from collections import deque
        import queue,signal
        self.check()
        kw={"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {"start_new_session":True}
        data=queue.Queue();tail=deque(maxlen=20);started=time.monotonic();last_event=0
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",bufsize=1,**kw) as p:
            def read():
                try:
                    for line in p.stdout:data.put(line.strip())
                finally:data.put(None)
            threading.Thread(target=read,daemon=True).start()
            done=False
            try:
                while not done or p.poll() is None:
                    self.check()
                    now=time.monotonic()
                    if now-started>limit:raise TimeoutError(f"Tải YouTube quá {limit}s; đã dừng để không treo hàng đợi.")
                    try:line=data.get(timeout=.25)
                    except queue.Empty:line=""
                    if line is None:done=True;continue
                    if line:
                        tail.append(line)
                        if line.startswith("MEDIA_PROGRESS "):
                            self.update(n,"Tải",line.removeprefix("MEDIA_PROGRESS ").strip()[:180]);last_event=now
                        elif line.startswith(("[download]","[Merger]","[VideoRemuxer]")) and now-last_event>=.5:
                            self.update(n,"Tải",line[:180]);last_event=now
                        elif line.startswith("frame=") and now-last_event>=1:
                            self.update(n,"Tải đoạn",line[:180]);last_event=now
                    if now-last_event>=2:
                        self.update(n,"Tải",f"YouTube • đang nhận dữ liệu/xử lý • {now-started:.0f}s");last_event=now
            except (Cancelled,TimeoutError):
                # yt-dlp may start FFmpeg. Stop this process tree only.
                if p.poll() is None:
                    if os.name=="nt":
                        subprocess.run(["taskkill","/PID",str(p.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,check=False,creationflags=subprocess.CREATE_NO_WINDOW)
                    else:
                        try:os.killpg(p.pid,signal.SIGTERM)
                        except ProcessLookupError:pass
                    try:p.wait(timeout=3)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
                raise
        if p.returncode:raise RuntimeError("\n".join(tail)[-1400:] or f"yt-dlp lỗi {p.returncode}")
    def youtube_probe(self,path):
        return json.loads(self.run_command([self.tool("ffprobe"),"-v","error","-show_format","-show_streams","-of","json",str(path)],limit=15))
    def youtube_download(self,src,n,section=None):
        import importlib.util
        try:downloader=[self.tool("yt-dlp")]
        except RuntimeError:
            if getattr(sys,"frozen",False) or not importlib.util.find_spec("yt_dlp"):
                raise RuntimeError("Thiếu yt-dlp; đặt yt-dlp.exe và deno.exe trong tools.")
            downloader=[sys.executable,"-m","yt_dlp"]
        # Reuse a full source from previous runs before requesting a new section.
        full=self.cache/("yt_"+key(src["url"])+".mp4")
        if full.is_file() and full.stat().st_size:
            self.update(n,"Tải","Có sẵn video nguồn trong cache");return full,False
        prefix=full.with_suffix("") if section is None else self.cache/("yt_section_"+key([src["url"],*section]))
        final=prefix.with_suffix(".mp4")
        with self.keyed_lock(self.source_locks,str(prefix)):
            self.check()
            if full.is_file() and full.stat().st_size:return full,False
            if final.is_file() and final.stat().st_size:
                self.update(n,"Tải","Dùng đoạn video đã tải");return final,section is not None
            self.update(n,"Tải đoạn" if section else "Tải",f"YouTube • {section[0]:.2f}–{section[1]:.2f}s" if section else "YouTube • tải video nguồn được cấp quyền")
            args=downloader+["--no-playlist","--newline","--progress","--progress-delta","1","--progress-template","download:MEDIA_PROGRESS %(progress._percent_str)s | %(progress._speed_str)s | ETA %(progress._eta_str)s","--socket-timeout","12","--retries","1","--fragment-retries","1","--concurrent-fragments","3","--max-filesize","1G","--ffmpeg-location",str(Path(self.tool("ffmpeg")).parent),"-f","bv*[height<=1080]+ba/b[height<=1080]","--merge-output-format","mp4","--remux-video","mp4"]
            if section is not None:args+=["--download-sections",f"*{section[0]:.3f}-{section[1]:.3f}","--force-keyframes-at-cuts"]
            # Publish cache only after download and probing succeeded. Partial files never count as cached.
            with tempfile.TemporaryDirectory(dir=self.cache,prefix="youtube_") as td:
                output=Path(td)/"download.mp4"
                with self.network:self.run_youtube_command(args+["-o",str(output.with_suffix(""))+".%(ext)s","--",src["url"]],n,limit=150)
                if not output.is_file() or not output.stat().st_size:raise RuntimeError("Không lấy được MP4 từ nguồn YouTube.")
                info=self.youtube_probe(output);duration=float(info.get("format",{}).get("duration",0) or 0)
                if duration<=0 or not any(x.get("codec_type")=="video" for x in info.get("streams",[])):raise RuntimeError("Nguồn tải không có video hợp lệ")
                if section is not None and abs(duration-(section[1]-section[0]))>.35:
                    raise RuntimeError(f"Đoạn tải nhanh lệch thời lượng ({duration:.2f}s). Bỏ chọn tải nhanh và chạy lại để cắt từ nguồn gốc.")
                self.check();os.replace(output,final)
            return final,section is not None
    def tool(self, name):
        binary=name+(".exe" if os.name=="nt" else "")
        roots=(Path(__file__).resolve().parent,Path(sys.executable).resolve().parent,Path(getattr(sys,"_MEIPASS",Path(__file__).parent)))
        options=[base / rel / binary for base in roots for rel in ("tools/ffmpeg","tools","bin",".")]
        found=next((str(p) for p in options if p.is_file()),None) or shutil.which(name)
        if not found: raise RuntimeError(f"Chưa có {name}. Xem README để cài đặt.")
        return found
    def request(self, url):
        if not is_https(url): raise ValueError("Chỉ hỗ trợ HTTPS")
        r = urlopen(Request(url, headers={"User-Agent":USER_AGENT}), timeout=NETWORK_TIMEOUT)
        if not is_https(r.geturl()): r.close(); raise ValueError("URL chuyển hướng không an toàn")
        return r
    @staticmethod
    def host_key(url):
        host=(urlparse(url).hostname or "").lower()
        for domain in ("wikimedia.org","archive.org"):
            if host==domain or host.endswith("."+domain):return domain
        return host
    def cooldown_message(self,host,until):
        return f"{host}: HTTP 429 • Tạm dừng nguồn đến {time.strftime('%H:%M:%S',time.localtime(until))}. Chạy lại sau thời điểm này."
    def set_cooldown(self,host,headers=None):
        retry=(headers or {}).get("Retry-After","")
        try: delay=float(retry)
        except (ValueError,TypeError):
            try:delay=parsedate_to_datetime(retry).timestamp()-time.time()
            except (ValueError,TypeError,OverflowError,AttributeError):delay=60
        if not (0<=delay<float("inf")):delay=60
        until=time.time()+max(60,delay)
        with self.lock:
            self.host_until[host]=max(until,self.host_until.get(host,0))
            try:
                self.cache.mkdir(parents=True,exist_ok=True)
                tmp=self.cooldown_file.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.host_until),encoding="utf-8")
                os.replace(tmp,self.cooldown_file)
            except OSError as e:self.log(f"Không lưu được thời gian chờ nguồn: {e}")
        return self.host_until[host]
    @contextmanager
    def network_response(self,url):
        host=self.host_key(url)
        with self.keyed_lock(self.host_locks,host):
            self.check()
            with self.lock:until=self.host_until.get(host,0)
            if until>time.time():raise RateLimited(self.cooldown_message(host,until))
            # Space Wikimedia requests; other hosts can still run concurrently.
            if host in ("wikimedia.org","archive.org"):
                delay=(.75 if host=="wikimedia.org" else 1.0)-(time.monotonic()-self.host_last.get(host,0))
                if delay>0 and self.cancel.wait(delay):raise Cancelled()
            with self.network:
                self.check()
                try:
                    with self.request(url) as response:yield response
                except HTTPError as e:
                    if e.code==429:
                        until=self.set_cooldown(host,e.headers)
                        raise RateLimited(self.cooldown_message(host,until)) from e
                    raise
                finally:self.host_last[host]=time.monotonic()

    def download(self,url,limit=MAX_BYTES,n=0):
        dest=self.cache/(key(url)+".bin")
        lock=self.keyed_lock(self.source_locks,str(dest))
        with lock:
            self.check()
            if dest.exists() and dest.stat().st_size:
                if dest.stat().st_size>limit: raise ValueError("Nguồn cache vượt giới hạn dung lượng")
                self.update(n,"Tải","Có sẵn trong cache");return dest
            temp=dest.with_suffix(".part")
            try:
                self.check()
                self.update(n,"Tải","Đang kết nối nguồn")
                with self.network_response(url) as r,temp.open("wb") as f:
                    started=time.monotonic(); last=0
                    length=int(getattr(r,"headers",{}).get("Content-Length","0") or 0)
                    if length>limit: raise ValueError(f"Nguồn quá lớn ({length/1048576:.1f} MB)")
                    total=0
                    reader=getattr(r,"read1",r.read)
                    while True:
                        self.check()
                        if time.monotonic()-started>120: raise TimeoutError("Tải quá 120s, bỏ qua nguồn")
                        block=reader(256*1024)
                        if not block:break
                        total+=len(block)
                        if total>limit: raise ValueError(f"Nguồn vượt giới hạn {limit//1048576} MB")
                        f.write(block)
                        now=time.monotonic()
                        if now-last>=1.0:
                            last=now
                            label=f"{total/1048576:.1f} MB"+(f" / {length/1048576:.1f} MB ({min(100,100*total/length):.0f}%)" if length else "")
                            self.update(n,"Tải",label)
                    if total==0: raise ValueError("Nguồn rỗng")
                    if length and total!=length: raise ValueError("Tệp tải thiếu dữ liệu")
                os.replace(temp,dest)
                return dest
            finally:temp.unlink(missing_ok=True)
    def query_json(self,url,provider):
        cached=self.cache/("search_"+key(url)+".json")
        with self.keyed_lock(self.source_locks,str(cached)):
            self.check()
            if cached.exists() and time.time()-cached.stat().st_mtime<6*3600:
                try:return json.loads(cached.read_text(encoding="utf-8"))
                except Exception:pass
            with self.lock:
                if time.monotonic()<self.provider_cooldown.get(provider,0): raise RuntimeError(f"{provider} đang bận, tạm ngừng truy vấn")
            try:
                self.check()
                with self.network_response(url) as r:
                    buf=bytearray();start=time.monotonic();reader=getattr(r,"read1",r.read)
                    while True:
                        self.check()
                        if time.monotonic()-start>15:raise TimeoutError(f"{provider} phản hồi quá lâu")
                        chunk=reader(65536)
                        if not chunk:break
                        buf.extend(chunk)
                        if len(buf)>4*1024*1024:raise ValueError("Phản hồi tìm kiếm quá lớn")
                data=json.loads(buf)
                if "error" in data:
                    err=data["error"]
                    if isinstance(err,dict) and ("busy" in err.get("code","") or "ratelimit" in err.get("code","")):
                        with self.lock:self.provider_cooldown[provider]=time.monotonic()+60
                    raise RuntimeError(str(err.get("info",err) if isinstance(err,dict) else err))
                cached.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
                return data
            except HTTPError as e:
                if e.code in (429,503):
                    with self.lock:self.provider_cooldown[provider]=time.monotonic()+60
                raise RuntimeError(f"{provider}: HTTP {e.code}") from e
    def commons(self, src, typ):
        query=src["query"]+(" filetype:bitmap" if typ=="image" else " filetype:video")
        params=dict(action="query",format="json",generator="search",gsrsearch=query,gsrnamespace=6,gsrlimit=min(30,src.get("count",1)*2+4),prop="imageinfo",iiprop="url|mime|size|extmetadata",iiextmetadatafilter="LicenseShortName|LicenseUrl|Artist")
        if typ=="image":params["iiurlwidth"]=1280
        data=self.query_json("https://commons.wikimedia.org/w/api.php?"+urlencode(params),"Wikimedia")
        pages=sorted(data.get("query",{}).get("pages",{}).values(),key=lambda p:p.get("index",9999))
        for p in pages:
            ii=(p.get("imageinfo") or [{}])[0];meta=ii.get("extmetadata",{})
            def m(k):return strip_html(meta.get(k,{}).get("value",""))
            license_name=m("LicenseShortName");license_url=m("LicenseUrl")
            if not license_name.lower().startswith(("cc by ","cc by-sa ","cc0","public domain")):continue
            mime=ii.get("mime","")
            if typ=="image" and not mime.startswith("image/"):continue
            if typ!="image" and not mime.startswith("video/"):continue
            if typ!="image" and (ii.get("size") or 0)>SEARCH_VIDEO_LIMIT:continue
            url=(ii.get("thumburl") or ii.get("url")) if typ=="image" else ii.get("url")
            if not is_https(url):continue
            alternative=ii.get("url","") if typ=="image" and (ii.get("size") or 0)<=IMAGE_LIMIT else ""
            yield {"kind":"direct","url":url,"alternative":alternative,"title":p.get("title",""),"license":license_name,"license_url":license_url,"attribution":m("Artist"),"page":ii.get("descriptionurl",""),"commons":True,"search_video":typ=="video","limit":IMAGE_LIMIT if typ=="image" else SEARCH_VIDEO_LIMIT}
    def openverse(self,src):
        params=dict(q=src["query"][:200],license="by,by-sa,cc0,pdm",page_size=min(20,src.get("count",1)*2+4))
        data=self.query_json("https://api.openverse.org/v1/images/?"+urlencode(params),"Openverse")
        for item in data.get("results",[]):
            lic=item.get("license","").lower()
            if lic not in ("by","by-sa","cc0","pdm") or item.get("mature"):continue
            url=item.get("url","")
            if not is_https(url) or (item.get("filesize") or 0)>IMAGE_LIMIT:continue
            if item.get("width") and item.get("height") and min(item["width"],item["height"])<320:continue
            yield {"kind":"direct","url":url,"title":item.get("title") or "Openverse","license":("CC "+lic.upper()+" "+str(item.get("license_version") or "")).strip() if lic!="pdm" else "Public domain mark","license_url":item.get("license_url") or "","attribution":item.get("attribution") or item.get("creator") or "","page":item.get("foreign_landing_url") or "","commons":True,"limit":IMAGE_LIMIT}
    @staticmethod
    def archive_license(value):
        # Match only exact CC BY / BY-SA / CC0 / PDM terms. Exclude NC, ND, unknown rights.
        urls=value if isinstance(value,list) else [value]
        for url in urls:
            if not isinstance(url,str):continue
            parsed=urlparse(url.strip())
            if parsed.scheme not in ("http","https") or parsed.hostname not in ("creativecommons.org","www.creativecommons.org"):continue
            path=parsed.path.rstrip("/")
            m=re.fullmatch(r"/licenses/(by|by-sa)/(1\.0|2\.0|2\.5|3\.0|4\.0)(?:/[a-z]{2})?",path,re.I)
            if m:return "CC "+m[1].upper()+" "+m[2], "https://creativecommons.org"+path+"/"
            if path=="/publicdomain/zero/1.0":return "CC0 1.0","https://creativecommons.org/publicdomain/zero/1.0/"
            if path=="/publicdomain/mark/1.0":return "Public domain mark","https://creativecommons.org/publicdomain/mark/1.0/"
        return None
    def archive(self,src,typ):
        # Keep query literal and bound; search metadata rather than arbitrary web pages.
        words=" ".join(re.findall(r"[^\W_]+",src["query"],re.UNICODE))[:180].strip()
        if not words:return
        kind="image" if typ=="image" else "movies"
        query=f'"{words}" AND mediatype:{kind} AND licenseurl:[* TO *]'
        params=[("q",query),("output","json"),("rows",min(12,src.get("count",1)*2+4)),("fl[]","identifier"),("fl[]","licenseurl"),("fl[]","title")]
        data=self.query_json("https://archive.org/advancedsearch.php?"+urlencode(params),"Internet Archive")
        for item in data.get("response",{}).get("docs",[]):
            ident=item.get("identifier","")
            if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}",ident) or ident in (".",".."):continue
            if not self.archive_license(item.get("licenseurl")):continue
            meta=self.query_json("https://archive.org/metadata/"+quote(ident,safe=""),"Internet Archive")
            info=meta.get("metadata") or {}
            restricted=str(info.get("access-restricted-item","")).lower() in ("true","1","yes")
            license_info=self.archive_license(info.get("licenseurl"))
            if restricted or not license_info or info.get("mediatype")!=kind:continue
            limit=IMAGE_LIMIT if typ=="image" else SEARCH_VIDEO_LIMIT
            candidates=[]
            for f in meta.get("files",[]):
                name=f.get("name","")
                if not isinstance(name,str) or name.startswith("/") or any(x in ("..",".","") for x in name.split("/")):continue
                if f.get("private") in (True,"true","1",1) or f.get("source") not in ("original","derivative"):continue
                lower=name.lower()
                if lower.endswith(("_thumb.jpg","_archive.torrent","__ia_thumb.jpg")):continue
                if not lower.endswith((".jpg",".jpeg",".png",".webp") if typ=="image" else (".mp4",".webm")):continue
                try:size=int(f.get("size",0))
                except (TypeError,ValueError):continue
                if not 0<size<=limit:continue
                # Prefer original images and reasonably sized video files.
                rank=(f.get("source")!="original" if typ=="image" else not lower.endswith(".mp4"),size)
                candidates.append((rank,name))
            if not candidates:continue
            # One actual media file per item, never thumbnails/icons as fallback.
            _,name=min(candidates)
            creator=info.get("creator","")
            if isinstance(creator,list):creator="; ".join(str(x) for x in creator)
            yield {"kind":"direct","url":"https://archive.org/download/"+quote(ident,safe="")+"/"+quote(name,safe="/"),"title":str(info.get("title") or item.get("title") or ident),"license":license_info[0],"license_url":license_info[1],"attribution":str(creator),"page":"https://archive.org/details/"+quote(ident,safe=""),"commons":True,"search_video":typ=="video","limit":limit}
    def get_source(self, src, n=0):
        kind=src["kind"]
        if kind == "local":
            p=Path(src["path"]).expanduser()
            if not p.is_absolute(): p=self.plan_path.parent/p
            if not p.is_file(): raise FileNotFoundError(p)
            return p
        if not src.get("commons") and not self.allow_external:
            raise PermissionError("Chưa xác nhận quyền sử dụng nguồn trực tuyến trong giao diện.")
        if kind == "direct":
            try:return self.download(src["url"],src.get("limit",MAX_BYTES),n)
            except (Cancelled,RateLimited):raise
            except Exception:
                alt=src.get("alternative")
                if not alt or alt==src["url"] or not is_https(alt):raise
                self.update(n,"Tải","Thumbnail lỗi; thử ảnh gốc")
                return self.download(alt,src.get("limit",MAX_BYTES),n)
        if kind == "youtube":
            return self.youtube_download(src,n)[0]
        raise ValueError("Nguồn không hợp lệ")
    @staticmethod
    def dhash(path):
        with Image.open(path) as im:
            small=im.convert("L").resize((9,8),Image.Resampling.LANCZOS)
            pixels=list(small.get_flattened_data() if hasattr(small,"get_flattened_data") else small.getdata())
        return sum((pixels[y*9+x]>pixels[y*9+x+1])<< (y*8+x) for y in range(8) for x in range(8))
    def record(self,a,src,status,detail="",output=""):
        with self.lock:self.rows.append(dict(part=str(a["part"]),type=a["type"],status=status,title=src.get("title",a.get("title","")),source=src.get("page") or src.get("url") or src.get("path") or src.get("query",""),start=a.get("start",""),end=a.get("end",""),file=output,license=src.get("license",a.get("license","")),license_url=src.get("license_url",""),attribution=src.get("attribution",""),detail=detail))
    def process(self,a,src,n):
        ident=self.identity(a,src)
        with self.keyed_lock(self.ident_locks,ident):
            return self.process_locked(dict(a),src,n,ident)
    def process_locked(self,a,src,n,ident):
        self.check()
        if ident in self.identities:
            self.record(a,src,"duplicate","Nguồn và timecode đã dùng",self.identities[ident]);return False
        kind=a["type"]
        auto_clip=kind=="video" and src.get("search_video") and "end" not in a
        review=bool(src.get("commons"))
        hashes=self.review_hashes if review else self.hashes
        image_hashes=self.review_image_hashes if review else self.image_hashes
        folder=self.export_folder(kind,a["part"],review=review)
        ext=".jpg" if kind=="image" else ".mp4"
        final=folder/(f"{n:03d}_{safe(a.get('title',src.get('title',kind)))}_{ident[:8]}"+ext)
        if final.is_file() and final.stat().st_size:
            try:
                if kind=="image":
                    with Image.open(final) as im:im.verify()
                    dh=self.dhash(final)
                else:
                    result=float(self.run_command([self.tool("ffprobe"),"-v","error","-show_entries","format=duration","-of","csv=p=0",str(final)],limit=15).strip())
                    if auto_clip:a.update(start=0,end=min(result,AUTO_CLIP_SECONDS))
                    elif "start" in a and "end" in a and abs(result-(seconds(a["end"])-seconds(a["start"])))>.35:raise ValueError("File cũ lệch thời lượng")
            except Exception:raise RuntimeError(f"File cũ không hợp lệ; chuyển ra ngoài rồi thử lại: {final.name}")
            with self.lock:
                self.identities[ident]=self.relative(final);hashes.add(digest(final))
                if kind=="image":image_hashes.append(dh)
                self.record(a,src,"review_existing" if review else "existing","Đã xử lý từ lần trước",self.identities[ident])
            self.update(n,"Kiểm tra file cũ",final.name)
            return "existing"
        section_download=False
        if self.fast_youtube and src["kind"]=="youtube":
            if not self.allow_external:raise PermissionError("Chưa xác nhận quyền tải nguồn trực tuyến.")
            media,section_download=self.youtube_download(src,n,(seconds(a["start"]),seconds(a["end"])))
        else:media=self.get_source(src,n)
        self.update(n,"Xử lý",src.get("title",a.get("title","")))
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            staged=Path(tmp)/("media"+ext)
            if kind=="image":
                with Image.open(media) as im:
                    im=ImageOps.exif_transpose(im)
                    if min(im.size)<320:raise ValueError("Ảnh quá nhỏ (<320 px cạnh ngắn)")
                    im.thumbnail((2560,2560),Image.Resampling.LANCZOS)
                    im.convert("RGB").save(staged,quality=92)
                dh=self.dhash(staged)
            else:
                with self.encoders:
                    self.check()
                    ffprobe=self.tool("ffprobe")
                    raw=self.run_command([ffprobe,"-v","error","-show_format","-show_streams","-of","json",str(media)],limit=15)
                    info=json.loads(raw)
                    if not any(s.get("codec_type")=="video" for s in info.get("streams",[])):raise ValueError("Không có video stream")
                    duration=float(info["format"].get("duration",0) or 0)
                    original_start=seconds(a.get("start",0))
                    original_end=seconds(a["end"]) if "end" in a else min(duration,AUTO_CLIP_SECONDS) if auto_clip else duration
                    start,end=(0,original_end-original_start) if section_download else (original_start,original_end)
                    if kind=="interview" and not any(x.get("codec_type")=="audio" for x in info.get("streams",[])):raise ValueError("Interview phải có âm thanh.")
                    if not duration or end>duration+0.15 or start>=duration or end<=start:raise ValueError(f"Timecode ngoài độ dài nguồn ({duration:.2f}s)")
                    end=min(end,duration)
                    if auto_clip:a.update(start=start,end=end)
                    self.update(n,"Cắt video",f"{original_start:.1f}–{original_end:.1f}s • chuẩn hóa đoạn tải nhanh" if section_download else f"{start:.1f}–{end:.1f}s / nguồn {duration:.1f}s")
                    cmd=[self.tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-y","-ss",str(start),"-i",str(media),"-t",str(end-start),"-map","0:v:0","-map","0:a:0?","-vf","scale=w='min(1920,iw)':h=-2","-c:v","libx264","-preset","veryfast","-threads","4","-crf","20","-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart",str(staged)]
                    self.run_command(cmd,limit=180)
                    result_duration=float(self.run_command([ffprobe,"-v","error","-show_entries","format=duration","-of","csv=p=0",str(staged)],limit=15).strip())
                    if abs(result_duration-(end-start))>0.35:raise RuntimeError(f"Đoạn cắt lệch thời lượng: {result_duration:.2f}s")
            self.check()
            sha=digest(staged)
            with self.lock:
                if sha in hashes or (kind=="image" and any((dh^h).bit_count()<=2 for h in image_hashes)):
                    self.record(a,src,"duplicate","Trùng nội dung file hoặc ảnh rất giống");return False
                os.replace(staged,final)
                hashes.add(sha)
                if kind=="image":image_hashes.append(dh)
                rel=self.relative(final);self.identities[ident]=rel
                self.record(a,src,"review" if review else "ok","Tư liệu tìm thử chưa duyệt; không nằm trong kho dựng" if review else "Tải đoạn trực tiếp (kiểm tra nội dung đoạn cắt trước khi dùng)" if section_download else "",rel)
            self.log("  OK: "+rel)
            self.update(n,"Đã lưu",rel)
            return True
    def write_reports(self):
        self.output.mkdir(parents=True,exist_ok=True)
        report=self.output/"AUTO_MEDIA_REPORT.json"
        status_counts={}
        for row in self.rows: status_counts[row["status"]]=status_counts.get(row["status"],0)+1
        report.write_text(json.dumps({"version":VERSION,"summary":status_counts,"items":self.rows},ensure_ascii=False,indent=2),encoding="utf-8")
        with (self.output/"AUTO_MEDIA_REPORT.csv").open("w",encoding="utf-8-sig",newline="") as f:
            fields=["part","type","status","title","source","start","end","file","license","license_url","attribution","detail"]
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(self.rows)
        return status_counts
    def run_group(self,n,a,src,media_pool):
        self.check()
        wanted=src.get("count",1) if src["kind"] in SEARCH_KINDS else 1
        done=0
        try:
            if src["kind"] in SEARCH_KINDS:
                if not self.allow_search:
                    self.record(a,src,"missing","Chế độ chính xác: cần link/file cụ thể; không tự chọn đại theo từ khóa")
                    self.update(n,"Thiếu",f"0/{wanted} • cần nguồn đã chọn")
                    return
                # Search candidates stay outside the production pools until manually approved.
                providers=([("Openverse",lambda:self.openverse(src))] if a["type"]=="image" else [])+[("Internet Archive",lambda:self.archive(src,a["type"])),("Wikimedia",lambda:self.commons(src,a["type"]))]
                # Rotate among catalogs instead of filling a whole Number from the first one.
                # Count=1 falls back in order, while larger groups sample different publishers.
                from collections import deque
                active=deque((pname,iter(getter())) for pname,getter in providers)
                seen=set()
                while active and done<wanted:
                    self.check()
                    batch=[]
                    attempts=len(active)
                    while active and attempts and len(batch)<min(self.workers,wanted-done):
                        attempts-=1
                        pname,candidates=active.popleft()
                        self.update(n,"Tìm kiếm",f"{pname} • {done}/{wanted}")
                        try:
                            c=next(candidates,None)
                            while c is not None and c.get("url") in seen:c=next(candidates,None)
                            if c is None:continue
                            seen.add(c.get("url"));active.append((pname,candidates))
                            batch.append(c)
                        except Cancelled:raise
                        except RateLimited as e:
                            self.log(f"[{n}] {e}");self.record(a,src,"rate_limited",str(e))
                        except Exception as e:
                            self.log(f"[{n}] {pname}: {e}")
                            self.record(a,src,"provider_error",f"{pname}: {e}")
                    futures={media_pool.submit(self.process,a,c,n):c for c in batch}
                    for fut in as_completed(futures):
                        c=futures[fut]
                        try:
                            if fut.result():done+=1
                        except Cancelled:raise
                        except RateLimited as e:
                            self.record(a,c,"rate_limited",str(e));self.log(f"[{n}] {e}")
                        except Exception as e:
                            self.record(a,c,"failed",str(e));self.log(f"[{n}] Lỗi nguồn: {e}")
                        self.update(n,"Đang xử lý",f"Đã có {done}/{wanted}")
                if done<wanted:
                    self.record(a,src,"missing",f"Cần {wanted}, có {done}; bổ sung nguồn thủ công")
                    self.update(n,"Thiếu",f"{done}/{wanted} file")
                else:self.update(n,"Chờ duyệt",f"{done}/{wanted} file gợi ý")
            else:
                try:result=media_pool.submit(self.process,a,src,n).result()
                except Cancelled:raise
                except Exception as e:
                    if not (self.allow_search and src.get("fallback_query") and a["type"]=="image" and src["kind"]=="direct"):raise
                    status="rate_limited" if isinstance(e,RateLimited) else "failed"
                    self.record(a,src,status,str(e))
                    self.log(f"[{n}] Nguồn gốc: {e}. Tìm ứng viên độc lập, cần duyệt.")
                    return self.run_group(n,a,{"kind":"media_search","query":src["fallback_query"],"count":1},media_pool)
                self.update(n,"Có sẵn" if result=="existing" else "Hoàn tất" if result else "Trùng",f"{int(bool(result))}/1 file")
        except Cancelled:
            self.record(a,src,"cancelled","Đã dừng");self.update(n,"Đã dừng","")
        except RateLimited as e:
            self.record(a,src,"rate_limited",str(e));self.update(n,"Giới hạn tải",str(e));self.log(f"[{n}] {e}")
        except Exception as e:
            self.record(a,src,"failed",str(e));self.update(n,"Lỗi",str(e));self.log(f"[{n}] Lỗi: {e}")
    def run(self):
        plan=load_plan(self.plan_path)
        if self.require_project_match:check_project(plan,self.output)
        self.cache.mkdir(parents=True,exist_ok=True)
        assets=plan["assets"];self.group_total=len(assets)
        tasks=[];seen=set()
        for n,a in enumerate(assets,1):
            src=dict(a["source"])
            if self.valid_parts is not None and a["type"] != "interview" and int(a["part"]) not in self.valid_parts:
                self.record(a,src,"missing","Số phần không khớp với Voice/TXT hiện tại")
                self.update(n,"Thiếu","Part không tồn tại trong Voice/TXT")
                continue
            for internal in ("commons","search_video","alternative","limit"):src.pop(internal,None)
            if a["type"] in ("video","interview") and src["kind"] in ("youtube","direct") and ("start" not in a or "end" not in a):
                self.record(a,src,"missing","Video trực tuyến cần start/end đã xác minh")
                self.update(n,"Thiếu","Chưa có timecode")
                continue
            if src["kind"] not in SEARCH_KINDS:
                ident=self.identity(a,src)
                if ident in seen:
                    self.record(a,src,"duplicate","Mục trước trong Media Plan đã có cùng nguồn và timecode")
                    self.update(n,"Trùng","Bỏ qua mục lặp");continue
                seen.add(ident)
            tasks.append((n,a,src))
        self.log(f"AUTO MEDIA FAST • {self.workers} luồng xử lý, tối đa 2 video encode cùng lúc")
        started=time.monotonic()
        with ThreadPoolExecutor(max_workers=self.workers) as media_pool, ThreadPoolExecutor(max_workers=self.workers) as group_pool:
            futures={group_pool.submit(self.run_group,n,a,src,media_pool):(n,a,src) for n,a,src in tasks}
            for f in as_completed(futures):
                n,a,src=futures[f]
                try:f.result()
                except Cancelled:
                    self.record(a,src,"cancelled","Đã dừng trước khi xử lý");self.update(n,"Đã dừng","")
                except Exception as e:self.record(a,src,"failed",str(e));self.update(n,"Lỗi",str(e))
        counts=self.write_reports()
        self.log(f"Thời gian chạy: {time.monotonic()-started:.1f}s")
        self.log("Kết quả: "+json.dumps(counts,ensure_ascii=False))
        self.log("Báo cáo: "+str(self.output/"AUTO_MEDIA_REPORT.csv"))
        return counts

