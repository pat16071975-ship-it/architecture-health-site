#!/usr/bin/env python3
"""Read-only audit of restored service accruals and live projections. No patient data."""
import os,pwd,grp,subprocess as sp
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3,os
from collections import Counter,defaultdict
from pathlib import Path
from datetime import date,datetime,timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,doctor_economics as d,ident_az_v2 as v,ident_az_reports as r,provider_resolution

def emit(k,x):print(k+'='+json.dumps(x,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
def eq(a,b):
    try:return a is not None and b is not None and not isinstance(a,bool) and abs(D(str(a))-D(str(b)))<=D('.01')
    except (ValueError,TypeError,ArithmeticError):return False
def safe(k,fn):
    try:return fn()
    except Exception as e:emit(k,{'error_type':type(e).__name__});return None
zone=ZoneInfo('Asia/Novosibirsk');now=datetime.now(zone);today=now.date();first=date(2026,12,1);last=min(today-timedelta(days=1),date(2026,12,31))
assert last>=date(2026,12,20),'AUDIT_PERIOD'
days=[(first+timedelta(days=i)).isoformat() for i in range((last-first).days+1)]
excel=[839800,445580,165110,208860,304600,96300,90890,487888,385150,185880,294898,123250,338950,387850,835875,98350,118100,665250,249300,138970]
# Independent reference validated earlier; no data import.
assert sum(excel)==6460851 and sum(excel[-2:])==388270
ref={day:amt for day,amt in zip(days,excel)}
store=v.configured_store();assert store is not None
sid=r.registered_stream(store,'service_lines_v1');assert sid
print('NOVOSIBIRSK_NOW='+now.isoformat(),flush=True)
st=store.status(sid);emit('SERVICE_STREAM_STATUS',{k:st.get(k) for k in ('status','dataset','accepted_batches','max_sequence','last_accepted_at','last_applied_snapshot_id','last_applied_at','last_applied_coverage','last_error_code') if k in st})
source={};exact_by_day={};raw_doctor=defaultdict(Counter);dups=0;seen=set()
with store.connect() as sc:
    sc.execute('BEGIN');assert sc.execute('PRAGMA query_only').fetchone()[0]==1
    heads={x[0]:tuple(x[1:]) for x in sc.execute('SELECT day,full_snapshot_id,latest_snapshot_id,invalidated FROM day_heads WHERE stream_id=? AND day>=? AND day<=?',(sid,days[0],days[-1]))}
    for day,cov,observed,applied,records in v.finished_fact_days(sc,sid,days[0]):
        if day>days[-1]:break
        if day not in heads:continue
        full,latest,invalidated=heads[day];h=sc.execute('SELECT last_seq,row_count FROM snapshots WHERE stream_id=? AND snapshot_id=?',(sid,latest)).fetchone()
        local_obs=datetime.fromisoformat(observed.replace('Z','+00:00')).astimezone(zone).date()
        closed=bool(not invalidated and cov=='full_window' and full==latest and applied is not None and local_obs>date.fromisoformat(day))
        posted=[x for x in records if x.get('operation')=='upsert' and x['data'].get('status')=='posted']
        value=sum((D(x['data']['billed_amount']) for x in posted),D(0)) if not invalidated and cov in ('full_window','partial_window') else None
        source[day]={'coverage':cov,'observed':observed,'sequence':h[0] if h else None,'rows':len(records),'closed':closed,'invalidated':bool(invalidated),'amount':value}
        if closed:
            exact_by_day[day]=value
            for row in posted:
                rid=row['external_id']
                if rid in seen:dups+=1
                seen.add(rid)
                x=row['data']
                if x['line_kind']!='retail' and x.get('provider_id') is not None:raw_doctor[day][x['provider_id']]+=D(x['billed_amount'])
    exact_19_20=all(day in exact_by_day and eq(exact_by_day[day],ref[day]) for day in ('2026-12-19','2026-12-20'))
    emit('SOURCE_SUM_19_20',{'expected':388270,'actual':sum((exact_by_day[day] for day in ('2026-12-19','2026-12-20')),D(0)) if all(day in exact_by_day for day in ('2026-12-19','2026-12-20')) else None,'matched_closed_days':exact_19_20,'duplicate_posted_external_id_occurrences':dups})
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==1
    fresh=s._build_management_view(c);view=s.read_management_view(c)
    status=view.get('ident_status') or {};pub=s._management_ident_projection(status,False)
    billed={x['date']:x for x in pub.get('billed_core_days',[]) if isinstance(x,dict) and 'date'in x}
    rows=s.downstream_report_rows(c)
    emit('REPORT_CACHE',{'same_downstream':fresh.get('downstream_rows')==view.get('downstream_rows'),'same_billed_metadata':(fresh.get('ident_status') or {}).get('billed_core_days')==status.get('billed_core_days')})
    mtd=None;total=D(0);complete=True;outcomes={}
    for day in days:
        if day not in exact_by_day:complete=False
        else:total+=exact_by_day[day]
        expected=total if complete else None
        mgmt=(billed.get(day) or {}).get('billedTotal');down=(rows.get(day) or {}).get('billedTotal')
        ok=expected is not None and eq(expected,mgmt) and eq(expected,down)
        outcomes[day]=ok
        if day>='2026-12-19' or not ok:
            emit('BILLED_DAY',{'date':day,'source':source.get(day),'excel_daily':ref.get(day),'source_mtd_closed':expected,'management_mtd':mgmt,'downstream_mtd':down,'match':ok})
    x18=(rows.get('2026-12-18') or {}).get('billedTotal');x20=(rows.get('2026-12-20') or {}).get('billedTotal');m18=(billed.get('2026-12-18') or {}).get('billedTotal');m20=(billed.get('2026-12-20') or {}).get('billedTotal')
    def diff(a,b):return D(str(a))-D(str(b)) if a is not None and b is not None else None
    emit('REPORT_INCREMENT_19_20',{'expected':388270,'management':diff(m20,m18),'downstream':diff(x20,x18),'mtd_dec20_expected':6460851,'mtd_dec20_management':m20,'mtd_dec20_downstream':x20,'match':eq(diff(m20,m18),388270) and eq(diff(x20,x18),388270) and eq(m20,6460851) and eq(x20,6460851)})
    def fin():
        import finrez as f
        f.db=lambda:c
        for label,flag in (('FINREZ_MONTH',False),('FORECAST_MONTH',True)):
            row=f._management_months(forecast=flag).get('2026-12') or {}
            when=row.get('date');val=row.get('billedTotal');expected=(rows.get(when) or {}).get('billedTotal')
            emit(label,{'date':when,'billedTotal':val,'same_date_downstream':expected,'match':eq(val,expected)})
    safe('FINREZ_FORECAST_ERROR',fin)
    def analytics():
        cached=d.read_json(d.STATE/'snapshot.json',None)
        assert cached is not None,'NO_DOCTOR_SNAPSHOT'
        fresh_doctor=d.build_snapshot(c,None)
        m=cached.get('months',{}).get('2026-12') or {};f=fresh_doctor.get('months',{}).get('2026-12') or {}
        maps,ignored=s._management_doctor_provider_mappings(c)
        policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
        expected=Counter()
        with store.connect() as sc:
            sc.execute('BEGIN');catalog=d.provider_catalog(sc,store,policy,maps,ignored)
        def included(day):return Counter({pid:a for pid,a in raw_doctor[day].items() if pid in catalog and catalog[pid]['direction']!='ignore'})
        for day in exact_by_day:expected.update(included(day))
        actual={pid:sum((D(str(x['amount'])) for x in rr),D(0)) for pid,rr in m.get('services',{}).items()};keys=set(expected)|set(actual)
        errors=sum(not eq(expected.get(pid,0),actual.get(pid,0)) for pid in keys)
        a19_20=sum((sum(included(day).values(),D(0)) for day in ('2026-12-19','2026-12-20')),D(0)) if exact_19_20 else None
        emit('DOCTOR_ANALYTICS',{'snapshot_created':cached.get('createdAt'),'current_open':m.get('openMonth'),'services_through':m.get('servicesThrough'),'missing_service_days':m.get('serviceMissingDays'),'service_days':m.get('serviceDays'),'expected_days':m.get('expectedDays'),'source_included_19_20':a19_20,'source_included_mtd':sum(expected.values(),D(0)),'published_included_mtd':sum(actual.values(),D(0)),'provider_checks':len(keys),'provider_mismatches':errors,'same_month_as_fresh':m==f,'match':bool(m and not errors and m==f and m.get('serviceDays')==len(exact_by_day))})
    safe('DOCTOR_ANALYTICS_ERROR',analytics)
    after=[day for day in days if day>='2026-12-21']
    emit('SUBSEQUENT_CLOSED_DAYS',{'days':after,'source_complete':all(day in exact_by_day for day in after),'report_matches':all(outcomes.get(day) for day in after),'source_missing':[day for day in days if day not in exact_by_day],'report_mismatch':[day for day in days if not outcomes.get(day)]})
print('AZ_DECEMBER_BILLING_RECOVERY_AUDIT=COMPLETE; READ_ONLY_DATABASE; NO_DEPLOY; NO_PATIENT_IDENTITIES',flush=True)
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
