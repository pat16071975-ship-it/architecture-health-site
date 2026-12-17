"""Mount the file-backed editor in the existing authenticated AZ BAZE app."""
from __future__ import annotations

import io
import json
from pathlib import Path
import re

from flask import Blueprint,abort,flash,g,jsonify,redirect,render_template,request,send_file,url_for
from .file_project import ProjectStore,PresentationAccess,MAX_UPLOAD,MAX_SLIDES,GEOMETRY,project_slides,project_cell,slide_title,day,sha,ALIGN_INITIAL,alignment_token,slot_box,slide_panels,AlignmentConflict,universal_slot

CLINICAL_PERMISSION="clinical_presentations_create"
VIEW_ALL="clinical_presentations_view_all"
EDIT_ALL="clinical_presentations_edit_all"
DOWNLOAD_ALL="clinical_presentations_download_all"
ROOT=Path("/var/lib/az-baze/clinical-presentations")
FONT=Path(__file__).parent/"assets"/"Montserrat.ttf"


def register(app,core,*,root=ROOT,font=FONT):
    if app.extensions.get("az_cp_file_site"):raise RuntimeError("Clinical menu already registered")
    store=ProjectStore(root)
    font=Path(font)
    if not font.is_file():raise RuntimeError("Clinical presentation font missing")
    bp=Blueprint("clinical_files",__name__,url_prefix="/clinical-presentations")

    def allowed():
        u=getattr(g,"user",None)
        if not u or u["active"]!=1 or u["must_change_password"]!=0:
            return False
        return bool(core.is_owner(u) or CLINICAL_PERMISSION in core.explicit_permissions(u["id"]))

    def actor():
        if not allowed():abort(403)
        value=g.user["id"]
        if type(value) is not int or value<=0:abort(403)
        return value

    def access():
        uid=actor()
        if core.is_owner(g.user):
            return PresentationAccess(uid,view_all=True,edit_all=True,download_all=True)
        grants=core.explicit_permissions(uid)
        return PresentationAccess(uid,VIEW_ALL in grants,EDIT_ALL in grants,DOWNLOAD_ALL in grants)

    def integer(name):
        value=request.form.get(name,"")
        if not re.fullmatch(r"[1-9][0-9]?",value):raise ValueError("Неверная позиция.")
        return int(value)

    def editor(pid,**kw):
        return redirect(url_for(".edit",pid=pid,**kw),code=303)

    @bp.before_request
    def check():
        actor()
        if request.method=="POST":
            request.max_content_length=(MAX_UPLOAD+65536 if request.endpoint=="clinical_files.upload"
                                        else 512*1024 if request.endpoint=="clinical_files.align_live"
                                        else 128*1024)
            core.require_csrf()

    @bp.after_request
    def headers(response):
        response.headers["Cache-Control"]="private, no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        return response

    @bp.errorhandler(FileNotFoundError)
    def not_found(_):return "Презентация или фотография недоступна.",404

    @bp.errorhandler(AlignmentConflict)
    def conflict(exc):return str(exc),409

    @bp.errorhandler(ValueError)
    def invalid(exc):return "Некорректные данные. "+str(exc),400

    @bp.errorhandler(RuntimeError)
    @bp.errorhandler(OSError)
    def unavailable(_):return "Хранилище презентаций недоступно.",503

    @bp.get("")
    @bp.get("/")
    def index():
        return render_template("clinical_presentations_files.html",projects=store.list(access()),project=None,
                               csrf=core.csrf_token())

    @bp.post("/create")
    def create():
        pid=store.create(actor(),request.form.get("title",""))
        return editor(pid)

    @bp.get("/<pid>")
    def edit(pid):
        rights=access()
        with store.locked(pid,rights) as (_p,obj):
            dates=sorted(obj["stages"])
            d=request.args.get("date","")
            if d not in dates:d=dates[-1] if dates else ""
            other=request.args.get("compare","")
            if other not in dates or other==d:other=""
            slides=project_slides(obj)
            try:slide=int(request.args.get("slide",str(slides[0]["id"])))
            except ValueError:abort(400)
            active=next((x for x in slides if x["id"]==slide),None)
            # Old bookmarks to empty, implicit template slots can still open
            # the case. They cannot silently create or alter any slide.
            if active is None:
                if "slides" not in obj and 1<=slide<=len(GEOMETRY):
                    active=slides[0];slide=active["id"]
                else:abort(400)
            shapes=GEOMETRY[active["type"]-1]
            cells=[]
            for i,shape in enumerate(shapes,1):
                key,_=project_cell(obj,slide,i)
                cells.append({"index":i,"kind":shape.kind,"universal":universal_slot(active["type"],i),"record":obj["stages"].get(d,{}).get("cells",{}).get(key)})
            live=None
            if d and rights.allows(obj["owner_id"],"edit"):
                selected_dates=sorted([d,other] if other else [d])
                photos=[]
                for dt,panel in zip(selected_dates,slide_panels(selected_dates)):
                    for i,shape in enumerate(shapes,1):
                        if shape.kind=="t":continue
                        key,_=project_cell(obj,slide,i)
                        entry=obj["stages"][dt]["cells"].get(key)
                        if entry and "file" in entry:
                            photos.append(dict(date=dt,slide=slide,index=i,box=slot_box(shape,panel),
                                token=alignment_token(entry),asset=entry["sha256"],
                                alignment=entry["alignment"],initial=ALIGN_INITIAL,
                                # This file-backed editor has no recognition result.
                                url=url_for(".photo",pid=pid,date=dt,slide=slide,index=i,asset=entry["sha256"])))
                live=dict(pid=pid,date=d,compare=other,slide=slide,photos=photos,
                          dates=selected_dates,revision=obj["updated"],
                          scope=sha((str(rights.actor_id)+":"+core.csrf_token()).encode()),
                          endpoint=url_for(".align_live",pid=pid),
                          csrf=core.csrf_token(),can_download=rights.allows(obj["owner_id"],"download"),
                          version_base=url_for(".edit",pid=pid)+"/version/")
            return render_template("clinical_presentations_files.html",projects=None,project=obj,pid=pid,
                                   dates=dates,date=d,compare=other,slide=slide,cells=cells,active_slide=active,
                                   slides=slides,max_slides=MAX_SLIDES,
                                   catalogue=[dict(id=i,title=slide_title(i),slots=sum(shape.kind!="t" for shape in shapes))
                                              for i,shapes in enumerate(GEOMETRY,1)],csrf=core.csrf_token(),
                                   live=live,can_edit=rights.allows(obj["owner_id"],"edit"),
                                   can_download=rights.allows(obj["owner_id"],"download"))

    @bp.post("/<pid>/slide")
    def add_slide(pid):
        template=integer("template")
        position=request.form.get("after","")
        if not re.fullmatch(r"0|[1-9][0-9]?",position):raise ValueError("Выберите место вставки.")
        sid=store.add_slide(pid,access(),template,int(position),request.form.get("revision"))
        return editor(pid,date=request.form.get("date",""),compare=request.form.get("compare",""),slide=sid)

    @bp.post("/<pid>/date")
    def add_date(pid):
        d=store.add_date(pid,access(),request.form.get("date",""),request.form.get("label",""))
        return editor(pid,date=d,slide=request.form.get("slide") or None,
                      compare=request.form.get("compare",""))

    @bp.post("/<pid>/photo")
    def upload(pid):
        d=day(request.form.get("date",""));s=integer("slide");i=integer("index")
        photo=request.files.get("photo")
        if photo is None:raise ValueError("Выберите фотографию.")
        raw=photo.stream.read(MAX_UPLOAD+1)
        record=store.put_photo(pid,access(),d,s,i,raw,request.form.get("confirm_still")=="yes")
        del raw
        flash("Фото обработано: %.2f МБ → %.2f МБ."%(record["input_bytes"]/1048576,record["stored_bytes"]/1048576))
        return editor(pid,date=d,slide=s,compare=request.form.get("compare",""))

    @bp.post("/<pid>/text")
    def caption(pid):
        d=day(request.form.get("date",""));s=integer("slide");i=integer("index")
        store.put_text(pid,access(),d,s,i,request.form.get("text",""),font=font)
        return editor(pid,date=d,slide=s,compare=request.form.get("compare",""))

    @bp.post("/<pid>/align")
    def align(pid):
        d=day(request.form.get("date",""));s=integer("slide");i=integer("index")
        if request.form.get("confirm")!="yes":raise ValueError("Подтвердите выравнивание.")
        values=[float(request.form.get(k,"")) for k in ("scale","dx","dy","rotation")]
        expected=request.form.get("token","")
        store.align(pid,access(),d,s,i,*values,expected=expected)
        return editor(pid,date=d,slide=s,compare=request.form.get("compare",""))

    @bp.get("/alignment-editor.js")
    def alignment_editor():
        return send_file(Path(__file__).parent/"align_live.js",mimetype="text/javascript",max_age=0)

    @bp.post("/<pid>/align-live")
    def align_live(pid):
        rights=access()
        try:
            changes=json.loads(request.form.get("changes","[]"))
        except (ValueError,TypeError):
            raise ValueError("Недопустимый список положений.")
        action=request.form.get("action")
        if action not in ("save","export"):raise ValueError("Недопустимое действие.")
        return jsonify(store.apply_live(pid,rights,changes,
            version_dates=selected() if action=="export" else None,
            expected_project=request.form.get("revision"),font=font))

    def selected():
        d=request.values.get("date","");other=request.values.get("compare","")
        return [d,other] if other else [d]

    def payload(raw,mime,attachment=False,name=None):
        r=send_file(io.BytesIO(raw),mimetype=mime,as_attachment=attachment,download_name=name,
                    conditional=False,max_age=0)
        r.headers["Content-Security-Policy"]="default-src 'none'; sandbox"
        return r

    @bp.get("/<pid>/photo/<date>/<int:slide>/<int:index>")
    def photo(pid,date,slide,index):
        raw,mime=store.get_photo(pid,access(),date,slide,index,request.args.get("asset"))
        return payload(raw,mime)

    @bp.get("/<pid>/preview/<int:slide>")
    def preview(pid,slide):
        return payload(store.preview(pid,access(),selected(),slide,font),"image/jpeg")

    @bp.post("/<pid>/save")
    def save(pid):
        record=store.save_version(pid,access(),selected(),font)
        flash("Презентация сохранена: %d слайдов."%len(record["slides"]))
        return editor(pid,date=request.form.get("date",""),compare=request.form.get("compare",""),
                      slide=request.form.get("slide") or None)

    @bp.get("/<pid>/version/<vid>")
    def version(pid,vid):
        raw,mime=store.version(pid,access(),vid)
        return payload(raw,mime,True,"clinical-presentation.pdf")

    @bp.get("/<pid>/version/<vid>/<int:slide>")
    def version_slide(pid,vid,slide):
        raw,mime=store.version(pid,access(),vid,slide)
        return payload(raw,mime)

    app.register_blueprint(bp)
    app.extensions["az_cp_file_site"]=True

    @app.after_request
    def menu(response):
        if request.path=="/" and response.status_code==200 and response.mimetype=="text/html" and allowed():
            html=response.get_data(as_text=True)
            if 'id="az-clinical-menu"' not in html and "</nav>" in html:
                link='<a class="menu-btn active" href="/clinical-presentations/" id="az-clinical-menu">Клинические презентации</a>\n'
                response.set_data(html.replace("</nav>",link+"</nav>",1))
        return response
