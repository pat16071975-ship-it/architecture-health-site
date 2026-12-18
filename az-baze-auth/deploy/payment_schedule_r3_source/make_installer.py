from pathlib import Path
import base64,zlib,hashlib
H=Path(__file__).parent
prior=(H.parent/'az-doctor-workspace-r3/update_doctor_workspace_r3.py').read_text();shared=prior[prior.index('def prop(n):'):prior.index('def main():',prior.index('def prop(n):'))]
s='''"""AZ BAZE payment schedule R3: four priorities and deadline urgency; owner-only manual entry, disabled Telegram/MAX webhook receivers, shared deduplication."""
import os,stat,hashlib,base64,zlib,tempfile,fcntl,subprocess as sp,http.client,time,signal,ast,pwd,grp
from pathlib import Path
R=Path('/opt/az-baze-auth');T=R/'templates';A=R/'app.py';N=R/'payment_schedule.py';P=T/'bookkeeping_schedule.html';S=Path('/var/lib/az-baze/payment-schedule-v1');C=Path('/etc/az-baze/payment-schedule.json');U='az-baze-auth.service';V=R/'venv/bin/python'
OLD_A='5c0d96f484047a06e48376686b7133faba430808be78b0718567b0881b8fdf1a'
OLD_P='d35f1fe76f40c4706ce0e5eb6601ad950295f289d73dd06f44ca95ce17b3a81a'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
'''+(H/'patch.py').read_text()+'\n'
for key,name in [('MODULE','payment_schedule.py'),('TEMPLATE','bookkeeping_schedule.html'),('SMOKE','smoke.py'),('PATCH','patch.py'),('LIVE_ROUTES','live_routes.py')]:
    data=(H/name).read_bytes();s+=key+'=zlib.decompress(base64.b64decode('+repr(base64.b64encode(zlib.compress(data,9)).decode())+'))\n';s+='assert sha('+key+')=='+repr(hashlib.sha256(data).hexdigest())+'\n'
