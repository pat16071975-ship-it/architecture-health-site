#!/usr/bin/env python3
"""Move the existing entry point after all definitions; preserve calculation code."""
import ast,fcntl,grp,hashlib,json,os,pwd,stat,subprocess as sp,sys,tempfile
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; V=R/'venv/bin/python'
U='az-baze-doctor-economics.service'; T='az-baze-doctor-economics.timer'; WEB='az-baze-auth.service'
SNAP=Path('/var/lib/az-baze/doctor-economics-v1/snapshot.json')
OLD='909d73598871d929007f1148b1d3885c01ff0bb1f0b8101cef2433245d7fe9d6'
GUARD="if __name__=='__main__': main()"
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    s=p.lstat();need(p.resolve()==p and stat.S_ISREG(s.st_mode) and s.st_nlink==1,'UNSAFE_FILE '+p.name);return p.read_bytes()
def patch(b):
    s=b.decode('utf-8'); tree=ast.parse(s); nodes=tree.body
    guard=ast.dump(ast.parse(GUARD).body[0]); ix=[i for i,n in enumerate(nodes) if ast.dump(n)==guard]
    need(len(ix)==1,'ENTRYPOINT_COUNT'); i=ix[0]; n=nodes[i]
    funcs=[j for j,t in enumerate(nodes) if isinstance(t,ast.FunctionDef) and t.name=='latest_current_r5']
    need(len(funcs)==1 and i<funcs[0] and n.lineno==n.end_lineno,'EXPECTED_ORDER')
    lines=s.splitlines(keepends=True); line=lines.pop(n.lineno-1)
    need(line.strip()==GUARD,'ENTRYPOINT_TEXT')
    candidate=(''.join(lines).rstrip('\n')+'\n\n'+line.rstrip('\n')+'\n').encode()
    result=ast.parse(candidate); expected=nodes[:i]+nodes[i+1:]+[n]
    need([ast.dump(x) for x in result.body]==[ast.dump(x) for x in expected], 'NON_ENTRYPOINT_AST_CHANGED')
    compile(candidate,str(P),'exec');return candidate

