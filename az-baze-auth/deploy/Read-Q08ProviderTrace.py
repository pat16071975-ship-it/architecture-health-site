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
from datetime import date,timedelta
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import ident_az_v2 as v,ident_az_reports as r,report_storage as s,provider_resolution,paid_services
def emit(tag,value):print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
start='2026-12-01';end='2026-12-20';exclusive='2026-12-21'
targets=set(sys.argv[1:]);assert targets and all(x.isdecimal() for x in targets),'PROVIDER_ID_REQUIRED'
store=v.configured_store();assert store
names={}
with store.connect() as c:
    c.execute('BEGIN')
    psid=r.registered_stream(store,'providers_v1');assert psid
    h=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',(psid,)).fetchone();assert h
    names={pid:json.loads(line)['data']['display_name'] for pid,line in c.execute('SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(psid,h[0]))}
assert targets<=set(names),'TARGET_NOT_IN_CATALOG'
surnames={names[pid].split()[0].casefold() for pid in targets}
def match(n):return bool(n and str(n).split()) and str(n).split()[0].casefold() in surnames
def money_maps(row):
    return {key:{n:a for n,a in (row.get(key) or {}).items() if match(n)} for key in ('dentists','clinicDocs')}
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    mappings,ignored=s._management_doctor_provider_mappings(c)
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
    links=policy['provider_links'];known=r.approved_names(mappings,ignored)
    relevant=set(targets)
    for pid,alias in links.items():
        resolved=known.get(alias,set())
        if pid in targets or match(alias) or any(match(display) for direction,display in resolved):
            relevant.add(pid)
            emit('IDENTITY_LINK',{'provider_id':pid,'catalog_name':names.get(pid),'policy_alias':alias,'resolved':sorted(resolved)})
    aliases={k:{a:n for a,n in m.items() if match(a) or match(n)} for k,m in mappings.items()}
    emit('REPORT_ALIAS_MAP',aliases)
    for source in s._paid_report_sources(c):
        first,last=source['from'],source['to']
        if not (start<=first<=last<=end):continue
        payload=source['payload'];raw={}
        for name,value in (payload.get('providers') or {}).items():
            if match(name) or any(match(m.get(name)) for m in mappings.values()):
                raw[name]={k:value.get(k) for k in ('opening','billed','paid','closing')}
        if not raw:continue
        summary=paid_services.direction_summary(payload,mappings['dent'],mappings['structure'],mappings['lab'],ignored=ignored)
        emit('ARCHIVE_SOURCE',{'kind':source['kind'],'from':first,'to':last,'source_from':source.get('sourceFrom'),'source_to':source.get('sourceTo'),'imported_at':source.get('importedAt'),'raw':raw,'mapped':money_maps(summary)})
    view=s.read_management_view(c)
    for row in view.get('doctor_paid_periods',[]):
        if start<=row.get('from','')<=row.get('to','')<=end:
            amounts=money_maps(row)
            if any(amounts.values()):
                emit('MANAGEMENT_FINAL',{'from':row['from'],'to':row['to'],'amounts':amounts})
q=store if r.registered_stream(store,'paid_services_period_v1') else v.configured_paid_period_store(store)
assert q,'Q08_STORE_MISSING'
sid=r.registered_stream(q,'paid_services_period_v1');assert sid
with q.connect() as c:
    c.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==1
    automatic=[]
    r.confirmed_paid_periods(c,q,policy,mappings,ignored,money_periods=automatic)
    for row in automatic:
        if start<=row['from']<=row['to']<=end:emit('Q08_ACCEPTED_BY_REPORT',{'from':row['from'],'to':row['to'],'amounts':money_maps(row)})
    seen=set()
    for snapshot,stop,coverage,seq,count in c.execute("SELECT snapshot_id,end,coverage,last_seq,row_count FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end>=? AND end<=? ORDER BY end DESC,last_seq DESC",(sid,start,'2026-12-16',exclusive)):
        if stop in seen:continue
        seen.add(stop)
        rows=[json.loads(line) for (line,) in c.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? ORDER BY external_id',(sid,snapshot))]
        assert len(rows)==count,'Q08_ROW_COUNT'
        bypid=defaultdict(lambda:{'rows':0,'unresolved':0,'money':Counter(),'levels':Counter()})
        statuses=Counter()
        for row in rows:
            d=row['data'];pid=d.get('provider_id');level=d.get('level');status=d.get('source_status') or 'no_status'
            statuses[status]+=1
            if pid not in relevant:continue
            summary=bypid[pid];summary['levels'][level]+=1
            if level!='patient_provider':continue
            summary['rows']+=1
            vals=[d.get(k) for k in ('opening','billed','paid','closing')]
            if d.get('evidence_complete') is not True or any(x is None for x in vals):
                summary['unresolved']+=1;continue
            for key,val in zip(('opening','billed','paid','closing'),vals):summary['money'][key]+=D(str(val))
        emit('Q08_RAW_PATIENT_PROVIDER_SUM',{'from':start,'to_exclusive':stop,'seq':seq,'coverage':coverage,'statuses':statuses,'providers':[{'id':pid,'name':names.get(pid),'present':pid in bypid,**bypid.get(pid,{})} for pid in sorted(relevant)]})
print('AZ_Q08_PROVIDER_TRACE=PASS; DATABASE_READ_ONLY; NO_SERVICE_CHANGES; NO_PATIENT_IDENTITIES',flush=True)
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

