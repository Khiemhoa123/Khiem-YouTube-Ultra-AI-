"""Tab AUTO MEDIA tích hợp trong Khiêm YouTube V12."""
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
import tkinter as tk
import json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time, webbrowser
from urllib.parse import urlencode,quote

STANDARD={"image":"03 - Hinh Anh","video":"04 - Video","interview":"05 - Interview"}
PIN_FILE="_media_plan_intro.json"
TERMINAL={"Hoàn tất","Thiếu","Lỗi","Trùng","Đã dừng","Chờ duyệt","Giới hạn tải","Có sẵn"}

def project_layout(config):
    """Use the actual V12 folders, matching app.plan shared/structured logic."""
    raw=str(config.get("project_folder","")).strip()
    if not raw:raise ValueError("Chọn Thư mục chung ở Tab 01 hoặc chọn dự án từ Tab 04 trước.")
    base=Path(raw).expanduser().resolve()
    if not base.is_dir():raise ValueError("Thư mục dự án không tồn tại.")
    structured=(base/"01 - Voice").is_dir() and (base/"02 - Kich Ban TXT").is_dir()
    if structured:
        folders={k:base/v for k,v in STANDARD.items()}
        voice=base/"01 - Voice";txt=base/"02 - Kich Ban TXT"
    else:
        folders={"image":base/("03 - Hinh Anh" if (base/"03 - Hinh Anh").is_dir() else "ảnh"),
                 "video":base/("04 - Video" if (base/"04 - Video").is_dir() else "video"),
                 "interview":base/"05 - Interview"}
        configured=str(config.get("interview_folder","")).strip()
        if configured:
            candidate=Path(configured).resolve()
            if candidate.is_relative_to(base) and candidate!=base:folders["interview"]=candidate
        voice=base;txt=base
    for folder in folders.values():
        if not folder.resolve().is_relative_to(base):raise ValueError("Thư mục tư liệu phải nằm bên trong dự án.")
    def ids(folder,exts):
        paths=folder.rglob("*") if structured else folder.iterdir()
        out=set()
        for path in paths:
            m=re.match(r"^(\d+)",path.stem)
            if path.is_file() and path.suffix.lower() in exts and m:out.add(int(m[1]))
        return out
    vi=ids(voice,{".mp3",".wav",".m4a",".flac"})
    ti=ids(txt,{".txt"})
    parts=vi&ti if vi and ti else vi or ti
    if vi and ti and not parts:raise ValueError("Voice và TXT không có Number nào khớp.")
    return base,folders,parts or None

def target_folder(root,part):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    matches=[]
    for p in root.iterdir():
        m=re.match(r"^(\d+)",p.name)
        if p.is_dir() and m and int(m[1])==int(part):matches.append(p)
    if len(matches)>1:raise ValueError(f"Nhiều thư mục trùng Number {part}: {root}")
    final=matches[0] if matches else root/str(part)
    final.mkdir(exist_ok=True)
    if final.resolve().parent!=root.resolve():raise ValueError("Thư mục Number không hợp lệ")
    return final

def image_search_links(query):
    query=" ".join(str(query).split())[:240]
    if not query:raise ValueError("Nhập từ khóa ảnh.")
    return {
        "Google Ảnh":"https://www.google.com/search?"+urlencode({"tbm":"isch","q":query}),
        "Getty Images":"https://www.gettyimages.com/photos/"+quote(query.replace(" ","-"),safe="")+"?"+urlencode({"phrase":query}),
        "Bing Ảnh":"https://www.bing.com/images/search?"+urlencode({"q":query}),
        "Openverse":"https://openverse.org/search/image?"+urlencode({"q":query}),
        "Internet Archive":"https://archive.org/search?"+urlencode({"query":query}),
    }

