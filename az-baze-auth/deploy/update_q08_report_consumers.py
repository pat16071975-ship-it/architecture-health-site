"""AZ Q08 consumer source-only patch, guarded physical base."""
import ast, hashlib

BASE={'report_storage.py':'1389383b09ba3e6e8a2baf68d3262b0a5b9d47e4','finrez.py':'d7c45ad652c5b09ae7ce51605c6ed9646c6a28ca'}
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def once(s,a,b):
    if s.count(a)!=1:raise ValueError('ANCHOR '+a[:120])
    return s.replace(a,b,1)

HELPER='''def _q08_doctor_paid_by_date(automatic, mappings):
    """Only exact, already validated monthly-to-date money periods.

    This is not a cash allocation. Do not mix it into factMedicine,
    cashTotal, averageCash, laboratory receipts or visit counts.
    """
    result = {}
    for row in _merge_automatic_doctor_paid_periods([], automatic, mappings):
        day = row["to"]
        if row["from"] != day[:7]+"-01":
            continue
        result[day] = {"q08PaidDentists": dict(row["dentists"]),
                       "q08PaidClinicDocs": dict(row["clinicDocs"]),
                       "q08PaidThrough": day}
    return result


'''
PROJECTION='''def dashboard_projection(data):
    # Dashboard's direction revenues use the same exact credited money as
    # Management. Its cash total and averageCash stay independent.
    result = {}
    for day, record in data.items():
        projected = {key: value for key, value in record.items() if key in DASHBOARD_FIELDS}
        if (record.get("q08PaidThrough") == day and
            isinstance(record.get("q08PaidDentists"), dict) and
            isinstance(record.get("q08PaidClinicDocs"), dict) and
            isinstance(projected.get("averageCash"), dict)):
            projected["dentists"] = record["q08PaidDentists"]
            projected["clinicDocs"] = record["q08PaidClinicDocs"]
        result[day] = projected
    return result'''

def replace_function(source,name,replacement):
    tree=ast.parse(source)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise ValueError('FUNCTION '+name)
    n=nodes[0];old=ast.get_source_segment(source,n)
    return once(source,old,replacement)

def storage_patch(s,guard=True):
    if guard and blob(s.encode())!=BASE['report_storage.py']:raise ValueError('STORAGE_BASE_CHANGED')
    s=once(s,'def _derive_downstream_report_rows(view):',HELPER+'def _derive_downstream_report_rows(view, q08_by_date=None):')
    s=once(s,'        record["paidDirection"],record["paidThrough"]=_paid_direction_at(view,day,record)\n','        record["paidDirection"],record["paidThrough"]=_paid_direction_at(view,day,record)\n        for key in ("q08PaidDentists", "q08PaidClinicDocs", "q08PaidThrough"):\n            record.pop(key, None)\n        if q08_by_date and day in q08_by_date:\n            record.update(q08_by_date[day])\n')
    s=once(s,'    result["downstream_rows"]=_derive_downstream_report_rows(result)','    result["downstream_rows"]=_derive_downstream_report_rows(\n        result, _q08_doctor_paid_by_date(automatic_paid_money_periods, mappings))')
    s=replace_function(s,'dashboard_projection',PROJECTION)
    compile(s,'report_storage.py','exec');return s

def finrez_patch(s,guard=True):
    if guard and blob(s.encode())!=BASE['finrez.py']:raise ValueError('FINREZ_BASE_CHANGED')
    s=once(s,'        structure_doctors = record.get("clinicDocs")\n','''        structure_doctors = record.get("clinicDocs")
        # Finrez is explicitly a cash structure. Forecast direction/doctor
        # revenue can use exact Q08, but never a different report date.
        paid_dentists = record.get("q08PaidDentists")
        paid_structure = record.get("q08PaidClinicDocs")
        paid_exact = (record.get("q08PaidThrough") == entry["date"] and
                      isinstance(paid_dentists, dict) and isinstance(paid_structure, dict))
        if forecast and paid_exact:
            dentists, structure_doctors = paid_dentists, paid_structure
''')
    # Carry separate credited values internally in the existing month projection.
    s=once(s,'            "structureDoctors": structure_doctors if isinstance(structure_doctors, dict) else None,\n','''            "structureDoctors": structure_doctors if isinstance(structure_doctors, dict) else None,
            **({"q08PaidDentists": paid_dentists, "q08PaidClinicDocs": paid_structure,
                "q08PaidThrough": entry["date"]} if paid_exact else {}),
''')
    compile(s,'finrez.py','exec');return s

