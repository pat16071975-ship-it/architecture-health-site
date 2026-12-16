from pathlib import Path
import hashlib

BASE='e0dbb5a56ec5200a5825d28b727e39a7057549d0'

def blob(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()

def once(s,a,b):
    if s.count(a)!=1: raise ValueError('ANCHOR_NOT_UNIQUE '+a[:120])
    return s.replace(a,b,1)

NORMALIZER='''def normalize_confirmed_doctor_money(rows, start, end_exclusive, links, mappings, ignored):
    """Use only the complete provider level; total and patient levels are controls.

    This is not a new allocation formula. Exact scaled integers are reconciled
    before converting to the existing report numeric representation. Unknown
    provider links and any unexplained paid remainder make the window unusable
    for automatic doctor amounts, without changing its payer evidence.
    """
    first, end = v2.day(start), v2.day(end_exclusive)
    v2.need(end > first, "DOCTOR_PAID_WINDOW")
    known = approved_names(mappings, ignored)
    provider_paid, patient_paid = {}, defaultdict(int)
    detail_providers, identities = set(), set()
    total_paid = None
    for row in rows:
        d = row["data"]
        v2.need(row["operation"] == "upsert" and d["evidence_complete"] is True
                and d["period_from"] == start and d["period_to_exclusive"] == end_exclusive,
                "DOCTOR_PAID_EVIDENCE")
        level, provider = d["level"], d["provider_id"]
        token, group = d["patient_key"], d["group_id"]
        identity = (level, provider, token, group)
        v2.need(identity not in identities, "DOCTOR_PAID_DUPLICATE")
        identities.add(identity)
        opening, billed, paid, closing = (v2.money(d[k], 10) for k in v2.Q08_MONEY_FIELDS)
        v2.need(opening + billed - paid == closing, "DOCTOR_PAID_BALANCE")
        if level == "total":
            v2.need(total_paid is None and provider is None and token is None and group is None,
                    "DOCTOR_PAID_TOTAL")
            total_paid = paid
        elif level == "provider":
            v2.need(provider is not None and token is None and group is None,
                    "DOCTOR_PAID_PROVIDER")
            v2.pk(provider)
            v2.need(provider not in provider_paid, "DOCTOR_PAID_DUPLICATE_PROVIDER")
            provider_paid[provider] = paid
        elif level == "patient_provider":
            v2.need(provider is not None and isinstance(token, str)
                    and re.fullmatch(r"p-[0-9a-f]{64}", token) and group is None,
                    "DOCTOR_PAID_PATIENT_PROVIDER")
            v2.pk(provider)
            detail_providers.add(provider)
            patient_paid[provider] += paid
        elif level == "group_provider":
            v2.need(provider is not None and token is None and group is not None,
                    "DOCTOR_PAID_GROUP_PROVIDER")
            v2.pk(provider); v2.pk(group, "sf:")
            detail_providers.add(provider)
        elif level == "residual":
            # No implicit allocation or addition of a different level.
            v2.need(paid == 0, "DOCTOR_PAID_UNEXPLAINED_RESIDUAL")
        else:
            raise v2.Rejected("DOCTOR_PAID_LEVEL")
    v2.need(total_paid is not None and provider_paid and patient_paid
            and detail_providers <= provider_paid.keys()
            and sum(provider_paid.values()) == total_paid,
            "DOCTOR_PAID_CONTROL")
    v2.need(all(patient_paid.get(p, 0) == value for p, value in provider_paid.items()),
            "DOCTOR_PAID_PROVIDER_DETAIL_CONTROL")
    result = {"dentists": {}, "clinicDocs": {}}
    displays = set()
    for provider, value in provider_paid.items():
        name = provider_name(links, known, provider)
        direction, display = next(iter(known[name]))
        v2.need((direction, display) not in displays, "DOCTOR_PAID_AMBIGUOUS_DISPLAY")
        displays.add((direction, display))
        # Lab and explicitly ignored providers participate in the total check,
        # but are not reclassified as doctors or treated as group/ZTL revenue.
        if direction == "dent":
            result["dentists"][display] = value / 10**10
        elif direction == "structure":
            result["clinicDocs"][display] = value / 10**10
        else:
            v2.need(direction in ("lab", "ignore"), "DOCTOR_PAID_DIRECTION")
    return {"from": start, "to": (end-timedelta(days=1)).isoformat(), **result}


'''

# REFRESH R1 operator receipt: existing Q08 queue was acknowledged through
# 1525, and the R5 sender was running at 04:49:18Z. This is a sender-version
# evidence boundary, NOT a report-date limit. Historical windows refreshed
# by R5 after this boundary remain eligible.
SCOPED=r'''Q08_R5_FIRST_SEQUENCE=1526
Q08_R5_OBSERVED_FROM="2026-12-16T04:49:18.2506965Z"


def normalize_r5_doctor_money(rows, start, end_exclusive, links, mappings, ignored):
    """Project a fully resolved R5 inventory of disjoint patient/provider pairs.

    V4 alone is not a monetary completeness marker. The sender enumerates
    possible unresolved pairs explicitly; reject ANY unresolved monetary row.
    No aggregate or group rows are added, and do not claim a full-window ACK.
    This is only the exact monetary projection for the existing doctor report.
    """
    first,end=v2.day(start),v2.day(end_exclusive)
    last=end-timedelta(days=1)
    v2.need(first.day==1 and end>first and last.replace(day=1)==first,"DOCTOR_PAID_WINDOW")
    known=approved_names(mappings,ignored)
    sums=defaultdict(int); pairs=set(); markers=0; displays=set()
    for row in rows:
        d=row["data"]
        v2.need(row["operation"]=="upsert" and d["period_from"]==start and
                d["period_to_exclusive"]==end_exclusive and d["group_id"] is None,
                "R5_DOCTOR_PAID_EVIDENCE")
        status=d.get("source_status"); provider=d["provider_id"]; token=d["patient_key"]
        if status==v2.Q08_MEMBERSHIP_STATUS:
            v2.need(row["external_id"]==v2.Q08_MEMBERSHIP_MARKER and d["level"]=="residual"
                    and provider is None and token is None and d["evidence_complete"] is False
                    and all(d[k] is None for k in v2.Q08_MONEY_FIELDS),"R5_DOCTOR_PAID_MARKER")
            markers+=1; continue
        v2.need(status==v2.Q08_KNOWN_STATUS and d["evidence_complete"] is True
                and d["level"]=="patient_provider" and isinstance(provider,str)
                and isinstance(token,str) and re.fullmatch(r"p-[0-9a-f]{64}",token)
                and row["external_id"]=="q08:"+provider+":"+token,
                "R5_DOCTOR_PAID_UNRESOLVED")
        v2.pk(provider)
        v2.need((provider,token) not in pairs,"R5_DOCTOR_PAID_DUPLICATE")
        pairs.add((provider,token))
        opening,billed,paid,closing=(v2.money(d[k],10) for k in v2.Q08_MONEY_FIELDS)
        v2.need(opening+billed-paid==closing,"R5_DOCTOR_PAID_BALANCE")
        sums[provider]+=paid
    v2.need(markers==1 and pairs,"R5_DOCTOR_PAID_MARKER")
    result={"dentists":{},"clinicDocs":{}}
    for provider,value in sums.items():
        name=provider_name(links,known,provider)
        direction,display=next(iter(known[name]))
        v2.need((direction,display) not in displays,"DOCTOR_PAID_AMBIGUOUS_DISPLAY")
        displays.add((direction,display))
        if direction=="dent":result["dentists"][display]=value/10**10
        elif direction=="structure":result["clinicDocs"][display]=value/10**10
        else:v2.need(direction in ("lab","ignore"),"DOCTOR_PAID_DIRECTION")
    # Marker-only packets do not establish money. The producer may omit
    # all-zero pairs; existing nonempty resolved inventories can carry zero.
    return {"from":start,"to":last.isoformat(),**result}


'''


def patch(source):
    if blob(source.encode())!=BASE: raise ValueError('PROJECTION_BASE_CHANGED')
    s=once(source,'def confirmed_paid_periods(c, store, policy, mappings, ignored, now=None):',NORMALIZER+SCOPED+'def confirmed_paid_periods(c, store, policy, mappings, ignored, now=None, money_periods=None):')
    s=once(s,'            if coverage==v2.FULL and last < policy["activate_from"]:\n                continue','            if coverage==v2.FULL and last < policy["activate_from"] and money_periods is None:\n                continue')
    s=once(s,'            if coverage==v2.FULL:\n                periods.append(normalize_paid_period_membership(','''            if coverage==v2.FULL:
                if money_periods is not None:
                    try:
                        money_periods.append(normalize_confirmed_doctor_money(
                            rows, first, end, policy["provider_links"], mappings, ignored))
                    except (ValueError, TypeError, KeyError, ArithmeticError, OverflowError):
                        # Keep valid membership independent of unavailable money.
                        pass
                if last < policy["activate_from"]:
                    continue
                periods.append(normalize_paid_period_membership(''')
    s=once(s,'SELECT snapshot_id,start,end,coverage,applied_at,row_count,observed_at FROM snapshots ',
           'SELECT snapshot_id,start,end,coverage,applied_at,row_count,observed_at,first_seq FROM snapshots ')
    s=once(s,'for snapshot, first, end, coverage, applied, count, observed in windows:',
           'for snapshot, first, end, coverage, applied, count, observed, first_seq in windows:')
    s=once(s,'            elif any(r["data"].get("source_status") in v2.Q08_INVENTORY_MARKERS for r in rows):\n                periods.append(normalize_scoped_paid_membership(','''            elif any(r["data"].get("source_status") in v2.Q08_INVENTORY_MARKERS for r in rows):
                if (money_periods is not None and first_seq >= Q08_R5_FIRST_SEQUENCE
                        and v2.ticks(observed) >= v2.ticks(Q08_R5_OBSERVED_FROM)):
                    try:
                        money_periods.append(normalize_r5_doctor_money(
                            rows,first,end,policy["provider_links"],mappings,ignored))
                    except (ValueError,TypeError,KeyError,ArithmeticError,OverflowError):
                        pass
                periods.append(normalize_scoped_paid_membership(''')
    s=once(s,'def project(conn, doctor_days, lab_days, mappings, ignored, records=None, paid_periods=None, daily_facts=None):','def project(conn, doctor_days, lab_days, mappings, ignored, records=None, paid_periods=None, daily_facts=None, paid_money_periods=None):')
    for c in ('c,store','qc,q08'):
        old='paid_periods.extend(confirmed_paid_periods('+c+',policy,mappings,ignored))'
        new='paid_periods.extend(confirmed_paid_periods('+c+',policy,mappings,ignored,money_periods=paid_money_periods))'
        s=once(s,old,new)
    compile(s,'ident_az_reports.py','exec')
    return s


projection_patch=patch
"""Source-only guarded transformation; deliberately not an installer."""
from pathlib import Path
import ast
LIVE_BASE='60b47e6637bed7070447d8b1c21f119d1e3da29e'
R2_FIXTURE='236d9b3fa2c231039492137246f6913cf5f163fe'

MERGE='''def _merge_automatic_doctor_paid_periods(archived, automatic, mappings):
    """Use a complete IDENT interval instead of (never in addition to) its archive.

    Other exact archived intervals remain available. No persisted financial
    records, cash, services, average check or laboratory group totals change.
    The existing range-cover calculator chooses nonoverlapping exact parts.
    """
    if not automatic:
        return archived
    result = {(row["from"], row["to"]): row for row in archived}
    for row in automatic:
        result[(row["from"], row["to"])] = {
            "from": row["from"], "to": row["to"],
            "dentists": _management_paid_doctor_keys(row, mappings),
            "clinicDocs": dict(row["clinicDocs"]),
        }
    return [result[key] for key in sorted(result)]


'''

def unique(items, msg):
    items=list(items)
    if len(items)!=1: raise ValueError(msg+' '+str(len(items)))
    return items[0]

def patch(source,fixture=False):
    want=R2_FIXTURE if fixture else LIVE_BASE
    if blob(source.encode())!=want: raise ValueError('STORAGE_BASE_CHANGED')
    # The physical R3 builder is guarded by its operator-confirmed blob.
    # R2 has the same underlying view but no common on-disk paid cache; it
    # is only a local fixture, and may never be used as a live install base.
    s=once(source,'def _read_report_file(name):', MERGE+'def _read_report_file(name):')
    s=once(s,'    automatic_paid_periods = []\n','    automatic_paid_periods = []\n    automatic_paid_money_periods = []\n')
    s=once(s,'paid_periods=automatic_paid_periods, daily_facts=daily_facts','paid_periods=automatic_paid_periods, daily_facts=daily_facts,\n        paid_money_periods=automatic_paid_money_periods')
    mod=ast.parse(s)
    # Identify the single builder containing the existing Q08 list and project call.
    def contains_builder(n):
        return isinstance(n,ast.FunctionDef) and any(isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='automatic_paid_money_periods' for t in x.targets) for x in ast.walk(n))
    build=unique((n for n in mod.body if contains_builder(n)),'VIEW_BUILDER')
    lines=s.splitlines(keepends=True)
    def pos(line,col):
        # AST columns count UTF-8 bytes, not Unicode code points.
        prefix=lines[line-1].encode()[:col].decode()
        return sum(map(len,lines[:line-1]))+len(prefix)
    def replace(node,value):
        start=pos(node.lineno,node.col_offset);end=pos(node.end_lineno,node.end_col_offset)
        return s[:start]+value+s[end:]
    if fixture:
        # The historical source fixture did not cache the manual amounts.
        d=unique((n for n in ast.walk(build) if isinstance(n,ast.Dict) and any(isinstance(k,ast.Constant) and k.value=='daily_facts' for k in n.keys)),'FIXTURE_RETURN_DICT')
        i=pos(d.end_lineno,d.end_col_offset)-1
        if s[i]!='}': raise ValueError('FIXTURE_DICT')
        s=s[:i]+', "doctor_paid_periods": _merge_automatic_doctor_paid_periods(_management_doctor_paid_periods(conn), automatic_paid_money_periods, mappings)'+s[i:]
        s=once(s,'doctorPaidPeriods=_management_doctor_paid_periods(db()),','doctorPaidPeriods=view["doctor_paid_periods"],')
    else:
        call=unique((n for n in ast.walk(build) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='_management_doctor_paid_periods' and len(n.args)==1 and isinstance(n.args[0],ast.Name) and n.args[0].id=='conn' and not n.keywords),'LIVE_ARCHIVE_VIEW_CALL')
        s=replace(call,'_merge_automatic_doctor_paid_periods(_management_doctor_paid_periods(conn), automatic_paid_money_periods, mappings)')
        # Existing cached field and outward API routing must still exist.
        if s.count('doctorPaidPeriods=view["doctor_paid_periods"]')!=1: raise ValueError('LIVE_API_CONTRACT')
    compile(s,'report_storage.py','exec')
    return s


