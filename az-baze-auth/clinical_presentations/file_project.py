"""AZ BAZE editable clinical presentation files on the existing VPS.

Only normalized presentation assets and immutable rendered slide versions are retained.
Downloads are single PDFs assembled from the saved JPEG pages; the internal
version format is retained for existing history and individual previews.
No separate SQL database, application key store, external image service or raw
upload archive. The private root is not served by nginx or Flask static files.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid
import zipfile

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .engine import BLUE, GOLD, CANVAS, _read_logo, _paste_contained, _zip_file
from .template_geometry import CANVAS_EMU, ReferenceShape, load_reference_geometry

MAX_UPLOAD = 12 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_EDGE = 2560
MAX_PROJECT_JSON = 16 * 1024 * 1024
MAX_VERSION = 100 * 1024 * 1024
MAX_SLIDES = 60
MAX_SLIDE_ID = 99
ID = re.compile(r"[0-9a-f]{32}\Z")
MEDIA = re.compile(r"asset-[0-9a-f]{64}\.(?:jpg|png)\Z")
REFERENCE_GEOMETRY = load_reference_geometry()
UNIVERSAL_LAYOUTS = {31:(1,4),32:(2,3),33:(3,2),34:(4,0)}

def _shape(kind,x,y,w,h):
    return ReferenceShape(kind,*(v*7620 for v in (x,y,w,h)))

def _strip(kind,count,x,y,w,h,gap=16):
    available=w-gap*(count-1)
    return tuple(_shape(kind,x+round(i*available/count)+i*gap,y,
                        round((i+1)*available/count)-round(i*available/count),h)
                 for i in range(count))

def _universal_geometry(photos,texts):
    caption=(_shape("t",12,8,1576,98),)
    if photos==1:
        return caption+(_shape("p",12,120,740,768),)+tuple(
            _shape("t",776,120+i*196,812,180) for i in range(texts))
    pictures=_strip("p",photos,12,120,1576,505 if texts else 768)
    return caption+pictures+(_strip("t",texts,12,644,1576,244) if texts else ())

GEOMETRY = REFERENCE_GEOMETRY+tuple(_universal_geometry(*layout)
                                     for layout in UNIVERSAL_LAYOUTS.values())

def universal_slot(template,index):
    if template not in UNIVERSAL_LAYOUTS:return None
    photos,_=UNIVERSAL_LAYOUTS[template]
    if index==1:return {"role":"caption","label":"Верхняя подпись"}
    if index<=photos+1:return {"role":"photo","label":f"Фото {index-1}"}
    return {"role":"body","label":f"Текстовый блок {index-photos-1}"}

ALIGN_INITIAL = {"scale":1,"dx":0,"dy":0,"rotation":0}
ALIGN_LIMITS = {"scale":(.6,1.5),"dx":(-.2,.2),"dy":(-.2,.2),"rotation":(-12,12)}

class AlignmentConflict(ValueError):
    """An obsolete editor must not overwrite a newer placement."""

def alignment_token(entry):
    return sha(json.dumps(entry,sort_keys=True,separators=(",",":")).encode())

def checked_alignment(values):
    if not isinstance(values,dict) or set(values)!=set(ALIGN_LIMITS):
        raise ValueError("Недопустимое выравнивание.")
    for key,(lo,hi) in ALIGN_LIMITS.items():
        v=values[key]
        if type(v) not in (int,float) or not lo<=v<=hi:
            raise ValueError("Недопустимое выравнивание.")
    return dict(values)

def slot_box(rect,panel):
    px,py,pw,ph=panel
    x=px+round(rect.x*pw/CANVAS_EMU[0]);y=py+round(rect.y*ph/CANVAS_EMU[1])
    right=min(px+pw,px+round((rect.x+rect.width)*pw/CANVAS_EMU[0]))
    bottom=min(py+ph,py+round((rect.y+rect.height)*ph/CANVAS_EMU[1]))
    return x,y,max(1,right-x),max(1,bottom-y)

def slide_panels(dates):
    return [(160,160,1600,900)] if len(dates)==1 else [(50,294,880,495),(990,294,880,495)]

TITLES = {1:"Паспорт исследования", 2:"Осанка", 3:"Лицо",
          4:"Лицо · улыбка", 5:"Ретракторы", 6:"Окклюзия",
          7:"Зубные дуги", 8:"Движения челюсти",
          9:"Функциональные видеопробы", 10:"Движение и функция",
          31:"1 фото + 4 текстовых блока",32:"2 фото + 3 текстовых блока",
          33:"3 фото + 2 текстовых блока",34:"4 фото"}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Укажите дату обследования.")
    return date.fromisoformat(value).isoformat()


def label(value, limit=120):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError("Заполните название или подпись.")
    if any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError("Недопустимый символ.")
    return value.strip()


def cell(slide, index):
    if type(slide) is not int or type(index) is not int or not 1<=slide<=len(GEOMETRY):
        raise ValueError("Неизвестный слайд.")
    if not 1<=index<=len(GEOMETRY[slide-1]):
        raise ValueError("Неизвестная позиция.")
    return f"{slide:02d}-{index:02d}", GEOMETRY[slide-1][index-1]


def slide_title(template):
    return TITLES.get(template,"Клиническое исследование")


def project_slides(obj):
    """Return the ordered, stable instance IDs. Never migrate on a GET.

    Old cases have an implicit template order; retain every populated slide
    across ALL dates and the passport. An empty old template remains in the
    catalogue and may be added explicitly. No asset or version is touched.
    """
    stored=obj.get("slides")
    if stored is None and "slides" not in obj:
        ids={1}
        for stage in obj["stages"].values():
            for key in stage["cells"]:
                match=re.fullmatch(r"([0-9]{2})-([0-9]{2})",key)
                if not match:raise RuntimeError("Повреждена позиция слайда.")
                sid,index=map(int,match.groups())
                try:
                    if sid>len(REFERENCE_GEOMETRY):raise ValueError("Неизвестный слайд.")
                    cell(sid,index)
                except ValueError as exc:raise RuntimeError("Повреждена позиция слайда.") from exc
                ids.add(sid)
        stored=[{"id":sid,"type":sid} for sid in sorted(ids)]
    if not isinstance(stored,list) or not 1<=len(stored)<=MAX_SLIDES:
        raise RuntimeError("Повреждён порядок слайдов.")
    seen=set();rows=[]
    for number,item in enumerate(stored,1):
        if (not isinstance(item,dict) or set(item)!={"id","type"}
                or type(item["id"]) is not int or not 1<=item["id"]<=MAX_SLIDE_ID
                or type(item["type"]) is not int or not 1<=item["type"]<=len(GEOMETRY)
                or item["id"] in seen):
            raise RuntimeError("Повреждён порядок слайдов.")
        seen.add(item["id"])
        rows.append({**item,"number":number,"title":slide_title(item["type"])})
    return rows


def project_slide(obj,slide):
    if type(slide) is not int:raise ValueError("Неизвестный слайд.")
    item=next((x for x in project_slides(obj) if x["id"]==slide),None)
    if item is None:raise ValueError("Неизвестный слайд.")
    return item


def project_cell(obj,slide,index):
    item=project_slide(obj,slide)
    _,shape=cell(item["type"],index)
    return f"{slide:02d}-{index:02d}",shape


def optimize_photo(raw):
    """Normalize once, keep no original upload and never retouch or mirror.

    A 2560px long edge is ample for 1920x1080 presentation output. JPEG is
    visually high-quality, not mathematically lossless; line art/low-colour
    PNGs use lossless encoding of the normalized pixels. Small optimized
    inputs need not shrink further. This is not a diagnostic-original archive.
    """
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_UPLOAD:
        raise ValueError("Допустимый размер фотографии — до 12 МБ.")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("JPEG","PNG") or getattr(im,"n_frames",1)!=1:
                raise ValueError("Загрузите одиночное фото JPEG или PNG.")
            if im.width*im.height > MAX_PIXELS or min(im.size)<1:
                raise ValueError("Слишком большое разрешение фотографии.")
            orientation=im.getexif().get(274,1)
            if orientation in (2,4,5,7):
                raise ValueError("Фото требует зеркального отражения EXIF; исправьте ориентацию исходника.")
            if im.mode in ("I","I;16","F","I;16B","I;16L"):
                raise ValueError("Для презентации нужен обычный 8-битный JPEG/PNG, не диагностический оригинал.")
            source_format=im.format
            icc=im.info.get("icc_profile")
            im.load()
            image=ImageOps.exif_transpose(im)
            alpha=image.convert("RGBA").getchannel("A") if "A" in image.getbands() or "transparency" in image.info else None
            if icc:
                src=ImageCms.ImageCmsProfile(io.BytesIO(icc))
                color=image if image.mode in ("RGB","CMYK","L","LAB") else image.convert("RGB")
                image=ImageCms.profileToProfile(color,src,ImageCms.createProfile("sRGB"),outputMode="RGB")
            else:
                image=image.convert("RGB")
            if alpha is not None:
                background=Image.new("RGB",image.size,"white")
                background.paste(image,(0,0),alpha)
                image=background
            # A fresh image drops EXIF, XMP, GPS, text and original ICC bytes.
            clean=Image.new("RGB",image.size)
            clean.paste(image)
            clean.thumbnail((MAX_EDGE,MAX_EDGE),Image.Resampling.LANCZOS)
            jpeg=io.BytesIO()
            clean.save(jpeg,"JPEG",quality=95,subsampling=0,optimize=True,progressive=True)
            result=jpeg.getvalue(); ext="jpg"; mime="image/jpeg"
            if source_format=="PNG":
                png=io.BytesIO()
                clean.save(png,"PNG",optimize=True)
                if len(png.getvalue())<len(result) or clean.getcolors(512) is not None:
                    result=png.getvalue();ext="png";mime="image/png"
            if not 0<len(result)<=MAX_UPLOAD:
                raise ValueError("Оптимизированное изображение слишком велико.")
            return result,{"mime":mime,"ext":ext,"width":clean.width,
                           "height":clean.height,"input_bytes":len(raw),
                           "stored_bytes":len(result),"sha256":sha(result)}
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError,ImageCms.PyCMSError) as exc:
        raise ValueError("Не удалось безопасно обработать фотографию.") from exc


def _private(path, *, directory=False):
    st=path.lstat()
    correct=stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)
    if not correct or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)&0o077:
        raise RuntimeError("Небезопасные права клинического файла.")
    if not directory and st.st_nlink!=1:
        raise RuntimeError("Небезопасная ссылка клинического файла.")
    return st


def _read(path, limit):
    _private(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077 or st.st_size>limit:
            raise RuntimeError("Недопустимый клинический файл.")
        raw=f.read(limit+1)
    if len(raw)>limit: raise RuntimeError("Слишком большой файл.")
    return raw


def _write(path, raw):
    if path.exists() or path.is_symlink(): _private(path)
    fd,name=tempfile.mkstemp(prefix=".write-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o600);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(d)
        finally: os.close(d)
    finally:
        if os.path.exists(name): os.unlink(name)


@dataclass(frozen=True)
class PresentationAccess:
    """Trusted request-local capabilities; never read from form fields."""
    actor_id: int
    view_all: bool = False
    edit_all: bool = False
    download_all: bool = False

    def allows(self, owner_id, action):
        if type(self.actor_id) is not int or self.actor_id<=0 or type(owner_id) is not int or owner_id<=0:
            return False
        if action not in ("view","edit","download"):
            return False
        if self.actor_id==owner_id:
            return True
        if action=="view":
            # Opening the project is necessary to edit or download it.
            # Neither capability grants the other operation.
            return self.view_all is True or self.edit_all is True or self.download_all is True
        if action=="edit":
            return self.edit_all is True
        return self.download_all is True


class ProjectStore:
    def __init__(self,root):
        self.root=Path(root)
        if not self.root.is_absolute(): raise RuntimeError("Invalid private root")
        for p in (self.root,*self.root.parents):
            if p.is_symlink(): raise RuntimeError("Symlink in private root")
        _private(self.root,directory=True)

    def path(self,pid):
        if not isinstance(pid,str) or not ID.fullmatch(pid): raise FileNotFoundError
        p=self.root/pid
        _private(p,directory=True)
        return p

    def load(self,p,actor,*,action="view"):
        obj=json.loads(_read(p/"presentation.json",MAX_PROJECT_JSON))
        if obj.get("id")!=p.name or obj.get("schema")!=1:
            raise RuntimeError("Повреждён файл презентации.")
        access=actor if isinstance(actor,PresentationAccess) else PresentationAccess(actor)
        if not access.allows(obj.get("owner_id"),action):
            raise FileNotFoundError
        return obj

    def save(self,p,obj):
        obj["updated"]=now()
        raw=json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
        if len(raw)>MAX_PROJECT_JSON: raise ValueError("Слишком большой файл презентации.")
        _write(p/"presentation.json",raw)

    @contextmanager
    def locked(self,pid,actor,*,action="view"):
        p=self.path(pid)
        fd=os.open(p/".lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_nlink!=1 or st.st_mode&0o077:
                raise RuntimeError("Небезопасный файл блокировки.")
            fcntl.flock(fd,fcntl.LOCK_EX)
            yield p,self.load(p,actor,action=action)
        finally:
            os.close(fd)

    def create(self,actor,title):
        if type(actor) is not int or actor<=0: raise PermissionError
        title=label(title)
        pid=uuid.uuid4().hex
        p=self.root/pid
        p.mkdir(mode=0o700)
        obj={"schema":1,"id":pid,"owner_id":actor,"title":title,
             "created":now(),"updated":now(),"stages":{},"versions":[],
             "slides":[{"id":1,"type":1}]}
        try:self.save(p,obj)
        except BaseException:
            if not (p/"presentation.json").exists():p.rmdir()
            raise
        return pid

    def list(self,actor):
        out=[]
        for p in self.root.iterdir():
            if not ID.fullmatch(p.name):continue
            try:
                with self.locked(p.name,actor) as (_p,obj):
                    out.append({k:obj[k] for k in ("id","title","updated")})
            except FileNotFoundError:continue
        return sorted(out,key=lambda a:a["updated"],reverse=True)

    def add_date(self,pid,actor,value,title=""):
        d=day(value)
        title=label(title) if title.strip() else ""
        with self.locked(pid,actor,action="edit") as (p,obj):
            if d not in obj["stages"]:
                obj["stages"][d]={"label":title,"cells":{}}
                self.save(p,obj)
        return d

    def add_slide(self,pid,actor,template,after,expected):
        if type(template) is not int or not 1<=template<=len(GEOMETRY):
            raise ValueError("Выберите вид фотопротокола.")
        if type(after) is not int or not 0<=after<=MAX_SLIDE_ID:
            raise ValueError("Выберите место вставки.")
        with self.locked(pid,actor,action="edit") as (p,obj):
            if expected!=obj["updated"]:
                raise AlignmentConflict("Презентация изменилась. Откройте актуальное состояние.")
            rows=project_slides(obj)
            if len(rows)>=MAX_SLIDES:raise ValueError("Достигнут предел числа слайдов.")
            ids=[x["id"] for x in rows]
            if after and after not in ids:raise ValueError("Выберите существующий слайд.")
            # Keep original slot identifiers for the first instance of a
            # template, but never reuse an occupied ID for a repeated type.
            sid=template if template not in ids else max([len(REFERENCE_GEOMETRY),*ids])+1
            if sid>MAX_SLIDE_ID:raise ValueError("Достигнут предел числа слайдов.")
            insert=ids.index(after)+1 if after else 0
            ordered=[{"id":x["id"],"type":x["type"]} for x in rows]
            ordered.insert(insert,{"id":sid,"type":template})
            obj["slides"]=ordered
            self.save(p,obj)
            return sid

    def put_photo(self,pid,actor,value,slide,index,raw,confirmed=False):
        d=day(value)
        with self.locked(pid,actor,action="edit") as (p,obj):
            key,shape=project_cell(obj,slide,index)
            if shape.kind=="t":raise ValueError("Эта позиция предназначена для текста.")
            if shape.kind=="m" and confirmed is not True:
                raise ValueError("Подтвердите выбранный стоп-кадр видеопробы.")
            if d not in obj["stages"]:raise ValueError("Сначала добавьте дату обследования.")
            data,record=optimize_photo(raw)
            filename="asset-"+record["sha256"]+"."+record.pop("ext")
            record.update(file=filename,kind=shape.kind,alignment=dict(ALIGN_INITIAL),
                          alignment_revision=uuid.uuid4().hex)
            dest=p/filename
            if dest.exists() or dest.is_symlink():
                if sha(_read(dest,MAX_UPLOAD))!=record["sha256"]:raise RuntimeError("Повреждён файл фотографии.")
            else:_write(dest,data)
            current=obj["stages"][d]["cells"]
            previous=current.get(key)
            current[key]=record
            self.save(p,obj)
            # Old rendered versions are immutable. Retain the prior optimized
            # asset only if it is still used by another editable date/slot.
            if isinstance(previous,dict) and previous.get("file") and previous["file"]!=filename:
                old=previous["file"]
                if MEDIA.fullmatch(old) and not any(
                        c.get("file")==old for s in obj["stages"].values() for c in s["cells"].values()):
                    _private(p/old);(p/old).unlink()
        return record

    def put_text(self,pid,actor,value,slide,index,text,*,font=None):
        d=day(value)
        with self.locked(pid,actor,action="edit") as (p,obj):
            key,shape=project_cell(obj,slide,index)
            if shape.kind!="t":raise ValueError("Эта позиция предназначена для фото.")
            if d not in obj["stages"]:raise ValueError("Сначала добавьте дату.")
            slot=universal_slot(project_slide(obj,slide)["type"],index)
            if slot is None:
                text=label(text,180)
            else:
                role=slot["role"]
                if not isinstance(text,str):raise ValueError("Недопустимый текст.")
                text=text.replace("\r\n","\n").replace("\r","\n").strip()
                if len(text)>(400 if role=="body" else 180) or any(
                        (ord(c)<32 and not (c=="\n" and role=="body")) or ord(c)==127 for c in text):
                    raise ValueError("Недопустимый текст или превышена длина.")
                if text:
                    draw=ImageDraw.Draw(Image.new("RGB",(1,1)))
                    for dates in ([d],[d,d]):
                        panel=slide_panels(dates)[0]
                        _universal_text(draw,text,font or Path(__file__).parent/"assets/Montserrat.ttf",
                                        slot_box(shape,panel),panel[2]/1600,role,paint=False)
            entries=obj["stages"][d]["cells"]
            if text:entries[key]={"kind":"t","text":text}
            else:entries.pop(key,None)
            self.save(p,obj)

    def align(self,pid,actor,value,slide,index,scale,dx,dy,rotation,expected=None):
        d=day(value)
        values=checked_alignment(dict(scale=scale,dx=dx,dy=dy,rotation=rotation))
        with self.locked(pid,actor,action="edit") as (p,obj):
            key,shape=project_cell(obj,slide,index)
            entry=obj["stages"].get(d,{}).get("cells",{}).get(key)
            if not entry or shape.kind=="t" or "file" not in entry:raise FileNotFoundError
            if expected is not None and alignment_token(entry)!=expected:
                raise AlignmentConflict("Положение изменено другим редактором. Откройте актуальную версию.")
            entry["alignment"]=values
            entry["alignment_revision"]=uuid.uuid4().hex
            self.save(p,obj)

    def apply_live(self,pid,actor,changes,*,version_dates=None,expected_project=None,font=None):
        """Compare-and-set every placement and optionally render one atomic snapshot.

        All checks, updates, and rendering are under the existing project lock.
        No changes are persisted on a rejected or failed render.
        """
        if not isinstance(changes,list) or len(changes)>MAX_SLIDES*max(map(len,GEOMETRY))*2:
            raise ValueError("Недопустимый список положений.")
        with self.locked(pid,actor,action="edit") as (p,obj):
            if expected_project!=obj["updated"]:
                raise AlignmentConflict("Презентация изменилась. Откройте актуальное состояние.")
            if version_dates is not None:
                version_dates=validate_dates(obj,version_dates)
            seen=set();result=[]
            for item in changes:
                if not isinstance(item,dict) or set(item)!={"date","slide","index","token","alignment"}:
                    raise ValueError("Недопустимое положение.")
                d=day(item["date"]);key,shape=project_cell(obj,item["slide"],item["index"])
                if (d,key) in seen or (version_dates is not None and d not in version_dates):
                    raise ValueError("Повторная или чужая позиция.")
                seen.add((d,key))
                entry=obj["stages"].get(d,{}).get("cells",{}).get(key)
                if not entry or shape.kind=="t" or "file" not in entry:raise FileNotFoundError
                if alignment_token(entry)!=item["token"]:
                    raise AlignmentConflict("Положение изменено другим редактором. Откройте актуальное состояние.")
                entry["alignment"]=checked_alignment(item["alignment"])
                entry["alignment_revision"]=uuid.uuid4().hex
                result.append(dict(date=d,slide=item["slide"],index=item["index"],
                                   token=alignment_token(entry),alignment=entry["alignment"]))
            record=None
            if version_dates is not None:
                record=self._make_version(p,obj,version_dates,font)
            elif changes:
                self.save(p,obj)
            return {"changes":result,"revision":obj["updated"],"version":record}

    @staticmethod
    def photo(p,record):
        filename=record.get("file","")
        if not MEDIA.fullmatch(filename):raise RuntimeError("Неверная ссылка фотографии.")
        raw=_read(p/filename,MAX_UPLOAD)
        if sha(raw)!=record["sha256"]:raise RuntimeError("Повреждён файл фотографии.")
        return raw

    def get_photo(self,pid,actor,d,slide,index,asset=None):
        d=day(d)
        with self.locked(pid,actor) as (p,obj):
            key,_=project_cell(obj,slide,index)
            entry=obj["stages"].get(d,{}).get("cells",{}).get(key)
            if not entry or "file" not in entry:raise FileNotFoundError
            if asset is not None and entry["sha256"]!=asset:raise FileNotFoundError
            return self.photo(p,entry),entry["mime"]

    def preview(self,pid,actor,dates,slide,font):
        with self.locked(pid,actor) as (p,obj):
            dates=validate_dates(obj,dates)
            return render_page(p,obj,dates,slide,font)

    def save_version(self,pid,actor,dates,font):
        with self.locked(pid,actor,action="edit") as (p,obj):
            dates=validate_dates(obj,dates)
            return self._make_version(p,obj,dates,font)

    def _make_version(self,p,obj,dates,font):
        used={int(k.split("-")[0]) for d in dates for k in obj["stages"][d]["cells"]}
        ordered=project_slides(obj)
        if not used:raise ValueError("Добавьте хотя бы одну фотографию или подпись.")
        if not used<={x["id"] for x in ordered}:raise RuntimeError("Нарушена структура презентации.")
        vid=uuid.uuid4().hex;out=io.BytesIO();rows=[]
        with zipfile.ZipFile(out,"w") as z:
            for item in ordered:
                slide=item["id"]
                if slide not in used:continue
                data=render_page(p,obj,dates,slide,font)
                name=f"{slide:02d}.jpg"
                z.writestr(_zip_file(name,data),data)
                rows.append({"slide":slide,"number":item["number"],"type":item["type"],
                             "title":item["title"],"name":name,"sha256":sha(data)})
                if out.tell()>MAX_VERSION:raise ValueError("Презентация слишком велика.")
            manifest={"dates":dates,"slides":rows,"canvas":[1920,1080],"slide_order_version":1}
            raw=json.dumps(manifest,ensure_ascii=False).encode()
            z.writestr(_zip_file("manifest.json",raw),raw)
        bundle=out.getvalue()
        if len(bundle)>MAX_VERSION:raise ValueError("Презентация слишком велика.")
        record={"id":vid,"dates":dates,"created":now(),"slides":rows,"slide_order_version":1,
                "sha256":sha(bundle),"size":len(bundle)}
        _write(p/("version-"+vid+".zip"),bundle)
        obj["versions"].append(record)
        self.save(p,obj)
        return record

    def version(self,pid,actor,vid,slide=None):
        if not isinstance(vid,str) or not ID.fullmatch(vid):raise FileNotFoundError
        with self.locked(pid,actor,action="download" if slide is None else "view") as (p,obj):
            v=next((x for x in obj["versions"] if x["id"]==vid),None)
            if v is None:raise FileNotFoundError
            data=_read(p/("version-"+vid+".zip"),MAX_VERSION)
            if sha(data)!=v["sha256"]:raise RuntimeError("Повреждена сохранённая презентация.")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if slide is None:
                    # Reuse the immutable, verified pages of every saved version,
                    # including versions created before PDF export was introduced.
                    rows=v["slides"] if v.get("slide_order_version")==1 else sorted(v["slides"],key=lambda item:item["slide"])
                    return _presentation_pdf(_version_jpeg(z,item) for item in rows),"application/pdf"
                item=next((x for x in v["slides"] if x["slide"]==slide),None)
                if item is None:raise FileNotFoundError
                return _version_jpeg(z,item),"image/jpeg"


def _version_jpeg(z,item):
    info=z.getinfo(item["name"])
    if info.file_size>MAX_UPLOAD:raise RuntimeError("Недопустимый JPEG.")
    raw=z.read(info)
    if sha(raw)!=item["sha256"]:raise RuntimeError("Повреждён JPEG.")
    return raw


def _presentation_pdf(jpegs):
    """Package verified RGB JPEGs without recompression or external services.

    The format uses only fixed PDF objects and binary JPEG streams: no patient
    data in PDF metadata, filenames or temporary files. Each page is 16:9.
    """
    out=io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets={}

    def obj(number,body):
        offsets[number]=out.tell()
        out.write(f"{number} 0 obj\n".encode("ascii"))
        out.write(body)
        out.write(b"\nendobj\n")

    obj(1,b"<< /Type /Catalog /Pages 2 0 R >>")
    pages=[]
    for raw in jpegs:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format!="JPEG" or im.mode!="RGB" or im.size!=CANVAS:
                raise RuntimeError("Недопустимый JPEG сохранённого слайда.")
            im.verify()
        page=3+3*len(pages)
        pages.append(page)
        image=page+1; contents=page+2
        obj(page,(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 960 540] "
                  f"/Resources << /XObject << /Im0 {image} 0 R >> >> "
                  f"/Contents {contents} 0 R >>").encode("ascii"))
        obj(image,(f"<< /Type /XObject /Subtype /Image /Width 1920 /Height 1080 "
                   f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                   f"/Length {len(raw)} >>\nstream\n").encode("ascii")+raw+b"\nendstream")
        stream=b"q\n960 0 0 540 0 0 cm\n/Im0 Do\nQ\n"
        obj(contents,f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")+stream+b"endstream")
        if out.tell()>MAX_VERSION:raise ValueError("Презентация слишком велика.")
    if not pages or len(pages)>MAX_SLIDES:
        raise RuntimeError("Недопустимое число сохранённых слайдов.")
    refs=" ".join(f"{page} 0 R" for page in pages)
    obj(2,f"<< /Type /Pages /Count {len(pages)} /Kids [{refs}] >>".encode("ascii"))
    xref=out.tell()
    count=3+len(pages)*3
    out.write(f"xref\n0 {count}\n0000000000 65535 f \n".encode("ascii"))
    for number in range(1,count):
        out.write(f"{offsets[number]:010d} 00000 n \n".encode("ascii"))
    out.write(f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    if out.tell()>MAX_VERSION:raise ValueError("Презентация слишком велика.")
    return out.getvalue()


def validate_dates(obj,dates):
    if len(dates) not in (1,2):raise ValueError("Выберите дату или две даты сравнения.")
    dates=[day(d) for d in dates]
    if len(set(dates))!=len(dates) or any(d not in obj["stages"] for d in dates):
        raise ValueError("Выберите существующие разные даты.")
    return sorted(dates)


def _font(path,size,weight=400):
    f=ImageFont.truetype(str(path),size)
    # Official Montserrat variable font supports an independent weight axis.
    try:f.set_variation_by_axes([weight])
    except OSError:pass
    return f


def _fit(draw,text,font,width):
    text=str(text)
    if draw.textlength(text,font=font)<=width:return text
    while text and draw.textlength(text+"…",font=font)>width:text=text[:-1]
    return text+"…"



def _passport_text_layout(draw,text,font_path,width,height,preferred,weight=400):
    """Wrap without losing characters; measure the actual ink of every line."""
    words=str(text).split()
    if not words:return None
    for size in range(preferred,7,-1):
        font=_font(font_path,size,weight)
        lines=[];line=""
        def fits(value):
            box=draw.textbbox((0,0),value,font=font)
            return box[2]-box[0]<=width
        for word in words:
            candidate=(line+" "+word).strip()
            if fits(candidate):
                line=candidate
                continue
            if line:lines.append(line);line=""
            # A long unbroken value is wrapped, never silently truncated.
            while word and not fits(word):
                end=1
                while end<len(word) and fits(word[:end+1]):end+=1
                lines.append(word[:end]);word=word[end:]
            line=word
        if line:lines.append(line)
        boxes=[draw.textbbox((0,0),line,font=font) for line in lines]
        spacing=max(2,round(size*.18))
        heights=[box[3]-box[1] for box in boxes]
        total=sum(heights)+spacing*(len(lines)-1)
        if total<=height and all(box[2]-box[0]<=width for box in boxes):
            return font,lines,boxes,spacing,total
    raise ValueError("Подпись паспорта не помещается в область слайда.")


def _passport_fields(draw,entries,slide,panel,font_path):
    """Three separate centered areas in the right column; photos stay unchanged."""
    px,py,pw,ph=panel
    photo_x,photo_y,photo_w,photo_h=slot_box(GEOMETRY[0][3],panel)
    factor=pw/1600
    margin=max(8,round(35*factor))
    left=photo_x+photo_w+margin
    right=px+pw-margin
    width=max(1,right-left)
    center=(left+right)/2
    # Use the same horizontal axis for every field. Name and date form
    # one vertically centered block, with a measured gap; the diagnosis
    # has its own lower area so even long multi-line captions cannot overlap.
    limits=(round(photo_h*.28),round(photo_h*.15),round(photo_h*.24))
    preferred=tuple(max(8,round(size*factor)) for size in (54,38,43))
    weights=(600,400,500)
    items=[]
    for index in range(1,4):
        item=entries.get(f"{slide:02d}-{index:02d}")
        layout=(_passport_text_layout(draw,item["text"],font_path,width,limits[index-1],
                                      preferred[index-1],weights[index-1]) if item else None)
        items.append(layout)
    heights=[item[4] if item else max(16,round(preferred[i]*1.15))
             for i,item in enumerate(items)]
    gap=max(8,round(photo_h*.035))
    group_height=heights[0]+gap+heights[1]
    group_top=round(photo_y+photo_h*.45-group_height/2)
    tops=(group_top,group_top+heights[0]+gap,
          round(photo_y+photo_h*.86-heights[2]/2))
    for index,(layout,top,height) in enumerate(zip(items,tops,heights),1):
        if layout is None:
            draw.rectangle((left,top,right-1,top+height-1),fill="#f3f6f7",outline="#d5dfe6")
            draw.text((left+5,top+3),str(index),font=_font(font_path,max(8,round(17*factor))),fill="#647482")
            continue
        font,lines,boxes,spacing,_=layout
        for line,box in zip(lines,boxes):
            ink_width=box[2]-box[0]
            draw.text((round(center-ink_width/2-box[0]),top-box[1]),line,font=font,fill="#172a38")
            top+=box[3]-box[1]+spacing


def _universal_text(draw,text,font_path,box,factor,role,*,paint=True):
    """Wrap and measure each paragraph, retaining line breaks; never clip."""
    x,y,w,h=box
    centered=role=="caption"
    pad=max(5,round((12 if centered else 18)*factor))
    width,height=w-2*pad,h-2*pad
    preferred=max(10,round((42 if centered else 30)*factor))
    minimum=max(9,round(16*factor))
    for size in range(preferred,minimum-1,-1):
        font=_font(font_path,size,600 if centered else 400)
        lines=[]
        def fits(value):
            b=draw.textbbox((0,0),value,font=font)
            return b[2]-b[0]<=width
        for paragraph in text.split("\n"):
            line=""
            for word in paragraph.split():
                candidate=(line+" "+word).strip()
                if fits(candidate):line=candidate;continue
                if line:lines.append(line);line=""
                while word and not fits(word):
                    cut=1
                    while cut<len(word) and fits(word[:cut+1]):cut+=1
                    lines.append(word[:cut]);word=word[cut:]
                line=word
            lines.append(line)
        boxes=[draw.textbbox((0,0),line,font=font) for line in lines]
        spacing=max(2,round(size*.23))
        heights=[max(round(size*.85),b[3]-b[1]) for b in boxes]
        total=sum(heights)+spacing*(len(lines)-1)
        if total>height or any(b[2]-b[0]>width for b in boxes):continue
        if not paint:return
        if not centered:draw.rectangle((x,y,x+w-1,y+h-1),fill="#f3f6f7")
        top=y+(h-total)//2 if centered else y+pad
        for line,b,lh in zip(lines,boxes,heights):
            left=x+(w-(b[2]-b[0]))//2 if centered else x+pad
            draw.text((left-b[0],top-b[1]),line,font=font,fill="#172a38")
            top+=lh+spacing
        return
    raise ValueError("Текст не помещается на слайде. Сократите его.")

def _place(canvas,photo,box,alignment):
    x,y,w,h=box
    a=alignment or {}
    scale=float(a.get("scale",1));dx=float(a.get("dx",0));dy=float(a.get("dy",0));rot=float(a.get("rotation",0))
    content=ImageOps.contain(photo,(max(1,round(w*scale)),max(1,round(h*scale))),Image.Resampling.LANCZOS)
    if rot:content=content.rotate(rot,Image.Resampling.BICUBIC,expand=True,fillcolor="white")
    panel=Image.new("RGB",(w,h),"white")
    panel.paste(content,(round((w-content.width)/2+dx*w),round((h-content.height)/2+dy*h)))
    canvas.paste(panel,(x,y))


def render_page(p,obj,dates,slide,font):
    item_slide=project_slide(obj,slide);template=item_slide["type"];number=item_slide["number"]
    canvas=Image.new("RGB",CANVAS,"white");draw=ImageDraw.Draw(canvas)
    bold=_font(font,38,700);regular=_font(font,24);tiny=_font(font,17)
    logo=_read_logo();logo=logo.crop(logo.getchannel("A").getbbox())
    logo.thumbnail((130,100),Image.Resampling.LANCZOS)
    canvas.paste(logo,(1920-logo.width-65,17),logo)
    draw.rectangle((0,0,1919,12),fill=BLUE)
    draw.text((64,28),_fit(draw,f"{number:02d} · {item_slide['title']}",bold,1530),font=bold,fill="#172a38")
    title_font=_font(font,36,600) if template==1 else regular
    draw.text((66,78),_fit(draw,obj["title"],title_font,1510),font=title_font,fill="#405261")
    # Same reference geometry and uniform scale for every slot and every date.
    # A single date uses one full layout; comparison uses the same layout twice.
    panels=slide_panels(dates)
    for d,(px,py,pw,ph) in zip(dates,panels):
        draw.text((px,py-40),d,font=regular,fill=BLUE)
        entries=obj["stages"][d]["cells"]
        for index,rect in enumerate(GEOMETRY[template-1],1):
            key=f"{slide:02d}-{index:02d}"
            x,y,w,h=slot_box(rect,(px,py,pw,ph))
            if template==1 and rect.kind=="t":continue
            item=entries.get(key)
            slot=universal_slot(template,index)
            if slot and rect.kind=="t":
                if item:_universal_text(draw,item["text"],font,(x,y,w,h),pw/1600,slot["role"])
                continue
            if item is None:
                draw.rectangle((x,y,x+w-1,y+h-1),fill="#f3f6f7",outline="#d5dfe6")
                if h>=20 and w>=30:draw.text((x+5,y+3),str(index),font=tiny,fill="#647482")
            elif rect.kind=="t":
                text=_fit(draw,item["text"],tiny,max(1,w-4))
                draw.text((x+2,y+2),text,font=tiny,fill="#172a38")
            else:
                raw=ProjectStore.photo(p,item)
                with Image.open(io.BytesIO(raw)) as im:
                    im.load();_place(canvas,im.convert("RGB"),(x,y,w,h),item.get("alignment"))
        if template==1:_passport_fields(draw,entries,slide,(px,py,pw,ph),font)
    draw.rectangle((65,1068,1855,1071),fill=GOLD)
    out=io.BytesIO();canvas.save(out,"JPEG",quality=95,subsampling=0,optimize=True)
    return out.getvalue()
