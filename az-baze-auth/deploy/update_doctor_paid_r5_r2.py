"""Install one guarded doctor analytics backend and refresh only its aggregate snapshot. Owner authorization required."""
import hashlib, os, stat, tempfile, fcntl, shutil, subprocess as sp, http.client, time, signal
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='acf6416449d8af31f162abac7622a48640db5b8b8b1ac2387272903ee81ec465'; Q08='0440bcc2cc3e90b473132892ec121380271d8df40e3699a6f899c495cecbf17d'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
import json, ast, pwd, grp, sys
"""Preserve all resolved R5 provider money under stable IDs; classify separately."""
import ast
R5 = '''def exact_r5_paid(c,store,month,policy,mappings,ignored,now=None,reconciliation=None):
    """Validate the entire monetary inventory before projecting provider IDs.

    An absent classification is not missing monetary evidence. Unclassified
    IDs retain exact amounts under their own identity, never an assumed doctor.
    """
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
        known=r.approved_names(mappings,ignored)
        sums=defaultdict(lambda:dict.fromkeys(MONEY_FIELDS,0)); payers=defaultdict(int)
        pairs=set(); markers=0; classified_rows=[]
        # Same monetary evidence requirements as normalize_r5_doctor_money,
        # applied to EVERY row. Only the identity/direction projection differs.
        for row in rows:
            d=row["data"]
            v2.need(row["operation"]=="upsert" and d["period_from"]==start and
                    d["period_to_exclusive"]==stop and d["group_id"] is None,"R5_DOCTOR_PAID_EVIDENCE")
            status=d.get("source_status"); pid=d["provider_id"]; token=d["patient_key"]
            if status==v2.Q08_MEMBERSHIP_STATUS:
                v2.need(row["external_id"]==v2.Q08_MEMBERSHIP_MARKER and d["level"]=="residual"
                    and pid is None and token is None and d["evidence_complete"] is False
                    and all(d[k] is None for k in v2.Q08_MONEY_FIELDS),"R5_DOCTOR_PAID_MARKER")
                markers+=1; classified_rows.append(row); continue
            v2.need(status==v2.Q08_KNOWN_STATUS and d["evidence_complete"] is True
                and d["level"]=="patient_provider" and isinstance(pid,str)
                and isinstance(token,str) and re.fullmatch(r"p-[0-9a-f]{64}",token)
                and row["external_id"]=="q08:"+pid+":"+token,"R5_DOCTOR_PAID_UNRESOLVED")
            v2.pk(pid)
            v2.need((pid,token) not in pairs,"R5_DOCTOR_PAID_DUPLICATE")
            pairs.add((pid,token))
            vals={k:v2.money(d[k],10) for k in MONEY_FIELDS}
            v2.need(vals["opening"]+vals["billed"]-vals["paid"]==vals["closing"],"R5_DOCTOR_PAID_BALANCE")
            for k,value in vals.items(): sums[pid][k]+=value
            if vals["paid"]>0: payers[pid]+=1
            if len(known.get(links.get(pid),set()))==1: classified_rows.append(row)
        v2.need(markers==1 and pairs,"R5_DOCTOR_PAID_MARKER")
        accepted=(r.normalize_r5_doctor_money(classified_rows,start,stop,links,mappings,ignored)
                  if len(classified_rows)>1 else {"dentists":{},"clinicDocs":{}})
        result={}; matched={"dentists":{},"clinicDocs":{}}
        scopes=defaultdict(lambda:dict.fromkeys(MONEY_FIELDS,0)); counts=defaultdict(int)
        for pid,values in sums.items():
            targets=known.get(links.get(pid),set())
            direction,display=next(iter(targets)) if len(targets)==1 else ("unmapped",None)
            v2.need(direction in ("dent","structure","lab","ignore","unmapped"),"DOCTOR_PAID_DIRECTION")
            counts[direction]+=1
            for key in MONEY_FIELDS: scopes[direction][key]+=values[key]
            if direction=="ignore": continue
            if direction in ("dent","structure"):
                group="dentists" if direction=="dent" else "clinicDocs"
                matched[group][display]=values["paid"]/10**10
            result[pid]={**{k:money(Decimal(value)/Decimal(10**10)) for k,value in values.items()},
                         "source":"IDENT Q08 R5","payers":payers[pid]}
        if any(matched[key]!=accepted[key] for key in matched): return {}
        if reconciliation is not None:
            reconciliation.update(sequence=seq,providerCounts=dict(counts),
                exactTotals={k:v2.fmt(sum(z[k] for z in sums.values()),10) for k in MONEY_FIELDS},
                scopes={direction:{k:v2.fmt(v,10) for k,v in values.items()} for direction,values in scopes.items()})
        return result
    except (ValueError,TypeError,KeyError,ArithmeticError,OverflowError):
        return {}
'''
FOT = '''def payroll_name_matches(first,second):
    """Exact full name, or surname + both initials when one is abbreviated."""
    a,b=norm_name(first),norm_name(second)
    if a==b: return bool(a)
    def parts(value):
        return value.replace("."," ").split()
    x,y=parts(a),parts(b)
    if len(x)!=3 or len(y)!=3 or x[0]!=y[0]: return False
    if not all(re.fullmatch(r"[а-яa-z-]+",part) for part in x+y): return False
    return all(u==v or (len(u)==1 or len(v)==1) and u[0]==v[0] for u,v in zip(x[1:],y[1:]))


def doctor_fot_rows(name,direction,prepared):
    rows,closed,_=prepared
    if not closed or direction not in DIRECTIONS: return []
    matches=[r for r in rows if payroll_direction(r)==direction and payroll_name_matches(r["name"],name)]
    ids={r.get("employee_id") for r in matches}
    if not matches or len(ids)!=1 or not next(iter(ids)): return []
    return matches


def doctor_fot(name,month,source,manual,direction,prepared=None):
    prepared=prepared if prepared is not None else payroll_month(month,source,manual)
    return sum_known(amount(r["amount"]) for r in doctor_fot_rows(name,direction,prepared))
'''
def patch(source):
    def replace_function(name,new):
        nonlocal source
        n=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name==name)
        old=ast.get_source_segment(source,n)
        if source.count(old)!=1: raise ValueError('FUNCTION_ANCHOR '+name)
        source=source.replace(old,new.rstrip(),1)
    def once(old,new):
        nonlocal source
        if source.count(old)!=1:raise ValueError('EXACT_ANCHOR '+old[:100])
        source=source.replace(old,new,1)
    replace_function('exact_r5_paid',R5)
    replace_function('doctor_fot',FOT)
    once("'doctor-q08-r5-v1',r5_invalidated","'doctor-q08-r5-v2',r5_invalidated")
    once('''                if qc is not None:
                    paid.update(exact_r5_paid(qc,q08,month,policy,maps,ignored))''','''                r5_reconciliation={}
                if qc is not None:
                    r5=exact_r5_paid(qc,q08,month,policy,maps,ignored,reconciliation=r5_reconciliation)
                    if r5_reconciliation:
                        # Authoritative complete inventory. Do not mix with archive.
                        paid=r5
                        data['paidR5Reconciliation']=r5_reconciliation
                        for pid in r5:
                            if pid not in snapshot['providers']:
                                targets=r.approved_names(maps,ignored).get(policy['provider_links'].get(pid),set())
                                direction,name=next(iter(targets)) if len(targets)==1 else ('unmapped','Исполнитель IDENT '+pid)
                                if direction=='ignore': raise ValueError('Unexpected ignored provider')
                                p=catalog.get(pid) or {'id':pid,'name':name,'direction':direction,'active':None,'specialty':None}
                                snapshot['providers'][pid]=p''')
    once("value=paid.get(pid) or (archive.get((p['direction'],p['name'])) if p['direction'] in DIRECTIONS and len(identities[(p['direction'],p['name'])])==1 else None)","value=paid.get(pid) or (archive.get((p['direction'],p['name'])) if not r5_reconciliation and p['direction'] in DIRECTIONS and len(identities[(p['direction'],p['name'])])==1 else None)")
    once('''        for pid,p in snapshot['providers'].items():
            paid=m['paid'].get(pid,{})
            fot=doctor_fot(p['name'],month,source,manual,p['direction'],prepared) if len(identities[(p['direction'],norm_name(p['name']))])==1 else None''','''        # Do not assign one employee's salary to two provider IDs, including
        # distinct full names that collide after abbreviation.
        claims=defaultdict(set); fot_rows={}
        for pid,p in snapshot['providers'].items():
            rr=doctor_fot_rows(p['name'],p['direction'],prepared)
            if rr:
                fot_rows[pid]=rr
                claims[(p['direction'],rr[0]['employee_id'])].add(pid)
        for pid,p in snapshot['providers'].items():
            paid=m['paid'].get(pid,{})
            rr=fot_rows.get(pid,[])
            fot=sum_known(amount(row['amount']) for row in rr) if rr and len(claims[(p['direction'],rr[0]['employee_id'])])==1 and len(identities[(p['direction'],norm_name(p['name']))])==1 else None''')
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
    need(set(newf)-set(oldf)=={'payroll_name_matches','doctor_fot_rows'} and set(oldf)<=set(newf),'FUNCTION_SET')
    changed={k for k in oldf if oldf[k]!=newf[k]}
    need(changed=={'build_snapshot','report_data','doctor_fot','exact_r5_paid'},'SCOPE_CHANGED')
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
        import ident_az_v2 as v,ident_az_reports as r,report_storage as s
        from collections import defaultdict
        from decimal import Decimal
        db=Path(os.environ.get('AZBAZE_DB','/var/lib/az-baze/auth.db')).resolve()
        expected={}; recs={}; original=m.exact_r5_paid
        def capture(c,store,month,policy,mappings,ignored,now=None,reconciliation=None):
            data=original(c,store,month,policy,mappings,ignored,now=now,reconciliation=reconciliation)
            if reconciliation: expected[month]=data; recs[month]=dict(reconciliation)
            return data
        m.exact_r5_paid=capture
        baseline=json.loads(os.environ['AZ_DOCTOR_R5_RECEIPT'])
        if set(baseline)!={f'2026-{i:02}' for i in range(1,12)}:
            raise RuntimeError('RECEIPT_MONTHS')
        if any(not isinstance(z,list) or len(z)!=2 or type(z[0]) is not int or z[0]<=0 or
               not isinstance(z[1],str) or not Decimal(z[1]).is_finite() for z in baseline.values()):
            raise RuntimeError('RECEIPT_FORMAT')
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
            c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
            if c.execute('PRAGMA query_only').fetchone()[0]!=1:raise RuntimeError('DB_READ_ONLY')
            snap=m.build_snapshot(c,None)
            maps,ignored=s._management_doctor_provider_mappings(c)
        if not set(baseline)<=set(recs): raise RuntimeError('R5_MONTHS_NOT_COMPLETE')
        store=v.configured_store()
        q=store if r.registered_stream(store,'paid_services_period_v1') else v.configured_paid_period_store(store)
        sid=r.registered_stream(q,'paid_services_period_v1')
        policy=r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY))
        known=r.approved_names(maps,ignored);links=policy['provider_links']
        with q.connect() as qc:
            qc.execute('BEGIN')
            if qc.execute('PRAGMA query_only').fetchone()[0]!=1: raise RuntimeError('Q08_READ_ONLY')
            for month,meta in recs.items():
                a,b=map(str,m.bounds(month))
                head=qc.execute("SELECT snapshot_id,first_seq,row_count FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end=? ORDER BY last_seq DESC LIMIT 1",(sid,a,b)).fetchone()
                if not head or head[1]!=meta['sequence']:raise RuntimeError('SOURCE_MOVED_RETRY')
                if month in baseline and head[1]<baseline[month][0]:raise RuntimeError('STALE_R5_HEAD')
                sums=defaultdict(lambda:dict.fromkeys(m.MONEY_FIELDS,0));counts=defaultdict(int);n=0
                for raw, in qc.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(sid,head[0])):
                    n+=1; item=json.loads(raw)['data']
                    if item['source_status']==v.Q08_KNOWN_STATUS:
                        pid=item['provider_id']
                        for key in m.MONEY_FIELDS:sums[pid][key]+=v.money(item[key],10)
                    elif item['source_status']!=v.Q08_MEMBERSHIP_STATUS:raise RuntimeError('UNRESOLVED_SOURCE')
                if n!=head[2]:raise RuntimeError('SOURCE_COUNT')
                totals={key:v.fmt(sum(z[key] for z in sums.values()),10) for key in m.MONEY_FIELDS}
                if totals!=meta['exactTotals']:raise RuntimeError('SOURCE_TOTAL_MISMATCH')
                if month in baseline and head[1]==baseline[month][0] and Decimal(totals['paid'])!=Decimal(baseline[month][1]):
                    raise RuntimeError('PREVIOUS_RECEIPT_MISMATCH')
                raw_scopes=defaultdict(lambda:dict.fromkeys(m.MONEY_FIELDS,0));projected={}
                for pid,vals in sums.items():
                    targets=known.get(links.get(pid),set())
                    direction=next(iter(targets))[0] if len(targets)==1 else 'unmapped'
                    counts[direction]+=1
                    for key in m.MONEY_FIELDS:raw_scopes[direction][key]+=vals[key]
                    if direction=='ignore':continue
                    p=snap['providers'].get(pid)
                    if not p or p['direction']!=direction:raise RuntimeError('WRONG_PROVIDER_CLASSIFICATION')
                    projected[pid]={key:m.money(Decimal(value)/Decimal(10**10)) for key,value in vals.items()}
                if dict(counts)!=meta['providerCounts'] or {d:{k:v.fmt(x,10) for k,x in vals.items()} for d,vals in raw_scopes.items()}!=meta['scopes']:
                    raise RuntimeError('SCOPE_RECONCILIATION')
                published=snap['months'][month]['paid']
                if set(published)!=set(projected) or published!=expected[month]:raise RuntimeError('R5_NOT_PROJECTED')
                if any(any(published[pid][k]!=value for k,value in vals.items()) or published[pid]['source']!='IDENT Q08 R5' for pid,vals in projected.items()):
                    raise RuntimeError('PROVIDER_AMOUNT_MISMATCH')
        for month,record in snap['months'].items():
            for pid,value in record['paid'].items():
                if value.get('source')=='IDENT Q08 R5' and expected.get(month,{}).get(pid)!=value:raise RuntimeError('UNPROVEN_R5')
        source=m.payroll_sources();manual=m.load_manual();report=m.report_data(source=source,manual=manual,snapshot=snap)
        summary={}
        for month,record in snap['months'].items():
            finance=report['months'][month]['finance']
            relevant=[pid for pid,p in snap['providers'].items() if p['direction'] in ('dent','structure') and (pid in record['paid'] or pid in record['services'] or any(record['visits'].get(pid,{}).values()))]
            summary[month]={'relevant':len(relevant),'paid':sum(finance[pid]['paid'] is not None for pid in relevant),
                'salary':sum(finance[pid]['salary'] is not None for pid in relevant),'prosthetics':sum(finance[pid]['prosthetics'] is not None for pid in relevant),
                'margin':sum(finance[pid]['margin'] is not None for pid in relevant)}
        result={'snapshot':snap,'r5':{month:len(values) for month,values in expected.items()},
                'paid':{month:len(record['paid']) for month,record in snap['months'].items()},'reconciliation':recs,'finance':summary}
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
    detail=str(exc) if isinstance(exc,RuntimeError) and str(exc).replace('_','').isalnum() and len(str(exc))<120 else type(exc).__name__
    print('WORKER_ERROR='+detail,file=sys.stderr)
    sys.exit(1)