storage_patch=patch
# Appended to the exact, tested projection and storage transformations.
import os,pwd,grp,subprocess as sp,stat,tempfile,time,http.client,sys,json,signal,fcntl
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python'
P='ident_az_reports.py';S='report_storage.py';H={P:'e0dbb5a56ec5200a5825d28b727e39a7057549d0',S:'60b47e6637bed7070447d8b1c21f119d1e3da29e','ident_az_v2.py':'6fe44d79724c121e7a3e2b3cec636c57f429579f','report_view_cache.py':'eb4dfa19fa39d91cadea5a91d16599a15d72cb82','/var/www/az-baze.ru/reports/period-view.js':'67076317d198c93085bd27b4bbd988123301625e'}

def req(ok,msg):
    if not ok: raise RuntimeError(msg)

def read(n):
    p=R/n;t=p.lstat();req(p.resolve()==p and stat.S_ISREG(t.st_mode) and t.st_nlink==1,'UNSAFE_FILE '+n);return p.read_bytes()

def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(denied=None):
    for _ in range(25):
        try:
            a=status('/reports/management/');h=status('/health')
            if h==200 and a in (301,302,303,307,308,401,403) and (denied is None or a==denied):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')

def procenv():
    pid=int(prop('MainPID'));req(pid>0,'SERVICE_PID');env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x);u=prop('User');pw=pwd.getpwnam(u);gid=grp.getgrnam(prop('Group')).gr_gid if prop('Group') else pw.pw_gid;req(pw.pw_uid!=0,'SERVICE_USER_ROOT');return env,pw.pw_uid,gid,os.getgrouplist(u,gid)

