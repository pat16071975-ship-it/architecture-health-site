"""One-template update. Execute only after owner authorizes installation."""
import hashlib, os, stat, tempfile, fcntl, shutil, subprocess as sp, http.client, time, signal
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'templates/doctor_economics.html'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='b00dc2b8ab5544467a1cbb10a1e22cab24436d8b1159a47edce170e224047f5b'; NEW='a30ea5db8a7c9327487b47bd239583245b96c24a20aef58077dee9a71c838cf9'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def patch(b):
    need(sha(b)==OLD,'EXACT_BASE_CHANGED '+sha(b));s=b.decode('utf-8')
    edits=[('opened=new Set(),closed=new Set()','opened=new Set(),openParents=new Set()',1),('on=!closed.has(gk)','on=openParents.has(gk)',1),('opened.clear();closed.clear()','opened.clear();openParents.clear()',3),('b.dataset.parent?closed:opened','b.dataset.parent?openParents:opened',1), ("$('expandAll').onclick=()=>{closed.clear();period().flatMap(rows).forEach(r=>opened.add(JSON.stringify([selected,r.group,r.category])));render()}","$('expandAll').onclick=()=>{openParents.clear();opened.clear();period().flatMap(rows).forEach(r=>{openParents.add(JSON.stringify([selected,r.group]));opened.add(JSON.stringify([selected,r.group,r.category]))});render()}",1)]
    for a,z,n in edits:
        need(s.count(a)==n,'ANCHOR_CHANGED');s=s.replace(a,z)
    result=s.encode();need(sha(result)==NEW,'CANDIDATE_HASH');return result
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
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
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST');need(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT');need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-doctor-collapse-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old=read(P);new=patch(old);d=health();protected={R/'doctor_economics.py':read(R/'doctor_economics.py'),R/'report_storage.py':read(R/'report_storage.py'),R/'ident_az_reports.py':read(R/'ident_az_reports.py')}
    sp.run([str(V),'-B','-c','import sys;from jinja2 import Environment;Environment().parse(sys.stdin.read())'],input=new,check=True,timeout=30)
    if shutil.which('node'):sp.run(['node','--check','-'],input=new.split(b'<script>',1)[1].split(b'</script>',1)[0],check=True,timeout=30)
    print('TEMPLATE_CANDIDATE=PASS; SHA256='+sha(new),flush=True)
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT');backup=Path(tempfile.mkdtemp(prefix='doctor-collapse-r1-',dir=root));b=backup/P.name;b.write_bytes(old);b.chmod(0o600);need(b.read_bytes()==old,'BACKUP_VERIFY');print('BACKUP='+str(backup),flush=True)
    meta=(P.lstat(),{k:os.getxattr(P,k) for k in os.listxattr(P)});attempted=False
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop');need(read(P)==old and all(read(p)==v for p,v in protected.items()),'LIVE_DRIFT');attempted=True;put(P,new,meta);need(read(P)==new,'INSTALL_READBACK');svc('start');health(d);need(read(P)==new and all(read(p)==v for p,v in protected.items()),'DEPENDENCY_OR_TARGET_DRIFT');print('AZ_DOCTOR_COLLAPSE_R1=PASS; RUNTIME_FILES=1; SERVICE=ACTIVE; ANONYMOUS_DENIED; FINANCE_DATA_RIGHTS_SQL_IDENT=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        if attempted:put(P,old,meta);need(read(P)==old,'ROLLBACK_READBACK')
        svc('start');health(d);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
