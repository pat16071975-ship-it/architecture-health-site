#!/usr/bin/env python3
"""Combine disjoint Q08 R5 patient money and known Q07 corporate recognition. Report only."""
import ast,copy,fcntl,grp,hashlib,http.client,json,os,pwd,re,shutil,stat,subprocess as sp,sys,tempfile,time
from pathlib import Path
R=Path('/opt/az-baze-auth'); SITE=Path('/var/www/az-baze.ru/reports'); U='az-baze-auth.service'; V=R/'venv/bin/python'
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:100])
    return s.replace(a,b,1)
def alter(s,name,f):
    node=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name]
    need(len(node)==1,'FUNCTION '+name); n=node[0]; lines=s.splitlines(True)
    return ''.join(lines[:n.lineno-1])+f(''.join(lines[n.lineno-1:n.end_lineno]))+''.join(lines[n.end_lineno:])

def patch_backend(s):
    def collect(t):
        t=once(t,'def collect_month(c,store,catalog,month):','def collect_month(c,store,catalog,month,period_end=None):')
        t=once(t,'    start,stop=bounds(month)','    start,stop=bounds(month)\n    if period_end is not None:\n        if not start<=period_end<=stop: raise ValueError("CURRENT_ACTIVITY_END")\n        stop=period_end')
        t=once(t,'service_complete=len(service_days)==expected','service_complete=bool(expected) and len(service_days)==expected')
        t=once(t,'visit_complete=len(visit_days)==expected','visit_complete=bool(expected) and len(visit_days)==expected')
        # Management considers completed consultation visits repeat. Apply its rule to the new open-month view only.
        t=once(t,"            elif k!='consulted': visit_unknown.add(pid)","            elif k=='consulted' and period_end is not None: visit_counts[pid]['repeat']+=1\n            elif k!='consulted': visit_unknown.add(pid)")
        t=once(t,'    visits={pid:visit_counts[pid] for pid in catalog if visit_complete and not unmapped_visit and pid not in visit_unknown}', '''    visits={pid:visit_counts[pid] for pid in catalog if visit_complete and not unmapped_visit and pid not in visit_unknown}
    if period_end is not None and not visit_complete:
        visits={pid:v for pid,v in visit_counts.items() if pid not in visit_unknown and any(v.values())}
    missing={}
    if period_end is not None:
        days=[(start+timedelta(days=n)).isoformat() for n in range(expected)]
        missing={'openMonth':True,'activityThrough':(stop-timedelta(days=1)).isoformat() if expected else None,
            'servicesThrough':max(service_days,default=None),'visitsThrough':max(visit_days,default=None),
            'serviceMissingDays':[day for day in days if day not in service_days],
            'visitMissingDays':[day for day in days if day not in visit_days]}''')
        t=once(t,"'services':dict(by_doctor),'visits':visits}","'services':dict(by_doctor),'visits':visits,**missing}")
        return t
    def r5(t):
        t=once(t,'now=None,reconciliation=None):','now=None,reconciliation=None,period_end=None):')
        t=once(t,'    today=(now or datetime.now(ZONE)).astimezone(store.reg.zone).date()\n    if first<date(2026,1,1) or end>today: return {}', '''    today=(now or datetime.now(ZONE)).astimezone(store.reg.zone).date()
    if period_end is not None:
        if first.strftime('%Y-%m')!=today.strftime('%Y-%m') or not first<period_end<=min(end,today+timedelta(days=1)): return {}
        end=period_end
    if first<date(2026,1,1) or (period_end is None and end>today): return {}''')
        t=once(t,'        if observation<end or observation>today: return {}','        if observation>today or (observation<end and not (period_end is not None and end==today+timedelta(days=1) and observation==today)): return {}')
        return t
    def build(t):
        t=once(t,"start='2026-01'; stop=(date.fromisoformat(current_month()+'-01')-timedelta(days=1)).strftime('%Y-%m')", "start='2026-01'; clock=datetime.now(ZONE); today=clock.date(); stop=clock.strftime('%Y-%m')")
        t=once(t,"cutoff=current_month()+'-01'", "cutoff=(today+timedelta(days=1)).isoformat()")
        t=once(t,"'doctor-q08-r5-company-transfer-r2'","'doctor-q08-r5-company-transfer-mtd-r1'")
        t=once(t,'                data=collect_month(c,store,catalog,month)\n                if history:', '                current=month==stop\n                data=collect_month(c,store,catalog,month,today if current else None)\n                if history and not current:')
        t=once(t,'                paid=exact_paid(qc,q08,month) if qc is not None else {}','                paid=exact_paid(qc,q08,month) if qc is not None and not current else {}')
        t=once(t,'                    r5=exact_r5_paid(qc,q08,month,policy,maps,ignored,reconciliation=r5_reconciliation)','''                    if current:
                        r5,paid_end=latest_current_r5(qc,q08,month,policy,maps,ignored,clock,r5_reconciliation)
                        data['paidThrough']=(paid_end-timedelta(days=1)).isoformat() if paid_end else None
                    else:
                        r5=exact_r5_paid(qc,q08,month,policy,maps,ignored,reconciliation=r5_reconciliation)''')
        t=once(t,'                archive=archived_paid(conn,month,sources,(maps,ignored))','                archive={} if current else archived_paid(conn,month,sources,(maps,ignored))\n                if current: data.setdefault("paidThrough",None)')
        t=once(t,'                    first,end=bounds(month)\n                    last=(end-timedelta(days=1)).isoformat()','                    first,end=bounds(month)\n                    if current: end=paid_end\n                    last=(end-timedelta(days=1)).isoformat()')
        return t
    extra='''\ndef latest_current_r5(c,store,month,policy,mappings,ignored,clock,reconciliation):
    """Use one validated MTD window, not a sum of overlapping snapshots or archives."""
    import ident_az_reports as r
    sid=r.registered_stream(store,'paid_services_period_v1')
    if not sid: return {},None
    first,month_end=bounds(month)
    today=clock.astimezone(store.reg.zone).date()
    limit=min(month_end,today+timedelta(days=1))
    ends=c.execute("SELECT DISTINCT end FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end>? AND end<=? ORDER BY end DESC",(sid,first.isoformat(),first.isoformat(),limit.isoformat())).fetchall()
    for (end,) in ends:
        evidence={}
        bound=date.fromisoformat(end)
        candidate=exact_r5_paid(c,store,month,policy,mappings,ignored,now=clock,reconciliation=evidence,period_end=bound)
        if evidence:
            reconciliation.update(evidence)
            return candidate,bound
    return {},None
'''
    return alter(alter(alter(s,'collect_month',collect),'exact_r5_paid',r5),'build_snapshot',build).rstrip()+'\n'+extra

