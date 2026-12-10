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
import ident_service_compare as ident_compare

NOW=datetime(2026,12,4,12,0,tzinfo=timezone.utc)
OBSERVED="2026-12-04T10:00:00.1234567Z"
D="2026-12-02"
DS=list(v2.DATASET_HASHES)  # Existing seven production query anchors.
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

    def r2(self, *args, **kwargs):
        packets=self.parts("service_lines_v1",*args,**kwargs)
        for packet in packets:
            packet["query_sha256"]=v2.SERVICE_QUERY_R2
        return packets

    def test_query_revision_preserves_binding_raw_receipts_and_restart(self):
        ds="service_lines_v1";sid=self.sids[ds]
        old=self.parts(ds,[[service()],[service("osr:2")]],coverage="partial_window")
        ack=[self.send(p) for p in old]
        provider_packet=self.parts("providers_v1",[[provider()]])[0]
        provider_ack=self.send(provider_packet)
        with self.store.connect() as c:
            binding=c.execute("SELECT digest FROM binding").fetchone()[0]
            schema=c.execute("SELECT type,name,sql FROM sqlite_master ORDER BY type,name").fetchall()
            schema=[tuple(x) for x in schema]
            before=[tuple(x) for x in c.execute("SELECT * FROM batches ORDER BY stream_id,sequence")]
        updated=self.r2([[service(amount=500)],[service("osr:2",amount=100)]],seq=3)
        first_ack=self.send(updated[0])
        self.assertIsNone(self.store.status(sid)["last_applied_snapshot_id"])
        self.assertEqual(self.store.status(sid)["max_sequence"],3)
        # Reopen the very same SQLite file; no new registration or metadata.
        self.store=v2.Store(self.store.path,self.reg)
        self.assertEqual(self.send(updated[0]),{**first_ack,"status":"already_accepted"})
        self.send(updated[1])
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],updated[0]["snapshot_id"])
        self.assertEqual(self.store.status(sid)["max_sequence"],4)
        for p,a in zip(old,ack):
            self.assertEqual(self.send(p),{**a,"status":"already_accepted"})
        changed=copy.deepcopy(old[0]);changed["batch_id"]=str(uuid.uuid4())
        self.rejected(changed,"SEQUENCE_CONFLICT")
        self.rejected(self.parts(ds,[[service()]],seq=5)[0],"QUERY_REVISION_DOWNGRADE")
        self.assertEqual(self.send(provider_packet),{**provider_ack,"status":"already_accepted"})
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT digest FROM binding").fetchone()[0],binding)
            self.assertEqual([tuple(x) for x in c.execute("SELECT type,name,sql FROM sqlite_master ORDER BY type,name")],schema)
            preserved=[tuple(x) for x in c.execute("SELECT * FROM batches WHERE stream_id!=? OR sequence<=2 ORDER BY stream_id,sequence",(sid,))]
            self.assertEqual(preserved,before)
            self.assertEqual(c.execute("SELECT count(*) FROM snapshots WHERE stream_id=?",(sid,)).fetchone()[0],2)

    def test_query_revision_waits_for_pending_legacy_and_forbids_mixed_parts(self):
        ds="service_lines_v1";sid=self.sids[ds]
        old=self.parts(ds,[[service()],[service("osr:2")]])
        self.send(old[0])
        self.rejected(self.r2([[service()]],seq=2)[0],"PENDING_SNAPSHOT")
        mixed=copy.deepcopy(old[1]);mixed["query_sha256"]=v2.SERVICE_QUERY_R2
        self.rejected(mixed,"SNAPSHOT_CONFLICT")
        self.send(old[1])
        new=self.r2([[service()],[service("osr:2")]],seq=3)
        self.send(new[0])
        mixed=copy.deepcopy(new[1]);mixed["query_sha256"]=v2.DATASET_HASHES[ds]
        self.rejected(mixed,"SNAPSHOT_CONFLICT")
        self.rejected(self.parts(ds,[[service()]],seq=4)[0],"PENDING_SNAPSHOT")
        self.send(new[1])
        self.rejected(self.parts(ds,[[service()]],seq=5)[0],"QUERY_REVISION_DOWNGRADE")
        self.assertEqual(self.store.status(sid)["max_sequence"],4)

    def test_query_revision_partial_locks_revision_not_report_projection(self):
        ds="service_lines_v1";sid=self.sids[ds]
        full=self.parts(ds,[[service()]])[0]
        self.send(full)
        partial=self.r2([[service(amount=200)]],seq=2,coverage="partial_window")[0]
        self.send(partial)
        self.rejected(self.parts(ds,[[service()]],seq=3)[0],"QUERY_REVISION_DOWNGRADE")
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],full["snapshot_id"])
        self.assertEqual(self.store.status(sid)["max_sequence"],2)
        next_full=self.r2([[service(amount=300)]],seq=3)[0]
        self.send(next_full)
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],next_full["snapshot_id"])

    def test_rejected_r2_does_not_consume_sequence_or_transition(self):
        ds="service_lines_v1";sid=self.sids[ds]
        self.send(self.parts(ds,[[service()]])[0])
        invalid=self.r2([[service()]],seq=2)[0]
        invalid["control"]["snapshot_totals"]["billed_amount"]="0.0000000000"
        self.rejected(invalid,"CONTROL_TOTALS")
        self.assertEqual(self.store.status(sid)["max_sequence"],1)
        self.send(self.parts(ds,[[service()]],seq=2)[0])
        self.send(self.r2([[service()]],seq=3)[0])
        self.rejected(self.parts(ds,[[service()]],seq=4)[0],"QUERY_REVISION_DOWNGRADE")

    def test_r2_hash_is_exclusive_to_service_and_registration_anchor_is_unchanged(self):
        for ds in DS:
            if ds=="service_lines_v1":
                continue
            with self.subTest(dataset=ds):
                p=self.parts(ds,[[sample(ds)]])[0]
                p["query_sha256"]=v2.SERVICE_QUERY_R2
                self.rejected(p,"PACKET_BINDING")
        self.assertNotEqual(v2.DATASET_HASHES["service_lines_v1"],v2.SERVICE_QUERY_R2)
        obj={"organization_id":self.reg.org,"source_id":self.reg.source,
             "source_timezone":self.reg.zone_name,"scope":"whole_source_database",
             "max_store_bytes":self.reg.maximum,"min_free_bytes":self.reg.reserve,
             "streams":[dict(s) for s in self.reg.streams.values()]}
        self.assertEqual(v2.Registration(obj).binding,self.reg.binding)
        for stream in obj["streams"]:
            if stream["dataset"]=="service_lines_v1":
                stream["query_sha256"]=v2.SERVICE_QUERY_R2
        with self.assertRaises(v2.Rejected):
            v2.Registration(obj)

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
                 "group":"Зуботехническая лаборатория","service":"Тестовая услуга","qty":1,"amount":130}],
                 "retail_items":[]}
            manual.execute("INSERT INTO daily_uploads VALUES(?,?,?)",(D,json.dumps(ref),"a"*64))
            manual.execute("INSERT INTO daily_uploads VALUES(?,?,?)",("2026-12-04","{}","b"*64))
            manual.commit()
            original="\n".join(manual.iterdump())
            manual.execute("PRAGMA query_only=ON")
            doctors=[{"date":D,"complete":True,"dentists":{"Dent Doctor":130},"clinicDocs":{}},
                     {"date":"2026-12-04","complete":True,"dentists":{"Dent Doctor":700},"clinicDocs":{}}]
            lab=[{"date":D,"services":130,"orders":1},{"date":"2026-12-04","services":700,"orders":2}]
            policy={"comparison_from":D,"activate_from":"2026-12-03",
                    "provider_links":{"11":"Dent A."}}
            mappings={"dent":{"Dent A.":"Dent Doctor"},"structure":{},"lab":{}}
            with self.store.connect() as c:
                a,b,meta=projection.merge_services(manual,c,self.store,policy,doctors,lab,mappings,set())
            self.assertEqual(a,[doctors[0],{"date":"2026-12-03","complete":True,"dentists":{"Dent Doctor":120.0},"clinicDocs":{}},
                                {"date":"2026-12-04","complete":True,"dentists":{"Dent Doctor":500.0},"clinicDocs":{}}])
            self.assertEqual(b,[lab[0],{"date":"2026-12-03","services":120.0,"orders":1},
                                {"date":"2026-12-04","services":500.0,"orders":1}])
            self.assertEqual(meta["service_state"],"automatic_ready")
            self.assertEqual([x["date"] for x in meta["automatic_days"]],["2026-12-03","2026-12-04"])
            self.assertEqual(meta["blocked_days"],[])
            self.assertEqual(meta["comparison_days"][2]["status"],"different")
            self.assertEqual(meta["comparison_days"][2]["manual_control"],"manual_doctor_mismatch")
            self.assertEqual(meta["comparison_days"][2]["reason"],"MANUAL_CONTROL_MISMATCH")
            self.assertEqual([x["date"] for x in meta["comparison_days"]],[D,"2026-12-03","2026-12-04"])
            self.assertEqual(meta["comparison_days"][0]["manual_doctors"],doctors[0])
            self.assertEqual(meta["comparison_days"][0]["automatic_doctors"]["dentists"],{"Dent Doctor":90.0})
            self.assertFalse(meta["comparison_days"][0]["used_in_report"])
            self.assertEqual(meta["comparison_days"][2]["manual_laboratory"],lab[1])
            self.assertEqual(meta["comparison_days"][2]["automatic_doctors"]["dentists"],{"Dent Doctor":500.0})
            self.assertTrue(meta["comparison_days"][2]["used_in_report"])
            self.assertEqual(original,"\n".join(manual.iterdump()))
            # A damaged manual control remains visible but does not stop
            # a valid complete IDENT source from supplying the existing cells.
            with self.store.connect() as c:
                _without_manual, _lab_without_manual, incomplete=projection.merge_services(
                    manual,c,self.store,policy,[],[],mappings,set())
            self.assertEqual(incomplete["comparison_days"][2]["manual_control"],
                             "manual_control_incomplete")
            self.assertNotIn("2026-12-04",incomplete["blocked_days"])
            self.assertIn("2026-12-04",[d["date"] for d in incomplete["automatic_days"]])
            wrong=copy.deepcopy(policy);wrong["provider_links"]={"11":"Unknown"}
            with self.store.connect() as c, self.assertRaises(v2.Rejected):
                projection.merge_services(manual,c,self.store,wrong,doctors,lab,mappings,set())

    def test_manual_service_control_matches_without_requiring_identical_invoice_ids(self):
        manual_doctor={"date":D,"complete":True,"dentists":{"Dent Doctor":90.00},"clinicDocs":{}}
        same_doctor={"date":D,"complete":True,"dentists":{"Dent Doctor":90.0},"clinicDocs":{}}
        manual_lab={"date":D,"services":120.00,"orders":1}
        automatic_lab={"date":D,"services":120.0,"orders":1}
        self.assertEqual(projection._manual_control(manual_doctor,manual_lab,same_doctor,automatic_lab),"matched")
        self.assertEqual(projection._manual_control(None,None,same_doctor,automatic_lab),"no_manual_control")
        self.assertEqual(projection._manual_control(
            manual_doctor,manual_lab,
            dict(same_doctor,dentists={"Dent Doctor":90.01}),automatic_lab),"manual_doctor_mismatch")
        self.assertEqual(projection._manual_control(
            manual_doctor,manual_lab,same_doctor,dict(automatic_lab,orders=2)),
            "manual_lab_control_mismatch")
        self.assertEqual(projection._manual_control(
            dict(manual_doctor,complete=False),None,same_doctor,automatic_lab),
            "manual_doctor_control_incomplete")
        self.assertEqual(projection._manual_control(
            None,dict(manual_lab,services=None),same_doctor,automatic_lab),
            "manual_control_invalid")
        self.assertEqual(projection._manual_control(
            None,None,same_doctor,automatic_lab),"no_manual_control")

    def test_invoice_line_control_catches_equal_total_but_different_service(self):
        maps={"dent":{"Dent A.":"Dent Doctor"},"structure":{},"lab":{}}
        known=projection.approved_names(maps,set())
        base={"date":D,"staff":"Dent A.","invoice":"legacy:9876",
              "group":"Зуботехническая лаборатория",
              "service":"Тестовая услуга","qty":"1","amount":"90.00"}
        invoice={"data_date":D,"items":[base],"retail_items":[]}
        automatic={"data_date":D,
                   "items":[dict(base,invoice="ord:1")],"retail_items":[]}
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE daily_uploads(data_date TEXT PRIMARY KEY,normalized_json TEXT,services_sha256 TEXT)")
            db.execute("INSERT INTO daily_uploads VALUES(?,?,?)",(D,json.dumps(invoice),"a"*64))
            state,detail=projection._manual_line_control(db,D,automatic,known)
            self.assertEqual(state,"matched")
            self.assertEqual((detail["manual_only_bills"],detail["ident_only_bills"]),(0,0))
            self.assertEqual((detail["manual_only_lines"],detail["ident_only_lines"]),([],[]))
            self.assertFalse(detail["truncated"])
            changed={"data_date":D,
                     "items":[dict(base,invoice="ord:1",service="Другая услуга")],
                     "retail_items":[]}
            state,detail=projection._manual_line_control(db,D,changed,known)
            self.assertEqual(state,"manual_lines_mismatch")
            self.assertEqual((detail["manual_only_bills"],detail["ident_only_bills"]),(1,1))
            self.assertEqual(detail["manual_only_lines"][0]["service"],"Тестовая услуга")
            self.assertEqual(detail["ident_only_lines"][0]["service"],"Другая услуга")
            self.assertTrue(all("invoice" not in row and "patient" not in row
                                for row in detail["manual_only_lines"]+detail["ident_only_lines"]))
            # Same pre-approved doctor, but different whitespace/case in XLSX.
            db.execute("UPDATE daily_uploads SET normalized_json=? WHERE data_date=?",
                       (json.dumps({"data_date":D,"items":[
                           dict(base,staff=" DENT   A. ")],"retail_items":[]}),D))
            self.assertEqual(projection._manual_line_control(db,D,automatic,known)[0],"matched")
            db.execute("UPDATE daily_uploads SET normalized_json=? WHERE data_date=?",
                       ("{}",D))
            self.assertEqual(projection._manual_line_control(db,D,automatic,known)[0],
                             "manual_line_control_invalid")

    def test_service_projection_policy_has_no_historical_reference_gate(self):
        value={"activate_from":"2026-12-03","comparison_from":"2026-11-04",
               "provider_links":{"11":"Dent A."}}
        self.assertEqual(projection.policy_value(value),value)
        with self.assertRaises(v2.Rejected):
            projection.policy_value(dict(value,comparison_from="2026-12-04"))
        with self.assertRaises(v2.Rejected):
            projection.policy_value(dict(value,reference_day=D))

    def test_ident_services_comparison_three_outcomes_and_no_patient_data(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        self.send(self.parts("providers_v1",[[provider(name="Dent A.")]])[0])
        self.send(self.parts("service_lines_v1",[[service()]])[0])
        normal={"data_date":D,"items":[{"date":D,"staff":"Dent A.",
             "invoice":"legacy:9876","group":"Зуботехническая лаборатория",
             "service":"Тестовая услуга","qty":1,"amount":90}],
             "retail_items":[]}
        prepared={"filename":"manual.xlsx","dates":[D],
                  "days":{D:{"normalized":normal}}}
        mappings={"dent":{"Dent A.":"Dent Doctor"},"structure":{},"lab":{}}
        with sqlite3.connect(":memory:") as legacy, patch(
            "report_storage._management_doctor_provider_mappings",
            return_value=(mappings,set())
        ):
            ok=ident_compare.compare_prepared(prepared,legacy,self.store)
            self.assertEqual(ok["status"],"identical")
            self.assertEqual(ok["log"]["days"][0]["matched_bills"],1)
            self.assertNotIn("patient_key",json.dumps(ok))
            original="\n".join(legacy.iterdump())
            normal["items"][0].update(amount=130,gross_amount=150,discount_amount=20)
            different=ident_compare.compare_prepared(prepared,legacy,self.store)
            self.assertEqual(different["status"],"different")
            self.assertEqual(different["log"]["days"][0]["classification"],"amount_only")
            self.assertEqual(different["log"]["days"][0]["delta"],"-40.0000000000")
            self.assertEqual(different["log"]["days"][0]["manual_amount"],"130")
            self.assertEqual(different["log"]["days"][0]["ident_amount"],"90.0000000000")
            self.assertNotIn("patient_key",json.dumps(different))
            import base64, io
            from openpyxl import load_workbook
            export=different["download_xlsx"]
            self.assertTrue(export["filename"].endswith(".xlsx"))
            wb=load_workbook(io.BytesIO(base64.b64decode(export["base64"])),data_only=False)
            self.assertEqual(wb.sheetnames,["Итоги по дням","Расхождения","Как читать"])
            self.assertEqual(wb["Итоги по дням"]["I2"].value,-40)
            self.assertEqual(wb["Расхождения"].freeze_panes,"A2")
            self.assertIsNotNone(wb["Расхождения"].auto_filter.ref)
            exported=list(wb["Расхождения"].values)
            manual_row=next(r for r in exported if r[1]=="Ручная выгрузка")
            auto_row=next(r for r in exported if r[1]=="IDENT")
            self.assertEqual((manual_row[8],manual_row[9],manual_row[10],manual_row[11]),(1,150,20,130))
            self.assertEqual((auto_row[9],auto_row[10],auto_row[12]),(100,10,90))
            self.assertIsNone(manual_row[12])
            self.assertIsNone(auto_row[11])
            self.assertNotIn("patient_key",repr(exported))
            wb.close()
            no_data={"filename":"manual.xlsx","dates":["2026-12-01"],
                     "days":{"2026-12-01":{"normalized":normal}}}
            missing=ident_compare.compare_prepared(no_data,legacy,self.store)
            self.assertEqual(missing["status"],"impossible")
            self.assertIn("2026-12-01",missing["reason"])
            self.assertEqual("\n".join(legacy.iterdump()),original)
        healthy=ident_compare.service_health(
            now=datetime(2026,12,4,19,tzinfo=ZoneInfo("Asia/Novosibirsk")),
            store=self.store
        )
        self.assertEqual(healthy["state"],"ok")
        attention=ident_compare.service_health(
            now=datetime(2026,12,5,4,tzinfo=ZoneInfo("Asia/Novosibirsk")),
            store=self.store
        )
        self.assertEqual(attention["state"],"attention")
        self.assertIn("03:00",attention["reason"])

    def test_cash_fact_control_on_verified_reference_totals(self):
        import cash_payments
        # Synthetic rows reproduce the accepted 02.12 aggregate, not actual
        # patient/receipt identities. Registration and serial are distinct.
        regs = []
        for i in (1, 2):
            r = sample("cash_registers_v1")
            r["external_id"] = "kkm:" + str(i)
            r["data"]["registration_number"] = "test-reg-" + str(i)
            regs.append(r)
        self.send(self.parts("cash_registers_v1", [regs])[0])
        receipts = []
        for number, (i, serial, values) in enumerate((
            (1, cash_payments.OOO_KKM, [1000]*20 + [166640]),
            (2, cash_payments.IP_KKM, [1000]*7 + [360350]),
        )):
            for amount in values:
                r = sample("cash_operations_v1")
                r["external_id"] = "pi:" + str(len(receipts)+1)
                r["data"].update(kkm_id="kkm:"+str(i), kkm_number=serial,
                                 amount=v2.fmt(amount*10**10,10))
                receipts.append(r)
        core, n, unknown = projection._cash_fact_candidate(receipts, {"kkm:1","kkm:2"})
        self.assertEqual((n, unknown), (29, 0))
        self.assertEqual(core, {"cashOOO":186640.0,"cashIP":367350.0,"cashTotal":553990.0})
        packets = self.parts("cash_operations_v1", [receipts[:15], receipts[15:]],
                             start=D,end="2026-12-03")
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE cash_receipts_daily(data_date TEXT,payload_json TEXT)")
            manual.execute("INSERT INTO cash_receipts_daily VALUES(?,?)",(D,json.dumps(core)))
            before = list(manual.iterdump())
            self.send(packets[0])
            with self.store.connect() as c:
                self.assertEqual(list(v2.finished_fact_days(c,self.sids["cash_operations_v1"],D)),[])
            self.send(packets[1])
            with self.store.connect() as c:
                result=projection.report_fact_controls(manual,c,self.store,D)["cash"]
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["control"],"matched")
            self.assertEqual(result[0]["coverage"],"partial_window")
            self.assertFalse(result[0]["used_in_report"])
            self.assertEqual(result[0]["confirmed_receipts"],29)
            self.assertNotIn("cashTotal",result[0])
            self.assertEqual(list(manual.iterdump()),before)
            manual.execute("UPDATE cash_receipts_daily SET payload_json=?",
                           (json.dumps(dict(core,cashTotal=553991)),))
            with self.store.connect() as c:
                result=projection.report_fact_controls(manual,c,self.store,D)["cash"]
            self.assertEqual(result[0]["control"],"different")
            self.assertFalse(result[0]["used_in_report"])
        invalid=copy.deepcopy(receipts)
        invalid[0]["data"]["kkm_number"]="unapproved-serial"
        self.assertEqual(projection._cash_fact_candidate(invalid,{"kkm:1","kkm:2"})[2],1)
        self.assertEqual(projection._cash_fact_candidate(receipts,set())[2],29)

    def test_cash_r2_closed_core_projection_without_manual_record(self):
        import cash_payments
        day="2026-12-01"
        end="2026-12-02"
        regs=[]
        for i in (1,2):
            r=sample("cash_registers_v1")
            r["external_id"]="kkm:"+str(i)
            r["data"]["registration_number"]="test-reg-"+str(i)
            regs.append(r)
        self.send(self.parts("cash_registers_v1",[regs])[0])
        receipts=[]
        for i,serial,amounts in ((1,cash_payments.OOO_KKM,[1000]*20+[166640]),
                                 (2,cash_payments.IP_KKM,[1000]*7+[360350])):
            for amount in amounts:
                r=sample("cash_operations_v1")
                r["external_id"]="pi:"+str(len(receipts)+1)
                r["data"].update(operation_date=day,occurred_at=day+"T03:00:00.0000000Z",
                    kkm_id="kkm:"+str(i),kkm_number=serial,amount=v2.fmt(amount*10**10,10))
                receipts.append(r)
        old=self.parts("cash_operations_v1",[receipts],start=day,end=end)[0]
        self.send(old)
        full=self.parts("cash_operations_v1",[receipts],seq=2,coverage=v2.FULL,start=day,end=end)[0]
        self.rejected(full,"UNPROVEN_FULL_REPORT")
        full["query_sha256"]=v2.CASH_QUERY_R2
        self.send(full)
        self.assertEqual(self.send(old)["status"],"already_accepted")
        downgrade=self.parts("cash_operations_v1",[receipts],seq=3,start=day,end=end)[0]
        self.rejected(downgrade,"QUERY_REVISION_DOWNGRADE")
        expected={"date":day,"cashOOO":186640.0,"cashIP":367350.0,"cashTotal":553990.0}
        policy={"activate_from":day}
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE cash_receipts_daily(data_date TEXT,payload_json TEXT)")
            records={}
            before=list(manual.iterdump())
            with self.store.connect() as c:
                out,proof=projection.merge_cash_core(manual,c,self.store,policy,records)
            self.assertEqual(out,{day:expected})
            self.assertTrue(proof[0]["used_in_report"])
            self.assertEqual(records,{})
            self.assertEqual(list(manual.iterdump()),before)
            # MTD mismatch is recorded; valid IDENT cash is primary.
            with self.store.connect() as c:
                out,proof=projection.merge_cash_core(manual,c,self.store,policy,{day:{"cashTotal":1}})
            self.assertEqual(out,{day:expected})
            self.assertEqual(proof[0]["mtd_control"],"different")
            manual.execute("INSERT INTO cash_receipts_daily VALUES(?,?)",(day,json.dumps(expected)))
            with self.store.connect() as c:
                out,proof=projection.merge_cash_core(manual,c,self.store,policy,{day:dict(expected,paidServicesTotal=777)})
            self.assertEqual(out,{day:expected})
            self.assertEqual(proof[0]["control"],"matched")
            manual.execute("UPDATE cash_receipts_daily SET payload_json=?",(json.dumps(dict(expected,cashOOO=186641,cashTotal=553991)),))
            with self.store.connect() as c:
                out,proof=projection.merge_cash_core(manual,c,self.store,policy,{})
            self.assertEqual(out,{day:expected})
            self.assertEqual(proof[0]["control"],"different")
            self.assertTrue(proof[0]["used_in_report"])
        broken=copy.deepcopy(receipts[0])
        broken["data"].update(kkm_id=None,kkm_number=None,operation_kind="unknown",status="unknown")
        broken["unavailable_fields"]+=["kkm_id","kkm_number","operation_kind","status"]
        invalid=self.parts("cash_operations_v1",[[broken]],seq=3,coverage=v2.FULL,start=day,end=end)[0]
        invalid["query_sha256"]=v2.CASH_QUERY_R2
        self.rejected(invalid,"FULL_CASH_CORE")
        open_day=self.parts("cash_operations_v1",[[]],seq=3,coverage=v2.FULL,start="2026-12-04",end="2026-12-05")[0]
        open_day["query_sha256"]=v2.CASH_QUERY_R2
        self.rejected(open_day,"CASH_CLOSED_WINDOW")
        # A current observation remains partial, but is a complete cash
        # numerator as of its actual source time. An archive cannot fill
        # a missing day in the independent automatic MTD projection.
        current="2026-12-04"
        observed_now=NOW
        current_receipt=copy.deepcopy(receipts[0])
        current_receipt["external_id"]="pi:1001"
        current_receipt["data"].update(operation_date=current,occurred_at=current+"T03:00:00.0000000Z")
        open_day=self.parts("cash_operations_v1",[[current_receipt]],seq=3,
            start=current,end="2026-12-05",coverage="partial_window")[0]
        open_day["query_sha256"]=v2.CASH_QUERY_R2
        open_day["control"]["cash_observed_complete"]=True
        self.send(open_day)
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE cash_receipts_daily(data_date TEXT,payload_json TEXT)")
            for missing_day in ("2026-12-02","2026-12-03"):
                manual.execute("INSERT INTO cash_receipts_daily VALUES(?,?)",(missing_day,json.dumps(expected)))
            with self.store.connect() as c:
                out,_=projection.merge_cash_core(manual,c,self.store,policy,{},now=observed_now)
            self.assertNotIn(current,out)
            self.assertEqual(out,{day:expected})
        closed_gap=self.parts("cash_operations_v1",[[]],seq=4,
            start="2026-12-02",end="2026-12-04",coverage=v2.FULL)[0]
        closed_gap["query_sha256"]=v2.CASH_QUERY_R2
        closed_gap["control"]["cash_observed_complete"]=True
        self.send(closed_gap)
        with sqlite3.connect(":memory:") as manual:
            with self.store.connect() as c:
                out,_=projection.merge_cash_core(manual,c,self.store,policy,{},now=observed_now)
                later,_=projection.merge_cash_core(manual,c,self.store,policy,{},
                    now=observed_now+__import__("datetime").timedelta(days=1))
            self.assertEqual(out[current]["cashTotal"],554990)
            self.assertNotIn(current,later)

    def test_cash_r3_bill_reference_is_not_service_allocation(self):
        import cash_payments
        import report_storage as reports
        day,end="2026-12-01","2026-12-02"
        r=sample("cash_registers_v1");r["external_id"]="kkm:1"
        self.send(self.parts("cash_registers_v1",[[r]])[0])
        def receipt(i,amount,count,staff=None):
            r=sample("cash_operations_v1")
            r["external_id"]="pi:"+str(i)
            r["data"].update(operation_date=day,occurred_at=day+"T03:00:00.0000000Z",
                kkm_id="kkm:1",kkm_number=cash_payments.OOO_KKM,
                amount=v2.fmt(amount*10**10,10),invoice_id=None,
                cash_bill_match_count=count,cash_bill_id="ord:"+str(i) if count==1 else None,
                cash_bill_provider_id=staff)
            return r
        rows=[receipt(1,100,1,"1"),receipt(2,200,1,"2"),receipt(3,300,0)]
        p=self.parts("cash_operations_v1",[rows],start=day,end=end,coverage=v2.FULL)[0]
        p["query_sha256"]=v2.CASH_QUERY_R3
        self.send(p)
        mapping={"dent":{"D":"D"},"structure":{"C":"C"},"lab":{}}
        policy={"activate_from":day,"provider_links":{"1":"D","2":"C"}}
        with sqlite3.connect(":memory:") as manual,self.store.connect() as c:
            out,_=projection.merge_cash_core(manual,c,self.store,policy,{},mappings=mapping,ignored=set())
            self.assertEqual(out[day]["cashTotal"],600)
            cash=out[day]["cash_report"]
            self.assertEqual(cash["cashUnallocated"],300)
            self.assertEqual(cash["factMedicine"],300)
            self.assertEqual(cash["dentists"],{"D":100})
            self.assertEqual(cash["clinicDocs"],{"C":200})
            self.assertEqual(reports._historical_paid_cash_by_date(manual,{day:{}},
                {"cash_core_days":list(out.values())},[])[day]["medicine"],300)
        bad=copy.deepcopy(rows);bad[-1]["data"]["cash_bill_match_count"]=2
        q=self.parts("cash_operations_v1",[bad],seq=2,start=day,end=end,coverage=v2.FULL)[0]
        q["query_sha256"]=v2.CASH_QUERY_R3
        self.send(q)
        with sqlite3.connect(":memory:") as manual,self.store.connect() as c:
            out,_=projection.merge_cash_core(manual,c,self.store,policy,{},mappings=mapping,ignored=set())
            self.assertEqual(out[day]["cashTotal"],600)
            self.assertNotIn("cash_report",out[day])

    def test_excel_journal_preserves_untruncated_candidates_and_literal_text(self):
        import io
        from decimal import Decimal
        from openpyxl import load_workbook
        manual=[{"bill":"legacy:"+str(i),"staff":"dent:synthetic","staff_label":"Врач",
                 "group":"группа","group_label":"Группа","service":"=1+1",
                 "service_label":"=1+1","qty":Decimal(1),"amount":Decimal(i+1),
                 "gross":None,"discount":None,"layer":"items"} for i in range(110)]
        state,detail=ident_compare.compare_rows(manual,[],D,"synthetic")
        self.assertEqual(state,"different")
        self.assertTrue(detail["truncated"])
        wb=load_workbook(io.BytesIO(ident_compare.comparison_xlsx(
            "=HYPERLINK(1)",[(detail,manual,[])])),data_only=False)
        sheet=wb["Расхождения"]
        self.assertEqual(sheet.max_row,111)
        self.assertEqual(sheet["H2"].data_type,"s")
        self.assertEqual(sheet["H2"].value,"=1+1")
        self.assertEqual(sheet["P2"].data_type,"s")
        self.assertIsNone(sheet["K2"].value)
        wb.close()

    def test_visit_fact_control_preserves_unknown_classification(self):
        visits=[]
        for i in range(37):
            r=sample("completed_visits_v1")
            r["external_id"]=str(i+100)
            r["data"].update(appointment_id=r["external_id"],
                             starts_at="2026-12-02T03:00:00.0000000Z",
                             ends_at="2026-12-02T03:33:20.0000000Z",
                             actual_seconds="2000.0000000")
            visits.append(r)
        visits[-1]["data"].update(ends_at="2026-12-02T05:52:33.4680000Z",
                                  actual_seconds="10353.4680000")
        facts=projection._visit_fact_candidate(visits,D)
        self.assertEqual(facts["completed"],37)
        self.assertEqual(facts["actual_seconds"],"82353.4680000")
        self.assertEqual(facts["unclassified"],37)
        self.assertIsNone(facts["primary"])
        self.assertIsNone(facts["repeat"])
        # The agreed category arithmetic, not a change to the pinned sender.
        classified=copy.deepcopy(visits)
        for i,r in enumerate(classified):
            r["data"]["visit_kind"]="primary" if i<2 else "consulted" if i<6 else "repeat"
        facts=projection._visit_fact_candidate(classified,D)
        self.assertEqual((facts["primary"],facts["repeat"],facts["unclassified"]),(2,35,0))
        self.send(self.parts("completed_visits_v1",[visits],start=D,end="2026-12-03")[0])
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE daily_uploads(data_date TEXT,normalized_json TEXT)")
            manual.execute("INSERT INTO daily_uploads VALUES(?,?)",
                (D,json.dumps({"overall":{D:{"Первичные":2,"Повторные":31,"Отконсультированные":4}}})))
            before=list(manual.iterdump())
            with self.store.connect() as c:
                result=projection.report_fact_controls(manual,c,self.store,D)["completed_visits"]
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["control"],"total_only_matched")
            self.assertEqual(result[0]["unclassified"],37)
            self.assertFalse(result[0]["used_in_report"])
            self.assertEqual(list(manual.iterdump()),before)
        full=self.parts("completed_visits_v1",[visits],seq=2,coverage=v2.FULL,
                        start=D,end="2026-12-03")[0]
        self.rejected(full,"UNPROVEN_FULL_REPORT")

    def test_visit_r2_classification_full_closed_compatibility_and_read_view(self):
        day="2026-12-01"
        end="2026-12-02"
        visits=[]
        for i in range(37):
            r=sample("completed_visits_v1")
            r["external_id"]=str(i+100)
            r["data"].update(appointment_id=r["external_id"],visit_date=day,
                starts_at=day+"T03:00:00.0000000Z",ends_at=day+"T03:00:01.0000000Z",
                actual_seconds="1.0000000",plan_starts_at=day+"T02:00:00.0000000Z",
                plan_ends_at=day+"T04:00:00.0000000Z",
                visit_kind="primary" if i<2 else "consulted" if i<6 else "repeat")
            r["unavailable_fields"]=[x for x in r["unavailable_fields"]
                if x not in ("visit_kind","plan_starts_at","plan_ends_at")]
            visits.append(r)
        legacy=self.parts("completed_visits_v1",[[sample("completed_visits_v1")]])[0]
        self.send(legacy)
        packet=self.parts("completed_visits_v1",[visits],seq=2,coverage=v2.FULL,start=day,end=end)[0]
        self.rejected(packet,"UNPROVEN_FULL_REPORT")
        packet["query_sha256"]=v2.VISIT_QUERY_R2
        self.send(packet)
        self.assertEqual(self.send(legacy)["status"],"already_accepted")
        downgrade=self.parts("completed_visits_v1",[[sample("completed_visits_v1")]],seq=3)[0]
        self.rejected(downgrade,"QUERY_REVISION_DOWNGRADE")
        self.assertEqual(self.store.status(self.sids["completed_visits_v1"])["last_applied_coverage"],v2.FULL)
        mappings={"dent":{"Dent A.":"Dent Doctor"},"structure":{},"lab":{}}
        policy={"activate_from":day,"provider_links":{"11":"Dent A."}}
        source={day:{"date":day,"cashTotal":900,"primary":0,"repeat":0}}
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE daily_uploads(data_date TEXT,normalized_json TEXT,completed_sha256 TEXT)")
            before=list(manual.iterdump())
            with self.store.connect() as c:
                out, proof=projection.merge_completed_visits(manual,c,self.store,policy,source,mappings,set())
            self.assertEqual((out[day]["primary"],out[day]["repeat"],out[day]["dentRepeat"]),(2,35,35))
            self.assertEqual(out[day]["cashTotal"],900)
            self.assertEqual(source[day]["repeat"],0)
            self.assertEqual(list(manual.iterdump()),before)
            self.assertTrue(proof[0]["used_in_report"])
            # No stored management record: the same applied visit facts
            # produce a count-only MTD view, never a financial zero/record.
            with self.store.connect() as c:
                out, proof=projection.merge_completed_visits(manual,c,self.store,policy,{},mappings,set())
            self.assertEqual(out[day],{"date":day,"primary":2,"repeat":35,
                "dentPrimary":2,"dentRepeat":35,"clinicPrimary":0,"clinicRepeat":0})
            self.assertTrue(proof[0]["used_in_report"])
            records={}
            with patch.object(v2,"configured_store",return_value=self.store), patch.object(
                    v2,"private_config",return_value=policy), patch.dict("os.environ",{"AZ_IDENT_V2_SERVICE_POLICY":"synthetic"}), patch.object(
                    projection,"merge_services",return_value=([],[],{"service_state":"automatic_ready",
                        "comparison_from":day,"automatic_days":[]})):
                _,_,metadata=projection.project(manual,[],[],mappings,set(),records=records)
            self.assertEqual(records,{})
            self.assertEqual(metadata["completed_visit_days"],[out[day]])
            self.assertTrue(metadata["report_fact_controls"]["completed_visits"][0]["used_in_report"])
            self.assertEqual(list(manual.iterdump()),before)
            manual.execute("INSERT INTO daily_uploads VALUES(?,?,?)",
                (day,json.dumps({"overall":{day:{"Первичные":3,"Повторные":31,"Отконсультированные":4}}}),"a"*64))
            with self.store.connect() as c:
                out, proof=projection.merge_completed_visits(manual,c,self.store,policy,source,mappings,set())
            self.assertEqual((out[day]["primary"],out[day]["repeat"]),(2,35))
            self.assertEqual(proof[0]["control"],"different")
            self.assertTrue(proof[0]["used_in_report"])
        unknown=copy.deepcopy(visits[0])
        unknown["data"]["visit_kind"]="unknown"
        unknown["unavailable_fields"].append("visit_kind")
        invalid=self.parts("completed_visits_v1",[[unknown]],seq=3,coverage=v2.FULL,start=day,end=end)[0]
        invalid["query_sha256"]=v2.VISIT_QUERY_R2
        self.rejected(invalid,"FULL_VISIT_EVIDENCE")
        open_day=self.parts("completed_visits_v1",[[]],seq=3,coverage=v2.FULL,start="2026-12-04",end="2026-12-05")[0]
        open_day["query_sha256"]=v2.VISIT_QUERY_R2
        self.rejected(open_day,"VISIT_CLOSED_WINDOW")
        # A complete empty day is real evidence; an absent day is not zero.
        gap=self.parts("completed_visits_v1",[[]],seq=3,coverage=v2.FULL,
                       start="2026-12-03",end="2026-12-04")[0]
        gap["query_sha256"]=v2.VISIT_QUERY_R2
        self.send(gap)
        with sqlite3.connect(":memory:") as manual:
            manual.execute("CREATE TABLE daily_uploads(data_date TEXT,normalized_json TEXT,completed_sha256 TEXT)")
            with self.store.connect() as c:
                out,_=projection.merge_completed_visits(manual,c,self.store,policy,{},mappings,set())
            self.assertEqual(set(out),{day})
            zero=self.parts("completed_visits_v1",[[]],seq=4,coverage=v2.FULL,
                            start="2026-12-02",end="2026-12-03")[0]
            zero["query_sha256"]=v2.VISIT_QUERY_R2
            self.send(zero)
            with self.store.connect() as c:
                out,_=projection.merge_completed_visits(manual,c,self.store,policy,{},mappings,set())
            self.assertEqual(set(out),{day,"2026-12-02","2026-12-03"})
            self.assertEqual(out["2026-12-03"]["repeat"],35)
            partial=self.parts("completed_visits_v1",[[]],seq=5,coverage="partial_window",
                               start="2026-12-03",end="2026-12-04")[0]
            partial["query_sha256"]=v2.VISIT_QUERY_R2
            self.send(partial)
            with self.store.connect() as c:
                out,_=projection.merge_completed_visits(manual,c,self.store,policy,{},mappings,set())
            self.assertNotIn("2026-12-03",out)



    def test_visit_r3_corrected_query_compatibility_and_downgrade(self):
        ds="completed_visits_v1"
        sid=self.sids[ds]
        old=self.parts(ds,[[sample(ds)]])[0]
        self.send(old)
        day="2026-12-01"
        end="2026-12-02"
        visit=sample(ds)
        visit["data"].update(visit_date=day,visit_kind="primary",
            starts_at=day+"T03:00:00.0000000Z",ends_at=day+"T03:00:01.0000000Z",
            actual_seconds="1.0000000",plan_starts_at=day+"T02:00:00.0000000Z",
            plan_ends_at=day+"T04:00:00.0000000Z")
        visit["unavailable_fields"]=[x for x in visit["unavailable_fields"]
            if x not in ("visit_kind","plan_starts_at","plan_ends_at")]
        prior=self.parts(ds,[[visit]],seq=2,coverage=v2.FULL,start=day,end=end)[0]
        prior["query_sha256"]=v2.VISIT_QUERY_R2
        self.send(prior)
        self.rejected(self.parts(ds,[[sample(ds)]],seq=3)[0],"QUERY_REVISION_DOWNGRADE")
        corrected=self.parts(ds,[[visit]],seq=3,coverage=v2.FULL,start=day,end=end)[0]
        corrected["query_sha256"]=v2.VISIT_QUERY_R3
        self.assertEqual(self.send(corrected)["status"],"accepted")
        self.assertEqual(self.send(prior)["status"],"already_accepted")
        self.assertEqual(self.send(old)["status"],"already_accepted")
        self.assertEqual(self.send(corrected)["status"],"already_accepted")
        self.assertEqual(self.store.status(sid)["last_applied_coverage"],v2.FULL)
        self.assertEqual(self.store.status(sid)["last_applied_snapshot_id"],corrected["snapshot_id"])
        downgrade=self.parts(ds,[[visit]],seq=4,coverage=v2.FULL,start=day,end=end)[0]
        downgrade["query_sha256"]=v2.VISIT_QUERY_R2
        self.rejected(downgrade,"QUERY_REVISION_DOWNGRADE")
        self.rejected(self.parts(ds,[[sample(ds)]],seq=4)[0],"QUERY_REVISION_DOWNGRADE")
        unknown=copy.deepcopy(downgrade);unknown["query_sha256"]="a"*64
        self.rejected(unknown,"PACKET_BINDING")
        foreign=self.parts("service_lines_v1",[[service()]])[0]
        foreign["query_sha256"]=v2.VISIT_QUERY_R3
        self.rejected(foreign,"PACKET_BINDING")
        self.assertEqual(self.store.status(sid)["max_sequence"],3)

    def test_invoice_amounts_existing_sources_no_payment_reclassification(self):
        scale=10**10
        a=service("osr:1",D,"ord:1",amount=100)
        b=service("osr:2",D,"ord:1",amount=80)
        c=service("osr:3",D,"ord:2",amount=30)
        payment=sample("service_payment_allocations_v1")
        payment["data"]["amount"]="100.0000000000"
        receipt=sample("cash_operations_v1")
        receipt["data"]["amount"]="90.0000000000"
        invoices,unassigned,outside=projection.invoice_amounts([a,b,c],[payment],[receipt])
        self.assertEqual((invoices["ord:1"]["billed"],invoices["ord:1"]["paid"],
            invoices["ord:1"]["remaining_after_identified"]),(180*scale,100*scale,80*scale))
        self.assertEqual(invoices["ord:2"]["remaining_after_identified"],30*scale)
        self.assertEqual((unassigned,outside),(90*scale,0))
        # A payment made after the original bill is still applied to that
        # exact linked invoice, with no change of the original bill date.
        later=copy.deepcopy(payment);later["data"]["recognition_date"]="2026-12-04"
        bills,_,_=projection.invoice_amounts([a,b,c],[later],[])
        self.assertEqual(bills["ord:1"]["paid"],100*scale)
        # No payment is invented from the same amount, patient or provider.
        receipt["data"]["amount"]="180.0000000000"
        bills,unassigned,_=projection.invoice_amounts([a,b,c],[],[receipt])
        self.assertEqual(bills["ord:1"]["paid"],0)
        self.assertEqual(unassigned,180*scale)
        # Explicit invoice evidence, if supplied by a future source, can use
        # the same arithmetic for partial payments, corrections and advances.
        direct=copy.deepcopy(receipt);direct["data"].update(invoice_id="ord:1",amount="50.0000000000")
        bills,_,_=projection.invoice_amounts([a,b,c],[later],[direct])
        self.assertEqual(bills["ord:1"]["remaining_after_identified"],30*scale)
        correction=copy.deepcopy(direct);correction["external_id"]="pi:2"
        correction["data"]["amount"]="-10.0000000000"
        bills,_,_=projection.invoice_amounts([a,b,c],[later],[direct,correction])
        self.assertEqual(bills["ord:1"]["remaining_after_identified"],40*scale)
        direct["data"]["amount"]="100.0000000000"
        bills,_,_=projection.invoice_amounts([a,b,c],[later],[direct])
        self.assertEqual((bills["ord:1"]["remaining_after_identified"],bills["ord:1"]["overpaid"]),
                         (-20*scale,20*scale))
        with self.assertRaises(v2.Rejected):
            projection.invoice_amounts([a,b,c],[later,later],[])
        wrong=copy.deepcopy(later);wrong["data"]["invoice_id"]="ord:2"
        with self.assertRaises(v2.Rejected):
            projection.invoice_amounts([a,b,c],[wrong],[])

    def test_invoice_amounts_project_uses_automatic_bills_without_manual_match(self):
        start="2026-12-01"
        end="2026-12-03"
        a=service("osr:1",start,"ord:1",amount=100)
        b=service("osr:2",D,"ord:2",amount=80)
        self.send(self.parts("service_lines_v1",[[a,b]],start=start,end=end)[0])
        allocation=sample("service_payment_allocations_v1")
        allocation["data"]["amount"]="90.0000000000"
        self.send(self.parts("service_payment_allocations_v1",[[allocation]],start=start,end=end)[0])
        receipt=sample("cash_operations_v1")
        self.send(self.parts("cash_operations_v1",[[receipt]],start=start,end=end)[0])
        source={D:{"date":D,"serviceBilled":999,"serviceDebtClosing":123,"paidServicesTotal":456}}
        with self.store.connect() as c:
            meta=projection.project_invoice_amounts(c,self.store,{"activate_from":start},source)
        self.assertEqual(meta["coverage"],"partial")
        self.assertEqual(source[D]["serviceBilled"],180.0)
        self.assertEqual((source[D]["serviceDebtClosing"],source[D]["paidServicesTotal"]),(123,456))
        self.assertEqual(meta["days"][0]["identified_paid"],"90.0000000000")
        self.assertEqual(meta["days"][0]["remaining_after_identified"],"10.0000000000")
        self.assertEqual(meta["days"][1]["identified_paid"],"0.0000000000")
        self.assertEqual(meta["days"][1]["manual_billed_control"],"different")
        self.assertTrue(meta["days"][1]["used_in_report"])
        self.assertEqual(meta["unassigned_cash_net"],"90.0000000000")
        self.assertNotIn(PATIENT,json.dumps(meta))
        self.assertNotIn("ord:1",json.dumps(meta))

    def test_billed_core_is_independent_of_partial_paid_report(self):
        start="2026-12-01"
        end="2026-12-03"
        a=service("osr:1",start,"ord:1",amount=100)
        b=service("osr:2",D,"ord:2",amount=445580)
        self.send(self.parts("service_lines_v1",[[a,b]],start=start,end=end)[0])
        self.send(self.parts("service_payment_allocations_v1",[[sample("service_payment_allocations_v1")]],start=start,end=end)[0])
        policy={"activate_from":start}
        with self.store.connect() as c:
            result=projection.project_billed_core(c,self.store,policy)
        self.assertEqual([(r["date"],r["billedTotal"]) for r in result],
                         [(start,100.0),(D,445680.0)])
        self.assertTrue(all(set(r)=={"date","billedTotal","observed_at"} for r in result))
        self.send(self.parts("service_lines_v1",[[]],seq=2,coverage="partial_window",
                             start=D,end=end)[0])
        with self.store.connect() as c:
            self.assertEqual(projection.project_billed_core(c,self.store,policy),result)
        with self.store.connect(False) as c:
            c.execute("UPDATE day_heads SET invalidated=1 WHERE stream_id=? AND day=?",
                (self.sids["service_lines_v1"],start))
            c.commit()
        with self.store.connect() as c:
            self.assertEqual(projection.project_billed_core(c,self.store,policy),[])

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

    def test_automatic_payer_inputs_reuse_old_date_rule_without_inventing_membership(self):
        maps={"dent":{"Dent":"Dent"},"structure":{"Clinic":"Clinic"},"lab":{}}
        known=projection.approved_names(maps,set())
        links={"11":"Dent","12":"Clinic"}
        pay=sample("cash_operations_v1")
        pay["data"]["provider_id"]=None
        cash2=copy.deepcopy(pay)
        cash2["external_id"]="pi:2"
        cash2["data"]["operation_date"]="2026-12-03"
        pay3=copy.deepcopy(pay)
        pay3["external_id"]="pi:3"
        pay3["data"]["amount"]="-10.0000000000"
        pay3["data"]["patient_key"]="p-"+"b"*64
        line=service(group=("Стоматология",))
        line["data"]["visit_id"]="10"
        visit=sample("completed_visits_v1")
        visit["data"]["visit_date"]="2026-12-04"
        line2=service(external="osr:2",provider="12",group=("Структура",))
        line2["data"]["service_date"]="2026-12-05"
        other=service(external="osr:3",provider="12",group=("Структура",))
        other["data"]["patient_key"]="p-"+"c"*64
        cash,dates,candidates=projection.automatic_paid_inputs(
            [pay,cash2,pay3],[line,line2,other],[visit],links,known)
        self.assertEqual(set(cash["all"]),{PATIENT})
        self.assertEqual(cash["dent"],{})
        self.assertEqual(cash["structure"],{})
        self.assertEqual(dates["dent"][PATIENT],{"2026-12-04"})
        self.assertEqual(projection.paid_patient_day(PATIENT,"dent",cash,dates),"2026-12-04")
        self.assertEqual(projection.paid_patient_day(PATIENT,"structure",cash,dates),"2026-12-05")
        self.assertEqual(candidates["structure"],{PATIENT,"p-"+"c"*64})
        # The source adapter has no paid membership or money allocation output.
        self.assertIsNone(projection.paid_patient_day("p-"+"c"*64,"structure",cash,dates))

    def test_automatic_payer_input_control_does_not_promote_partial_or_company_only(self):
        class FakeStore:
            class Reg:
                streams={"cash":{"dataset":"cash_operations_v1"},
                         "services":{"dataset":"service_lines_v1"},
                         "visits":{"dataset":"completed_visits_v1"}}
            reg=Reg()
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("CREATE TABLE day_heads(day,stream_id,invalidated,full_snapshot_id,latest_snapshot_id)")
        for sid in ("cash","services","visits"):
            conn.execute("INSERT INTO day_heads VALUES(?,?,0,'one','one')",(D,sid))
        line=service(group=("Стоматология",))
        line["data"]["service_date"]=D
        def facts(c,sid,start):
            rows={"cash":[sample("cash_operations_v1")],"services":[line],
                  "visits":[sample("completed_visits_v1")]}[sid]
            return [(D,"partial_window" if sid=="visits" else v2.FULL,OBSERVED,
                     None if sid=="visits" else OBSERVED,rows)]
        with patch.object(v2,"finished_fact_days",side_effect=facts):
            result=projection.project_automatic_paid_inputs(conn,FakeStore(),
                {"activate_from":"2026-12-01","provider_links":{"11":"Dent"}},
                {"dent":{"Dent":"Dent"},"structure":{},"lab":{}},set())
        self.assertEqual(result["state"],"inputs_connected")
        self.assertEqual(result["membership"],"unavailable")
        self.assertEqual(result["months"][0]["positive_cash_patients"],1)
        self.assertEqual(result["months"][0]["cash_and_service_candidates"],1)
        self.assertEqual(result["months"][0]["full_days"]["completed_visits_v1"],0)
        self.assertFalse(result["months"][0]["used_in_report"])
        self.assertNotIn(PATIENT,json.dumps(result))

    def test_confirmed_q08_exact_period_membership_no_double_count(self):
        maps={"dent":{"Dent":"Dent"},"structure":{"Clinic":"Clinic"},"lab":{"Lab":"Lab"}}
        links={"11":"Dent","12":"Clinic","13":"Lab"}
        first,end="2026-12-01","2026-12-07"
        def q08(external,level,provider,patient,paid):
            return row(external,{"period_from":first,"period_to_exclusive":end,
                "level":level,"provider_id":provider,"patient_key":patient,"group_id":None,
                "opening":"0","billed":paid,"paid":paid,"closing":"0","evidence_complete":True})
        other="p-"+"b"*64
        negative="p-"+"c"*64
        rows=[q08("total","total",None,None,"250"),
              q08("provider","provider","11",None,"100"),
              q08("d1","patient_provider","11",PATIENT,"100"),
              q08("s1","patient_provider","12",PATIENT,"50"),
              q08("s2","patient_provider","12",other,"30"),
              q08("s3","patient_provider","12",negative,"-10"),
              q08("l1","patient_provider","13",other,"80")]
        result=projection.normalize_paid_period_membership(rows,first,end,links,maps,set())
        self.assertEqual((result["from"],result["to"]),(first,"2026-12-06"))
        self.assertEqual(result["payload"]["paid_patients"],
                         {"Dent":[PATIENT],"Clinic":[PATIENT,other],"Lab":[other]})
        for bad in ([rows[0],rows[1]],rows+[copy.deepcopy(rows[2])]):
            with self.assertRaises(v2.Rejected):
                projection.normalize_paid_period_membership(bad,first,end,links,maps,set())
        incomplete=copy.deepcopy(rows)
        incomplete[3]["data"]["evidence_complete"]=False
        with self.assertRaises(v2.Rejected):
            projection.normalize_paid_period_membership(incomplete,first,end,links,maps,set())
        class PeriodStore:
            class Reg:
                streams={"period":{"dataset":"paid_services_period_v1"}}
                zone=v2.ZoneInfo("Asia/Novosibirsk")
            reg=Reg()
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(v2.SCHEMA)
        closed_observed=end+"T01:00:00.0000000Z"
        db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("period","full","paid_services_period_v1",1,1,first,end,closed_observed,closed_observed,
             v2.FULL,len(rows),"{}",closed_observed))
        db.executemany("INSERT INTO snapshot_rows VALUES(?,?,?,?,?)",
            [("period","full",r["external_id"],first,json.dumps(r)) for r in rows])
        policy={"activate_from":first,"provider_links":links}
        self.assertEqual(projection.confirmed_paid_periods(db,PeriodStore(),policy,maps,set()),[result])
        self.assertEqual(projection.confirmed_paid_periods(db,self.store,policy,maps,set()),[])
        db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("period","partial","paid_services_period_v1",2,2,first,end,closed_observed,closed_observed,
             "partial_window",0,"{}",None))
        self.assertEqual(projection.confirmed_paid_periods(db,PeriodStore(),policy,maps,set()),[])

    def test_q08_wire_to_existing_period_adapter_no_fake_source(self):
        ds=v2.PAID_PERIOD_DATASET
        self.assertEqual(v2.PAID_PERIOD_QUERY_HASHES,frozenset({v2.PAID_PERIOD_CANDIDATE_QUERY,v2.PAID_PERIOD_DIRECTION_QUERY,v2.PAID_PERIOD_ADVANCE_TRANSFER_QUERY,v2.PAID_PERIOD_CORRECTIONS_QUERY}))
        query=v2.sha(b"synthetic Q08 test fixture; not a production SQL query")
        sid=ident(100)
        token=hashlib.sha256(b"synthetic Q08 token").hexdigest()
        cfg={"organization_id":self.reg.org,"source_id":self.reg.source,
             "source_timezone":self.reg.zone_name,"scope":"whole_source_database",
             "max_store_bytes":64*1024**2,"min_free_bytes":16*1024**2,
             "streams":[{"dataset":ds,"stream_id":sid,"token_sha256":v2.sha(token.encode()),
                         "query_sha256":query}]}
        with self.assertRaises(v2.Rejected) as rejected:
            v2.Registration(cfg)
        self.assertEqual(rejected.exception.code,"STREAM_BINDING")
        # A synthetic complete source is confined to this test. The actual
        # candidate query can never claim full coverage.
        with patch.object(v2,"PAID_PERIOD_QUERY_HASHES",frozenset({query})):
            reg=v2.Registration(cfg)
            store=v2.Store(self.root/"q08-test.sqlite3",reg)
            store.initialize()
            app=Flask(__name__);app.config["TESTING"]=True
            v2.register(app,store,clock=lambda:NOW)
            client=app.test_client()
            first,end="2026-12-01","2026-12-04"
            other="p-"+"b"*64
            def item(key,level,provider,patient,paid):
                return row(key,{"period_from":first,"period_to_exclusive":end,
                    "level":level,"provider_id":provider,"patient_key":patient,"group_id":None,
                    "opening":"0","billed":paid,"paid":paid,"closing":"0",
                    "evidence_complete":True})
            total=item("total","total",None,None,"180")
            d1=item("d1","patient_provider","11",PATIENT,"100")
            d2=item("d2","patient_provider","12",PATIENT,"50")
            d3=item("d3","patient_provider","12",other,"30")
            def packets(groups,seq=1,coverage=v2.FULL,observed=OBSERVED):
                allrows=[r for group in groups for r in group]
                snap=str(uuid.uuid4())
                return [{"contract_version":2,"dataset":ds,"source_id":reg.source,
                    "stream_id":sid,"batch_id":str(uuid.uuid4()),"sequence":seq+i,
                    "source_timezone":reg.zone_name,"currency":"RUB",
                    "date_from":first,"date_to_exclusive":end,"query_started_at":"2026-12-04T09:00:00.0000000Z",
                    "observed_at":observed,"query_sha256":query,"scope":"whole_source_database",
                    "coverage":coverage,"snapshot_id":snap,"part_index":i+1,"part_count":len(groups),
                    "schema":{"version":1,"money_scale":10,"qty_scale":None},
                    "rows":group,"control":{"row_count":len(group),"totals":v2.totals(ds,coverage,group),
                        "snapshot_row_count":len(allrows),"snapshot_totals":v2.totals(ds,coverage,allrows),
                        "unavailable_fields":["source_updated_at","source_version"]}}
                    for i,group in enumerate(groups)]
            def send(p,auth=token):
                return client.post(v2.ROUTE+"/batches",base_url="https://az-baze.ru",
                    data=encoded(p),content_type="application/json",
                    headers={"Authorization":"Bearer "+auth})
            policy={"activate_from":first,"provider_links":{"11":"Dent","12":"Clinic"}}
            maps={"dent":{"Dent":"Dent"},"structure":{"Clinic":"Clinic"},"lab":{}}
            def periods():
                with store.connect() as c:
                    return projection.confirmed_paid_periods(c,store,policy,maps,set())
            full=packets([[total],[d1,d2,d3]])
            self.assertEqual(send(full[0],self.tokens["service_lines_v1"]).status_code,401)
            self.assertEqual(send(full[0]).status_code,200)
            self.assertEqual(periods(),[])  # not applied until all parts
            self.assertEqual(send(full[1]).status_code,200)
            self.assertEqual(send(full[1]).json["status"],"already_accepted")
            source=periods()
            self.assertEqual(len(source),1)
            self.assertEqual(source[0]["to"],"2026-12-03")
            self.assertEqual(source[0]["payload"]["paid_patients"],{"Dent":[PATIENT],"Clinic":[PATIENT,other]})
            self.assertEqual(full[0]["control"]["snapshot_totals"]["paid"],"180.0000000000")
            self.assertIsNone(full[1]["control"]["totals"]["paid"])
            with store.connect() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM day_heads").fetchone()[0],0)
            bad=packets([[total,d1,d2,dict(d2,external_id="duplicated-pair")]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_DUPLICATE")
            bad=packets([[total]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_MEMBERSHIP_UNAVAILABLE")
            wrong=copy.deepcopy(d3);wrong["data"]["evidence_complete"]=False
            bad=packets([[total,d1,wrong]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_EVIDENCE")
            partial=packets([[total,d1]],seq=3,coverage="partial_window")[0]
            self.assertEqual(send(partial).status_code,200)
            self.assertEqual(periods(),[])  # latest partial must not become full

    def test_q08_independent_store_and_existing_routes(self):
        ds=v2.PAID_PERIOD_DATASET
        self.assertEqual(v2.PAID_PERIOD_QUERY_HASHES,frozenset({v2.PAID_PERIOD_CANDIDATE_QUERY,v2.PAID_PERIOD_DIRECTION_QUERY,v2.PAID_PERIOD_ADVANCE_TRANSFER_QUERY,v2.PAID_PERIOD_CORRECTIONS_QUERY}))
        query=v2.sha(b"synthetic Q08 test fixture; not a production SQL query")
        sid=ident(100)
        token=hashlib.sha256(b"synthetic Q08 token").hexdigest()
        cfg={"organization_id":self.reg.org,"source_id":self.reg.source,
             "source_timezone":self.reg.zone_name,"scope":"whole_source_database",
             "max_store_bytes":64*1024**2,"min_free_bytes":16*1024**2,
             "streams":[{"dataset":ds,"stream_id":sid,"token_sha256":v2.sha(token.encode()),
                         "query_sha256":query}]}
        with self.assertRaises(v2.Rejected) as rejected:
            v2.Registration(cfg)
        self.assertEqual(rejected.exception.code,"STREAM_BINDING")
        # A synthetic complete source is confined to this test. The actual
        # candidate query can never claim full coverage.
        with patch.object(v2,"PAID_PERIOD_QUERY_HASHES",frozenset({query})):
            reg=v2.Registration(cfg)
            store=v2.Store(self.root/"q08-sidecar.sqlite3",reg)
            store.initialize()
            app=Flask(__name__);app.config["TESTING"]=True
            v2.register(app,self.store,clock=lambda:NOW,paid_receiver=store)
            client=app.test_client()
            first,end="2026-12-01","2026-12-04"
            other="p-"+"b"*64
            def item(key,level,provider,patient,paid):
                return row(key,{"period_from":first,"period_to_exclusive":end,
                    "level":level,"provider_id":provider,"patient_key":patient,"group_id":None,
                    "opening":"0","billed":paid,"paid":paid,"closing":"0",
                    "evidence_complete":True})
            total=item("total","total",None,None,"180")
            d1=item("d1","patient_provider","11",PATIENT,"100")
            d2=item("d2","patient_provider","12",PATIENT,"50")
            d3=item("d3","patient_provider","12",other,"30")
            def packets(groups,seq=1,coverage=v2.FULL,observed=OBSERVED):
                allrows=[r for group in groups for r in group]
                snap=str(uuid.uuid4())
                return [{"contract_version":2,"dataset":ds,"source_id":reg.source,
                    "stream_id":sid,"batch_id":str(uuid.uuid4()),"sequence":seq+i,
                    "source_timezone":reg.zone_name,"currency":"RUB",
                    "date_from":first,"date_to_exclusive":end,"query_started_at":"2026-12-04T09:00:00.0000000Z",
                    "observed_at":observed,"query_sha256":query,"scope":"whole_source_database",
                    "coverage":coverage,"snapshot_id":snap,"part_index":i+1,"part_count":len(groups),
                    "schema":{"version":1,"money_scale":10,"qty_scale":None},
                    "rows":group,"control":{"row_count":len(group),"totals":v2.totals(ds,coverage,group),
                        "snapshot_row_count":len(allrows),"snapshot_totals":v2.totals(ds,coverage,allrows),
                        "unavailable_fields":["source_updated_at","source_version"]}}
                    for i,group in enumerate(groups)]
            def send(p,auth=token):
                return client.post(v2.ROUTE+"/batches",base_url="https://az-baze.ru",
                    data=encoded(p),content_type="application/json",
                    headers={"Authorization":"Bearer "+auth})
            policy={"activate_from":first,"provider_links":{"11":"Dent","12":"Clinic"}}
            maps={"dent":{"Dent":"Dent"},"structure":{"Clinic":"Clinic"},"lab":{}}
            def periods():
                with store.connect() as c:
                    return projection.confirmed_paid_periods(c,store,policy,maps,set())
            original=self.parts("service_lines_v1",[[service()]])[0]
            self.assertEqual(self.send(original)["status"],"accepted")
            with self.store.connect() as c:
                binding_before=c.execute("SELECT digest FROM binding").fetchone()[0]
            # Q08 uses the same endpoints but cannot authenticate as a
            # different registered stream or mutate its original history.
            self.assertIs(v2.validate_paid_period_registration(self.store,store),store)
            badcfg=copy.deepcopy(cfg);badcfg["streams"][0]["stream_id"]=self.sids["service_lines_v1"]
            with self.assertRaises(v2.Rejected) as rejected:
                v2.validate_paid_period_registration(self.store,v2.Store(self.root/"q08-collision.sqlite3",v2.Registration(badcfg)))
            self.assertEqual(rejected.exception.code,"Q08_REGISTRATION_BINDING")
            full=packets([[total],[d1,d2,d3]])
            self.assertEqual(send(full[0],self.tokens["service_lines_v1"]).status_code,422)
            self.assertEqual(send(full[0]).status_code,200)
            self.assertEqual(periods(),[])  # not applied until all parts
            self.assertEqual(send(full[1]).status_code,200)
            self.assertEqual(send(full[1]).json["status"],"already_accepted")
            source=periods()
            self.assertEqual(len(source),1)
            self.assertEqual(source[0]["to"],"2026-12-03")
            self.assertEqual(source[0]["payload"]["paid_patients"],{"Dent":[PATIENT],"Clinic":[PATIENT,other]})
            self.assertEqual(full[0]["control"]["snapshot_totals"]["paid"],"180.0000000000")
            self.assertIsNone(full[1]["control"]["totals"]["paid"])
            with store.connect() as c:
                self.assertEqual(c.execute("SELECT count(*) FROM day_heads").fetchone()[0],0)
            bad=packets([[total,d1,d2,dict(d2,external_id="duplicated-pair")]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_DUPLICATE")
            bad=packets([[total]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_MEMBERSHIP_UNAVAILABLE")
            wrong=copy.deepcopy(d3);wrong["data"]["evidence_complete"]=False
            bad=packets([[total,d1,wrong]],seq=3)[0]
            self.assertEqual(send(bad).json["error"],"PAID_PERIOD_EVIDENCE")
            partial=packets([[total,d1]],seq=3,coverage="partial_window")[0]
            self.assertEqual(send(partial).status_code,200)
            self.assertEqual(periods(),[])  # latest partial must not become full
            self.assertEqual(self.send(original)["status"],"already_accepted")
            with self.store.connect() as c:
                self.assertEqual(c.execute("SELECT digest FROM binding").fetchone()[0],binding_before)
                self.assertEqual(c.execute("SELECT count(*) FROM batches").fetchone()[0],1)
            status=client.get(v2.ROUTE+"/status",base_url="https://az-baze.ru",
                query_string={"stream_id":sid},headers={"Authorization":"Bearer "+token})
            self.assertEqual(status.status_code,200)
            self.assertEqual(status.json["max_sequence"],3)

    def test_q08_scoped_membership_does_not_block_known_scope(self):
        import ident_az_reports as projection
        import report_storage as reports
        start,end="2026-01-01","2026-01-07"
        a,b,c=("p-"+x*64 for x in ("a","b","c"))
        mappings={"dent":{"D":"D"},"structure":{"C":"C"},"lab":{"L":"L"}}
        links={"1":"D","2":"C","3":"L"}
        def row(status,provider,patient,paid=None):
            level="residual" if provider is None else "patient_provider"
            marker=status==v2.Q08_MEMBERSHIP_STATUS
            key=v2.Q08_MEMBERSHIP_MARKER if marker else (
                "q08:"+provider+":"+patient if status==v2.Q08_KNOWN_STATUS else
                "q08:unknown:"+(provider or "all")+":"+patient)
            known=status==v2.Q08_KNOWN_STATUS
            data={"period_from":start,"period_to_exclusive":end,"level":level,
                  "provider_id":provider,"patient_key":patient,"group_id":None,
                  "opening":"0.0000000000" if known else None,
                  "billed":"10.0000000000" if known else None,
                  "paid":paid if known else None,
                  "closing":"0.0000000000" if known else None,
                  "evidence_complete":known,"source_status":status}
            return {"external_id":key,"operation":"upsert","source_updated_at":None,
                    "source_version":None,"tombstone":None,"data":data,
                    "unavailable_fields":[] if known else sorted(v2.Q08_UNKNOWN_FIELDS)}
        rows=[row(v2.Q08_KNOWN_STATUS,"1",a,"10.0000000000"),
              row(v2.Q08_KNOWN_STATUS,"2",b,"10.0000000000"),
              row(v2.Q08_UNKNOWN_STATUS,"1",c),
              row(v2.Q08_MEMBERSHIP_STATUS,None,None)]
        source=projection.normalize_scoped_paid_membership(rows,start,end,links,mappings,set())
        counts=reports._scoped_automatic_paid_counts(source,mappings,set())
        self.assertEqual(counts["structure"],1)
        self.assertIsNone(counts["dent"])
        self.assertEqual(counts["payerUnknownScopes"],["medicine","dent"])
        self.assertNotIn("payerBounds",counts)
        # The unresolved patient is already a confirmed member of medicine:
        # exact union survives an unresolved dental membership.
        rows[2]=row(v2.Q08_UNKNOWN_STATUS,"1",b)
        source=projection.normalize_scoped_paid_membership(rows,start,end,links,mappings,set())
        counts=reports._scoped_automatic_paid_counts(source,mappings,set())
        self.assertEqual(counts["medicine"],2)
        self.assertEqual(counts["structure"],1)
        self.assertIsNone(counts["dent"])
        dates={};data={}
        self.assertEqual(reports._apply_automatic_paid_periods(data,dates,[source],mappings,set()),["2026-01-06"])
        self.assertEqual(dates["2026-01-06"]["medicine"],2)
        self.assertNotIn(a,str(dates))
        self.assertEqual(data,{})
        with self.assertRaises(v2.Rejected):
            projection.normalize_scoped_paid_membership(rows[:-1],start,end,links,mappings,set())
        # An existing exact archive is preserved only for the unresolved
        # scope; the automatic exact medicine and clinic values replace it.
        dates={"2026-01-06":{"medicine":8,"dent":5,"structure":4}}
        reports._apply_automatic_paid_periods({},dates,[source],mappings,set())
        self.assertEqual(dates["2026-01-06"]["medicine"],2)
        self.assertEqual(dates["2026-01-06"]["dent"],5)
        self.assertEqual(dates["2026-01-06"]["structure"],1)
        # Exercise the actual installed query registration, durable
        # multipart snapshot and existing exact-period read path.
        sid=ident(108)
        token=hashlib.sha256(b"Q08 scoped test only").hexdigest()
        cfg={"organization_id":self.reg.org,"source_id":self.reg.source,
             "source_timezone":self.reg.zone_name,"scope":"whole_source_database",
             "max_store_bytes":64*1024**2,"min_free_bytes":16*1024**2,
             "streams":[{"dataset":v2.PAID_PERIOD_DATASET,"stream_id":sid,
                         "token_sha256":v2.sha(token.encode()),
                         "query_sha256":v2.PAID_PERIOD_CORRECTIONS_QUERY}]}
        reg=v2.Registration(cfg);store=v2.Store(self.root/"q08-scoped.sqlite3",reg)
        store.initialize()
        app=Flask(__name__);app.config["TESTING"]=True
        v2.register(app,self.store,clock=lambda:NOW,paid_receiver=store)
        client=app.test_client()
        coverage="partial_window";snapshot=str(uuid.uuid4())
        groups=[rows[:-1],rows[-1:]]
        for r in rows:
            r["unavailable_fields"]+=["source_updated_at","source_version"]
        missing=sorted({k for r in rows for k in r["unavailable_fields"]})
        policy={"activate_from":"2026-12-01","provider_links":links}
        for i,group in enumerate(groups):
            packet={"contract_version":2,"dataset":v2.PAID_PERIOD_DATASET,"source_id":reg.source,
                "stream_id":sid,"batch_id":str(uuid.uuid4()),"sequence":i+1,
                "source_timezone":reg.zone_name,"currency":"RUB",
                "date_from":start,"date_to_exclusive":end,"query_started_at":"2026-12-04T09:00:00.0000000Z",
                "observed_at":OBSERVED,"query_sha256":v2.PAID_PERIOD_CORRECTIONS_QUERY,
                "scope":"whole_source_database","coverage":coverage,"snapshot_id":snapshot,
                "part_index":i+1,"part_count":2,"schema":{"version":1,"money_scale":10,"qty_scale":None},
                "rows":group,"control":{"row_count":len(group),
                    "totals":v2.totals(v2.PAID_PERIOD_DATASET,coverage,group),
                    "snapshot_row_count":len(rows),
                    "snapshot_totals":v2.totals(v2.PAID_PERIOD_DATASET,coverage,rows),
                    "unavailable_fields":missing}}
            response=client.post(v2.ROUTE+"/batches",base_url="https://az-baze.ru",
                data=encoded(packet),content_type="application/json",
                headers={"Authorization":"Bearer "+token})
            self.assertEqual(response.status_code,200,response.get_data(as_text=True))
            with store.connect() as db:
                periods=projection.confirmed_paid_periods(db,store,policy,mappings,set())
            self.assertEqual(len(periods),i)
        dates={}
        reports._apply_automatic_paid_periods({},dates,periods,mappings,set())
        self.assertEqual(dates["2026-01-06"]["medicine"],2)
        self.assertEqual(dates["2026-01-06"]["structure"],1)
        self.assertIsNone(dates["2026-01-06"]["dent"])
        self.assertEqual(dates["2026-01-06"]["payerUnknownScopes"],["dent"])
        self.assertNotIn("payerBounds",dates["2026-01-06"])
        # The payer membership is known independently of the precise
        # monetary allocation, so it must count without any fake payment.
        member=copy.deepcopy(rows[2])
        member["external_id"]="q08:member:1:"+b
        member["data"]["source_status"]=v2.Q08_POSITIVE_MEMBERSHIP
        revised=[rows[0],rows[1],member,rows[-1]]
        source=projection.normalize_scoped_paid_membership(revised,start,end,links,mappings,set())
        counts=reports._scoped_automatic_paid_counts(source,mappings,set())
        self.assertEqual(counts["medicine"],2)
        self.assertEqual(counts["dent"],2)
        self.assertEqual(counts["structure"],1)
        self.assertNotIn("payerBounds",counts)
        self.assertNotIn("payerUnknownScopes",counts)
        # v3 packets are immutable across the sender's revision 4 refresh.
        legacy_v3=copy.deepcopy(revised)
        legacy_v3[-1]["external_id"]=v2.Q08_V3_MEMBERSHIP_MARKER
        legacy_v3[-1]["data"]["source_status"]=v2.Q08_V3_MEMBERSHIP_STATUS
        self.assertEqual(projection.normalize_scoped_paid_membership(
            legacy_v3,start,end,links,mappings,set()),source)
        self.assertEqual(v2.Q08_INVENTORY_MARKERS[v2.Q08_LEGACY_MEMBERSHIP_STATUS],
                         v2.Q08_LEGACY_MEMBERSHIP_MARKER)

    def test_q08_actual_source_pin_is_partial_only(self):
        ds=v2.PAID_PERIOD_DATASET
        for query in sorted(v2.PAID_PERIOD_CANDIDATE_QUERIES):
            with self.subTest(query=query):
                sid=ident(101)
                token=hashlib.sha256(b"Q08 partial candidate test").hexdigest()
                cfg={"organization_id":self.reg.org,"source_id":self.reg.source,
                     "source_timezone":self.reg.zone_name,"scope":"whole_source_database",
                     "max_store_bytes":64*1024**2,"min_free_bytes":16*1024**2,
                     "streams":[{"dataset":ds,"stream_id":sid,"token_sha256":v2.sha(token.encode()),
                                 "query_sha256":query}]}
                reg=v2.Registration(cfg)
                store=v2.Store(self.root/("q08-candidate-"+query[:12]+".sqlite3"),reg)
                store.initialize()
                first,end="2026-12-01","2026-12-04"
                row1=row("q08:11:"+PATIENT,{"period_from":first,"period_to_exclusive":end,
                    "level":"patient_provider","provider_id":"11","patient_key":PATIENT,"group_id":None,
                    "opening":"100.0000000000","billed":"50.0000000000","paid":"120.0000000000",
                    "closing":"30.0000000000","evidence_complete":False},["evidence_complete"])
                p={"contract_version":2,"dataset":ds,"source_id":reg.source,"stream_id":sid,
                   "batch_id":str(uuid.uuid4()),"sequence":1,"source_timezone":reg.zone_name,
                   "currency":"RUB","date_from":first,"date_to_exclusive":end,
                   "query_started_at":"2026-12-04T09:00:00.0000000Z","observed_at":OBSERVED,
                   "query_sha256":query,"scope":"whole_source_database","coverage":"partial_window",
                   "snapshot_id":str(uuid.uuid4()),"part_index":1,"part_count":1,
                   "schema":{"version":1,"money_scale":10,"qty_scale":None},"rows":[row1],
                   "control":{"row_count":1,"snapshot_row_count":1,
                              "totals":dict.fromkeys(("opening","billed","paid","closing")),
                              "snapshot_totals":dict.fromkeys(("opening","billed","paid","closing")),
                              "unavailable_fields":["evidence_complete","source_updated_at","source_version"]}}
                full=copy.deepcopy(p);full["coverage"]=v2.FULL
                with self.assertRaises(v2.Rejected) as rejected:
                    store.ingest(sid,encoded(full),NOW)
                self.assertEqual(rejected.exception.code,"PAID_PERIOD_CANDIDATE_PARTIAL_ONLY")
                self.assertEqual(store.ingest(sid,encoded(p),NOW)["status"],"accepted")
                with store.connect() as c:
                    self.assertEqual(projection.confirmed_paid_periods(c,store,
                        {"activate_from":first,"provider_links":{"11":"Dent"}},
                        {"dent":{"Dent":"Dent"},"structure":{},"lab":{}},set()),[])
                self.assertIsNone(store.status(sid)["last_applied_coverage"])

    def test_disabled_projection_leaves_original_payload(self):
        with patch.dict("os.environ",{"AZ_IDENT_V2_CONFIG":"","AZ_IDENT_V2_STORE":""}), patch.object(v2,"DEFAULT_CONFIG",self.root/"absent.json"):
            d=[{"date":D}];l=[{"date":D}]
            a,b,meta=projection.project(None,d,l,{},set())
            self.assertIs(a,d);self.assertIs(b,l);self.assertIsNone(meta)

    def test_manual_refresh_windows_and_coalescing(self):
        import ident_az_refresh as refresh
        from datetime import date, timedelta
        self.assertEqual(refresh.windows("cash_operations_v1",date(2026,12,1)),
                         [(date(2026,12,1),date(2026,12,2))])
        self.assertEqual(refresh.windows(v2.PAID_PERIOD_DATASET,date(2026,12,1)),
                         [(date(2026,12,1),date(2026,12,2)),(date(2026,11,1),date(2026,12,1))])
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        refresh.init_schema(conn)
        conn.commit()
        first,created=refresh.enqueue(conn,(self.store,),1,NOW)
        second,repeated=refresh.enqueue(conn,(self.store,),2,NOW+timedelta(seconds=30))
        self.assertTrue(created)
        self.assertFalse(repeated)
        self.assertEqual(first,second)
        self.assertEqual(first["state"],"pending")
        self.assertEqual(first["received"],0)
        self.assertEqual(refresh.machine_request(conn,self.reg.source,NOW)["requested_at"],first["requested_at"])
        self.assertIsNone(refresh.machine_request(conn,ident(999),NOW)["requested_at"])
        self.assertIsNone(refresh.machine_request(conn,self.reg.source,NOW+refresh.TTL)["requested_at"])
        self.assertEqual(refresh.read_status(conn,(self.store,),NOW+refresh.TTL)["state"],"expired")
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM batches").fetchone()[0],0)

    def test_manual_refresh_observations_and_explicit_permission(self):
        import ident_az_refresh as refresh
        import app as app_core
        from datetime import timedelta
        refresh.register_permission()
        refresh.register_permission()
        self.assertEqual(sum(key==refresh.PERMISSION for key,_ in app_core.SECTIONS),1)
        with patch.object(app_core,"explicit_permissions",return_value=set()):
            self.assertNotIn("reports_ident_refresh",app_core.user_permissions({"id":1,"is_admin":1}))
        with patch.object(app_core,"explicit_permissions",return_value={"reports","reports_ident_refresh"}):
            self.assertIn("reports_ident_refresh",app_core.user_permissions({"id":1,"is_admin":0}))
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        refresh.init_schema(conn)
        conn.commit()
        ds="providers_v1"
        self.send(self.parts(ds,[[provider()]])[0])
        pending,_=refresh.enqueue(conn,(self.store,),1,NOW)
        self.assertEqual(pending["received"],0)
        observed=NOW+timedelta(seconds=1)
        p=self.parts(ds,[[provider()]],seq=2,observed=refresh._utc(observed))[0]
        self.store.ingest(p["stream_id"],encoded(p),observed)
        status=refresh.read_status(conn,(self.store,),observed)
        self.assertEqual(status["received"],1)
        self.assertEqual(status["partial"],0)
        self.assertEqual(status["state"],"pending")

    def test_manual_refresh_machine_auth_and_unchanged_legacy_status(self):
        import ident_az_refresh as refresh
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        refresh.init_schema(conn)
        conn.commit()
        refresh.enqueue(conn,(self.store,),1,NOW)
        app=Flask(__name__)
        v2.register(app,self.store,clock=lambda:NOW,
                    refresh_lookup=lambda store,now:refresh.machine_request(conn,store.reg.source,now))
        client=app.test_client()
        ds="cash_operations_v1"
        url=v2.ROUTE+"/status?refresh=1&stream_id="+self.sids[ds]
        self.assertEqual(client.get(url,base_url="https://az-baze.ru").status_code,401)
        self.assertEqual(client.get(url,base_url="http://az-baze.ru",headers=self.header(ds)).status_code,400)
        self.assertEqual(client.get(url,base_url="https://az-baze.ru",headers=self.header("providers_v1")).status_code,401)
        response=client.get(url,base_url="https://az-baze.ru",headers=self.header(ds))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json["stream_id"],self.sids[ds])
        self.assertEqual(response.json["local_day"],"2026-12-04")
        self.assertIsNotNone(response.json["requested_at"])
        status=client.get(v2.ROUTE+"/status?stream_id="+self.sids[ds],base_url="https://az-baze.ru",headers=self.header(ds))
        self.assertEqual(status.status_code,200)
        self.assertNotIn("requested_at",status.json)
        self.assertEqual(client.get(url+"&refresh=1",base_url="https://az-baze.ru",headers=self.header(ds)).status_code,401)

    def test_manual_refresh_user_right_csrf_and_header(self):
        from flask import g,request,abort
        import ident_az_refresh as refresh
        conn=sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        refresh.init_schema(conn)
        conn.commit()
        app=Flask(__name__)
        @app.before_request
        def principal():
            g.user={"id":1} if request.headers.get("User") else None
        def csrf():
            if request.headers.get("X-CSRF-Token")!="synthetic":
                abort(400)
        refresh.register_user_routes(app,lambda:conn,lambda:request.headers.get("User")=="allowed",
                                     csrf,lambda *a,**k:None,stores=lambda:(self.store,),clock=lambda:NOW)
        client=app.test_client()
        self.assertEqual(client.post(refresh.API).status_code,401)
        self.assertEqual(client.post(refresh.API,headers={"User":"reports_only"}).status_code,403)
        self.assertEqual(client.post(refresh.API,headers={"User":"allowed"}).status_code,400)
        self.assertEqual(client.post(refresh.API,headers={"User":"allowed","X-CSRF-Token":"synthetic"},data="{}").status_code,400)
        result=client.post(refresh.API,headers={"User":"allowed","X-CSRF-Token":"synthetic"})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json["state"],"pending")
        self.assertEqual(client.get(refresh.API,headers={"User":"reports_only"}).status_code,403)
        html=refresh.render_button('<div class="toolbar-actions"></div></body>')
        self.assertIn('id="identRefreshBtn"',html)
        self.assertIn('Обновить данные',html)
        self.assertEqual(conn.execute("SELECT count(*) FROM ident_az_refresh_request_v1").fetchone()[0],1)


if __name__=="__main__":
    unittest.main()
