#!/usr/bin/env python3
"""Combine disjoint Q08 R5 patient money and known Q07 corporate recognition. Report only."""
import ast,copy,fcntl,grp,hashlib,http.client,json,os,pwd,re,shutil,stat,subprocess as sp,sys,tempfile,time
from pathlib import Path
R=Path('/opt/az-baze-auth'); SITE=Path('/var/www/az-baze.ru/reports'); U='az-baze-auth.service'; V=R/'venv/bin/python'
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:100])
    return s.replace(a,b,1)
def alter(s,name,f):
    node=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name]
    need(len(node)==1,'FUNCTION '+name); n=node[0]; lines=s.splitlines(True)
    return ''.join(lines[:n.lineno-1])+f(''.join(lines[n.lineno-1:n.end_lineno]))+''.join(lines[n.end_lineno:])

HELPERS=r'''
def doctor_company_index(c, store, policy, mappings, ignored):
    """Known Q07 recognition only. Never infer a cash date or a complete window."""
    from collections import Counter, defaultdict
    from datetime import datetime
    from management_lab import is_lab_group
    sid=registered_stream(store,"service_payment_allocations_v1")
    known=approved_names(mappings,ignored)
    targets={}
    for pid,alias in policy["provider_links"].items():
        choices=known.get(alias,set())
        if len(choices)==1:
            targets[pid]=next(iter(choices))
    claims=Counter(targets.values())
    targets={pid:t for pid,t in targets.items() if t[0] in ("dent","structure") and claims[t]==1}
    valid_days=set(); candidates=[]; counts=Counter(); issues=Counter()
    if sid:
        heads=dict(c.execute("SELECT day,invalidated FROM day_heads WHERE stream_id=?",(sid,)))
        # Count identities before filtering categories to exclude conflicting
        # movements of the same source line between days, people or directions.
        for day,cov,observed,applied,rows in v2.finished_fact_days(c,sid,"0001-01-01"):
            if heads.get(day,1) or cov not in ("full_window","partial_window"): continue
            if datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date().isoformat()<day: continue
            valid_days.add(day)
            for row in rows:
                d=row["data"]; key=row["external_id"]
                counts[key]+=1
                if (row.get("operation")!="upsert" or d.get("recognition_date")!=day
                    or d.get("status")!="posted" or d.get("source_kind")!="OrderServiceRelation"
                    or d.get("allocation_kind") not in ("direct","debt_payment")
                    or not isinstance(d.get("service_line_id"),str)
                    or not d["service_line_id"].startswith("osr:")
                    or key!="company:"+d["service_line_id"]):
                    issues[day]+=1; continue
                pid=d.get("provider_id"); group=d.get("group_path")
                if not isinstance(group,list) or not group or not all(isinstance(z,str) and z.strip() for z in group):
                    issues[day]+=1; continue
                if is_lab_group("/".join(group)) or known.get(policy["provider_links"].get(pid),set()) and any(t[0] in ("lab","ignore") for t in known[policy["provider_links"][pid]]): continue
                if pid not in targets:
                    issues[day]+=1; continue
                try: value=v2.money(d["amount"],10)
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    issues[day]+=1; continue
                candidates.append((day,key,pid,value,d.get("patient_key")))
    daily=defaultdict(Counter)
    entries=[]
    for day,key,pid,value,patient in candidates:
        if counts[key]!=1:
            issues[day]+=1; continue
        daily[day][pid]+=value
        entries.append((day,pid,value,patient))
    # Read a historical provider dictionary by the observation date, not the
    # current staff list for every old month. No retroactive reassignment of
    # previously closed months. The two explicitly confirmed former doctors
    # are an approved December correction; later active status wins.
    provider_sid=registered_stream(store,"providers_v1")
    states={}
    if provider_sid:
        for snap,observed in c.execute("SELECT snapshot_id,observed_at FROM snapshots WHERE stream_id=? AND applied_at IS NOT NULL ORDER BY last_seq",(provider_sid,)):
            local=datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date().isoformat()
            states[local]=snap
        latest=c.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(provider_sid,)).fetchone()
        latest=latest[0] if latest else None
    else: latest=None
    def status(snap):
        if not snap:return {}
        return {rid:json.loads(line)["data"].get("active") for rid,line in c.execute("SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(provider_sid,snap))}
    # Usually only a few dictionary heads; repeated same snapshot is read once.
    state_cache={snap:status(snap) for snap in set(states.values())|({latest} if latest else set())}
    as_of={day:state_cache[snap] for day,snap in states.items()}
    active_now=state_cache.get(latest,{})
    # Explicit, source-verified December exception, not the future routing rule.
    # Date bound is fixed so later visits cannot move old payments.
    former={"17289","7889"}
    recipients={"18419","18646"}
    pending={key for day,pid,value,key in entries if "2026-12-01"<=day<="2026-12-20" and pid in former and isinstance(key,str)}
    care=defaultdict(set)
    if pending:
        for dataset in ("completed_visits_v1","service_lines_v1"):
            sid2=registered_stream(store,dataset)
            if not sid2:continue
            heads2=dict(c.execute("SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day BETWEEN '2026-12-01' AND '2026-12-20'",(sid2,)))
            seen=Counter();witness=[]
            for day,cov,observed,applied,rows in v2.finished_fact_days(c,sid2,"2026-12-01"):
                if day>"2026-12-20":break
                if heads2.get(day,1) or cov not in ("full_window","partial_window"):continue
                for row in rows:
                    d=row["data"];key=d.get("patient_key")
                    if key not in pending:continue
                    seen[row["external_id"]]+=1
                    pid=d.get("provider_id")
                    if row.get("operation")!="upsert" or pid not in targets or active_now.get(pid) is not True:continue
                    if dataset=="completed_visits_v1":
                        if d.get("status")!="completed" or d.get("visit_date")!=day:continue
                    else:
                        actual=d.get("service_date")
                        if d.get("status")!="posted" or not actual or not "2026-12-01"<=actual<="2026-12-20":continue
                    witness.append((row["external_id"],key,pid))
            for rid,key,pid in witness:
                if seen[rid]==1:care[key].add(pid)
    routes={key:next(iter(ids)) for key,ids in care.items() if len(ids)==1 and next(iter(ids)) in recipients}
    return {"days":valid_days,"daily":daily,"targets":targets,"issues":issues,
            "entries":entries,"active_now":active_now,"as_of":as_of,"december_routes":routes}

def doctor_company_period(index,first,last):
    from collections import Counter
    from datetime import date,timedelta
    start,stop=date.fromisoformat(first),date.fromisoformat(last)
    if stop<start: raise ValueError("COMPANY_PERIOD")
    expected=(stop-start).days+1
    dates=[(start+timedelta(days=n)).isoformat() for n in range(expected)]
    values=Counter()
    for day in dates: values.update(index["daily"].get(day,{}))
    coverage={"quality":"known_only","present":sum(day in index["days"] for day in dates),
              "expected":expected,"excluded":sum(index["issues"].get(day,0) for day in dates)}
    return dict(values),coverage


def doctor_credit_inactive(index,first,last):
    # This change takes effect in December, never removes money from
    # historical months on the basis of today's employee status.
    if first<"2026-12-01":return set()
    states=index["as_of"]
    eligible=[day for day in states if day<=last]
    status=states[max(eligible)] if eligible else {}
    inactive={pid for pid,value in status.items() if value is False and pid in index["targets"]}
    if first[:7]=="2026-12":
        inactive.update(pid for pid in ("17289","7889") if pid in index["targets"])
    return inactive

def doctor_credit_allocate(index,first,last,patient_by_pid):
    """Allocate each known monetary unit exactly once, with no synthetic cash."""
    from collections import Counter
    inactive=doctor_credit_inactive(index,first,last)
    patient={};corporate=Counter();unassigned=Counter();patient_residual=Counter();moves=Counter()
    for pid,value in patient_by_pid.items():
        if pid in inactive and pid in index["targets"]:
            direction=index["targets"][pid][0]
            patient_residual[direction]+=value
            unassigned[direction]+=value
        else:patient[pid]=value
    for day,pid,value,key in index["entries"]:
        if not first<=day<=last:continue
        if pid not in inactive:
            corporate[pid]+=value;continue
        dest=None
        if "2026-12-01"<=day<="2026-12-20" and pid in ("17289","7889"):
            dest=index["december_routes"].get(key)
            if dest not in index["targets"] or dest in inactive or index["targets"][dest][0]!=index["targets"][pid][0]:dest=None
        if dest:
            corporate[dest]+=value;moves[(pid,dest)]+=value
        else:unassigned[index["targets"][pid][0]]+=value
    assert sum(patient.values())+sum(patient_residual.values())==sum(patient_by_pid.values()),"PATIENT_CONSERVATION"
    expected=sum(value for day,pid,value,key in index["entries"] if first<=day<=last)
    assert sum(corporate.values())+sum(unassigned.values())-sum(patient_residual.values())==expected,"COMPANY_CONSERVATION"
    return patient,dict(corporate),dict(unassigned),dict(patient_residual),moves

def doctor_company_money(patient,company):
    # Source units are exact 10-decimal integers, not binary floating-point sums.
    from decimal import Decimal
    return float(Decimal(str(patient))+Decimal(company)/Decimal(10**10))
'''