def prop(unit,p):return sp.check_output(['systemctl','show',unit,'-p',p,'--value'],text=True,timeout=10).strip()
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-doctor-cli-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p)
        fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def env_context():
    need(prop(WEB,'ActiveState')=='active' and prop(WEB,'WorkingDirectory')==str(R),'WEB_CONTEXT')
    pid=int(prop(WEB,'MainPID'));need(pid>0,'WEB_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop(U,'User');group=prop(U,'Group');pw=pwd.getpwnam(user);gid=grp.getgrnam(group).gr_gid
    need(user=='azadmin' and group=='www-data' and pw.pw_uid!=0,'JOB_IDENTITY')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
PROBE=r'''
import runpy,sys,sqlite3
from pathlib import Path
p=str(Path(sys.argv[1]).resolve()); expected=sys.argv[2]=='yes'
class StopBeforeMain(Exception):pass
real=sqlite3.connect
def ro(database,*args,**kw):
    assert isinstance(database,str) and database.startswith('file:') and kw.get('uri') and '?mode=ro' in database,'SQL_READ_ONLY_REQUIRED'
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
seen=[]
def trace(frame,event,arg):
    if event=='call' and frame.f_code.co_name=='main' and frame.f_code.co_filename==p:
        seen.append(callable(frame.f_globals.get('latest_current_r5')))
        raise StopBeforeMain
    return trace
sys.settrace(trace)
try:runpy.run_path(p,run_name='__main__')
except StopBeforeMain:pass
finally:sys.settrace(None)
assert seen==[expected],('CLI_ORDER',seen,expected)
print('CLI_ENTRYPOINT_PROBE='+('CANDIDATE_PASS' if expected else 'OLD_DEFECT_REPRODUCED'),flush=True)
'''
POST=r'''
import contextlib,json,sqlite3
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    assert isinstance(database,str) and database.startswith('file:') and kw.get('uri') and '?mode=ro' in database,'SQL_READ_ONLY_REQUIRED'
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import doctor_economics as d, report_storage as s
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    cached=d.read_json(d.STATE/'snapshot.json',None);assert cached
    fresh=d.build_snapshot(c,None);month=d.current_month();m=cached['months'][month];f=fresh['months'][month]
    def amounts(x):return {k:sum((D(str(z['amount'])) for z in v),D(0)) for k,v in x.get('services',{}).items()}
    a,b=amounts(m),amounts(f);keys=set(a)|set(b);mismatches=sum(a.get(k,0)!=b.get(k,0) for k in keys)
    equal=m==f
    print('DOCTOR_SNAPSHOT_POST='+json.dumps({'createdAt':cached['createdAt'],'month':month,'servicesThrough':m.get('servicesThrough'),'serviceMissingDays':m.get('serviceMissingDays'),'paidThrough':m.get('paidThrough'),'visitsThrough':m.get('visitsThrough'),'published_services':str(sum(a.values(),D(0))),'source_services':str(sum(b.values(),D(0))),'doctor_checks':len(keys),'doctor_mismatches':mismatches,'same_month_as_fresh':equal,'same_source_signature':cached.get('signature')==fresh.get('signature')},ensure_ascii=False),flush=True)
    assert equal and not mismatches,'SNAPSHOT_SOURCE_CHANGED_OR_STALE'
print('SNAPSHOT_RECONCILIATION=PASS; DATABASE_READ_ONLY',flush=True)
'''
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop(T,'ActiveState')=='active' and prop(T,'UnitFileState')=='enabled','TIMER_NOT_ACTIVE')
    need(prop(U,'WorkingDirectory')==str(R) and prop(U,'Type')=='oneshot','JOB_CONTEXT')
    entry=prop(U,'ExecStart');need('argv[]='+str(V)+' -B '+str(P)+' --refresh ;' in entry,'JOB_ENTRYPOINT_CHANGED')
    need(prop(U,'ActiveState') in ('failed','inactive'),'JOB_BUSY')
    old=read(P);need(sha(old)==OLD,'EXACT_SOURCE_CHANGED '+sha(old));new=patch(old)
    bm=meta(P);env,identity=env_context()
    with tempfile.TemporaryDirectory(prefix='az-doctor-cli-') as name:
        stage=Path(name);os.chmod(stage,0o755)
        for tag,b,expect in [('old',old,'no'),('new',new,'yes')]:
            path=stage/(tag+'.py');path.write_bytes(b);os.chmod(path,0o644)
            sp.run([str(V),'-B','-c',PROBE,str(path),expect],cwd=R,env=env,check=True,timeout=90,**identity)
    print('AZ_DOCTOR_CLI_PREFLIGHT=PASS; ONLY_ENTRYPOINT_MOVED; NO_PRODUCTION_WRITES',flush=True)
    if input('Исправить запуск и запустить штатную службу аналитики? (ДА/нет): ').strip().casefold()!='да':
        print('INSTALL_CANCELLED');return
    need(read(P)==old and prop(U,'ActiveState') in ('failed','inactive'),'LIVE_CHANGED_OR_JOB_BUSY')
    backup=Path(tempfile.mkdtemp(prefix='doctor-cli-r3-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
    (backup/P.name).write_bytes(old);(backup/'snapshot.json').write_bytes(read(SNAP));print('BACKUP='+str(backup),flush=True)
    put(P,new,bm)
    try:
        sp.run(['systemctl','start',U],check=True,timeout=960)
        need(prop(U,'Result')=='success' and prop(U,'ExecMainStatus')=='0','JOB_FAILED')
    except BaseException:
        # Never restore source while a job is still running; leave it for explicit inspection.
        if prop(U,'ActiveState') in ('failed','inactive') and read(P)==new:
            put(P,old,bm);print('SOURCE_ROLLBACK=PASS; SNAPSHOT_BACKUP_RETAINED',flush=True)
        else:print('STOP=JOB_STATE_REQUIRES_INSPECTION',flush=True)
        raise
    need(read(P)==new and prop(T,'ActiveState')=='active' and prop(WEB,'ActiveState')=='active','POST_SERVICE_CONTEXT')
    print('JOB_EXECUTION=PASS; TIMER=ACTIVE; NEXT='+prop(T,'NextElapseUSecRealtime'),flush=True)
    print('RUNTIME_SHA256 '+P.name+'='+sha(new),flush=True)
    # Normal scheduled service is the only publisher. An independent RO rebuild checks actual output.
    sp.run([str(V),'-B','-c',POST],cwd=R,env=env,check=True,timeout=600,**identity)
    print('AZ_DOCTOR_CLI_R3=PASS; SERVICE_RUN; SNAPSHOT_VERIFIED; TIMER_UNCHANGED; FINANCIAL_ALGORITHMS_UNCHANGED; NO_AUTH_RESTART',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
