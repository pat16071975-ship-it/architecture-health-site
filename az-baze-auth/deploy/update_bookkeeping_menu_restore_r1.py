"""AZ bookkeeping menu: undo the two compact-menu CSS overrides only."""
import fcntl, hashlib, http.client, itertools, json, os, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path

R=Path('/opt/az-baze-auth')
T=R/'templates'
M=T/'bookkeeping_menu.html'
V=R/'venv/bin/python'
SERVICE='az-baze-auth.service'
BASE='fdfd241809ee0d54419efbbe9d3aaf1b2cb79413c1e1a9e63c0b7f2a4463d07a'
EXPECTED='7732eb6e0b82811ee848c7ffc45b632d482069bd10b14ef08af8122f63a6cc12'
BLOCK=(b'.menu{margin-top:24px;gap:8px}.menu .btn{min-height:44px;padding:8px 14px;box-shadow:0 3px 10px rgba(71,58,38,.06)}\n'
       b'@media(max-width:650px){.menu{margin-top:18px;gap:7px}.menu .btn{min-height:44px;padding:8px 10px}}\n')
ROUTES=('/accounting/bookkeeping/','/accounting/bookkeeping/registers/payments/','/accounting/bookkeeping/registers/payroll/',
        '/accounting/bookkeeping/fot/','/accounting/bookkeeping/payment-schedule/','/accounting/bookkeeping/bank/operations/',
        '/accounting/bookkeeping/prosthetics/','/reports/advertising/','/reports/management/')
DENIED=(301,302,303,307,308,401,403)

def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b): return hashlib.sha256(b).hexdigest()
def read(p):
    s=p.lstat()
    need(p.resolve()==p and stat.S_ISREG(s.st_mode) and s.st_nlink==1,'UNSAFE_FILE '+str(p))
    return p.read_bytes()
def candidate(before):
    need(sha(before)==BASE and before.count(BLOCK)==1,'EXACT_MENU_BASE_REQUIRED; NO_CHANGES')
    after=before.replace(BLOCK,b'',1)
    need(sha(after)==EXPECTED,'CANDIDATE_HASH')
    need(before.split(b'</style>',1)[1]==after.split(b'</style>',1)[1],'BODY_CHANGED')
    return after
def contract(before,after):
    from jinja2 import Environment
    env=Environment(autoescape=True)
    a=env.from_string(before.decode('utf-8')); b=env.from_string(after.decode('utf-8'))
    options=[('/accounting/bookkeeping/bank/','Выписка'),('/accounting/bookkeeping/fot/','ЗП'),
        ('/accounting/bookkeeping/prosthetics/','Протетика'),('/accounting/bookkeeping/payment-schedule/','График оплат'),
        ('/accounting/bookkeeping/registers/payments/','Реестр оплат'),('/accounting/bookkeeping/registers/payroll/','Расчёт зарплаты')]
    n=0
    for flags in itertools.product((False,True),repeat=len(options)):
        items=[x for x,flag in zip(options,flags) if flag]
        x=a.render(items=items); y=b.render(items=items)
        need(x.count(BLOCK.decode())==1 and x.replace(BLOCK.decode(),'',1)==y,'RENDER_CONTRACT')
        n+=1
    print('MENU_CONTRACT=PASS; ACL_COMBINATIONS='+str(n)+'; IDENTICAL_LINKS_LABELS_AND_HTML; ONLY_TWO_CSS_OVERRIDES_REMOVED',flush=True)
def prop(n): return subprocess.check_output(['systemctl','show',SERVICE,'-p',n,'--value'],text=True,timeout=10).strip()
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:
        c.request('GET',path,headers={'Host':'az-baze.ru'})
        r=c.getresponse(); return (r.status,r.getheader('Location',''))
    finally: c.close()
def baseline(expected=None):
    for _ in range(25):
        try:
            if prop('ActiveState')=='active' and status('/health')[0]==200:
                values={p:status(p) for p in ROUTES}
                if all(v[0] in DENIED for v in values.values()) and (expected is None or values==expected): return values
        except (OSError,http.client.HTTPException,subprocess.SubprocessError): pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def restart(): subprocess.run(['systemctl','restart',SERVICE],check=True,timeout=90)
