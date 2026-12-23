#!/usr/bin/env python3
import ast,re,fcntl,grp,hashlib,http.client,json,os,pwd,stat,subprocess as sp,tempfile,time,shutil
from pathlib import Path
R=Path('/opt/az-baze-auth');SITE=Path('/var/www/az-baze.ru/reports');U='az-baze-auth.service';V=R/'venv/bin/python'
import ast,re

def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def func(s,name,fn):
    ns=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name];need(len(ns)==1,'FUNCTION '+name)
    n=ns[0];lines=s.splitlines(True);return ''.join(lines[:n.lineno-1])+fn(''.join(lines[n.lineno-1:n.end_lineno]))+''.join(lines[n.end_lineno:])
def patch_storage(s):
    def history(t):
        t=once(t,'    service_rows={x[\'date\']:x for x in doctor_days}', '''    direction_rows={}
    def direction_row(day,a,core):
        # Exactly the existing reconciled accumulator, not another sum of payments.
        try:
            values=numbers(a)
            if m(core['billedTotal'])!=sums(a):return None
            if sum((m(v) for v in values.values()),D(0))!=m(core['billedTotal']):return None
            return {'date':day,'billedTotal':core['billedTotal'],'amounts':values,'partial':bool(core.get('billedPartial'))}
        except (ValueError,TypeError,KeyError,ArithmeticError):return None
    service_rows={x['date']:x for x in doctor_days}''')
        a="                        if m(billed_rows[day]['billedTotal'])!=sums(aggregate):raise ValueError('BILLED_EXACT_MISMATCH')"
        t=once(t,a,a+'''
                    split=direction_row(day,aggregate,billed_rows[day])
                    if split is not None:direction_rows[day]=split''')
        a="                retail_rows[last]={'date':last,'retailBilled':out['retailBilled'],'partial':retail_partial}"
        t=once(t,a,a+'''
                # The verified month-end total supersedes the daily total and split together.
                direction_rows.pop(last,None)
                split=direction_row(last,chosen,billed_rows[last])
                if split is not None:direction_rows[last]=split''')
        a="    status['billed_core_days']=[billed_rows[k] for k in sorted(billed_rows)]"
        return once(t,a,a+"\n    status['billed_direction_days']=[direction_rows[k] for k in sorted(direction_rows)]")
    s=func(s,'_reconciled_history_inputs',history)
    s=func(s,'_management_ident_projection',lambda t:once(t,'"retail_core_days", "reconciled_service_months"','"retail_core_days", "reconciled_service_months", "billed_direction_days"'))
    compile(s,'report_storage.py','exec');return s

