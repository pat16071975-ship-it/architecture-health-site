"""Document workflow regression using only invented documents and materials."""
import json
import sqlite3
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import medical_supplies as med
import medical_supplies_daily as daily
import medical_supplies_documents as inbox
import medical_supplies_ocr as ocr
import medical_supplies_receipts as receipts
import medical_supplies_import as stock
from test_medical_supplies_documents import IncomingDocumentTests
from test_medical_supplies_import import fixture as stock_fixture

BASE="/accounting/medical-supplies/incoming/"
RECEIPT=BASE+"1/receipt"
D=Decimal


class ReceiptTests(unittest.TestCase):
    setUp=IncomingDocumentTests.setUp
    client=IncomingDocumentTests.client
    upload=IncomingDocumentTests.upload
    get_doc=IncomingDocumentTests.get_doc
    review=IncomingDocumentTests.review

    def setup_rows(self,rows,*,checked=True,doc_id=1):
        p={"checked":checked,"no_items":not rows,"rows":rows,"review_scope":"goods",
           "words":[],"lines":[],"candidates":[],"extractor_version":ocr.EXTRACTOR_VERSION}
        self.conn.execute("UPDATE med_supply_documents SET fields_json=?,status='reviewed',version=2 WHERE id=?",
            (json.dumps({ocr.KEY:{"page_count":1,"pages":{"1":p}}},ensure_ascii=False),doc_id))
        self.conn.commit()

    def folder(self):
        return self.conn.execute("SELECT id FROM med_supply_folders WHERE name='Анестезия'").fetchone()[0]

    def row(self,name="Новый синтетический материал",**kw):
        return dict(name=name,unit="шт",quantity="2",value="24.50",action="new",
                    item_id=None,folder_id=self.folder(),note="",source_line=None,**{}) | kw

    def form(self,doc_id=1,**kw):
        p=receipts.plan(self.conn,doc_id)
        return dict(csrf="token",version=str(p["doc"]["version"]),plan_token=p["token"],
                    mode="stock" if p["lines"] else "no_stock",
                    confirmed="1",receipt_day="2026-11-25") | kw

    def counts(self):
        return tuple(self.conn.execute("SELECT COUNT(*) FROM "+name).fetchone()[0] for name in (
            "med_supply_documents","med_supply_items","med_supply_daily_items","med_supply_days",
            "med_supply_document_receipts","med_supply_document_receipt_lines","med_supply_document_events"))

    def test_queue_ready_archive_new_items_idempotent_and_manual_movements(self):
        self.assertEqual(self.upload().status_code,303)
        self.assertEqual(receipts.stages(self.conn)[1],"queue")
        original=bytes(self.get_doc()["original_bytes"])
        self.setup_rows([self.row(),self.row(quantity="3",value="37.50")])
        self.assertEqual(receipts.stages(self.conn)[1],"ready")
        before=self.counts()
        c=self.client(2)
        queue=c.get(BASE).get_data(as_text=True)
        self.assertIn("Разобранные — к учёту · 1",queue)
        self.assertNotIn("Комус УПД.pdf",queue)
        self.assertIn("Комус УПД.pdf",c.get(BASE+"?stage=ready").get_data(as_text=True))
        self.assertIn("Ведомость материалов",c.get(RECEIPT).get_data(as_text=True))
        self.assertEqual(self.counts(),before)
        form=self.form()
        with patch.object(daily,"today",return_value=date(2026,12,3)):
            self.assertEqual(c.post(RECEIPT,data=form).status_code,303)
            self.assertEqual(receipts.stages(self.conn)[1],"archive")
            self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM med_supply_items").fetchone()[0],1)
            item=self.conn.execute("SELECT * FROM med_supply_daily_items").fetchone()
            self.assertIsNone(item["import_id"]);self.assertEqual(item["opening_date"],"2026-11-24")
            iid=item["item_id"]
            self.assertEqual(bytes(self.get_doc()["original_bytes"]),original)
            self.assertEqual(self.get_doc()["version"],3)
            after=self.counts()
            self.assertEqual(c.post(RECEIPT,data=form).status_code,303)
            self.assertEqual(self.counts(),after)
            r=daily.snapshot(self.conn,"2026-11")[0]
            self.assertEqual((r["in_total"],r["end"],r["end_value"]),(D(5),D(5),D(62)))
            self.assertFalse(r["complete"])
            self.assertEqual(r["cells"][25]["manual_in_known"],0)
            daily.save_day(self.conn,dict(item_id=str(iid),version="0",day="2026-11-25",
                kind="in",qty="1",value="10.00"),2,{"in"})
            r=daily.snapshot(self.conn,"2026-11")[0]
            self.assertEqual((r["in_total"],r["end"],r["end_value"]),(D(6),D(6),D(72)))
            self.assertEqual(r["cells"][25]["manual_qty_in"],"1")
            daily.save_day(self.conn,dict(item_id=str(iid),version="1",day="2026-11-25",
                kind="out",qty="2",value=""),2,{"out"})
            r=daily.snapshot(self.conn,"2026-11")[0]
            self.assertEqual((r["end"],r["spent"],r["end_value"]),(D(4),D(24),D(48)))
            movement=c.get("/accounting/medical-supplies/?month=2026-11&kind=in").get_data(as_text=True)
            self.assertIn("Новый синтетический материал",movement)
            self.assertIn('data-document-qty="5"',movement)
            self.assertIn("Из документов",movement)
            self.assertIn("Комус УПД.pdf",c.get(BASE+"?stage=archive").get_data(as_text=True))
            self.assertNotIn("Комус УПД.pdf",c.get(BASE+"?stage=ready").get_data(as_text=True))
            self.assertIn("Приход проведён",c.get(RECEIPT).get_data(as_text=True))
            self.assertIn("Приход из документа",c.get("/accounting/medical-supplies/?tab=history").get_data(as_text=True))
            self.assertEqual(self.review(version="3").status_code,409)
            self.assertEqual(c.post(BASE+"1/ocr/save",data={"csrf":"token","version":"3","page":"1"}).status_code,409)
            self.assertEqual(c.post(BASE+"1/ocr/page",data={"csrf":"token","version":"3","page":"1"}).status_code,409)
            self.assertEqual(c.post(BASE+"1/ocr/automatic/apply",data={"csrf":"token","version":"3","page":"1"}).status_code,409)
            self.assertEqual(c.get(BASE+"1/download").data,original)

    def test_existing_item_receipt_preserves_import_opening_and_no_reclassification(self):
        self.upload()
        imp,_=stock.save_import(self.conn,stock_fixture(),"synthetic.xlsx","2026-11-19",2)
        fid=self.folder()
        root=self.conn.execute("SELECT parent_id FROM med_supply_folders WHERE id=?",(fid,)).fetchone()[0]
        iid=daily.assign(self.conn,dict(import_id=str(imp),source_row="4",folder=str(root),subfolder=str(fid),version="0"),2)
        item=dict(self.conn.execute("SELECT * FROM med_supply_items WHERE id=?",(iid,)).fetchone())
        anchor=tuple(self.conn.execute("SELECT * FROM med_supply_daily_items WHERE item_id=?",(iid,)).fetchone())
        self.setup_rows([self.row(name=item["name"],unit=item["unit"],item_id=iid,action="existing",quantity="2",value="100.00")])
        p=receipts.plan(self.conn,1)
        self.assertFalse(p["errors"]);self.assertEqual(p["new_count"],0)
        self.assertEqual(p["lines"][0]["item_id"],iid)
        c=self.client(2)
        before=self.counts()
        with patch.object(daily,"today",return_value=date(2026,12,3)):
            self.assertEqual(c.post(RECEIPT,data=self.form(receipt_day="2026-11-19")).status_code,400)
            self.assertEqual(self.counts(),before)
            self.assertEqual(c.post(RECEIPT,data=self.form()).status_code,303)
            result=daily.snapshot(self.conn,"2026-11")[0]
        self.assertEqual(tuple(self.conn.execute("SELECT * FROM med_supply_daily_items WHERE item_id=?",(iid,)).fetchone()),anchor)
        self.assertEqual((result["end"],result["end_value"]),(D(102),D(14745)))

    def test_permissions_conflict_bad_rows_and_atomic_rollback(self):
        self.upload()
        self.setup_rows([self.row()])
        form=self.form()
        before=self.counts()
        for uid in (3,4,5):
            self.assertEqual(self.client(uid).post(RECEIPT,data=form).status_code,403)
        self.assertEqual(self.client(2,csrf=False).post(RECEIPT,data=form).status_code,400)
        self.assertEqual(self.client(2).post(RECEIPT,data=form|{"confirmed":"0"}).status_code,400)
        self.assertEqual(self.client(2).post(RECEIPT,data=form|{"plan_token":"wrong"}).status_code,409)
        self.assertEqual(self.counts(),before)
        self.conn.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON med_supply_document_events WHEN NEW.action='document_receipt' BEGIN SELECT RAISE(ABORT,'synthetic rollback'); END")
        self.conn.commit()
        with patch.object(daily,"today",return_value=date(2026,12,3)):
            self.assertEqual(self.client(2).post(RECEIPT,data=form).status_code,400)
        self.assertEqual(self.counts(),before)
        self.assertEqual(self.get_doc()["version"],2)
        self.conn.execute("DROP TRIGGER fail_receipt");self.conn.commit()
        self.setup_rows([self.row(action="unresolved")])
        p=receipts.plan(self.conn,1)
        self.assertTrue(p["errors"])
        self.assertEqual(self.client(2).post(RECEIPT,data=self.form(mode="no_stock")).status_code,400)
        self.assertEqual(self.counts(),before)
        self.setup_rows([self.row()],checked=False)
        self.assertEqual(receipts.stages(self.conn)[1],"queue")
        self.assertEqual(self.client(2).get(RECEIPT).status_code,409)

    def test_non_stock_archive_does_not_create_material_or_movement(self):
        self.upload()
        self.setup_rows([self.row(action="skip",note="Услуга, не материал")])
        p=receipts.plan(self.conn,1)
        self.assertEqual((p["lines"],p["skipped"]),([],1))
        self.assertEqual(self.client(5).post(RECEIPT,data=self.form()).status_code,303)
        self.assertEqual(receipts.stages(self.conn)[1],"archive")
        self.assertEqual(receipts.record(self.conn,1)["kind"],"no_stock")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM med_supply_items").fetchone()[0],0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM med_supply_days").fetchone()[0],0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM med_supply_document_receipt_lines").fetchone()[0],0)

    def test_schema_upgrade_preserves_legacy_rows_and_foreign_keys(self):
        # Build the former schema with real imported daily data in a separate
        # fixture, then apply the exact migration used by the installer.
        c=sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("CREATE TABLE users(id INTEGER PRIMARY KEY)")
        c.execute("INSERT INTO users VALUES(2)");c.commit()
        c.executescript(med.SCHEMA);stock.init_schema(c);daily.init_schema(c);inbox.init_schema(c)
        imp,_=stock.save_import(c,stock_fixture(),"synthetic.xlsx","2026-11-19",2)
        folder=c.execute("SELECT id FROM med_supply_folders WHERE name='Аптека'").fetchone()[0]
        iid=daily.assign(c,dict(import_id=str(imp),source_row="4",folder=str(folder),version="0"),2)
        with patch.object(daily,"today",return_value=date(2026,12,3)):
            daily.save_day(c,dict(item_id=str(iid),version="0",day="2026-11-20",kind="in",qty="2",value="10"),2,{"in"})
        old={t:[tuple(r) for r in c.execute("SELECT * FROM "+t)] for t in
             ("med_supply_daily_items","med_supply_days","med_supply_items","med_supply_stock_imports","med_supply_history")}
        receipts.init_schema(c)
        receipts.init_schema(c)
        for t,rows in old.items():self.assertEqual(rows,[tuple(r) for r in c.execute("SELECT * FROM "+t)])
        self.assertEqual(c.execute("PRAGMA foreign_keys").fetchone()[0],1)
        self.assertIsNone(c.execute("PRAGMA foreign_key_check").fetchone())


if __name__=="__main__":unittest.main()