'''
def worker(mode,data,env,uid,gid,groups):
    p=sp.run([str(V),'-B','-c',WORKER,mode],cwd=R,env=env,input=data,
             stdout=sp.PIPE,stderr=sp.PIPE,user=uid,group=gid,extra_groups=groups,timeout=900)
    if p.returncode!=0:
        for line in p.stderr.decode('utf-8','replace').splitlines():
            if line.startswith('WORKER_ERROR=') and line[13:].replace('_','').isalnum() and len(line)<150:print(line,flush=True)
        raise RuntimeError('WORKER_'+mode.upper()+'_FAILED_'+str(p.returncode))
    need(0<len(p.stdout)<128*1024*1024,'WORKER_RESULT_SIZE')
    return json.loads(p.stdout)

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x)
    need('AZ_DOCTOR_R5_RECEIPT' in os.environ,'RECEIPT_REQUIRED')
    env['AZ_DOCTOR_R5_RECEIPT']=os.environ['AZ_DOCTOR_R5_RECEIPT']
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
    for month,meta in sorted(pre['reconciliation'].items()):
        print('MONTH='+month+'; Q08_SEQ='+str(meta['sequence'])+'; TOTAL='+meta['exactTotals']['paid']+'; UNCLASSIFIED='+meta['scopes'].get('unmapped',{}).get('paid','0')+'; FINANCE='+json.dumps(pre['finance'][month],separators=(',',':')),flush=True)
    print('R5_RECONCILED_MONTHS='+str(len(pre['reconciliation']))+'; SOURCE_PROJECTION=EXACT',flush=True)
    den=health();refresh_idle()
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='doctor-paid-r5-r2-',dir=root))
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
        print('AZ_DOCTOR_PAID_R5_R2=PASS; RUNTIME_FILES=1; SNAPSHOT=REFRESHED; R5_MONTHS='+str(len(pre['r5']))+'; SERVICE=ACTIVE; ANONYMOUS_DENIED; PAYROLL_CASH_RIGHTS_SQL_IDENT=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        if attempted:put(P,old,metas[P]);need(read(P)==old,'ROLLBACK_CODE')
        if publishing:put(SNAP,oldsnap,metas[SNAP]);need(read(SNAP)==oldsnap,'ROLLBACK_SNAPSHOT')
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
