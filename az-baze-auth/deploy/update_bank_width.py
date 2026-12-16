"""Scoped repair of the bank ledger page width. No data or backend changes."""
import os,stat,tempfile,hashlib,subprocess as sp,time,http.client,fcntl
from pathlib import Path
P=Path('/opt/az-baze-auth/templates/bank_bookkeeping_table.html')
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python'
OLD='9bd93632a082c0a55003c8c5eeb4a09f09fd40b272bfbae0a0e61095b35d5695'
NEW='2b0159287becf1e9e1167ad51f81c0ec2812d2774d3b328ff7749cde42416ea3'
CSS="""/* Only the owner bookkeeping page includes this section. */
body:has(.bank-section) .shell{width:calc(100% - 32px);max-width:none}
.bank-section.card{padding:18px}
.bank-section .bank-grid{font-size:12px}
.bank-section .bank-grid th,.bank-section .bank-grid td{padding:8px 6px}
.bank-section .bank-grid th:first-child,.bank-section .bank-grid td:first-child{min-width:200px}
.bank-section .bank-grid th:nth-child(2){min-width:126px}
@media(max-width:650px){body:has(.bank-section) .shell{width:calc(100% - 16px)}.bank-section.card{padding:12px}}
"""
def need(x,label):
    if not x:raise RuntimeError(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=4)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});r=c.getresponse();r.read();return r.status
    finally:c.close()
def active():return sp.check_output(['systemctl','is-active',U],text=True).strip()=='active'
def restart():sp.run(['systemctl','restart',U],check=True,timeout=90)
def health(expected=None):
    for _ in range(25):
        try:
            a=(status('/accounting/bookkeeping/'),status('/accounting/bookkeeping/bank/operations/'),status('/accounting/bookkeeping/fot/'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in a) and (expected is None or expected==a) and active():return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def put(data,st,attrs):
    fd,t=tempfile.mkstemp(prefix='.az-bank-width-',dir=P.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(data);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(t,k,v)
        os.replace(t,P)
        d=os.open(P.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(P.resolve()==P and P.is_file() and P.stat().st_nlink==1 and active(),'UNSAFE_BASE')
    old=P.read_bytes();st=P.stat();attrs={k:os.getxattr(P,k) for k in os.listxattr(P)}
    need(sha(old)==OLD,'EXACT_TEMPLATE_CHANGED '+sha(old))
    source=old.decode('utf-8');need(source.count('</style>')==1,'ANCHOR')
    new=source.replace('</style>',CSS+'</style>',1).encode('utf-8')
    need(sha(new)==NEW,'CANDIDATE_HASH')
    sp.run([str(V),'-B','-c','import sys;from jinja2 import Environment;Environment().parse(sys.stdin.read())'],input=new.decode('utf-8'),text=True,check=True)
    before=health();root=Path('/var/backups/az-baze');need(root.resolve()==root and root.is_dir(),'BACKUP_DIR')
    backup=Path(tempfile.mkdtemp(prefix='bank-width-r1-',dir=root));(backup/P.name).write_bytes(old)
    need(P.read_bytes()==old,'BASE_DRIFT');print('BACKUP='+str(backup),flush=True)
    try:
        put(new,st,attrs);restart();health(before)
        need(P.read_bytes()==new,'POST_HASH')
        print('AZ_BANK_WIDTH_R1=PASS; RUNTIME_FILES=1; FULL_WIDTH_CSS=APPLIED; SERVICE=ACTIVE; ANONYMOUS_DENIED; DATA_FINREZ_SQL_IDENT_RIGHTS=UNCHANGED',flush=True)
    except BaseException:
        put(old,st,attrs);restart();health(before);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-bank-bookkeeping-r1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
