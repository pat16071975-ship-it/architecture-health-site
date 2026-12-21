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
                candidates.append((day,key,pid,value))
    daily=defaultdict(Counter)
    for day,key,pid,value in candidates:
        if counts[key]!=1:
            issues[day]+=1; continue
        daily[day][pid]+=value
    return {"days":valid_days,"daily":daily,"targets":targets,"issues":issues}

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
        values,coverage=r.doctor_company_period(index,row["from"],row["to"])
        patient={k:dict(row[k]) for k in ("dentists","clinicDocs")}
        company={"dentists":{},"clinicDocs":{}}
        total={k:dict(v) for k,v in patient.items()}
        for pid,value in values.items():
            direction,name=index["targets"][pid]
            key="dentists" if direction=="dent" else "clinicDocs"
            # Apply the same existing report alias conversion exactly once.
            projected=_management_paid_doctor_keys({"dentists":{name:0}},mappings) if key=="dentists" else {name:0}
            name=next(iter(projected))
            if name in company[key]: raise ValueError("COMPANY_DISPLAY_COLLISION")
            company[key][name]=r.doctor_company_money(0,value)
            total[key][name]=r.doctor_company_money(patient[key].get(name,0),value)
        output.append(dict(row,**total,patientPaid=patient,corporatePaid=company,companyCoverage=coverage))
    return output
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
    return s.rstrip()+"\n\n"+STORAGE
def patch_doctor(s):
    def build(t):
        t=once(t,"        catalog=provider_catalog(c,store,policy,maps,ignored)","        catalog=provider_catalog(c,store,policy,maps,ignored)\n        company_index=r.doctor_company_index(c,store,policy,maps,ignored)")
        t=once(t,"('service_lines_v1','completed_visits_v1')","('service_lines_v1','completed_visits_v1','service_payment_allocations_v1')")
        t=once(t,"'doctor-q08-r5-v2'","'doctor-q08-r5-company-v1'")
        t=once(t,"            paid_heads=[]","            company_sid=r.registered_stream(store,'service_payment_allocations_v1')\n            if company_sid:\n                heads.extend(('company_all',*tuple(x)) for x in c.execute('SELECT day,full_snapshot_id,latest_snapshot_id,invalidated FROM day_heads WHERE stream_id=? ORDER BY day',(company_sid,)))\n            paid_heads=[]")
        t=once(t,"                snapshot['months'][month]=data",'''                if r5_reconciliation:
                    first,end=bounds(month)
                    corp,coverage=r.doctor_company_period(company_index,first.isoformat(),(end-timedelta(days=1)).isoformat())
                    data['companyCoverage']=coverage
                    data['companyPaid']={}
                    for pid,value in corp.items():
                        if pid not in snapshot['providers']: continue
                        data['companyPaid'][pid]=r.doctor_company_money(0,value)
                snapshot['months'][month]=data''')
        return once(t,"for field in ('services','paid') for pid in m[field]","for field in ('services','paid','companyPaid') for pid in m.get(field,{})")
    def report(t):
        t=once(t,"            paid=m['paid'].get(pid,{})","""            paid=m['paid'].get(pid,{})
            corporate=m.get('companyPaid',{}).get(pid)
            patient=paid.get('paid')
            if m.get('paidR5Reconciliation') and p['direction'] in ('dent','structure'):
                if corporate is not None and patient is None and not paid: patient=0
                if patient is not None:
                    paid=dict(paid,paid=money(amount(patient)+amount(corporate or 0)),source='IDENT Q08 R5 + Q07 (известные корпоративные зачёты)')
            """.rstrip())
        return once(t,"'paidSource':paid.get('source')","'paidSource':paid.get('source'),'patientPaid':patient,'corporatePaid':corporate,'companyCoverage':m.get('companyCoverage') if p['direction'] in ('dent','structure') else None")
    return alter(alter(s,'build_snapshot',build),'report_data',report)
def patch_period(s):
    for group,direction in (('dentists','dent'),('clinicDocs','structure')):
        a=f"doctorPartsDirectionPaid(m.paidParts,'{group}')/comparisonPayer(m,'{direction}')"
        s=once(s,a,f"doctorPartsDirectionPaid(m.paidParts.map(p=>p.patientPaid?{{...p,...p.patientPaid}}:p),'{group}')/comparisonPayer(m,'{direction}')")
    return once(s,"    pds.forEach((pd,i)=>{","""    pds.forEach((pd,i)=>{
      if(['dentist','clinicDoctor','dentRev','clinicRev'].includes(key) && pd.paidParts?.some(p=>p.companyCoverage)){
        tr.cells[i+1].title='Пациентские оплаты и известные корпоративные зачёты. Корпоративный источник может быть неполным; это не касса.';
      }""")