def patch_template(s):
    # Compact, independent observation dates for the open month; don't pretend
    # current figures are closed-month data, or display unobserved values as 0.
    a="const finance=(m,key)=>D.months[m]?.finance?.[selected]?.[key]??null;"
    s=once(s,a,a+'''
function currentCoverage(keys){
 const d=keys.map(m=>D.months[m]).find(m=>m?.openMonth);if(!d)return '';
 const short=x=>x?x.slice(8,10)+'.'+x.slice(5,7):'—';
 const miss=(v)=>v?.length?' (нет '+v.map(short).join(', ')+')':'';
 return ' · Текущий месяц: оплаты '+short(d.paidThrough)+'; услуги '+short(d.servicesThrough)+miss(d.serviceMissingDays)+'; приёмы '+short(d.visitsThrough)+miss(d.visitMissingDays);
}''')
    s=once(s,"if(!d?.serviceComplete||!d.serviceDays)return null;return (d.services?.[p.id]||[]).reduce((a,r)=>a+r[k],0)","if(!d?.serviceDays||!d.serviceComplete&&!(d.openMonth&&d.services?.[p.id]?.length))return null;return (d.services?.[p.id]||[]).reduce((a,r)=>a+r[k],0)")
    s=once(s,"complete:d.serviceComplete}}","complete:d.serviceComplete,openMonth:!!d.openMonth}}")
    s=once(s,"function pairTotal(values){return values.every(v=>v!==null&&v.complete)?{q:sum(values.map(v=>v.q)),a:sum(values.map(v=>v.a)),complete:true}:null}","function pairTotal(values){return values.every(v=>v!==null&&(v.complete||v.openMonth))?{q:sum(values.map(v=>v.q)),a:sum(values.map(v=>v.a)),complete:values.every(v=>v.complete)}:null}")
    # The summary and individual pages use the same compact coverage notice.
    s=once(s,"протетика учитывается при наличии факта.';","протетика учитывается при наличии факта.'+currentCoverage(keys);")
    s=once(s,".join(', ')||'нет подтверждённых данных');\n}",".join(', ')||'нет подтверждённых данных')+currentCoverage(keys);\n}")
    s=once(s,"${d?d.serviceDays+'/'+d.expectedDays+' дн.':'нет данных'}", "${d?d.serviceDays+'/'+d.expectedDays+' дн.'+(d.openMonth?' · текущий':''):'нет данных'}")
    return s

