"""Install doctor overview and owner-only report roster visibility. No financial or identity mutations."""
import hashlib,os,stat,tempfile,fcntl,shutil,subprocess as sp,http.client,time,signal,base64,zlib,ast
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; T=R/'templates/doctor_economics.html'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='4eed0b4e1527418892168b6ad4d55865133f1e17ba06e14a2545e04fdb5a22c6'
OLD_TEMPLATE='a30ea5db8a7c9327487b47bd239583245b96c24a20aef58077dee9a71c838cf9'
NEW_TEMPLATE='e8afeee1a23468168a7d925c7697a0d45ba3f5c46aaf441f1b76b2b9ae1aa4a7'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
HELPERS='''def doctor_visibility_default(provider):
    # Only explicit source evidence; unknown specialty/active is not a reason to hide.
    if provider.get('active') is False:
        return 'hidden','Не работает'
    specialty=norm_name(provider.get('specialty')).replace('ё','е')
    if re.search(r'(?<![а-яa-z])(?:медсестр[аы]|медицинск(?:ая|ие|ой) сестр[аы]|медбрат|медицинский брат|ассистент (?:врача|стоматолога))(?![а-яa-z])',specialty):
        return 'hidden','Вспомогательный персонал'
    return 'visible',''


def load_doctor_visibility():
    data=read_json(STATE/'doctor-visibility.json',{'version':1,'revision':0,'overrides':{}})
    if not isinstance(data,dict) or data.get('version')!=1 or type(data.get('revision')) is not int or data['revision']<0 or not isinstance(data.get('overrides'),dict) or any(not isinstance(k,str) or v not in ('visible','hidden','excluded') for k,v in data['overrides'].items()):
        raise ValueError('Некорректные настройки состава отчёта')
    return data


def doctor_visibility(providers,data=None):
    data=load_doctor_visibility() if data is None else data
    items={}
    for pid,p in providers.items():
        default,reason=doctor_visibility_default(p)
        explicit=data['overrides'].get(pid)
        items[pid]={'status':explicit or default,'reason':reason,'manual':explicit is not None}
    return {'revision':data['revision'],'items':items}


def set_doctor_visibility(pid,status,revision):
    if not isinstance(pid,str) or not pid or len(pid)>128 or status not in ('visible','hidden','excluded'):
        raise ValueError('Неизвестный сотрудник или действие')
    with lock('doctor-visibility'):
        providers=read_json(STATE/'snapshot.json',{'providers':{}})['providers']
        data=load_doctor_visibility()
        if str(data['revision'])!=str(revision):
            return False,doctor_visibility(providers,data)
        if pid not in providers: raise ValueError('Сотрудник отсутствует в текущем справочнике')
        if data['overrides'].get(pid)!=status:
            data['overrides'][pid]=status
            data['revision']+=1
            write_json(STATE/'doctor-visibility.json',data)
        return True,doctor_visibility(providers,data)


'''
ROUTE='''        data=report_data()
        data['visibility']=doctor_visibility(data['providers'])
        data['visibilityCsrf']=csrf_token()
        response=jsonify(data);response.headers['Cache-Control']='no-store';return response

    @app.post('/api/reports/doctor-economics/visibility')
    @permission_required('reports')
    @owner_only
    def doctor_economics_visibility():
        require_csrf()
        try:
            ok,data=set_doctor_visibility(request.form.get('id'),request.form.get('status'),request.form.get('revision'))
        except ValueError as exc:
            response=jsonify({'error':str(exc)});response.headers['Cache-Control']='no-store';return response,400
        response=jsonify({'visibility':data});response.headers['Cache-Control']='no-store'
        return response,200 if ok else 409'''
def patch(source):
    def once(a,b):
        nonlocal source
        if source.count(a)!=1:raise RuntimeError('EXACT_ANCHOR_CHANGED')
        source=source.replace(a,b,1)
    once('def register(app):',HELPERS+'def register(app):')
    once("        response=jsonify(report_data());response.headers['Cache-Control']='no-store';return response",ROUTE)
    ast.parse(source)
    return source

def candidate(b):
    need(sha(b)==OLD,'EXACT_DOCTOR_BASE_CHANGED '+sha(b))
    old=b.decode('utf-8');new=patch(old)
    def funcs(source):return {n.name:ast.dump(n) for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
    a,z=funcs(old),funcs(new)
    need(set(z)-set(a)=={'doctor_visibility_default','load_doctor_visibility','doctor_visibility','set_doctor_visibility'} and set(a)<=set(z),'FUNCTION_SET')
    need({k for k in a if a[k]!=z[k]}=={'register'},'FINANCIAL_SCOPE_CHANGED')
    compile(new,str(P),'exec')
    return new.encode()
def template(b):
    need(sha(b)==OLD_TEMPLATE,'EXACT_TEMPLATE_CHANGED '+sha(b))
    new=zlib.decompress(base64.b64decode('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'))
    need(sha(new)==NEW_TEMPLATE,'TEMPLATE_HASH');return new
SMOKE=zlib.decompress(base64.b64decode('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'))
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
    need(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-doctor-overview-visibility-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={P:read(P),T:read(T)};new={P:candidate(old[P]),T:template(old[T])}
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'app.py')}
    den=health()
    with tempfile.TemporaryDirectory(prefix='az-doctor-visibility-test-') as td:
        d=Path(td)
        for p,b in new.items():(d/p.name).write_bytes(b)
        (d/'smoke.py').write_bytes(SMOKE)
        sp.run([str(V),'-B',str(d/'smoke.py'),str(d)],cwd=d,check=True,timeout=60)
        if shutil.which('node'):sp.run(['node','--check','-'],input=new[T].split(b'<script>',1)[1].split(b'</script>',1)[0],check=True,timeout=30)
    print('DOCTOR_OVERVIEW_VISIBILITY_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='doctor-overview-visibility-',dir=root))
    for p,b in old.items():
        f=backup/p.name;f.write_bytes(b);f.chmod(0o600);need(f.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metas={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in old}
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop')
        need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        for p,b in new.items():
            attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        svc('start');health(den)
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        need(status('/api/reports/doctor-economics/visibility','POST') in (301,302,303,307,308,401,403),'ANONYMOUS_VISIBILITY_POST')
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_DOCTOR_OVERVIEW_VISIBILITY_R1=PASS; RUNTIME_FILES=2; SERVICE=ACTIVE; ANONYMOUS_DENIED; FINANCE_PAYROLL_SQL_IDENT_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for p in reversed(attempted):put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
