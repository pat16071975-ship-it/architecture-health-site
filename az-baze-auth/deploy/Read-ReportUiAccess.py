#!/usr/bin/env python3
"""Read-only diagnosis of December allocation detail, report UI and access diagnostics. No patient data printed."""
import os,sys,pwd,grp,subprocess as sp,hashlib
from pathlib import Path
R=Path('/opt/az-baze-auth'); U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(x,msg):
    if not x:raise RuntimeError(msg)
BODY=r"""
import ast,contextlib,hashlib,json,os,sqlite3
from pathlib import Path
from collections import defaultdict,Counter
from decimal import Decimal as D
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import ident_az_v2 as v,ident_az_reports as r,management_lab,report_storage as s
import app as a_mod
from flask import g
def emit(tag,value):print(tag+'='+json.dumps(value,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
start='2026-12-01';end='2026-12-20'
store=v.configured_store()
assert store is not None
with store.connect() as c:
    c.execute('BEGIN')
    psid=r.registered_stream(store,'providers_v1')
    ph=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',(psid,)).fetchone() if psid else None
    catalog={}
    if ph:
        for x in c.execute('SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(psid,ph[0])):
            catalog[x[0]]=json.loads(x[1])['data'].get('display_name')
    sid=r.registered_stream(store,'service_payment_allocations_v1')
    other=defaultdict(lambda:{'amount':D(0),'rows':0});lab=D(0);seen=set()
    for day,cov,observed,applied,rows in v.finished_fact_days(c,sid,start):
        if day>end:break
        if cov=='unavailable':continue
        for row in rows:
            d=row['data'];rid=row['external_id']
            if rid in seen:continue
            seen.add(rid)
            a=D(d['amount']);gp=d.get('group_path') or []
            path='/'.join(gp) if isinstance(gp,list) else str(gp)
            if path and management_lab.is_lab_group(path):lab+=a;continue
            key=(day,path or 'UNCLASSIFIED',catalog.get(d.get('provider_id')) or 'UNMAPPED',d.get('payment_date') or 'UNKNOWN',d.get('allocation_kind') or 'UNKNOWN')
            other[key]['amount']+=a;other[key]['rows']+=1
    for key,value in sorted(other.items()):
        emit('Q07_NON_ZTL',dict(zip(('recognition_date','group','provider','payment_date','kind'),key),**value))
    emit('Q07_RECON',{'lab_group':lab,'other_group':sum((x['amount'] for x in other.values()),D(0)),'all':lab+sum((x['amount'] for x in other.values()),D(0))})
    sid=r.registered_stream(store,'service_lines_v1')
    for x in c.execute('SELECT h.day,h.invalidated,s.coverage,s.last_seq,s.observed_at,s.row_count,s.applied_at FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id WHERE h.stream_id=? AND h.day BETWEEN ? AND ? ORDER BY h.day',(sid,'2026-12-19','2026-12-21')):
        emit('SERVICE_DAY',dict(x))
    for x in c.execute('SELECT start,end,coverage,last_seq,observed_at,row_count,applied_at FROM snapshots WHERE stream_id=? ORDER BY last_seq DESC LIMIT 8',(sid,)):emit('SERVICE_LATEST_WINDOW',dict(x))
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    users=[u for u in c.execute('SELECT id,full_name,active,is_admin,email FROM users') if 'потапов' in u['full_name'].casefold()]
    with a_mod.app.app_context():
        g.db=c
        try:
            for u in users:
                rights=a_mod.explicit_permissions(u['id'])
                emit('POTAPOVA',{'name':u['full_name'],'active':bool(u['active']),'admin':bool(u['is_admin']),'reports_explicit':'reports' in rights,'reports_effective':'reports' in a_mod.user_permissions(u)})
        finally:g.pop('db',None)
    emit('POTAPOVA_COUNT',len(users))
root=Path('/opt/az-baze-auth');site=Path('/var/www/az-baze.ru/reports')
def snippet(p,source,i,span=650):
    emit('ANCHOR',{'path':str(p),'line':source.count('\n',0,i)+1,'context':source[max(0,i-span):min(len(source),i+span)]})
for name in ('doctor_economics.py','app.py','templates/user_form.html','templates/doctor_economics.html'):
    p=root/name;source=p.read_text();emit('FILE_HASH',{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    if name=='doctor_economics.py':
        t=ast.parse(source)
        for node in ast.walk(t):
            if isinstance(node,ast.FunctionDef) and (node.name in ('doctor_economics_page','doctor_economics_data','doctor_economics_visibility','owner_only') or 'after_request' in str([ast.unparse(d) for d in node.decorator_list])):
                lines=source.splitlines();first=min([node.lineno]+[d.lineno for d in node.decorator_list]);emit('DOCTOR_ROUTE_SOURCE',{'name':node.name,'source':'\n'.join(lines[first-1:node.end_lineno])})
    if name=='app.py':
        t=ast.parse(source)
        for node in ast.walk(t):
            if isinstance(node,ast.FunctionDef) and node.name in ('permission_required','bank_admin_sections','protected_admin_target','user_permissions','explicit_permissions','set_permissions','allowed_permissions'):
                emit('ACL_FUNCTION',{'name':node.name,'source':ast.get_source_segment(source,node)})
        for line in source.splitlines():
            if 'DOCTOR_COST_PERMISSION_KEYS' in line or 'PAYMENT_SCHEDULE_PERMISSION_KEYS' in line or 'EXPLICIT_PERMISSION_KEYS' in line:emit('ACL_LINE',line)
    if name=='templates/user_form.html':
        for token in ('doctor_payroll_view','doctor_prosthetics_full','payment_schedule_full','name="permissions"'):
            i=source.find(token)
            if i>=0:snippet(p,source,i)
    if name=='templates/doctor_economics.html':
        for token in ('id="manageRoster"','id="rosterPanel"','visibilityCsrf','async function load','fetch(\'/api/reports/doctor-economics\''):
            i=source.find(token)
            if i>=0:snippet(p,source,i)
needles=('сбой обновления ident','не получена полная выгрузка услуг','ручная загрузка не требуется','последний подтверждённый день')
candidates=set(root.glob('*.py'))|set((root/'templates').glob('*.html'))|set(site.rglob('*.js'))|set(site.rglob('*.html'))|set((root/'static').rglob('*.js'))
found=0
for p in sorted(candidates):
    try:
        if p.stat().st_size>5_000_000:continue
        src=p.read_text()
    except (UnicodeError,OSError):continue
    lower=src.lower()
    positions=sorted({lower.find(k) for k in needles if k in lower})
    if not positions:continue
    emit('BANNER_FILE',{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    for i in positions:snippet(p,src,i,850);found+=1
emit('BANNER_ANCHORS',found)
print('AZ_REPORT_UI_ACCESS_DIAG=PASS; DATABASE_READ_ONLY; NO_SERVICE_CHANGES',flush=True)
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


