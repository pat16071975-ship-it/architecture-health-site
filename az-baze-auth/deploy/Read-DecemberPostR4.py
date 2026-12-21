#!/usr/bin/env python3
"""Read-only diagnosis of December cash, billed services, corporate allocations and report projections. No patient data printed."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r"""

import contextlib,json,sqlite3,os
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal as D
from datetime import datetime
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==":memory:":return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith("file:") or not kw.get("uri") or "?mode=ro" not in database:raise RuntimeError("SQL_READ_ONLY_REQUIRED")
    c=real(database,*args,**kw);c.execute("PRAGMA query_only=ON");return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r,ident_az_v2 as v,ident_ztl as z,provider_resolution,management_lab
def emit(tag,value):print(tag+"="+json.dumps(value,ensure_ascii=False,default=str,separators=(",",":")),flush=True)
start="2026-12-01";end="2026-12-20";exclusive="2026-12-21"
days=[f"2026-12-{n:02d}" for n in range(1,21)]
def dec(x):return D(str(x))
def same(a,b):return a is not None and b is not None and abs(dec(a)-dec(b))<D("0.000001")
def total(values):return sum((dec(x) for x in values),D(0))
store=v.configured_store();assert store
q=store if r.registered_stream(store,"paid_services_period_v1") else v.configured_paid_period_store(store)
assert q,"Q08_STORE"
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+"?mode=ro",uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute("BEGIN")
    maps,ignored=s._management_doctor_provider_mappings(c)
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get("AZ_IDENT_V2_SERVICE_POLICY") or v.DEFAULT_POLICY)))
    fresh=s._build_management_view(c);view=s.read_management_view(c)
    cache_same=all(view.get(k)==fresh.get(k) for k in ("doctor_paid_periods","downstream_rows","doctor_days","ident_status"))
    print("REPORT_CACHE_MATCH="+str(cache_same),flush=True)
    windows=[x for x in view["doctor_paid_periods"] if x.get("from")==start and x.get("to")==end]
    assert len(windows)==1 and windows[0].get("_patient_only_r5") is True,"R4_EXACT_WINDOW_MISSING"
    row=windows[0];down=view["downstream_rows"][end]
    status=view.get("ident_status") or {}
    zproj=s._automatic_ztl_paid_periods(view.get("lab_paid",[]))
    emit("REPORT_EXACT_WINDOW",{"from":start,"to":end,"directionPaid":row["directionPaid"],"unassignedPaid":row["unassignedPaid"],"patientDirectionPaid":row["patientDirectionPaid"],"originalCorporateDirectionPaid":row["originalCorporateDirectionPaid"],"companyCoverage":row["companyCoverage"],"paidThrough":down.get("paidThrough"),"paidDirection":down.get("paidDirection")})
    emit("REPORT_MTD",{k:down.get(k) for k in ("cashTotal","cashOOO","cashIP","billedTotal","primary","repeat","dentPrimary","dentRepeat","clinicPrimary","clinicRepeat","_cashPartial","_cashUnresolvedCount","_cashUnresolvedAmount","averageCash")})
    emit("ZTL_REPORT",next((x for x in zproj if x.get("source")=="ztl_paid_period_v1" and x.get("from")==start),None))
    with store.connect() as sc:
        sc.execute("BEGIN");assert sc.execute("PRAGMA query_only").fetchone()[0]==1
        psid=r.registered_stream(store,"providers_v1");assert psid
        head=sc.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(psid,)).fetchone();assert head
        catalog={pid:json.loads(line)["data"] for pid,line in sc.execute("SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(psid,head[0]))}
        index=r.doctor_company_index(sc,store,policy,maps,ignored)
        eligible=index["targets"];inactive=r.doctor_credit_inactive(index,start,end)
        raw_company,company_cov=r.doctor_company_period(index,start,end)
        known=r.approved_names(maps,ignored)
        directions={pid:next(iter(known[a])) for pid,a in policy["provider_links"].items() if len(known.get(a,set()))==1}
        display={}
        for pid,(direction,name) in eligible.items():
            group="dentists" if direction=="dent" else "clinicDocs"
            name=next(iter(s._management_paid_doctor_keys({"dentists":{name:0}},maps))) if group=="dentists" else name
            assert (group,name) not in display.values(),"DISPLAY_COLLISION"
            display[pid]=(group,name)
        def label(pid):return catalog.get(pid,{}).get("display_name") or (directions.get(pid) or ("",str(pid)))[1]
        bills=Counter();visits=defaultdict(Counter);raw_all=Counter();raw_corp=Counter();raw_lab=Counter();cash=Counter();coverage={};source_days={}
        regs=r._cash_register_ids(sc,store)
        for dataset in ("service_lines_v1","completed_visits_v1","service_payment_allocations_v1","cash_operations_v1"):
            sid=r.registered_stream(store,dataset);assert sid,dataset
            heads=dict(sc.execute("SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day BETWEEN ? AND ?",(sid,start,end)))
            found={};seen=set();dups=0;daily=Counter();excluded=Counter()
            for day,cov,obs,applied,records in v.finished_fact_days(sc,sid,start):
                if day>end:break
                if heads.get(day,1) or cov not in ("full_window","partial_window"):continue
                found[day]=cov
                if dataset=="cash_operations_v1":
                    vals,n,unresolved=r._cash_fact_candidate(records,regs)
                    for k,x in vals.items():
                        if k in ("cashTotal","cashOOO","cashIP"):cash[k]+=dec(x)
                    excluded["unresolved"]+=unresolved
                    daily[day]=dec(vals["cashTotal"])
                for rec in records:
                    rid=rec["external_id"]
                    if rid in seen:dups+=1;continue
                    seen.add(rid)
                    d=rec["data"];pid=d.get("provider_id") or "<unassigned>"
                    if dataset=="service_lines_v1" and rec.get("operation")=="upsert" and d.get("status")=="posted":
                        amt=dec(d["billed_amount"]);bills[pid]+=amt;daily[day]+=amt
                    elif dataset=="completed_visits_v1" and rec.get("operation")=="upsert" and d.get("status")=="completed":
                        visits[pid][d.get("visit_kind","unknown")]+=1
                    elif dataset=="service_payment_allocations_v1":
                        amt=dec(d["amount"])
                        gp=d.get("group_path");path="/".join(gp) if isinstance(gp,list) else str(gp or "")
                        lab=bool(path and management_lab.is_lab_group(path))
                        raw_all["lab_group" if lab else "other"]+=amt
                        if lab:raw_lab[pid]+=amt
                        else:raw_corp[pid]+=amt
            coverage[dataset]={"available":len(found),"full":sum(x=="full_window" for x in found.values()),"missing":[d for d in days if d not in found],"partial":[d for d in days if found.get(d)=="partial_window"],"duplicate_ids":dups,"excluded":dict(excluded)}
            if daily:source_days[dataset]=dict(daily)
    emit("SOURCE_COVERAGE",coverage)
    emit("SOURCE_CASH",dict(cash))
    emit("SOURCE_BILLED",{"known_total":total(bills.values()),"by_day":source_days.get("service_lines_v1",{})})
    emit("Q07_RAW",{"group_totals":dict(raw_all),"eligible_medical":total(D(x)/10**10 for x in raw_company.values()),"coverage":company_cov})
    sid=r.registered_stream(q,"paid_services_period_v1");assert sid
    with q.connect() as qc:
        qc.execute("BEGIN");assert qc.execute("PRAGMA query_only").fetchone()[0]==1
        h=qc.execute("SELECT snapshot_id,last_seq,coverage,row_count,observed_at,first_seq FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end=? ORDER BY last_seq DESC LIMIT 1",(sid,start,exclusive)).fetchone()
        assert h and h[1]>=r.Q08_R5_FIRST_SEQUENCE,"Q08_EXACT_WINDOW"
        rr=[json.loads(line) for (line,) in qc.execute("SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? ORDER BY external_id",(sid,h[0]))]
        assert len(rr)==h[3],"Q08_ROW_COUNT"
        accepted=r.normalize_r5_doctor_money(rr,start,exclusive,policy["provider_links"],maps,ignored)
        q08=Counter();q08billed=Counter();statuses=Counter()
        for rec in rr:
            d=rec["data"];statuses[d.get("source_status","unknown")]+=1
            if d.get("level")!="patient_provider" or d.get("source_status")!="Q08_KNOWN":continue
            pid=d["provider_id"];q08[pid]+=dec(d["paid"]);q08billed[pid]+=dec(d["billed"])
        emit("Q08_EXACT_SOURCE",{"sequence":h[1],"coverage":h[2],"rows":h[3],"observed":h[4],"statuses":dict(statuses),"known_paid_all_providers":total(q08.values())})
    ins=Counter();outs=Counter()
    for move in row.get("transferred",[]):
        ins[move["toId"]]+=dec(move["amount"]);outs[move["fromId"]]+=dec(move["amount"])
    results=[];direction_billed=Counter();direction_q08=Counter();direction_q07=Counter();direction_final=Counter();failures=[] if cache_same else ["cache_mismatch"]
    all_ids=set(bills)|set(visits)|set(q08)|set(raw_company)|set(ins)|set(outs)|set(raw_corp)|set(raw_lab)
    for pid in sorted(all_ids,key=lambda x:((directions.get(x) or ("unmapped",""))[0],label(x))):
        direction=(directions.get(pid) or ("unmapped",""))[0]
        direction_billed[direction]+=bills[pid];direction_q08[direction]+=q08[pid];direction_q07[direction]+=D(raw_company[pid] if pid in raw_company else 0)/10**10
        result={"id":pid,"name":label(pid),"alias":(directions.get(pid) or ("",None))[1],"direction":direction,"active":catalog.get(pid,{}).get("active"),"billed_known":bills[pid],"q08_billed_patient_only":q08billed[pid],"primary":visits[pid]["primary"],"repeat":visits[pid]["repeat"]+visits[pid]["consulted"],"q08_original":q08[pid],"q07_original":D(raw_company.get(pid,0))/10**10,"q07_nonlab_raw":raw_corp[pid],"q07_lab_raw":raw_lab[pid],"transfer_in":ins[pid],"transfer_out":outs[pid]}
        if pid in display:
            group,name=display[pid];result["report_name"]=name
            p=row["patientPaid"][group].get(name,0);co=row["corporatePaid"][group].get(name,0);paid=row[group].get(name,0)
            exp_p=D(0) if pid in inactive else q08[pid]
            exp_co=(D(0) if pid in inactive else D(raw_company.get(pid,0))/10**10)+ins[pid]
            orig=row["originalPatientPaid"][group].get(name,0)
            ok=all(same(a,b) for a,b in ((orig,q08[pid]),(p,exp_p),(co,exp_co),(paid,exp_p+exp_co)))
            result.update({"patient_assigned":p,"company_assigned":co,"report_paid":paid,"expected_paid":exp_p+exp_co,"match":ok})
            direction_final[direction]+=dec(paid)
            if not ok:failures.append(pid)
        results.append(result)
        emit("DOCTOR_CHECK",result)
    for group,di,field in (("dentists","dent","dentistry"),("clinicDocs","structure","structure")):
        expected=direction_q08[di]+direction_q07[di]
        actual=direction_final[di]+dec(row["unassignedPaid"][group])
        # Every projected doctor key must be attributed exactly once.
        covered_names={name for g,name in display.values() if g==group}
        unmapped_names=set(row[group])-covered_names
        ok=same(expected,actual) and same(actual,row["directionPaid"][group]) and same(actual,down["paidDirection"][field]) and not unmapped_names
        if not ok:failures.append("direction_"+di)
        emit("DIRECTION_CHECK",{"direction":di,"billed_known":direction_billed[di],"q08":direction_q08[di],"q07":direction_q07[di],"assigned_doctors":direction_final[di],"unassigned":row["unassignedPaid"][group],"expected_total":expected,"report_total":row["directionPaid"][group],"downstream_total":down["paidDirection"][field],"unmapped_display_count":len(unmapped_names),"match":ok})
    emit("BILLED_DIRECTION_TOTALS",dict(direction_billed))
    emit("AUDIT_RESULT",{"provider_checks":sum("match" in x for x in results),"failures":failures,"credited_medical_check":"PASS" if not failures else "FAIL","source_billed_complete":coverage["service_lines_v1"]["full"]==20,"source_q07_coverage":"known_only","cash_is_separate":True})
ztl=z.read_latest()
if ztl:
    item=next((x for x in ztl["months"] if x["period_from"]==start),None)
    if item:emit("ZTL_SOURCE",{"from":item["period_from"],"to_exclusive":item["period_to_exclusive"],"exact_target_period":item["period_to_exclusive"]==exclusive,"patient_paid":item.get("patient_paid"),"corporate_paid":item.get("corporate_paid"),"combined_paid":item.get("combined_paid"),"coverage":ztl["coverage"]})
print("AZ_POST_R4_DECEMBER_AUDIT=COMPLETE; DATABASE_READ_ONLY; NO_SERVICE_CHANGES; NO_PATIENT_IDENTITIES",flush=True)

"""
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=600)
if __name__=='__main__':main()

