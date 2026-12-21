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
from collections import Counter
from decimal import Decimal as D
from datetime import date,timedelta,datetime
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r,ident_az_v2 as v,ident_ztl as z,management_lab
def emit(tag,value):print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
start='2026-12-01';end='2026-12-20';exclusive='2026-12-21'
days=[f'2026-12-{i:02d}' for i in range(1,21)]
# Exact independent Excel detail, 1..20 December; amounts in RUB.
excel_ooo=[120550,186640,159500,25050,48100,30700,52708,30300,34700,55780,62358,106980,90800,105450,406525,95350,191100,274940,0,141040]
excel_ip=[273510,367350,16000,140680,161000,152100,30432,390088,187950,195750,132950,324000,116000,261050,157100,63300,14600,85687,101800,86220]
excel_bill=[839800,445580,165110,208860,304600,96300,90890,487888,385150,185880,294898,123250,338950,387850,835875,98350,118100,665250,249300,138970]
excel_primary=[6,2,4,8,4,3,3,7,6,1,3,9,3,1,5,2,2,4,2,2]
excel_repeat=[24,35,6,13,22,11,13,29,22,15,25,27,14,11,26,13,13,22,14,15]
assert sum(excel_ooo)+sum(excel_ip)==5476138 and sum(excel_bill)==6460851
assert sum(excel_primary)==77 and sum(excel_repeat)==370
header=6933088;gap=header-sum(excel_ooo)-sum(excel_ip)
fields=('cashOOO','cashIP','cashTotal','billedTotal','primary','repeat')
def comparable(value,expected):
    try:return value is not None and not isinstance(value,bool) and D(str(value))==D(str(expected))
    except (ValueError,TypeError,ArithmeticError):return False
def selected(row,ks=fields):
    if not isinstance(row,dict):return None
    return {k:row.get(k) for k in ks}
def check(row,expected,ks):
    return all(comparable((row or {}).get(k),expected[k]) for k in ks)
def get_map(status,key):
    return {x['date']:x for x in status.get(key,[]) if isinstance(x,dict) and 'date'in x}
def safe_section(tag,fn):
    try:return fn()
    except Exception as e:emit(tag,{'error_type':type(e).__name__});return None
def public_numbers(row):
    # Only aggregate keys; no patient, staff or internal credentials.
    if not isinstance(row,dict):return None
    out={}
    for k,val in row.items():
        low=str(k).lower()
        if isinstance(val,(int,float,D,type(None))) and any(w in low for w in ('cash','revenue','billed','primary','repeat','fact','paid','plan','income','actual')):
            out[str(k)]=val
        elif k in ('date','month','snapshot_date','asOf','from','to','period_from','period_to_exclusive') and isinstance(val,str):out[k]=val
    return out