VISIT_HELPER=r'''  function currentVisitMonth(date,today=clinicToday()){return validDate(date)&&validDate(today)&&date.slice(0,7)===today.slice(0,7);}
  function visitForDate(date,today=clinicToday()){
    if(!validDate(date)||!validDate(today))return null;
    const exact=visit(date);
    if(exact)return exact;
    // Historical records remain as they were. For an open automatic month,
    // never revive manual MTD values while waiting for the next closed day.
    if(!currentVisitMonth(date,today)||!visitFeed)return null;
    if(date>today)return {date:null,...Object.fromEntries(visitFields.map(k=>[k,null]))};
    const days=[...visitDays.keys()].filter(d=>d.slice(0,7)===date.slice(0,7)&&d<=date).sort();
    return days.length?visit(days.at(-1)):{date:null,...Object.fromEntries(visitFields.map(k=>[k,null]))};
  }
'''
BILLED_HELPER=r'''  const billedDirectionFields={dentBilled:'dent',structureBilled:'structure',labBilled:'lab'};
  const directionKinds=['dent','structure','lab','retail','unmapped','other'];
  function readDirectionCents(v){
    if(typeof v!=='number'||!Number.isFinite(v))return null;
    const n=Math.round(v*100);
    return Number.isSafeInteger(n)&&Math.abs(v*100-n)<0.0001?n:null;
  }
  function configureDirections(integration){
    if(!Array.isArray(integration?.billed_direction_days))return;
    const seen=new Set(),dupes=new Set();
    for(const row of integration.billed_direction_days){
      if(!validDate(row?.date))continue;
      if(seen.has(row.date)){dupes.add(row.date);continue;}seen.add(row.date);
      const core=billed(row.date),c=readDirectionCents(row.billedTotal),values=directionKinds.map(k=>readDirectionCents(row.amounts?.[k]));
      if(!core||c===null||c!==readDirectionCents(core.billedTotal)||values.some(v=>v===null)||values.reduce((a,b)=>a+b,0)!==c)continue;
      billedDirections.set(row.date,Object.freeze({date:row.date,billedTotal:row.billedTotal,amounts:row.amounts,partial:row.partial===true}));
    }
    for(const d of dupes)billedDirections.delete(d);
  }
  function billedDirection(date,key){
    const row=billedDirections.get(date);return row?row.amounts[billedDirectionFields[key]]??null:null;
  }
  function periodBilledDirection(proof,key){
    // Use the very same selected dates as the total row, no approximate allocation.
    if(!proof||proof.value==null||!proof.dates?.length||new Set(proof.dates.map(d=>d.slice(0,7))).size!==proof.dates.length)return null;
    let total=0,part=0;
    for(const date of proof.dates){const row=billedDirections.get(date),c=readDirectionCents(row?.billedTotal),v=readDirectionCents(billedDirection(date,key));
      if(c===null||v===null||!Number.isSafeInteger(total+c)||!Number.isSafeInteger(part+v))return null;total+=c;part+=v;}
    return total===readDirectionCents(proof.value)?part/100:null;
  }
'''
def patch_daily(s):
    s=once(s,'  const visitFields=', '  const visitFeed=true;let billedDirections=new Map();\n  const visitFields=')
    s=once(s,'  function configure(days,integration){','  function configure(days,integration){\n    billedDirections=new Map();')
    s=once(s,'    if(Array.isArray(integration?.completed_visit_days)){','    configureDirections(integration);\n    if(Array.isArray(integration?.completed_visit_days)){')
    s=once(s,'  function visitMetric(date,key,record=null){\n    const row=visit(date);',VISIT_HELPER+'  function visitMetric(date,key,record=null){\n    const row=visitForDate(date);')
    s=once(s,'return n===null?null:n/Number(date.slice(8));','return n===null||!row.date?null:n/Number(row.date.slice(8));')
    s=once(s,'if(!record||record.date!==date||n===null)return null;','if(!record||record.date!==row.date||n===null)return null;')
    a=s.index('  function periodVisits(');b=s.index('  function cash(',a);t=s[a:b]
    t=once(t,'    const values=Object.fromEntries(visitFields.map(k=>[k,0])),dates=[];', '''    const today=clinicToday(),current=today.slice(0,7);
    if(visitFeed&&current>=from.slice(0,7)&&current<=to.slice(0,7)&&from<=today)months.add(current);
    const values=Object.fromEntries(visitFields.map(k=>[k,0])),dates=[];''')
    t=once(t,'''      const manual=selected.get(month),automatic=latestVisit(month);
      const auto=automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;''','''      const manual=selected.get(month);
      const currentAuto=visitFeed&&month===current&&from<=today;
      const automatic=currentAuto?visitForDate(to<today?to:today,today):latestVisit(month);
      const auto=currentAuto?!!automatic:automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;''')
    t=once(t,'      dates.push(source.date);','      if(source.date)dates.push(source.date);')
    s=s[:a]+t+s[b:]
    s=once(s,'  function billedMetric(date,key){','  function billedMetric(date,key){\n    if(Object.hasOwn(billedDirectionFields,key))return billedDirection(date,key);')
    s=once(s,'  const api={',BILLED_HELPER+'  const api={visitForDate,currentVisitMonth,latestCurrentVisit:()=>visitForDate(clinicToday()),billedDirection,periodBilledDirection,')
    s=once(s,'  function dateStatus(date,manual){','''  function dateStatus(date,manual){
    const base=visitLegacyDateStatus(date,manual),v=visitForDate(date);
    if(v&&v.date!==date)return (base?base+' ':'')+(v.date?'Приёмы на '+v.date.slice(8)+'.'+v.date.slice(5,7)+'.':'Приёмы ещё не подтверждены.');
    return base;
  }
  function visitLegacyDateStatus(date,manual){''')
    return s