STORAGE=r'''
def _doctor_company_overlay(conn, rows, mappings, ignored):
    import os
    import ident_az_v2 as v2, ident_az_reports as r, provider_resolution
    if not any(row.get("_patient_only_r5") for row in rows): return rows
    store=v2.configured_store()
    if store is None: return rows
    policy=provider_resolution.effective_policy(conn,r.policy_value(v2.private_config(os.environ.get("AZ_IDENT_V2_SERVICE_POLICY") or v2.DEFAULT_POLICY)))
    with store.connect() as c:
        c.execute("BEGIN")
        index=r.doctor_company_index(c,store,policy,mappings,ignored)
    output=[]
    for row in rows:
        if not row.get("_patient_only_r5"):
            output.append(row); continue
        raw_company,coverage=r.doctor_company_period(index,row["from"],row["to"])
        patient_raw={k:dict(row[k]) for k in ("dentists","clinicDocs")}
        patient={k:dict(v) for k,v in patient_raw.items()}
        company={"dentists":{},"clinicDocs":{}}
        patient_units={}
        display={}
        for pid,(direction,name) in index["targets"].items():
            key="dentists" if direction=="dent" else "clinicDocs"
            projected=_management_paid_doctor_keys({"dentists":{name:0}},mappings) if key=="dentists" else {name:0}
            name=next(iter(projected));display[pid]=(key,name)
            if name in patient[key]:
                from decimal import Decimal
                # Prior projection returns float; use decimal units for exact cents.
                patient_units[pid]=int(Decimal(str(patient[key][name]))*10**10)
        assigned,corp,residual,patient_resid,moves=r.doctor_credit_allocate(index,row["from"],row["to"],patient_units)
        for pid in patient_units:
            key,name=display[pid]
            if pid not in assigned:patient[key].pop(name,None)
        for pid,value in corp.items():
            key,name=display[pid]
            if name in company[key]:raise ValueError("COMPANY_DISPLAY_COLLISION")
            company[key][name]=r.doctor_company_money(0,value)
        total={k:dict(v) for k,v in patient.items()}
        for pid,value in corp.items():
            key,name=display[pid];total[key][name]=r.doctor_company_money(patient[key].get(name,0),value)
        rem={"dentists":r.doctor_company_money(0,residual.get("dent",0)),"clinicDocs":r.doctor_company_money(0,residual.get("structure",0))}
        rem_patient={"dentists":r.doctor_company_money(0,patient_resid.get("dent",0)),"clinicDocs":r.doctor_company_money(0,patient_resid.get("structure",0))}
        from decimal import Decimal
        def combined(values,rest):
            return {k:float(sum((Decimal(str(v)) for v in values[k].values()),Decimal(str(rest[k])))) for k in ("dentists","clinicDocs")}
        output.append(dict(row,**total,patientPaid=patient,corporatePaid=company,companyCoverage=coverage,
            originalPatientPaid=patient_raw,unassignedPaid=rem,unassignedPatientPaid=rem_patient,
            directionPaid=combined(total,rem),patientDirectionPaid=combined(patient,rem_patient),
            transferred=[{"fromId":a,"toId":b,"amount":r.doctor_company_money(0,v)} for (a,b),v in sorted(moves.items())],
            originalCorporateDirectionPaid={key:r.doctor_company_money(0,sum(v for pid,v in raw_company.items() if display[pid][0]==key)) for key in ("dentists","clinicDocs")}))
    return output

def _doctor_credit_direction_view(view):
    """Private aggregate input to the existing paidDirection interval selector.

    Doctor maps presented to clients remain genuine doctor maps. The subtotal
    key below exists only in this new local view, never in the published
    doctor_paid_periods, and is consumed only by _paid_direction_at.
    """
    periods=[]
    for row in view["doctor_paid_periods"]:
        if not row.get("_patient_only_r5"):
            periods.append(row);continue
        periods.append(dict(row,**{
            group:{"__az_direction_subtotal__":row["directionPaid"][group]}
            for group in ("dentists","clinicDocs")
        }))
    return dict(view,doctor_paid_periods=periods)
'''

