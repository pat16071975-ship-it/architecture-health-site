"""Independent, read-only service projection for the existing AZ reports.

Applied complete IDENT facts take priority in the existing read view.
Saved XLSX exports are independent comparison evidence, not an activation
gate. Never merge patient HMACs with legacy names, write report_data, or
promote unsupported source coverage to full coverage.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import re
import sqlite3

import doctor_service_totals
import management_lab
import cash_payments
import completed_visit_totals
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
    # Legacy XLSX often varies whitespace/case between saved doctor text and
    # registry spellings. Only a *unique* normalized registered alias is usable.
    normalized=defaultdict(set)
    for source,targets in known.items():
        normalized[doctor_service_totals._name(source)].update(targets)
    for layer in ("items","retail_items"):
        rows=payload.get(layer,[])
        v2.need(isinstance(rows,list),"REFERENCE_ROWS")
        for r in rows:
            v2.need(r.get("date")==day and r.get("invoice") not in (None,""),"REFERENCE_BILL")
            staff=known.get(r.get("staff"),set())
            if not staff:
                staff=normalized.get(doctor_service_totals._name(r.get("staff")),set())
            v2.need(len(staff)==1,"REFERENCE_PROVIDER")
            direction,display=next(iter(staff))
            bills[str(r["invoice"])].append((direction,display,norm_group(r["group"]),
                str(r["service"]).strip(),number(r["qty"]),number(r["amount"]),layer))
    return Counter(tuple(sorted(lines)) for lines in bills.values())


def policy_value(value):
    """Keep automatic and manual service sources independent.

    Historical invoice, price and discount equality is not a prerequisite
    for consuming applied full IDENT service snapshots.
    """
    v2.fields(value,("activate_from","provider_links"),("comparison_from",))
    start=v2.day(value["activate_from"])
    compare=v2.day(value.get("comparison_from",value["activate_from"]))
    v2.need(compare<=start,"COMPARISON_WINDOW")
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


def _control_cents(value):
    """Strict cent-comparison of independently normalized report values."""
    v2.need(value is not None and type(value) is not bool, "MANUAL_CONTROL_INVALID")
    n=Decimal(str(value))
    v2.need(n.is_finite(), "MANUAL_CONTROL_INVALID")
    cents=n*100
    v2.need(cents==cents.to_integral_value(), "MANUAL_CONTROL_PRECISION")
    return int(cents)


def _doctor_control(value):
    v2.need(type(value) is dict and value.get("complete") is True,
            "MANUAL_DOCTOR_CONTROL_INCOMPLETE")
    out={}
    for direction in ("dentists", "clinicDocs"):
        rows=value.get(direction)
        v2.need(type(rows) is dict, "MANUAL_DOCTOR_CONTROL_INCOMPLETE")
        out[direction]={str(name):_control_cents(amount) for name,amount in rows.items()}
    return out


def _manual_control(manual_doctor, manual_lab, automatic_doctor, automatic_lab):
    """Compare only matching dates/metrics, not invoice PKs or cash vs services.

    No historical manual counterpart -> auto may be used, but comparison status
    must explicitly say so. A present but invalid/different manual control
    must never be silently replaced by the automatic read-view.
    """
    if manual_doctor is None and manual_lab is None:
        return "no_manual_control"
    try:
        if manual_doctor is not None:
            if _doctor_control(manual_doctor)!=_doctor_control(automatic_doctor):
                return "manual_doctor_mismatch"
        if manual_lab is not None:
            v2.need(type(manual_lab) is dict and
                    type(manual_lab.get("orders")) is int and
                    manual_lab["orders"]>=0, "MANUAL_LAB_CONTROL_INCOMPLETE")
            v2.need(_control_cents(manual_lab.get("services"))==
                    _control_cents(automatic_lab.get("services")) and
                    manual_lab["orders"]==automatic_lab.get("orders"),
                    "MANUAL_LAB_CONTROL_MISMATCH")
    except (v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError) as exc:
        return getattr(exc,"code","manual_control_incomplete").lower()
    return "matched"


def _manual_line_control(conn, day, auto_payload, known):
    """Independent invoice-line verification, without trusting legacy bill IDs.

    A differing service/group/quantity can hide behind equal doctor totals.
    We compare grouped bill signatures and expose only aggregate discrepancy
    counts (no patient names, invoice numbers or source rows in the API).
    """
    try:
        row=conn.execute(
            "SELECT normalized_json FROM daily_uploads "
            "WHERE data_date=? AND services_sha256 IS NOT NULL AND services_sha256<>''",
            (day,),
        ).fetchone()
        if row is None:
            return "no_manual_control", None
        manual=json.loads(row[0])
        v2.need(type(manual) is dict and manual.get("data_date")==day,
                "MANUAL_LINE_CONTROL_INVALID")
        left=bill_signatures(manual,known)
        right=bill_signatures(auto_payload,known)
        missing=left-right
        extra=right-left
        # Diagnostic samples never expose patient IDs or legacy/new invoice IDs.
        # Group at the service/provider level; do not send whole invoice bills.
        def sample(counter):
            aggregate=Counter()
            for bill,occurrences in counter.items():
                for direction,display,group,service,qty,amount,layer in bill:
                    aggregate[(direction,display,group,service,str(qty),str(amount),layer)]+=occurrences
            result=[]
            for (direction,display,group,service,qty,amount,layer),count in sorted(aggregate.items())[:20]:
                result.append({"direction":direction,"provider":display,"group":group,
                               "service":service,"quantity":qty,"amount":amount,
                               "layer":layer,"count":count})
            return result,len(aggregate)>20
        only_manual,manual_cut=sample(missing)
        only_ident,ident_cut=sample(extra)
        diff={"manual_only_bills":sum(missing.values()),
              "ident_only_bills":sum(extra.values()),
              "manual_only_lines":only_manual,"ident_only_lines":only_ident,
              "truncated":manual_cut or ident_cut}
        return ("matched" if left==right else "manual_lines_mismatch"),diff
    except (sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
        return "manual_line_control_invalid",None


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

    # Manual source is immutable; the full automatic source is primary in the
    # reporting READ VIEW from activate_from. Never mutate stored daily_uploads.
    metadata={"service_state":"automatic_ready",
              "comparison_from":policy.get("comparison_from",policy["activate_from"]),
              "automatic_days":[],"blocked_days":[],"comparison_days":[]}
    fulls=c.execute("""
        SELECT h.day,h.full_snapshot_id,s.observed_at,latest.coverage
        FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id
        JOIN snapshots latest ON latest.stream_id=h.stream_id AND latest.snapshot_id=h.latest_snapshot_id
        WHERE h.stream_id=? AND h.invalidated=0 AND h.day>=?
          AND s.coverage='full_window' AND s.applied_at IS NOT NULL
        ORDER BY h.day
        """,(sid,metadata["comparison_from"])).fetchall()

    new_doctors=[];new_lab=[]
    manual_doctors={r["date"]:r for r in doctor_days}
    manual_lab={r["date"]:r for r in lab_days}
    # The full source snapshot is never rewritten. Keep both daily outputs
    # available to compare, including historically protected manual days.
    stage=sqlite3.connect(":memory:")
    try:
        stage.execute("CREATE TABLE daily_uploads(data_date TEXT PRIMARY KEY,normalized_json TEXT,services_sha256 TEXT)")
        for d,snap,observed,latest in fulls:
            comparison={"date":d,"snapshot_id":snap,
                        "manual_doctors":manual_doctors.get(d),
                        "manual_laboratory":manual_lab.get(d),
                        "automatic_doctors":None,"automatic_laboratory":None,
                        "status":"blocked","used_in_report":False}
            try:
                payload=from_wire(snapshot_rows(c,sid,snap,d),d,links,known)
                stage.execute("INSERT INTO daily_uploads VALUES(?,?,?)",(d,json.dumps(payload),snap))
                # Reuse the existing cents-based report algorithms for both
                # sources. No writes in either real database.
                doctors=doctor_service_totals.service_days(stage,mappings,ignored)
                laboratory=management_lab.service_days(stage)
                if not payload["items"] and not payload["retail_items"]:
                    # Full, explicitly empty snapshot day, not absent input.
                    laboratory=[{"date":d,"services":0.0,"orders":0}]
                v2.need(len(doctors)==len(laboratory)==1 and doctors[0]["complete"]
                        and laboratory[0]["services"] is not None
                        and laboratory[0]["orders"] is not None,"REPORT_PROJECTION")
                comparison["automatic_doctors"]=doctors[0]
                comparison["automatic_laboratory"]=laboratory[0]
                control=_manual_control(manual_doctors.get(d),manual_lab.get(d),doctors[0],laboratory[0])
                # Inspect the raw manual source for every date, including days
                # where an invalid manual file produced no normalized summary.
                line_control,detail=_manual_line_control(conn,d,payload,known)
                if detail is not None:
                    comparison["line_discrepancies"]=detail
                comparison["manual_line_control"]=line_control
                if line_control!="no_manual_control" and (
                    manual_doctors.get(d) is None or manual_lab.get(d) is None
                ):
                    control="manual_control_incomplete"
                elif control in ("matched","no_manual_control") and line_control not in ("matched","no_manual_control"):
                    control=line_control
                comparison["manual_control"]=control
                comparison["status"]="complete" if control in ("matched","no_manual_control") else "different"
                if d>=policy["activate_from"]:
                    if control not in ("matched","no_manual_control"):
                        # A valid IDENT snapshot is the automatic source.
                        # Keep the discrepancy for the later XLSX reconciliation.
                        comparison["reason"]="MANUAL_CONTROL_MISMATCH"
                    new_doctors.extend(doctors)
                    new_lab.extend(laboratory)
                    comparison["used_in_report"]=True
                    metadata["automatic_days"].append({"date":d,"observed_at":observed,
                        "latest_coverage":latest,"control":control})
            except v2.Rejected as exc:
                # An unmapped/new provider blocks only this day's aggregate,
                # never the raw IDENT snapshot or unrelated days.
                comparison["reason"]=exc.code
                metadata["blocked_days"].append(d)
            except (ValueError,TypeError,KeyError,ArithmeticError):
                comparison["reason"]="REPORT_PROJECTION"
                metadata["blocked_days"].append(d)
            finally:
                stage.execute("DELETE FROM daily_uploads")
                metadata["comparison_days"].append(comparison)
    finally:
        stage.close()
    # Only the read response prefers a complete IDENT day. Manual and IDENT
    # original bytes, versions and calculations remain independently available.
    doctors_by_day={r["date"]:r for r in doctor_days}
    lab_by_day={r["date"]:r for r in lab_days}
    for r in new_doctors:
        doctors_by_day[r["date"]]=r
    for r in new_lab:
        lab_by_day[r["date"]]=r
    return sorted(doctors_by_day.values(),key=lambda r:r["date"]), \
           sorted(lab_by_day.values(),key=lambda r:r["date"]), metadata


def _cash_fact_candidate(rows, registers):
    """Only proven positive fiscal receipts; no synthetic invoice or payer facts.

    LEGAL_BY_KKM uses the serial from the receipt, not the fiscal registration
    number in the register dictionary. The existing sender proves the pair.
    """
    sums = {"ooo": 0, "ip": 0}
    count = 0
    unresolved = 0
    for row in rows:
        d = row["data"]
        amount = v2.money(d["amount"], 10)
        if amount <= 0:
            continue
        # The approved rule excludes an explicitly absent linked KKM.
        # Ambiguous checks/unknown registers are still unresolved.
        if (d.get("source_status")=="no_fiscal_check" and d["kkm_id"] is None
                and d["kkm_number"] is None and d["operation_kind"]=="unknown"
                and d["status"]=="unknown"):
            continue
        legal = cash_payments.LEGAL_BY_KKM.get(d["kkm_number"])
        if (d["status"] != "posted" or d["operation_kind"] != "receipt"
                or d["source_kind"] != "PaymentsIn"
                or d["kkm_id"] not in registers or legal is None):
            unresolved += 1
            continue
        sums[legal] += amount
        count += 1
    # Match the existing cash core's two-decimal report boundary, after exact
    # integer accumulation at source precision. Do not round individual rows.
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec = 50
        money = lambda n: Decimal(n).scaleb(-10)
        core = {key: float(money(value)) for key, value in (
            ("cashOOO", sums["ooo"]), ("cashIP", sums["ip"]),
            ("cashTotal", sums["ooo"] + sums["ip"]))}
    return cash_payments.cash_core_payload(core), count, unresolved


CASH_CORE_FIELDS=("cashOOO","cashIP","cashTotal")


def _cash_core_cents(payload):
    v2.need(isinstance(payload,dict),"CASH_CORE_INVALID")
    result={field:_control_cents(payload[field]) for field in CASH_CORE_FIELDS}
    v2.need(all(0<=n<=9007199254740991 for n in result.values())
            and result["cashOOO"]+result["cashIP"]==result["cashTotal"],"CASH_CORE_SPLIT")
    return result


def _cash_register_ids(c,store):
    sid=registered_stream(store,"cash_registers_v1")
    if sid is None:
        return set()
    head=c.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(sid,)).fetchone()
    if head is None:
        return set()
    return {r[0] for r in c.execute(
        "SELECT external_id FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,head[0]))}


def paid_patient_day(token, direction, cash_dates, visit_dates):
    """The existing payer placement rule; membership must be proven separately."""
    def first(values):
        return min(values) if values else None
    direction_cash = first((cash_dates.get(direction) or {}).get(token))
    unallocated_cash = first((cash_dates.get("unallocated") or {}).get(token))
    any_cash = first((cash_dates.get("all") or {}).get(token))
    cash_day = direction_cash or unallocated_cash or any_cash
    visit_day = first((visit_dates.get(direction) or {}).get(token))
    if cash_day and visit_day:
        return max(cash_day, visit_day)
    return cash_day or visit_day


def automatic_paid_inputs(cash_rows, service_rows, visit_rows, links, known):
    """Normalize accepted IDENT facts into the established date input shape.

    This is not a new payer classifier. PaymentsIn.ID_Staffs is not the
    explicit performing-provider text in the old cash report. Keep positive
    cash timing in the all/unallocated bucket. A service/visit is a date
    input, not proof of positive paid membership. Use only a recorded
    service date or the exact linked visit, never a guessed invoice date.
    HMAC patient keys stay inside this function's caller; no name crosswalk.
    """
    cash_dates={key:defaultdict(set) for key in ("all","dent","structure","unallocated")}
    visit_dates={key:defaultdict(set) for key in ("dent","structure")}
    candidates={key:set() for key in ("dent","structure")}
    visits={}
    for row in visit_rows:
        d=row["data"]
        if d["status"]!="completed":
            continue
        key=row["external_id"]
        value=(d["patient_key"],d["provider_id"],d["visit_date"])
        v2.need(key not in visits or visits[key]==value,"PAYER_VISIT_CONFLICT")
        visits[key]=value
    for row in cash_rows:
        d=row["data"]
        if d["source_kind"]!="PaymentsIn" or v2.money(d["amount"],10)<=0:
            continue
        token=d.get("patient_key")
        if token:
            for key in ("all","unallocated"):
                cash_dates[key][token].add(d["operation_date"])
    for row in service_rows:
        d=row["data"]
        token=d.get("patient_key")
        if not token or d["status"]!="posted" or d["line_kind"]=="retail":
            continue
        options=known.get(links.get(d["provider_id"]),set())
        if len(options)!=1:
            continue
        direction,_=next(iter(options))
        if direction not in candidates:
            continue
        candidates[direction].add(token)
        service_day=d.get("service_date")
        visit=visits.get(d.get("visit_id"))
        if visit and visit[:2]==(token,d["provider_id"]):
            if service_day is None:
                service_day=visit[2]
            elif service_day!=visit[2]:
                continue
        if service_day:
            visit_dates[direction][token].add(service_day)
    return cash_dates,visit_dates,candidates


def project_automatic_paid_inputs(c,store,policy,mappings,ignored):
    """Connect automatic date evidence to the old placement function.

    Preserve coverage and return aggregate input availability in the existing
    owner technical controls. No payer membership is created from attendance,
    cash receipts or company-only allocations. The current registered
    profiles lack the old report's positive paid patient/provider summary.
    Therefore no unsupported paidPatients or average check is emitted.
    """
    start=policy.get("comparison_from",policy["activate_from"])
    windows={}
    for ds in ("cash_operations_v1","service_lines_v1","completed_visits_v1"):
        sid=registered_stream(store,ds)
        windows[ds]={}
        if sid is None:
            continue
        valid={r[0] for r in c.execute(
            "SELECT day FROM day_heads WHERE stream_id=? AND invalidated=0 "
            "AND full_snapshot_id=latest_snapshot_id",(sid,))}
        for day,coverage,_,applied,rows in v2.finished_fact_days(c,sid,start):
            if day in valid and coverage==v2.FULL and applied is not None:
                windows[ds][day]=rows
    known=approved_names(mappings,ignored)
    by_month=[]
    months=sorted({day[:7] for days in windows.values() for day in days})
    for month in months:
        days={ds:sorted(day for day in value if day.startswith(month+"-"))
              for ds,value in windows.items()}
        selected={ds:[row for day in days[ds] for row in value[day]]
                  for ds,value in windows.items()}
        cash_dates,visit_dates,candidates=automatic_paid_inputs(
            selected["cash_operations_v1"],selected["service_lines_v1"],
            selected["completed_visits_v1"],policy["provider_links"],known)
        # Month-local service timing only, just as in the original algorithm.
        for direction in visit_dates:
            for token,dates in visit_dates[direction].items():
                visit_dates[direction][token]={d for d in dates if d.startswith(month+"-")}
        placed={direction:{token for token in candidates[direction]
                    if token in cash_dates["all"] and
                    paid_patient_day(token,direction,cash_dates,visit_dates)}
                for direction in ("dent","structure")}
        by_month.append({"month":month,
                         "full_days":{ds:len(value) for ds,value in days.items()},
                         "positive_cash_patients":len(cash_dates["all"]),
                         "cash_and_service_candidates":len(placed["dent"]|placed["structure"]),
                         "both_directions_candidates":len(placed["dent"]&placed["structure"]),
                         "used_in_report":False})
    return {"state":"inputs_connected","membership":"unavailable",
            "reason":"PAID_PATIENT_PROVIDER_SUMMARY_UNAVAILABLE",
            "months":by_month}


def normalize_paid_period_membership(rows, start, end_exclusive, links, mappings, ignored):
    """Adapt the agreed Q08 patient_provider level, not cash/visit candidates.

    Only an independently confirmed exact MTD window can enter the existing
    paid-patient interval calculator. The other Q08 levels are controls, not
    extra patients. No new allocation, date placement or average-check rule.
    Stable IDENT patient keys never enter the public response.
    """
    first, end = v2.day(start), v2.day(end_exclusive)
    v2.need(first.day == 1 and end > first, "PAYER_PERIOD")
    last = end - timedelta(days=1)
    v2.need(first.month == last.month and first.year == last.year, "PAYER_PERIOD")
    known = approved_names(mappings, ignored)
    patients = defaultdict(set)
    pairs = set()
    totals = 0
    for row in rows:
        d = row["data"]
        v2.need(row["operation"] == "upsert" and d["evidence_complete"] is True
                and d["period_from"] == start and d["period_to_exclusive"] == end_exclusive,
                "PAYER_PERIOD_EVIDENCE")
        level = d["level"]
        v2.need(level in ("total", "provider", "patient_provider", "group_provider", "residual"),
                "PAYER_PERIOD_LEVEL")
        opening, billed, paid, closing = (v2.money(d[key], 10)
                                          for key in ("opening", "billed", "paid", "closing"))
        v2.need(opening + billed - paid == closing, "PAYER_PERIOD_BALANCE")
        if level == "total":
            v2.need(d["provider_id"] is None and d["patient_key"] is None,
                    "PAYER_PERIOD_TOTAL")
            totals += 1
        if level != "patient_provider":
            continue
        token, provider = d["patient_key"], d["provider_id"]
        v2.need(isinstance(token, str) and re.fullmatch(r"p-[0-9a-f]{64}", token)
                and isinstance(provider, str) and d["group_id"] is None,
                "PAYER_PERIOD_IDENTITY")
        v2.pk(provider)
        pair = (provider, token)
        v2.need(pair not in pairs, "PAYER_PERIOD_DUPLICATE")
        pairs.add(pair)
        # Exactly the existing positive paid patient-summary membership.
        if paid <= 0:
            continue
        name = provider_name(links, known, provider)
        direction, display = next(iter(known[name]))
        if direction == "ignore":
            continue
        # The existing interval normalizer expects its approved source alias.
        # Resolve only the already pinned provider link, never a patient name.
        alias = next((source for source, target in mappings[direction].items()
                      if target == display), None)
        v2.need(alias is not None, "PAYER_PERIOD_PROVIDER")
        patients[alias].add(token)
    # A total-only packet does not establish a complete patient-provider
    # level. A present, fully evidenced level with no positive rows is zero.
    v2.need(totals == 1 and pairs, "PAYER_PERIOD_MEMBERSHIP_UNAVAILABLE")
    return {"from": start, "to": last.isoformat(),
            "payload": {"paid_patient_evidence_complete": True,
                        "paid_patients": {name: sorted(tokens) for name, tokens in patients.items()}}}


def normalize_scoped_paid_membership(rows, start, end_exclusive, links, mappings, ignored):
    """Enumerated payer membership, independent of global monetary coverage.

    Known positive paid rows use the existing provider mapping. Unknown
    patient/provider pairs carry only a possibility, never an amount or a
    zero. An unlinked provider affects all medical scopes conservatively.
    The private sets are consumed by the existing interval/union calculator.
    """
    first,end=v2.day(start),v2.day(end_exclusive)
    last=end-timedelta(days=1)
    v2.need(first.day==1 and end>first and (first.year,first.month)==(last.year,last.month),
            "PAYER_PERIOD")
    known=approved_names(mappings,ignored)
    present=defaultdict(set);uncertain=defaultdict(set);unmapped=set()
    pairs=set();markers=0
    for row in rows:
        d=row["data"];status=d.get("source_status")
        v2.need(row["operation"]=="upsert" and d["period_from"]==start
                and d["period_to_exclusive"]==end_exclusive,"PAYER_PERIOD_EVIDENCE")
        if status in v2.Q08_INVENTORY_MARKERS:
            v2.need(row["external_id"]==v2.Q08_INVENTORY_MARKERS[status],"Q08_MEMBERSHIP_MARKER")
            markers+=1;continue
        v2.need(status in (v2.Q08_KNOWN_STATUS,v2.Q08_UNKNOWN_STATUS,v2.Q08_POSITIVE_MEMBERSHIP),
                "Q08_MEMBERSHIP_INVENTORY")
        token,provider=d["patient_key"],d["provider_id"]
        v2.need(isinstance(token,str) and re.fullmatch(r"p-[0-9a-f]{64}",token),"PAYER_PERIOD_IDENTITY")
        pair=(provider,token)
        v2.need(pair not in pairs,"PAYER_PERIOD_DUPLICATE");pairs.add(pair)
        if status==v2.Q08_KNOWN_STATUS:
            v2.need(d["evidence_complete"] is True and d["level"]=="patient_provider",
                    "Q08_KNOWN_EVIDENCE")
            if v2.money(d["paid"],10)<=0:
                continue
        else:
            v2.need(d["evidence_complete"] is False and all(d[k] is None for k in v2.Q08_MONEY_FIELDS),
                    "Q08_UNKNOWN_MONEY")
        try:
            name=provider_name(links,known,provider)
            direction,display=next(iter(known[name]))
        except (v2.Rejected,KeyError,StopIteration):
            unmapped.add(token);continue
        if direction=="ignore":
            continue
        alias=next((source for source,target in mappings[direction].items() if target==display),None)
        if alias is None:
            unmapped.add(token);continue
        (present if status in (v2.Q08_KNOWN_STATUS,v2.Q08_POSITIVE_MEMBERSHIP) else uncertain)[alias].add(token)
    v2.need(markers==1 and
            (not any(r["data"].get("source_status")==v2.Q08_POSITIVE_MEMBERSHIP for r in rows)
             or any(r["data"].get("source_status") in v2.Q08_POSITIVE_INVENTORIES for r in rows)),
            "Q08_MEMBERSHIP_INVENTORY")
    def payload(members):
        return {"paid_patient_evidence_complete":False,
                "paid_patients":{name:sorted(tokens) for name,tokens in members.items()}}
    return {"from":start,"to":last.isoformat(),"payload":payload(present),
            "scope_inventory":True,"uncertain":payload(uncertain),"unmapped":sorted(unmapped)}


def confirmed_paid_periods(c, store, policy, mappings, ignored, now=None):
    """Read accepted Q08 exact periods without changing the existing receiver.

    Q08 can use its independent protected store. Do not substitute
    company-only allocations or treat partial source evidence as complete.
    """
    sid = registered_stream(store, "paid_services_period_v1")
    if sid is None:
        return []
    # Q08 has its own approved historical window from 01.01.2026;
    # activation of the unrelated service projection is not a payer gate.
    start = "2026-01-01"
    windows = c.execute(
        "SELECT snapshot_id,start,end,coverage,applied_at,row_count,observed_at FROM snapshots "
        "WHERE stream_id=? AND dataset='paid_services_period_v1' AND start>=? "
        "ORDER BY last_seq DESC", (sid, start)).fetchall()
    seen = set()
    periods = []
    today=(now or datetime.now(timezone.utc)).astimezone(store.reg.zone).date()
    for snapshot, first, end, coverage, applied, count, observed in windows:
        key = (first, end)
        if key in seen:
            continue
        seen.add(key)
        # A newer partial observation of the exact period blocks an older
        # complete result for that period; other exact windows stay separate.
        if coverage not in (v2.FULL,"partial_window"):
            continue
        if coverage==v2.FULL and applied is None:
            continue
        try:
            last_day=v2.day(end)-timedelta(days=1)
            last=last_day.isoformat()
            observation=datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date()
            # A same-day observation is valid today, not a final historical
            # day. Once midnight passes, require the closed-period refresh.
            if v2.day(end)>observation and (last_day!=today or observation!=today):
                continue
            if coverage==v2.FULL and last < policy["activate_from"]:
                continue
            if c.execute("SELECT 1 FROM day_heads WHERE stream_id=? AND day>=? AND day<? "
                         "AND invalidated=1 LIMIT 1", (sid, first, end)).fetchone():
                continue
            rows = [json.loads(r[0]) for r in c.execute(
                "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? "
                "ORDER BY external_id", (sid, snapshot))]
            v2.need(len(rows) == count, "PAYER_PERIOD_ROW_COUNT")
            if coverage==v2.FULL:
                periods.append(normalize_paid_period_membership(
                    rows, first, end, policy["provider_links"], mappings, ignored))
            elif any(r["data"].get("source_status") in v2.Q08_INVENTORY_MARKERS for r in rows):
                periods.append(normalize_scoped_paid_membership(
                    rows, first, end, policy["provider_links"], mappings, ignored))
        except (ValueError, TypeError, KeyError, ArithmeticError):
            continue
    return sorted(periods, key=lambda source: source["to"])


def _cash_direction_cents(rows,registers,links,known):
    """Existing cash-report grouping by the independently validated source bill key.

    Report reference only; never use the matched bill to allocate payments
    to services or classify a free cash movement by PaymentsIn.ID_Staffs.
    A non-matching timestamp is a standalone cash row in the observed
    report grouping. Ambiguous bill or unmapped provider is unavailable.
    """
    totals=Counter()
    for row in rows:
        d=row["data"]
        amount=v2.money(d["amount"],10)
        if amount<=0:
            continue
        if d.get("source_status")=="no_fiscal_check" and d.get("kkm_id") is None:
            continue
        legal=cash_payments.LEGAL_BY_KKM.get(d.get("kkm_number"))
        v2.need(d.get("status")=="posted" and d.get("operation_kind")=="receipt"
                and d.get("source_kind")=="PaymentsIn" and d.get("kkm_id") in registers
                and legal is not None,"CASH_RECEIPTS_UNRESOLVED")
        count=d.get("cash_bill_match_count")
        v2.need(type(count) is int and count in (0,1),"CASH_DIRECTION_LINK_UNAVAILABLE")
        direction,name="ignore",""
        if count==1:
            v2.need(d.get("cash_bill_id") is not None,"CASH_DIRECTION_LINK_UNAVAILABLE")
            alias=provider_name(links,known,d.get("cash_bill_provider_id"))
            direction,name=next(iter(known[alias]))
            v2.need(direction in ("dent","structure","lab","ignore"),"CASH_DIRECTION")
        else:
            v2.need(d.get("cash_bill_id") is None and d.get("cash_bill_provider_id") is None,
                    "CASH_DIRECTION_LINK_UNAVAILABLE")
        totals[direction,name,legal]+=amount
    return Counter({k:_control_cents(v2.fmt(value,10)) for k,value in totals.items()})


def _cash_direction_fields(totals,core):
    """Existing report cash fields, constructed using integer cents."""
    v2.need(sum(n for (_,_,legal),n in totals.items() if legal=="ooo")==core["cashOOO"]
            and sum(n for (_,_,legal),n in totals.items() if legal=="ip")==core["cashIP"],
            "CASH_DIRECTION_RECONCILIATION")
    payload=cash_payments._blank_day()
    for (direction,name,legal),n in totals.items():
        v2.need(0<=n<=9007199254740991,"CASH_DIRECTION_RANGE")
        if direction in ("dent","structure"):
            staff,staff_legal,prefix=("dentists","dentistsLegal","dent") if direction=="dent" else (
                "clinicDocs","clinicDocsLegal","clinic")
            payload[staff][name]=payload[staff].get(name,0)+n
            entry=payload[staff_legal].setdefault(name,{"ooo":0,"ip":0})
            entry[legal]+=n
            payload["factMedicine"]+=n
            payload[prefix+("CashOOO" if legal=="ooo" else "CashIP")]+=n
        elif direction=="lab":
            payload["factLab"]+=n
            payload["labRevenue"]+=n
            payload["labLegal"][legal]+=n
            payload["labCashOOO" if legal=="ooo" else "labCashIP"]+=n
        else:
            payload["cashUnallocated"]+=n
    def rubles(value):
        if isinstance(value,dict):
            return {k:rubles(v) for k,v in value.items()}
        return value/100
    fields=("cashUnallocated","factMedicine","factLab","dentists","clinicDocs","labRevenue",
            "dentistsLegal","clinicDocsLegal","labLegal","dentCashOOO","dentCashIP",
            "clinicCashOOO","clinicCashIP","labCashOOO","labCashIP")
    return {k:rubles(payload[k]) for k in fields}


def merge_cash_core(conn,c,store,policy,records,now=None,mappings=None,ignored=None):
    """One automatic cash source per exact MTD period.

    Use a controlled current-day observation without claiming a closed day.
    Manual archives are comparison-only: never complete a missing automatic
    day by adding archived money, or relabel yesterday as today's total.
    """
    sid=registered_stream(store,"cash_operations_v1")
    if sid is None:
        return {},[]
    eligible={r[0] for r in c.execute(
        "SELECT day FROM day_heads WHERE stream_id=? AND invalidated=0 "
        "AND full_snapshot_id=latest_snapshot_id",(sid,))}
    today=(now or datetime.now(timezone.utc)).astimezone(store.reg.zone).date()
    fulls={}
    # The source independently covers the full calendar month even when the
    # service projection was activated part-way through that month.
    start=policy["activate_from"][:7]+"-01"
    for day,coverage,observed,applied,rows in v2.finished_fact_days(c,sid,start):
        if coverage==v2.FULL and applied is not None and day in eligible:
            fulls[day]=rows
        elif coverage=="partial_window" and day==today.isoformat():
            proof=c.execute(
                "SELECT b.raw FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id "
                "AND s.snapshot_id=h.latest_snapshot_id JOIN batches b ON b.stream_id=s.stream_id "
                "AND b.sequence=s.last_seq WHERE h.stream_id=? AND h.day=? AND h.invalidated=0",
                (sid,day)).fetchone()
            if proof is not None:
                packet=json.loads(proof[0])
                observation=datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date()
                if (observation==today and packet["query_sha256"] in v2.CASH_CORE_QUERIES
                        and packet["date_from"]==day
                        and packet["date_to_exclusive"]==(today+timedelta(days=1)).isoformat()
                        and packet["control"].get("cash_observed_complete") is True):
                    fulls[day]=rows
    if not fulls:
        return {},[]
    registers=_cash_register_ids(c,store)
    updates={}
    diagnostics=[]
    for month in sorted({day[:7] for day in fulls}):
        manual={}
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name='cash_receipts_daily'").fetchone():
            for day,raw in conn.execute(
                "SELECT data_date,payload_json FROM cash_receipts_daily WHERE substr(data_date,1,7)=?",(month,)):
                try:
                    manual[day]=_cash_core_cents(json.loads(raw))
                except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                    manual[day]=None
        auto={}
        direction_days={}
        known=approved_names(mappings,ignored or set()) if mappings is not None else None
        for day,rows in sorted(fulls.items()):
            if day[:7]!=month:
                continue
            try:
                payload,_,unresolved=_cash_fact_candidate(rows,registers)
                v2.need(not unresolved,"CASH_RECEIPTS_UNRESOLVED")
                candidate=_cash_core_cents(payload)
                control=("no_manual_control" if day not in manual else
                         "matched" if manual[day]==candidate else "different")
            except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                candidate=None
                control="comparison_impossible"
            # A damaged or differing manual control cannot suppress a valid
            # automatic day. An unresolved automatic fiscal receipt still can.
            if candidate is not None:
                auto[day]=candidate
                if known is not None:
                    try:
                        amounts=_cash_direction_cents(rows,registers,policy["provider_links"],known)
                        _cash_direction_fields(amounts,candidate)
                        direction_days[day]=amounts
                    except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                        pass
            diagnostics.append({"date":day,"control":control,"used_in_report":False})
        if not auto:
            continue
        days=auto
        targets=sorted(set(auto)|{day for day in records if day.startswith(month+"-")})
        total=dict.fromkeys(CASH_CORE_FIELDS,0)
        direction_total=Counter()
        direction_ready=known is not None
        used=set()
        cursor=date.fromisoformat(month+"-01")
        end=date.fromisoformat(targets[-1])
        while cursor<=end:
            day=cursor.isoformat()
            if day not in days:
                break
            for field in CASH_CORE_FIELDS:
                total[field]+=days[day][field]
            direction_ready=direction_ready and day in direction_days
            if direction_ready:
                direction_total.update(direction_days[day])
            if day in auto:
                used.add(day)
            if day in targets and day>=policy["activate_from"] and used:
                # Compare the saved MTD value, but use the complete automatic
                # day in the existing report cells without rewriting the XLSX.
                record=records.get(day,{})
                try:
                    matches=all(record.get(field) in (None,"") or
                                _control_cents(record[field])==total[field]
                                for field in CASH_CORE_FIELDS)
                    mtd_control="matched" if matches else "different"
                except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                    mtd_control="comparison_impossible"
                if all(n<=9007199254740991 for n in total.values()):
                    updates[day]={"date":day,**{field:total[field]/100 for field in CASH_CORE_FIELDS}}
                    if direction_ready:
                        try:
                            updates[day]["cash_report"]=_cash_direction_fields(direction_total,total)
                        except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                            direction_ready=False
                    for proof in diagnostics:
                        if proof["date"] in used:
                            proof["used_in_report"]=True
                        if proof["date"]==day:
                            proof["mtd_control"]=mtd_control
            cursor+=timedelta(days=1)
    return updates,diagnostics


def _visit_fact_candidate(rows, day):
    """Preserve completed facts even when the sender cannot classify visits."""
    categories = {"primary": completed_visit_totals.PRIMARY,
                  "repeat": completed_visit_totals.REPEAT[0],
                  "consulted": completed_visit_totals.REPEAT[1]}
    overall = dict.fromkeys(categories.values(), 0)
    unknown = 0
    seconds = 0
    for row in rows:
        d = row["data"]
        v2.need(d["visit_date"] == day and d["status"] == "completed",
                "VISIT_DAY")
        seconds += v2.money(d["actual_seconds"], 7)
        category = categories.get(d["visit_kind"])
        if category is None:
            unknown += 1
        else:
            overall[category] += 1
    counts = None if unknown else completed_visit_totals.day_counts(
        {"overall": {day: overall}}, day)
    return {"completed": len(rows), "actual_seconds": v2.fmt(seconds, 7),
            "unclassified": unknown,
            "primary": None if counts is None else counts[0],
            "repeat": None if counts is None else counts[1]}


def _cash_manual_control(conn, day, candidate, unresolved):
    if unresolved:
        return "comparison_impossible"
    try:
        row = conn.execute("SELECT payload_json FROM cash_receipts_daily "
                           "WHERE data_date=?", (day,)).fetchone()
        if row is None:
            return "no_manual_control"
        manual = json.loads(row[0])
        if not isinstance(manual, dict):
            return "comparison_impossible"
        expected = {key: _control_cents(manual[key]) for key in candidate}
        observed = {key: _control_cents(value) for key, value in candidate.items()}
        return "matched" if expected == observed else "different"
    except (sqlite3.Error, ValueError, TypeError, KeyError, ArithmeticError):
        return "comparison_impossible"


def _visit_manual_control(conn, day, candidate):
    try:
        row = conn.execute("SELECT normalized_json FROM daily_uploads "
                           "WHERE data_date=?", (day,)).fetchone()
        if row is None:
            return "no_manual_control"
        manual = completed_visit_totals.day_counts(json.loads(row[0]), day)
        if manual is None:
            return "comparison_impossible"
        if candidate["unclassified"]:
            # Agreement of the overall count never proves the two categories.
            return ("total_only_matched" if sum(manual) == candidate["completed"]
                    else "different")
        return ("matched" if manual == (candidate["primary"], candidate["repeat"])
                else "different")
    except (sqlite3.Error, ValueError, TypeError, KeyError, ArithmeticError):
        return "comparison_impossible"


def report_fact_controls(conn, c, store, start):
    """Read-view adapter for existing cash and completed-visit profiles.

    The currently pinned PR312 profiles are partial-only: PaymentsIn is not
    the full cash XLSX (invoice due and allocation are unavailable), and the
    wire visit_kind is unknown. The accepted fact components can be checked
    against the existing daily sources, but cannot overwrite report_data.
    Expose only aggregate control results, never source/patient/receipt IDs.
    """
    result = {"cash": [], "completed_visits": []}
    register_stream = registered_stream(store, "cash_registers_v1")
    registers = set()
    if register_stream:
        head = c.execute("SELECT snapshot_id FROM dictionary_heads "
                         "WHERE stream_id=?", (register_stream,)).fetchone()
        if head:
            registers = {r[0] for r in c.execute(
                "SELECT external_id FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",
                (register_stream, head[0]))}
    for dataset, key in (("cash_operations_v1", "cash"),
                         ("completed_visits_v1", "completed_visits")):
        sid = registered_stream(store, dataset)
        if sid is None:
            continue
        for day, coverage, observed, applied, rows in v2.finished_fact_days(c, sid, start):
            entry = {"date": day, "coverage": coverage, "observed_at": observed,
                     "used_in_report": False}
            if coverage == "unavailable":
                entry["control"] = "comparison_impossible"
                entry["reason"] = "SOURCE_UNAVAILABLE"
            elif dataset == "cash_operations_v1":
                core, count, unresolved = _cash_fact_candidate(rows, registers)
                entry.update(confirmed_receipts=count,
                             unresolved_positive_operations=unresolved,
                             control=_cash_manual_control(conn, day, core, unresolved),
                             reason="CASH_REPORT_INCOMPLETE")
            else:
                facts = _visit_fact_candidate(rows, day)
                entry.update(completed=facts["completed"],
                             unclassified=facts["unclassified"],
                             control=_visit_manual_control(conn, day, facts),
                             reason="VISIT_CLASSIFICATION_UNPROVEN" if facts["unclassified"]
                                    else "VISIT_REPORT_INCOMPLETE")
            # A finished partial or unavailable snapshot is not a full report,
            # even if the known aggregate exactly matches a manual reference.
            # Do not expose candidate money/counts as the displayed report.
            result[key].append(entry)
    return result


def _visit_day_projection(rows, day, links, known):
    facts = _visit_fact_candidate(rows, day)
    v2.need(not facts["unclassified"], "VISIT_CLASSIFICATION_UNPROVEN")
    counts = {"primary": facts["primary"], "repeat": facts["repeat"]}
    directions = dict.fromkeys(completed_visit_totals.DIRECTION_FIELDS, 0)
    for row in rows:
        d = row["data"]
        # Overall counts never depend on knowing a doctor or direction.
        name = links.get(d["provider_id"])
        targets = known.get(name, set())
        if len(targets)!=1:
            directions = dict.fromkeys(directions, None)
            break
        direction, _ = next(iter(targets))
        prefix = {"dent":"dent", "structure":"clinic"}.get(direction)
        if prefix:
            suffix = "Primary" if d["visit_kind"]=="primary" else "Repeat"
            directions[prefix+suffix] += 1
    counts.update(directions)
    return counts


def merge_completed_visits(conn, c, store, policy, records, mappings, ignored):
    """Replace only the existing six completed counters in the read-view.

    A complete, closed and applied R2 snapshot is required. Existing manual
    files compare independently; a damaged file or disagreement is recorded
    without suppressing valid automatic data. No daily gap is treated as a zero. Visit-only dates
    are returned as count-only read-view values, never financial records.
    No DB or original archive is modified.
    """
    sid = registered_stream(store,"completed_visits_v1")
    if sid is None:
        return {}, []
    known = approved_names(mappings, ignored)
    start = policy["activate_from"]
    fulls = {day: rows for day, coverage, _, applied, rows in
             v2.finished_fact_days(c, sid, start)
             if coverage==v2.FULL and applied is not None}
    if not fulls:
        return {}, []
    # Only authoritative day heads are eligible, including correction
    # invalidation. The newest partial/unavailable snapshot blocks stale use.
    eligible = {r[0] for r in c.execute(
        "SELECT day FROM day_heads WHERE stream_id=? AND invalidated=0 "
        "AND full_snapshot_id=latest_snapshot_id", (sid,))}
    fulls = {day: rows for day, rows in fulls.items() if day in eligible}
    if not fulls:
        return {}, []
    fields = ("primary","repeat",*completed_visit_totals.DIRECTION_FIELDS)
    def manual_days(month):
        result = {}
        for day, raw, marker in conn.execute(
            "SELECT data_date,normalized_json,completed_sha256 FROM daily_uploads "
            "WHERE substr(data_date,1,7)=?", (month,)):
            try:
                payload = json.loads(raw)
                counts = completed_visit_totals.day_counts(payload, day)
                if counts is None:
                    if marker:
                        result[day] = None
                    continue
                directions = completed_visit_totals.direction_day_counts(payload, day)
                result[day] = dict(zip(fields[:2],counts))
                result[day].update(directions or dict.fromkeys(fields[2:],None))
            except (ValueError,TypeError,KeyError,ArithmeticError):
                if marker:
                    result[day] = None
        return result
    updates = {}
    diagnostics = []
    for month in sorted({day[:7] for day in fulls}):
        manual = manual_days(month)
        automatic = {}
        for day, rows in sorted(fulls.items()):
            if day[:7]!=month:
                continue
            candidate = _visit_day_projection(rows, day, policy["provider_links"], known)
            current = manual.get(day)
            control = "no_manual_control"
            if day in manual:
                control = "matched" if current is not None and current==candidate else "different"
            used = all(candidate.get(field) is not None for field in fields)
            if used:
                automatic[day] = candidate
            diagnostics.append({"date":day,"control":control,"used_in_report":False,
                                "eligible":used})
        if not automatic:
            continue
        days = {day:counts for day,counts in manual.items() if counts is not None}
        days.update(automatic)
        targets = sorted({day for day in records if day.startswith(month+"-")} | set(automatic))
        if not targets:
            continue
        end = date.fromisoformat(targets[-1])
        cursor = date.fromisoformat(month+"-01")
        total = dict.fromkeys(fields,0)
        used_days = set()
        # A previous stored MTD count is not evidence for a missing individual
        # day. Only a contiguous set of daily facts can generate new MTD.
        while cursor<=end:
            day = cursor.isoformat()
            if day not in days:
                break
            value = days[day]
            for field in fields:
                total[field] = (total[field]+value[field]
                                if total[field] is not None and value[field] is not None else None)
            if day in automatic:
                used_days.add(day)
            if day in targets and used_days:
                # A missing management record is not a missing visit day.
                # The count-only result never fabricates financial values.
                updates[day] = completed_visit_totals.overlay_counts(
                    records.get(day,{}),day,{day:dict(total)})
                for entry in diagnostics:
                    if entry["date"] in used_days:
                        entry["used_in_report"] = True
            cursor += timedelta(days=1)
    return updates, diagnostics



def invoice_amounts(service_rows, allocation_rows, cash_rows):
    """Invoice amount, identified payments, and remaining amount.

    Read only already accepted financial facts. Payment identification uses
    the existing invoice/line IDs, not amount equality, a guessed FIFO or a
    patient-name match. An unlinked receipt is kept separate. The remaining
    amount after identified payments is a candidate, not confirmed debt
    when patient allocation coverage is incomplete.
    """
    bills = {}
    lines = {}
    allocations = set()
    receipts = set()
    unassigned = 0
    outside = 0

    for row in service_rows:
        d = row["data"]
        key = d["invoice_id"]
        lid = row["external_id"]
        cohort = (d["patient_key"], d["provider_id"], d["department_id"], d["report_date"])
        amount = v2.money(d["billed_amount"], 10)
        v2.need(d["status"]=="posted" and amount>=0 and lid not in lines,"INVOICE_LINE")
        bill = bills.setdefault(key,{"cohort":cohort,"billed":0,"paid":0,"company_paid":0,
                                     "patient_paid":0,"line_count":0})
        v2.need(bill["cohort"]==cohort,"INVOICE_COHORT")
        bill["billed"] += amount
        bill["line_count"] += 1
        lines[lid] = (key,amount)

    for row in allocation_rows:
        d = row["data"]
        rid = row["external_id"]
        v2.need(rid not in allocations,"INVOICE_DUPLICATE_ALLOCATION")
        allocations.add(rid)
        amount = v2.money(d["amount"],10)
        v2.need(amount>=0 and d["status"]=="posted","INVOICE_ALLOCATION")
        key = d["invoice_id"]
        if key not in bills:
            outside += amount
            continue
        bill = bills[key]
        line = lines.get(d["service_line_id"])
        v2.need(line is not None and line[0]==key and amount<=line[1]
                and d["patient_key"]==bill["cohort"][0]
                and d["provider_id"]==bill["cohort"][1]
                and d["recognition_date"]>=bill["cohort"][3],"INVOICE_ALLOCATION_LINK")
        bill["paid"] += amount
        bill["company_paid"] += amount

    # Cash operations remain cash operations. The current sender leaves
    # invoice_id null for PaymentsIn. Such rows cannot become paid invoices
    # by amount or patient equality, even if a control XLSX happens to match.
    for row in cash_rows:
        d = row["data"]
        rid = row["external_id"]
        v2.need(rid not in receipts,"INVOICE_DUPLICATE_RECEIPT")
        receipts.add(rid)
        amount = v2.money(d["amount"],10)
        key = d.get("invoice_id")
        if key is None:
            unassigned += amount
            continue
        if key not in bills:
            outside += amount
            continue
        bill = bills[key]
        patient, provider, department, _ = bill["cohort"]
        v2.need(d["status"]=="posted" and d["patient_key"]==patient and
                d["department_id"]==department and d["provider_id"] in (None,provider),
                "INVOICE_RECEIPT_LINK")
        bill["paid"] += amount
        bill["patient_paid"] += amount

    for bill in bills.values():
        # No guessing of a different invoice or hiding an overpayment.
        bill["remaining_after_identified"] = bill["billed"] - bill["paid"]
        bill["overpaid"] = max(0,-bill["remaining_after_identified"])
    return bills,unassigned,outside


def _invoice_fact_windows(c, store, dataset, start, allowed_coverage):
    """One latest finished snapshot per day, with explicit coverage."""
    sid = registered_stream(store,dataset)
    if sid is None:
        return {}
    days = {}
    for day,coverage,observed,applied,rows in v2.finished_fact_days(c,sid,start):
        if coverage not in allowed_coverage:
            continue
        if coverage==v2.FULL and applied is None:
            continue
        days[day] = (coverage,rows)
    return days


def project_invoice_amounts(c, store, policy, records):
    """Compute available invoice sums on the unchanged management read view.

    Identified paid and remaining-after-identified are tracked independently
    from the complete manual paid report. Use automatic billed values when
    every service day in the MTD interval is covered. Never manufacture a
    zero debt/paid report or change the meaning of its period closing balance.
    No patient IDs or invoice IDs leave the protected source projection.
    """
    start = policy.get("comparison_from",policy["activate_from"])
    services = _invoice_fact_windows(c,store,"service_lines_v1",start,{v2.FULL})
    if not services:
        return {"coverage":"unavailable","days":[]}
    cash = _invoice_fact_windows(c,store,"cash_operations_v1",start,{v2.FULL,"partial_window"})
    allocated = _invoice_fact_windows(c,store,"service_payment_allocations_v1",start,
                                      {v2.FULL,"partial_window"})
    # Build invoice cohorts from the complete observations, including old
    # invoices. Each latest snapshot row is consumed once. A date correction
    # that yields conflicting IDs fails closed instead of double counting.
    all_services = [row for day,(_,rows) in sorted(services.items()) for row in rows]
    all_allocated = [row for day,(_,rows) in sorted(allocated.items()) for row in rows]
    all_cash = [row for day,(_,rows) in sorted(cash.items()) for row in rows]
    bills,unassigned,outside = invoice_amounts(all_services,all_allocated,all_cash)
    money = lambda n: v2.fmt(n,10)
    invoice_days = defaultdict(lambda: {"billed":0,"identified_paid":0,"remaining_after_identified":0,
                                         "invoice_count":0,"overpaid":0})
    for bill in bills.values():
        day = bill["cohort"][3]
        item = invoice_days[day]
        item["invoice_count"] += 1
        for key in ("billed","remaining_after_identified","overpaid"):
            item[key] += bill[key]
        item["identified_paid"] += bill["paid"]

    days = []
    mtd = 0
    current_month = None
    contiguous = False
    last = None
    for day in sorted(services):
        month = day[:7]
        if month!=current_month:
            current_month, mtd = month,0
            contiguous = day==month+"-01"
        elif last is not None:
            contiguous = contiguous and date.fromisoformat(day)==date.fromisoformat(last)+timedelta(days=1)
        last = day
        item = invoice_days[day]
        mtd += item["billed"]
        entry = {"date":day,"invoice_count":item["invoice_count"],
                 **{key:money(item[key]) for key in ("billed","identified_paid","remaining_after_identified","overpaid")},
                 "paid_coverage":"partial","used_in_report":False}
        if contiguous and day>=policy["activate_from"] and day in records:
            # serviceBilled is the existing MTD field. No additional column.
            record = records[day]
            previous = record.get("serviceBilled")
            cents = _control_cents(money(mtd))
            v2.need(0<=cents<=9007199254740991,"INVOICE_REPORT_RANGE")
            try:
                entry["manual_billed_control"] = ("no_manual_control" if previous in (None,"") else
                    "matched" if _control_cents(previous)==cents else "different")
            except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                entry["manual_billed_control"] = "comparison_impossible"
            records[day] = dict(record,serviceBilled=cents/100)
            entry["used_in_report"] = True
        days.append(entry)
    return {"coverage":"partial","days":days,"unassigned_cash_net":money(unassigned),
            "identified_outside_invoice_history":money(outside),
            "reason":"PATIENT_INVOICE_ALLOCATION_UNAVAILABLE"}


def project_billed_core(c, store, policy):
    """Existing billedTotal row: MTD sum of posted service lines after discounts.

    Independent from partial invoice payment/debt attribution. Applied,
    non-invalidated snapshots only; a missing day is not zero. Never create
    or persist a report_data record.
    """
    sid=registered_stream(store,"service_lines_v1")
    if sid is None:
        return []
    start=policy.get("comparison_from",policy["activate_from"])
    heads=c.execute(
        "SELECT h.day,h.full_snapshot_id,s.observed_at "
        "FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id "
        "AND s.snapshot_id=h.full_snapshot_id WHERE h.stream_id=? "
        "AND h.invalidated=0 AND h.day>=? AND s.coverage='full_window' "
        "AND s.applied_at IS NOT NULL ORDER BY h.day",(sid,start))
    days={}
    for day,snap,observed in heads:
        rows=snapshot_rows(c,sid,snap,day)
        total=0
        for row in rows:
            d=row["data"]
            v2.need(d["report_date"]==day and d["status"]=="posted","BILLED_DAY")
            total+=v2.money(d["billed_amount"],10)
        days[day]=(total,observed)
    output=[]
    for month in sorted({day[:7] for day in days}):
        cursor=date.fromisoformat(month+"-01")
        total=0
        while cursor.isoformat() in days:
            day=cursor.isoformat()
            amount,observed=days[day]
            total+=amount
            if day>=policy["activate_from"]:
                cents=_control_cents(v2.fmt(total,10))
                v2.need(0<=cents<=9007199254740991,"BILLED_REPORT_RANGE")
                output.append({"date":day,"billedTotal":cents/100,"observed_at":observed})
            cursor+=timedelta(days=1)
    return output


def stream_metadata(c, store):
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
    return streams


def project(conn, doctor_days, lab_days, mappings, ignored, records=None, paid_periods=None):
    """Failure or unconfigured integration leaves the old API rows intact."""
    metadata={"service_state":"not_activated","automatic_days":[]}
    try:
        store=v2.configured_store()
        if store is None:
            return doctor_days,lab_days,None
        with store.connect() as c:
            c.execute("BEGIN")
            metadata["streams"]=stream_metadata(c,store)
            path=os.environ.get("AZ_IDENT_V2_SERVICE_POLICY")
            if not path:
                if not os.path.lexists(v2.DEFAULT_POLICY):
                    return doctor_days,lab_days,metadata
                path=v2.DEFAULT_POLICY
            if paid_periods is not None:
                try:
                    # Private backend-only input; never add patient keys to metadata.
                    policy=v2.private_config(path)
                    if registered_stream(store,v2.PAID_PERIOD_DATASET) is not None:
                        # Retain exact-period compatibility with a Q08-only
                        # synthetic/explicit test store.
                        paid_periods.extend(confirmed_paid_periods(c,store,policy,mappings,ignored))
                    else:
                        q08=v2.configured_paid_period_store(store)
                        if q08 is not None:
                            with q08.connect() as qc:
                                qc.execute("BEGIN")
                                metadata["streams"].extend(stream_metadata(qc,q08))
                                paid_periods.extend(confirmed_paid_periods(qc,q08,policy,mappings,ignored))
                except (OSError,sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["paid_period_reason"]="Q08_SOURCE_UNAVAILABLE"
            d,l,proof=merge_services(conn,c,store,v2.private_config(path),
                                     doctor_days,lab_days,mappings,ignored)
            metadata.update(proof)
            metadata["report_fact_controls"] = report_fact_controls(
                conn, c, store, proof["comparison_from"])
            if records is not None:
                try:
                    metadata["paid_patient_inputs"]=project_automatic_paid_inputs(
                        c,store,v2.private_config(path),mappings,ignored)
                except (sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["paid_patient_inputs"]={"state":"unavailable",
                        "reason":"PAYER_INPUT_PROJECTION_UNAVAILABLE"}
                try:
                    metadata["billed_core_days"]=project_billed_core(
                        c,store,v2.private_config(path))
                except (sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["billed_core_days"]=[]
                    metadata["billed_core_reason"]="BILLED_PROJECTION_UNAVAILABLE"
                try:
                    # Stage the overlay: malformed or incomplete source input
                    # cannot leave a half-updated response.
                    candidate_records = dict(records)
                    metadata["invoice_amounts"] = project_invoice_amounts(
                        c,store,v2.private_config(path),candidate_records)
                    records.update(candidate_records)
                except (sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["invoice_amounts"]={"coverage":"unavailable","days":[],
                                                 "reason":"INVOICE_PROJECTION_UNAVAILABLE"}
                try:
                    cash, cash_control = merge_cash_core(conn,c,store,v2.private_config(path),records,
                        mappings=mappings,ignored=ignored)
                    for day,entry in cash.items():
                        if day not in records or "cash_report" not in entry:
                            continue
                        # Preserve the old billed defaults before replacing
                        # cash input fields; no invoice or service allocation.
                        record=dict(records[day])
                        record.setdefault("billedMedicine",record.get("factMedicine",0))
                        record.setdefault("billedLab",record.get("factLab",record.get("labRevenue",0)))
                        record.setdefault("billedDentists",dict(record.get("dentists") or {}))
                        record.setdefault("billedClinicDocs",dict(record.get("clinicDocs") or {}))
                        record.setdefault("billedLabRevenue",record.get("labRevenue",record.get("factLab",0)))
                        record.update({field:entry[field] for field in CASH_CORE_FIELDS})
                        record.update(entry["cash_report"])
                        record["_cashAsOf"]=day
                        record["_cash_source"]="IDENT-007"
                        records[day]=record
                    metadata["cash_core_days"]=[cash[day] for day in sorted(cash)]
                    metadata["cash_core_control"]=cash_control
                    by_day={entry["date"]:entry for entry in cash_control}
                    for entry in metadata["report_fact_controls"]["cash"]:
                        proof_entry=by_day.get(entry["date"])
                        if proof_entry is not None:
                            entry["used_in_report"]=proof_entry["used_in_report"]
                            entry["control"]=proof_entry["control"]
                            # Only the three cash core fields have been replaced.
                            entry["reason"]="CASH_CORE_ONLY" if proof_entry["used_in_report"] else "CASH_CORE_NOT_REPLACED"
                except (sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["cash_core_days"]=[]
                    metadata["cash_core_reason"]="CASH_PROJECTION_UNAVAILABLE"
                try:
                    updates, visit_control = merge_completed_visits(
                        conn,c,store,v2.private_config(path),records,mappings,ignored)
                    # Keep finance/backup date selection on the existing
                    # report_data map. Independent visit-only dates travel
                    # solely as a six-counter MTD read-view.
                    fields = ("primary","repeat",*completed_visit_totals.DIRECTION_FIELDS)
                    metadata["completed_visit_days"] = [
                        {"date":day,**{field:updates[day][field] for field in fields}}
                        for day in sorted(updates)]
                    records.update({day:updates[day] for day in updates if day in records})
                    metadata["completed_visit_control"] = visit_control
                    by_day = {item["date"]:item for item in visit_control}
                    for entry in metadata["report_fact_controls"]["completed_visits"]:
                        proof_entry = by_day.get(entry["date"])
                        if proof_entry is None:
                            continue
                        entry["used_in_report"] = proof_entry["used_in_report"]
                        entry["control"] = proof_entry["control"]
                        entry["reason"] = (None if proof_entry["used_in_report"]
                                           else "VISIT_REPORT_NOT_REPLACED")
                except (sqlite3.Error, v2.Rejected, ValueError, TypeError, KeyError, ArithmeticError):
                    metadata["completed_visit_control"] = []
                    metadata["completed_visit_reason"] = "VISIT_PROJECTION_UNAVAILABLE"
            return d,l,metadata
    except v2.Rejected as exc:
        metadata.update(service_state="blocked",reason=exc.code)
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error):
        metadata.update(service_state="blocked",reason="PROJECTION_UNAVAILABLE")
    return doctor_days,lab_days,metadata
