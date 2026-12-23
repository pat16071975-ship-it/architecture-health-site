#!/usr/bin/env python3
"""One read-only management metric, from existing posted retail service lines."""
import ast,copy,fcntl,grp,hashlib,http.client,json,os,pwd,stat,subprocess as sp,tempfile,time
from pathlib import Path
R=Path('/opt/az-baze-auth'); SITE=Path('/var/www/az-baze.ru/reports'); U='az-baze-auth.service'; V=R/'venv/bin/python'
EXPECTED={R/'ident_az_reports.py':'cbf00efb46b347fc581ae60d6e5665bf94fd3ef7b741c9745bcee906243e01a3',SITE/'management-ident-daily.js':'9f05ce4bf8157ceaecc8b2fe8416407d5b5394381269f234ea92a176736c44fe',SITE/'period-view.js':'132a599ba3a4dd7e668d23f14067a91415f34ee76a6a526d6c539ccf6612d18e',SITE/'index.html':'819d6890f207932921e01fcb6e2f40b48f0916602bde4478a8c662a07edb3aea'}
EXPECTED[R/'report_storage.py']='5d499acbf6315e2f29e848f4eaf402b28b1c1e85cc68c48af6a23f856c984dc7'
PROTECTED={R/'report_view_cache.py':'8ad9c2f48035ca8cf6f051720e39d94a2eb803164176bb82b5abdd0f72c4f778'}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def function(s,n):
    nodes=[x for x in ast.parse(s).body if isinstance(x,ast.FunctionDef) and x.name==n];need(len(nodes)==1,'FUNCTION '+n);return nodes[0]
RETAIL_PROJECTION=r'''def project_retail_core(c, store, policy):
    """Independent MTD retail accruals for all received service months."""
    sid=registered_stream(store,"service_lines_v1")
    if sid is None:return []
    today=datetime.now(store.reg.zone).date()
    heads=c.execute("SELECT h.day,h.full_snapshot_id,s.observed_at FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id WHERE h.stream_id=? AND h.invalidated=0 AND h.full_snapshot_id=h.latest_snapshot_id AND s.coverage='full_window' AND s.applied_at IS NOT NULL AND h.day<=? ORDER BY h.day",(sid,today.isoformat())).fetchall()
    days={}
    for day,snap,observed in heads:
        day_date=date.fromisoformat(day)
        obs=datetime.fromisoformat(observed.replace('Z','+00:00')).astimezone(store.reg.zone).date()
        if obs<day_date or (day_date<today and obs==day_date):continue
        days[day]=(snap,observed)
    amounts={};ids={};invalid=set()
    for day,(snap,observed) in days.items():
        value=0
        for raw, in c.execute("SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? AND day=? AND json_extract(row_json,'$.data.line_kind')='retail' ORDER BY external_id",(sid,snap,day)):
            try:
                row=json.loads(raw);d=row['data'];rid=row['external_id']
                v2.need(row['operation']=='upsert' and d['report_date']==day and d['status']=='posted' and isinstance(rid,str) and bool(rid),'RETAIL_EVIDENCE')
                if rid in ids:invalid.update((day,ids[rid]))
                else:ids[rid]=day
                value+=v2.money(d['billed_amount'],10)
            except (v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):invalid.add(day)
        amounts[day]=value
    output=[]
    for month in sorted({day[:7] for day in days}):
        cursor=date.fromisoformat(month+"-01");total=0
        while cursor.strftime('%Y-%m')==month and cursor.isoformat() in days and cursor.isoformat() not in invalid:
            day=cursor.isoformat();snap,observed=days[day];total+=amounts[day]
            cents,remainder=divmod(total,10**8)
            value=cents/100 if remainder==0 and abs(cents)<=9007199254740991 else None
            output.append({'date':day,'retailBilled':value,'observed_at':observed})
            cursor+=timedelta(days=1)
    return output
'''
def patch_reports(s):
    n=function(s,'project');lines=s.splitlines(True);t=''.join(lines[n.lineno-1:n.end_lineno])
    a='                    metadata["billed_core_reason"]="BILLED_PROJECTION_UNAVAILABLE"'
    t=once(t,a,a+'''
                try:
                    metadata["retail_core_days"]=project_retail_core(c,store,{})
                except (OSError,sqlite3.Error,v2.Rejected,ValueError,TypeError,KeyError,ArithmeticError):
                    metadata["retail_core_days"]=[]
                    metadata["retail_core_reason"]="RETAIL_PROJECTION_UNAVAILABLE"''')
    out=''.join(lines[:n.lineno-1])+t+''.join(lines[n.end_lineno:]);out=out.rstrip()+'\n\n'+RETAIL_PROJECTION+'\n';compile(out,'ident_az_reports.py','exec')
    def other(src):return [ast.dump(x) for x in ast.parse(src).body if not isinstance(x,ast.FunctionDef) or x.name not in ('project','project_retail_core')]
    need(other(s)==other(out),'OTHER_BACKEND_CODE_CHANGED');return out