def patch_reports(s):
    s=alter(s,'normalize_r5_doctor_money',lambda f:once(f,'return {"from":start,"to":last.isoformat(),**result}','return {"from":start,"to":last.isoformat(),"_patient_only_r5":True,**result}'))
    return s.rstrip()+"\n\n"+HELPERS
def patch_storage(s):
    # Preserve the old interval choice. Add only to a tagged R5 interval,
    # after existing display-name normalization and archive replacement.
    s=alter(s,'_merge_automatic_doctor_paid_periods',lambda f:once(f,'"clinicDocs": dict(row["clinicDocs"]),','"clinicDocs": dict(row["clinicDocs"]),\n            **({"_patient_only_r5": True} if row.get("_patient_only_r5") else {}),'))
    def f(t):
        a='_merge_automatic_doctor_paid_periods(_management_doctor_paid_periods(conn), automatic_paid_money_periods, mappings)'
        return once(t,a,'_doctor_company_overlay(conn, '+a+', mappings, ignored)')
    s=alter(s,'_build_management_view',f)
    def downstream(t):
        old='    for day,record in rows.items():\n        record["paidDirection"],record["paidThrough"]=_paid_direction_at(view,day,record)'
        new='    paid_direction_view=_doctor_credit_direction_view(view)\n    for day,record in rows.items():\n        record["paidDirection"],record["paidThrough"]=_paid_direction_at(paid_direction_view,day,record)'
        return once(t,old,new)
    s=alter(s,'_derive_downstream_report_rows',downstream)
    return s.rstrip()+"\n\n"+STORAGE