def import_selected_images(base,folders,parts,part,files,source_page,license_note):
    """User-selected, permitted files only; preserve originals and write source journal."""
    from PIL import Image,ImageOps
    from media_plan_core_v12 import digest,safe,is_https
    base=Path(base).resolve()
    if not re.fullmatch(r"0|[1-9]\d{0,2}",str(part)):raise ValueError("Number không hợp lệ.")
    if parts is not None and int(part) not in parts:raise ValueError("Number không có trong Voice/TXT.")
    if not is_https(source_page) or not str(license_note).strip():raise ValueError("Cần link trang cung cấp ảnh và ghi chú quyền sử dụng.")
    if not Path(folders["image"]).resolve().is_relative_to(base):raise ValueError("Thư mục ảnh nằm ngoài dự án.")
    staging=base/"_AUTO_MEDIA_REVIEW"/"image"/str(part)
    if not staging.resolve().is_relative_to(base):raise ValueError("Thư mục chờ duyệt không hợp lệ")
    staging.mkdir(parents=True,exist_ok=True)
    results=[]
    for filename in files:
        try:
            source=Path(filename).resolve()
            if not source.is_file() or source.stat().st_size>30*1024*1024:raise ValueError("Ảnh không tồn tại hoặc quá 30 MB.")
            with tempfile.TemporaryDirectory(dir=staging) as td:
                tmp=Path(td)/"image.jpg"
                with Image.open(source) as im:
                    im=ImageOps.exif_transpose(im)
                    if min(im.size)<320:raise ValueError("Ảnh nhỏ hơn 320 px cạnh ngắn.")
                    im.thumbnail((2560,2560),Image.Resampling.LANCZOS)
                    im.convert("RGB").save(tmp,quality=92)
                out=staging/("manual_"+safe(source.stem)+"_"+digest(tmp)[:12]+".jpg")
                if not out.exists():os.replace(tmp,out)
            # Keep metadata before explicit promotion, even if a later step fails.
            with (base/"AUTO_MEDIA_MANUAL_SOURCES.jsonl").open("a",encoding="utf-8") as journal:
                journal.write(json.dumps({"part":str(part),"file":str(out.relative_to(base)),"source_page":source_page,"license_note":license_note,"imported_at":time.strftime("%Y-%m-%d %H:%M:%S")},ensure_ascii=False)+"\n")
            dest,added=approve_file(base,folders,out,parts)
            results.append((str(dest),added,""))
        except Exception as e:results.append((str(filename),False,str(e)))
    return results

def approve_file(base,folders,file,parts=None):
    """Only explicitly chosen staged media enters production. Leave originals and report intact."""
    review=(base/"_AUTO_MEDIA_REVIEW").resolve()
    file=Path(file).resolve()
    if not review.is_relative_to(base.resolve()) or not file.is_file() or not file.is_relative_to(review):raise ValueError("Chỉ duyệt file bên trong _AUTO_MEDIA_REVIEW")
    rel=file.relative_to(review);kind=rel.parts[0]
    if len(rel.parts)!=3 or kind not in folders:raise ValueError("Tệp duyệt không đúng cấu trúc")
    part=rel.parts[1]
    if not part.isdigit():raise ValueError("Sai Number")
    if parts is not None and kind!="interview" and int(part) not in parts:raise ValueError("Number không có trong Voice/TXT")
    if file.suffix.lower() != (".jpg" if kind=="image" else ".mp4"):raise ValueError("Định dạng không hợp lệ")
    dest=target_folder(folders[kind],int(part))/file.name
    if dest.exists():
        from media_plan_core_v12 import digest
        if digest(dest)==digest(file):return dest,False
        raise FileExistsError(f"Không ghi đè tệp đã có: {dest.name}")
    from media_plan_core_v12 import digest
    sha=digest(file);size=file.stat().st_size
    for other in Path(folders[kind]).rglob("*"):
        if other.is_file() and other.suffix.lower()==file.suffix.lower() and other.stat().st_size==size:
            if digest(other)==sha:return other,False
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        tmp=Path(td)/dest.name;shutil.copy2(file,tmp);os.replace(tmp,dest)
    journal=base/"AUTO_MEDIA_APPROVED.jsonl"
    with journal.open("a",encoding="utf-8") as f:
        f.write(json.dumps({"from":str(rel),"to":str(dest.relative_to(base)),"approved_at":time.strftime("%Y-%m-%d %H:%M:%S")},ensure_ascii=False)+"\n")
    return dest,True