import os,pwd,grp,subprocess as sp,stat,tempfile,time,http.client,sys,json,signal,fcntl
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python'
S='report_storage.py';F='finrez.py'
H={**BASE,'ident_az_reports.py':'936f84116c5f64e3fdef3281fc4ae8e640ed9e3b','report_view_cache.py':'eb4dfa19fa39d91cadea5a91d16599a15d72cb82','attention.py':'f9e50a4142690095671ddc520c96fe58ad72f454','advertising_report.py':'c1d8f5e1ac667aa4b4f5ee016e9807f5c1fccb5c','economics_control.py':'9550f0afe3b5d9aabef2a0acdfe101781b87d300','/var/www/az-baze.ru/reports/period-view.js':'67076317d198c93085bd27b4bbd988123301625e'}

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


CHECK="import ast, json, os, sqlite3, sys\nfrom pathlib import Path\nfrom datetime import date\nfrom decimal import Decimal as D\nimport report_storage as s, ident_az_reports as r, ident_az_v2 as v\nimport finrez as f, attention as a, advertising_report as ad, economics_control as ec\nmode=sys.argv[1]; payload=json.load(sys.stdin)\nK=('q08PaidDentists','q08PaidClinicDocs','q08PaidThrough')\nSN=('dashboard_projection','_derive_downstream_report_rows','_build_management_view')\ndef require(ok,label):\n    if not ok:raise RuntimeError(label)\ndef install(mod,src,names):\n    selected=[n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name in names]\n    require(len(selected)==len(names),'STAGED_FUNCTIONS')\n    exec(compile(ast.Module(body=selected,type_ignores=[]),mod.__file__,'exec'),mod.__dict__)\ndef activate(src,candidate):\n    install(s,src['report_storage.py'],SN+(('_q08_doctor_paid_by_date',) if candidate else ()))\n    install(f,src['finrez.py'],('_management_months',))\ndef clean(record):return {k:x for k,x in record.items() if k not in K}\ndef total(values):return str(sum((D(str(x)) for x in values.values()),D(0)))\ndef verify(before,after,old_dashboard,new_dashboard,old_fin,new_fin,old_forecast,new_forecast,expected):\n    require(before.keys()==after.keys(),'VIEW_KEYS_CHANGED')\n    for key in before:\n        if key not in ('downstream_rows','ident_status'):\n            require(before[key]==after[key],'VIEW_CHANGED '+key)\n    old=before['downstream_rows'];new=after['downstream_rows']\n    require(old.keys()==new.keys(),'REPORT_DATES_CHANGED')\n    require(old_dashboard.keys()==new_dashboard.keys()==old.keys(),'DASHBOARD_DATES_CHANGED')\n    matched=[]\n    for day,record in new.items():\n        require(clean(record)==clean(old[day]),'DOWNSTREAM_CASH_OR_FACT_CHANGED '+day)\n        wanted=dict(old_dashboard[day]);exp=expected.get(day)\n        if exp is None:\n            require(not any(k in record for k in K),'UNCONFIRMED_Q08 '+day)\n        else:\n            require(all(record.get(k)==exp[k] for k in K),'DOWNSTREAM_PROVIDER_MISMATCH '+day)\n            require(isinstance(wanted.get('averageCash'),dict),'CASH_NUMERATOR_ABSENT '+day)\n            wanted.update(dentists=exp[K[0]],clinicDocs=exp[K[1]])\n            matched.append(day)\n        require(new_dashboard[day]==wanted,'DASHBOARD_MISMATCH '+day)\n    require(bool(matched),'NO_EXACT_Q08_REPORT_DATES')\n    require(old_fin.keys()==new_fin.keys() and old_forecast.keys()==new_forecast.keys(),'MONTHS_CHANGED')\n    for old_months,new_months,forecast in ((old_fin,new_fin,False),(old_forecast,new_forecast,True)):\n        for month,row in new_months.items():\n            base=dict(old_months[month]);day=base['date'];exp=expected.get(day)\n            if exp:\n                base.update(exp)\n                if forecast:base.update(dentists=exp[K[0]],structureDoctors=exp[K[1]])\n            require(row==base,('FORECAST' if forecast else 'FINREZ')+'_MISMATCH '+month)\n    for day in matched:\n        row=new[day];exp=expected[day]\n        print('Q08_REPORT',day,'DENT',total(exp[K[0]]),'STRUCTURE',total(exp[K[1]]),'CASH',row.get('cashTotal'),flush=True)\n    latest=max(new_forecast,default=None)\n    if latest:\n        row=new_forecast[latest]; print('FORECAST_ASOF',row['date'],'Q08_EXACT',row.get(K[2])==row['date'],flush=True)\n    return matched\nwith sqlite3.connect(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True) as c:\n    c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')\n    f.db=a.db=ad.db=ec.db=lambda:c\n    live_read=s.read_management_view\n    activate(payload['old'],False)\n    before=s._build_management_view(c)\n    s.read_management_view=lambda conn:before\n    old_dashboard=s.dashboard_projection(s.downstream_report_rows(c));old_fin=f._management_months();old_forecast=f._management_months(forecast=True)\n    if mode=='rollback':\n        s.read_management_view=live_read\n        current=live_read(c)\n        require(current['downstream_rows']==before['downstream_rows'],'ROLLBACK_CACHE_MISMATCH')\n        print('ROLLBACK_REPORT=PASS',flush=True);sys.exit(0)\n    maps,ignored=s._management_doctor_provider_mappings(c)\n    store=v.configured_store();require(store is not None,'RECEIVER_CONFIG')\n    q=store if r.registered_stream(store,v.PAID_PERIOD_DATASET) else v.configured_paid_period_store(store);require(q is not None,'Q08_CONFIG')\n    if mode=='pre':\n        def paths(x):\n            if isinstance(x,dict):\n                for k,y in x.items():yield from paths(k);yield from paths(y)\n            elif isinstance(x,(tuple,list,set,frozenset)):\n                for y in x:yield from paths(y)\n            elif isinstance(x,(str,os.PathLike)) and os.fspath(x).startswith('/'):\n                yield str(Path(x).resolve())\n        required={str(Path(s.__file__).resolve()),str(Path(r.__file__).resolve()),str(q.path.resolve())}\n        require(required<=set(paths(s._view_cache_inputs())),'CACHE_FINGERPRINT_UNCONFIRMED')\n    policy=v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY);money=[]\n    with q.connect(readonly=True) as d:\n        d.execute('PRAGMA query_only=ON');d.execute('BEGIN');r.confirmed_paid_periods(d,q,policy,maps,ignored,money_periods=money)\n    expected={}\n    for x in sorted(money,key=lambda z:(z['from'],z['to'])):\n        day=x['to']\n        if x['from']==day[:7]+'-01':\n            exp={K[0]:s._management_paid_doctor_keys(x,maps),K[1]:x['clinicDocs'],K[2]:day}\n            require(day not in expected or expected[day]==exp,'Q08_AMBIGUOUS_WINDOW')\n            expected[day]=exp\n    require(bool(expected),'NO_CONFIRMED_Q08_MTD')\n    # Check other report readers before/after on the same connection.\n    start=date.fromisoformat(max(expected)).replace(day=1);end=date.fromisoformat(max(expected))\n    def other():\n        att=a.build_summary(c)\n        return {'attention':(att.get('snapshot_date'),att.get('revenue'),att.get('plan')),'advertising_cash':ad._cash_report_days(c,start,end),'economics':ec._automatic_revenue_months()}\n    others_before=other()\n    activate(payload['new'],True)\n    after=s._build_management_view(c);s.read_management_view=lambda conn:after\n    new_dashboard=s.dashboard_projection(s.downstream_report_rows(c));new_fin=f._management_months();new_forecast=f._management_months(forecast=True)\n    matched=verify(before,after,old_dashboard,new_dashboard,old_fin,new_fin,old_forecast,new_forecast,expected)\n    require(others_before==other(),'OTHER_REPORT_CHANGED')\n    if mode=='post':\n        s.read_management_view=live_read\n        # This is the ordinary production cache read, under query-only SQLite.\n        cached=live_read(c)\n        require(cached['downstream_rows']==after['downstream_rows'],'CACHE_PROJECTION_MISMATCH')\n        require(s.dashboard_projection(s.downstream_report_rows(c))==new_dashboard,'CACHE_DASHBOARD_MISMATCH')\n        require(f._management_months()==new_fin and f._management_months(forecast=True)==new_forecast,'CACHE_FINREZ_MISMATCH')\n    print('Q08_CONSUMERS_'+mode.upper()+'=PASS; WINDOWS='+str(len(matched))+'; CASH_AND_OTHER_REPORTS=UNCHANGED; READ_ONLY_DB=PASS',flush=True)\n"