WORKER="import ast,contextlib,json,sys,sqlite3,os\nfrom pathlib import Path\nfrom decimal import Decimal as D\nfrom datetime import date,datetime,timedelta\nfrom zoneinfo import ZoneInfo\nroot=Path(sys.argv[1]);mode=sys.argv[2]\nreal=sqlite3.connect\ndef ro(database,*args,**kw):\n    if database==':memory:':return real(database,*args,**kw)\n    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')\n    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c\nsqlite3.connect=ro\nimport doctor_economics as d, report_storage as s, ident_az_reports as r, ident_az_v2 as v, provider_resolution, ident_ztl as z\n\ndef emit(k,obj):print(k+'='+json.dumps(obj,ensure_ascii=False,default=str,separators=(',',':')),flush=True)\ndef eq(a,b):\n    return a is not None and b is not None and abs(D(str(a))-D(str(b)))<=D('.01')\ndef install(variant):\n    names={'collect_month','exact_r5_paid','build_snapshot'}\n    if variant=='new':names.add('latest_current_r5')\n    t=ast.parse((root/variant/'doctor_economics.py').read_text());nodes=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in names]\n    assert {n.name for n in nodes}==names,'FUNCTION_SET'\n    exec(compile(ast.Module(body=nodes,type_ignores=[]),'doctor_economics.py','exec'),d.__dict__)\n\nwith contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:\n    c.row_factory=sqlite3.Row;c.execute('BEGIN')\n    assert c.execute('PRAGMA query_only').fetchone()[0]==1\n    if mode=='publish':\n        install('new');new=d.build_snapshot(c,None)\n        assert d.STATE==Path('/var/lib/az-baze/doctor-economics-v1'),'STATE_PATH'\n        with d.lock('snapshot'):\n            d.write_json(d.STATE/'snapshot.json',new)\n            assert d.read_json(d.STATE/'snapshot.json',None)==new,'SNAPSHOT_VERIFY'\n        print('DOCTOR_MTD_PUBLISH=PASS',flush=True);sys.exit(0)\n    assert mode in ('verify','post')\n    install('old');old=d.build_snapshot(c,None)\n    payroll=d.payroll_sources();manual=d.load_manual();oldreport=d.report_data(source=payroll,manual=manual,snapshot=old)\n    install('new');new=d.build_snapshot(c,None)\n    newreport=d.report_data(source=payroll,manual=manual,snapshot=new)\n    current=d.current_month();assert current not in old['months'] and set(new['months'])==set(old['months'])|{current},'MONTH_SET'\n    for month,m in old['months'].items():\n        assert m==new['months'][month],('CLOSED_MONTH_DATA_CHANGED',month)\n        before=oldreport['months'][month]['finance'];after=newreport['months'][month]['finance']\n        assert all(after.get(pid)==f for pid,f in before.items()),('CLOSED_FINANCE_CHANGED',month)\n    m=new['months'][current];f=newreport['months'][current]['finance'];assert m['openMonth'] is True\n    view=s._build_management_view(c)\n    candidates=[x for x in view['doctor_paid_periods'] if x.get('_patient_only_r5') and x.get('from')==current+'-01' and x['to'][:7]==current and x['to']<=datetime.now(ZoneInfo('Asia/Novosibirsk')).date().isoformat()]\n    row=max(candidates,key=lambda x:x['to'],default=None)\n    assert row is not None and m.get('paidThrough')==row['to'],('CURRENT_PERIOD_MISMATCH',m.get('paidThrough'),row['to'] if row else None)\n    maps,ignored=s._management_doctor_provider_mappings(c)\n    store=v.configured_store();assert store\n    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))\n    expected={};checked=0\n    for direction,group in [('dent','dentists'),('structure','clinicDocs')]:\n        seen=set();sum_assigned=D(0)\n        for pid,p in new['providers'].items():\n            if p['direction']!=direction:continue\n            name=p['name']\n            if group=='dentists':name=next(iter(s._management_paid_doctor_keys({'dentists':{name:0}},maps)))\n            got=f[pid]['paid'];want=row[group].get(name)\n            if want is not None:\n                assert name not in seen and eq(got,want),('DOCTOR_CURRENT_PAID_MISMATCH',pid,got,want)\n                seen.add(name);checked+=1\n            else:assert got is None or eq(got,0),('UNEXPECTED_CURRENT_PAID',pid,got)\n            if got is not None:sum_assigned+=D(str(got))\n        assert seen==set(row[group]),('UNMAPPED_CURRENT_REPORT_DOCTOR',group)\n        rem=m['unassignedPaid'].get(direction,0)  # R4 stores only directions with a residual; absence means zero.\n        # Management still provides an explicit residual and the full independent total.\n        assert eq(rem,row['unassignedPaid'][group]) and eq(sum_assigned+D(str(rem)),row['directionPaid'][group]) and eq(m['directionPaid'][direction],row['directionPaid'][group]),('DIRECTION_TOTAL_MISMATCH',direction)\n        expected[direction]={'assigned':str(sum_assigned),'unassigned':rem,'total':m['directionPaid'][direction]}\n    emit('DOCTOR_MTD_CURRENT',{'month':current,'through':m['paidThrough'],'known_services_through':m['servicesThrough'],'missing_service_days':m['serviceMissingDays'],'visits_through':m['visitsThrough'],'missing_visit_days':m['visitMissingDays'],'directions':expected,'doctor_checks':checked})\n    # Compare source status for December 20 without importing or modifying values.\n    if mode=='verify':\n        target='2026-12-20';exclusive='2026-12-21';day_total=None;day_cov=None\n        with store.connect() as sc:\n            sc.execute('BEGIN');assert sc.execute('PRAGMA query_only').fetchone()[0]==1\n            sid=r.registered_stream(store,'service_lines_v1');assert sid\n            h=sc.execute('SELECT day,full_snapshot_id,latest_snapshot_id,invalidated FROM day_heads WHERE stream_id=? AND day=?',(sid,target)).fetchone()\n            history=[dict(zip(('sequence','coverage','observed','rows','applied'),x)) for x in sc.execute('SELECT last_seq,coverage,observed_at,row_count,applied_at FROM snapshots WHERE stream_id=? AND start<=? AND end>? ORDER BY last_seq DESC LIMIT 10',(sid,target,target))]\n            for day,cov,obs,applied,records in v.finished_fact_days(sc,sid,target):\n                if day>target:break\n                if day!=target or not h or h[3] or cov not in ('full_window','partial_window'):continue\n                day_cov=cov\n                day_total=sum((D(x['data']['billed_amount']) for x in records if x.get('operation')=='upsert' and x['data'].get('status')=='posted'),D(0))\n            down=view.get('downstream_rows',{}).get(target,{})\n            emit('DEC20_BILLED',{'day':target,'excel':138970,'received':day_total,'coverage':day_cov,'match':eq(day_total,138970),'mtd_excel':6460851,'mtd_report':down.get('billedTotal'),'head_present':bool(h),'invalidated':bool(h and h[3]),'history':history,'status':'MATCH' if day_cov=='full_window' and eq(day_total,138970) and eq(down.get('billedTotal'),6460851) else 'SOURCE_OR_PROJECTION_REQUIRES_CHECK'})\n        source=z.read_latest();latest=next((x for x in (source or {}).get('months',[]) if x.get('period_from')=='2026-12-01'),None)\n        zstore=z.configured()\n        zb=[]\n        if zstore is not None:\n            with zstore.connect() as zc:\n                zb=[dict(zip(('sequence','observed','coverage','end_exclusive'),x)) for x in zc.execute('SELECT seq,observed,coverage,end_day FROM batches WHERE end_day=? ORDER BY seq DESC LIMIT 5',(exclusive,))]\n        exact=bool(latest and latest['period_to_exclusive']==exclusive)\n        emit('DEC20_ZTL',{'exact_month_values_available':exact,'latest_period':{k:latest.get(k) for k in ('period_from','period_to_exclusive','patient_paid','corporate_paid','combined_paid')} if latest else None,'historical_batch_metadata':zb,'status':'EXACT_PERIOD' if exact else 'EXACT_MONTH_VALUES_NOT_RETAINED_OR_NOT_RECEIVED'})\n    if mode=='post':\n        cached=d.read_json(d.STATE/'snapshot.json',None)\n        assert cached is not None and current in cached['months'] and cached['months'][current]['openMonth'],'CURRENT_SNAPSHOT_MISSING'\n        # A newer source observation may have arrived after publication, so only\n        # compare cached money if it carries the same exact source signature.\n        if cached['signature']==new['signature']:assert cached['months']==new['months'],'CURRENT_CACHE_MISMATCH'\n    print('DOCTOR_MTD_'+mode.upper()+'=PASS; CLOSED_MONTHS_UNCHANGED='+str(len(old['months']))+'; CURRENT_MEDICAL_RECONCILIATION=PASS; DATABASE_READ_ONLY',flush=True)\n"

