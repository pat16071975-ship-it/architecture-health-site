#!/usr/bin/env python3
"""Read-only local diagnosis of December MTD. No data rows with PII are printed."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r'''
import ast,contextlib,json,os,sqlite3,sys,hashlib
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r,ident_az_v2 as v, cash_payments as cp
MONTH='2026-12'; START=MONTH+'-01'; TARGETS=[MONTH+'-'+str(d).zfill(2) for d in range(14,20)]
FIELDS=('cashTotal','cashOOO','cashIP','factMedicine','factLab','cashUnallocated','billedTotal','paidPatients','paidDentPatients','paidClinicPatients','primary','repeat','dentPrimary','dentRepeat','_cashAsOf','_reportSourceDate','_aggregation','_completed_only')
def emit(tag,value):
    print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
def pick(row,keys):return {k:row.get(k) for k in keys if k in row} if isinstance(row,dict) else {}
def amount(row):
    if not isinstance(row,dict):return None
    t=pick(row,FIELDS)
    for k in ('dentists','clinicDocs'):
        value=row.get(k)
        if isinstance(value,dict):
            nums=list(value.values())
            t[k+'_sum']=sum(nums) if all(type(x) in (float,int) for x in nums) else None
    return t
def controls(data):
    return [pick(x,('date','control','used_in_report','mtd_control','reason')) for x in data if isinstance(x,dict) and str(x.get('date','')).startswith(MONTH)]
def extract(path,names):
    ss=path.read_text();tree=ast.parse(ss)
    return {n.name:hashlib.sha256(ast.get_source_segment(ss,n).encode()).hexdigest() for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names}
for p in (Path(s.__file__),Path(r.__file__),Path(cp.__file__),Path('/opt/az-baze-auth/report_view_cache.py'),Path('/var/www/az-baze.ru/reports/management-ident-daily.js'),Path('/var/www/az-baze.ru/reports/period-view.js'),Path('/var/www/az-baze.ru/reports/index.html')):
    if p.is_file():emit('RUNTIME_SHA256',{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
print('NOVOSIBIRSK_NOW='+datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat(),flush=True)
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    raw={x[0]:json.loads(x[1]) for x in c.execute('SELECT date,payload FROM report_data WHERE date>=? AND date<=? ORDER BY date',(START,TARGETS[-1]))}
    manual={}
    for day,raw_json in c.execute("SELECT data_date,payload_json FROM cash_receipts_daily WHERE data_date>=? AND data_date<=? ORDER BY data_date",(START,TARGETS[-1])):
        x=json.loads(raw_json); ev=cp.payer_evidence(x)
        manual[day]={'cash':amount(x),'coverage':pick(ev,('coverageFrom','coverageTo'))}
    print('BUILDING_UNCACHED_READ_VIEW',flush=True)
    view=s._build_management_view(c)
    status=view.get('ident_status') or {}
    daily=(view.get('daily_facts') or {}).get('cash') or {}
    mtd={x['date']:x for x in status.get('cash_core_days',[]) if isinstance(x,dict) and str(x.get('date','')).startswith(MONTH)}
    ps=view.get('payer_by_date',{});pc=view.get('paid_cash',{});data=view.get('data',{})
    for day in TARGETS:
        emit('REPORT_DAY',{'date':day,'stored':amount(raw.get(day)),'projected':amount(data.get(day)),'automatic_mtd':amount(mtd.get(day)),'automatic_direction':amount((mtd.get(day) or {}).get('cash_report')),'payers':pick(ps.get(day),('from','to','asOf','medicine','dent','structure','payerUnknownScopes')),'numerators':pick(pc.get(day),('from','to','asOf','medicine','dent','structure'))})
    emit('CASH_MTD_SERIES',{d:pick(row,('cashTotal','cashOOO','cashIP')) for d,row in mtd.items() if d<=TARGETS[-1]})
    emit('AUTOMATIC_CASH_DAILY',{d:amount(row) for d,row in daily.items() if d.startswith(MONTH) and d<=TARGETS[-1]})
    emit('ARCHIVE_CASH_DAILY',manual)
    emit('CASH_CONTROL',controls(status.get('cash_core_control') or []))
    emit('CASH_REASON',status.get('cash_core_reason'))
    emit('PAYER_STATUS',pick(status.get('paid_patient_inputs'),('membership','reason','coverage','state')))
    store=v.configured_store()
    if store is None:raise RuntimeError('IDENT_STORE_UNAVAILABLE')
    with store.connect() as qc:
        qc.execute('BEGIN')
        sid=r.registered_stream(store,'cash_operations_v1')
        if not sid:raise RuntimeError('CASH_STREAM_UNAVAILABLE')
        heads={x['day']:dict(x) for x in qc.execute('SELECT h.day,h.invalidated,h.full_snapshot_id=h.latest_snapshot_id AS full_is_latest,s.coverage,s.applied_at,s.observed_at,s.row_count,s.last_seq FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id WHERE h.stream_id=? AND h.day>=? AND h.day<=? ORDER BY h.day',(sid,START,TARGETS[-1]))}
        regs=r._cash_register_ids(qc,store)
        for day,cov,observed,applied,rows in v.finished_fact_days(qc,sid,START):
            if day>TARGETS[-1]:continue
            h=heads.get(day,{});proof=qc.execute('SELECT b.raw FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id JOIN batches b ON b.stream_id=s.stream_id AND b.sequence=s.last_seq WHERE h.stream_id=? AND h.day=?',(sid,day)).fetchone()
            observed_complete=None
            if proof is not None:
                obj=json.loads(proof[0]);observed_complete=(obj.get('control') or {}).get('cash_observed_complete')
            try:
                payload,count,unresolved=r._cash_fact_candidate(rows,regs)
                cand={'daily':pick(payload,('cashTotal','cashOOO','cashIP')),'positive_fiscal_rows':count,'unresolved':unresolved}
            except (ValueError,TypeError,KeyError,ArithmeticError,v.Rejected) as e:
                cand={'error':type(e).__name__}
            emit('CASH_SOURCE_DAY',{'date':day,'coverage':cov,'observed':observed,'applied':applied is not None,'full_is_latest':h.get('full_is_latest'),'invalidated':h.get('invalidated'),'rows':len(rows),'seq':h.get('last_seq'),'observed_complete':observed_complete,**cand})
        assert qc.execute('PRAGMA query_only').fetchone()[0]==1
    assert c.execute('PRAGMA query_only').fetchone()[0]==1
print('AZ_MTD_DIAG=PASS; DATABASES_READ_ONLY; NO_CACHE_WRITES; NO_PII; NO_SERVICE_CHANGES',flush=True)
'''
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=180)
if __name__=='__main__':main()
