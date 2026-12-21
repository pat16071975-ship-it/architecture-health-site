#!/usr/bin/env python3
"""Trace actual Q08 R5 provider money, archive sources and management display. No patient identities."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3,sys,os
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal as D
from datetime import date,datetime,timedelta
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==":memory:":return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith("file:") or not kw.get("uri") or "?mode=ro" not in database:raise RuntimeError("SQL_READ_ONLY_REQUIRED")
    c=real(database,*args,**kw);c.execute("PRAGMA query_only=ON");return c
sqlite3.connect=ro
import ident_az_v2 as v,ident_az_reports as r,report_storage as s,provider_resolution
from management_lab import is_lab_group
def emit(tag,value): print(tag+"="+json.dumps(value,ensure_ascii=False,default=str,separators=(",",":")),flush=True)
start="2026-12-01";end="2026-12-20";exclusive="2026-12-21"
care_end=datetime.now(ZoneInfo("Asia/Novosibirsk")).date().isoformat()
store=v.configured_store();assert store
q=store if r.registered_stream(store,"paid_services_period_v1") else v.configured_paid_period_store(store)
assert q,"Q08_STORE"
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+"?mode=ro",uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute("BEGIN")
    maps,ignored=s._management_doctor_provider_mappings(c)
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get("AZ_IDENT_V2_SERVICE_POLICY") or v.DEFAULT_POLICY)))
known=r.approved_names(maps,ignored)
links=policy["provider_links"]
directions={pid:next(iter(known[alias]))[0] for pid,alias in links.items() if len(known.get(alias,set()))==1}
names={};active={};targets=set();care=defaultdict(lambda:defaultdict(lambda:{"visits":0,"services":0,"billed":D(0),"latestVisit":None,"latestService":None}))
def provider(pid):
    return {"id":pid,"name":names.get(pid,"IDENT "+str(pid)),"active":active.get(pid),"direction":directions.get(pid,"unmapped")}
def days(c,sid,until):
    heads=dict(c.execute("SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day BETWEEN ? AND ?",(sid,start,until)))
    for day,cov,obs,applied,rows in v.finished_fact_days(c,sid,start):
        if day>until:break
        if not heads.get(day,1) and cov in ("partial_window","full_window"):yield day,cov,obs,rows
def key_ok(key):return isinstance(key,str) and key.startswith("p-") and len(key)==66
payments=defaultdict(lambda:{"patient":D(0),"corporate":D(0)})
unlinked=defaultdict(lambda:{"patient":D(0),"corporate":D(0)})
with store.connect() as c:
    c.execute("BEGIN");assert c.execute("PRAGMA query_only").fetchone()[0]==1
    sid=r.registered_stream(store,"providers_v1");assert sid
    h=c.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(sid,)).fetchone();assert h
    for pid,line in c.execute("SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,h[0])):
        d=json.loads(line)["data"];names[pid]=d["display_name"];active[pid]=d.get("active")
    targets={pid for pid in names if active.get(pid) is False and directions.get(pid) in ("dent","structure")}
    # Include the two explicitly disputed IDs even if catalog status changed.
    for pid in ("17289","7889"):
        if pid in names:targets.add(pid)
    assert targets,"NO_INACTIVE_DOCTORS"
    aid=r.registered_stream(store,"service_payment_allocations_v1");assert aid
    corp=[];covs={}
    for day,cov,obs,rows in days(c,aid,end):
        covs[day]=cov
        for row in rows:
            d=row["data"]
            corp.append((day,row,d))
    counts=Counter(row["external_id"] for _,row,_ in corp)
    rejects=Counter();lab=D(0)
    for day,row,d in corp:
        pid=d.get("provider_id")
        if pid not in targets:continue
        val=D(d["amount"])
        if counts[row["external_id"]]!=1:
            rejects["duplicate_rows"]+=1;continue
        if row.get("operation")!="upsert" or d.get("recognition_date")!=day or d.get("status")!="posted" or d.get("source_kind")!="OrderServiceRelation" or row["external_id"]!="company:"+str(d.get("service_line_id")):
            rejects["invalid_rows"]+=1;continue
        group=d.get("group_path")
        if group and is_lab_group("/".join(group)):
            lab+=val;continue
        if not group:rejects["unknown_group_rows"]+=1
        key=d.get("patient_key")
        (payments[(pid,key)] if key_ok(key) else unlinked[pid])["corporate"]+=val
    emit("Q07_COVERAGE",{"from":start,"to":end,"days":len(covs),"full_days":sum(x=="full_window" for x in covs.values()),"excluded":rejects,"lab_excluded":lab,"quality":"known_only"})

sid=r.registered_stream(q,"paid_services_period_v1");assert sid
with q.connect() as c:
    c.execute("BEGIN");assert c.execute("PRAGMA query_only").fetchone()[0]==1
    h=c.execute("SELECT snapshot_id,last_seq,coverage,row_count,observed_at,first_seq FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end=? ORDER BY last_seq DESC LIMIT 1",(sid,start,exclusive)).fetchone()
    assert h and h[1]>=r.Q08_R5_FIRST_SEQUENCE,"Q08_EXACT_WINDOW_MISSING"
    assert h[5]>=r.Q08_R5_FIRST_SEQUENCE and v.ticks(h[4])>=v.ticks(r.Q08_R5_OBSERVED_FROM),"Q08_R5_REQUIRED"
    assert not c.execute("SELECT 1 FROM day_heads WHERE stream_id=? AND day BETWEEN ? AND ? AND invalidated=1 LIMIT 1",(sid,start,end)).fetchone(),"Q08_INVALIDATED"
    records=[json.loads(line) for (line,) in c.execute("SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,h[0]))]
    assert len(records)==h[3],"Q08_ROW_COUNT"
    status=Counter();seen=set();other_paid={}
    for row in records:
        d=row["data"];status[d.get("source_status","unknown")]+=1
        pid=d.get("provider_id");key=d.get("patient_key")
        if d.get("source_status")!="Q08_KNOWN" or d.get("level")!="patient_provider" or d.get("evidence_complete") is not True:continue
        assert d["period_from"]==start and d["period_to_exclusive"]==exclusive and row["operation"]=="upsert","Q08_PERIOD"
        assert key_ok(key) and (pid,key) not in seen,"Q08_IDENTITY";seen.add((pid,key))
        o,b,p,cl=(D(d[x]) for x in ("opening","billed","paid","closing"))
        assert o+b-p==cl,"Q08_BALANCE"
        if pid in targets and p!=0:payments[(pid,key)]["patient"]+=p
        if active.get(pid) is True and directions.get(pid) in ("dent","structure") and p!=0:other_paid[(key,pid)]=p
    emit("Q08_COVERAGE",{"from":start,"to":end,"sequence":h[1],"coverage":h[2],"statuses":status,"exact_known_rows_only":True})
patients={key for pid,key in payments}
# Also verify active clinicians from actual completed visits and posted service dates.
with store.connect() as c:
    c.execute("BEGIN");assert c.execute("PRAGMA query_only").fetchone()[0]==1
    for dataset in ("completed_visits_v1","service_lines_v1"):
        sid=r.registered_stream(store,dataset);assert sid
        coverage={};matches=[];counts=Counter()
        for day,cov,obs,rows in days(c,sid,care_end):
            coverage[day]=cov
            for row in rows:
                d=row["data"];key=d.get("patient_key")
                if key not in patients:continue
                counts[row["external_id"]]+=1
                pid=d.get("provider_id")
                if row.get("operation")!="upsert" or pid is None:continue
                if dataset=="completed_visits_v1":
                    if d.get("status")!="completed" or d.get("visit_date")!=day:continue
                    actual=day;val=D(0)
                else:
                    actual=d.get("service_date")
                    if d.get("status")!="posted" or not actual or not start<=actual<=care_end:continue
                    val=D(d["billed_amount"])
                matches.append((row["external_id"],key,pid,actual,val))
        for rid,key,pid,actual,val in matches:
            if counts[rid]!=1:continue
            item=care[key][pid]
            if dataset=="completed_visits_v1":
                item["visits"]+=1;item["latestVisit"]=max(item["latestVisit"] or actual,actual)
            else:
                item["services"]+=1;item["billed"]+=val;item["latestService"]=max(item["latestService"] or actual,actual)
        expected=[(date.fromisoformat(start)+timedelta(days=i)).isoformat() for i in range((date.fromisoformat(care_end)-date.fromisoformat(start)).days+1)]
        emit("CARE_COVERAGE",{"dataset":dataset,"from":start,"to":care_end,"full_days":sum(x=="full_window" for x in coverage.values()),"missing_or_partial":[x for x in expected if coverage.get(x)!="full_window"],"duplicate_matched_ids":sum(v>1 for v in counts.values())})

# Each old-doctor / patient amount belongs to exactly one evidence bucket.
# For multiple current clinicians list the set, not the amount once per person.
totals=defaultdict(lambda:{"patient":D(0),"corporate":D(0)})
grouped=defaultdict(lambda:{"count":0,"patient":D(0),"corporate":D(0),"witnesses":defaultdict(lambda:{"patients":0,"visits":0,"services":0,"latestVisit":None,"latestService":None})})
for (old,key),p in payments.items():
    if not p["patient"] and not p["corporate"]:continue
    for name,val in p.items():totals[old][name]+=val
    # Medical active providers of any direction. Non-doctor and unmapped
    # evidence recorded separately; never claim an inferred assignment.
    current=tuple(sorted(pid for pid,value in care[key].items() if pid!=old and active.get(pid) is True and directions.get(pid) in ("dent","structure") and (value["visits"] or value["services"])))
    unknown=tuple(sorted(pid for pid,value in care[key].items() if pid!=old and pid not in current and (value["visits"] or value["services"])))
    category="one_active_doctor" if len(current)==1 else "multiple_active_doctors" if current else "no_confirmed_active_doctor"
    k=(old,category,current,unknown)
    g=grouped[k];g["count"]+=1
    for name,val in p.items():g[name]+=val
    for pid in current:
        info=g["witnesses"][pid];v0=care[key][pid]
        info["patients"]+=1;info["visits"]+=v0["visits"];info["services"]+=v0["services"]
        for field in ("latestVisit","latestService"):
            if v0[field]:info[field]=max(info[field] or v0[field],v0[field])
for old,values in unlinked.items():
    for k,val in values.items():totals[old][k]+=val
    emit("UNLINKED",{"former":provider(old),"amount":values})
for (old,category,current,unknown),g in sorted(grouped.items()):
    emit("PATIENT_TRANSFER_EVIDENCE",{"former":provider(old),"classification":category,"patients":g["count"],"patient_paid":g["patient"],"corporate_paid":g["corporate"],"combined":g["patient"]+g["corporate"],"current_doctors":[{**provider(pid),**g["witnesses"][pid]} for pid in current],"other_seen_providers":[provider(pid) for pid in unknown]})
for pid,value in sorted(totals.items()):
    check={k:sum(g[k] for (old,*_),g in grouped.items() if old==pid)+unlinked.get(pid,{}).get(k,D(0)) for k in ("patient","corporate")}
    assert value==check,"TOTAL_RECONCILIATION"
    emit("FORMER_TOTAL",{"provider":provider(pid),**value,"combined":value["patient"]+value["corporate"]})
# Same patients can have separate credited amounts for new clinicians;
# deduplicate patient/provider pairs across all former-doctor groups.
actual=defaultdict(lambda:{"patients":0,"patient_paid":D(0)})
for (key,pid),amount in other_paid.items():
    if key in patients:
        actual[pid]["patients"]+=1;actual[pid]["patient_paid"]+=amount
emit("SEPARATE_ACTIVE_DOCTOR_Q08",{"note":"Separate existing Q08 credits for the same patients; do not add them to former-doctor amounts or transfer any amount based on visits alone.","providers":[{**provider(pid),**v} for pid,v in sorted(actual.items())]})
emit("RECONCILIATION",{"inactive_medical_providers_checked":len(targets),"former_providers_with_money":len(totals),"distinct_patients_in_money_rows":len(patients),"patient_paid":sum(v["patient"] for v in totals.values()),"corporate_paid":sum(v["corporate"] for v in totals.values()),"groups_reconcile":True})
print("AZ_FORMER_PATIENT_TRANSITION=PASS; DATABASE_READ_ONLY; NO_SERVICE_CHANGES; NO_PATIENT_IDENTITIES",flush=True)
'''

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY,*sys.argv[1:]],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=300)
if __name__=='__main__':main()

