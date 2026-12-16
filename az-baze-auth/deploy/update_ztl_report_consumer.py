"""ZTL report consumer; changes only management report output, no receiver/cash writes."""
import ast

SOURCE = '''def _automatic_ztl_paid_periods(archive):
    """One read-only snapshot per report API request, outside the view cache.

    Monthly ZTL credited payments are not cash or services. Keep legacy
    evidence for exact sub-month selections not covered by the new source.
    No archive fallback if the live source itself is missing or invalid.
    """
    from datetime import date, timedelta
    from decimal import Decimal
    import logging
    import ident_ztl

    def require(ok):
        if not ok:
            raise ValueError("Invalid ZTL snapshot")

    def amount(value):
        require(isinstance(value, str))
        n = Decimal(value) * 100
        require(n.is_finite() and n == n.to_integral_value() and 0 <= n <= 9007199254740991)
        return int(n)

    def money(value):
        return value / 100 if value is not None else None

    try:
        snapshot = ident_ztl.read_latest()
        require(isinstance(snapshot, dict) and snapshot.get("dataset") == "ztl_paid_period_v1"
                and type(snapshot.get("sequence")) is int and snapshot["sequence"] >= 1
                and snapshot.get("coverage") in ("full_window", "partial_window"))
        months = snapshot["months"]
        require(isinstance(months, list) and bool(months))
        result, expected_start = [], None
        sums = [0, 0, 0, 0]
        for i, row in enumerate(months):
            start = date.fromisoformat(row["period_from"])
            end = date.fromisoformat(row["period_to_exclusive"])
            next_month = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
            require(start.day == 1 and start < end <= next_month
                    and (expected_start is None or start == expected_start)
                    and (i == len(months) - 1 or end == next_month))
            expected_start = end
            p, c = amount(row["patient_known_paid"]), amount(row["corporate_known_paid"])
            pu, cu = row["patient_unknown_units"], row["corporate_unknown_units"]
            require(type(pu) is int and type(cu) is int and pu >= 0 and cu >= 0)
            for k, n in zip(("patient_paid", "corporate_paid", "combined_paid"),
                            (None if pu else p, None if cu else c, None if pu or cu else p + c)):
                require(row[k] is None if n is None else amount(row[k]) == n)
            sums = [a + b for a, b in zip(sums, (p, c, pu, cu))]
            result.append({"from": start.isoformat(), "to": (end - timedelta(days=1)).isoformat(),
                           "source": "ztl_paid_period_v1", "paid": money(None if pu or cu else p + c),
                           "patientPaid": money(None if pu else p), "corporatePaid": money(None if cu else c),
                           "coverage": "partial_window" if pu or cu else "full_window"})
        p, c, pu, cu = sums
        totals = snapshot["totals"]
        require(amount(totals["patient_known_paid"]) == p and amount(totals["corporate_known_paid"]) == c
                and totals["patient_unknown_units"] == pu and totals["corporate_unknown_units"] == cu
                and snapshot["coverage"] == ("partial_window" if pu or cu else "full_window"))
        for k, n in zip(("patient_paid", "corporate_paid", "combined_paid"),
                        (None if pu else p, None if cu else c, None if pu or cu else p + c)):
            require(totals[k] is None if n is None else amount(totals[k]) == n)
        return [part for part in archive if part.get("source") != "ztl_paid_period_v1"] + result
    except Exception:
        # Do not log account/registration details or substitute stale totals.
        logging.getLogger(__name__).warning("ZTL automatic payments unavailable")
        return []


'''

def once(source,old,new):
    if source.count(old)!=1: raise ValueError('ANCHOR: '+old[:100])
    return source.replace(old,new,1)