s+=shared+'''
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(R.resolve()==R and T.resolve()==T and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-payment-schedule-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (A,P)}
    need(sha(old[A])==OLD_A,'EXACT_APP_BASE_CHANGED '+sha(old[A]))
    need(sha(old[P])==OLD_P,'EXACT_PLACEHOLDER_CHANGED '+sha(old[P]))
    need(all(not p.exists() and not p.is_symlink() for p in (N,S,C)),'SCHEDULE_ALREADY_PRESENT')
    need(S.parent.resolve()==S.parent and S.parent.is_dir(),'STATE_PARENT')
    pw=pwd.getpwnam(prop('User'));g=prop('Group');gid=grp.getgrnam(g).gr_gid if g else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_MUST_RUN_NONROOT')
    new={A:patch_app(old[A].decode('utf-8')).encode('utf-8'),P:TEMPLATE,N:MODULE}
    compile(MODULE,str(N),'exec')
    protected={p:read(p) for p in (R/'doctor_economics.py',R/'ident_az_reports.py',R/'report_storage.py',R/'bank_bookkeeping.py',R/'bank_ledger.py',T/'bookkeeping_menu.html',T/'bookkeeping_statement.html',T/'cost_workspace.html',T/'bank_bookkeeping_table.html',T/'bank_operations.html',T/'base.html',R/'provider_resolution.py',R/'provider_resolution_banner.js',T/'provider_resolution.html',T/'user_form.html')}
    den=health()
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    live_env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\\0') if b'=' in x)
    rejected=(301,302,303,307,308,400,401,403,404,405)
    before_hooks={k:status('/api/payment-schedule/'+k,'POST') for k in ('telegram','max')}
    need(all(x in rejected for x in before_hooks.values()),'UNEXPECTED_PREEXISTING_WEBHOOK_RESPONSE '+str(before_hooks))
    print('WEBHOOK_HTTP_BASELINE='+str(before_hooks),flush=True)
    with tempfile.TemporaryDirectory(prefix='az-payment-schedule-test-') as td:
        d=Path(td)
        for p,b in new.items():
            if p==A:continue
            (d/p.name).write_bytes(b)
        (d/'app.py').write_bytes(old[A]);(d/'base.html').write_bytes(protected[T/'base.html']);(d/'smoke.py').write_bytes(SMOKE);(d/'patch.py').write_bytes(PATCH)
        os.chown(d,pw.pw_uid,gid);os.chmod(d,0o700)
        for f in d.iterdir():os.chown(f,pw.pw_uid,gid);os.chmod(f,0o600)
        sp.run([str(V),'-B',str(d/'smoke.py'),str(d)],cwd=d,env={'LANG':'C.UTF-8'},user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(pw.pw_name,gid),check=True,timeout=90)
    print('PAYMENT_SCHEDULE_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='payment-schedule-r3-',dir=root))
    for p,b in old.items():
        f=backup/p.name;f.write_bytes(b);f.chmod(0o600);need(f.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
    metas={p:meta(p) for p in old};metas[N]=meta(R/'bank_bookkeeping.py')
    attempted=[];created=False
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop')
        need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        need(all(not p.exists() and not p.is_symlink() for p in (N,S,C)),'NEW_PATH_DRIFT')
        S.mkdir(mode=0o700);created=True;os.chown(S,pw.pw_uid,gid);os.chmod(S,0o700)
        for p,b in new.items():
            attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        # Verify the actual installed Flask route map as the same service
        # identity before production service is restarted. No secrets printed.
        sp.run([str(V),'-B','-c',LIVE_ROUTES.decode()],cwd=R,env=live_env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(pw.pw_name,gid),check=True,timeout=90)
        svc('start');health(den)
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        for path,method in [('/accounting/bookkeeping/payment-schedule/','GET'),('/accounting/bookkeeping/payment-schedule/save','POST'),('/accounting/bookkeeping/payment-schedule/change','POST'),('/accounting/bookkeeping/payment-schedule/document/invalid/invalid','GET')]:
            need(status(path,method) in (301,302,303,307,308,401,403),'ANONYMOUS_ACCESS '+path)
        for source in ('telegram','max'):
            actual=status('/api/payment-schedule/'+source,'POST')
            print('DISABLED_HTTP '+source+'='+str(actual),flush=True)
            need(actual in rejected and actual==before_hooks[source],'WEBHOOK_MUST_BE_DISABLED '+source+' BEFORE='+str(before_hooks[source])+' AFTER='+str(actual))
        need(not C.exists() and not C.is_symlink(),'CONFIG_MUST_BE_ABSENT')
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_PAYMENT_SCHEDULE_R3=PASS; RUNTIME_FILES=3; MANUAL_ENTRY; DEDUP; FOUR_PRIORITY_RANKS; DUE_URGENCY; MANUAL_URGENT; FILTER_SORT; TELEGRAM_MAX_RECEIVERS_DISABLED; LIVE_ROUTE_MAP_VERIFIED; PROVIDER_DIRECTORY_PRESERVED; SERVICE=ACTIVE; ANONYMOUS_DENIED; RIGHTS_SQL_CASH_IDENT_UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for p in reversed(attempted):
            if p==N:
                if p.exists():need(read(p)==new[p],'ROLLBACK_NEW_MODULE_DRIFT');p.unlink()
                need(not p.exists() and not p.is_symlink(),'ROLLBACK_NEW_MODULE')
            else:put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        if created:
            try:S.rmdir()
            except OSError:print('PAYMENT_SCHEDULE_STATE_PRESERVED_NONEMPTY',flush=True)
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
'''
out=H/'update_payment_schedule_r3.py';out.write_text(s);compile(s,str(out),'exec');print(len(s.encode()),hashlib.sha256(s.encode()).hexdigest())