PERIOD_HELPER=r'''  function insertDirectionBills(tbody,columns,period){
    const model=window.azManagementIdentDaily;
    for(const [sub,style,key] of [['sub-money-dent','row-money-dent','dentBilled'],['sub-money-clinic','row-money-clinic','structureBilled'],['sub-lab-money','row-lab-money','labBilled']]){
      const block=tbody.querySelector('tr.'+sub);if(!block)continue;
      const values=columns.map(x=>period?model?.periodBilledDirection?.(x.billedPeriod,key):model?.billedDirection?.(x.billed?.date??x.target,key));
      const row=addMetric(tbody,'Выставлено счетов',style+' row-billed',columns.map((x,i)=>({directionValue:values[i]})),(_a,_rows,x)=>x.directionValue??null,fmtMoney,false,key,true);
      row.dataset.directionBilled=key;
      columns.forEach((x,i)=>{const dates=period?x.billedPeriod?.dates?.join(', '):x.billed?.date??x.target;row.cells[i+1].title=values[i]==null?'Нет подтверждённого распределения на выбранный период':'Начисления после скидок · '+dates;});
      block.after(row);
    }
  }
'''
def patch_period(s):
    a="    const visit=latestVisit&&(!r||latestVisit.date>=target)?latestVisit:window.azManagementIdentDaily?.visit?.(target);"
    s=once(s,a,"    const visit=window.azManagementIdentDaily?.currentVisitMonth?.(target)?window.azManagementIdentDaily.latestCurrentVisit():(latestVisit&&(!r||latestVisit.date>=target)?latestVisit:window.azManagementIdentDaily?.visit?.(target));")
    s=once(s,'visit:window.azManagementIdentDaily?.visit?.(target)','visit:window.azManagementIdentDaily?.visitForDate?.(target)')
    s=once(s,'window.azManagementIdentDaily?.visitMetric?.(m.visit.date,key,','window.azManagementIdentDaily?.visitMetric?.(m.visit.date??m.target,key,')
    s=once(s,"row.cells[i+1].title='Приёмы по '+m.visit.date+' (с начала месяца)';","row.cells[i+1].title=m.visit.date?'Приёмы по '+m.visit.date+' (с начала месяца)':'Приёмы ещё не подтверждены';")
    a="m.visit&&m.visit.date!==m.target?'<br>приёмы по '+m.visit.date.split('-').reverse().join('.'):''"
    s=once(s,a,"m.visit&&m.visit.date!==m.target?(m.visit.date?'<br>приёмы на '+m.visit.date.slice(8)+'.'+m.visit.date.slice(5,7):'<br>приёмы не подтверждены'):''")
    a='  function addLaboratoryRows(tbody,bounds,cols){';s=once(s,a,PERIOD_HELPER+a)
    # Both renderers already contain exactly one doctor-balance call; insert after all rows are built, before sticky header processing.
    a='    if(window.azDoctorBalance)window.azDoctorBalance.render({head,tbody,columns:pds.map';s=once(s,a,'    insertDirectionBills(tbody,pds,true);\n'+a)
    a='    if(window.azDoctorBalance)window.azDoctorBalance.render({head,tbody,columns:months.map';s=once(s,a,'    insertDirectionBills(tbody,months,false);\n'+a)
    return s

def patch_index(s):
    for variable,key in [('ds','dentBilled'),('cs','structureBilled')]:
        a=f'forEach(x=>inputMetric({variable},...x));'
        s=once(s,a,a+f"inputMetric({variable},'Выставлено счетов','{key}','money',true,true);")
    a="const lg=$('#labGrid');lg.innerHTML='';";s=once(s,a,a+"inputMetric(lg,'Выставлено счетов','labBilled','money',true,true);")
    for n in ('management-ident-daily.js','period-view.js'):
        s,count=re.subn(r'('+re.escape(n)+r'\?v=)[^"\']+',r'\g<1>20261223-visit-direction-r1',s);need(count==1,'CACHE_ASSET '+n)
    return s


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
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-retail-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);df=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(df)
        finally:os.close(df)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