def storage(source):
    source=once(source,'def _render_server_reports():\n',SOURCE+'def _render_server_reports():\n')
    source=once(source,'laboratoryPaidPeriods=lab_paid,','laboratoryPaidPeriods=_automatic_ztl_paid_periods(lab_paid),')
    source=once(source,'    html = _read_report_file("index.html")\n', '    html = _read_report_file("index.html")\n    html = html.replace("management-lab.js?v=", "management-lab.js?ztl=20261216-1&amp;v=", 1)\n    html = html.replace("period-view.js?v=", "period-view.js?ztl=20261216-1&amp;v=", 1)\n')
    source=once(source,'  LAB_PAID_PERIODS=Array.isArray(payload.laboratoryPaidPeriods)?payload.laboratoryPaidPeriods:[];','  LAB_PAID_PERIODS=Array.isArray(payload.laboratoryPaidPeriods)?payload.laboratoryPaidPeriods:[];\n  window.azManagementLab?.syncYears?.();')
    # Only the management response (the dashboard branch already has no-store).
    tree=ast.parse(source)
    targets=[n for n in ast.walk(tree) if isinstance(n,ast.Return) and isinstance(n.value,ast.Call)
             and isinstance(n.value.func,ast.Name) and n.value.func.id=='jsonify'
             and any(k.arg=='laboratoryPaidPeriods' for k in n.value.keywords)]
    if len(targets)!=1:raise ValueError('MANAGEMENT_RESPONSE_ANCHOR')
    target=targets[0];lines=source.splitlines(keepends=True)
    indent=' '*target.col_offset
    lines[target.lineno-1]=lines[target.lineno-1].replace('return jsonify(', 'response = jsonify(',1)
    lines[target.end_lineno:target.end_lineno]=[indent+'response.headers["Cache-Control"] = "no-store"\n',indent+'return response\n']
    source=''.join(lines)
    compile(source,'report_storage.py','exec');return source

def index(source):
    source=once(source,"  box.append(caption('Услуги по загруженным датам'),lower);", "  box.append(caption('Услуги по загруженным датам'),lower);\n  inputMetric(lg,'Оплаты пациентов','managementLabPatientPaid','money',true);\n  inputMetric(lg,'Корпоративные оплаты','managementLabCorporatePaid','money',true);")
    source=once(source,"['Paid','paid',money],['Services'", "['Paid','paid',(window.azManagementLab?.fmtPaid||money)],['PatientPaid','patientPaid',(window.azManagementLab?.fmtPaid||money)],['CorporatePaid','corporatePaid',(window.azManagementLab?.fmtPaid||money)],['Services'")
    source=once(source,"if(key==='paid'){const partial=window.azManagementLab?.partialPaid(lab);","if(key==='paid'){const caption=document.getElementById('managementLabPaidCaption');if(caption)caption.textContent=lab?.paidSource==='ztl_paid_period_v1'?'Оплаты — IDENT':'Оплаты';const partial=window.azManagementLab?.partialPaid(lab);")
    return source

def period(source):
    source=once(source,"metric('Выручка лаборатории','row-lab-money','paid',fmtMoney,true)","metric('Выручка лаборатории','row-lab-money','paid',model.fmtPaid,true)")
    source=once(source,'model.view(b.from,b.to),bounds:b','model.view(b.from,b.to,b.calendar===true),bounds:b')
    source=once(source,"      top.title=model.title('paid',pd.a,pd.bounds.from,pd.bounds.to);", "      top.title=model.title('paid',pd.a,pd.bounds.from,pd.bounds.to);\n      const coverage=model.paidCaption(pd.a);\n      if(coverage){const span=document.createElement('span');span.className='az-lab-comparison-label';span.textContent=coverage;top.appendChild(span);}")
    source=once(source,"    metric('Средний чек лаборатории','row-lab-money','avg',fmtMoney);", "    metric('Оплаты пациентов','row-lab-money','patientPaid',model.fmtPaid);\n    metric('Корпоративные оплаты','row-lab-money','corporatePaid',model.fmtPaid);\n    metric('Средний чек лаборатории','row-lab-money','avg',fmtMoney);")
    source=once(source,'addLaboratoryRows(tbody,pds.map(pd=>pd.bounds),cols)', 'addLaboratoryRows(tbody,pds.map(pd=>({...pd.bounds,calendar:true})),cols)')
    source=once(source,"addLaboratoryRows(tbody,months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target})),cols)","addLaboratoryRows(tbody,months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target,calendar:m.monthly===true})),cols)")
    return source

