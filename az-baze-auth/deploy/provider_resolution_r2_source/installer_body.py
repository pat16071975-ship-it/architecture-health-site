import ast,base64,zlib,hashlib,os,pwd,grp,subprocess as sp,stat,tempfile,time,http.client,sys,json,signal,fcntl
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python';T=R/'templates'

def sha(b):return hashlib.sha256(b).hexdigest()
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def req(ok,msg):
    if not ok:raise RuntimeError(msg)
def read(p):
    st=p.lstat();req(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(denied=None):
    for _ in range(25):
        try:
            h=status('/health');a=(status('/reports/management/'),status('/api/reports/data'),status('/api/ident-bridge/v2/ztl/status'))
            if h==200 and all(x in (301,302,303,307,308,400,401,403) for x in a) and (denied is None or a==denied):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def procenv():
    pid=int(prop('MainPID'));req(pid>0,'SERVICE_PID');env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x);u=prop('User');pw=pwd.getpwnam(u);gid=grp.getgrnam(prop('Group')).gr_gid if prop('Group') else pw.pw_gid;req(pw.pw_uid!=0,'SERVICE_USER_ROOT');return env,pw.pw_uid,gid,os.getgrouplist(u,gid)
def put(p,b,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azprovider-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(t,k,v)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}

def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST');os.umask(0o077)
    req(R.resolve()==R and T.resolve()==T and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT');req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-provider-resolution-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    app,r,s,d=(R/x for x in ('app.py','ident_az_reports.py','report_storage.py','doctor_economics.py'))
    old={p:read(p) for p in (app,r,s,d)}
    expected={app:('sha256','33d1b12e698a56b23ab4e2ca64d320e1b202daace37cb8fcc3b7a25636e10a42'),r:('sha256','0440bcc2cc3e90b473132892ec121380271d8df40e3699a6f899c495cecbf17d'),s:('blob','e2ac1bb3dc4502d20164a6a8a412ee5f7a22cebc'),d:('sha256','dfe907f9a464408ffadf4ad5c430d8cff6aebaa3e8d0b6caa8fd3cf7bfb9cdd2')}
    for p,(typ,hh) in expected.items():
        actual=(sha if typ=='sha256' else blob)(old[p]);req(actual==hh,'EXACT_BASE_CHANGED '+p.name+' '+actual)
    extra={R/'provider_resolution.py':MODULE,T/'provider_resolution.html':TEMPLATE,R/'provider_resolution_banner.js':BANNER};req(all(not p.exists() and not p.is_symlink() for p in extra),'NEW_PATH_EXISTS')
    new={}
    for p,patch,changed in ((app,patch_app,{'create_app','render_home_for_user'}),(r,patch_reports,{'project','merge_services'}),(s,patch_storage,{'_build_management_view','read_management_view'}),(d,patch_doctor,{'build_snapshot','provider_catalog'})):
        original=old[p].decode();candidate=patch(original);verify_scope(original,candidate,changed);compile(candidate,str(p),'exec');new[p]=candidate.encode()
    new.update(extra);compile(MODULE,'provider_resolution.py','exec')
    den=health();env,uid,gid,groups=procenv();identity=dict(user=uid,group=gid,extra_groups=groups)
    policy=Path(env.get('AZ_IDENT_V2_SERVICE_POLICY') or '/etc/az-ident007-az-v2/service-policy.json')
    protected={p:read(p) for p in (policy,R/'ident_az_v2.py',R/'report_view_cache.py',R/'finrez.py',R/'bank_bookkeeping.py',T/'base.html',T/'doctor_economics.html')}
    with tempfile.TemporaryDirectory(prefix='az-provider-resolution-test-') as td:
        stage=Path(td);stage.chmod(0o755)
        for p,b in new.items():(stage/p.name).write_bytes(b);(stage/p.name).chmod(0o644)
        for fname,b in [('base.html',protected[T/'base.html']),('smoke.py',SMOKE)]:
            f=stage/fname;f.write_bytes(b);f.chmod(0o644)
        # Synthetic HTTP and the same Q08 validators, all in temporary databases.
        sp.run([str(V),'-B',str(stage/'smoke.py'),'runtime',str(R)],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=120,**identity)
        # The real database is read-only; compare original/current candidate outputs.
        sp.run([str(V),'-B','-c',LIVE_CHECK.decode(),'pre',str(stage)],cwd=R,env=env,check=True,timeout=300,**identity)
        print('PROVIDER_RESOLUTION_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
        backup=Path(tempfile.mkdtemp(prefix='provider-resolution-r2-',dir='/var/backups/az-baze'))
        for p,b in old.items():(backup/p.name).write_bytes(b);req((backup/p.name).read_bytes()==b,'BACKUP_VERIFY')
        print('BACKUP='+str(backup),flush=True)
        metas={p:meta(p) for p in old};metas.update({R/'provider_resolution.py':meta(app),R/'provider_resolution_banner.js':meta(app),T/'provider_resolution.html':meta(T/'base.html')});attempted=[]
        def interrupt(*args):raise RuntimeError('INTERRUPTED')
        signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
        try:
            svc('stop');req(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT');req(all(not p.exists() and not p.is_symlink() for p in extra),'NEW_PATH_DRIFT')
            for p,b in new.items():
                attempted.append(p);put(p,b,metas[p]);req(read(p)==b,'INSTALL_READBACK '+p.name)
            sp.run([str(V),'-B','-c',LIVE_CHECK.decode(),'post',str(stage)],cwd=R,env=env,check=True,timeout=300,**identity)
            req(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
            svc('start');health(den)
            for path in ('/reports/provider-links/','/api/reports/provider-resolution-status','/reports/provider-resolution-banner.js'):
                req(status(path) in (301,302,303,307,308,401,403),'NEW_ROUTE_ANONYMOUS_ACCESS '+path)
            env2,uid2,gid2,groups2=procenv();req((uid2,gid2)==(uid,gid),'SERVICE_IDENTITY_CHANGED')
            req(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
            for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
            print('AZ_PROVIDER_RESOLUTION_R2=PASS; OWNER_DIRECTORY; NEW_PROVIDER_NOTICE; KNOWN_SUBSET_LABELLED; CACHE_REVISION; NO_INSTALL_DB_WRITES; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_FORMULAS_EXISTING_RIGHTS_UNCHANGED',flush=True)
        except BaseException:
            try:
                svc('stop')
                for p in reversed(attempted):
                    if p in old:put(p,old[p],metas[p]);req(read(p)==old[p],'ROLLBACK_CODE')
                    elif p.exists():req(read(p)==new[p],'ROLLBACK_NEW_PATH_DRIFT');p.unlink()
            finally:svc('start');health(den)
            print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