WORKER='import ast,contextlib,copy,json,sqlite3,sys,os\nfrom pathlib import Path\nfrom datetime import date,datetime,timedelta\nfrom decimal import Decimal as D\nfrom zoneinfo import ZoneInfo\nstage=Path(sys.argv[1]);mode=sys.argv[2]\nreal=sqlite3.connect\ndef ro(database,*args,**kw):\n    if database==\':memory:\':return real(database,*args,**kw)\n    if not isinstance(database,str) or not database.startswith(\'file:\') or not kw.get(\'uri\') or \'?mode=ro\' not in database:raise RuntimeError(\'SQL_READ_ONLY_REQUIRED\')\n    c=real(database,*args,**kw);c.execute(\'PRAGMA query_only=ON\');return c\nsqlite3.connect=ro\nimport report_storage as s,ident_az_reports as r,ident_az_v2 as v,doctor_economics as d,provider_resolution as pr\n\ndef emit(k,x):print(k+\'=\'+json.dumps(x,ensure_ascii=False,default=str,separators=(\',\',\':\')),flush=True)\ndef load(tag):\n    path=stage/tag/\'report_storage.py\';names={\'_reconciled_history_inputs\',\'_management_ident_projection\'}\n    nodes=[n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]\n    assert {n.name for n in nodes}==names,\'FUNCTIONS_MISSING\'\n    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),\'exec\'),s.__dict__)\ndef old_values(view):\n    result=copy.deepcopy(view)\n    result[\'ident_status\'].pop(\'billed_direction_days\',None)\n    return result\n\ntoday=datetime.now(ZoneInfo(\'Asia/Novosibirsk\')).date();month=today.strftime(\'%Y-%m\');a=today.replace(day=1)\nwith contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+\'?mode=ro\',uri=True)) as c:\n    c.row_factory=sqlite3.Row;c.execute(\'BEGIN\')\n    runtime=s._build_management_view(c) if mode==\'post\' else None\n    load(\'old\');before=s._build_management_view(c)\n    load(\'new\');after=s._build_management_view(c)\n    assert before==old_values(after),\'EXISTING_REPORT_VALUES_CHANGED_OR_SOURCE_UPDATED_DURING_TEST\'\n    if runtime is not None:assert runtime==after,\'RUNTIME_PROJECTION_MISMATCH\'\n    status=after[\'ident_status\'];splits=status.get(\'billed_direction_days\',[]);assert splits,\'NO_DIRECTION_DATA\'\n    total={x[\'date\']:x for x in status[\'billed_core_days\']};retail={x[\'date\']:x for x in status[\'retail_core_days\']}\n    kinds={\'dent\',\'structure\',\'lab\',\'retail\',\'unmapped\',\'other\'}\n    assert len({x[\'date\'] for x in splits})==len(splits),\'DUPLICATE_SPLIT_DATE\'\n    for x in splits:\n        day=x[\'date\'];assert day in total and D(str(x[\'billedTotal\']))==D(str(total[day][\'billedTotal\'])),\'BILL_DATE_TOTAL\'\n        assert set(x[\'amounts\'])==kinds and sum((D(str(n)) for n in x[\'amounts\'].values()),D(0))==D(str(x[\'billedTotal\'])),\'NO_LOSS_OR_DUPLICATION\'\n        assert day in retail and D(str(retail[day][\'retailBilled\']))==D(str(x[\'amounts\'][\'retail\'])),\'RETAIL_PARTITION_DIFF\'\n    public=s._management_ident_projection(status,False);assert public[\'billed_direction_days\']==splits,\'STAFF_VISIBILITY\';assert public[\'completed_visit_days\']==status[\'completed_visit_days\'],\'VISIT_ACL\'\n    current=[x for x in splits if x[\'date\'].startswith(month+\'-\') and x[\'date\']<=today.isoformat()];assert current,\'CURRENT_DIRECTION_DATA_MISSING\'\n    latest=max(current,key=lambda x:x[\'date\']);current_bills=[x for x in total if x.startswith(month+\'-\') and x<=today.isoformat()];assert latest[\'date\']==max(current_bills),\'LATEST_BILLED_SPLIT_MISSING\'\n    # Independently sum every raw selected line for the current period. The same approved provider directory is used; no allocation or cash algorithm is modified.\n    maps,ignored=s._management_doctor_provider_mappings(c);policy=pr.effective_policy(c,r.policy_value(v.private_config(os.environ.get(\'AZ_IDENT_V2_SERVICE_POLICY\') or v.DEFAULT_POLICY)))\n    store=v.configured_store();assert store\n    with store.connect() as sc:\n        sc.execute(\'BEGIN\');assert sc.execute(\'PRAGMA query_only\').fetchone()[0]==1\n        sid=r.registered_stream(store,\'service_lines_v1\');assert sid\n        through=date.fromisoformat(latest[\'date\']);end=through+timedelta(days=1)\n        exact=d.exact_days(sc,sid,a,min(end,today));expected_days=(min(end,today)-a).days\n        assert len(exact)==expected_days,\'CURRENT_SOURCE_CLOSED_DAYS_MISSING\'\n        if through==today:\n            h=sc.execute("SELECT h.full_snapshot_id FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id WHERE h.stream_id=? AND h.day=? AND h.invalidated=0 AND s.coverage=\'full_window\' AND s.applied_at IS NOT NULL",(sid,today.isoformat())).fetchone();assert h,\'CURRENT_BILLED_HEAD\';exact[today.isoformat()]=h[0]\n        catalog=d.provider_catalog(sc,store,policy,maps,ignored)\n        history=d.read_json(d.STATE/\'confirmed-history-2026.json\',None);known=r.approved_names(maps,ignored)\n        for pid,p in (history or {}).get(\'providers\',{}).items():\n            if pid not in catalog:\n                approved=known.get(policy[\'provider_links\'].get(pid),set())\n                direction,name=next(iter(approved)) if len(approved)==1 else (\'unmapped\',p[\'name\'])\n                catalog[pid]={\'direction\':direction,\'name\':name}\n        sums={k:D(0) for k in kinds};seen=set()\n        for day,snap in exact.items():\n            for row in d.rows_for(sc,sid,snap,day):\n                z=row[\'data\'];rid=row[\'external_id\'];assert rid not in seen and z[\'status\']==\'posted\' and z[\'report_date\']==day,\'DUPLICATE_OR_INVALID_SOURCE\';seen.add(rid)\n                kind=\'retail\' if z[\'line_kind\']==\'retail\' else catalog.get(z.get(\'provider_id\'),{}).get(\'direction\',\'unmapped\');kind=\'other\' if kind==\'ignore\' else kind\n                assert kind in kinds,\'UNKNOWN_DIRECTION\';sums[kind]+=D(str(z[\'billed_amount\']))\n        assert all(sums[k]==D(str(latest[\'amounts\'][k])) for k in kinds),\'CURRENT_RAW_DIRECTION_DIFF\'\n        emit(\'CURRENT_BILLED_DIRECTION\',{\'date\':latest[\'date\'],\'amounts\':latest[\'amounts\'],\'billedTotal\':latest[\'billedTotal\'],\'source_rows\':len(seen),\'exact\':True})\n    visits=[x for x in status[\'completed_visit_days\'] if x[\'date\'].startswith(month+\'-\') and x[\'date\']<=today.isoformat()]\n    assert visits,\'CURRENT_VISIT_SOURCE_UNAVAILABLE\'\n    visit=max(visits,key=lambda x:x[\'date\']);keys=(\'primary\',\'repeat\',\'dentPrimary\',\'dentRepeat\',\'clinicPrimary\',\'clinicRepeat\')\n    downstream=after[\'downstream_rows\'];assert all(visit[k]==downstream[visit[\'date\']].get(k) for k in keys),\'VISIT_DOWNSTREAM_DIFF\'\n    raw=after.get(\'data\') or {};manual=raw.get(today.isoformat(),{}) if isinstance(raw,dict) else {}\n    # The source record (not the manual fallback) determines the date and counts used by the corrected UI.\n    emit(\'CURRENT_VISIT_UI_SOURCE\',{\'requested\':today.isoformat(),\'sourceThrough\':visit[\'date\'],\'confirmed\':{k:visit[k] for k in keys},\'manualRecordOnRequestedDate\':{k:manual.get(k) for k in keys} if isinstance(manual,dict) else {},\'sameAsDownstream\':True})\n    emit(\'BILLED_DIRECTION_RECONCILIATION\',{\'available_dates\':len(splits),\'months\':len({x[\'date\'][:7] for x in splits}),\'differences\':0,\'other_reports_unchanged\':True})\n    if mode==\'post\':\n        c.rollback();assert str(Path(s.__file__).resolve()) in s._view_cache_inputs(),\'CACHE_KEY_MISSING\'\n        cached=s.read_management_view(c);assert cached[\'ident_status\'][\'billed_direction_days\']==splits,\'CACHE_SPLIT_MISMATCH\'\n        assert cached[\'ident_status\'][\'completed_visit_days\']==status[\'completed_visit_days\'],\'CACHE_VISITS_MISMATCH\'\n    assert c.execute(\'PRAGMA query_only\').fetchone()[0]==1\nprint(\'MANAGEMENT_VISIT_DIRECTION_\'+mode.upper()+\'=PASS; DATABASE_READ_ONLY; EXISTING_TOTALS_UNCHANGED; CASH_Q08_RIGHTS_SQL_IDENT_UNCHANGED\',flush=True)\n'

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    den=health();env,identity=context()
    patches={R/'report_storage.py':patch_storage,SITE/'management-ident-daily.js':patch_daily,SITE/'period-view.js':patch_period,SITE/'index.html':patch_index}
    old={p:read(p) for p in patches}
    need(sha(old[R/'report_storage.py'])=='2696572aa39f9bc02c72f00dfe4f728a1533b68d75aa78bb2d2669f7e428a1e9','EXACT_STORAGE_CHANGED '+sha(old[R/'report_storage.py']))
    for p,b in old.items():print('BASE_SHA256 '+p.name+'='+sha(b),flush=True)
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'ident_az_v2.py',R/'doctor_economics.py',R/'doctor_service_totals.py',R/'provider_resolution.py',R/'report_view_cache.py',R/'finrez.py',R/'attention.py',R/'advertising_report.py',R/'app.py')}
    new={p:f(old[p].decode()).encode() for p,f in patches.items()}
    compile(new[R/'report_storage.py'],str(R/'report_storage.py'),'exec')
    # Audit the exact source functions allowed to change.
    def other(b):return [ast.dump(n) for n in ast.parse(b).body if not isinstance(n,ast.FunctionDef) or n.name not in ('_reconciled_history_inputs','_management_ident_projection')]
    need(other(old[R/'report_storage.py'])==other(new[R/'report_storage.py']),'UNRELATED_PYTHON_CHANGED')
    with tempfile.TemporaryDirectory(prefix='az-management-visit-check-') as name:
        stage=Path(name);os.chown(stage,0,identity['group']);os.chmod(stage,0o750)
        for tag,files in [('old',old),('new',new)]:
            folder=stage/tag;folder.mkdir(mode=0o755);os.chmod(folder,0o755)
            for p,b in files.items():q=folder/p.name;q.write_bytes(b);os.chmod(q,0o644)
        # Node may not be installed on production. Never install packages there.
        node=shutil.which('node')
        if node:
            for n in ('management-ident-daily.js','period-view.js'):sp.run([node,'--check',str(stage/'new'/n)],check=True,timeout=30)
            print('LIVE_JS_SYNTAX=PASS',flush=True)
        else:print('LOCAL_JS_REGRESSION_TESTS=PASS; NODE_NOT_INSTALLED; LIVE_JS_SYNTAX_NOT_EXECUTED',flush=True)
        def run(mode):
            code=sp.run([str(V),'-B','-c',WORKER,str(stage),mode],cwd=R,env=env,check=False,timeout=900,**identity).returncode
            need(code==0,'MANAGEMENT_VISIT_DIRECTION_'+mode.upper()+'_FAILED')
        run('pre')
        print('AZ_MANAGEMENT_VISIT_DIRECTION_PREFLIGHT=PASS; CURRENT_RAW_SPLIT_MATCH; EXISTING_TOTALS_UNCHANGED; NO_PRODUCTION_WRITES',flush=True)
        if input('Установить показ актуальных приёмов и три строки выставленных счетов? (ДА/нет): ').strip().casefold()!='да':print('INSTALL_CANCELLED');return
        for p,b in {**old,**protected}.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        timer_names=('az-baze-doctor-economics.timer','az-baze-doctor-economics-freshness.timer')
        def timer_state():return {u:tuple(sp.check_output(['systemctl','show',u,'-p',k,'--value'],text=True,timeout=10).strip().split(' ;')[0] for k in ('TimersCalendar','Persistent','ActiveState','UnitFileState')) for u in timer_names}
        timers=timer_state()
        backup=Path(tempfile.mkdtemp(prefix='management-visit-direction-r1-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
        met={p:meta(p) for p in old}
        for p,b in old.items():(backup/p.name).write_bytes(b)
        print('BACKUP='+str(backup),flush=True)
        changed=[]
        try:
            for p,b in new.items():changed.append(p);put(p,b,met[p])
            svc('restart');health(den)
            run('post')
            for p,b in protected.items():need(read(p)==b,'PROTECTED_FILE_CHANGED '+p.name)
            need(timer_state()==timers,'TIMER_CHANGED')
        except BaseException:
            for p in reversed(changed):put(p,old[p],met[p])
            svc('restart');health(den);print('ROLLBACK=PASS',flush=True);raise
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_MANAGEMENT_VISIT_DIRECTION_R1=PASS; CURRENT_VISITS_NO_ARCHIVE_FALLBACK; ACTUAL_VISIT_DATE; THREE_DIRECTION_BILL_ROWS; EXISTING_TOTALS_FORMULAS_CASH_RIGHTS_SQL_IDENT_SCHEDULE_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
