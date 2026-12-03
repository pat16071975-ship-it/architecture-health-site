"""Ordinary release checks for the actual file-backed presentation section."""
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image,ImageDraw
from flask import Flask,abort,g,request
from clinical_presentations.file_project import optimize_photo,ProjectStore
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
        @self.app.before_request
        def user():g.user=self.user
        @self.app.get("/")
        def home():return '<nav><a href="/reports/">Отчёты</a></nav>'
        class Core:
            def is_owner(_,u):return bool(u and self.owner and u["id"]==7)
            def explicit_permissions(_,uid):return {"clinical_presentations_create"} if uid in self.clinical_grants else set()
            def csrf_token(_):return "synthetic-csrf"
            def require_csrf(_):
                if request.form.get("csrf")!="synthetic-csrf":abort(403)
        register(self.app,Core(),root=self.root,font=Path(__file__).parent/"assets"/"Montserrat.ttf")
        self.client=self.app.test_client()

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
        old=self.client.get(route+"/version/"+v["id"]).data
        with zipfile.ZipFile(io.BytesIO(old)) as z:
            self.assertIn("02.jpg",z.namelist());self.assertNotIn("01.jpg",z.namelist())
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

    def test_invalid_images_and_paths(self):
        with self.assertRaises(ValueError):optimize_photo(b"<html>not an image</html>")
        store=ProjectStore(self.root)
        with self.assertRaises(FileNotFoundError):store.path("../outside")
        p=store.create(7,"Synthetic")
        with self.assertRaises(FileNotFoundError):
            with store.locked(p,8):pass

if __name__=="__main__":unittest.main()
