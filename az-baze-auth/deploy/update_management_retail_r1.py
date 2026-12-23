#!/usr/bin/env python3
"""One read-only management metric, from existing posted retail service lines."""
import ast,copy,fcntl,grp,hashlib,http.client,json,os,pwd,stat,subprocess as sp,tempfile,time
from pathlib import Path
R=Path('/opt/az-baze-auth'); SITE=Path('/var/www/az-baze.ru/reports'); U='az-baze-auth.service'; V=R/'venv/bin/python'
EXPECTED={R/'ident_az_reports.py':'cbf00efb46b347fc581ae60d6e5665bf94fd3ef7b741c9745bcee906243e01a3',SITE/'management-ident-daily.js':'9f05ce4bf8157ceaecc8b2fe8416407d5b5394381269f234ea92a176736c44fe',SITE/'period-view.js':'132a599ba3a4dd7e668d23f14067a91415f34ee76a6a526d6c539ccf6612d18e',SITE/'index.html':'819d6890f207932921e01fcb6e2f40b48f0916602bde4478a8c662a07edb3aea'}
PROTECTED={R/'report_storage.py':'5d499acbf6315e2f29e848f4eaf402b28b1c1e85cc68c48af6a23f856c984dc7',R/'report_view_cache.py':'8ad9c2f48035ca8cf6f051720e39d94a2eb803164176bb82b5abdd0f72c4f778'}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def function(s,n):
    nodes=[x for x in ast.parse(s).body if isinstance(x,ast.FunctionDef) and x.name==n];need(len(nodes)==1,'FUNCTION '+n);return nodes[0]
def patch_reports(s):
    n=function(s,'project_billed_core');lines=s.splitlines(True);t=''.join(lines[n.lineno-1:n.end_lineno]);old=t
    t=once(t,'        total=0\n        for row in rows:', '        total=0\n        retail=0\n        for row in rows:')
    t=once(t,'            total+=v2.money(d["billed_amount"],10)\n        days[day]=(total,observed)', '            value=v2.money(d["billed_amount"],10)\n            total+=value\n            if d.get("line_kind")=="retail":\n                retail+=value\n        days[day]=(total,observed,retail)')
    t=once(t,'        total=0\n        while cursor.isoformat() in days:', '        total=0\n        retail_total=0\n        while cursor.isoformat() in days:')
    t=once(t,'            amount,observed=days[day]\n            total+=amount','            amount,observed,retail=days[day]\n            total+=amount\n            retail_total+=retail')
    t=once(t,'                output.append({"date":day,"billedTotal":cents/100,"observed_at":observed})','''                # IDENT money has scale 10. A fractional/oversized retail subtotal
                # must not suppress the existing billedTotal or any other metric.
                retail_cents,retail_remainder=divmod(retail_total,10**8)
                retail_value=retail_cents/100 if retail_remainder==0 and abs(retail_cents)<=9007199254740991 else None
                output.append({"date":day,"billedTotal":cents/100,"observed_at":observed,"retailBilled":retail_value})''')
    out=''.join(lines[:n.lineno-1])+t+''.join(lines[n.end_lineno:]);compile(out,'ident_az_reports.py','exec')
    def other(src):return [ast.dump(x) for x in ast.parse(src).body if not isinstance(x,ast.FunctionDef) or x.name!='project_billed_core']
    need(other(s)==other(out),'OTHER_BACKEND_CODE_CHANGED');return out

