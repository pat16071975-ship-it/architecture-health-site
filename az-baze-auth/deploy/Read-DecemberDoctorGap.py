#!/usr/bin/env python3
"""Explain the fixed 1–22 December service accrual gap. Read only; no patient identities."""
import os,pwd,grp,subprocess as sp
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3,os
from collections import defaultdict,Counter
from pathlib import Path
from datetime import date,timedelta
from decimal import Decimal as D
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,doctor_economics as d,ident_az_v2 as v,ident_az_reports as r,provider_resolution

def emit(k,x):print(k+'='+json.dumps(x,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
first=date(2026,12,1);stop=date(2026,12,23);last=(stop-timedelta(days=1)).isoformat();month='2026-12';expected_days={(first+timedelta(days=i)).isoformat() for i in range((stop-first).days)}
store=v.configured_store();assert store is not None,'SOURCE_UNAVAILABLE';sid=r.registered_stream(store,'service_lines_v1');assert sid,'SOURCE_UNAVAILABLE'
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c,store.connect() as sc:
    c.row_factory=sqlite3.Row;c.execute('BEGIN');sc.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==sc.execute('PRAGMA query_only').fetchone()[0]==1
    maps,ignored=s._management_doctor_provider_mappings(c)
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
    catalog=d.provider_catalog(sc,store,policy,maps,ignored)
    closed=d.exact_days(sc,sid,first,stop)
    assert set(closed)==expected_days,('MISSING_CLOSED_DAYS',sorted(expected_days-set(closed)))
    all_by=defaultdict(D);included_by=defaultdict(D);excluded_by=defaultdict(D);detail=defaultdict(lambda:[0,D(0)]);reasons=defaultdict(lambda:[0,D(0)]);seen=set()
    for day,snap in sorted(closed.items()):
        for row in d.rows_for(sc,sid,snap,day):
            x=row['data'];assert row['operation']=='upsert' and x['status']=='posted' and x['report_date']==day,'INVALID_SERVICE_ROW'
            rid=row['external_id'];assert rid not in seen,'DUPLICATE_SERVICE_ROW';seen.add(rid)
            pid=x.get('provider_id');provider=catalog.get(pid);amount=D(str(x['billed_amount']));assert amount.is_finite(),'INVALID_AMOUNT'
            all_by[pid]+=amount
            # Same exclusion order as collect_month; disjoint reasons, never double count.
            if provider is None:reason='NO_PROVIDER' if pid is None else 'PROVIDER_NOT_IN_CATALOG'
            elif provider['direction']=='ignore':reason='IGNORED_PROVIDER'
            elif x['line_kind']=='retail':reason='RETAIL'
            elif d.amount(x['quantity']) is None or d.amount(x['billed_amount']) is None:reason='UNKNOWN_QUANTITY_OR_AMOUNT'
            else:reason=None
            if reason is None:included_by[pid]+=amount;continue
            excluded_by[pid]+=amount
            name=provider['name'] if provider else None;direction=provider['direction'] if provider else None
            key=(day,pid,name,direction,provider.get('active') if provider else None,x['line_kind'],x['service_name'],'/'.join(x['group_path']),reason)
            detail[key][0]+=1;detail[key][1]+=amount;reasons[reason][0]+=1;reasons[reason][1]+=amount
    actual=d.collect_month(sc,store,catalog,month,period_end=stop)
    assert actual['serviceDays']==len(expected_days),'COLLECT_DAYS_MISMATCH'
    calculated={pid:sum((D(str(z['amount'])) for z in rr),D(0)) for pid,rr in actual['services'].items()}
    cached=d.read_json(d.STATE/'snapshot.json',None);assert cached,'NO_SNAPSHOT';m=cached['months'].get(month,{})
    saved={pid:sum((D(str(z['amount'])) for z in rr),D(0)) for pid,rr in m.get('services',{}).items()}
    snapshot_same_period=m.get('servicesThrough')==last and not m.get('serviceMissingDays') and m.get('serviceDays')==len(expected_days)
    projected=r.project_billed_core(sc,store,policy)
    mgmt=next((D(str(x['billedTotal'])) for x in projected if x['date']==last),None)
    all_total=sum(all_by.values(),D(0));included_total=sum(included_by.values(),D(0));excluded_total=sum(excluded_by.values(),D(0));actual_total=sum(calculated.values(),D(0));rounding=included_total-actual_total
    for pid in sorted(set(all_by)|set(calculated),key=lambda p:str(p)):
        p=catalog.get(pid,{})
        emit('PROVIDER_TOTAL',{'id':pid,'name':p.get('name'),'direction':p.get('direction'),'active':p.get('active'),'all_posted':all_by[pid],'in_analytics':calculated.get(pid,D(0)),'excluded':excluded_by[pid],'rounding':included_by[pid]-calculated.get(pid,D(0))})
    for key,(n,a) in sorted(detail.items(),key=lambda kv:tuple(str(x) for x in kv[0])):
        day,pid,name,direction,active,kind,service,group,reason=key
        emit('EXCLUDED_SERVICE',{'date':day,'provider_id':pid,'name':name,'direction':direction,'active':active,'kind':kind,'service':service,'group':group,'reason':reason,'rows':n,'amount':a})
    for reason,(n,a) in sorted(reasons.items()):emit('EXCLUDED_TOTAL',{'reason':reason,'rows':n,'amount':a})
    same_snapshot=saved==calculated if snapshot_same_period else None
    reconciled=mgmt==all_total and all_total==included_total+excluded_total and all_total-actual_total==excluded_total+rounding and same_snapshot is not False
    emit('RECONCILIATION',{'period':[first.isoformat(),last],'closed_days':len(closed),'posted_rows':len(seen),'management_projection':mgmt,'all_posted':all_total,'analytics_recalculated':actual_total,'snapshot_date':cached.get('createdAt'),'snapshot_services_through':m.get('servicesThrough'),'snapshot_same_period':snapshot_same_period,'snapshot_matches':same_snapshot,'excluded_total':excluded_total,'rounding_difference':rounding,'gap':all_total-actual_total,'reconciled':reconciled,'matches_previous_9500':all_total==D('7010451') and actual_total==D('7000951')})
    assert reconciled,'SOURCE_OR_SNAPSHOT_RECONCILIATION_FAILED'
print('AZ_DOCTOR_GAP_AUDIT=PASS; DATABASE_READ_ONLY; NO_DEPLOY; NO_PATIENT_IDENTITIES',flush=True)
'''
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=600)
if __name__=='__main__':main()
