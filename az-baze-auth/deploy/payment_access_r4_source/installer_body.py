"""AZ payment schedule ACL + isolated Telegram configuration. No production grants."""
import os,stat,hashlib,base64,zlib,tempfile,fcntl,subprocess as sp,http.client,time,signal,ast,pwd,grp,sys
from pathlib import Path
R=Path('/opt/az-baze-auth');T=R/'templates';A=R/'app.py';N=R/'payment_schedule.py';P=T/'bookkeeping_schedule.html';F=T/'user_form.html';S=Path('/var/lib/az-baze/payment-schedule-v1');C=Path('/etc/az-baze-payment-schedule/payment-schedule.json');OLD_C=Path('/etc/az-baze/payment-schedule.json');U='az-baze-auth.service';V=R/'venv/bin/python'

def need(ok,why):
    if not ok:raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def status(path,method="GET"):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request(method,path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(denied=None):
    for _ in range(25):
        try:
            h=status('/health');a=(status('/reports/doctor-economics/'),status('/api/reports/doctor-economics'),status('/accounting/bookkeeping/fot/'))
            if h==200 and all(x in (301,302,303,307,308,401,403) for x in a) and (denied is None or a==denied):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def put(p,b,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azdoctor-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(t,k,v)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)




def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077);need(R.resolve()==R and T.resolve()==T and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-payment-schedule-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (A,N,P,F)}
    expected={A:'58eeee0954e6a72eb971745c33e8dae625a15777da6263b41499372b4ad0039c',N:'d9d5150e1d139728d5d35e61bc3ef16e7c67b0134f18e9ce92653a4800b54465',P:'9885ece6e013d244193c613817ed3cfc9e4896b3f6a18a023562e2378a8290cc',F:'f1b248937a2bcc40871492dd7274273f2d402410553716e620168ede168768ae'}
    for p,h in expected.items():need(sha(old[p])==h,'EXACT_BASE_CHANGED '+p.name+' '+sha(old[p]))
    need(not OLD_C.exists() and not OLD_C.is_symlink() and not C.exists() and not C.is_symlink(),'CONNECTOR_ALREADY_CONFIGURED')
    need(S.resolve()==S and S.is_dir(),'STATE_ABSENT')
    new={p:fn(old[p].decode()).encode() for p,fn in ((A,patch_app),(N,patch_module),(P,patch_schedule),(F,patch_user_form))}
    need(sha(new[N])=='24f2f7e1a5af2eefb1692e82655901cc32d3a7bf68fe6930f827146926377b60','MODULE_CANDIDATE_HASH')
    need(sha(new[P])=='ba4520e2acda94f39bea3c4b9cf312e260a2771487f35107a2e85ee603b05583','TEMPLATE_CANDIDATE_HASH')
    need(sha(new[F])=='0033952064c3a98d1690c875df78c22b9e7b8959be8ee0d057f68899e96655c5','USER_FORM_CANDIDATE_HASH')
    protected={p:read(p) for p in (R/'doctor_economics.py',R/'ident_az_reports.py',R/'report_storage.py',R/'bank_bookkeeping.py',R/'bank_ledger.py',T/'bookkeeping_menu.html',T/'bookkeeping_statement.html',T/'cost_workspace.html',T/'base.html',R/'provider_resolution.py',R/'provider_resolution_banner.js',T/'provider_resolution.html')}
    pw=pwd.getpwnam(prop('User'));g=prop('Group');gid=grp.getgrnam(g).gr_gid if g else pw.pw_gid;need(pw.pw_uid!=0,'SERVICE_MUST_RUN_NONROOT')
    identity=dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(pw.pw_name,gid))
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x)
    den=health();paths=('/reports/management/','/reports/provider-links/','/accounting/bookkeeping/payment-schedule/')
    denial={p:status(p) for p in paths};need(all(x in (301,302,303,307,308,401,403) for x in denial.values()),'PROTECTED_BASELINE')
    with tempfile.TemporaryDirectory(prefix='az-payment-acl-test-') as td:
        d=Path(td)
        for p,b in new.items():(d/p.name).write_bytes(b)
        for p in (T/'base.html',T/'bookkeeping_menu.html'):(d/p.name).write_bytes(protected[p])
        for name,data in (('smoke.py',SMOKE),('acl_smoke.py',ACL_SMOKE)):(d/name).write_bytes(data)
        os.chown(d,pw.pw_uid,gid);os.chmod(d,0o700)
        for f in d.iterdir():os.chown(f,pw.pw_uid,gid);os.chmod(f,0o600)
        for name in ('smoke.py','acl_smoke.py'):sp.run([str(V),'-B',str(d/name),str(d)],cwd=d,env={'LANG':'C.UTF-8'},check=True,timeout=120,**identity)
    print('PAYMENT_ACCESS_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    backup=Path(tempfile.mkdtemp(prefix='payment-access-r4-',dir='/var/backups/az-baze'))
    for p,b in old.items():
        dest=backup/p.name;dest.write_bytes(b);need(dest.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metas={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in old};attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop');need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        need(not OLD_C.exists() and not C.exists() and not OLD_C.is_symlink() and not C.is_symlink(),'CONFIG_DRIFT')
        for p,b in new.items():attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        sp.run([str(V),'-B','-c',LIVE_ROUTES.decode()],cwd=R,env=env,check=True,timeout=90,**identity)
        svc('start');health(den)
        need(all(status(p)==code for p,code in denial.items()),'AUTH_DRIFT')
        for source in ('telegram','max'):need(status('/api/payment-schedule/'+source,'POST')==404,'WEBHOOK_MUST_REMAIN_DISABLED')
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_PAYMENT_ACCESS_R4=PASS; RUNTIME_FILES=4; SEPARATE_VIEW_FULL; OWNER_GRANTS_ONLY; NO_GRANTS; CONFIG_PATH_ISOLATED; SERVICE=ACTIVE; ANONYMOUS_DENIED; DATA_CASH_IDENT_SQL_EXISTING_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        try:
            svc('stop')
            for p in reversed(attempted):put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        finally:svc('start');health(den)
        print('ROLLBACK=PASS',flush=True);raise
    finally:
        os.close(lock)
    # Separate transaction: a Telegram setup error must not roll back ACL.
    if sys.stdin.isatty() and input('Подключить Telegram сейчас? (ДА/нет): ').strip().upper()=='ДА':
        print('START_TELEGRAM_SETUP; PAYMENT_ACCESS_ALREADY_INSTALLED',flush=True)
        namespace={'__name__':'az_payment_connector'}
        exec(compile(CONNECTOR.decode(),'connect_payment_telegram.py','exec'),namespace)
        namespace['APP_SHA']=sha(new[A]);namespace['MODULE_SHA']=sha(new[N])
        try:namespace['main']()
        except namespace['Stop'] as e:print('STOP='+str(e),flush=True);sys.exit(1)
        except (OSError,sp.SubprocessError,http.client.HTTPException,ValueError,TypeError,KeyError,AttributeError,KeyboardInterrupt,EOFError) as e:
            print('STOP='+type(e).__name__,flush=True);sys.exit(1)
    else:print('TELEGRAM_SETUP_DEFERRED',flush=True)

if __name__=='__main__':main()
