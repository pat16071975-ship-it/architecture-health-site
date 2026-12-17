# AZ BAZE management report: static UI only, authorized 2026-12-17.
import hashlib,os,pwd,grp,subprocess as sp,stat,tempfile,time,http.client,sys,json,signal,fcntl,shutil
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python';SITE=Path('/var/www/az-baze.ru/reports')
S=R/'report_storage.py';M=SITE/'management-lab.js';P=SITE/'period-view.js';I=SITE/'index.html';Z=R/'ident_ztl.py'
# Known live Q08 consumer + exact additive ZTL receiver hook.
OLD_STORAGE='02370196cf443501a66d848e11b685cfc99d2181'
HOOK=b'    import ident_ztl\n    ident_ztl.register(app)\n'
ANCHOR=b'    ident_az_v2.register(app, refresh_lookup=lambda store, now: ident_az_refresh.machine_request(db(), store.reg.source, now))\n'
EXPECTED={P:'67076317d198c93085bd27b4bbd988123301625e',M:'2554f71a393af68d76393450a58ac11545a29140',I:'4fd2d24943b36021c27353b552c6d27bbbe3f517'}
PROTECTED={R/'ident_az_reports.py':'936f84116c5f64e3fdef3281fc4ae8e640ed9e3b',R/'finrez.py':'76b7ef955ea98c10555808f1e88e000c6961c64a',R/'report_view_cache.py':'eb4dfa19fa39d91cadea5a91d16599a15d72cb82'}
ZSHA='10699ec67e9abadb04b96e8336306654839422255ccc984811d12bb9528e4dca'
def req(ok,msg):
    if not ok:raise RuntimeError(msg)
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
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
    pid=int(prop('MainPID'));req(pid>0,'SERVICE_PID');env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x);u=prop('User');pw=pwd.getpwnam(u);gid=grp.getgrnam(prop('Group')).gr_gid if prop('Group') else pw.pw_gid;return env,pw.pw_uid,gid,os.getgrouplist(u,gid)
def replace(p,raw,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azztl-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(raw);f.flush();os.fsync(f.fileno())
        for k,val in attrs.items():os.setxattr(t,k,val)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)


"""Presentation-only transformations for the already installed ZTL R2 view."""
import re