CHECK=r'''import ast,json,os,sqlite3,sys,inspect
from pathlib import Path
from decimal import Decimal as D
import report_storage as s,ident_az_reports as r,ident_az_v2 as v
mode=sys.argv[1]; staged=json.load(sys.stdin)
def require(x,msg):
 if not x:raise RuntimeError(msg)
with sqlite3.connect(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True) as db:
 db.row_factory=sqlite3.Row;db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
 maps,ignored=s._management_doctor_provider_mappings(db)
 archive=s._management_doctor_paid_periods(db)
 base=v.configured_store();require(base is not None,'RECEIVER_CONFIG')
 q=base if r.registered_stream(base,v.PAID_PERIOD_DATASET) else v.configured_paid_period_store(base);require(q is not None,'Q08_CONFIG')
 # Existing persistent cache must depend on BOTH source code and Q08 input.
 # No cache files, database or configuration are edited by preflight.
 if mode=='pre':
  inp=s._view_cache_inputs()
  def parts(x):
   if isinstance(x,dict):
    for k,y in x.items():yield from parts(k);yield from parts(y)
   elif isinstance(x,(tuple,list,set,frozenset)):
    for y in x:yield from parts(y)
   elif isinstance(x,(str,os.PathLike)):yield os.fspath(x)
  paths=set(parts(inp));pfiles={str(Path(x).resolve()) for x in paths if x.startswith('/')}
  if not {str(Path(s.__file__).resolve()),str(Path(r.__file__).resolve()),str(q.path.resolve())}<=pfiles:
   print('CACHE_INPUTS_REQUIRE_EXACT_CHECK',flush=True);print(inspect.getsource(s._view_cache_inputs),flush=True);raise RuntimeError('CACHE_FINGERPRINT_UNCONFIRMED')
  old=s._build_management_view(db)
  exec(compile(staged['ident_az_reports.py'],r.__file__,'exec'),r.__dict__)
  tree=ast.parse(staged['report_storage.py']);wanted=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_build_management_view','_merge_automatic_doctor_paid_periods')];require(len(wanted)==2,'STAGED_BUILDER');exec(compile(ast.Module(body=wanted,type_ignores=[]),s.__file__,'exec'),s.__dict__)
 if mode=='rollback':
  view=s.read_management_view(db);require(view['doctor_paid_periods']==archive,'ROLLBACK_CACHE_STALE');print('ROLLBACK_REPORT=PASS',flush=True);sys.exit(0)
 policy=v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY);money=[]
 with q.connect(readonly=True) as c:
  c.execute('BEGIN');r.confirmed_paid_periods(c,q,policy,maps,ignored,money_periods=money)
 require(bool(money),'NO_CONFIRMED_Q08_MONEY')
 expected=s._merge_automatic_doctor_paid_periods(archive,money,maps)
 view=s._build_management_view(db) if mode=='pre' else s.read_management_view(db)
 require(view['doctor_paid_periods']==expected,'Q08_REPORT_OR_CACHE_NOT_APPLIED')
 if mode=='pre':
  for k in ('data','plans','payer_by_date','paid_cash','lab_paid','lab_days','doctor_days','daily_facts','doctor_paid_snapshots','staff_layout'):
   require(old[k]==view[k],'UNRELATED_REPORT_VALUE_CHANGED '+k)
  require(old['doctor_paid_periods']!=view['doctor_paid_periods'],'NO_REPORT_CHANGE')
 for x in sorted(money,key=lambda z:(z['from'],z['to'])):
  print('Q08_WINDOW',x['from'],x['to'],'DENT',sum(D(str(z)) for z in x['dentists'].values()),'CLINIC',sum(D(str(z)) for z in x['clinicDocs'].values()),'PROVIDERS',len(x['dentists'])+len(x['clinicDocs']),flush=True)
 print('Q08_'+mode.upper()+'=PASS; WINDOWS='+str(len(money))+'; REPORT_SOURCE=AUTOMATIC; READ_ONLY_DB=PASS',flush=True)
'''

