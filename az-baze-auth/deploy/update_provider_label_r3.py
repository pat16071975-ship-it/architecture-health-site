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

def candidates(old):
    module,banner=old
    source=module.decode('utf-8')
    req(source.count("'structure':'Отдельная структура'")==1,'EXACT_LABEL_CHANGED')
    candidate=source.replace("'structure':'Отдельная структура'","'structure':'Отделение структуры'",1)
    req(candidate.replace("'structure':'Отделение структуры'","'structure':'Отдельная структура'",1)==source,'MODULE_SCOPE')
    compile(candidate,'provider_resolution.py','exec')
    # Only the single display-label AST constant is allowed to change.
    tree=ast.parse(source);prior=ast.dump(tree)
    class Label(ast.NodeTransformer):
        def visit_Constant(self,n):
            return ast.copy_location(ast.Constant('Отделение структуры'),n) if n.value=='Отдельная структура' else n
    req(ast.dump(Label().visit(tree))==ast.dump(ast.parse(candidate)),'AST_SCOPE')
    js=banner.decode('utf-8')
    req(js.count('отдельная структура')==3 and js.count('Отдельная структура')==1,'BANNER_LABELS_CHANGED')
    updated=js.replace('отдельная структура','отделение структуры').replace('Отдельная структура','Отделение структуры')
    req(updated.replace('отделение структуры','отдельная структура').replace('Отделение структуры','Отдельная структура')==js,'BANNER_SCOPE')
    return candidate.encode('utf-8'),updated.encode('utf-8')

def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077)
    req(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-provider-resolution-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    files=(R/'provider_resolution.py',R/'provider_resolution_banner.js')
    old=tuple(read(p) for p in files)
    req(tuple(map(sha,old))==('cb15c1b94e70cefd7152c8f3263a3f2d3c3c5afb32a8674b06ea3c5438303890','6e4595d9679bf10f31430b04951043a8103f74d1e762fb6053118ff8bbd336a5'),'EXACT_BASE_CHANGED')
    new=candidates(old)
    protected={p:read(p) for p in (R/'app.py',R/'ident_az_reports.py',R/'report_storage.py',R/'doctor_economics.py',T/'provider_resolution.html')}
    baseline=health()
    for path in ('/reports/provider-links/','/api/reports/provider-resolution-status','/reports/provider-resolution-banner.js'):
        req(status(path) in (301,302,303,307,308,401,403),'NEW_ROUTE_ANONYMOUS_ACCESS '+path)
    backup=Path(tempfile.mkdtemp(prefix='provider-label-r3-',dir='/var/backups/az-baze'))
    for p,b in zip(files,old):
        dest=backup/p.name;dest.write_bytes(b);req(dest.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metadata={p:meta(p) for p in files};attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop')
        req(tuple(read(p) for p in files)==old and all(read(p)==b for p,b in protected.items()),'LIVE_DRIFT')
        for p,b in zip(files,new):
            attempted.append(p);put(p,b,metadata[p]);req(read(p)==b,'INSTALL_READBACK')
        svc('start');health(baseline)
        for path in ('/reports/provider-links/','/api/reports/provider-resolution-status','/reports/provider-resolution-banner.js'):
            req(status(path) in (301,302,303,307,308,401,403),'NEW_ROUTE_ANONYMOUS_ACCESS '+path)
        req(all(read(p)==b for p,b in protected.items()),'PROTECTED_DRIFT')
        req(tuple(read(p) for p in files)==new,'POST_DRIFT')
        print('AZ_PROVIDER_LABEL_R3=PASS; RUNTIME_FILES=2; LABEL_ONLY; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_FORMULAS_DATA_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        try:
            svc('stop')
            for p in reversed(attempted):
                b=old[files.index(p)];put(p,b,metadata[p]);req(read(p)==b,'ROLLBACK_VERIFY')
        finally:svc('start');health(baseline)
        print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
