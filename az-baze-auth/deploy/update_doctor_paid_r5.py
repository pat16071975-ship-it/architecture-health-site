"""Install one guarded doctor analytics backend and refresh only its aggregate snapshot. Owner authorization required."""
import hashlib, os, stat, tempfile, fcntl, shutil, subprocess as sp, http.client, time, signal
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='0e1ac6867f3df8db888075e75ce2bdfcfedd1d9687c6daf174aa7599fd93e583'; Q08='0440bcc2cc3e90b473132892ec121380271d8df40e3699a6f899c495cecbf17d'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
import json, ast, pwd, grp, sys
"""SOURCE-ONLY guarded insertion into physician analytics. No runtime writes."""
import ast
from pathlib import Path
import sys
VERSION = 'doctor-q08-r5-v1'
HELPER = '''def exact_r5_paid(c,store,month,policy,mappings,ignored,now=None):
    """Exact closed-month R5 money, using the existing canonical acceptance gate."""
    import ident_az_reports as r
    import ident_az_v2 as v2
    sid=r.registered_stream(store,'paid_services_period_v1')
    if not sid: return {}
    first,end=bounds(month)
    today=(now or datetime.now(ZONE)).astimezone(store.reg.zone).date()
    if first<date(2026,1,1) or end>today: return {}
    start,stop=first.isoformat(),end.isoformat()
    entry=c.execute("""SELECT snapshot_id,coverage,observed_at,row_count,first_seq FROM snapshots
        WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end=?
        ORDER BY last_seq DESC LIMIT 1""",(sid,start,stop)).fetchone()
    if not entry or entry[1]!='partial_window': return {}
    try:
        snapshot,_,observed,count,seq=entry
        if seq<r.Q08_R5_FIRST_SEQUENCE or v2.ticks(observed)<v2.ticks(r.Q08_R5_OBSERVED_FROM): return {}
        observation=datetime.fromisoformat(observed.replace('Z','+00:00')).astimezone(store.reg.zone).date()
        if observation<end or observation>today: return {}
        if c.execute("SELECT 1 FROM day_heads WHERE stream_id=? AND day>=? AND day<? AND invalidated=1 LIMIT 1",
                    (sid,start,stop)).fetchone(): return {}
        rows=[json.loads(x[0]) for x in c.execute(
            "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? ORDER BY external_id",(sid,snapshot))]
        if len(rows)!=count: return {}
        links=policy["provider_links"]
        accepted=r.normalize_r5_doctor_money(rows,start,stop,links,mappings,ignored)
        known=r.approved_names(mappings,ignored)
        sums=defaultdict(lambda:dict.fromkeys(MONEY_FIELDS,0))
        payers=defaultdict(int)
        for row in rows:
            d=row["data"]
            if d.get("source_status")!=v2.Q08_KNOWN_STATUS: continue
            pid=d["provider_id"]
            direction,display=next(iter(known[r.provider_name(links,known,pid)]))
            if direction not in ("dent","structure"): continue
            for key in MONEY_FIELDS: sums[pid][key]+=v2.money(d[key],10)
            if v2.money(d["paid"],10)>0: payers[pid]+=1
        result={};matched={"dentists":{},"clinicDocs":{}}
        for pid,values in sums.items():
            direction,display=next(iter(known[r.provider_name(links,known,pid)]))
            group="dentists" if direction=="dent" else "clinicDocs"
            matched[group][display]=values["paid"]/10**10
            result[pid]={**{k:money(Decimal(value)/Decimal(10**10)) for k,value in values.items()},
                         "source":"IDENT Q08 R5","payers":payers[pid]}
        if any(matched[key]!=accepted[key] for key in matched): return {}
        return result
    except (ValueError,TypeError,KeyError,ArithmeticError,OverflowError):
        return {}


'''
def patch(source):
    tree=ast.parse(source)
    if any(isinstance(n,ast.FunctionDef) and n.name=='exact_r5_paid' for n in tree.body):
        raise ValueError('ALREADY_PATCHED')
    anchors={
        'def exact_paid(c,store,month):':HELPER+'def exact_paid(c,store,month):',
        "            snapshot['signature']=signature":
            """            # Invalidation can change eligibility even without a new snapshot sequence.
            r5_invalidated=[]
            if qc is not None:
                r5_sid=r.registered_stream(q08,'paid_services_period_v1')
                if r5_sid:
                    r5_invalidated=[tuple(x) for x in qc.execute(
                        "SELECT day,invalidated FROM day_heads WHERE stream_id=? AND day<? AND invalidated=1 ORDER BY day",(r5_sid,cutoff))]
            signature=hashlib.sha256(json.dumps([signature,'doctor-q08-r5-v1',r5_invalidated],separators=(',',':')).encode()).hexdigest()
            snapshot['signature']=signature""",
        '                paid=exact_paid(qc,q08,month) if qc is not None else {}':
            '''                paid=exact_paid(qc,q08,month) if qc is not None else {}
                if qc is not None:
                    paid.update(exact_r5_paid(qc,q08,month,policy,maps,ignored))''',
    }
    # Verify both financial anchors are in the same function and preserve all
    # historic/payroll overlays outside these three explicitly scoped insertions.
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
    owners=[n for n in functions if all(key.strip() in ast.get_source_segment(source,n) for key in tuple(anchors)[1:])]
    if len(owners)!=1: raise ValueError('FINANCIAL_ANCHORS_NOT_IN_ONE_FUNCTION')
    for key,value in anchors.items():
        if source.count(key)!=1: raise ValueError('ANCHOR_NOT_UNIQUE: '+key)
        source=source.replace(key,value,1)
    ast.parse(source)
    return source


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