print('NOVOSIBIRSK_NOW='+datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat(),flush=True)
emit('EXCEL_REFERENCE',{'period':[start,end],'header_cash':header,'detail_cash':5476138,'header_gap':gap,'billed':sum(excel_bill),'primary':77,'repeat':370})
store=v.configured_store()
assert store is not None
source={d:{} for d in days}
with store.connect() as c:
    c.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==1
    regs=r._cash_register_ids(c,store)
    for dataset,key in (('cash_operations_v1','cash'),('service_lines_v1','billed'),('completed_visits_v1','visits')):
        sid=r.registered_stream(store,dataset)
        assert sid,'STREAM_MISSING'
        heads={x[0]:x[1] for x in c.execute('SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day>=? AND day<=?',(sid,start,end))}
        seen=set();duplicates=0
        for day,cov,observed,applied,rows in v.finished_fact_days(c,sid,start):
            if day>end:break
            if day not in source:continue
            if heads.get(day,1) or cov=='unavailable':
                source[day][key]={'coverage':cov,'invalidated':True};continue
            for row in rows:
                external=row['external_id']
                if external in seen:duplicates+=1
                seen.add(external)
            out={'coverage':cov,'observed':observed,'applied':applied is not None,'rows':len(rows)}
            if key=='cash':
                p,n,unresolved=r._cash_fact_candidate(rows,regs)
                out.update(p,unresolved=unresolved)
            elif key=='billed':
                out['billedTotal']=sum((D(x['data']['billed_amount']) for x in rows if x['data'].get('status')=='posted'),D(0))
                out['nonposted']=sum(x['data'].get('status')!='posted' for x in rows)
            else:
                counts=Counter(x['data']['visit_kind'] for x in rows)
                out.update(primary=counts['primary'],repeat=counts['repeat']+counts['consulted'],unknown=counts['unknown'])
            source[day][key]=out
        emit('SOURCE_WINDOW',{'dataset':dataset,'duplicate_external_ids':duplicates,'available_days':sum(key in x for x in source.values())})
    sid=r.registered_stream(store,'service_payment_allocations_v1')
    if sid:
        # Q07 is a recognition-date allocation, NOT the fiscal receipt total.
        # Group classification is independent; do not sum it with ZTL's own stream.
        q=Counter();q_dates=Counter();q_seen=set();q_dups=0;q_cov=Counter()
        for day,cov,observed,applied,rows in v.finished_fact_days(c,sid,start):
            if day>end:break
            q_cov[cov]+=1
            if cov=='unavailable':continue
            for row in rows:
                d=row['data'];rid=row['external_id']
                if rid in q_seen:q_dups+=1;continue
                q_seen.add(rid)
                a=D(d['amount']);gp=d.get('group_path') or []
                path='/'.join(gp) if isinstance(gp,list) else str(gp)
                lab=bool(path and management_lab.is_lab_group(path))
                q['all']+=a
                q['lab_group' if lab else 'other_or_unclassified_group']+=a
                if not d.get('payment_date'):q['unknown_payment_date']+=a
                elif start<=d['payment_date']<=end:q['payment_date_in_window']+=a
                else:q['payment_date_outside_window']+=a
                q_dates[day]+=a
        emit('Q07_CORPORATE_ALLOCATIONS',{'basis':'recognition_date_not_cash','sums':dict(q),'days':dict(q_dates),'coverage':dict(q_cov),'duplicate_external_ids':q_dups})
ztl=z.read_latest()
if ztl:
    item=next((x for x in ztl['months'] if x['period_from']==start),None)
    if item:
        period_exact=item['period_to_exclusive']==exclusive
        corp=item.get('corporate_paid');patient=item.get('patient_paid')
        emit('ZTL_SOURCE',{'sequence':ztl['sequence'],'observed':ztl['observed_at'],'coverage':ztl['coverage'],'from':item['period_from'],'to_exclusive':item['period_to_exclusive'],'patient_paid':patient,'corporate_paid':corp,'combined_paid':item.get('combined_paid'),'patient_unknown_units':item.get('patient_unknown_units'),'corporate_unknown_units':item.get('corporate_unknown_units'),'exact_target_period':period_exact,'header_gap_minus_corporate_hypothesis':None if corp is None else D(gap)-D(corp)})