def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+p.name);return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(expected=None):
    for _ in range(25):
        try:
            den=tuple(status(p) for p in ('/reports/management/','/api/reports/data','/reports/doctor-economics/','/api/reports/doctor-economics'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in den) and (expected is None or expected==den):return den
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')
def context():
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-company-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);df=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(df)
        finally:os.close(df)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    den=health();env,identity=context()
    py=R/'doctor_economics.py';html=R/'templates/doctor_economics.html'
    patches={py:patch_backend,html:patch_template};old={p:read(p) for p in patches}
    need(sha(old[py])=='738b3c94dc6529d62dcdb2aeec1e5251e8e1a53a17f09a25a4d7cdc3686f2859','DOCTOR_R4_SOURCE_CHANGED '+sha(old[py]))
    need(sha(old[html])=='9e677d3f206c834a3a1134f5e5d9bd6d39e1cdaa99d11bcc4e9305748cc47634','DOCTOR_R4_TEMPLATE_CHANGED '+sha(old[html]))
    need(sha(read(R/'ident_az_reports.py'))=='cbf00efb46b347fc581ae60d6e5665bf94fd3ef7b741c9745bcee906243e01a3','REPORT_R4_CHANGED')
    need(sha(read(R/'report_storage.py'))=='5d499acbf6315e2f29e848f4eaf402b28b1c1e85cc68c48af6a23f856c984dc7','STORAGE_R4_CHANGED')
    new={p:f(old[p].decode()).encode() for p,f in patches.items()};compile(new[py],str(py),'exec')
    with tempfile.TemporaryDirectory(prefix='az-doctor-mtd-check-') as name:
        stage=Path(name);os.chown(stage,0,identity['group']);os.chmod(stage,0o750)
        for tag,files in [('old',old),('new',new)]:
            folder=stage/tag;folder.mkdir(mode=0o755);os.chmod(folder,0o755)
            for p,b in files.items():
                q=folder/p.name;q.write_bytes(b);os.chmod(q,0o644)
        def run(mode):sp.run([str(V),'-B','-c',WORKER,str(stage),mode],cwd=R,env=env,check=True,timeout=600,**identity)
        run('verify')
        print('AZ_DOCTOR_MTD_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        if input('Установить аналитику текущего месяца? (ДА/нет): ').strip().casefold()!='да':
            print('INSTALL_CANCELLED');return
        for p,b in old.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        backup=Path(tempfile.mkdtemp(prefix='doctor-mtd-r2-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
        met={p:meta(p) for p in patches}
        for p,b in old.items():(backup/p.name).write_bytes(b)
        print('BACKUP='+str(backup),flush=True)
        snap=Path('/var/lib/az-baze/doctor-economics-v1/snapshot.json');stopped=False;touched=False;snap_old=None
        try:
            svc('stop');stopped=True
            snap_old=read(snap);snap_meta=meta(snap);(backup/'snapshot.json').write_bytes(snap_old)
            for p,b in old.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
            touched=True
            for p,b in new.items():put(p,b,met[p])
            run('publish');svc('start');stopped=False;health(den)
            for p,b in new.items():need(read(p)==b,'RUNTIME_CHANGED '+p.name)
            run('post')
            for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b))
        except BaseException:
            if touched:
                if not stopped:svc('stop')
                for p,b in old.items():put(p,b,met[p])
                if snap_old is not None:put(snap,snap_old,snap_meta)
            svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
    print('AZ_DOCTOR_MTD_R2=PASS; RUNTIME_FILES=2; CURRENT_MONTH; CLOSED_MONTHS_UNCHANGED; CASH_ACCRUALS_RIGHTS_SQL_IDENT_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED')
if __name__=='__main__':
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
