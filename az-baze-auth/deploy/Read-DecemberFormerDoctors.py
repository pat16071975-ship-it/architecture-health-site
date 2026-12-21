#!/usr/bin/env python3
"""Trace corporate recognition, service dates, visits and report doctor amounts. No patient identities."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3,sys
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal as D
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import ident_az_v2 as v,ident_az_reports as r,report_storage as s
def emit(tag,value):print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
start='2026-12-01';end='2026-12-20';exclusive='2026-12-21'
targets={x.casefold() for x in sys.argv[1:]}
assert targets,'SURNAME_REQUIRED'
def match(name):return bool(str(name or '').split()) and str(name).split()[0].casefold() in targets
def days(c,sid):
    heads=dict(c.execute("SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day BETWEEN ? AND ?",(sid,start,end)))
    for day,cov,obs,applied,rows in v.finished_fact_days(c,sid,start):
        if day>end:break
        if not heads.get(day,1) and cov!='unavailable':yield day,cov,rows
s0=v.configured_store();assert s0 is not None
names={}; selected={}; alloc=defaultdict(lambda:{'amount':D(0),'rows':0,'line_witness':Counter()})
with s0.connect() as c:
    c.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==1
    sid=r.registered_stream(s0,'providers_v1');assert sid
    h=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',(sid,)).fetchone();assert h
    for rid,line in c.execute('SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(sid,h[0])):
        d=json.loads(line)['data'];names[rid]=d['display_name']
        if match(d['display_name']):selected[rid]=d['display_name'];emit('PROVIDER',{'name':d['display_name'],'id':rid,'active':d.get('active')})
    assert selected,'TARGETS_NOT_FOUND'
    ssid=r.registered_stream(s0,'service_lines_v1');assert ssid
    aid=r.registered_stream(s0,'service_payment_allocations_v1');assert aid
    seen=set();coverage={}
    for day,cov,rows in days(c,aid):
        coverage[day]=cov
        for row in rows:
            d=row['data'];pid=d.get('provider_id')
            if pid not in selected:continue
            assert row['external_id'] not in seen,'DUPLICATE_ALLOCATION'
            seen.add(row['external_id'])
            k=(pid,d.get('recognition_date'),d.get('service_date'),d.get('payment_date'),d.get('allocation_kind'))
            item=alloc[k];item['amount']+=D(d['amount']);item['rows']+=1
            witness=c.execute("""SELECT x.row_json FROM snapshot_rows x JOIN day_heads h
              ON h.stream_id=x.stream_id AND h.day=x.day AND (h.latest_snapshot_id=x.snapshot_id OR h.full_snapshot_id=x.snapshot_id)
              JOIN snapshots p ON p.stream_id=x.stream_id AND p.snapshot_id=x.snapshot_id
              WHERE x.stream_id=? AND x.external_id=? AND h.invalidated=0 AND p.coverage='full_window'
              ORDER BY p.last_seq DESC LIMIT 1""",(ssid,d.get('service_line_id'))).fetchone()
            if witness:
                w=json.loads(witness[0])['data']
                item['line_witness']['matching_service_date' if w.get('service_date') and w.get('service_date')==d.get('service_date') and w.get('provider_id')==pid else 'different_date_or_provider']+=1
            else:item['line_witness']['not_available_in_received_service_history']+=1
    sums=defaultdict(Counter)
    for (pid,rec,serv,pay,kind),item in sorted(alloc.items(),key=lambda z:tuple(str(x or '') for x in z[0])):
        sums[pid]['all']+=item['amount']
        sums[pid]['service_before_dec' if serv and serv<start else 'service_dec' if serv and start<=serv<=end else 'service_date_missing_or_outside']+=item['amount']
        if not pay:sums[pid]['payment_date_unknown']+=item['amount']
        emit('ALLOCATION',{'provider':selected[pid],'recognition_date':rec,'service_date':serv,'payment_date':pay,'kind':kind,**item})
    emit('ALLOCATION_COVERAGE',coverage)
    for pid,name in selected.items():emit('ALLOCATION_SUM',{'name':name,'amounts':dict(sums[pid])})
    for dataset in ('service_lines_v1','completed_visits_v1'):
        stream=r.registered_stream(s0,dataset);assert stream
        covs={};stats=defaultdict(Counter);seen=set()
        for day,cov,rows in days(c,stream):
            covs[day]=cov
            for row in rows:
                d=row['data'];pid=d.get('provider_id')
                if pid not in selected:continue
                assert row['external_id'] not in seen,'DUPLICATE_SOURCE_ROW'
                seen.add(row['external_id'])
                stat=stats[pid]
                if dataset=='service_lines_v1':
                    if d.get('status')!='posted':continue
                    stat['posted_report_lines']+=1
                    stat['billed_report_date']+=D(d['billed_amount'])
                    sd=d.get('service_date')
                    if sd and start<=sd<=end:
                        stat['actual_dec_service_lines']+=1;stat['actual_dec_service_amount']+=D(d['billed_amount'])
                    elif not sd:stat['missing_service_date']+=1
                elif d.get('status')=='completed':
                    stat['completed_visits']+=1;stat[d.get('visit_kind','unknown')]+=1
        emit('DECEMBER_ACTIVITY',{'dataset':dataset,'full_days':sum(x=='full_window' for x in covs.values()),'missing_or_partial_days':[f'2026-12-{i:02d}' for i in range(1,21) if covs.get(f'2026-12-{i:02d}')!='full_window'],'providers':[{'name':name,'counts':{**({'posted_report_lines':0,'billed_report_date':0,'actual_dec_service_lines':0,'actual_dec_service_amount':0,'missing_service_date':0} if dataset=='service_lines_v1' else {'completed_visits':0}),**stats[pid]}} for pid,name in selected.items()]})
q=s0 if r.registered_stream(s0,'paid_services_period_v1') else v.configured_paid_period_store(s0)
if q is not None:
    sid=r.registered_stream(q,'paid_services_period_v1')
    if sid:
        with q.connect() as c:
            c.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==1
            windows=c.execute("""SELECT snapshot_id,end,coverage,last_seq FROM snapshots
            WHERE stream_id=? AND start=? AND end<=? ORDER BY end DESC,last_seq DESC""",(sid,start,exclusive))
            ends=set()
            for snap,to,cov,seq in windows:
                if to in ends:continue
                ends.add(to)
                found=set()
                for (line,) in c.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(sid,snap)):
                    d=json.loads(line)['data'];pid=d.get('provider_id')
                    if d.get('level')=='provider' and pid in selected:
                        found.add(pid);emit('Q08_PROVIDER',{'name':selected[pid],'from':start,'to_exclusive':to,'coverage':cov,'seq':seq,**{k:d.get(k) for k in ('opening','billed','paid','closing','evidence_complete')}})
                emit('Q08_WINDOW',{'from':start,'to_exclusive':to,'coverage':cov,'seq':seq,'missing_provider_rows':[name for pid,name in selected.items() if pid not in found]})
                if len(ends)>=3:break
            if not ends:emit('Q08_WINDOW',{'status':'NO_MTD_WINDOW'})
# The ordinary management read; print only requested doctor aggregates, not raw records.
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    view=s.read_management_view(c)
    def maps(row):
        return {key:{n:a for n,a in row[key].items() if match(n) and isinstance(a,(int,float,D,type(None)))} for key in ('dentists','clinicDocs') if isinstance(row.get(key),dict)}
    def visit_rows(value,path,depth=0):
        if depth>3:return
        if isinstance(value,list):
            for row in value:visit_rows(row,path,depth+1)
        elif isinstance(value,dict):
            at=value.get('to') or value.get('asOf') or value.get('date')
            if not at and path and isinstance(path[-1],str) and len(path[-1])==10:at=path[-1]
            if isinstance(at,str) and start<=at<=end:
                x=maps(value)
                if any(x.values()):emit('MANAGEMENT_DOCTORS',{'source_key':'/'.join(path[:2]),'from':value.get('from'),'to':at,'amounts':x})
                return
            for k,val in value.items():
                if isinstance(k,str) and (depth==0 and any(t in k.lower() for t in ('doctor','data','record','paid')) or depth>0 and (k=='2026-12' or len(k)==10 and start<=k<=end)):
                    visit_rows(val,path+[k],depth+1)
    visit_rows(view,[])
    emit('REPORT_READ',{'status':'OK'})
print('AZ_FORMER_DOCTORS_AUDIT=PASS; DATABASE_READ_ONLY; NO_SERVICE_CHANGES; NO_PATIENT_IDENTITIES',flush=True)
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

