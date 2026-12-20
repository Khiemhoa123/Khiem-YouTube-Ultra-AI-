"""Documentary mode: voice-led scene boundaries and safe-area photo layouts.
No invented facts, no fixed image/video sequence and no API required.
"""
from __future__ import annotations
import hashlib
import math
import re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

VERSION = "v13.1-visual-variety"
PALETTES = {
    "Sports": ("#101b29", "#e7b658", "#e9eef4"),
    "Hollywood": ("#281923", "#ddbc8c", "#f5e8d4"),
    "Rock": ("#1c2025", "#bba6a1", "#f1e8e1"),
    "Country": ("#372c22", "#d9aa63", "#f0e0cb"),
    "Soul": ("#29212b", "#e0a567", "#f0e4db"),
    "Fashion": ("#24211f", "#d2b58d", "#f4ede3"),
    "Classic": ("#25282c", "#c2b59d", "#eeeee7"),
}
ACTION = re.compile(r"\b(game|games|played|play|match|ball|court|field|scored|shot|goal|race|stage|performed|singing|concert|danced|runway|walked|live performance|演出|spiel|bühne|konzert|auftritt)\b", re.I)
MEMORY = re.compile(r"\b(remember|memory|memories|childhood|grew up|family|back then|years ago|old days|mother|father|erinnerung|kindheit|damals)\b", re.I)
YEAR = re.compile(r"\b(?:18|19|20)\d{2}\b")
SPELLED_YEAR = re.compile(r"\b(?:eighteen|nineteen|twenty)\s+(?:oh\s+)?(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?\b", re.I)
RANK = re.compile(r"\b(?:number|ranked)\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]?)\b", re.I)
STAT = re.compile(r"\b\d+(?:\.\d+)?\s*(?:percent|points|yards|seconds|minutes|wins|awards|goals|rebounds|assists)\b", re.I)
NAME = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}\b")
YEAR_FIRST = {"eighteen":18,"nineteen":19,"twenty":20}
YEAR_TENS = {"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,"seventy":70,"eighty":80,"ninety":90}
UNITS = dict(zip("one two three four five six seven eight nine".split(),range(1,10)))


def enabled(config):
    return config.get("documentary_mode") is True


def _classify(text):
    # Only display values actually written/spoken. No guessed dates or identities.
    rank = RANK.search(text)
    if rank:
        return "rank", rank.group().upper()
    year = YEAR.search(text)
    if year:
        return "event", year.group()
    year = SPELLED_YEAR.search(text)
    if year:
        words = year.group().lower().replace("-", " ").split()
        if len(words) in (2,3) and words[1] in YEAR_TENS:
            return "event", str(YEAR_FIRST[words[0]]*100 + YEAR_TENS[words[1]] + (UNITS.get(words[2],0) if len(words)==3 else 0))
    stat = STAT.search(text)
    if stat:
        return "stat", stat.group().upper()
    if ACTION.search(text):
        return "action", ""
    if MEMORY.search(text):
        return "memory", ""
    return "reflection", ""


def build_beats(script, aligned, target, fps):
    """Partition the voice into exact contiguous frame windows. Prefer word
    punctuation, pauses and clause breaks; estimated TXT fallback is explicit.
    """
    if target <= 0 or fps <= 0:
        raise ValueError("Invalid documentary timeline duration")
    rows = []
    for a,b,w in aligned or []:
        try:
            a,b=float(a),float(b)
            if math.isfinite(a) and math.isfinite(b) and b>=a and a<target/fps:
                rows.append((max(0,a), min(target/fps,b), str(w).strip()))
        except (ValueError,TypeError):
            pass
    rows.sort()
    actual = bool(rows)
    if not rows:
        words = script.split()
        if not words:
            raise ValueError("TXT rỗng")
        # TXT estimate is not claimed as genuine word-level alignment.
        sec = target/fps/len(words)
        rows = [(i*sec, (i+1)*sec, w) for i,w in enumerate(words)]
    beats, start, index = [], 0, 0
    while start < target:
        # Each beat is driven by natural breaks; caps only avoid tedious holds.
        while index < len(rows) and round(rows[index][1]*fps) <= start:
            index += 1
        end_ix=index
        natural=[]
        hard=min(target,start+round(11*fps))
        for j in range(index,len(rows)):
            a,b,w=rows[j]
            f=min(target,max(start+1,round(b*fps)))
            if f>hard:
                break
            end_ix=j+1
            if f-start<round(2.4*fps):
                continue
            gap=(rows[j+1][0]-b) if j+1<len(rows) else 1
            if w.endswith((".", "!", "?", ";")) or gap>=.34:
                natural.append((2, f, j+1))
            elif w.endswith((",", ":")):
                natural.append((1, f, j+1))
        # Choose the first strong break, otherwise the best clause, else last
        # whole word under the maximum. Never leave a tiny remainder.
        good=[n for n in natural if n[0]==2]
        if good:
            _, stop, until=good[0]
        elif natural:
            _, stop, until=natural[-1]
        elif end_ix>index:
            stop=min(hard,max(start+1,round(rows[end_ix-1][1]*fps)))
            until=end_ix
        else:
            stop=hard; until=index
        if target-stop<round(1.6*fps):
            stop=target; until=len(rows)
        if stop<=start:
            stop=min(target,start+max(1,round(fps*2.4)))
        query=" ".join(w for a,b,w in rows[index:until]).strip()
        if not query:
            query=" ".join(w for a,b,w in rows[max(0,index-8):index+8]).strip() or script[:150]
        intent,title=_classify(query)
        if title and actual:
            # Whisper can mishear names/numbers; never put an unconfirmed
            # transcription value into a visible date or statistic.
            normalized=" ".join(script.upper().split())
            if title.upper() not in normalized:
                matching=any(_classify(fragment)[1]==title
                             for fragment in re.split(r"[.!?;\n]+",script))
                if not matching:
                    intent,title="reflection",""
        beats.append({"start":start,"end":stop,"query":query,"intent":intent,
                      "title":title,"alignment":"whisper" if actual else "estimated",
                      "verified_names":[n for n in NAME.findall(query) if n.casefold() in script.casefold()]})
        start=stop
        index=until
    return beats


def beat_at(beats, pos):
    return next((b for b in beats if b["start"]<=pos<b["end"]),beats[-1])


def choose_option(options, beat, video_frames, pos, target, min_video, goal_video,
                  image_streak=0, remaining_video_capacity=None):
    """Balance actual timeline seconds BEFORE comparing editorial scores.
    Target is a genuine pacing goal, not a small CLIP bonus. All options have
    already passed source validation. Never force nonexistent footage."""
    intent=beat["intent"]
    videos=[o for o in options if o[0]=="video"]
    images=[o for o in options if o[0]=="image"]
    if not videos or not images:
        return max(options,key=lambda o:o[2][0])
    video=max(videos,key=lambda o:o[2][0])
    image=max(images,key=lambda o:o[2][0])
    vn,an=video[1],image[1]
    if goal_video<=0 and min_video<=0:
        return image
    need=max(0,math.ceil(min_video*target)-video_frames)
    remaining=target-pos
    # Don't consume the last opportunity to meet the minimum.
    if need>0 and (remaining-an<need or
                   video_frames < min_video*(pos+an)-1e-8):
        return video
    # Use scarce remaining footage rather than leaving it unused late.
    wanted=max(0,math.ceil(goal_video*target)-video_frames)
    if wanted>0 and remaining_video_capacity is not None and remaining_video_capacity<=wanted+vn:
        return video
    # Prevent long runs of still photos when valid footage exists.
    if image_streak>=3:
        return video
    # Compare projected ratios at the end of each candidate's actual duration.
    # The semantic scores decide only close calls, not whether video vanishes.
    video_ratio=(video_frames+vn)/max(1,pos+vn)
    image_ratio=video_frames/max(1,pos+an)
    dv=abs(video_ratio-goal_video); da=abs(image_ratio-goal_video)
    if abs(dv-da)>.035:
        return video if dv<da else image
    def weight(option):
        kind,nf,item=option
        score=float(item[0])
        if kind=="video":
            score+=1.35 if intent=="action" else .0
        else:
            score+=3.8 if intent in ("rank","event","stat") else 2.7 if intent=="memory" else .2
        return score
    return max((video,image),key=weight)


def available_starts(gaps, preferred, rich=False):
    """Keep the existing best-gap samples first, then try other free windows.
    Only starts whose entire duration fits an unused gap are provided."""
    ordered=sorted(gaps,key=lambda g:g[1]-g[0],reverse=True)
    if not ordered:
        return []
    best=ordered[0]
    first=sorted({best[0],(best[0]+best[1])/2,best[1]},
                 key=lambda x:(abs(x-preferred),x))
    extra=[]
    if rich:
        for left,right in ordered:
            if (left,right)!=best:
                extra.extend((left,(left+right)/2,right))
            if right-left>1.0:
                extra.extend((left+(right-left)*.25,left+(right-left)*.75))
    return list(dict.fromkeys([preferred,*first,*extra]))


def describe_image(beat, source, last_layout=""):
    intent=beat["intent"]
    if intent in ("rank","event","stat") and beat["title"]:
        return intent,beat["title"]
    # A profile label requires corroboration in picture filename and narration.
    filename=re.sub(r"[_-]+"," ",Path(source).stem).lower()
    for name in beat.get("verified_names",[]):
        if name.lower() in filename and len(name)<=30:
            return "profile",name
    variants=("album","archive","film") if intent=="memory" else ("archive","film","album")
    return next(v for v in variants if v!=last_layout),""


def _font(size, bold=False):
    import os
    win=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    candidates=[win/("segoeuib.ttf" if bold else "segoeui.ttf"),
                win/("arialbd.ttf" if bold else "arial.ttf"),
                Path("/usr/share/fonts/truetype/dejavu")/("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")]
    for p in candidates:
        if p.is_file():
            return ImageFont.truetype(str(p),size)
    # Pillow's built-in scalable font; fallback for systems without installed fonts.
    return ImageFont.load_default(size=size)


def _fit(im, w, h):
    return ImageOps.contain(im,(max(1,int(w)),max(1,int(h))), Image.Resampling.LANCZOS)


def _matte(canvas, im, bounds, border=0, color="#e7dfce"):
    x,y,w,h=map(int,bounds)
    img=_fit(im,w-2*border,h-2*border)
    ax=x+(w-img.width)//2; ay=y+(h-img.height)//2
    d=ImageDraw.Draw(canvas)
    if border:
        d.rectangle((ax-border+6,ay-border+9,ax+img.width+border+6,ay+img.height+border+9),fill="#141414")
        d.rectangle((ax-border,ay-border,ax+img.width+border,ay+img.height+border),fill=color)
    canvas.paste(img,(ax,ay))


def compose(source, destination, layout, title, style, size):
    """Image comps retain the entire foreground photograph (no crop).
    All graphics are original and backed by exact TXT values.
    """
    w,h=map(int,size)
    bg,accent,ink=PALETTES.get(style,PALETTES["Classic"])
    with Image.open(source) as original:
        im=ImageOps.exif_transpose(original).convert("RGB")
        # Limit working resolution without distorting the picture.
        im.thumbnail((w*2,h*2),Image.Resampling.LANCZOS)
    from documentary_layouts_v13 import expanded
    expanded_canvas=expanded(im,layout,title,(bg,accent,ink),(w,h),_matte,_font)
    if expanded_canvas is not None:
        destination=Path(destination)
        destination.parent.mkdir(parents=True,exist_ok=True)
        tmp=destination.with_suffix(".tmp.png")
        expanded_canvas.save(tmp,format="PNG")
        tmp.replace(destination)
        return
    canvas=Image.new("RGB",(w,h),bg)
    d=ImageDraw.Draw(canvas)
    u=max(1,round(h/1080*12))
    if layout in ("event","rank","stat","profile") and title:
        # large high-contrast title, safe margins, full-fit image on right
        x=int(w*.06); y=int(h*.20); textw=int(w*.40)
        d.rectangle((x,y,x+int(w*.07),y+u),fill=accent)
        font_size=int(h*(.10 if layout=="event" else .075))
        while font_size>int(h*.032):
            font=_font(font_size,True)
            if d.textbbox((0,0),title,font=font)[2]<=textw:
                break
            font_size-=2
        # Wrap instead of shrinking beyond a comfortable minimum.
        font=_font(max(font_size,int(h*.032)), True)
        lines=[]; line=""
        for word in title.split():
            test=(line+" "+word).strip()
            if line and d.textbbox((0,0),test,font=font)[2]>textw:
                lines.append(line); line=word
            else: line=test
        if line: lines.append(line)
        d.multiline_text((x,int(h*.40)),"\n".join(lines),font=font, fill=ink, spacing=u)
        _matte(canvas,im,(w*.49,h*.055,w*.48,h*.89),max(1,u//2),accent)
    elif layout=="album":
        # Edge-to-edge design with a large foreground. Decorative backing
        # cards follow the real photograph instead of taking up its space.
        blurred=ImageOps.fit(im,(w,h)).filter(ImageFilter.GaussianBlur(max(5,h//24)))
        canvas=Image.blend(blurred,canvas,.87)
        d=ImageDraw.Draw(canvas)
        border=max(1,u)
        fitted=_fit(im,w*.91-2*border,h*.90-2*border)
        ax=(w-fitted.width)//2; ay=(h-fitted.height)//2
        for dx,dy in ((-u,u),(u,-u)):
            d.rounded_rectangle((ax-border+dx,ay-border+dy,ax+fitted.width+border+dx,ay+fitted.height+border+dy),radius=max(1,u//2),fill="#baab93")
        _matte(canvas,im,(w*.045,h*.05,w*.91,h*.90),border,ink)
    elif layout=="film":
        # Film strip spans the entire 16:9 frame. Thin perforated rails,
        # not a small box within a box. The full source photo stays visible.
        blurred=ImageOps.fit(im,(w,h)).filter(ImageFilter.GaussianBlur(max(5,h//23)))
        canvas=Image.blend(blurred,Image.new("RGB",(w,h),"#121517"),.89)
        d=ImageDraw.Draw(canvas)
        d.rectangle((0,0,w,int(h*.061)),fill="#121517")
        d.rectangle((0,int(h*.939),w,h),fill="#121517")
        for x in range(int(w*.035),int(w*.95),max(1,int(w*.067))):
            d.rounded_rectangle((x,int(h*.029),min(int(w*.968),x+int(w*.035)),int(h*.049)),radius=max(1,u//3),fill=accent)
            d.rounded_rectangle((x,int(h*.951),min(int(w*.968),x+int(w*.035)),int(h*.971)),radius=max(1,u//3),fill=accent)
        _matte(canvas,im,(w*.035,h*.065,w*.93,h*.87),max(1,u//2),ink)
    else:
        # Full-size archival foreground: make 16:9 and landscape photos
        # fill the frame safely; portrait images keep their whole height.
        blurred=ImageOps.fit(im,(w,h)).filter(ImageFilter.GaussianBlur(max(5,h//28)))
        canvas=Image.blend(blurred,canvas,.78)
        _matte(canvas,im,(w*.025,h*.03,w*.95,h*.94),max(1,u//2),ink)
    destination=Path(destination)
    destination.parent.mkdir(parents=True,exist_ok=True)
    tmp=destination.with_suffix(".tmp.png")
    canvas.save(tmp,format="PNG")
    tmp.replace(destination)


def materialize(config, parts, log):
    """Preserve original plan + media paths; pictures become persistent cards.
    CapCut can edit clip length/placement, not internal rasterized card layers.
    """
    import copy
    result=copy.deepcopy(parts)
    size=tuple(int(k) for k in config["res"].split("x"))
    folder=Path(config["out"])/"_documentary_cards"
    style=config.get("documentary_style","Classic")
    count=0
    for part in result:
        for clip in part["clips"]:
            if clip["type"]!="image" or not clip.get("documentary_layout"):
                continue
            src=Path(clip["source"])
            st=src.stat()
            key=hashlib.sha256(repr((str(src.resolve()),st.st_size,st.st_mtime_ns,
                   clip["documentary_layout"],clip.get("documentary_title",""),style,size,VERSION)).encode()).hexdigest()[:24]
            dest=folder/(key+".png")
            if not dest.is_file():
                compose(src,dest,clip["documentary_layout"],clip.get("documentary_title",""),style,size)
            clip["original_source"]=str(src)
            clip["source"]=str(dest.resolve())
            clip["effect"]="Tĩnh" if clip.get("documentary_title") else clip["effect"]
            count+=1
            log(f"DOCUMENTARY: đã chuẩn bị bố cục {count}: {clip['documentary_layout']}")
    return result


def preview(config, parts, log, seconds=60):
    """Render at most the first 60 seconds of narration; avoid editing originals."""
    import copy
    import subprocess
    left=float(seconds)
    fps=int(config["fps"])
    result=[]
    folder=Path(config["out"])/"_documentary_preview"
    folder.mkdir(parents=True,exist_ok=True)
    for section in copy.deepcopy(parts):
        if left<=0:
            break
        duration=float(section["duration"])
        take=min(left,duration)
        if take+1e-6<duration:
            voice=folder/(f"voice_{section['number']}.wav")
            subprocess.run(["ffmpeg","-v","error","-y","-i",section["voice"],"-t",str(take),
                            "-vn","-c:a","pcm_s16le",str(voice)],check=True,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            section["voice"]=str(voice)
        section["duration"]=take
        frames=min(sum(c["frames"] for c in section["clips"]),max(1,round(take*fps)))
        clips=[]
        for c in section["clips"]:
            if frames<=0: break
            c["frames"]=min(c["frames"],frames)
            c["duration"]=c["frames"]/fps
            frames-=c["frames"]
            clips.append(c)
        section["clips"]=clips
        result.append(section)
        left-=take
    log("DOCUMENTARY: chế độ thử tối đa 60 giây voice, chưa chèn interview mở đầu.")
    return result