def check(mode,staged,cred):
    env,uid,gid,groups=cred
    sp.run([str(V),'-B','-c',CHECK,mode],input=json.dumps(staged),text=True,cwd=R,env=env,user=uid,group=gid,extra_groups=groups,check=True,timeout=240)

def replace(n,raw,meta):
    p=R/n;st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azq08-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(raw);f.flush();os.fsync(f.fileno())
        for k,val in attrs.items():os.setxattr(t,k,val)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)

def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST');req(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT');req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    # Serialize this installer without altering the service or its configuration.
    lock=os.open('/run/lock/az-q08-doctor-paid-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    denied=health();old={n:read(n) for n in H};req(all(blob(old[n])==h for n,h in H.items()),'EXACT_BASE_CHANGED');cred=procenv()
    new={P:projection_patch(old[P].decode()).encode(),S:storage_patch(old[S].decode()).encode()};req(blob(new[P])=='936f84116c5f64e3fdef3281fc4ae8e640ed9e3b','PROJECTION_TARGET_HASH')
    for n,b in new.items():compile(b,str(R/n),'exec');print('CANDIDATE',n,blob(b),flush=True)
    check('pre',{n:b.decode() for n,b in new.items()},cred);req(all(read(n)==b for n,b in old.items()),'LIVE_DRIFT')
    meta={n:((R/n).lstat(),{k:os.getxattr(R/n,k) for k in os.listxattr(R/n)}) for n in new}
    parent=Path('/var/backups/az-baze');req(parent.is_dir() and parent.resolve()==parent,'BACKUP_ROOT');backup=Path(tempfile.mkdtemp(prefix='q08-doctor-paid-r2-',dir=parent));
    for n in new:
        t=backup/n;t.write_bytes(old[n]);t.chmod(0o600);req(t.read_bytes()==old[n],'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True);attempted=[]
    def interrupted(signum,frame):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    try:
        svc('stop');req(all(read(n)==b for n,b in old.items()),'LIVE_DRIFT_AFTER_STOP')
        for n,b in new.items():attempted.append(n);replace(n,b,meta[n]);req(read(n)==b,'INSTALL_READBACK '+n)
        svc('start');health(denied);check('post',{},procenv());req(all(read(n)==new.get(n,b) for n,b in old.items()),'DEPENDENCY_OR_TARGET_DRIFT')
        print('AZ_Q08_DOCTOR_PAID_R2=PASS; RUNTIME_FILES=2; SERVICE=ACTIVE; ANONYMOUS_DENIED; DATA_RIGHTS_SQL_IDENT=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for n in reversed(attempted):
            req(read(n) in (old[n],new[n]),'ROLLBACK_DRIFT '+n);req((backup/n).read_bytes()==old[n],'BACKUP_DRIFT '+n);replace(n,old[n],meta[n]);req(read(n)==old[n],'ROLLBACK_READBACK '+n)
        svc('start');health(denied);check('rollback',{},procenv());print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