def patch_doctor(s):
    def build(t):
        t=once(t,"        catalog=provider_catalog(c,store,policy,maps,ignored)","        catalog=provider_catalog(c,store,policy,maps,ignored)\n        company_index=r.doctor_company_index(c,store,policy,maps,ignored)")
        t=once(t,"('service_lines_v1','completed_visits_v1')","('service_lines_v1','completed_visits_v1','service_payment_allocations_v1')")
        t=once(t,"'doctor-q08-r5-v2'","'doctor-q08-r5-company-transfer-r2'")
        t=once(t,"            paid_heads=[]","            company_sid=r.registered_stream(store,'service_payment_allocations_v1')\n            if company_sid:\n                heads.extend(('company_all',*tuple(x)) for x in c.execute('SELECT day,full_snapshot_id,latest_snapshot_id,invalidated FROM day_heads WHERE stream_id=? ORDER BY day',(company_sid,)))\n            for dataset in ('providers_v1','completed_visits_v1','service_lines_v1'):\n                stream=r.registered_stream(store,dataset)\n                if stream:\n                    heads.extend((dataset,'all',*tuple(x)) for x in c.execute('SELECT snapshot_id,last_seq,observed_at FROM snapshots WHERE stream_id=? ORDER BY last_seq DESC LIMIT 1',(stream,)))\n            paid_heads=[]")
        t=once(t,"                snapshot['months'][month]=data",'''                if r5_reconciliation:
                    first,end=bounds(month)
                    last=(end-timedelta(days=1)).isoformat()
                    raw_corp,coverage=r.doctor_company_period(company_index,first.isoformat(),last)
                    patients={pid:int(amount(z['paid'])*10**10) for pid,z in data['paid'].items() if pid in company_index['targets'] and z.get('paid') is not None}
                    pat,corp,residual,patient_resid,moves=r.doctor_credit_allocate(company_index,first.isoformat(),last,patients)
                    data['companyCoverage']=coverage
                    data['companyPaid']={pid:r.doctor_company_money(0,value) for pid,value in corp.items() if pid in snapshot['providers']}
                    data['unassignedCreditPids']=sorted(set(patients)-set(pat))
                    data['unassignedPaid']={dire:r.doctor_company_money(0,value) for dire,value in residual.items()}
                    data['directionPaid']={dire:r.doctor_company_money(0,sum(value for pid,value in patients.items() if company_index['targets'][pid][0]==dire)+sum(value for pid,value in raw_corp.items() if company_index['targets'][pid][0]==dire)) for dire in ('dent','structure')}
                snapshot['months'][month]=data''')
        return once(t,"for field in ('services','paid') for pid in m[field]","for field in ('services','paid','companyPaid') for pid in m.get(field,{})")
    def report(t):
        t=once(t,"            paid=m['paid'].get(pid,{})","""            paid=m['paid'].get(pid,{})
            corporate=m.get('companyPaid',{}).get(pid)
            patient=paid.get('paid')
            if pid in m.get('unassignedCreditPids',[]):patient=0
            if m.get('paidR5Reconciliation') and p['direction'] in ('dent','structure'):
                if corporate is not None and patient is None and not paid: patient=0
                if patient is not None:
                    paid=dict(paid,paid=money(amount(patient)+amount(corporate or 0)),source='IDENT Q08 R5 + Q07 (известные корпоративные зачёты)')
            """.rstrip())
        return once(t,"'paidSource':paid.get('source')","'paidSource':paid.get('source'),'patientPaid':patient,'corporatePaid':corporate,'companyCoverage':m.get('companyCoverage') if p['direction'] in ('dent','structure') else None")
    return alter(alter(s,'build_snapshot',build),'report_data',report)
