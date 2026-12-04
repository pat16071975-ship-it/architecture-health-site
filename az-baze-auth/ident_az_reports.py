"""Independent, read-only service projection for the existing AZ reports.

Only complete service snapshots, after an explicit source-ID mapping and
one matching saved control day. Never merge patient HMACs with legacy names,
replace manual rows, write report_data, or promote partial cash/visit streams.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
import json
import os
import re
import sqlite3

import doctor_service_totals
import management_lab
import ident_az_v2 as v2


def norm_group(value):
    v2.need(isinstance(value,str) and value.strip(),"REFERENCE_GROUP")
    return "/".join(x.strip() for x in re.split(r"[/\\]",value))


def number(value):
    v2.need(value is not None and type(value) is not bool,"REFERENCE_NUMBER")
    n=Decimal(str(value))
    v2.need(n.is_finite(),"REFERENCE_NUMBER")
    return n


def approved_names(mappings, ignored):
    result={}
    for direction, providers in mappings.items():
        for short, display in providers.items():
            for name in (short,display):
                result.setdefault(name,set()).add((direction,display))
    for name in ignored:
        result.setdefault(name,set()).add(("ignore",name))
    return result


def provider_name(links, known, source_id):
    name=links.get(source_id)
    v2.need(isinstance(name,str) and len(known.get(name,set()))==1,"PROVIDER_NOT_MAPPED")
    return name


def from_wire(rows, day, links, known):
    items=[];retail=[];lab_invoices=[]
    for row in rows:
        d=row["data"]
        v2.need(d["report_date"]==day and d["status"]=="posted","SERVICE_DAY")
        staff=provider_name(links,known,d["provider_id"])
        group=norm_group("/".join(d["group_path"]))
        service=d["service_name"]
        quantity=number(d["quantity"])
        amount=number(d["billed_amount"])
        # Preserve the existing imported retail-vs-service rule rather than
        # trusting a new classifier for a different financial metric.
        is_retail="сопутствующие товары" in (group+" "+service).lower()
        v2.need(is_retail==(d["line_kind"]=="retail") or
                (d["line_kind"]=="lab" and not is_retail),"RETAIL_CLASSIFICATION")
        item={"staff":staff,"date":day,"group":group,"service":service,
              "qty":str(quantity),"amount":str(amount),"invoice":d["invoice_id"]}
        (retail if is_retail else items).append(item)
        if management_lab.is_lab_group(group):
            lab_invoices.append((d["invoice_id"],day))
    return {"data_date":day,"items":items,"retail_items":retail,
            "lab_invoices":lab_invoices}


def bill_signatures(payload, known):
    """Compare exact multisets of lines within bills, not only total money.

    Legacy invoice display number is not assumed to be the SQL PK. Bill
    signatures compare the full partition of lines into bills, with each
    occurrence retained, and never assert a cross-system identity mapping.
    """
    day=payload["data_date"]
    bills=defaultdict(list)
    for layer in ("items","retail_items"):
        rows=payload.get(layer,[])
        v2.need(isinstance(rows,list),"REFERENCE_ROWS")
        for r in rows:
            v2.need(r.get("date")==day and r.get("invoice") not in (None,""),"REFERENCE_BILL")
            staff=known.get(r.get("staff"),set())
            v2.need(len(staff)==1,"REFERENCE_PROVIDER")
            direction,display=next(iter(staff))
            bills[str(r["invoice"])].append((direction,display,norm_group(r["group"]),
                str(r["service"]).strip(),number(r["qty"]),number(r["amount"]),layer))
    return Counter(tuple(sorted(lines)) for lines in bills.values())


def policy_value(value):
    v2.fields(value,("reference_day","reference_snapshot_id","manual_services_hash",
                     "activate_from","provider_links"))
    a,b=v2.day(value["reference_day"]),v2.day(value["activate_from"])
    v2.need(b>a,"SERVICE_CUTOVER")
    v2.uid(value["reference_snapshot_id"])
    v2.need(isinstance(value["manual_services_hash"],str) and
            v2.HEX.fullmatch(value["manual_services_hash"]),"REFERENCE_HASH")
    links=value["provider_links"]
    v2.need(type(links) is dict and links,"PROVIDER_LINKS")
    for k,n in links.items():
        v2.pk(k)
        v2.text(n,32768)
    return value


def registered_stream(store,dataset):
    return next((sid for sid,s in store.reg.streams.items() if s["dataset"]==dataset),None)


def snapshot_rows(c,sid,snapshot,day):
    return [json.loads(r[0]) for r in c.execute(
        "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? AND day=? ORDER BY external_id",
        (sid,snapshot,day))]


def merge_services(conn, c, store, policy, doctor_days, lab_days, mappings, ignored):
    """All callers use the same source snapshot. No writes in either real DB."""
    policy=policy_value(policy)
    sid=registered_stream(store,"service_lines_v1")
    providers=registered_stream(store,"providers_v1")
    v2.need(sid and providers,"SERVICE_STREAMS")
    known=approved_names(mappings,ignored)
    links=policy["provider_links"]
    head=c.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(providers,)).fetchone()
    v2.need(head is not None,"PROVIDER_DICTIONARY")
    known_ids={r[0] for r in c.execute(
        "SELECT external_id FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(providers,head[0]))}
    v2.need(set(links)<=known_ids,"PROVIDER_DICTIONARY_MISMATCH")
    targets=[next(iter(known[provider_name(links,known,source)])) for source in links]
    v2.need(len(set(targets))==len(targets),"AMBIGUOUS_PROVIDER_LINKS")

    reference=policy["reference_day"]
    control=conn.execute("""SELECT services_sha256,normalized_json FROM daily_uploads
                             WHERE data_date=?""",(reference,)).fetchone()
    v2.need(control is not None and control[0]==policy["manual_services_hash"],"REFERENCE_CHANGED")
    manual=json.loads(control[1])
    v2.need(manual.get("data_date")==reference and isinstance(manual.get("items"),list),"REFERENCE_DAY")
    snapshot=policy["reference_snapshot_id"]
    witness=c.execute("""SELECT start,end,coverage,applied_at FROM snapshots
                         WHERE stream_id=? AND snapshot_id=?""",(sid,snapshot)).fetchone()
    v2.need(witness is not None and witness[2]==v2.FULL and witness[3] is not None
            and witness[0]<=reference<witness[1],"REFERENCE_NOT_FULL")
    source_rows=snapshot_rows(c,sid,snapshot,reference)
    candidate=from_wire(source_rows,reference,links,known)
    wanted=bill_signatures(manual,known)
    v2.need(bool(wanted) and wanted==bill_signatures(candidate,known),"REFERENCE_BILL_MISMATCH")

    # Any existing manual or recovered source wins, even if its own result
    # currently says incomplete. Do not repair a manual report by substitution.
    protected={r["date"] for r in doctor_days} | {r["date"] for r in lab_days}
    for d,source,raw in conn.execute(
        "SELECT data_date,services_sha256,normalized_json FROM daily_uploads WHERE data_date>=?",
        (policy["activate_from"],)):
        if source:
            protected.add(d)
            continue
        try:
            old=json.loads(raw)
            if old.get("items") or old.get("retail_items") or old.get("lab_invoices"):
                protected.add(d)
        except (ValueError,TypeError,AttributeError):
            protected.add(d)

    metadata={"service_state":"reference_matched","reference_day":reference,
              "reference_bills":sum(wanted.values()),"reference_rows":len(source_rows),
              "automatic_days":[],"blocked_days":[]}
    fulls=c.execute("""
        SELECT h.day,h.full_snapshot_id,s.observed_at,latest.coverage
        FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id
        JOIN snapshots latest ON latest.stream_id=h.stream_id AND latest.snapshot_id=h.latest_snapshot_id
        WHERE h.stream_id=? AND h.invalidated=0 AND h.day>=? AND s.coverage='full_window'
        ORDER BY h.day
        """,(sid,policy["activate_from"])).fetchall()

    new_doctors=[];new_lab=[]
    # Feed the already accepted reporting functions their exact input shape
    # using only a temporary in-memory relation. The real AZ data are read-only.
    stage=sqlite3.connect(":memory:")
    try:
        stage.execute("CREATE TABLE daily_uploads(data_date TEXT PRIMARY KEY,normalized_json TEXT,services_sha256 TEXT)")
        for d,snap,observed,latest in fulls:
            if d in protected:
                continue
            try:
                payload=from_wire(snapshot_rows(c,sid,snap,d),d,links,known)
                stage.execute("INSERT INTO daily_uploads VALUES(?,?,?)",(d,json.dumps(payload),snap))
                # All rows for that day must be expressible in the existing
                # cents-based ZTL algorithm. No invented rounding or missing
                # service facts; block only the affected day.
                doctors=doctor_service_totals.service_days(stage,mappings,ignored)
                laboratory=management_lab.service_days(stage)
                if not payload["items"] and not payload["retail_items"]:
                    # Full, explicitly empty snapshot day, not absent input.
                    laboratory=[{"date":d,"services":0.0,"orders":0}]
                v2.need(len(doctors)==len(laboratory)==1 and doctors[0]["complete"]
                        and laboratory[0]["services"] is not None
                        and laboratory[0]["orders"] is not None,"REPORT_PROJECTION")
                new_doctors.extend(doctors)
                new_lab.extend(laboratory)
                metadata["automatic_days"].append({"date":d,"observed_at":observed,
                    "latest_coverage":latest})
            except (v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                metadata["blocked_days"].append(d)
            finally:
                stage.execute("DELETE FROM daily_uploads")
    finally:
        stage.close()
    return sorted([*doctor_days,*new_doctors],key=lambda r:r["date"]), \
           sorted([*lab_days,*new_lab],key=lambda r:r["date"]), metadata


def project(conn, doctor_days, lab_days, mappings, ignored):
    """Failure or unconfigured integration leaves the old API rows intact."""
    if not os.environ.get("AZ_IDENT_V2_CONFIG") and not os.environ.get("AZ_IDENT_V2_STORE"):
        return doctor_days,lab_days,None
    metadata={"service_state":"not_activated","automatic_days":[]}
    try:
        store=v2.configured_store()
        v2.need(store is not None,"V2_NOT_CONFIGURED",503)
        with store.connect() as c:
            c.execute("BEGIN")
            streams=[]
            for sid,reg in store.reg.streams.items():
                n,last=c.execute("SELECT count(*),max(accepted_at) FROM batches WHERE stream_id=?",(sid,)).fetchone()
                latest=c.execute("SELECT coverage,observed_at,start,end,row_count,totals FROM snapshots WHERE stream_id=? ORDER BY last_seq DESC LIMIT 1",(sid,)).fetchone()
                full=c.execute("SELECT observed_at FROM snapshots WHERE stream_id=? AND coverage='full_window' ORDER BY last_seq DESC LIMIT 1",(sid,)).fetchone()
                streams.append({"dataset":reg["dataset"],"accepted_batches":n,
                    "last_accepted_at":last,"latest_complete_snapshot":full[0] if full else None,
                    "latest":None if latest is None else {
                        "coverage":latest[0],"observed_at":latest[1],"from":latest[2],
                        "to_exclusive":latest[3],"row_count":latest[4],
                        "known_totals":json.loads(latest[5])}})
            metadata["streams"]=streams
            path=os.environ.get("AZ_IDENT_V2_SERVICE_POLICY")
            if not path:
                return doctor_days,lab_days,metadata
            d,l,proof=merge_services(conn,c,store,v2.private_config(path),
                                     doctor_days,lab_days,mappings,ignored)
            metadata.update(proof)
            return d,l,metadata
    except v2.Rejected as exc:
        metadata.update(service_state="blocked",reason=exc.code)
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error):
        metadata.update(service_state="blocked",reason="PROJECTION_UNAVAILABLE")
    return doctor_days,lab_days,metadata