def check(mode,staged,cred):
    env,uid,gid,groups=cred
    sp.run([str(V),'-B','-c',CHECK,mode],input=json.dumps(staged),text=True,cwd=R,env=env,user=uid,group=gid,extra_groups=groups,check=True,timeout=300)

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
    lock=os.open('/run/lock/az-q08-doctor-paid-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    denied=health();old={n:read(n) for n in H}
    for n,h in H.items():req(blob(old[n])==h,'EXACT_BASE_CHANGED '+n)
    new={S:storage_patch(old[S].decode()).encode(),F:finrez_patch(old[F].decode()).encode()}
    req(blob(new[F])=='76b7ef955ea98c10555808f1e88e000c6961c64a','FINREZ_TARGET_HASH')
    for n,b in new.items():compile(b,str(R/n),'exec');print('CANDIDATE',n,blob(b),flush=True)
    payload={'old':{n:old[n].decode() for n in new},'new':{n:b.decode() for n,b in new.items()}}
    check('pre',payload,procenv());req(all(read(n)==b for n,b in old.items()),'LIVE_DRIFT')
    meta={n:((R/n).lstat(),{k:os.getxattr(R/n,k) for k in os.listxattr(R/n)}) for n in new}
    parent=Path('/var/backups/az-baze');req(parent.is_dir() and parent.resolve()==parent,'BACKUP_ROOT');backup=Path(tempfile.mkdtemp(prefix='q08-report-consumers-',dir=parent))
    for n in new:
        t=backup/n;t.write_bytes(old[n]);t.chmod(0o600);req(t.read_bytes()==old[n],'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True);attempted=[]
    def interrupted(signum,frame):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    try:
        svc('stop');req(all(read(n)==b for n,b in old.items()),'LIVE_DRIFT_AFTER_STOP')
        for n,b in new.items():attempted.append(n);replace(n,b,meta[n]);req(read(n)==b,'INSTALL_READBACK '+n)
        svc('start');health(denied);check('post',payload,procenv());req(all(read(n)==new.get(n,b) for n,b in old.items()),'DEPENDENCY_OR_TARGET_DRIFT')
        print('AZ_Q08_REPORT_CONSUMERS=PASS; RUNTIME_FILES=2; SERVICE=ACTIVE; ANONYMOUS_DENIED; DATA_RIGHTS_SQL_IDENT=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for n in reversed(attempted):
            req(read(n) in (old[n],new[n]),'ROLLBACK_DRIFT '+n);req((backup/n).read_bytes()==old[n],'BACKUP_DRIFT '+n);replace(n,old[n],meta[n]);req(read(n)==old[n],'ROLLBACK_READBACK '+n)
        svc('start');health(denied);check('rollback',payload,procenv());print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
