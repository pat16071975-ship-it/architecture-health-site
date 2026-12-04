"""Synthetic wire and storage regression suite. No live credentials or data."""
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import uuid

from flask import Flask
import ident_az_v2 as v2
import ident_az_reports as projection

NOW=datetime(2026,12,4,12,0,tzinfo=timezone.utc)
OBSERVED="2026-12-04T10:00:00.1234567Z"
D="2026-12-02"
DS=list(v2.DATA)
PATIENT="p-"+"a"*64


def ident(n):
    return str(uuid.UUID(int=n))


def encoded(p):
    return json.dumps(p,ensure_ascii=True,separators=(",",":")).encode()


def row(external,data,missing=()):
    return {"external_id":external,"operation":"upsert","source_updated_at":None,
            "source_version":None,"unavailable_fields":sorted(set(missing)|{"source_updated_at","source_version"}),
            "data":data,"tombstone":None}


def service(external="osr:1",day=D,invoice="ord:1",provider="11",
            group=("Зуботехническая лаборатория",),name="Тестовая услуга",amount=90):
    return row(external,{"invoice_id":invoice,"report_date":day,"service_date":None,
       "patient_key":PATIENT,"visit_id":None,"provider_id":provider,"department_id":"branch:1",
       "service_id":"sic:4","service_name":name,"group_path":list(group),"quantity":"1","unit":None,
       "gross_amount":v2.fmt((amount+10)*10**10,10),"discount_amount":"10.0000000000",
       "billed_amount":v2.fmt(amount*10**10,10),
       "line_kind":"lab" if "Зуботехническая лаборатория" in group else "clinical",
       "status":"posted","service_item_id":"5","group_id":"sf:6","group_placement_id":"sfc:7"},
       ["service_date","unit"])


def provider(external="11",name="Тест Врач"):
    return row(external,{"display_name":name,"active":True,"specialty":None,
        "department_ids":None,"source_role":None},["specialty","department_ids","source_role"])


