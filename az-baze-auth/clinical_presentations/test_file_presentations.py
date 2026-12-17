"""Ordinary release checks for the actual file-backed presentation section."""
import io
import json
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import tempfile
import unittest
import zipfile

from PIL import Image,ImageDraw
from flask import Flask,abort,g,request
from clinical_presentations.file_project import optimize_photo,ProjectStore,alignment_token
from clinical_presentations.file_site import register


class PresentationTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.app=Flask(__name__,template_folder=str(Path(__file__).resolve().parents[1]/"templates"))
        self.app.config.update(TESTING=True,SECRET_KEY="synthetic-only")
        self.user={"id":7,"active":1,"must_change_password":0}
        self.owner=True
        self.clinical_grants=set()
        self.extra_grants={}
        @self.app.before_request
        def user():g.user=self.user
        @self.app.get("/")
        def home():return '<nav><a href="/reports/">Отчёты</a></nav>'
        class Core:
            def is_owner(_,u):return bool(u and self.owner and u["id"]==7)
            def explicit_permissions(_,uid):
                return ({"clinical_presentations_create"} if uid in self.clinical_grants else set()) | self.extra_grants.get(uid,set())
            def csrf_token(_):return "synthetic-csrf"
            def require_csrf(_):
                if request.form.get("csrf")!="synthetic-csrf":abort(403)
        register(self.app,Core(),root=self.root,font=Path(__file__).parent/"assets"/"Montserrat.ttf")
        self.client=self.app.test_client()

    def metadata(self,route):
        return self.root/urlparse(route).path.rsplit('/',1)[1]/'presentation.json'

    def add_slide(self,route,template,after=1,date='',compare=''):
        r=self.client.post(route+'/slide',data={'csrf':'synthetic-csrf','template':str(template),
            'after':str(after),'revision':json.loads(self.metadata(route).read_bytes())['updated'],
            'date':date,'compare':compare})
        self.assertEqual(r.status_code,303,r.data)
        return int(parse_qs(urlparse(r.location).query)['slide'][0])

    def photo(self):
        # Invented geometric photograph-like pattern, never patient data.
        im=Image.effect_noise((3200,2400),36).convert("RGB")
        draw=ImageDraw.Draw(im);draw.ellipse((800,600,2400,2200),outline="white",width=24)
        out=io.BytesIO();im.save(out,"JPEG",quality=100,subsampling=0)
        return out.getvalue()

    def test_create_compress_add_dates_and_save(self):
        self.assertIn(b'id="az-clinical-menu"',self.client.get("/").data)
        r=self.client.post("/clinical-presentations/create",data={"title":"Synthetic case","csrf":"synthetic-csrf"})
        self.assertEqual(r.status_code,303)
        route=r.location
        pid=route.rsplit("/",1)[1]
        d="2026-01-15"
        self.assertEqual(self.client.post(route+"/date",data={"date":d,"csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.add_slide(route,2),2)
        raw=self.photo()
        r=self.client.post(route+"/photo",data={"date":d,"slide":"2","index":"1","csrf":"synthetic-csrf",
                         "photo":(io.BytesIO(raw),"input.jpg")},content_type="multipart/form-data")
        self.assertEqual(r.status_code,303)
        project=self.root/pid
        obj=json.loads((project/"presentation.json").read_bytes())
        rec=obj["stages"][d]["cells"]["02-01"]
        self.assertLess(rec["stored_bytes"],len(raw))
        self.assertEqual((rec["width"],rec["height"]),(2560,1920))
        data=(project/rec["file"]).read_bytes()
        self.assertNotEqual(data,raw)
        self.assertFalse(any(f.is_file() and f.read_bytes()==raw for f in project.iterdir()))
        with Image.open(io.BytesIO(data)) as im:self.assertFalse(im.getexif())
        self.assertEqual(self.client.get(route+"?date="+d+"&slide=2").status_code,200)
        preview=self.client.get(route+"/preview/2",query_string={"date":d})
        self.assertEqual(preview.status_code,200)
        with Image.open(io.BytesIO(preview.data)) as im:self.assertEqual(im.size,(1920,1080))
        self.assertEqual(self.client.post(route+"/save",data={"date":d,"csrf":"synthetic-csrf"}).status_code,303)
        obj=json.loads((project/"presentation.json").read_bytes());v=obj["versions"][0]
        self.assertEqual(len(v["slides"]),1)
        response=self.client.get(route+"/version/"+v["id"])
        old=response.data
        self.assertEqual(response.mimetype,"application/pdf")
        self.assertIn("clinical-presentation.pdf",response.headers["Content-Disposition"])
        self.assertIn("no-store",response.headers["Cache-Control"])
        self.assertTrue(old.startswith(b"%PDF-1.4"))
        self.assertIn(b"/Type /Pages /Count 1",old)
        archive=project/("version-"+v["id"]+".zip")
        with zipfile.ZipFile(archive) as z:
            self.assertIn("02.jpg",z.namelist());self.assertNotIn("01.jpg",z.namelist())
            self.assertIn(z.read("02.jpg"),old)
        later="2026-11-15"
        self.client.post(route+"/date",data={"date":later,"csrf":"synthetic-csrf"})
        self.client.post(route+"/photo",data={"date":later,"slide":"2","index":"1","csrf":"synthetic-csrf",
                         "photo":(io.BytesIO(raw),"input.jpg")},content_type="multipart/form-data")
        self.assertEqual(self.client.post(route+"/save",data={"date":later,"compare":d,"csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.get(route+"/version/"+v["id"]).data,old)
        self.assertEqual(self.client.post(route+"/date",data={"date":"2027-01-01"}).status_code,403)
        self.owner=False
        self.assertNotIn(b'az-clinical-menu',self.client.get("/").data)
        for u in ("/clinical-presentations/",route,route+"/version/"+v["id"],route+"/photo/"+d+"/2/1"):
            self.assertEqual(self.client.get(u).status_code,403)
        self.user=None
        self.assertEqual(self.client.get("/clinical-presentations/").status_code,403)

    def test_grant_and_revoke_section_without_sharing_cases(self):
        old=self.client.post("/clinical-presentations/create",data={"title":"Owner case","csrf":"synthetic-csrf"}).location
        self.user={"id":8,"active":1,"must_change_password":0}
        self.owner=False
        self.assertEqual(self.client.get("/clinical-presentations/").status_code,403)
        self.clinical_grants.add(8)
        self.assertIn(b'id="az-clinical-menu"',self.client.get("/").data)
        self.assertEqual(self.client.get("/clinical-presentations/").status_code,200)
        self.assertEqual(self.client.get(old).status_code,404)
        own=self.client.post("/clinical-presentations/create",data={"title":"Staff case","csrf":"synthetic-csrf"})
        self.assertEqual(own.status_code,303)
        self.assertEqual(self.client.get(own.location).status_code,200)
        self.clinical_grants.clear()
        self.assertEqual(self.client.get(own.location).status_code,403)
        self.assertNotIn(b'az-clinical-menu',self.client.get("/").data)

    def test_independent_cross_presentation_capabilities(self):
        day="2026-02-01"
        owner_route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic owner presentation","csrf":"synthetic-csrf"}).location
        self.client.post(owner_route+"/date",data={"date":day,"csrf":"synthetic-csrf"})
        self.add_slide(owner_route,2)
        image=io.BytesIO()
        Image.new("RGB",(640,480),"#286f83").save(image,"PNG")
        raw=image.getvalue()
        self.assertEqual(self.client.post(owner_route+"/photo",data={
            "date":day,"slide":"2","index":"1","csrf":"synthetic-csrf",
            "photo":(io.BytesIO(raw),"input.png")},content_type="multipart/form-data").status_code,303)
        self.assertEqual(self.client.post(owner_route+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        pid=owner_route.rsplit("/",1)[1]
        path=self.root/pid
        obj=json.loads((path/"presentation.json").read_bytes())
        vid=obj["versions"][0]["id"]
        version=owner_route+"/version/"+vid
        old=self.client.get(version).data
        archive_before=(path/("version-"+vid+".zip")).read_bytes()
        self.assertTrue(old.startswith(b"%PDF-1.4"))
        self.user={"id":8,"active":1,"must_change_password":0}
        self.owner=False
        self.clinical_grants.add(8)
        own=self.client.post("/clinical-presentations/create",data={"title":"Synthetic staff case","csrf":"synthetic-csrf"}).location
        self.assertEqual(self.client.post(own+"/date",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.post(own+"/text",data={"date":day,"slide":"1","index":"1","text":"Own caption","csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.post(own+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        own_obj=json.loads((self.root/own.rsplit("/",1)[1]/"presentation.json").read_bytes())
        self.assertEqual(self.client.get(own+"/version/"+own_obj["versions"][0]["id"]).status_code,200)
        for mask in range(8):
            with self.subTest(mask=mask):
                view,edit,download=(bool(mask&1),bool(mask&2),bool(mask&4))
                self.extra_grants[8]={key for key,enabled in (
                    ("clinical_presentations_view_all",view),
                    ("clinical_presentations_edit_all",edit),
                    ("clinical_presentations_download_all",download)) if enabled}
                readable=view or edit or download
                page=self.client.get(owner_route,query_string={"date":day,"slide":"2"})
                self.assertEqual(page.status_code,200 if readable else 404)
                listing=self.client.get("/clinical-presentations/").data
                self.assertEqual(b"Synthetic owner presentation" in listing,readable)
                self.assertIn(b"Synthetic staff case",listing)
                if readable:
                    self.assertEqual(b' name="photo"' in page.data,edit)
                    self.assertEqual("Скачать PDF".encode() in page.data,download)
                self.assertEqual(self.client.get(owner_route+"/photo/"+day+"/2/1").status_code,200 if readable else 404)
                self.assertEqual(self.client.get(owner_route+"/preview/2",query_string={"date":day}).status_code,200 if readable else 404)
                self.assertEqual(self.client.get(version+"/2").status_code,200 if readable else 404)
                self.assertEqual(self.client.get(version).status_code,200 if download else 404)
                before=(path/"presentation.json").read_bytes()
                form={"date":day,"slide":"2","index":"1","csrf":"synthetic-csrf","confirm":"yes",
                      "scale":"1","dx":"0","dy":"0","rotation":"0",
                      "token":alignment_token(json.loads(before)["stages"][day]["cells"]["02-01"])}
                self.assertEqual(self.client.post(owner_route+"/align",data=form).status_code,303 if edit else 404)
                self.assertEqual(self.client.post(owner_route+"/date",data={"date":"2026-03-01","csrf":"synthetic-csrf"}).status_code,303 if edit else 404)
                self.assertEqual(self.client.post(owner_route+"/text",data={"date":day,"slide":"1","index":"1","text":"Shared caption","csrf":"synthetic-csrf"}).status_code,303 if edit else 404)
                self.assertEqual(self.client.post(owner_route+"/photo",data={
                    "date":day,"slide":"2","index":"1","csrf":"synthetic-csrf",
                    "photo":(io.BytesIO(raw),"input.png")},content_type="multipart/form-data").status_code,303 if edit else 404)
                self.assertEqual(self.client.post(owner_route+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303 if edit else 404)
                if not edit:self.assertEqual((path/"presentation.json").read_bytes(),before)
                saved=json.loads((path/"presentation.json").read_bytes())
                self.assertEqual(saved["owner_id"],7)
                self.assertEqual((path/("version-"+vid+".zip")).read_bytes(),archive_before)
                if download:self.assertEqual(self.client.get(version).data,old)
        self.extra_grants[8]={"clinical_presentations_view_all","clinical_presentations_edit_all","clinical_presentations_download_all"}
        self.clinical_grants.clear()
        self.assertEqual(self.client.get(owner_route).status_code,403)
        self.assertEqual(self.client.get(version).status_code,403)

    def test_alignment_step_buttons_preserve_range_and_save(self):
        day="2026-03-15"
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic alignment","csrf":"synthetic-csrf"}).location
        self.client.post(route+"/date",data={"date":day,"csrf":"synthetic-csrf"})
        self.add_slide(route,2)
        image=io.BytesIO()
        Image.new("RGB",(640,480),"#286f83").save(image,"PNG")
        self.assertEqual(self.client.post(route+"/photo",data={
            "date":day,"slide":"2","index":"1","csrf":"synthetic-csrf",
            "photo":(io.BytesIO(image.getvalue()),"input.png")},
            content_type="multipart/form-data").status_code,303)
        response=self.client.get(route,query_string={"date":day,"slide":"2"})
        self.assertEqual(response.status_code,200)
        html=response.data.decode()
        self.assertEqual(html.count('class="align-range"'),4)
        self.assertEqual(html.count('data-step="-1"'),4)
        self.assertEqual(html.count('data-step="1"'),4)
        self.assertEqual(html.count('type="button" aria-label='),8)
        for field,lo,hi,step in (("scale",0.6,1.5,0.0125),("dx",-0.2,0.2,0.005),
                                  ("dy",-0.2,0.2,0.005),("rotation",-12,12,0.25)):
            self.assertIn(f'id="live-{field}" type="range" name="{field}" min="{lo}" max="{hi}" step="{step}"',html)
        data={"date":day,"slide":"2","index":"1","csrf":"synthetic-csrf",
              "scale":"1.0125","dx":"0.005","dy":"-0.005","rotation":"0.25","confirm":"yes",
              "token":alignment_token(json.loads((self.root/route.rsplit("/",1)[1]/"presentation.json").read_bytes())["stages"][day]["cells"]["02-01"])}
        self.assertEqual(self.client.post(route+"/align",data=data).status_code,303)
        obj=json.loads((self.root/route.rsplit("/",1)[1]/"presentation.json").read_bytes())
        self.assertEqual(obj["stages"][day]["cells"]["02-01"]["alignment"],{"scale":1.0125,"dx":0.005,"dy":-0.005,"rotation":0.25})

    def test_live_atomic_save_export_conflict_failure_rights(self):
        d="2026-03-15";route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic race","csrf":"synthetic-csrf"}).location
        self.client.post(route+"/date",data={"date":d,"csrf":"synthetic-csrf"})
        self.add_slide(route,2)
        image=io.BytesIO();Image.new("RGB",(900,1200),"#286f83").save(image,"PNG")
        self.client.post(route+"/photo",data={"date":d,"slide":"2","index":"1","csrf":"synthetic-csrf",
            "photo":(io.BytesIO(image.getvalue()),"input.png")},content_type="multipart/form-data")
        p=self.root/route.rsplit("/",1)[1];meta=p/"presentation.json"
        def obj():return json.loads(meta.read_bytes())
        initial=obj();entry=initial["stages"][d]["cells"]["02-01"];asset=(p/entry["file"]).read_bytes()
        def form(state,revision,token,action="save"):
            return {"csrf":"synthetic-csrf","date":d,"action":action,"revision":revision,
                "changes":json.dumps([{"date":d,"slide":2,"index":1,"token":token,"alignment":state}])}
        a={"scale":1.2,"dx":.12,"dy":-.06,"rotation":5}
        initial_request=form(a,initial["updated"],alignment_token(entry))
        first=self.client.post(route+"/align-live",data=initial_request)
        self.assertEqual(first.status_code,200);ack=first.json
        self.assertEqual(ack["changes"][0]["alignment"],a)
        stale=self.client.post(route+"/align-live",data=initial_request)
        self.assertEqual(stale.status_code,409)
        b={"scale":.8,"dx":-.14,"dy":.08,"rotation":-7}
        bform=form(b,ack["revision"],ack["changes"][0]["token"],"export")
        before=meta.read_bytes()
        from unittest.mock import patch
        with patch("clinical_presentations.file_project.render_page",side_effect=RuntimeError("test failure")):
            self.assertEqual(self.client.post(route+"/align-live",data=bform).status_code,503)
        self.assertEqual(meta.read_bytes(),before)
        self.assertFalse(list(p.glob("version-*.zip")))
        second=self.client.post(route+"/align-live",data=bform)
        self.assertEqual(second.status_code,200);v=second.json["version"]
        self.assertEqual(obj()["stages"][d]["cells"]["02-01"]["alignment"],b)
        self.assertEqual((p/entry["file"]).read_bytes(),asset)
        archive=(p/("version-"+v["id"]+".zip")).read_bytes()
        self.assertEqual(self.client.post(route+"/align-live",data=bform).status_code,409)
        self.assertEqual((p/("version-"+v["id"]+".zip")).read_bytes(),archive)
        self.assertEqual(len(obj()["versions"]),1)
        self.assertEqual(self.client.get(route+"/photo/"+d+"/2/1?asset=wrong").status_code,404)
        self.user={"id":8,"active":1,"must_change_password":0};self.owner=False
        self.clinical_grants.add(8);self.extra_grants[8]={"clinical_presentations_view_all"}
        self.assertEqual(self.client.get(route+"?slide=2").status_code,200)
        self.assertNotIn(b'id="live-model"',self.client.get(route+"?slide=2").data)
        self.assertEqual(self.client.post(route+"/align-live",data=bform).status_code,404)
        self.user=None
        self.assertEqual(self.client.post(route+"/align-live",data=bform).status_code,403)

    def test_owner_automatically_accesses_staff_presentations(self):
        day="2026-03-15"
        self.owner=False
        self.user={"id":8,"active":1,"must_change_password":0}
        self.clinical_grants.add(8)
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic staff case","csrf":"synthetic-csrf"}).location
        self.assertEqual(self.client.post(route+"/date",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.post(route+"/text",data={"date":day,"slide":"1","index":"1","text":"Staff caption","csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.post(route+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        path=self.root/route.rsplit("/",1)[1]
        meta=path/"presentation.json"
        saved=json.loads(meta.read_bytes())
        version=route+"/version/"+saved["versions"][0]["id"]
        old_pdf=self.client.get(version).data
        self.assertTrue(old_pdf.startswith(b"%PDF-1.4"))
        # No explicit grant is added to the owner; existing staff author stays.
        self.user={"id":7,"active":1,"must_change_password":0}
        self.owner=True
        self.assertNotIn(7,self.clinical_grants)
        self.assertNotIn(7,self.extra_grants)
        self.assertIn(b"Synthetic staff case",self.client.get("/clinical-presentations/").data)
        page=self.client.get(route)
        self.assertEqual(page.status_code,200)
        self.assertIn("Скачать PDF".encode(),page.data)
        self.assertEqual(self.client.get(version).data,old_pdf)
        self.assertEqual(self.client.post(route+"/text",data={"date":day,"slide":"1","index":"1","text":"Owner edit","csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(json.loads(meta.read_bytes())["owner_id"],8)
        self.assertEqual(self.client.get(version).data,old_pdf)
        # Another staff member still does not obtain access by default.
        self.user={"id":9,"active":1,"must_change_password":0}
        self.owner=False
        self.clinical_grants.add(9)
        self.assertNotIn(b"Synthetic staff case",self.client.get("/clinical-presentations/").data)
        self.assertEqual(self.client.get(route).status_code,404)
        self.assertEqual(self.client.get(version).status_code,404)
        self.user={"id":7,"active":0,"must_change_password":0}
        self.owner=True
        self.assertEqual(self.client.get(route).status_code,403)
        self.user={"id":7,"active":1,"must_change_password":1}
        self.assertEqual(self.client.get(route).status_code,403)

    def test_pdf_order_and_existing_version_integrity(self):
        day="2026-03-15"
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic PDF","csrf":"synthetic-csrf"}).location
        self.client.post(route+"/date",data={"date":day,"csrf":"synthetic-csrf"})
        self.add_slide(route,2)
        self.add_slide(route,30,after=2)
        # Upload out of order; only filled slides are exported in presentation order.
        for slide,color in ((30,"#347fac"),(2,"#ac7134")):
            image=io.BytesIO()
            Image.new("RGB",(640,480),color).save(image,"PNG")
            self.assertEqual(self.client.post(route+"/photo",data={
                "date":day,"slide":str(slide),"index":"1","csrf":"synthetic-csrf",
                "photo":(io.BytesIO(image.getvalue()),"input.png")},
                content_type="multipart/form-data").status_code,303)
        for index,value in enumerate(("Иванов Иван Иванович","01.01.1990","Первичное обследование"),1):
            self.assertEqual(self.client.post(route+"/text",data={
                "date":day,"slide":"1","index":str(index),"text":value,
                "csrf":"synthetic-csrf"}).status_code,303)
        self.assertEqual(self.client.post(route+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        path=self.root/route.rsplit("/",1)[1]
        meta=path/"presentation.json"
        record=json.loads(meta.read_bytes())["versions"][0]
        self.assertEqual([x["slide"] for x in record["slides"]],[1,2,30])
        archive=path/("version-"+record["id"]+".zip")
        before=(meta.read_bytes(),archive.read_bytes())
        version=route+"/version/"+record["id"]
        response=self.client.get(version)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.mimetype,"application/pdf")
        self.assertIn(b"/Type /Pages /Count 3 /Kids [3 0 R 6 0 R 9 0 R]",response.data)
        self.assertEqual(response.data.count(b"/MediaBox [0 0 960 540]"),3)
        jpeg_offsets=[]
        with zipfile.ZipFile(archive) as z:
            for slide in (1,2,30):
                raw=z.read(f"{slide:02d}.jpg")
                jpeg_offsets.append(response.data.index(raw))
                self.assertEqual(self.client.get(version+"/"+str(slide)).data,raw)
        self.assertEqual(jpeg_offsets,sorted(jpeg_offsets))
        self.assertEqual((meta.read_bytes(),archive.read_bytes()),before)
        # Direct URL must not export corrupted private content.
        archive.write_bytes(before[1]+b"x")
        self.assertEqual(self.client.get(version).status_code,503)

    def test_ordered_slides_insert_repeat_compare_and_pdf(self):
        day,other="2026-03-15","2026-04-15"
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic flexible","csrf":"synthetic-csrf"}).location
        meta=self.metadata(route)
        def obj():return json.loads(meta.read_bytes())
        self.assertEqual(obj()["slides"],[{"id":1,"type":1}])
        self.assertIn("Добавить слайд".encode(),self.client.get(route).data)
        self.assertEqual(self.add_slide(route,2),2)
        self.assertEqual(self.add_slide(route,3,after=2),3)
        for d in (day,other):
            self.assertEqual(self.client.post(route+"/date",data={"date":d,"csrf":"synthetic-csrf"}).status_code,303)
        def upload(sid,d,color):
            image=io.BytesIO();Image.new("RGB",(640,480),color).save(image,"PNG")
            self.assertEqual(self.client.post(route+"/photo",data={"date":d,"slide":str(sid),"index":"1",
                "csrf":"synthetic-csrf","photo":(io.BytesIO(image.getvalue()),"input.png")},
                content_type="multipart/form-data").status_code,303)
        upload(2,day,"red");upload(3,day,"blue");upload(2,other,"green")
        original=obj()["stages"]
        self.assertEqual(self.client.post(route+"/save",data={"date":day,"csrf":"synthetic-csrf"}).status_code,303)
        before=obj()["versions"][0];vid=before["id"]
        archive=meta.parent/("version-"+vid+".zip");saved_zip=archive.read_bytes()
        old_pdf=self.client.get(route+"/version/"+vid).data
        self.assertEqual(self.add_slide(route,2,after=1,date=other,compare=day),31)
        self.assertEqual(self.add_slide(route,7,after=0),7)
        self.assertEqual(self.add_slide(route,6,after=3),6)
        self.assertEqual([x["id"] for x in obj()["slides"]],[7,1,31,2,3,6])
        self.assertEqual(obj()["stages"],original)
        upload(31,day,"yellow");upload(31,other,"orange")
        self.assertEqual(obj()["stages"][day]["cells"]["02-01"],original[day]["cells"]["02-01"])
        self.assertNotEqual(obj()["stages"][day]["cells"]["02-01"]["sha256"],obj()["stages"][day]["cells"]["31-01"]["sha256"])
        page=self.client.get(route,query_string={"date":other,"compare":day,"slide":31})
        self.assertEqual(page.status_code,200)
        self.assertIn("Слайд 03 · Осанка".encode(),page.data)
        self.assertIn(b'id="live-model"',page.data)
        entry=obj()["stages"][other]["cells"]["31-01"]
        state={"scale":1.0125,"dx":0.005,"dy":0,"rotation":0}
        form={"csrf":"synthetic-csrf","action":"export","date":other,"compare":day,
            "revision":obj()["updated"],"changes":json.dumps([{"date":other,"slide":31,"index":1,
            "token":alignment_token(entry),"alignment":state}])}
        result=self.client.post(route+"/align-live",data=form)
        self.assertEqual(result.status_code,200,result.data)
        v=result.json["version"]
        self.assertEqual([x["slide"] for x in v["slides"]],[31,2,3])
        self.assertEqual([x["number"] for x in v["slides"]],[3,4,5])
        self.assertEqual([x["type"] for x in v["slides"]],[2,2,3])
        pdf=self.client.get(route+"/version/"+v["id"]).data
        offsets=[]
        for sid in (31,2,3):
            jpeg=self.client.get(route+"/version/"+v["id"]+"/"+str(sid)).data
            preview=self.client.get(route+"/preview/"+str(sid),query_string={"date":other,"compare":day}).data
            self.assertEqual(jpeg,preview)
            offsets.append(pdf.index(jpeg))
        self.assertEqual(offsets,sorted(offsets))
        self.assertEqual(obj()["stages"][other]["cells"]["31-01"]["alignment"],state)
        self.assertEqual(obj()["stages"][other]["cells"]["02-01"],original[other]["cells"]["02-01"])
        self.assertEqual(self.client.post(route+"/align-live",data=form).status_code,409)
        self.assertEqual(self.client.get(route+"/version/"+vid).data,old_pdf)
        self.assertEqual(archive.read_bytes(),saved_zip)

    def test_slide_insertion_rights_and_stale_revision(self):
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic restricted","csrf":"synthetic-csrf"}).location
        meta=self.metadata(route)
        old=meta.read_bytes()
        form={"csrf":"synthetic-csrf","template":"2","after":"1","revision":json.loads(old)["updated"]}
        self.assertEqual(self.client.post(route+"/slide",data={**form,"csrf":""}).status_code,403)
        for change in ({"template":"0"},{"template":"35"},{"after":"99"},{"revision":"stale"}):
            self.assertEqual(self.client.post(route+"/slide",data={**form,**change}).status_code,
                             409 if "revision" in change else 400)
        self.assertEqual(meta.read_bytes(),old)
        self.user={"id":8,"active":1,"must_change_password":0}
        self.owner=False;self.clinical_grants.add(8);self.extra_grants[8]={"clinical_presentations_view_all"}
        self.assertNotIn("Добавить слайд".encode(),self.client.get(route).data)
        self.assertEqual(self.client.post(route+"/slide",data=form).status_code,404)
        self.assertEqual(meta.read_bytes(),old)
        self.extra_grants[8].add("clinical_presentations_edit_all")
        self.assertEqual(self.client.post(route+"/slide",data=form).status_code,303)
        self.assertEqual(self.client.post(route+"/slide",data=form).status_code,409)
        self.assertEqual([x["id"] for x in json.loads(meta.read_bytes())["slides"]],[1,2])
        self.user=None
        self.assertEqual(self.client.post(route+"/slide",data=form).status_code,403)

    def test_legacy_implicit_layout_preserves_every_date_and_old_version(self):
        # Equivalent legacy metadata: no explicit slide list, old version row shape.
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic legacy","csrf":"synthetic-csrf"}).location
        meta=self.metadata(route)
        for sid in (2,7):
            self.add_slide(route,sid,after=1 if sid==2 else 2)
        for d,sid in (("2026-01-15",2),("2026-06-15",7)):
            self.client.post(route+"/date",data={"date":d,"csrf":"synthetic-csrf"})
            image=io.BytesIO();Image.new("RGB",(640,480),"blue").save(image,"PNG")
            self.assertEqual(self.client.post(route+"/photo",data={"date":d,"slide":str(sid),"index":"1",
                "csrf":"synthetic-csrf","photo":(io.BytesIO(image.getvalue()),"input.png")},
                content_type="multipart/form-data").status_code,303)
        self.assertEqual(self.client.post(route+"/save",data={"date":"2026-01-15","compare":"2026-06-15",
            "csrf":"synthetic-csrf"}).status_code,303)
        obj=json.loads(meta.read_bytes());obj.pop("slides")
        old=obj["versions"][0];old.pop("slide_order_version")
        old["slides"]=[{k:s[k] for k in ("slide","name","sha256")} for s in old["slides"]]
        meta.write_text(json.dumps(obj,ensure_ascii=False))
        before=meta.read_bytes();archive=meta.parent/("version-"+old["id"]+".zip")
        zip_before=archive.read_bytes();pdf_before=self.client.get(route+"/version/"+old["id"]).data
        for sid in (1,2,7):
            self.assertEqual(self.client.get(route,query_string={"slide":sid}).status_code,200)
        self.assertEqual(meta.read_bytes(),before)
        self.assertEqual(self.add_slide(route,2,after=2),31)
        after=json.loads(meta.read_bytes())
        self.assertEqual([x["id"] for x in after["slides"]],[1,2,31,7])
        self.assertEqual(after["stages"],obj["stages"])
        self.assertEqual(after["versions"],obj["versions"])
        self.assertEqual(archive.read_bytes(),zip_before)
        self.assertEqual(self.client.get(route+"/version/"+old["id"]).data,pdf_before)

    def test_passport_centered_text_separated_and_full_length(self):
        from clinical_presentations.file_project import (
            _passport_fields,_passport_text_layout,slide_panels,slot_box,GEOMETRY)
        font=Path(__file__).parent/"assets"/"Montserrat.ttf"
        # Capture actual paint positions, not just the requested font sizes.
        for dates in (["2026-03-15"],["2026-03-15","2026-04-15"]):
            for panel in slide_panels(dates):
                for values in (
                    ("Синтетический Александр Александрович","10 янв 2018",
                     "Функциональная диагностика 12.12.2026"),
                    ("ДлинноеИмя"*15,"Дата рождения "+"Я"*160,"Функциональная диагностика "+"Д"*150)):
                    im=Image.new("RGB",(1920,1080),"white")
                    draw=ImageDraw.Draw(im)
                    calls=[]
                    class RecordingDraw:
                        def __getattr__(self,name):return getattr(draw,name)
                        def text(self,xy,value,**kw):
                            box=draw.textbbox(xy,value,font=kw["font"])
                            calls.append((value,box,kw["font"].size))
                            return draw.text(xy,value,**kw)
                    entries={f"01-{i:02d}":{"text":value} for i,value in enumerate(values,1)}
                    _passport_fields(RecordingDraw(),entries,1,panel,font)
                    px,py,pw,ph=panel
                    photo_x,photo_y,photo_w,photo_h=slot_box(GEOMETRY[0][3],panel)
                    margin=max(8,round(35*pw/1600))
                    left,right=photo_x+photo_w+margin,px+pw-margin
                    center=(left+right)/2
                    last=photo_y
                    for value,box,size in calls:
                        self.assertGreaterEqual(box[0],left-1)
                        self.assertLessEqual(box[2],right+1)
                        self.assertAlmostEqual((box[0]+box[2])/2,center,delta=1)
                        self.assertGreaterEqual(box[1],last)
                        self.assertLessEqual(box[3],photo_y+photo_h)
                        last=box[3]
                    self.assertEqual("".join(x[0].replace(" ","") for x in calls),
                                     "".join(v.replace(" ","") for v in values))
                    if values[1]=="10 янв 2018":
                        date_index=next(i for i,x in enumerate(calls) if x[0]==values[1])
                        self.assertGreater(date_index,0)
                        self.assertGreaterEqual(calls[date_index][1][1]-calls[date_index-1][1][3],round(photo_h*.035)-1)
                        self.assertGreater(calls[date_index+1][1][1],calls[date_index][1][3])
                        self.assertGreaterEqual(calls[date_index+1][2],round(38*pw/1600))
        # Render through the real routes, preserve the saved JPEG/PDF and compare.
        route=self.client.post("/clinical-presentations/create",
            data={"title":"Synthetic passport","csrf":"synthetic-csrf"}).location
        for d in ("2026-03-15","2026-04-15"):
            self.client.post(route+"/date",data={"date":d,"csrf":"synthetic-csrf"})
            for i,value in enumerate(("Синтетический Александр Александрович","10 янв 2018",
                                      "Функциональная диагностика 12.12.2026"),1):
                self.assertEqual(self.client.post(route+"/text",data={"date":d,"slide":"1","index":str(i),
                    "text":value,"csrf":"synthetic-csrf"}).status_code,303)
        fields={"date":"2026-04-15","compare":"2026-03-15"}
        jpeg=self.client.get(route+"/preview/1",query_string=fields).data
        self.assertEqual(self.client.post(route+"/save",data={**fields,"csrf":"synthetic-csrf"}).status_code,303)
        vid=json.loads(self.metadata(route).read_bytes())["versions"][0]["id"]
        self.assertEqual(self.client.get(route+"/version/"+vid+"/1").data,jpeg)
        self.assertIn(jpeg,self.client.get(route+"/version/"+vid).data)

    def test_universal_slides_catalogue_insert_edit_export(self):
        from clinical_presentations.file_project import GEOMETRY,REFERENCE_GEOMETRY,UNIVERSAL_LAYOUTS,slot_box,slide_panels
        self.assertEqual(GEOMETRY[:30],REFERENCE_GEOMETRY)
        date,other="2026-03-15","2026-04-15"
        route=self.client.post("/clinical-presentations/create",
              data={"title":"Synthetic universal","csrf":"synthetic-csrf"}).location
        meta=self.metadata(route)
        def obj():return json.loads(meta.read_bytes())
        def post(path,**values):return self.client.post(route+path,data={"csrf":"synthetic-csrf",**values})
        for d in (date,other):self.assertEqual(post("/date",date=d).status_code,303)
        self.assertEqual(self.add_slide(route,2),2)
        self.assertEqual(self.add_slide(route,2,after=2),31)
        self.assertEqual(post("/text",date=date,slide="1",index="1",text="Original").status_code,303)
        self.assertEqual(post("/save",date=date).status_code,303)
        old=obj()["versions"][0]["id"]
        old_pdf=self.client.get(route+"/version/"+old).data
        old_zip=(meta.parent/("version-"+old+".zip")).read_bytes()
        page=self.client.get(route).data.decode()
        for template in range(31,35):
            self.assertIn(f'<option value="{template}">',page)
        raw=io.BytesIO();Image.new("RGB",(640,480),"#78a1b3").save(raw,"PNG")
        ids=[]
        for template,(np,nt) in UNIVERSAL_LAYOUTS.items():
            shape=GEOMETRY[template-1]
            self.assertEqual([x.kind for x in shape],["t"]+["p"]*np+["t"]*nt)
            for panel in [slide_panels([date])[0],slide_panels([date,other])[0]]:
                boxes=[slot_box(x,panel) for x in shape]
                px,py,pw,ph=panel
                for i,(x,y,w,h) in enumerate(boxes):
                    self.assertTrue(px<=x<x+w<=px+pw and py<=y<y+h<=py+ph)
                    for a,b,c,d in boxes[:i]:
                        self.assertTrue(x+w<=a or a+c<=x or y+h<=b or b+d<=y)
            sid=self.add_slide(route,template,after=ids[-1] if ids else 1,date=date)
            ids.append(sid)
            self.assertNotEqual(sid,31)
            for d in (date,other):
                self.assertEqual(post("/text",date=d,slide=str(sid),index="1",text="Общая подпись").status_code,303)
                for i in range(2,np+2):
                    self.assertEqual(post("/photo",date=d,slide=str(sid),index=str(i),photo=(io.BytesIO(raw.getvalue()),"input.png")).status_code,303)
                for i in range(np+2,np+nt+2):
                    self.assertEqual(post("/text",date=d,slide=str(sid),index=str(i),text="Первая строка\nВторая строка").status_code,303)
            page=self.client.get(route,query_string={"date":date,"compare":other,"slide":sid})
            self.assertEqual(page.status_code,200)
            self.assertEqual(page.data.count("Верхняя подпись".encode()),1)
            self.assertEqual(page.data.count(b'<textarea name="text"'),nt)
            self.assertEqual(post("/text",date=date,slide=str(sid),index="2",text="Not photo").status_code,400)
            if nt:
                self.assertEqual(post("/text",date=date,slide=str(sid),index=str(np+2),text="x"*401).status_code,400)
                self.assertEqual(post("/text",date=date,slide=str(sid),index=str(np+2),text="").status_code,303)
            entry=obj()["stages"][date]["cells"][f"{sid:02d}-02"]
            result=post("/align-live",action="save",date=date,compare=other,revision=obj()["updated"],
                changes=json.dumps([{"date":date,"slide":sid,"index":2,"token":alignment_token(entry),
                    "alignment":{"scale":1.0125,"dx":0.005,"dy":0,"rotation":0}}]))
            self.assertEqual(result.status_code,200,result.data)
        self.assertEqual([v["type"] for v in obj()["slides"]],[1,31,32,33,34,2,2])
        self.assertEqual(post("/save",date=date,compare=other).status_code,303)
        v=obj()["versions"][-1]
        pdf=self.client.get(route+"/version/"+v["id"]).data
        offsets=[]
        for sid in ids:
            jpeg=self.client.get(route+"/version/"+v["id"]+"/"+str(sid)).data
            preview=self.client.get(route+"/preview/"+str(sid),query_string={"date":date,"compare":other}).data
            self.assertEqual(jpeg,preview)
            offsets.append(pdf.index(jpeg))
        self.assertEqual(offsets,sorted(offsets))
        self.assertEqual(self.client.get(route+"/version/"+old).data,old_pdf)
        self.assertEqual((meta.parent/("version-"+old+".zip")).read_bytes(),old_zip)
        self.assertEqual(obj()["slides"][-1],{"id":31,"type":2})

    def test_invalid_images_and_paths(self):
        with self.assertRaises(ValueError):optimize_photo(b"<html>not an image</html>")
        store=ProjectStore(self.root)
        with self.assertRaises(FileNotFoundError):store.path("../outside")
        p=store.create(7,"Synthetic")
        with self.assertRaises(FileNotFoundError):
            with store.locked(p,8):pass

if __name__=="__main__":unittest.main()