def model(source):
    source=once(source,"function calculate(paidPeriods,serviceDays,from,to){", "function calculate(paidPeriods,serviceDays,from,to,calendar=false){")
    source=once(source,"    const ranges=new Map(),days=new Map(),recovered=[];",'''    const ranges=new Map(),days=new Map(),recovered=[];
    const automatic=(paidPeriods||[]).filter(p=>p?.source==='ztl_paid_period_v1'&&validDate(p.from)&&validDate(p.to)&&p.from<=p.to).sort((a,b)=>a.from.localeCompare(b.from));
    // Calendar totals follow the ZTL source's actual dates, independently of
    // a stale manual/payer date. An explicit date selection remains exact.
    const calendarEnd=calendar?new Date(Date.parse(nextMonth(to.slice(0,7))+'-01T12:00:00Z')-86400000).toISOString().slice(0,10):to;
    const first=automatic[0]?.from,last=automatic[automatic.length-1]?.to;
    const autoFrom=calendar&&first&&first>from?first:from;
    const autoTo=calendar&&last&&last<calendarEnd?last:calendarEnd;
    let autoParts=null;
    if(autoFrom<=autoTo){
      const candidates=automatic.filter(p=>p.from>=autoFrom&&p.to<=autoTo);
      if(candidates.length&&candidates[0].from===autoFrom&&candidates[candidates.length-1].to===autoTo&&
        candidates.every((p,i)=>i===0||p.from===nextDay(candidates[i-1].to)))autoParts=candidates;
    }''')
    source=once(source,"    for(const part of paidPeriods||[]){\n", "    for(const part of paidPeriods||[]){\n      if(part?.source==='ztl_paid_period_v1')continue;\n")
    source=once(source,"    const paid=sumMoney(parts,'paid');", "    const paid=sumMoney(autoParts||parts,'paid');\n    const patientPaid=sumMoney(autoParts,'patientPaid'),corporatePaid=sumMoney(autoParts,'corporatePaid');")
    source=once(source,"    if(paid===null&&parts){", "    if(!autoParts&&paid===null&&parts){")
    source=once(source,"    if(paid===null&&knownPaid===null){", "    if(!autoParts&&paid===null&&knownPaid===null){")
    source=once(source,"    const avg=paid!==null&&ordersComplete&&orders>0?paid/orders:null;\n    const result={paid,services,orders,avg,loadedDays:loaded.length,expectedDays,ordersComplete};",'''    const aligned=!autoParts||(autoFrom===from&&autoTo===to);
    const avg=paid!==null&&ordersComplete&&orders>0&&aligned?paid/orders:null;
    const result={paid,services,orders,avg,patientPaid,corporatePaid,loadedDays:loaded.length,expectedDays,ordersComplete};
    if(autoParts)Object.assign(result,{paidSource:'ztl_paid_period_v1',paidFrom:autoFrom,paidTo:autoTo,paidAligned:aligned,
      paidClipped:autoFrom!==from||autoTo!==to||autoTo!==calendarEnd,paidStartClipped:autoFrom!==from,paidEndClipped:autoTo!==to||autoTo!==calendarEnd});''')
    source=once(source,"  function view(from,to){\n    return available()?calculate(LAB_PAID_PERIODS,LAB_SERVICE_DAYS,from,to):empty();\n  }",'''  function view(from,to,calendar=false){
    return available()?calculate(LAB_PAID_PERIODS,LAB_SERVICE_DAYS,from,to,calendar):empty();
  }
  function syncYears(){
    const select=typeof document!=='undefined'?document.getElementById('year'):null;
    if(!select||!available())return;
    const first=LAB_PAID_PERIODS.filter(p=>p?.source==='ztl_paid_period_v1').map(p=>p.from).sort()[0];
    if(!validDate(first))return;
    const existing=[...select.options].map(o=>+o.value).filter(Number.isInteger);
    if(!existing.length)return;
    const value=select.value;
    for(let y=Math.min(...existing)-1;y>=+first.slice(0,4);y--){const o=document.createElement('option');o.value=String(y);o.textContent=String(y);select.prepend(o)}
    select.value=value;
  }
  function fmtPaid(value){return value==null?'—':new Intl.NumberFormat('ru-RU',{minimumFractionDigits:Number.isInteger(value)?0:2,maximumFractionDigits:2}).format(value)+' ₽'}
  function paidCaption(value){
    if(!value?.paidClipped)return '';
    const fmt=d=>d.slice(8,10)+'.'+d.slice(5,7);
    return (value.paidStartClipped?'с '+fmt(value.paidFrom):'')+(value.paidStartClipped&&value.paidEndClipped?' ':'')+(value.paidEndClipped?'по '+fmt(value.paidTo):'');
  }''')
    source=once(source,"    if(key==='paid'){\n",'''    if(['paid','patientPaid','corporatePaid'].includes(key)&&value.paidSource==='ztl_paid_period_v1'){
      const label={paid:'Все оплаты ЗТЛ',patientPaid:'Оплаты пациентов ЗТЛ',corporatePaid:'Корпоративные оплаты ЗТЛ'}[key];
      return (value[key]===null?missing:'')+label+'. IDENT, автоматические данные. Фактический период: '+value.paidFrom+' — '+value.paidTo+'. Не касса.';
    }
    if(key==='patientPaid'||key==='corporatePaid')return missing+'Раздельных автоматических оплат за этот точный период нет. '+range;
    if(key==='paid'){
''')
    source=once(source,"    const reason=!value.ordersComplete?", "    const reason=value.paidAligned===false?'Периоды оплат и счетов не совпадают. ':!value.ordersComplete?")
    source=once(source,'const api={calculate,available,view,title,paidDisplay,partialPaid};','const api={calculate,available,view,title,paidDisplay,partialPaid,syncYears,paidCaption,fmtPaid};')
    return source