def patch_period(s):
    # Exact current runtime received from vdska on December 21.
    # Preserve the existing directionPaidTotal resolver for every legacy part.
    old="""  function doctorPartsDirectionPaid(parts,type){
    if(!parts.length)return null;
    return directionPaidTotal(type,name=>doctorPartsPaid(parts,type,name));
  }"""
    new="""  function doctorPartsDirectionPaid(parts,type,patientOnly=false){
    if(!parts.length)return null;
    const field=patientOnly?'patientDirectionPaid':'directionPaid';
    const tagged=p=>p&&p[field]&&Object.hasOwn(p[field],type);
    if(!parts.some(tagged))return directionPaidTotal(type,name=>doctorPartsPaid(parts,type,name));
    const legacy=parts.filter(p=>!tagged(p));
    const values=parts.filter(tagged).map(p=>paidAmount(p[field][type]));
    if(legacy.length)values.push(directionPaidTotal(type,name=>doctorPartsPaid(legacy,type,name)));
    const known=values.filter(v=>v!==null);
    return known.length?known.reduce((sum,v)=>sum+v,0):null;
  }"""
    s=once(s,old,new)
    # Both date comparison and full-period views call addMetric. Override
    # directional revenue only for the already selected automatic parts.
    # Leave existing legacy amount selection and all other metrics untouched.
    anchor="      return pd.a||doctorMetric?getter(pd.a,pd.rows,pd):null;"
    inject="""      const creditType={dentRev:'dentists',clinicRev:'clinicDocs'}[key];
      if(creditType&&pd.paidParts?.some(p=>p.directionPaid&&Object.hasOwn(p.directionPaid,creditType)))
        return doctorPartsDirectionPaid(pd.paidParts,creditType);
"""
    s=once(s,anchor,inject+anchor)
    # Monthly comparison average retains the patient-only numerator.
    # Other date/period averages use the established cash numerator.
    for group,direction,rev in (('dentists','dent','dentRev'),('clinicDocs','structure','clinicRev')):
        a=f"doctorPartsDirectionPaid(m.paidParts,'{group}')/comparisonPayer(m,'{direction}')"
        s=once(s,a,f"doctorPartsDirectionPaid(m.paidParts,'{group}',true)/comparisonPayer(m,'{direction}')")
        need(s.count(f"pds,(a,rows,pd)=>doctorPartsDirectionPaid(pd.paidParts,'{group}'),fmtMoney,true,'{rev}',true")==1,'PERIOD_REVENUE_CALL '+rev)
        need(s.count(f"months,m=>dateDirectionPaid(m,'{group}'),fmtMoney,'{rev}',true")==1,'DATE_REVENUE_CALL '+rev)
    s=once(s,"  window.azDoctorDirectionPaid=doctorDirectionPaid;","  window.azDoctorDirectionPaid=doctorDirectionPaid;\n  window.azDoctorDirectionPaidForDate=(day,type)=>{const parts=doctorDatePaidParts(day);return parts.some(p=>p.directionPaid&&Object.hasOwn(p.directionPaid,type))?doctorPartsDirectionPaid(parts,type):null};")
    return s
def patch_template(s):
    a="payers=keys.map(m=>finance(m,'payers'));"
    s=once(s,a,a+"const patientPaid=keys.map(m=>finance(m,'patientPaid')??finance(m,'paid'));")
    s=once(s,"'Средняя зачтённая оплата на пациента',paid.map((v,i)=>v!=null&&payers[i]>0?v/payers[i]:null),sum(paid)!=null&&sum(payers)>0?sum(paid)/sum(payers):null","'Средняя зачтённая оплата на пациента',patientPaid.map((v,i)=>v!=null&&payers[i]>0?v/payers[i]:null),sum(patientPaid)!=null&&sum(payers)>0?sum(patientPaid)/sum(payers):null")
    # Overall direction total must include unassigned money regardless of hidden doctors.
    s=once(s,"['Зачтённые оплаты',stat('paid')]","['Зачтённые оплаты',keys.some(m=>D.months[m]?.directionPaid&&Object.hasOwn(D.months[m].directionPaid,$('direction').value))?overviewDisplay(overviewValue(keys.map(m=>{const dir=$('direction').value;const d=D.months[m];return ['dent','structure'].includes(dir)&&d?.directionPaid&&Object.hasOwn(d.directionPaid,dir)?d.directionPaid[dir]:overviewValue(values.map(v=>v.paid[keys.indexOf(m)])).value})),money):stat('paid')]")
    s=once(s,"const exactPaid=sum(paid),exactSalary=sum(salary),exactPayers=sum(payers);","const exactPaid=sum(paid),exactSalary=sum(salary),exactPayers=sum(payers),exactPatientPaid=sum(keys.map(m=>D.months[m]?.finance?.[p.id]?.patientPaid??D.months[m]?.finance?.[p.id]?.paid??null));")
    s=once(s,"avg:exactPaid!=null&&exactPayers>0?exactPaid/exactPayers:null","avg:exactPatientPaid!=null&&exactPayers>0?exactPatientPaid/exactPayers:null")
    return s
def patch_index(s):
    s=once(s,'period-view.js?v=20261221-report-ui-r1','period-view.js?v=20261221-company-transfer-r4')
    return once(s,"if(typeof LAB_PAID_PERIODS!=='undefined'){\n  const from=r.date.slice",'''for(const [field,type] of [['dentRev','dentists'],['clinicRev','clinicDocs']]){
  const amount=window.azDoctorDirectionPaidForDate?.(r.date,type);
  const inp=document.querySelector('[data-key="'+field+'"]');
  if(amount!=null&&inp){inp.value=money(amount);inp.readOnly=true}
}
if(typeof LAB_PAID_PERIODS!=='undefined'){
  const from=r.date.slice''')