def atomic(p,data,meta,attrs):
    fd,tmp=tempfile.mkstemp(prefix='.az-menu-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),meta.st_uid,meta.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(meta.st_mode))
            f.write(data);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items(): os.setxattr(tmp,k,v)
        os.replace(tmp,p)
        d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(d)
        finally: os.close(d)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
def install():
    before=read(M); print('BASE_SHA256 bookkeeping_menu.html='+sha(before),flush=True)
    if sha(before)==EXPECTED:
        baseline(); print('AZ_BOOKKEEPING_MENU_RESTORE_R1=ALREADY_INSTALLED; NO_WRITES; SERVICE_ACTIVE',flush=True);return
    after=candidate(before)
    # Verify both renderings with the installed application interpreter; no imports of application business modules.
    subprocess.run([str(V),'-B',str(Path(__file__).resolve()),'--contract'],input=before,check=True,timeout=20)
    # Safeguard the current R5 and application files, not their data.
    protected=[R/n for n in ('app.py','unified_bookkeeping.py','book_registry.py','book_formula.py','book_repair.py','bank_bookkeeping.py','bank_ledger.py','payment_schedule.py','ident_az_reports.py')]
    protected += [T/n for n in ('base.html','book_registers.html','bookkeeping_schedule.html','bank_operations.html')]
    watched={p:sha(read(p)) for p in protected if p.exists()}
    need(all(p in watched for p in (R/'app.py',R/'unified_bookkeeping.py',R/'book_registry.py',R/'bank_bookkeeping.py',R/'payment_schedule.py',T/'book_registers.html',T/'bookkeeping_schedule.html',T/'bank_operations.html')),'REQUIRED_FILES')
    def unaltered(): return all(sha(read(p))==h for p,h in watched.items())
    den=baseline()
    print('AZ_BOOKKEEPING_MENU_RESTORE_PREFLIGHT=PASS; TEMPLATE_ONLY; ACL_CONTRACT; NO_PRODUCTION_WRITES',flush=True)
    root=Path('/var/backups/az-baze')
    need(root.resolve()==root and root.is_dir(),'BACKUP_DIR')
    backup=Path(tempfile.mkdtemp(prefix='bookkeeping-menu-restore-r1-',dir=root))
    dst=backup/M.name; meta=M.lstat(); attrs={k:os.getxattr(M,k) for k in os.listxattr(M)}
    with dst.open('xb') as f: f.write(before); f.flush(); os.fsync(f.fileno())
    need(read(dst)==before,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    def interrupted(*args): raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    attempted=False
    try:
        need(read(M)==before and unaltered(),'LIVE_DRIFT; NO_CHANGES')
        attempted=True
        atomic(M,after,meta,attrs);need(read(M)==after,'INSTALL_READBACK')
        restart();baseline(den)
        need(read(M)==after and unaltered(),'POST_DRIFT')
    except BaseException:
        if attempted:
            atomic(M,before,meta,attrs);need(read(M)==before,'ROLLBACK_VERIFY')
            restart();baseline(den);print('ROLLBACK=PASS',flush=True)
        raise
    print('RUNTIME_SHA256 bookkeeping_menu.html='+sha(read(M)),flush=True)
    print('AZ_BOOKKEEPING_MENU_RESTORE_R1=PASS; ONE_TEMPLATE; ORIGINAL_TILE_SIZE_AND_SPACING; LINKS_AND_ACL_UNCHANGED; R5_AND_FINANCIAL_FILES_UNCHANGED; SERVICE_ACTIVE',flush=True)
def main():
    if sys.argv[1:]==['--contract']:
        before=sys.stdin.buffer.read();contract(before,candidate(before));return
    need(not sys.argv[1:],'UNEXPECTED_ARGS')
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077)
    need(R.resolve()==R and T.resolve()==T and V.is_file() and prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','APP_ROOT_OR_SERVICE')
    with os.fdopen(os.open('/run/lock/az-payment-schedule-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'rb') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB);install()
if __name__=='__main__':main()