CHECK="import ast,copy,json,sqlite3,sys\nfrom pathlib import Path\nfrom decimal import Decimal as D\nimport report_storage as s,ident_ztl as z\n\ndef need(ok,msg):\n    if not ok:raise RuntimeError(msg)\nmode=sys.argv[1];p=json.load(sys.stdin)\nsource=p['source'];tree=ast.parse(source)\nnodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_automatic_ztl_paid_periods'];need(len(nodes)==1,'PROJECTION_MISSING')\nns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),'ztl_candidate','exec'),ns)\nproject=ns['_automatic_ztl_paid_periods']\nif mode=='post':\n    need(Path(s.__file__).read_text()==source,'LOADED_STORAGE_DRIFT');project=s._automatic_ztl_paid_periods\nlive=z.read_latest();need(live is not None and live['dataset']=='ztl_paid_period_v1' and len(live['months'])>=91,'ZTL_SOURCE_UNAVAILABLE')\nif live['sequence']==1:\n    need(live['coverage']=='full_window' and live['months'][0]['period_from']=='2019-06-01' and live['months'][-1]['period_to_exclusive']=='2026-12-17','ZTL_INITIAL_COVERAGE')\n    need([D(live['totals'][k]) for k in ('patient_paid','corporate_paid','combined_paid')]==[D('5867782.48'),D('2680050.00'),D('8547832.48')],'ZTL_INITIAL_CONTROL')\nwith sqlite3.connect(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True) as c:\n    c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')\n    view=s._build_management_view(c)\n    old=copy.deepcopy({k:view[k] for k in ('lab_paid','lab_days','paid_cash','downstream_rows')})\n    # Hold the exact received revision for comparison; no on-disk write or receiver change.\n    orig=z.read_latest;z.read_latest=lambda:live\n    try:out=project(view['lab_paid'])\n    finally:z.read_latest=orig\n    need(all(view[k]==v for k,v in old.items()),'CASH_OR_ARCHIVE_MUTATION')\n    auto=[r for r in out if r.get('source')=='ztl_paid_period_v1'];need(len(auto)==len(live['months']),'HISTORY_COUNT')\n    need([x for x in out if x.get('source')!='ztl_paid_period_v1']==old['lab_paid'],'ARCHIVE_CHANGED')\n    from datetime import date,timedelta\n    for a,b in zip(auto,live['months']):\n        need(a['from']==b['period_from'] and a['to']==(date.fromisoformat(b['period_to_exclusive'])-timedelta(days=1)).isoformat(),'PERIOD_MISMATCH')\n        for k,j in [('paid','combined_paid'),('patientPaid','patient_paid'),('corporatePaid','corporate_paid')]:\n            v=b[j];need(a[k] is None if v is None else D(str(a[k]))==D(v),'MONEY_MISMATCH '+a['from']+' '+k)\n    for key in ('patientPaid','corporatePaid','paid'):\n        sourcekey={'patientPaid':'patient_paid','corporatePaid':'corporate_paid','paid':'combined_paid'}[key];want=live['totals'][sourcekey]\n        if want is not None:need(sum(D(str(a[key])) for a in auto)==D(want),'TOTAL_MISMATCH '+key)\n    print('ZTL_'+mode.upper()+'_SOURCE=PASS; SEQUENCE='+str(live['sequence'])+'; MONTHS='+str(len(auto))+'; COVERAGE='+live['coverage'],flush=True)\n    print('ZTL_PERIOD='+auto[0]['from']+'..'+auto[-1]['to']+'; TOTALS='+json.dumps({k:live['totals'][k] for k in ('patient_paid','corporate_paid','combined_paid')},ensure_ascii=False),flush=True)\n    print('ZTL_LATEST='+json.dumps(auto[-1],ensure_ascii=False),flush=True)\n    print('ZTL_'+mode.upper()+'=PASS; CASH_SERVICES_ARCHIVE=UNCHANGED; DB_READ_ONLY=PASS',flush=True)\n"
# Installation runner. Execute only after owner authorizes this exact report scope.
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
def check(mode,source):
    env,uid,gid,groups=procenv();sp.run([str(V),'-B','-c',CHECK,mode],input=json.dumps({'source':source.decode()}),text=True,cwd=R,env=env,user=uid,group=gid,extra_groups=groups,check=True,timeout=300)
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
def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST');req(R.resolve()==R and SITE.resolve()==SITE and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT');req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-ztl-report-consumer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    denied=health();old={p:read(p) for p in (S,M,P,I,Z,*PROTECTED)}
    req(old[S].count(ANCHOR+HOOK)==1 and blob(old[S].replace(ANCHOR+HOOK,ANCHOR,1))==OLD_STORAGE,'EXACT_STORAGE_BASE_CHANGED '+blob(old[S]))
    req(hashlib.sha256(old[Z]).hexdigest()==ZSHA,'IDENT_ZTL_BASE_CHANGED')
    for p,h in {**PROTECTED,**EXPECTED}.items():req(blob(old[p])==h,'EXACT_BASE_CHANGED '+str(p)+' '+blob(old[p]))
    new={p:fn(old[p].decode()).encode() for p,fn in [(S,storage),(M,model),(P,period),(I,index)]}
    for p,b in new.items():print('CANDIDATE',p.name,blob(b),flush=True)
    node=shutil.which('node')
    if node:
        for p in (M,P):sp.run([node,'--check','-'],input=new[p],check=True,timeout=30)
    check('pre',new[S]);req(all(read(p)==b for p,b in old.items()),'LIVE_DRIFT')
    meta={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in new}
    parent=Path('/var/backups/az-baze');req(parent.is_dir() and parent.resolve()==parent,'BACKUP_ROOT');backup=Path(tempfile.mkdtemp(prefix='ztl-report-consumer-',dir=parent))
    for p in new:
        t=backup/p.name;t.write_bytes(old[p]);t.chmod(0o600);req(t.read_bytes()==old[p],'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True);attempted=[]
    def interrupted(signum,frame):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    try:
        svc('stop');req(all(read(p)==b for p,b in old.items()),'LIVE_DRIFT_AFTER_STOP')
        for p,b in new.items():attempted.append(p);replace(p,b,meta[p]);req(read(p)==b,'INSTALL_READBACK '+str(p))
        svc('start');health(denied);check('post',new[S]);req(all(read(p)==new.get(p,b) for p,b in old.items()),'DEPENDENCY_OR_TARGET_DRIFT')
        print('AZ_ZTL_REPORT_CONSUMER=PASS; RUNTIME_FILES=4; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_SQL_RIGHTS=UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for p in reversed(attempted):replace(p,old[p],meta[p]);req(read(p)==old[p],'ROLLBACK_READBACK '+str(p))
        svc('start');health(denied);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