def patch_template(s):
    a="payers=keys.map(m=>finance(m,'payers'));"
    s=once(s,a,a+"const patientPaid=keys.map(m=>finance(m,'patientPaid')??finance(m,'paid'));")
    return once(s,"'Средняя зачтённая оплата на пациента',paid.map((v,i)=>v!=null&&payers[i]>0?v/payers[i]:null),sum(paid)!=null&&sum(payers)>0?sum(paid)/sum(payers):null","'Средняя зачтённая оплата на пациента',patientPaid.map((v,i)=>v!=null&&payers[i]>0?v/payers[i]:null),sum(patientPaid)!=null&&sum(payers)>0?sum(patientPaid)/sum(payers):null")
def patch_index(s):
    return once(s,'period-view.js?v=20261221-report-ui-r1','period-view.js?v=20261221-company-paid-r1')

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
parts=[(r,"ident_az_reports.py",["normalize_r5_doctor_money"],["doctor_company_index","doctor_company_period","doctor_company_money"]),
       (s,"report_storage.py",["_merge_automatic_doctor_paid_periods","_build_management_view"],["_doctor_company_overlay"]),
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
    tagged=0
    for row in rows:
        if not row.get("_patient_only_r5"):continue
        tagged+=1
        for group in ("dentists","clinicDocs"):
            p=row["patientPaid"][group];q=row["corporatePaid"][group];a=row[group]
            assert set(a)==set(p)|set(q),"COMPANY_KEY_SET"
            assert all(abs(dec(a[k])-dec(p.get(k,0))-dec(q.get(k,0)))<Decimal("0.000001") for k in a),"COMPANY_SUM"
        if row["from"]=="2026-12-01" and row["to"]>="2026-12-20":
            result={g:{name:{"patient":row["patientPaid"][g].get(name,0),"company":row["corporatePaid"][g].get(name,0),"combined":row[g].get(name,0)} for name in row[g] if name.startswith(("Босак","Румянцева"))} for g in ("dentists","clinicDocs")}
            print("DECEMBER_DOCTOR_CHECK="+json.dumps({"to":row["to"],"amounts":result,"coverage":row["companyCoverage"]},ensure_ascii=False),flush=True)
    assert tagged>0,"NO_AUTOMATIC_R5_PERIODS"
    if mode in ("verify","post"):
        assert {k:v for k,v in before.items() if k!="doctor_paid_periods"}=={k:v for k,v in after.items() if k!="doctor_paid_periods"},"OTHER_REPORT_VALUES_CHANGED"
        old={(x["from"],x["to"]):x for x in before["doctor_paid_periods"]}
        assert set(old)=={(x["from"],x["to"]) for x in rows},"PERIODS_CHANGED"
        for row in rows:
            prior=old[row["from"],row["to"]]
            if not row.get("_patient_only_r5"):
                assert row==prior,"ARCHIVE_OR_LEGACY_CHANGED"
            else:
                assert all(row["patientPaid"][g]==prior[g] for g in ("dentists","clinicDocs")),"PATIENT_MONEY_CHANGED"
        assert set(previous["months"])==set(new["months"]),"ANALYTICS_MONTH_SET_CHANGED"
        for month, m in new["months"].items():
            oldm=previous["months"][month]
            assert oldm=={k:v for k,v in m.items() if k not in ("companyCoverage","companyPaid")},"PATIENT_ACCRUAL_VISIT_DATA_CHANGED"
            for pid,f in old_fin["months"][month]["finance"].items():
                n=report["months"][month]["finance"][pid]
                for k in ("salary","prosthetics","closing","payers"):
                    assert n[k]==f[k],"COST_BALANCE_PAYER_CHANGED"
                p=n.get("patientPaid")
                if f["paid"] is not None:assert p==f["paid"],"PATIENT_ANALYTICS_CHANGED"
                if n.get("corporatePaid") is not None and p is not None:
                    assert abs(dec(n["paid"])-dec(p)-dec(n["corporatePaid"]))<=Decimal("0.01"),"ANALYTICS_SUM"
        assert any(z.get("companyCoverage") for z in new["months"].values()),"NO_ANALYTICS_R5"
        if mode=="post":
            cached=s.read_management_view(c)
            assert cached["doctor_paid_periods"]==rows,"REPORT_CACHE_STALE"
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
        print('AZ_DOCTOR_COMPANY_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        for p,b in old.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        backup=Path(tempfile.mkdtemp(prefix='doctor-company-paid-r1-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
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
    print('AZ_DOCTOR_COMPANY_PAID_R1=PASS; RUNTIME_FILES=6; R5_PATIENT_PLUS_UNIQUE_Q07; ARCHIVE_NOT_ADDED; CASH_ACCRUALS_RIGHTS_SQL_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED')
if __name__=='__main__':
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