OLD_NAME = "function managementDisplayName(name){return name==='Назыров Уктам Алиевич'?'Назыров Уктамжон Жумавоевич':name}"
NEW_NAME = """function managementDisplayName(name){
  // Presentation only; retain original staff keys and the stable-name alias.
  const full=name==='Назыров Уктам Алиевич'?'Назыров Уктамжон Жумавоевич':name;
  const words=String(full??'').trim().split(/\\s+/).filter(Boolean);
  if(words.length<2)return words.join(' ');
  const initials=words.slice(1).join(' ').match(/\\p{L}+(?:-\\p{L}+)*/gu)||[];
  return [words[0],...initials.slice(0,2).map(w=>Array.from(w)[0].toLocaleUpperCase('ru')+'.')].join(' ');
}"""
AVG_LABEL = '<span class="az-mgmt-avg-title">Средний чек</span><span class="az-mgmt-avg-subtitle">на оплатившего пациента</span>'
# Scoped to comparison tables; leave other report screens, controls and sizes alone.
CSS = """<style id="az-management-compact-r2">
body .period-compare table>tbody>tr>td,
body .date-compare-table table>tbody>tr>td {
  padding:4px 8px!important;height:auto!important;min-height:0!important;line-height:1.25!important;
}
body .period-compare table>thead>tr>th,
body .date-compare-table table>thead>tr>th,
body .date-compare-sticky-head table>thead>tr>th {
  padding:5px 8px!important;line-height:1.2!important;
}
body .period-compare table>tbody>tr.group-row>td,
body .date-compare-table table>tbody>tr.group-row>td {padding:6px 10px!important;}
body .period-compare table>tbody>tr.sub-row>td,
body .date-compare-table table>tbody>tr.sub-row>td {padding:4px 8px!important;}
body .period-compare .period-months,body .date-compare-table .period-months,
body .date-compare-sticky-head .period-months {margin-top:2px!important;line-height:1.15!important;}
.az-mgmt-avg-title {display:block;white-space:nowrap;line-height:1.2;}
.az-mgmt-avg-subtitle {display:block;font-size:.81em!important;font-weight:500;line-height:1.15!important;color:#627269;}
body .period-compare .az-management-staff-row-controls .az-management-staff-action[data-action="up"],
body .period-compare .az-management-staff-row-controls .az-management-staff-action[data-action="down"],
body .date-compare-table .az-management-staff-row-controls .az-management-staff-action[data-action="up"],
body .date-compare-table .az-management-staff-row-controls .az-management-staff-action[data-action="down"] {display:none!important;}
body .period-compare .doctor-comparison-line,body .date-compare-table .doctor-comparison-line,
body .period-compare .az-lab-comparison-line,body .date-compare-table .az-lab-comparison-line {line-height:1.25!important;}
body .period-compare .doctor-comparison-label,body .date-compare-table .doctor-comparison-label,
body .period-compare .az-lab-comparison-label,body .date-compare-table .az-lab-comparison-label {line-height:1.15!important;margin-top:1px!important;}
@media (min-width:721px) {
  body .period-compare .az-management-staff-row-controls,body .date-compare-table .az-management-staff-row-controls {margin-right:5px!important;}
  body .period-compare .az-management-staff-action,body .date-compare-table .az-management-staff-action {min-height:20px!important;height:20px!important;}
}
@media (max-width:720px) {
  body .period-compare table>tbody>tr>td,body .date-compare-table table>tbody>tr>td {padding:4px 5px!important;}
  body .period-compare table>thead>tr>th,body .date-compare-table table>thead>tr>th {padding:5px 5px!important;}
  body .period-compare table>tbody>tr.group-row>td,body .date-compare-table table>tbody>tr.group-row>td {padding:6px 7px!important;}
  body .period-compare .doctor-comparison-row td:first-child,body .date-compare-table .doctor-comparison-row td:first-child {white-space:normal!important;}
}
</style>"""
OLD_PERIOD_DATE = "      if(pd.fallback)return 'Факт '+actualDay(p.paidFrom)+'–'+actualDay(p.paidTo);\n      return model.paidCaption(p);"
NEW_PERIOD_DATE = "      if(pd.fallback)return 'на '+actualDay(p.paidTo);\n      const caption=model.paidCaption(p);\n      return caption.startsWith('по ')?'на '+caption.slice(3):caption;"
OLD_LAB_CAPTION = """    appendCaption(row.cells[0],values.some(pd=>pd.fallback)
      ?'Оплаты — факт за подписанный период / услуги на выбранную дату'
      :'Оплаты / Услуги по загруженным датам');"""
NEW_LAB_CAPTION = "    appendCaption(row.cells[0],'Оплаты / Услуги');"
DATE_LABELS = re.compile(r"'Средний чек (?:медицины|стоматологии|клиники|отдельной структуры|отд\.? структуры) на оплатившего пациента'")

def once(s,old,new,count=1):
    if s.count(old)!=count:raise RuntimeError('ANCHOR_COUNT '+old[:90]+' '+str(s.count(old)))
    return s.replace(old,new)

def patch_index(s):
    s=once(s,OLD_NAME,NEW_NAME)
    s=once(s,"'Средний чек на оплатившего пациента'","'"+AVG_LABEL+"'",4)
    s=once(s,'</head>',CSS+'\n</head>')
    s=once(s,'period-view.js?v=20261217-ztl-r2','period-view.js?v=20261217-management-compact-r2')
    return s