def patch_daily(s):
    # Preserve the existing billed map and its validation; retail is optional.
    a='        billedDays.set(row.date,Object.freeze({date:row.date,billedTotal:cents/100}));'
    b='''        const retail=retailCents(row.retailBilled);
        billedDays.set(row.date,Object.freeze({date:row.date,billedTotal:cents/100,retailBilled:retail===null?null:retail/100}));'''
    s=once(s,a,b)
    a='  function periodBilled(rows,from,to){'
    s=once(s,a,'''  function retailCents(v){
    if(typeof v!=='number'||!Number.isFinite(v))return null;
    const cents=Math.round(v*100);
    return Number.isSafeInteger(cents)&&Math.abs(v*100-cents)<0.0001?cents:null;
  }
'''+a)
    # Edit only this existing function's body; preserve its selection/total logic.
    start=s.index(a);end=s.index('\n  function ',start+len(a));t=s[start:end]
    t=once(t,'    let total=0,used=false;','    let total=0,retailTotal=0,used=false;')
    t=once(t,'      const n=moneyCents(source.billedTotal);','''      const retail=auto?retailCents(source.retailBilled):null;
      retailTotal=retailTotal===null||retail===null?null:retailTotal+retail;
      if(retailTotal!==null&&!Number.isSafeInteger(retailTotal))retailTotal=null;
      const n=moneyCents(source.billedTotal);''')
    t=once(t,'    return used?{value:total===null?null:total/100,dates}:null;','    return used?{value:total===null?null:total/100,dates,retailValue:retailTotal===null?null:retailTotal/100}:null;')
    return s[:start]+t+s[end:]

def patch_period(s):
    a='  function addLaboratoryRows(tbody,bounds,cols){'
    helper='''  function addRetailRow(tbody,columns,period){
    const row=addMetric(tbody,'Сопутствующие товары','row-general',columns,(_a,_rows,x)=>period?x.billedPeriod?.retailValue??null:x.billed?.retailBilled??null,fmtMoney,false,'retailBilled',true);
    row.dataset.managementRetail='billed';
    const caption=document.createElement('span');caption.className='az-lab-comparison-label';caption.textContent='Начислено';row.cells[0].appendChild(caption);
    columns.forEach((c,i)=>{
      const v=period?c.billedPeriod?.retailValue:c.billed?.retailBilled;
      const dates=period?c.billedPeriod?.dates:[c.billed?.date];
      row.cells[i+1].title=v==null?'Нет подтверждённых начислений по выбранному периоду':'Начисления за сопутствующие товары (включены в выставленные счета), на '+dates.filter(Boolean).join(', ');
    });
    return row;
  }
'''
    s=once(s,a,helper+a)
    # Exact anchors captured from live vdska. The earlier reference has the same
    # renderer with different calendar flags; no other UI lines are changed.
    p='    if(window.azManagementLab?.available())addLaboratoryRows(tbody,pds.map(pd=>({...pd.bounds,calendar:true})),cols);else{'
    q="    if(window.azManagementLab?.available())addLaboratoryRows(tbody,months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target,calendar:m.monthly===true})),cols);else{"
    s=once(s,p,'    addRetailRow(tbody,pds,true);\n'+p)
    s=once(s,q,'    addRetailRow(tbody,months,false);\n'+q)
    return s

def patch_index(s):
    s=once(s,'management-ident-daily.js?v=20261219-cash-known-r5','management-ident-daily.js?v=20261223-retail-r1')
    s=once(s,'period-view.js?v=20261221-company-transfer-r4','period-view.js?v=20261223-retail-r1')
    a='    <div class="section lab"><h2>Лаборатория</h2><div id="labGrid" class="grid"></div></div>'
    s=once(s,a,'''    <div class="section general" style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 12px"><strong>Сопутствующие товары <small style="font-weight:400">· начислено</small></strong><strong id="managementRetailBilled" style="white-space:nowrap">—</strong></div>
'''+a)
    a="if(typeof LAB_PAID_PERIODS!=='undefined'){\n  const from=r.date.slice"
    s=once(s,a,'''{
  const retail=document.getElementById('managementRetailBilled'),value=window.azManagementIdentDaily?.billed?.(r.date)?.retailBilled;
  if(retail){retail.textContent=value==null?'—':money(value);retail.title=value==null?'Нет подтверждённых начислений':'Начисления за сопутствующие товары, включены в выставленные счета';}
}
'''+a)
    return s