def patch_storage(s):
    n=function(s,'_management_ident_projection');lines=s.splitlines(True);t=''.join(lines[n.lineno-1:n.end_lineno]);t=once(t,'"cash_core_days", "billed_core_days", "completed_visit_days"','"cash_core_days", "billed_core_days", "completed_visit_days", "retail_core_days"')
    return ''.join(lines[:n.lineno-1])+t+''.join(lines[n.end_lineno:])

def patch_daily(s):
    a='  const cashFields='
    s=once(s,a,'  let retailDays=new Map();\n'+a)
    a='    if(Array.isArray(integration?.billed_core_days)){' 
    s=once(s,a,'''    retailDays=new Map();
    if(Array.isArray(integration?.retail_core_days)){
      const seen=new Set(),dupes=new Set();
      for(const row of integration.retail_core_days){
        if(!validDate(row?.date))continue;
        if(seen.has(row.date)){dupes.add(row.date);continue;}
        seen.add(row.date);
        const cents=retailCents(row.retailBilled);
        if(cents!==null)retailDays.set(row.date,Object.freeze({date:row.date,retailBilled:cents/100}));
      }
      for(const date of dupes)retailDays.delete(date);
    }
'''+a)
    a='  const api={configure,day,'
    s=once(s,a,'''  function retailCents(v){
    if(typeof v!=='number'||!Number.isFinite(v))return null;
    const cents=Math.round(v*100);
    return Number.isSafeInteger(cents)&&Math.abs(v*100-cents)<0.0001?cents:null;
  }
  function retail(date){return retailDays.get(date)||null}
  function retailToday(){
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Novosibirsk',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    const get=k=>parts.find(p=>p.type===k)?.value||'';return get('year')+'-'+get('month')+'-'+get('day');
  }
  function periodRetail(from,to,today=retailToday()){
    if(!validDate(from)||!validDate(to)||!validDate(today)||from.slice(8)!=='01'||from>to)return null;
    const limit=to<today?to:today;if(from>limit)return null;
    let cursor=new Date(from+'T12:00:00Z'),total=0;const dates=[];
    while(cursor.toISOString().slice(0,10)<=limit){
      const month=cursor.toISOString().slice(0,7);cursor.setUTCMonth(cursor.getUTCMonth()+1);
      const stop=new Date(cursor.getTime()-86400000).toISOString().slice(0,10),cut=stop<limit?stop:limit;
      let row=retail(cut);
      if(!row&&cut===today){const newest=[...retailDays.keys()].filter(d=>d.slice(0,7)===month&&d<=cut).sort().pop();row=newest?retail(newest):null;}
      if(!row)return null;
      const cents=retailCents(row.retailBilled);if(cents===null||!Number.isSafeInteger(total+cents))return null;
      total+=cents;dates.push(row.date);
    }
    return dates.length?{value:total/100,dates}:null;
  }
  const api={retail,periodRetail,configure,day,''')
    return s

def patch_period(s):
    a='  function addLaboratoryRows(tbody,bounds,cols){'
    helper='''  function addRetailRow(tbody,columns,period){
    const model=window.azManagementIdentDaily;
    const selected=columns.map(x=>period?model?.periodRetail?.(x.bounds.from,x.bounds.to):model?.retail?.(x.billed?.date??x.target));
    const row=addMetric(tbody,'Сопутствующие товары','row-general',columns.map((x,i)=>({...x,retailSelected:selected[i]})),(_a,_rows,x)=>period?x.retailSelected?.value??null:x.retailSelected?.retailBilled??null,fmtMoney,false,'retailBilled',true);
    row.dataset.managementRetail='billed';
    const caption=document.createElement('span');caption.className='az-lab-comparison-label';caption.textContent='Начислено';row.cells[0].appendChild(caption);
    selected.forEach((v,i)=>{row.cells[i+1].title=v==null?'Нет подтверждённых начислений по выбранному периоду':'Начисления за сопутствующие товары, на '+(period?v.dates.join(', '):v.date);});
    return row;
  }
'''
    s=once(s,a,helper+a)
    p='    if(window.azManagementLab?.available())addLaboratoryRows(tbody,pds.map(pd=>({...pd.bounds,calendar:true})),cols);else{'
    q="    if(window.azManagementLab?.available())addLaboratoryRows(tbody,months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target,calendar:m.monthly===true})),cols);else{"
    s=once(s,p,'    addRetailRow(tbody,pds,true);\n'+p);s=once(s,q,'    addRetailRow(tbody,months,false);\n'+q);return s