# Compare actual on-host read-only projections before installing and before publishing.
WORKER=r'''
import ast,contextlib,json,sys,sqlite3
from pathlib import Path
from decimal import Decimal
root=Path(sys.argv[1]); mode=sys.argv[2]
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==":memory:":return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith("file:") or not kw.get("uri") or "?mode=ro" not in database:raise RuntimeError("SQL_READ_ONLY_REQUIRED")
    c=real(database,*args,**kw);c.execute("PRAGMA query_only=ON");return c
sqlite3.connect=ro
import ident_az_reports as r, report_storage as s, doctor_economics as d
def install_functions(module,filename,selected,variant):
    tree=ast.parse((root/variant/filename).read_text())
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in selected]
    assert set(n.name for n in nodes)==set(selected),"FUNCTION_SET"
    exec(compile(ast.Module(body=nodes,type_ignores=[]),filename,"exec"),module.__dict__)
parts=[(r,"ident_az_reports.py",["normalize_r5_doctor_money"],["doctor_company_index","doctor_company_period","doctor_company_money","doctor_credit_inactive","doctor_credit_allocate"]),
       (s,"report_storage.py",["_merge_automatic_doctor_paid_periods","_build_management_view","_derive_downstream_report_rows"],["_doctor_company_overlay","_doctor_credit_direction_view"]),
       (d,"doctor_economics.py",["build_snapshot","report_data"],[])]
def apply(variant):
    for module,filename,base,extra in parts:
        install_functions(module,filename,base+(extra if variant=="new" else []),variant)
def dec(x):return Decimal(str(x))
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+"?mode=ro",uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute("BEGIN")
    if mode in ("verify","post"):
        apply("old")
        before=s._build_management_view(c)
        previous=d.build_snapshot(c,None)
        payroll=d.payroll_sources();manual=d.load_manual()
        old_fin=d.report_data(source=payroll,manual=manual,snapshot=previous)
        apply("new")
    after=s._build_management_view(c)
    new=d.build_snapshot(c,None)
    report=d.report_data(source=d.payroll_sources(),manual=d.load_manual(),snapshot=new)
    rows=after["doctor_paid_periods"]
    assert len({(x["from"],x["to"]) for x in rows})==len(rows),"DUPLICATE_REPORT_INTERVAL"
    tagged=0; december_verified=False
    for row in rows:
        if not row.get("_patient_only_r5"):continue
        tagged+=1
        for group in ("dentists","clinicDocs"):
            p=row["patientPaid"][group];q=row["corporatePaid"][group];a=row[group]
            assert set(a)==set(p)|set(q),"COMPANY_KEY_SET"
            assert all(abs(dec(a[k])-dec(p.get(k,0))-dec(q.get(k,0)))<Decimal("0.000001") for k in a),"COMPANY_SUM"
        for group in ("dentists","clinicDocs"):
            amount=sum((dec(v) for v in row[group].values()),dec(row["unassignedPaid"][group]))
            original=sum((dec(v) for v in row["originalPatientPaid"][group].values()),dec(row["originalCorporateDirectionPaid"][group]))
            assert abs(amount-original)<Decimal("0.000001") and abs(amount-dec(row["directionPaid"][group]))<Decimal("0.000001"),"DIRECTION_MONEY_LOST_OR_DOUBLED"
        if row["from"]=="2026-12-01" and row["to"]=="2026-12-20":
            transfer={}
            for item in row["transferred"]:transfer[item["fromId"],item["toId"]]=dec(item["amount"])
            assert transfer=={("17289","18419"):Decimal(24000),("17289","18646"):Decimal(3000),("7889","18419"):Decimal(21400),("7889","18646"):Decimal(29600)},"DECEMBER_TRANSFER_EVIDENCE_CHANGED"
            assert dec(row["unassignedPaid"]["dentists"])==Decimal(58000),"DECEMBER_UNASSIGNED_CHANGED"
            assert not any(name.startswith(("Босак","Румянцева")) and amount for name,amount in row["dentists"].items()),"FORMER_DOCTOR_CREDIT_LEFT"
            december_verified=True
            print("DECEMBER_TRANSFER_CHECK="+json.dumps({"Filatova_added":45400,"Besedina_added":32600,"unassigned_dent":58000,"total_preserved":136000,"direction_total":row["directionPaid"]["dentists"]}),flush=True)
    assert tagged>0,"NO_AUTOMATIC_R5_PERIODS"
    assert december_verified,"DECEMBER_EXACT_WINDOW_MISSING"
    if mode in ("verify","post"):
        # Only the two authorized downstream credited-payment direction
        # fields may differ. The exact original interval selector and its
        # paidThrough marker must remain unchanged, as must every cash,
        # invoice, visit, payer, average and other report field.
        assert {k:v for k,v in before.items() if k not in ("doctor_paid_periods","downstream_rows")}=={k:v for k,v in after.items() if k not in ("doctor_paid_periods","downstream_rows")},"OTHER_REPORT_VALUES_CHANGED"
        dr0=before["downstream_rows"];dr1=after["downstream_rows"]
        assert set(dr0)==set(dr1),"DOWNSTREAM_DATES_CHANGED"
        # Independent control: original Q08 doctor maps + original corporate
        # direction amounts, never the redistributed doctor maps or residual.
        control=[]
        for row in rows:
            if not row.get("_patient_only_r5"):control.append(row);continue
            base=dict(row)
            for group in ("dentists","clinicDocs"):
                base[group]=dict(row["originalPatientPaid"][group])
                assert "__az_control_corporate__" not in base[group]
                base[group]["__az_control_corporate__"]=row["originalCorporateDirectionPaid"][group]
            control.append(base)
            # The existing selector must accept the complete subtotal of an
            # isolated, exact MTD interval. This catches name filtering or any
            # hidden restriction that would discard the internal subtotal.
            if row["from"]==row["to"][:7]+"-01":
                only=dict(after,doctor_paid_periods=[row],doctor_paid_snapshots={})
                day=row["to"]
                probe,through=s._paid_direction_at(s._doctor_credit_direction_view(only),day,{"date":day})
                for group,field in (("dentists","dentistry"),("clinicDocs","structure")):
                    target=dec(row["directionPaid"][group])
                    # An empty known-only zero may already be rendered as
                    # unknown by the old selector; preserve its semantics.
                    got=probe.get(field)
                    assert (got is None and target==0) or (got is not None and abs(dec(got)-target)<Decimal("0.000001")),("ISOLATED_DIRECTION_TOTAL",day,field)
        control_view=dict(after,doctor_paid_periods=control)
        changed=0
        for day in dr0:
            previous_row=dr0[day];actual=dr1[day]
            assert {k:v for k,v in previous_row.items() if k!="paidDirection"}=={k:v for k,v in actual.items() if k!="paidDirection"},("DOWNSTREAM_NON_CREDIT_CHANGED",day)
            p0=previous_row["paidDirection"];p1=actual["paidDirection"]
            want,through=s._paid_direction_at(control_view,day,actual)
            assert through==actual["paidThrough"],("DOWNSTREAM_CONTROL_DATE",day)
            if not isinstance(p0,dict):
                assert p0==p1==want,("DOWNSTREAM_DIRECTION_SHAPE",day)
                continue
            assert isinstance(p1,dict) and isinstance(want,dict) and set(p0)==set(p1)==set(want),("DOWNSTREAM_DIRECTION_KEYS",day)
            for field in p0:
                if field not in ("dentistry","structure"):
                    assert p0[field]==p1[field],("OTHER_DIRECTION_CHANGED",day,field);continue
                got,expected=p1[field],want[field]
                assert (got is None and expected is None) or (got is not None and expected is not None and abs(dec(got)-dec(expected))<Decimal("0.000001")),("DOWNSTREAM_DIRECTION_TOTAL",day,field,got,expected)
                changed+=p0[field]!=got
            if day=="2026-12-20":
                print("DECEMBER_DOWNSTREAM_CHECK="+json.dumps({"date":day,"paidDirection":p1,"paidThrough":actual["paidThrough"]},ensure_ascii=False),flush=True)
        print("DOWNSTREAM_CREDIT_TOTALS=PASS; DATES="+str(len(dr0))+"; AUTHORIZED_DIRECTION_CHANGES="+str(changed)+"; ALL_OTHER_FIELDS_UNCHANGED",flush=True)
        old={(x["from"],x["to"]):x for x in before["doctor_paid_periods"]}
        assert set(old)=={(x["from"],x["to"]) for x in rows},"PERIODS_CHANGED"
        for row in rows:
            prior=old[row["from"],row["to"]]
            if not row.get("_patient_only_r5"):
                assert row==prior,"ARCHIVE_OR_LEGACY_CHANGED"
            else:
                assert all(row["originalPatientPaid"][g]==prior[g] for g in ("dentists","clinicDocs")),"PATIENT_MONEY_CHANGED"
        assert set(previous["months"])==set(new["months"]),"ANALYTICS_MONTH_SET_CHANGED"
        for month, m in new["months"].items():
            oldm=previous["months"][month]
            assert oldm=={k:v for k,v in m.items() if k not in ("companyCoverage","companyPaid","unassignedCreditPids","unassignedPaid","directionPaid")},"PATIENT_ACCRUAL_VISIT_DATA_CHANGED"
            for pid,f in old_fin["months"][month]["finance"].items():
                n=report["months"][month]["finance"][pid]
                for k in ("salary","prosthetics","closing","payers"):
                    assert n[k]==f[k],"COST_BALANCE_PAYER_CHANGED"
                p=n.get("patientPaid")
                if f["paid"] is not None:assert p==(0 if pid in m.get("unassignedCreditPids",[]) else f["paid"]),"PATIENT_ANALYTICS_CHANGED"
                if n.get("corporatePaid") is not None and p is not None:
                    assert abs(dec(n["paid"])-dec(p)-dec(n["corporatePaid"]))<=Decimal("0.01"),"ANALYTICS_SUM"
        assert any(z.get("companyCoverage") for z in new["months"].values()),"NO_ANALYTICS_R5"
        if mode=="post":
            cached=s.read_management_view(c)
            assert cached["doctor_paid_periods"]==rows,"REPORT_CACHE_STALE"
            assert cached["downstream_rows"]==after["downstream_rows"],"DOWNSTREAM_CACHE_STALE"
    else:
        # Atomic normal snapshot publication. The runtime has already passed
        # the same live read-only old/new comparison. No financial DB updates.
        assert d.STATE==Path("/var/lib/az-baze/doctor-economics-v1"),"STATE_PATH"
        with d.lock("snapshot"):
            d.write_json(d.STATE/"snapshot.json",new)
            assert d.read_json(d.STATE/"snapshot.json",None)==new,"SNAPSHOT_VERIFY"
    print("DOCTOR_COMPANY_"+mode.upper()+"=PASS; R5_INTERVALS="+str(tagged)+"; ANALYTICS_MONTHS="+str(sum("companyCoverage" in z for z in new["months"].values()))+"; DB_READ_ONLY",flush=True)
'''