WORKER=r'''
import ast,contextlib,copy,json,sqlite3,sys,os
from pathlib import Path
from decimal import Decimal as D
from datetime import date
root=Path(sys.argv[1]);mode=sys.argv[2]
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r,ident_az_v2 as v,doctor_economics as d,provider_resolution
assert str(Path(r.__file__).resolve())=='/opt/az-baze-auth/ident_az_reports.py'
original=r.project_billed_core
def load(tag):
    path=root/tag/'ident_az_reports.py';nodes=[n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='project_billed_core'];assert len(nodes)==1
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),r.__dict__)
def old_values(x):return [{k:v for k,v in z.items() if k!='retailBilled'} for z in x]
def vals(view):return (view.get('ident_status') or {}).get('billed_core_days',[])
def strip(view):
    x=copy.deepcopy(view)
    x['ident_status']['billed_core_days']=old_values(vals(x));return x
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    maps,ignored=s._management_doctor_provider_mappings(c)
    store=v.configured_store();assert store
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
    with store.connect() as sc:
        sc.execute('BEGIN');assert sc.execute('PRAGMA query_only').fetchone()[0]==1
        load('old');a=r.project_billed_core(sc,store,policy)
        load('new');b=r.project_billed_core(sc,store,policy)
        assert a==old_values(b),'BILLED_TOTAL_CHANGED'
        assert b and len({x['date'] for x in b})==len(b),'DUPLICATE_BILLED_DAYS'
        dec=next(x for x in b if x['date']=='2026-12-22')
        sid=r.registered_stream(store,'service_lines_v1');assert sid
        exact=d.exact_days(sc,sid,date(2026,12,1),date(2026,12,23));assert len(exact)==22
        total=D(0);count=0;seen=set()
        for day,snap in exact.items():
            for x in d.rows_for(sc,sid,snap,day):
                y=x['data'];assert x['external_id'] not in seen;seen.add(x['external_id'])
                if y['status']=='posted' and y['line_kind']=='retail':total+=D(y['billed_amount']);count+=1
        assert D(str(dec['retailBilled']))==total==D('9500') and D(str(dec['billedTotal']))==D('7010451'),'DECEMBER_REFERENCE_CHANGED'
        print('RETAIL_SOURCE='+json.dumps({'from':'2026-12-01','to':'2026-12-22','retail':str(total),'rows':count,'billed':dec['billedTotal'],'automatic_days':len(b),'retail_known_days':sum(x['retailBilled'] is not None for x in b)},ensure_ascii=False),flush=True)
    load('old');before=s._build_management_view(c)
    load('new');after=s._build_management_view(c)
    assert vals(before)==old_values(vals(after)) and vals(after),'REPORT_BILLED_CHANGED'
    assert before==strip(after),'OTHER_REPORT_VALUES_CHANGED'
    public=s._management_ident_projection(after['ident_status'],False);assert public['billed_core_days']==vals(after),'RETAIL_NOT_AVAILABLE_TO_EXISTING_REPORT_VIEWERS'
    assert next(x for x in vals(after) if x['date']=='2026-12-22')['retailBilled']==9500,'REPORT_RETAIL_MISMATCH'
    if mode=='post':
        assert original.__code__.co_code==r.project_billed_core.__code__.co_code,'RUNTIME_FUNCTION_MISMATCH'
        c.rollback()
        # The existing normal cache key includes ident_az_reports.py. The only
        # permissible cache publication is the normal derived view, not a DB write.
        assert str(Path(r.__file__).resolve()) in s._view_cache_inputs(),'CACHE_INPUT_MISSING'
        cached=s.read_management_view(c)
        assert next(x for x in vals(cached) if x['date']=='2026-12-22')['retailBilled']==9500,'CACHE_RETAIL_MISMATCH'
        assert not c.execute('PRAGMA query_only').fetchone()[0]==0
print('RETAIL_'+mode.upper()+'=PASS; EXISTING_REPORT_VALUES_EXACT; NO_DB_WRITES; EXISTING_VIEWERS',flush=True)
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
    patches={R/'ident_az_reports.py':patch_reports,SITE/'management-ident-daily.js':patch_daily,SITE/'period-view.js':patch_period,SITE/'index.html':patch_index}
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
        backup=Path(tempfile.mkdtemp(prefix='management-retail-r1-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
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
    print('AZ_MANAGEMENT_RETAIL_R1=PASS; ONE_ROW; ALL_PERIODS; DEC22=9500; BILLED_CASH_PAID_DOCTOR_TOTALS_EXISTING_RIGHTS_SQL_IDENT_UNCHANGED; SERVICE_ACTIVE; ANONYMOUS_DENIED')
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