def pin_intro(base,folders,rows,max_seconds=30):
    """Pin exactly one explicit part 0 clip after user opt-in; never silently choose."""
    from media_plan_core_v12 import digest, seconds
    ir=Path(folders["interview"]).resolve()
    matches=[r for r in rows if r.get("type")=="interview" and str(r.get("part"))=="0" and r.get("status") in ("ok","existing") and r.get("start")!="" and r.get("end")!="" and r.get("file")]
    if len(matches)!=1:raise ValueError("Để ghim intro cần đúng một interview part 0 có start/end và xuất thành công.")
    row=matches[0];media=(base/row["file"]).resolve()
    if not media.is_file() or not media.is_relative_to(ir):raise ValueError("Intro không nằm trong thư mục Interview.")
    duration=seconds(row["end"])-seconds(row["start"])
    if not 1<=duration<=min(30,float(max_seconds)):raise ValueError("Intro vượt giới hạn thời lượng ở Tab 02 (tối đa 30 giây).")
    from smart_interview_intro import _probe
    info=_probe(media)
    if not {"audio","video"}.issubset({s.get("codec_type") for s in info.get("streams",[])}):raise ValueError("Intro cần cả audio và video")
    actual=float(info["format"]["duration"])
    if abs(actual-duration)>.35:raise ValueError("Thời lượng intro không khớp timecode.")
    doc={"relative_file":str(media.relative_to(ir)),"sha256":digest(media),"duration":duration,"source":row.get("source","")}
    tmp=ir/(PIN_FILE+".tmp");tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8");os.replace(tmp,ir/PIN_FILE)
    return media