def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+p.name);return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(expected=None):
    for _ in range(25):
        try:
            den=tuple(status(p) for p in ('/reports/management/','/api/reports/data','/reports/doctor-economics/','/api/reports/doctor-economics'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in den) and (expected is None or expected==den):return den
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')
def context():
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-company-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);df=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(df)
        finally:os.close(df)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    den=health();env,identity=context()
    patches={R/'ident_az_reports.py':patch_reports,R/'report_storage.py':patch_storage,R/'doctor_economics.py':patch_doctor,
             R/'templates/doctor_economics.html':patch_template,SITE/'period-view.js':patch_period,SITE/'index.html':patch_index}
    old={p:read(p) for p in patches}
    need(sha(old[R/'ident_az_reports.py'])=='8d47aa75215b8c75aced679499b1e5e1dc7efd9445f2783d9eb694cfe9f8672b','REPORT_SOURCE_CHANGED')
    need(sha(old[R/'report_storage.py'])=='1d38fefc8f138f31be7459259c0f2b7a85502524bd2bf605f1553a9295ff8c6a','STORAGE_SOURCE_CHANGED')
    need(sha(old[SITE/'period-view.js'])=='750db5f43d195397ab3cdb51767903ac4e6790317c643a49c2ca9823fff5abd3','PERIOD_RUNTIME_CHANGED')
    need(sha(old[SITE/'index.html'])=='3a98106b01f18731aa51908374b0c853da3ea3a3bf239e386ab219aa43731c01','INDEX_RUNTIME_CHANGED')
    new={p:f(old[p].decode()).encode() for p,f in patches.items()}
    for p,b in new.items():
        if p.suffix=='.py':compile(b,str(p),'exec')
    with tempfile.TemporaryDirectory(prefix='az-company-check-') as name:
        stage=Path(name);os.chown(stage,0,identity['group']);os.chmod(stage,0o750)
        for tag,files in [('old',old),('new',new)]:
            folder=stage/tag;folder.mkdir(mode=0o755);os.chmod(folder,0o755)
            for p,b in files.items():
                if p.suffix=='.py':
                    q=folder/p.name;q.write_bytes(b);os.chmod(q,0o644)
        def run(mode):
            sp.run([str(V),'-B','-c',WORKER,str(stage),mode],cwd=R,env=env,check=True,timeout=600,**identity)
        run('verify')
        print('AZ_DOCTOR_TRANSFER_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        if input('Установить проверенное распределение оплат? (ДА/нет): ').strip().casefold()!='да':
            print('INSTALL_CANCELLED');return
        for p,b in old.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        backup=Path(tempfile.mkdtemp(prefix='doctor-company-transfer-r4-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
        met={p:meta(p) for p in patches}
        for p,b in old.items():(backup/p.name).write_bytes(b)
        print('BACKUP='+str(backup),flush=True)
        snap=Path('/var/lib/az-baze/doctor-economics-v1/snapshot.json')
        stopped=False; touched=False; snap_old=None
        try:
            svc('stop');stopped=True
            snap_old=read(snap);snap_meta=meta(snap);(backup/'snapshot.json').write_bytes(snap_old)
            for p,b in old.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
            touched=True
            for p,b in new.items():put(p,b,met[p])
            run('publish')
            svc('start');stopped=False;health(den)
            for p,b in new.items():need(read(p)==b,'RUNTIME_CHANGED '+p.name)
            # Ensure cache invalidation and a real authenticated-source projection.
            run('post')
            for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b))
        except BaseException:
            if touched:
                if not stopped:svc('stop')
                for p,b in old.items():put(p,b,met[p])
                if snap_old is not None:put(snap,snap_old,snap_meta)
            svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
    print('AZ_DOCTOR_TRANSFER_R4=PASS; RUNTIME_FILES=6; DECEMBER_TRANSFERS; UNASSIGNED_IN_DIRECTION_TOTAL; INVOICE_PROVIDER_SOURCE; ARCHIVE_NOT_ADDED; CASH_ACCRUALS_RIGHTS_SQL_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED')
if __name__=='__main__':
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
