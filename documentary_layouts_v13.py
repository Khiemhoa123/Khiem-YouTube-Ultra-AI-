"""Project-wide documentary layout scheduling and additional picture designs.
All layouts use the real source image, with no fabricated text or faces.
"""
from __future__ import annotations
from collections import Counter, deque
import copy
import hashlib
from PIL import Image, ImageDraw, ImageOps, ImageFilter

# Semantic names, not color variants masquerading as different templates.
GENERAL = ("full", "archive", "film", "album", "paper", "polaroid",
           "cinema", "gallery", "editorial", "offset", "spotlight", "soft_panel",
           "duotone", "wide_matte")
THEMED = {"Sports":"sport", "Rock":"vinyl", "Soul":"vinyl",
          "Country":"wood", "Hollywood":"cinema_screen", "Fashion":"fashion",
          "Classic":"museum"}
INFO = ("rank","event","stat","profile")
FAMILIES = {
    "full":"natural","wide_matte":"natural","soft_panel":"natural",
    "archive":"matte","gallery":"matte","museum":"matte",
    "album":"paper","paper":"paper","polaroid":"paper","wood":"paper",
    "film":"film","cinema":"film","cinema_screen":"film",
    "editorial":"editorial","offset":"editorial","fashion":"editorial",
    "spotlight":"light","duotone":"light","sport":"theme","vinyl":"theme",
}
PHOTO_LAYOUTS = tuple(dict.fromkeys((*GENERAL,*THEMED.values())))
ALL_LAYOUTS = (*PHOTO_LAYOUTS,*INFO)

def _ratio(path):
    try:
        with Image.open(path) as im:
            w,h=im.size
            if im.getexif().get(274,1) in (5,6,7,8): w,h=h,w
        return w/max(1,h)
    except (OSError,ValueError,TypeError):
        return 1.3

def _stable(j,layout,clip):
    raw=f"{j}|{clip.get('source','')}|{layout}".encode("utf-8")
    return int.from_bytes(hashlib.blake2b(raw,digest_size=2).digest(),"big")/65535

def assign_layouts(config, parts, log=lambda _:None):
    """Assign varied picture layouts after source selection/cache, so the same
    real assets, clip lengths, interview and audio remain intact.
    A project-level cooldown survives number/section boundaries and B-roll.
    """
    result=copy.deepcopy(parts)
    style=config.get("documentary_style","Classic")
    mode=config.get("documentary_variety","Cân bằng")
    theme=THEMED.get(style,"museum")
    pool=list(dict.fromkeys((*GENERAL,theme)))
    recent=deque(maxlen=5)
    counts=Counter()
    families=Counter()
    titles=set()
    photo_count=0
    for part in result:
        for clip in part["clips"]:
            if clip.get("type")!="image" or clip.get("guard_prepared"):
                continue
            if clip.get("documentary_layout") not in ALL_LAYOUTS:
                # Legacy or externally supplied picture: still safe to assign.
                clip["documentary_layout"]="archive"
            title=str(clip.get("documentary_title") or "").strip()
            original_layout=clip["documentary_layout"]
            if title and original_layout in INFO and title.casefold() not in titles and original_layout not in recent:
                chosen=original_layout
                titles.add(title.casefold())
                effect="Tĩnh"
            else:
                title=""
                photo_count+=1
                ratio=_ratio(clip.get("source"))
                intent=clip.get("documentary_intent","reflection")
                previous=recent[-1] if recent else ""
                # Filmstrip is a special accent, not the backbone of a film.
                # At most one filmstrip in any six *photo* clips.
                allowed=[x for x in pool if x!=previous and (x!="film" or "film" not in recent)]
                if not allowed: allowed=[x for x in pool if x!=previous] or pool
                target_full=.35 if mode=="Tự nhiên / ít khung" else .20 if mode=="Đa dạng tối đa" else .27
                def score(x):
                    family=FAMILIES[x]
                    value=0.30*_stable(photo_count,x,clip)
                    # Favor new compositions. Don't just alternate two templates.
                    value-=counts[x]*.56
                    value-=families[family]*.045
                    if x in recent:
                        value-=3.5
                    if previous and FAMILIES.get(previous)==family and x!="full":
                        value-=.95
                    if x=="full":
                        value+=2.3 if ratio>=1.55 else 1.1
                        # Soft quota, not a rigid sequence; never adjacent.
                        value+=min(6,max(-2,(target_full*photo_count-counts[x])*.9))
                        value+=counts[x]*.48
                        if x in list(recent)[-2:]: value-=5
                    if intent=="memory" and family=="paper": value+=1.25
                    if intent=="action" and family in ("natural","theme","film"): value+=.85
                    if ratio<.95 and x in ("editorial","offset","soft_panel","fashion"): value+=1.5
                    if ratio>=1.55 and x in ("wide_matte","cinema","cinema_screen","sport"): value+=.55
                    if x==theme: value+=.75
                    if x=="film": value-=.8
                    if mode=="Tự nhiên / ít khung" and family in ("film","paper"): value-=1.15
                    if mode=="Đa dạng tối đa" and x not in counts: value+=.8
                    return value
                chosen=max(allowed,key=score)
                seconds=float(clip.get("duration",0))
                # Native CapCut and MP4 both support these three effects.
                # Retreat on some scenes, approach on others, and allow a rest.
                if seconds<2.2 or chosen=="full" or (chosen in ("gallery","editorial","sport") and photo_count%4==0):
                    effect="Tĩnh"
                else:
                    effect="Zoom out" if (chosen in ("album","paper","offset","polaroid","wood")
                                 or _stable(photo_count,"motion",clip)<.38) else "Zoom in"
            clip["documentary_layout"]=chosen
            clip["documentary_title"]=title
            clip["effect"]=effect
            counts[chosen]+=1
            families[FAMILIES.get(chosen,"info")]+=1
            recent.append(chosen)
    if counts:
        summary=", ".join(f"{name}: {count}" for name,count in counts.most_common())
        log(f"VISUAL VARIETY: {len(counts)} kiểu bố cục trên {sum(counts.values())} ảnh; {summary}")
    return result