def patch_index(s):
    s=once(s,'management-ident-daily.js?v=20261219-cash-known-r5','management-ident-daily.js?v=20261223-retail-r2')
    s=once(s,'period-view.js?v=20261221-company-transfer-r4','period-view.js?v=20261223-retail-r2')
    a='    <div class="section lab"><h2>Лаборатория</h2><div id="labGrid" class="grid"></div></div>'
    s=once(s,a,'''    <div class="section general" style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 12px"><strong>Сопутствующие товары <small style="font-weight:400">· начислено</small></strong><strong id="managementRetailBilled" style="white-space:nowrap">—</strong></div>
'''+a)
    a="if(typeof LAB_PAID_PERIODS!=='undefined'){\n  const from=r.date.slice"
    s=once(s,a,'''{
  const retail=document.getElementById('managementRetailBilled'),value=window.azManagementIdentDaily?.retail?.(r.date)?.retailBilled;
  if(retail){retail.textContent=value==null?'—':money(value);retail.title=value==null?'Нет подтверждённых начислений':'Начисления за сопутствующие товары, включены в выставленные счета';}
}
'''+a)
    return s

WORKER=r''' 
import ast,contextlib,copy,json,sqlite3,sys,os
from pathlib import Path
from decimal import Decimal as D
from datetime import date,timedelta
root=Path(sys.argv[1]);mode=sys.argv[2]
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r,ident_az_v2 as v,doctor_economics as d,provider_resolution
assert str(Path(r.__file__).resolve())=='/opt/az-baze-auth/ident_az_reports.py'
original=(r.project,getattr(r,'project_retail_core',None),s._management_ident_projection)
def load(tag):
    for module,file,names in ((r,'ident_az_reports.py',{'project'}|({'project_retail_core'} if tag=='new' else set())),(s,'report_storage.py',{'_management_ident_projection'})):
        path=root/tag/file;nodes=[n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names];assert {n.name for n in nodes}==names
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),module.__dict__)
def vals(view):return (view.get('ident_status') or {}).get('retail_core_days',[])
def strip(view):
    x=copy.deepcopy(view);x['ident_status'].pop('retail_core_days',None);x['ident_status'].pop('retail_core_reason',None);return x
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    # The unmodified, imported runtime is verified by its actual result, not
    # by comparing bytecode from different compilation contexts.
    if mode=='post':
        assert callable(original[1]),'RUNTIME_RETAIL_FUNCTION_MISSING'
        actual=s._build_management_view(c);actual_public=s._management_ident_projection(actual['ident_status'],False)
    load('old');before=s._build_management_view(c)
    load('new');after=s._build_management_view(c)
    assert vals(after),'RETAIL_PROJECTION_UNAVAILABLE'
    assert before==strip(after),'OTHER_REPORT_VALUES_CHANGED'
    assert s._management_ident_projection(after['ident_status'],False)['retail_core_days']==vals(after),'RETAIL_NOT_AVAILABLE_TO_EXISTING_REPORT_VIEWERS'
    view={x['date']:x['retailBilled'] for x in vals(after)};assert len(view)==len(vals(after)),'DUPLICATE_RETAIL_DAYS'
    store=v.configured_store();assert store
    sid=r.registered_stream(store,'service_lines_v1');assert sid
    seen=set();sum_months=D(0);monthly=[];missing=[]
    with store.connect() as sc:
        sc.execute('BEGIN');assert sc.execute('PRAGMA query_only').fetchone()[0]==1
        for m in range(1,13):
            first=date(2026,m,1);stop=date(2026,m+1,1) if m<12 else date(2026,12,23)
            days=[(first+timedelta(days=i)).isoformat() for i in range((stop-first).days)]
            exact=d.exact_days(sc,sid,first,stop);total=D(0);n=0;bad=[];all_amount=D(0)
            for day in days:
                if day not in exact:bad.append(day);continue
                for row in d.rows_for(sc,sid,exact[day],day):
                    y=row['data'];assert y['status']=='posted' and y['report_date']==day and row['operation']=='upsert','BAD_SOURCE'
                    all_amount+=D(y['billed_amount'])
                    if y['line_kind']=='retail':
                        assert row['external_id'] not in seen,'DUPLICATE_RETAIL_SOURCE_ROW';seen.add(row['external_id']);total+=D(y['billed_amount']);n+=1
                if not bad:assert day in view and view[day] is not None and D(str(view[day]))==total,('RETAIL_DAY_MISMATCH',day)
            row={'month':first.strftime('%Y-%m'),'through':days[-1],'expected_days':len(days),'confirmed_days':len(exact),'retail':str(total),'rows':n,'report':view.get(days[-1]),'missing':bad,'all_posted':str(all_amount)}
            print('RETAIL_MONTH='+json.dumps(row,ensure_ascii=False),flush=True);monthly.append(row);missing.extend(bad);sum_months+=total
        assert not missing,('HISTORICAL_SOURCE_NOT_COMPLETE',missing)
        assert D(str(monthly[-1]['retail']))==D('9500') and D(monthly[-1]['all_posted'])==D(7010451),'DECEMBER_REFERENCE_CHANGED'
    print('RETAIL_YEAR='+json.dumps({'from':'2026-01-01','through':'2026-12-22','months':len(monthly),'total':str(sum_months),'rows':len(seen),'duplicates':0,'all_daily_amounts_match':True,'existing_report_values_exact':True},ensure_ascii=False),flush=True)
    if mode=='post':
        assert actual==after and actual_public['retail_core_days']==vals(after),'RUNTIME_OUTPUT_MISMATCH'
        r.project,r.project_retail_core,s._management_ident_projection=original
        c.rollback()
        assert str(Path(r.__file__).resolve()) in s._view_cache_inputs(),'CACHE_INPUT_MISSING'
        cached=s.read_management_view(c)
        assert vals(cached)==vals(after),'CACHE_RETAIL_MISMATCH'
        assert c.execute('PRAGMA query_only').fetchone()[0]==1
print('RETAIL_'+mode.upper()+'=PASS; EXISTING_REPORT_VALUES_EXACT; 12_MONTHS_VERIFIED; NO_DB_WRITES; EXISTING_VIEWERS',flush=True)
''' 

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
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    den=health();env,identity=context()
    old={p:read(p) for p in EXPECTED};protected={p:read(p) for p in PROTECTED}
    for p,b in {**old,**protected}.items():need(sha(b)==(EXPECTED|PROTECTED)[p],'EXACT_SOURCE_CHANGED '+p.name+' '+sha(b))
    patches={R/'ident_az_reports.py':patch_reports,R/'report_storage.py':patch_storage,SITE/'management-ident-daily.js':patch_daily,SITE/'period-view.js':patch_period,SITE/'index.html':patch_index}
    new={p:f(old[p].decode()).encode() for p,f in patches.items()}
    with tempfile.TemporaryDirectory(prefix='az-retail-check-') as name:
        stage=Path(name);os.chown(stage,0,identity['group']);os.chmod(stage,0o750)
        for tag,files in [('old',old),('new',new)]:
            folder=stage/tag;folder.mkdir(mode=0o755);os.chmod(folder,0o755)
            for p,b in files.items():q=folder/p.name;q.write_bytes(b);os.chmod(q,0o644)
        def run(mode):sp.run([str(V),'-B','-c',WORKER,str(stage),mode],cwd=R,env=env,check=True,timeout=600,**identity)
        run('verify')
        print('AZ_RETAIL_PREFLIGHT=PASS; NO_PRODUCTION_WRITES; JS_EXACT_ANCHORS; NODE_NOT_REQUIRED_ON_HOST',flush=True)
        if input('Установить строку «Сопутствующие товары»? (ДА/нет): ').strip().casefold()!='да':print('INSTALL_CANCELLED');return
        for p,b in {**old,**protected}.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        backup=Path(tempfile.mkdtemp(prefix='management-retail-r2-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
        met={p:meta(p) for p in old}
        for p,b in old.items():(backup/p.name).write_bytes(b)
        print('BACKUP='+str(backup),flush=True)
        touched=False
        try:
            svc('stop');touched=True
            for p,b in new.items():put(p,b,met[p])
            svc('start');health(den)
            for p,b in {**new,**protected}.items():need(read(p)==b,'RUNTIME_CHANGED '+p.name)
            run('post')
        except BaseException:
            if touched:
                svc('stop')
                for p,b in old.items():put(p,b,met[p])
                svc('start');health(den);print('ROLLBACK=PASS',flush=True)
            raise
    for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b))
    print('AZ_MANAGEMENT_RETAIL_R2=PASS; ONE_ROW; ALL_PERIODS; DEC22=9500; BILLED_CASH_PAID_DOCTOR_TOTALS_EXISTING_RIGHTS_SQL_IDENT_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED')
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