def sample(ds):
    if ds=="service_lines_v1":
        return service()
    if ds=="providers_v1":
        return provider()
    if ds=="departments_v1":
        return row("branch:1",{"name":"Тестовый филиал","parent_id":None,"branch_id":"branch:1","active":None},
                   ["parent_id","active"])
    if ds=="cash_registers_v1":
        return row("kkm:1",{"registration_number":"test-reg","legal_entity_id":None,"name":"Касса",
                   "branch_id":None,"active":None},["legal_entity_id","branch_id","active"])
    if ds=="cash_operations_v1":
        return row("pi:1",{"operation_date":D,"occurred_at":"2026-12-02T03:00:00.0000000Z",
            "operation_kind":"receipt","source_kind":"PaymentsIn","amount":"90.0000000000",
            "due_amount":None,"payment_method":"cash","kkm_id":"kkm:1","kkm_number":"test-serial",
            "legal_entity_id":None,"patient_key":PATIENT,"invoice_id":None,"provider_id":"11",
            "department_id":"branch:1","original_operation_id":None,"status":"posted"},
            ["due_amount","legal_entity_id","invoice_id","original_operation_id"])
    if ds=="service_payment_allocations_v1":
        return row("company:osr:1",{"payment_id":None,"invoice_id":"ord:1","service_line_id":"osr:1",
            "patient_key":PATIENT,"provider_id":"11","group_id":"sf:6","group_path":["Тест"],
            "payment_date":None,"recognition_date":D,"service_date":None,"allocation_kind":"debt_payment",
            "amount":"90.0000000000","source_kind":"OrderServiceRelation","status":"posted","source_status":"3"},
            ["payment_id","payment_date","service_date"])
    return row("10",{"visit_date":D,"patient_key":PATIENT,"provider_id":"11","department_id":"branch:1",
        "visit_kind":"unknown","source_kind":"Receptions","status":"completed",
        "starts_at":"2026-12-02T03:00:00.0000001Z","ends_at":"2026-12-02T03:00:01.0000002Z",
        "actual_seconds":"1.0000001","appointment_id":"10","plan_starts_at":None,"plan_ends_at":None},
        ["visit_kind","plan_starts_at","plan_ends_at"])


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.tokens={d:hashlib.sha256(d.encode()).hexdigest() for d in DS}
        self.sids={d:ident(i+10) for i,d in enumerate(DS)}
        self.reg=v2.Registration({"organization_id":ident(1),"source_id":ident(2),
           "source_timezone":"Asia/Novosibirsk","scope":"whole_source_database",
           "max_store_bytes":64*1024**2,"min_free_bytes":16*1024**2,
           "streams":[{"dataset":d,"stream_id":self.sids[d],
                "token_sha256":v2.sha(self.tokens[d].encode()),"query_sha256":v2.DATASET_HASHES[d]} for d in DS]})
        self.store=v2.Store(self.root/"az-v2.sqlite3",self.reg)
        self.store.initialize()
        app=Flask(__name__);app.config["TESTING"]=True
        v2.register(app,self.store,clock=lambda:NOW)
        self.web=app.test_client()

    def parts(self,ds,groups,seq=1,coverage=None,start=D,end="2026-12-05",observed=OBSERVED):
        coverage=coverage or ("partial_window" if ds in v2.PARTIAL_ONLY else v2.FULL)
        rows=[r for group in groups for r in group]
        unavailable=sorted({x for r in rows for x in r["unavailable_fields"]})
        if coverage=="unavailable":
            unavailable=["source_status"]
        snap=str(uuid.uuid4())
        if ds in v2.DICTIONARIES:
            start=end=None
        return [{"contract_version":2,"dataset":ds,"source_id":self.reg.source,
                 "stream_id":self.sids[ds],"batch_id":str(uuid.uuid4()),"sequence":seq+i,
                 "source_timezone":self.reg.zone_name,"currency":"RUB" if ds in v2.MONEY else None,
                 "date_from":start,"date_to_exclusive":end,"query_started_at":"2026-12-04T09:00:00.0000000Z",
                 "observed_at":observed,"query_sha256":v2.DATASET_HASHES[ds],"scope":"whole_source_database",
                 "coverage":coverage,"snapshot_id":snap,"part_index":i+1,"part_count":len(groups),
                 "schema":{"version":1,"money_scale":10 if ds in v2.MONEY else None,
                           "qty_scale":0 if ds=="service_lines_v1" else 7 if ds=="completed_visits_v1" else None},
                 "rows":g,"control":{"row_count":len(g),"totals":v2.totals(ds,coverage,g),
                     "snapshot_row_count":len(rows),"snapshot_totals":v2.totals(ds,coverage,rows),
                     "unavailable_fields":unavailable}}
                for i,g in enumerate(groups)]

    def send(self,p):
        return self.store.ingest(p["stream_id"],encoded(p),NOW)

    def rejected(self,p,code=None):
        with self.assertRaises(v2.Rejected) as e:
            self.send(p)
        if code:
            self.assertEqual(e.exception.code,code)

    def header(self,ds):
        return {"Authorization":"Bearer "+self.tokens[ds]}

    def http_send(self,p,auth=None):
        return self.web.post(v2.ROUTE+"/batches",base_url="https://az-baze.ru",
                             data=encoded(p),content_type="application/json",
                             headers=self.header(p["dataset"]) if auth is None else auth)

    def test_exact_seven_profiles_and_status_ack(self):
        for ds in DS:
            with self.subTest(ds=ds):
                p=self.parts(ds,[[sample(ds)]])[0]
                r=self.http_send(p)
                self.assertEqual(r.status_code,200,r.json)
                self.assertEqual(set(r.json),set("contract_version dataset source_id stream_id batch_id sequence payload_sha256 accepted_at status".split()))
                self.assertEqual(r.json["payload_sha256"],v2.sha(encoded(p)))
                retry=self.http_send(p)
                self.assertEqual(retry.json["status"],"already_accepted")
                self.assertEqual(retry.json["accepted_at"],r.json["accepted_at"])
                status=self.web.get(v2.ROUTE+"/status",query_string={"stream_id":self.sids[ds]},
                    base_url="https://az-baze.ru",headers=self.header(ds))
                self.assertEqual(status.status_code,200)
                self.assertEqual(set(status.json),set("status dataset source_id stream_id accepted_batches max_sequence last_accepted_at mode last_applied_snapshot_id last_applied_at last_applied_coverage last_error_code".split()))
                self.assertEqual(status.json["max_sequence"],1)
                self.assertEqual(status.json["last_applied_coverage"],None if ds in v2.PARTIAL_ONLY else v2.FULL)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM snapshots").fetchone()[0],7)
            self.assertEqual(c.execute("SELECT count(*) FROM snapshots WHERE applied_at IS NOT NULL").fetchone()[0],4)
        self.assertEqual(self.web.get("/api/ident-bridge/v1/status").status_code,404)

    def test_auth_binding_framing_and_conflicts(self):
        p=self.parts("service_lines_v1",[[service()]])[0]
        self.assertEqual(self.http_send(p,{}).status_code,401)
        self.assertEqual(self.http_send(p,self.header("cash_operations_v1")).status_code,422)
        self.assertEqual(self.web.get(v2.ROUTE+"/status",base_url="https://az-baze.ru",
             query_string={"stream_id":self.sids["cash_operations_v1"]},
             headers=self.header("service_lines_v1")).status_code,401)
        self.assertEqual(self.web.post(v2.ROUTE+"/batches",data=encoded(p),
                         content_type="application/json",headers=self.header("service_lines_v1")).status_code,400)
        bad=copy.deepcopy(p);bad["query_sha256"]="f"*64
        self.rejected(bad,"PACKET_BINDING")
        bad=copy.deepcopy(p);bad["sequence"]=2
        self.rejected(bad,"SEQUENCE_GAP")
        self.send(p)
        bad=copy.deepcopy(p);bad["batch_id"]=str(uuid.uuid4())
        self.rejected(bad,"SEQUENCE_CONFLICT")
        self.assertEqual(self.store.status(p["stream_id"])["accepted_batches"],1)

    def test_multipart_controls_and_partial_never_replace(self):
        ds="service_lines_v1";sid=self.sids[ds]
        p,q=self.parts(ds,[[service()],[service("osr:2","2026-12-03","ord:2")]])
        self.send(p)
        self.assertIsNone(self.store.status(sid)["last_applied_snapshot_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM day_heads").fetchone()[0],0)
        changed=copy.deepcopy(q);changed["control"]["snapshot_totals"]["billed_amount"]="0.0000000000"
        self.rejected(changed,"SNAPSHOT_CONFLICT")
        repeated=copy.deepcopy(q);repeated["rows"][0]["external_id"]="osr:1"
        self.rejected(repeated,"DUPLICATE_ID_OR_BATCH")
        self.send(q)
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],p["snapshot_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM day_heads WHERE full_snapshot_id=?",(p["snapshot_id"],)).fetchone()[0],3)
        part=self.parts(ds,[[service(amount=500)]],seq=3,coverage="partial_window")[0]
        self.send(part)
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],p["snapshot_id"])
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT full_snapshot_id,latest_snapshot_id FROM day_heads WHERE stream_id=? AND day=?",(sid,D)).fetchone()[:],(p["snapshot_id"],part["snapshot_id"]))
        self.assertEqual(self.store.ingest(sid,encoded(q),NOW)["status"],"already_accepted")

    def test_final_snapshot_total_mismatch_rolls_back_last_part(self):
        ds="service_lines_v1";sid=self.sids[ds]
        parts=self.parts(ds,[[service()],[service("osr:2")]])
        for p in parts:
            p["control"]["snapshot_totals"]["billed_amount"]="1.0000000000"
        self.send(parts[0])
        self.rejected(parts[1],"CONTROL_TOTALS")
        self.assertEqual(self.store.status(sid)["max_sequence"],1)
        self.assertIsNone(self.store.status(sid)["last_applied_snapshot_id"])

    def test_correction_moves_id_and_invalidates_old_day(self):
        ds="service_lines_v1";sid=self.sids[ds]
        first=self.parts(ds,[[service()]],start=D,end="2026-12-03")[0]
        self.send(first)
        second=self.parts(ds,[[service(day="2026-12-03")]],seq=2,start="2026-12-03",end="2026-12-04")[0]
        self.send(second)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT invalidated FROM day_heads WHERE stream_id=? AND day=?",(sid,D)).fetchone()[0],1)
        zero=self.parts(ds,[[]],seq=3,start=D,end="2026-12-03")[0]
        self.send(zero)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT invalidated,full_snapshot_id FROM day_heads WHERE stream_id=? AND day=?",(sid,D)).fetchone()[:],(0,zero["snapshot_id"]))

    def test_company_extension_and_partial_only(self):
        ds="service_payment_allocations_v1"
        old=self.parts(ds,[[sample(ds)]])[0]
        self.send(old)
        new=sample(ds);new["data"]["company_id"]="company:42"
        p=self.parts(ds,[[new]],seq=2)[0]
        self.send(p)
        wrong=copy.deepcopy(p);wrong["sequence"]=3;wrong["batch_id"]=str(uuid.uuid4());wrong["snapshot_id"]=str(uuid.uuid4())
        wrong["rows"][0]["data"]["company_id"]="42"
        self.rejected(wrong,"PK_PREFIX")
        for ds in v2.PARTIAL_ONLY:
            bad=self.parts(ds,[[sample(ds)]],coverage=v2.FULL)[0]
            self.rejected(bad,"UNPROVEN_FULL_REPORT")

    def test_exact_precision_and_timestamp(self):
        self.assertEqual(v2.money("1234567890123456789012345678.1234567890",10),
                         12345678901234567890123456781234567890)
        self.assertEqual(v2.fmt(10000001,7),"1.0000001")
        p=self.parts("completed_visits_v1",[[sample("completed_visits_v1")]])[0]
        p["rows"][0]["data"]["actual_seconds"]="1.0000000"
        p["control"]["totals"]=p["control"]["snapshot_totals"]=v2.totals(p["dataset"],p["coverage"],p["rows"])
        self.rejected(p,"VISIT_DURATION")

    def test_unavailable_and_invalid_frames(self):
        ds="service_lines_v1";sid=self.sids[ds]
        p=self.parts(ds,[[]],coverage="unavailable")[0]
        self.send(p)
        self.assertIsNone(self.store.status(sid)["last_applied_snapshot_id"])
        with self.assertRaises(v2.Rejected):
            self.store.ingest(sid,b'{"x":1,"x":2}',NOW)
        with self.assertRaises(v2.Rejected):
            self.store.ingest(sid,b' '* (v2.MAX_PAYLOAD+1),NOW)

    def test_separate_service_projection_keeps_every_manual_day(self):
        ds="service_lines_v1"
        self.send(self.parts("providers_v1",[[provider()]])[0])
        first=service()
        future=service("osr:2","2026-12-03","ord:2",amount=120)
        protected=service("osr:3","2026-12-04","ord:3",amount=500)
        p=self.parts(ds,[[first,future,protected]])[0]
        self.send(p)
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE daily_uploads(data_date TEXT PRIMARY KEY,normalized_json TEXT,services_sha256 TEXT)")
            ref={"data_date":D,"items":[{"date":D,"staff":"Dent A.","invoice":"9876",
                 "group":"Зуботехническая лаборатория","service":"Тестовая услуга","qty":1,"amount":90}],
                 "retail_items":[]}
            manual.execute("INSERT INTO daily_uploads VALUES(?,?,?)",(D,json.dumps(ref),"a"*64))
            manual.execute("INSERT INTO daily_uploads VALUES(?,?,?)",("2026-12-04","{}","b"*64))
            manual.commit()
            original="\n".join(manual.iterdump())
            manual.execute("PRAGMA query_only=ON")
            doctors=[{"date":D,"complete":True,"dentists":{"Dent Doctor":90},"clinicDocs":{}},
                     {"date":"2026-12-04","complete":True,"dentists":{"Dent Doctor":700},"clinicDocs":{}}]
            lab=[{"date":D,"services":90,"orders":1},{"date":"2026-12-04","services":700,"orders":2}]
            policy={"reference_day":D,"reference_snapshot_id":p["snapshot_id"],
                    "manual_services_hash":"a"*64,"activate_from":"2026-12-03","provider_links":{"11":"Dent A."}}
            mappings={"dent":{"Dent A.":"Dent Doctor"},"structure":{},"lab":{}}
            with self.store.connect() as c:
                a,b,meta=projection.merge_services(manual,c,self.store,policy,doctors,lab,mappings,set())
            self.assertEqual(a,[doctors[0],{"date":"2026-12-03","complete":True,"dentists":{"Dent Doctor":120.0},"clinicDocs":{}},doctors[1]])
            self.assertEqual(b,[lab[0],{"date":"2026-12-03","services":120.0,"orders":1},lab[1]])
            self.assertEqual([x["date"] for x in meta["automatic_days"]],["2026-12-03"])
            self.assertEqual(original,"\n".join(manual.iterdump()))
            wrong=copy.deepcopy(policy);wrong["provider_links"]={"11":"Unknown"}
            with self.store.connect() as c, self.assertRaises(v2.Rejected):
                projection.merge_services(manual,c,self.store,wrong,doctors,lab,mappings,set())

    def test_unregistered_https_routes_are_closed(self):
        app=Flask(__name__)
        v2.register(app)
        with patch.object(v2,"configured_store",return_value=None):
            client=app.test_client()
            url=v2.ROUTE+"/status"
            self.assertEqual(client.get(url,base_url="https://az-baze.ru").json,{"error":"UNAUTHORIZED"})
            response=client.get(url,base_url="https://az-baze.ru",headers={"Authorization":"Bearer "+"0"*64})
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json,{"error":"V2_NOT_CONFIGURED"})
            self.assertEqual(client.get(url).status_code,400)

    def test_disabled_projection_leaves_original_payload(self):
        with patch.dict("os.environ",{"AZ_IDENT_V2_CONFIG":"","AZ_IDENT_V2_STORE":""}), patch.object(v2,"DEFAULT_CONFIG",self.root/"absent.json"):
            d=[{"date":D}];l=[{"date":D}]
            a,b,meta=projection.project(None,d,l,{},set())
            self.assertIs(a,d);self.assertIs(b,l);self.assertIsNone(meta)


if __name__=="__main__":
    unittest.main()