S=Path('/var/lib/az-baze/doctor-economics-v1')
SNAP=S/'snapshot.json'
REFRESH='az-baze-doctor-economics.service'
def candidate(b):
    need(sha(b)==OLD,'EXACT_DOCTOR_BASE_CHANGED '+sha(b))
    old=b.decode('utf-8');new=patch(old)
    a,z=ast.parse(old),ast.parse(new)
    oldf={n.name:ast.dump(n) for n in a.body if isinstance(n,ast.FunctionDef)}
    newf={n.name:ast.dump(n) for n in z.body if isinstance(n,ast.FunctionDef)}
    need(set(newf)-set(oldf)=={'exact_r5_paid'} and set(oldf)<=set(newf),'FUNCTION_SET')
    changed={k for k in oldf if oldf[k]!=newf[k]}
    need(len(changed)==1 and 'build_snapshot' in changed,'SCOPE_CHANGED')
    need("apply_confirmed_history(data,catalog,history['months'].get(month))" in new and 'history_signature]' in new,'HISTORY_OVERLAY')
    compile(new,str(P),'exec')
    return new.encode()

# No payroll refresh, no main() invocation, no writes during the build.
# The same existing aggregate snapshot writer is used only in publish mode.
WORKER=r'''
import sys,os,sqlite3,json,types,contextlib,hashlib
from pathlib import Path
mode=sys.argv[1]
def main():
    if mode=='build':
        m=types.ModuleType('doctor_economics');m.__file__='/opt/az-baze-auth/doctor_economics.py'
        sys.modules[m.__name__]=m
        source=sys.stdin.read()
        # Explicitly disallow any SQLite connection other than read-only URI.
        connect=sqlite3.connect
        def ro(database,*args,**kw):
            if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
            return connect(database,*args,**kw)
        sqlite3.connect=ro
        exec(compile(source,m.__file__,'exec'),m.__dict__)
        expected={};original=m.exact_r5_paid
        def capture(c,store,month,policy,mappings,ignored,now=None):
            data=original(c,store,month,policy,mappings,ignored,now=now)
            if data:expected[month]=data
            return data
        m.exact_r5_paid=capture
        db=Path(os.environ.get('AZBAZE_DB','/var/lib/az-baze/auth.db')).resolve()
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
            c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
            if c.execute('PRAGMA query_only').fetchone()[0]!=1:raise RuntimeError('DB_READ_ONLY')
            snap=m.build_snapshot(c,None)
        for month,values in expected.items():
            for pid,value in values.items():
                if snap['months'][month]['paid'].get(pid)!=value:raise RuntimeError('R5_NOT_PROJECTED')
        for month,record in snap['months'].items():
            for pid,value in record['paid'].items():
                if value.get('source')=='IDENT Q08 R5' and expected.get(month,{}).get(pid)!=value:raise RuntimeError('UNPROVEN_R5')
        result={'snapshot':snap,'r5':{month:len(values) for month,values in expected.items()},
                'paid':{month:len(record['paid']) for month,record in snap['months'].items()}}
        return result
    if mode=='publish':
        import doctor_economics as m
        if m.STATE!=Path('/var/lib/az-baze/doctor-economics-v1'):raise RuntimeError('STATE_PATH')
        snap=json.load(sys.stdin)
        m.write_json(m.STATE/'snapshot.json',snap)
        checked=m.read_json(m.STATE/'snapshot.json',None)
        if checked!=snap:raise RuntimeError('SNAPSHOT_READBACK')
        return {'published':True,'signature':snap['signature']}
    raise RuntimeError('MODE')
try:
    with contextlib.redirect_stdout(sys.stderr):result=main()
    print(json.dumps(result,ensure_ascii=False,separators=(',',':'),allow_nan=False))
except Exception as exc:
    print('WORKER_ERROR='+type(exc).__name__,file=sys.stderr)
    sys.exit(1)
'''
def worker(mode,data,env,uid,gid,groups):
    p=sp.run([str(V),'-B','-c',WORKER,mode],cwd=R,env=env,input=data,
             stdout=sp.PIPE,stderr=sp.PIPE,user=uid,group=gid,extra_groups=groups,timeout=900)
    need(p.returncode==0,'WORKER_'+mode.upper()+'_FAILED_'+str(p.returncode))
    need(0<len(p.stdout)<128*1024*1024,'WORKER_RESULT_SIZE')
    return json.loads(p.stdout)

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    groups=os.getgrouplist(user,gid);uid=pw.pw_uid
    need(uid!=0,'SERVICE_USER')
    need(S.is_dir() and S.resolve()==S and S.stat().st_uid==uid and stat.S_IMODE(S.stat().st_mode)==0o700,'STATE_OWNER')
    lf=os.open(S/'snapshot.lock',os.O_RDWR|os.O_NOFOLLOW)
    ls=os.fstat(lf);need(stat.S_ISREG(ls.st_mode) and ls.st_uid==uid and stat.S_IMODE(ls.st_mode)==0o600,'SNAPSHOT_LOCK')
    fcntl.flock(lf,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def refresh_idle():
        need(sp.check_output(['systemctl','show',REFRESH,'-p','ActiveState','--value'],text=True).strip()=='inactive','REFRESH_ALREADY_RUNNING')
    refresh_idle()
    old=read(P);new=candidate(old)
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'templates/doctor_economics.html')}
    need(sha(protected[R/'ident_az_reports.py'])==Q08,'Q08_SOURCE_CHANGED')
    oldsnap=read(SNAP);previous=json.loads(oldsnap)
    need(SNAP.stat().st_uid==uid and stat.S_IMODE(SNAP.stat().st_mode)==0o600,'SNAPSHOT_OWNER')
    # Fresh candidate computed under the service identity and readonly DBs.
    pre=worker('build',new,env,uid,gid,groups);snap=pre['snapshot']
    need(snap.get('version')==1 and snap.get('months') and set(snap['months'])>=set(previous['months']),'SNAPSHOT_CONTRACT')
    need(all(k in snap for k in ('signature','providers','createdAt')),'SNAPSHOT_CONTRACT')
    print('DOCTOR_PAID_PRE=PASS; DATABASE=READ_ONLY; R5_MONTHS='+str(len(pre['r5']))+'; PAID_MONTHS='+str(len(pre['paid'])),flush=True)
    for month,count in sorted(pre['paid'].items()):
        print('MONTH='+month+'; PAID_PROVIDERS='+str(count)+'; R5_PROVIDERS='+str(pre['r5'].get(month,0)),flush=True)
    den=health();refresh_idle()
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='doctor-paid-r5-r1-',dir=root))
    for p,b in ((P,old),(SNAP,oldsnap)):
        f=backup/p.name;f.write_bytes(b);f.chmod(0o600);need(f.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metas={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in (P,SNAP)}
    attempted=False;publishing=False
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop');refresh_idle()
        need(read(P)==old and read(SNAP)==oldsnap and all(read(p)==b for p,b in protected.items()),'LIVE_DRIFT')
        attempted=True;put(P,new,metas[P]);need(read(P)==new,'INSTALL_READBACK')
        publishing=True;post=worker('publish',json.dumps(snap,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode(),env,uid,gid,groups)
        need(post=={'published':True,'signature':snap['signature']} and json.loads(read(SNAP))==snap,'SNAPSHOT_POST')
        svc('start');health(den)
        need(read(P)==new and json.loads(read(SNAP))==snap and all(read(p)==b for p,b in protected.items()),'POST_DRIFT')
        print('CANDIDATE_SHA256='+sha(new),flush=True)
        print('AZ_DOCTOR_PAID_R5_R1=PASS; RUNTIME_FILES=1; SNAPSHOT=REFRESHED; R5_MONTHS='+str(len(pre['r5']))+'; SERVICE=ACTIVE; ANONYMOUS_DENIED; PAYROLL_CASH_RIGHTS_SQL_IDENT=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        if attempted:put(P,old,metas[P]);need(read(P)==old,'ROLLBACK_CODE')
        if publishing:put(SNAP,oldsnap,metas[SNAP]);need(read(SNAP)==oldsnap,'ROLLBACK_SNAPSHOT')
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