def _bg(im, size, color, strength=.81):
    w,h=size
    blurred=ImageOps.fit(im,(w,h),Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(max(5,h//25)))
    return Image.blend(blurred,Image.new("RGB",size,color),strength)

def _gradient(size,a,b):
    # Build a small gradient then resize; not a costly Python loop at 4K.
    from PIL import ImageColor
    a,b=ImageColor.getrgb(a),ImageColor.getrgb(b)
    gradient=Image.new("RGB",(2,128))
    draw=ImageDraw.Draw(gradient)
    for y in range(128):
        t=y/127
        draw.line((0,y,1,y),fill=tuple(round(x*(1-t)+z*t) for x,z in zip(a,b)))
    return gradient.resize(size,Image.Resampling.BILINEAR)

def expanded(im, layout, title, colors, size, matte, font):
    """Return a composition for added photo types and distinct title cards.
    None delegates the three established layouts to the original compositor.
    Keep large fit regions and never crop the sharp foreground.
    """
    w,h=map(int,size); bg,accent,ink=colors
    u=max(1,round(h/1080*12))
    canvas=_bg(im,(w,h),bg)
    d=ImageDraw.Draw(canvas)
    ratio=im.width/max(im.height,1)
    def place(x,y,ww,hh,b=0,col=ink):
        matte(canvas,im,(w*x,h*y,w*ww,h*hh),max(0,int(b)),col)
    def panel(x,y,ww,hh,col):
        d.rectangle((round(x*w),round(y*h),round((x+ww)*w),round((y+hh)*h)),fill=col)
    def title_in(bounds, text, initial=.09):
        x,y,ww,hh=[round(a*b) for a,b in zip(bounds,(w,h,w,h))]
        fs=max(12,round(h*initial))
        while fs>=10:
            f=font(fs,True); lines=[]; line=""
            for word in text.split():
                candidate=(line+" "+word).strip()
                if line and d.textbbox((0,0),candidate,font=f)[2]>ww:
                    lines.append(line); line=word
                else: line=candidate
            if line: lines.append(line)
            wrapped="\n".join(lines)
            box=d.multiline_textbbox((0,0),wrapped,font=f,spacing=u)
            tw,th=box[2]-box[0],box[3]-box[1]
            if tw<=ww and th<=hh:
                d.multiline_text((x+(ww-tw)//2-box[0],y+(hh-th)//2-box[1]),
                                 wrapped,font=f,fill=ink,spacing=u,align="center")
                return
            fs-=2
    if layout in ("archive","album","film"):
        return None
    if layout in INFO and title:
        if layout=="event":
            # Date in a reserved lower panel, not laid over a face.
            place(.035,.025,.93,.755,max(1,u//2),accent)
            panel(.025,.80,.95,.17,bg); panel(.06,.80,.20,.007,accent)
            title_in((.09,.81,.82,.15),title,.10)
        elif layout=="stat":
            # Image left; data on an opposite high-contrast panel.
            panel(.57,.04,.4,.92,bg); panel(.59,.12,.31,.009,accent)
            place(.025,.035,.535,.93,max(1,u//2),accent)
            title_in((.59,.20,.35,.60),title,.10)
        elif layout=="profile":
            panel(.025,.04,.38,.92,bg); panel(.06,.23,.28,.009,accent)
            place(.422,.035,.55,.93,max(1,u//2),ink)
            title_in((.055,.26,.32,.49),title,.08)
        else: # rank
            panel(.025,.04,.35,.92,bg)
            panel(.045,.09,.012,.81,accent)
            place(.395,.035,.58,.93,max(1,u//2),accent)
            title_in((.08,.15,.27,.70),title,.11)
        return canvas
    if layout=="full":
        # The common, restful scene: no border. A 16:9 image is exactly full
        # screen; other aspect ratios use fit + soft matching background.
        place(0,0,1,1)
    elif layout=="wide_matte":
        panel(0,.015,1,.97,bg)
        place(.015,.025,.97,.95)
    elif layout=="soft_panel":
        # Portraits get a gentle off-centre positioning, landscapes remain big.
        panel(.02,.04,.28,.92,bg)
        place(.20 if ratio<1.05 else .025,.035,.77 if ratio<1.05 else .95,.93)
    elif layout=="paper":
        canvas=_gradient((w,h),"#ad9b81","#554b3d"); d=ImageDraw.Draw(canvas)
        place(.035,.045,.93,.91,u,"#e5d8bc")
    elif layout=="polaroid":
        # A printed card follows the photo dimensions, with a deeper footer.
        fitted=ImageOps.contain(im,(int(w*.90),int(h*.85)),Image.Resampling.LANCZOS)
        x=(w-fitted.width)//2;y=(h-fitted.height)//2-int(h*.012)
        pad=max(2,u)
        d.rectangle((x-pad+u,y-pad+u,x+fitted.width+2*u,y+fitted.height+4*u),fill="#161616")
        d.rectangle((x-pad,y-pad,x+fitted.width+pad,y+fitted.height+3*u),fill="#e9e2d1")
        canvas.paste(fitted,(x,y))
    elif layout in ("cinema","cinema_screen"):
        canvas=Image.new("RGB",(w,h),"#101114");d=ImageDraw.Draw(canvas)
        place(.02,.055,.96,.89)
        if layout=="cinema_screen":
            panel(.025,.94,.18,.007,accent);panel(.795,.049,.18,.007,accent)
    elif layout=="gallery":
        canvas=_gradient((w,h),bg, "#171818");d=ImageDraw.Draw(canvas)
        place(.025,.035,.95,.93,max(1,u//2),ink)
        panel(.025,.97,.16,.006,accent)
    elif layout in ("editorial","offset","fashion"):
        # One substantial image in an off-centre editorial composition.
        # Never reserve a large blank side panel for a landscape photo.
        right=layout!="offset"
        width=.83 if ratio<1.05 else .94
        x=(.965-width) if right else .035
        if layout=="fashion":
            canvas=_gradient((w,h),"#e3d7c4",bg);d=ImageDraw.Draw(canvas)
        if right:
            panel(.035,.045,.11,.91,accent)
        else:
            panel(.855,.045,.11,.91,accent)
        place(x,.035,width,.93,max(1,u//2),ink)
    elif layout=="spotlight":
        # Light falloff from background, not an artificial spotlight on a face.
        mask=Image.new("L",(160,90)); md=ImageDraw.Draw(mask)
        for n in range(38,-1,-1):
            a=n/38
            md.ellipse((80-85*a,45-48*a,80+85*a,45+48*a),fill=round(100+145*(1-a)))
        base=_bg(im,(w,h),bg,.65)
        canvas=Image.composite(base,Image.new("RGB",(w,h),"#131416"),mask.resize((w,h),Image.Resampling.BILINEAR))
        d=ImageDraw.Draw(canvas);place(.025,.03,.95,.94)
    elif layout=="duotone":
        # Tint the background only; the photograph remains genuine color.
        blurred=ImageOps.fit(im,(w,h)).convert("L").filter(ImageFilter.GaussianBlur(max(5,h//22)))
        colored=ImageOps.colorize(blurred,black=bg,white=accent)
        canvas=Image.blend(colored,Image.new("RGB",(w,h),bg),.55)
        d=ImageDraw.Draw(canvas);place(.025,.035,.95,.93)
    elif layout=="sport":
        d.polygon([(0,0),(int(w*.23),0),(int(w*.11),h),(0,h)],fill=accent)
        d.polygon([(w,0),(w, h),(int(w*.80),h)],fill=bg)
        place(.035,.035,.93,.93,max(1,u//2),ink)
    elif layout=="vinyl":
        # Decorative record rings in the background, at the edge only.
        r=int(h*.65);cx=int(w*.08);cy=h//2
        for j in range(8):
            rr=max(1,r-j*int(h*.057))
            d.ellipse((cx-rr,cy-rr,cx+rr,cy+rr),outline=accent,width=max(1,u//3))
        place(.045,.035,.91,.93,max(1,u//2),ink)
    elif layout=="wood":
        canvas=_gradient((w,h),"#755943","#34271e");d=ImageDraw.Draw(canvas)
        for i in range(9):
            yy=round(h*i/9);d.line((0,yy,w,yy), fill="#59432e",width=max(1,u//3))
        place(.035,.04,.93,.92,u,"#e2d1bb")
    elif layout=="museum":
        canvas=Image.new("RGB",(w,h),"#45413a");d=ImageDraw.Draw(canvas)
        place(.025,.035,.95,.93,max(1,u//2),"#e8dfce")
        panel(.03,.97,.09,.006,accent)
    else:
        return None
    return canvas