class MediaPlanTab:
    def __init__(self,app):
        self.app=app;self.root=app.root;self.queue=queue.Queue();self.cancel=threading.Event()
        self.running=False;self.total=0;self.done=set();self.started=0.;self.saved_buttons=[];self.filled_plan_key=None
        frame=ttk.Frame(app.tabs,padding=10);self.frame=frame
        app.tabs.add(frame,text="06  AUTO MEDIA")
        self.plan=tk.StringVar(master=frame,value="")
        self.search=tk.BooleanVar(master=frame,value=False)
        self.consent=tk.BooleanVar(master=frame,value=False)
        self.pin=tk.BooleanVar(master=frame,value=False)
        self.fast_youtube=tk.BooleanVar(master=frame,value=False)
        self.workers=tk.StringVar(master=frame,value="2")
        self.status=tk.StringVar(master=frame,value="Chọn dự án ở Tab 01/04, sau đó chọn Media Plan video. Mặc định 2 luồng, không tìm ảnh tự động.")
        self.project=tk.StringVar(master=frame,value="")
        app.heading(frame,"AUTO MEDIA • TƯ LIỆU THEO KỊCH BẢN")
        ttk.Label(frame,textvariable=self.project,wraplength=930).pack(anchor="w",pady=(0,5))
        row=ttk.Frame(frame);row.pack(fill="x",pady=(0,5))
        ttk.Label(row,text="Media Plan JSON").pack(side="left",padx=(0,8))
        ttk.Entry(row,textvariable=self.plan).pack(side="left",fill="x",expand=True,padx=(0,6))
        ttk.Button(row,text="Chọn file",command=self.browse).pack(side="right")
        options=ttk.Frame(frame);options.pack(fill="x",pady=(0,3))
        ttk.Checkbutton(options,text="Tìm nhiều nguồn (Openverse, Archive, Wiki) • chờ duyệt",variable=self.search).pack(side="left")
        ttk.Combobox(options,textvariable=self.workers,values=("1","2","4","6"),state="readonly",width=4).pack(side="right")
        ttk.Label(options,text="Luồng:").pack(side="right",padx=5)
        options2=ttk.Frame(frame);options2.pack(fill="x",pady=(0,5))
        ttk.Checkbutton(options2,text="Có quyền tải, sử dụng nguồn trực tuyến đã chọn",variable=self.consent).pack(side="left")
        ttk.Checkbutton(options2,text="Ghim đúng intro part 0",variable=self.pin).pack(side="right")
        ttk.Checkbutton(options2,text="YouTube: tải riêng đoạn (thử nghiệm)",variable=self.fast_youtube).pack(side="left",padx=16)
        controls=ttk.Frame(frame);controls.pack(fill="x",pady=(0,5))
        self.start_btn=app.studio_button(controls,"BẮT ĐẦU AUTO MEDIA",self.start,primary=True);self.start_btn.pack(side="left")
        self.stop_btn=app.studio_button(controls,"DỪNG",self.stop);self.stop_btn.pack(side="left",padx=5);self.stop_btn.configure(state="disabled")
        self.check_btn=ttk.Button(controls,text="Kiểm tra JSON",command=self.preview);self.check_btn.pack(side="left")
        self.approve_btn=ttk.Button(controls,text="Duyệt file tìm thử",command=self.approve);self.approve_btn.pack(side="left",padx=5)
        self.open_btn=ttk.Button(controls,text="Mở dự án",command=self.open_project);self.open_btn.pack(side="left")
        self.sources_btn=ttk.Button(controls,text="Tìm ảnh nhiều nguồn",command=self.source_dialog);self.sources_btn.pack(side="left",padx=5)
        self.unpin_btn=ttk.Button(controls,text="Bỏ ghim intro",command=self.unpin);self.unpin_btn.pack(side="right")
        self.progress=ttk.Progressbar(frame,mode="determinate",maximum=1);self.progress.pack(fill="x")
        ttk.Label(frame,textvariable=self.status).pack(anchor="w",pady=(4,5))
        table=ttk.Frame(frame);table.pack(fill="both",expand=True)
        cols=("index","part","type","quantity","dest","stage","detail")
        style=ttk.Style(frame)
        style.configure("MediaPlan.Treeview",background="#0B2032",fieldbackground="#0B2032",foreground="#E4F2FC",rowheight=29)
        style.configure("MediaPlan.Treeview.Heading",background="#17374C",foreground="#E4F2FC")
        style.map("MediaPlan.Treeview",background=[("selected","#235470")],foreground=[("selected","#FFFFFF")])
        self.tree=ttk.Treeview(table,columns=cols,show="headings",height=8,style="MediaPlan.Treeview")
        for k,title,w in zip(cols,("STT","Number","Loại","SL","Thư mục","Trạng thái","Chi tiết"),(46,84,75,40,155,140,260)):
            self.tree.heading(k,text=title);self.tree.column(k,minwidth=34,width=w,stretch=k=="detail")
        scroll=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");self.tree.pack(side="left",fill="both",expand=True)
        self.tree.tag_configure("done",foreground="#71dbb0");self.tree.tag_configure("warn",foreground="#f4ca79");self.tree.tag_configure("error",foreground="#ff9a94")
        ttk.Label(frame,text="Nhật ký AUTO MEDIA").pack(anchor="w",pady=(4,2))
        self.logbox=tk.Text(frame,height=5,bg="#0B2032",fg="#E4F2FC",wrap="word",font=("Consolas",10),state="disabled")
        self.logbox.pack(fill="x")
        app.vars["project_folder"].trace_add("write",lambda *_:self.sync_project())
        self.sync_project();self.root.after(100,self.poll)
    def sync_project(self):
        if not self.running:
            value=self.app.vars["project_folder"].get().strip()
            self.project.set("Dự án đang chọn: "+(value or "chưa chọn"))
            if value and not self.plan.get():
                possible=Path(value)/"Media_Plan.json"
                if possible.is_file():self.plan.set(str(possible))
    def browse(self):
        v=filedialog.askopenfilename(title="Chọn Media Plan",filetypes=[("Media Plan JSON","*.json"),("Tất cả","*.*")])
        if v:self.plan.set(v);self.preview()
    def context(self):return project_layout(self.app.get_config())
    def fill(self,plan,folders):
        from media_plan_core_v12 import key
        self.filled_plan_key=key(plan)
        self.tree.delete(*self.tree.get_children());self.done=set();self.total=len(plan["assets"])
        self.progress.configure(maximum=max(1,self.total),value=0)
        for i,a in enumerate(plan["assets"],1):
            query=a["source"]["kind"] in ("commons_search","media_search")
            dest="_AUTO_MEDIA_REVIEW/"+a["type"]+"/"+str(a["part"]) if query else str(folders[a["type"]].name)+"/"+str(a["part"])
            self.tree.insert("","end",iid=str(i),values=(i,a["part"],a["type"],a["source"].get("count",1),dest,"Chờ",a.get("title","")))
    def preview(self):
        if self.running:return
        try:
            from media_plan_core_v12 import load_plan,check_project
            base,folders,_=self.context();plan=load_plan(Path(self.plan.get()))
            check_project(plan,base)
            self.fill(plan,folders);self.status.set(f"Đúng dự án: {base.name} • {self.total} nhóm • chưa tải")
        except Exception as e:
            self.tree.delete(*self.tree.get_children());self.progress.configure(value=0)
            self.status.set("JSON chưa hợp lệ hoặc không khớp dự án");messagebox.showerror("AUTO MEDIA",str(e))
    def append(self,msg):
        self.logbox.configure(state="normal");self.logbox.insert("end",str(msg)+"\n");self.logbox.see("end");self.logbox.configure(state="disabled")
    def start(self):
        if self.running:return
        if self.app.busy or self.app.queue_running:
            messagebox.showwarning("AUTO MEDIA","Dừng/chờ hàng đợi hoặc bộ dựng trước khi thu thập tư liệu.");return
        try:
            from media_plan_core_v12 import Engine,load_plan,check_project
            base,folders,parts=self.context();path=Path(self.plan.get()).resolve();plan=load_plan(path)
            check_project(plan,base)
            self.fill(plan,folders)
            consent=self.consent.get();search=self.search.get();pin=self.pin.get();workers=int(self.workers.get());fast_youtube=self.fast_youtube.get()
            max_intro=float(self.app.vars["interview_max_seconds"].get())
            # In legacy project mode get_config keeps the interview setting from Tab 01.
            self.app.vars["interview_folder"].set(str(folders["interview"]))
        except Exception as e:messagebox.showerror("AUTO MEDIA",str(e));return
        self.running=True;self.app.busy=True;self.app.current_mode="auto_media";self.started=time.monotonic();self.cancel.clear()
        self.project.set("Đang dùng dự án: "+str(base))
        self.saved_buttons=[]
        for button in list(self.app.buttons)+[self.app.check_stop_button,self.app.check_retry_button]:
            if button is not None:
                self.saved_buttons.append((button,button.cget("state")));button.configure(state="disabled")
        for b in (self.start_btn,self.check_btn,self.approve_btn,self.unpin_btn,self.sources_btn):b.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        def worker():
            try:
                engine=Engine(path,base,allow_external=consent,allow_search=search,folders=folders,valid_parts=parts,workers=workers,cancel=self.cancel,require_project_match=True,fast_youtube=fast_youtube,
                              event=lambda n,s,d:self.queue.put(("step",(n,s,d))),log=lambda x:self.queue.put(("log",x)))
                counts=engine.run()
                if pin and not self.cancel.is_set():
                    try:
                        media=pin_intro(base,folders,engine.rows,max_intro)
                        self.queue.put(("log","Đã ghim intro: "+str(media)+". Bật Interview ở Tab 02 nếu muốn dùng. Cần đủ clip khác cho cutaways."))
                    except Exception as exc:self.queue.put(("log","Không ghim intro: "+str(exc)))
                self.queue.put(("done",counts))
            except Exception as e:self.queue.put(("error",str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def stop(self):
        self.cancel.set();self.status.set("Đang dừng an toàn…")
    def poll(self):
        try:
            while True:
                action,value=self.queue.get_nowait()
                if action=="log":self.append(value)
                elif action=="step":
                    n,s,d=value;iid=str(n)
                    if not self.tree.exists(iid):continue
                    row=list(self.tree.item(iid,"values"));row[5:]=[s,d]
                    tag="done" if s in ("Hoàn tất","Trùng","Có sẵn") else "error" if s in ("Lỗi","Thiếu","Đã dừng") else "warn"
                    self.tree.item(iid,values=row,tags=(tag,))
                    if s in TERMINAL:self.done.add(n);self.progress.configure(value=len(self.done))
                else:
                    self.running=False;self.app.busy=False
                    for button,button_state in self.saved_buttons:button.configure(state=button_state)
                    for b in (self.start_btn,self.check_btn,self.approve_btn,self.unpin_btn,self.sources_btn):b.configure(state="normal")
                    self.stop_btn.configure(state="disabled")
                    elapsed=time.monotonic()-self.started
                    if action=="error":self.status.set("Lỗi: "+str(value));self.append(value)
                    else:
                        errors=sum(value.get(k,0) for k in ("failed","provider_error","rate_limited","missing"))
                        label="Đã dừng" if self.cancel.is_set() else "Kết thúc có mục chưa tải" if errors else "Kết thúc"
                        self.status.set(f"{label} • {elapsed:.1f}s • {value.get('ok',0)} mới • {value.get('existing',0)} có sẵn • {value.get('review',0)+value.get('review_existing',0)} chờ duyệt • {value.get('failed',0)+value.get('provider_error',0)} lỗi • {value.get('rate_limited',0)} giới hạn • {value.get('missing',0)} thiếu")
                        self.append(value)
                    self.sync_project()
        except queue.Empty:pass
        if self.running:self.status.set(f"{'Đang dừng' if self.cancel.is_set() else 'Đang xử lý'} • {len(self.done)}/{self.total} nhóm • {time.monotonic()-self.started:.1f}s")
        self.root.after(100,self.poll)
    def source_dialog(self):
        if self.running or self.app.busy or self.app.queue_running:return
        try:
            from media_plan_core_v12 import load_plan,check_project,key
            base,folders,parts=self.context();plan=load_plan(Path(self.plan.get()))
            check_project(plan,base)
            if self.filled_plan_key!=key(plan):raise ValueError("JSON đã đổi. Bấm Kiểm tra JSON, rồi chọn dòng ảnh.")
            selected=self.tree.selection()
            if len(selected)!=1:raise ValueError("Chọn một dòng ảnh trong bảng Number trước.")
            a=plan["assets"][int(selected[0])-1]
            if a["type"]!="image":raise ValueError("Chọn dòng loại image.")
            part=int(a["part"])
            if parts is not None and part not in parts:raise ValueError("Number không có trong Voice/TXT.")
            src=a["source"]
            query=src.get("query") or src.get("fallback_query") or a.get("title") or base.name
        except Exception as e:messagebox.showerror("Tìm ảnh",str(e));return
        dlg=tk.Toplevel(self.root);dlg.title("TÌM ẢNH NHIỀU NGUỒN");dlg.transient(self.root)
        dlg.resizable(True,False);dlg.grab_set()
        body=ttk.Frame(dlg,padding=14);body.pack(fill="both",expand=True)
        q=tk.StringVar(master=dlg,value=str(query).replace("_"," "))
        page=tk.StringVar(master=dlg,value="")
        rights=tk.StringVar(master=dlg,value="")
        ttk.Label(body,text=f"{base.name} • Number {part}").pack(anchor="w",pady=(0,6))
        ttk.Label(body,text="Từ khóa (có thể chỉnh):").pack(anchor="w")
        ttk.Entry(body,textvariable=q,width=70).pack(fill="x",pady=(2,8))
        btns=ttk.Frame(body);btns.pack(fill="x",pady=4)
        def open_source(name):
            try:
                links=image_search_links(q.get())
                if name=="all":
                    for url in links.values():webbrowser.open_new_tab(url)
                elif not webbrowser.open_new_tab(links[name]):raise RuntimeError("Không mở được trình duyệt.")
            except Exception as exc:messagebox.showerror("Tìm ảnh",str(exc),parent=dlg)
        for name in ("Google Ảnh","Getty Images","Bing Ảnh","Openverse","Internet Archive"):
            ttk.Button(btns,text=name,command=lambda n=name:open_source(n)).pack(side="left",padx=2)
        ttk.Button(body,text="Mở cả 5 nguồn tìm ảnh",command=lambda:open_source("all")).pack(anchor="w",pady=4)
        ttk.Label(body,text="Chọn ảnh đúng người, tải từ trang gốc hoặc tài khoản có quyền. Nhập ảnh đã tải xuống đúng Number.",wraplength=620).pack(anchor="w",pady=6)
        ttk.Label(body,text="Link trang gốc của ảnh:").pack(anchor="w")
        ttk.Entry(body,textvariable=page,width=70).pack(fill="x",pady=(2,6))
        ttk.Label(body,text="Quyền sử dụng / số giấy phép (nếu có):").pack(anchor="w")
        ttk.Entry(body,textvariable=rights,width=70).pack(fill="x",pady=(2,8))
        def import_files():
            try:
                if self.running or self.app.busy or self.app.queue_running:raise ValueError("Đang xử lý dự án.")
                current,_,_=self.context()
                if current!=base:raise ValueError("Dự án đã thay đổi; mở lại cửa sổ tìm ảnh.")
                from media_plan_core_v12 import is_https
                if not is_https(page.get().strip()) or not rights.get().strip():raise ValueError("Điền link trang gốc HTTPS và ghi chú quyền sử dụng.")
                files=filedialog.askopenfilenames(parent=dlg,title="Chọn ảnh đã tải cùng nguồn",initialdir=str(Path.home()/"Downloads"),filetypes=[("Ảnh","*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),("Tất cả","*.*")])
                if not files:return
                if not messagebox.askyesno("Xác nhận",f"Đã xem đúng nội dung và có quyền sử dụng {len(files)} ảnh cho Number {part}? Ảnh Getty xem trước không được sử dụng.",parent=dlg):return
                results=import_selected_images(base,folders,parts,part,files,page.get().strip(),rights.get().strip())
                added=sum(added for _,added,err in results)
                errors=sum(bool(err) for _,_,err in results)
                for dest,_,err in results:self.append(("Lỗi nhập: "+err+" • " if err else "Nhập ảnh: ")+dest)
                messagebox.showinfo("Nhập ảnh",f"{added} ảnh mới • {errors} lỗi • Lưu vào Number {part}.",parent=dlg)
                if added and self.tree.exists(selected[0]):
                    vals=list(self.tree.item(selected[0],"values"));vals[5:]=["Đã nhập tay",f"{added} ảnh mới"];self.tree.item(selected[0],values=vals,tags=("done",))
            except Exception as e:messagebox.showerror("Nhập ảnh",str(e),parent=dlg)
        ttk.Button(body,text=f"NHẬP ẢNH ĐÃ CHỌN VÀO NUMBER {part}",command=import_files).pack(anchor="w",pady=(4,2))
    def open_project(self):
        try:
            base,_,_=self.context()
            if os.name=="nt":os.startfile(str(base))
            else:subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(base)])
        except Exception as e:messagebox.showerror("AUTO MEDIA",str(e))
    def approve(self):
        if self.app.busy or self.app.queue_running:return
        try:
            base,folders,parts=self.context();staging=base/"_AUTO_MEDIA_REVIEW"
            if not staging.is_dir():raise ValueError("Chưa có tư liệu tìm thử.")
            files=filedialog.askopenfilenames(title="Chọn các file đã xem và xác minh được phép sử dụng",initialdir=str(staging),filetypes=[("Tư liệu","*.jpg *.mp4"),("Tất cả","*.*")])
            if not files or not messagebox.askyesno("Duyệt","Xác nhận đã kiểm tra đúng nhân vật, nội dung và quyền sử dụng các file được chọn?"):return
            count=0;errors=[]
            for file in files:
                try:
                    dest,added=approve_file(base,folders,file,parts);count+=int(added);self.append("Duyệt: "+str(dest))
                except Exception as e:errors.append(str(e));self.append("Lỗi duyệt: "+str(e))
            messagebox.showinfo("Duyệt tư liệu",f"Đã thêm {count}/{len(files)} file mới vào kho dựng. {len(errors)} lỗi; xem nhật ký.")
        except Exception as e:messagebox.showerror("AUTO MEDIA",str(e))
    def unpin(self):
        if self.app.busy or self.app.queue_running:return
        try:
            _,folders,_=self.context();path=folders["interview"]/PIN_FILE
            if path.exists() and messagebox.askyesno("Intro","Bỏ ghim để bộ dựng quay về tự chọn interview?"):
                path.unlink();self.append("Đã bỏ ghim intro.")
        except Exception as e:messagebox.showerror("AUTO MEDIA",str(e))
