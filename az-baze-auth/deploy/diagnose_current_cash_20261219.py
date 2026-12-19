#!/usr/bin/env python3
"""Read-only diagnosis of current December cash classifications. No patient data printed."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r"""
import json,sqlite3
from decimal import Decimal
from datetime import datetime
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import ident_az_v2 as v,ident_az_reports as r,cash_payments as cp
def emit(tag,value):print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
start='2026-12-01';end='2026-12-19';focus='2026-12-18'
store=v.configured_store()
assert store is not None,'IDENT_STORE_UNAVAILABLE'
sid=r.registered_stream(store,'cash_operations_v1')
assert sid,'CASH_STREAM_UNAVAILABLE'
print('NOVOSIBIRSK_NOW='+datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat(),flush=True)
def diagnose(rows,regs):
    unresolved=[]
    for row in rows:
        d=row['data']
        if v.money(d['amount'],10)<=0:continue
        if d.get('source_status')=='no_fiscal_check' and d['kkm_id'] is None and d['kkm_number'] is None and d['operation_kind']=='unknown' and d['status']=='unknown':continue
        legal=cp.LEGAL_BY_KKM.get(d['kkm_number'])
        if d['status']=='posted' and d['operation_kind']=='receipt' and d['source_kind']=='PaymentsIn' and d['kkm_id'] in regs and legal is not None:continue
        unresolved.append({'amount':d['amount'],'source_status':d.get('source_status'),'status':d['status'],'operation_kind':d['operation_kind'],'source_kind':d['source_kind'],'kkm_id_present':d['kkm_id'] is not None,'kkm_number_present':d['kkm_number'] is not None,'kkm_in_dictionary':d['kkm_id'] in regs,'kkm_legal_mapping':legal})
    return unresolved
with store.connect() as c:
    c.execute('BEGIN')
    assert c.execute('PRAGMA query_only').fetchone()[0]==1
    regs=r._cash_register_ids(c,store)
    heads={x['day']:dict(x) for x in c.execute('SELECT h.day,h.invalidated,h.full_snapshot_id,h.latest_snapshot_id,s.last_seq FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id WHERE h.stream_id=? AND h.day>=? AND h.day<=?',(sid,start,end))}
    sums={k:Decimal(0) for k in ('cashTotal','cashOOO','cashIP')}
    seen=set();unresolved_count=0;bad_prior=0
    for day,cov,observed,applied,rows in v.finished_fact_days(c,sid,start):
        if day>end:continue
        seen.add(day)
        h=heads[day]
        payload,count,n=r._cash_fact_candidate(rows,regs)
        bad=diagnose(rows,regs)
        assert len(bad)==n,'CLASSIFICATION_MISMATCH'
        unresolved_count+=n
        for k in sums:sums[k]+=Decimal(str(payload[k]))
        if day<focus and (h['invalidated'] or n or not h['full_snapshot_id']):bad_prior+=1
        if day>=focus or n:
            proof=c.execute('SELECT raw FROM batches WHERE stream_id=? AND sequence=?',(sid,h['last_seq'])).fetchone()
            observed_complete=(json.loads(proof[0]).get('control') or {}).get('cash_observed_complete') if proof else None
            emit('DAY',{'date':day,'sequence':h['last_seq'],'coverage':cov,'observed':observed,'observed_complete':observed_complete,'full_snapshot_exists':bool(h['full_snapshot_id']),'invalidated':h['invalidated'],'cash':payload,'confirmed_rows':count,'unresolved_count':n})
            for detail in bad:emit('UNRESOLVED_OPERATION',{'date':day,**detail})
    emit('CURRENT_KNOWN_SUM',{'from':start,'to':end,'days_with_rows_or_snapshot':len(seen),'missing_days':sorted({f'2026-12-{i:02d}' for i in range(1,20)}-seen),'prior_days_without_validated_evidence':bad_prior,'unresolved_count':unresolved_count,'known_cash':sums,'exact_not_asserted':True})
    for day in (focus,end):
        for x in c.execute('SELECT snapshot_id,last_seq,coverage,observed_at,applied_at FROM snapshots WHERE stream_id=? AND start<=? AND end>? ORDER BY last_seq DESC LIMIT 8',(sid,day,day)):
            rows=[json.loads(y[0]) for y in c.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? AND day=?',(sid,x[0],day))]
            payload,count,n=r._cash_fact_candidate(rows,regs)
            emit('WINDOW_HISTORY',{'date':day,'sequence':x[1],'coverage':x[2],'observed':x[3],'applied':x[4] is not None,'cash':payload,'confirmed_rows':count,'unresolved_count':n})
print('AZ_CURRENT_CASH_DIAG=PASS; DATABASE_READ_ONLY; NO_SERVICE_CHANGES; NO_PATIENT_IDENTITIES',flush=True)
"""
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=180)
if __name__=='__main__':main()