def patch_period(s):
    matches=DATE_LABELS.findall(s)
    if len(matches)!=6:raise RuntimeError('AVERAGE_LABEL_COUNT '+str(len(matches)))
    if any(v!=2 for v in __import__('collections').Counter(matches).values()):raise RuntimeError('AVERAGE_LABEL_SCOPE')
    s=DATE_LABELS.sub(lambda m:"'"+AVG_LABEL+"'",s)
    s=once(s,OLD_PERIOD_DATE,NEW_PERIOD_DATE)
    s=once(s,OLD_LAB_CAPTION,NEW_LAB_CAPTION)
    return s



def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    req(R.resolve()==R and SITE.resolve()==SITE and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    denied=health()
    mobile=SITE/'management-mobile-layout.js'
    old={p:read(p) for p in (P,I,M,S,Z,mobile)}
    req(blob(old[P])=='a3448cb9b38957a8a669c5ca17959e71ee0ae132','PERIOD_BASE_CHANGED '+blob(old[P]))
    req(blob(old[I])=='4b18520193432e10787a2bc85932b3660094e433','INDEX_BASE_CHANGED '+blob(old[I]))
    req(blob(old[M])=='55317b702d44ac21bb65977eb03a16fcb3b4baa0','MODEL_BASE_CHANGED')
    req(blob(old[S])=='e2ac1bb3dc4502d20164a6a8a412ee5f7a22cebc','STORAGE_BASE_CHANGED '+blob(old[S]))
    req(hashlib.sha256(old[Z]).hexdigest()==ZSHA,'IDENT_ZTL_BASE_CHANGED')
    req(hashlib.sha256(old[mobile]).hexdigest()=='3c939223a4c6ccafc55a34495b49ea82000c4c1dc34782a1d0dcf1d73d05ba1b','MOBILE_BASE_CHANGED')
    new={P:patch_period(old[P].decode('utf-8')).encode('utf-8'),I:patch_index(old[I].decode('utf-8')).encode('utf-8')}
    req(all(new[p]!=old[p] for p in new),'EMPTY_PATCH')
    for p,b in new.items():print('CANDIDATE '+p.name+' '+blob(b),flush=True)
    node=shutil.which('node')
    if node:
        sp.run([node,'--check','-'],input=new[P],check=True,timeout=30)
        html=new[I].decode('utf-8')
        for script in re.findall(r'<script(?: [^>]*)?>([\s\S]*?)</script>',html):
            if script.strip():sp.run([node,'--check','-'],input=script,text=True,check=True,timeout=30)
        print('JAVASCRIPT_SYNTAX=PASS',flush=True)
    # User-requested display modifications only. No DB access or writes.
    req(all(read(p)==b for p,b in old.items()),'PRE_DRIFT')
    parent=Path('/var/backups/az-baze');req(parent.is_dir() and parent.resolve()==parent,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='management-compact-r2-',dir=parent))
    meta={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in new}
    for p in new:
        t=backup/p.name;t.write_bytes(old[p]);t.chmod(0o600);req(t.read_bytes()==old[p],'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        # Static report JS first, then cache-busted HTML. No service restart.
        req(all(read(p)==b for p,b in old.items()),'LIVE_DRIFT')
        for p,b in new.items():
            attempted.append(p);replace(p,b,meta[p]);req(read(p)==b,'INSTALL_READBACK '+p.name)
        health(denied)
        req(all(read(p)==new.get(p,b) for p,b in old.items()),'DEPENDENCY_OR_TARGET_DRIFT')
        print('AZ_MANAGEMENT_COMPACT_R2=PASS; RUNTIME_FILES=2; INITIALS_ALL_SIZES; TWO_LINE_AVERAGE; ZTL_DATE_SHORT; COMPACT_ROWS; NO_REORDER_ARROWS; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_SQL_RIGHTS_CALC_UNCHANGED',flush=True)
    except BaseException:
        for p in reversed(attempted):replace(p,old[p],meta[p]);req(read(p)==old[p],'ROLLBACK_READBACK '+p.name)
        health(denied);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':
    os.umask(0o077)
    lock=os.open('/run/lock/az-ztl-report-consumer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    main()