else:emit('ZTL_SOURCE',{'status':'unavailable'})
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    assert c.execute('PRAGMA query_only').fetchone()[0]==1
    # Fresh production builder, then the ordinary report read (derived cache only).
    fresh=s._build_management_view(c)
    view=s.read_management_view(c)
    status=view.get('ident_status') or {}
    pub=s._management_ident_projection(status,False)
    cash=get_map(pub,'cash_core_days');billed=get_map(pub,'billed_core_days');visits=get_map(pub,'completed_visit_days')
    rows=s.downstream_report_rows(c)
    dash=s.dashboard_projection(rows)
    emit('REPORT_CACHE',{'same_downstream':fresh.get('downstream_rows')==view.get('downstream_rows'),'same_financial_metadata':all((fresh.get('ident_status') or {}).get(k)==status.get(k) for k in ('cash_core_days','billed_core_days','completed_visit_days'))})
    zproj=s._automatic_ztl_paid_periods(view.get('lab_paid',[]))
    emit('ZTL_REPORT',next((x for x in zproj if x.get('source')=='ztl_paid_period_v1' and x.get('from')==start),None))
    tally=Counter();mtd=dict.fromkeys(fields,0)
    for i,day in enumerate(days):
        exp={'cashOOO':excel_ooo[i],'cashIP':excel_ip[i],'cashTotal':excel_ooo[i]+excel_ip[i],'billedTotal':excel_bill[i],'primary':excel_primary[i],'repeat':excel_repeat[i]}
        for k in fields:mtd[k]+=exp[k]
        ckeys=fields[:3];bkeys=('billedTotal',);vkeys=('primary','repeat')
        raw=source[day]
        dc,db,dv=raw.get('cash',{}),raw.get('billed',{}),raw.get('visits',{})
        tests={'source_cash':check(dc,exp,ckeys),'source_billed':check(db,exp,bkeys),'source_visits':check(dv,exp,vkeys),
          'management_cash':check(cash.get(day),mtd,ckeys),'management_billed':check(billed.get(day),mtd,bkeys),'management_visits':check(visits.get(day),mtd,vkeys),
          'downstream_cash':check(rows.get(day),mtd,ckeys),'downstream_billed':check(rows.get(day),mtd,bkeys),'downstream_visits':check(rows.get(day),mtd,vkeys),
          'dashboard_cash':check(dash.get(day),mtd,('cashTotal',)),'dashboard_visits':check(dash.get(day),mtd,vkeys)}
        tally.update(k for k,ok in tests.items() if ok)
        emit('DAILY_CHECK',{'date':day,'excel_daily_billed':exp['billedTotal'],'source_daily_billed':db.get('billedTotal'),'source_billed_coverage':db.get('coverage'),'billed_difference':None if db.get('billedTotal') is None else db['billedTotal']-D(exp['billedTotal']),'checks_failed':[k for k,ok in tests.items() if not ok]})
        if day==end or not all(tests.values()):
            emit('REPORT_VALUES',{'date':day,'excel_mtd':mtd.copy(),'source_daily':{'cash':selected(dc,ckeys),'billed':selected(db,bkeys),'visits':selected(dv,vkeys)},'management_mtd':{'cash':selected(cash.get(day),ckeys),'billed':selected(billed.get(day),bkeys),'visits':selected(visits.get(day),vkeys)},'downstream_mtd':selected(rows.get(day)),'dashboard_mtd':selected(dash.get(day),('cashTotal','primary','repeat'))})
    emit('REPORT_MATCH_COUNTS',{'days':20,'matches':dict(tally)})
    # Actual current downstream consumer selection and its own reporting date.
    def fin():
        import finrez as f
        f.db=lambda:c
        for label,flag in (('FINREZ_MONTH',False),('FORECAST_MONTH',True)):
            row=f._management_months(forecast=flag).get('2026-12')
            emit(label,public_numbers(row))
    safe_section('FINREZ_FORECAST_ERROR',fin)
    def attention():
        import attention as a
        a.db=lambda:c
        row=a.build_summary(c);emit('ATTENTION',public_numbers(row))
    safe_section('ATTENTION_ERROR',attention)
    def advertising():
        import advertising_report as ad
        ad.db=lambda:c
        x=ad._cash_report_days(c,date.fromisoformat(start),date.fromisoformat(end))
        if isinstance(x,dict):
            row=x.get(end)
            amounts=[D(str(y)) for k,y in x.items() if isinstance(k,str) and start<=k<=end and isinstance(y,(int,float,D))]
            emit('ADVERTISING_CASH',{'shape':'mapping','days':len(x),'day20':row if isinstance(row,(int,float,D)) else public_numbers(row),'numeric_daily_total':sum(amounts,D(0)) if len(amounts)==20 else None})
        else:emit('ADVERTISING_CASH',{'shape':type(x).__name__})
    safe_section('ADVERTISING_ERROR',advertising)
    def economics():
        import economics_control as ec
        ec.db=lambda:c
        x=ec._automatic_revenue_months()
        row=x.get('2026-12') if isinstance(x,dict) else None
        emit('ECONOMICS_MONTH',row if isinstance(row,(int,float,D)) else public_numbers(row))
    safe_section('ECONOMICS_ERROR',economics)
print('AZ_DECEMBER_REPORT_AUDIT=COMPLETE; READ_ONLY_DATABASE; NO_DEPLOY; NO_PATIENT_IDENTITIES',flush=True)
"""
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=300)
if __name__=='__main__':main()

