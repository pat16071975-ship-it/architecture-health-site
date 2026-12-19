import base64,zlib
"""SOURCE-ONLY: prepare a bounded preservation fix without changing source rules."""
import ast
def replace_once(s,a,b):
    if s.count(a)!=1:raise RuntimeError('EXACT_ANCHOR_CHANGED: '+a[:90])
    return s.replace(a,b,1)
def alter(s,name,f):
    nodes=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise RuntimeError('FUNCTION: '+name)
    n=nodes[0];lines=s.splitlines(keepends=True)
    return ''.join(lines[:n.lineno-1])+f(''.join(lines[n.lineno-1:n.end_lineno]))+''.join(lines[n.end_lineno:])
SELECT=r'''    today=(now or datetime.now(timezone.utc)).astimezone(store.reg.zone).date()
    fulls={}
    start=policy["activate_from"][:7]+"-01"
    # A partial *window* must never erase the independently applied full
    # snapshots of its individual non-invalidated dates. The receiver
    # deliberately stores both heads; do not promote the partial window.
    heads={str(h[0]):h for h in c.execute(
        """SELECT h.day,h.full_snapshot_id,h.latest_snapshot_id,h.invalidated,
                  s.coverage,s.applied_at
           FROM day_heads h LEFT JOIN snapshots s ON s.stream_id=h.stream_id
                                             AND s.snapshot_id=h.full_snapshot_id
           WHERE h.stream_id=? AND h.day>=? AND h.day<=? ORDER BY h.day""",
        (sid,start,today.isoformat()))}
    retained=set()
    rejected={}
    for day,h in heads.items():
        if h[3]:
            rejected[day]="invalidated_full"
            continue
        if h[1] is not None and h[4]==v2.FULL and h[5] is not None:
            rows=[json.loads(raw) for raw, in c.execute(
                "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? "
                "AND day=? ORDER BY external_id",(sid,h[1],day))]
            fulls[day]=rows
            if h[1]!=h[2]:retained.add(day)
        else:
            rejected[day]="no_applied_full"
    # Today's independently controlled observation is permitted by the
    # existing current-day rule. No historical partial rows are promoted.
    for day,coverage,observed,applied,rows in v2.finished_fact_days(c,sid,today.isoformat()):
        if day!=today.isoformat() or day not in heads or heads[day][3] or coverage!="partial_window":
            continue
        proof=c.execute(
            "SELECT b.raw FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id "
            "AND s.snapshot_id=h.latest_snapshot_id JOIN batches b ON b.stream_id=s.stream_id "
            "AND b.sequence=s.last_seq WHERE h.stream_id=? AND h.day=? AND h.invalidated=0",
            (sid,day)).fetchone()
        if proof is not None:
            packet=json.loads(proof[0])
            observation=datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date()
            if (observation==today and packet["query_sha256"] in v2.CASH_CORE_QUERIES
                    and packet["date_from"]==day
                    and packet["date_to_exclusive"]==(today+timedelta(days=1)).isoformat()
                    and packet["control"].get("cash_observed_complete") is True):
                fulls[day]=rows
                retained.discard(day)
                rejected.pop(day,None)
    diagnostics=[{"date":day,"control":reason,"used_in_report":False}
                 for day,reason in sorted(rejected.items())]
    if not fulls:
        return {},diagnostics
'''
def patch_projection(src):
    def f(old):
        a=old.index('    eligible={r[0] for r in c.execute(')
        b=old.index('    registers=_cash_register_ids(c,store)',a)
        old=old[:a]+SELECT+old[b:]
        old=replace_once(old,'    updates={}\n    diagnostics=[]\n','    updates={}\n')
        old=replace_once(old,'            diagnostics.append({"date":day,"control":control,"used_in_report":False})','            diagnostics.append({"date":day,"control":control,"used_in_report":False,\n                                "retained_full":day in retained})')
        return old
    return alter(src,'merge_cash_core',f)

def patch_status(src):
    """Expose aggregate-only coverage even when there are no usable MTD rows."""
    def f(old):
        # The installed provider resolver changes the policy expression, not
        # these receiver/control statements. Guard is month-scoped.
        anchor='                    cash_daily = {} if daily_facts is not None else None\n'
        before=anchor+'''                    cash_sid=registered_stream(store,"cash_operations_v1")
                    cash_guard={}
                    if cash_sid is not None:
                        for (cash_day,) in c.execute(
                                "SELECT h.day FROM day_heads h WHERE h.stream_id=? ORDER BY h.day",(cash_sid,)):
                            if cash_day[:7]<resolved_policy["activate_from"][:7]:
                                continue
                            cash_guard[cash_day[:7]]={"observedThrough":cash_day,"confirmedThrough":None,"retainedDays":0}
                    metadata["cash_mtd_guard"]=cash_guard
'''
        # For local source tests without the installed resolution wrapper.
        if 'resolved_policy' not in old:before=before.replace('resolved_policy["activate_from"]','v2.private_config(path)["activate_from"]')
        old=replace_once(old,anchor,before)
        anchor='                    metadata["cash_core_days"]=[cash[day] for day in sorted(cash)]\n'
        return replace_once(old,anchor,anchor+'''                    for cash_day in sorted(cash):
                        if cash_day[:7] in cash_guard:
                            cash_guard[cash_day[:7]]["confirmedThrough"]=cash_day
                    for proof in cash_control:
                        if proof.get("retained_full") and proof.get("used_in_report"):
                            entry=cash_guard.get(proof["date"][:7])
                            if entry is not None:entry["retainedDays"]+=1
''')
    return alter(src,'project',f)

def patch_api(src):
    def f(old):
        anchor='        "cash_core_days", "billed_core_days", "completed_visit_days"'
        # Match independently of indent of the tuple in current code.
        if anchor not in old:
            anchor='"cash_core_days", "billed_core_days", "completed_visit_days"'
        # Only add a separate aggregate dict; do not expose diagnostics/PII.
        arg='    return {\n'
        return replace_once(old,arg,arg+'        "cash_mtd_guard": status.get("cash_mtd_guard", {}),\n')
    return alter(src,'_management_ident_projection',f)

def patch_daily_ui(src):
    src=replace_once(src,'cashDays=new Map(), billedDays=new Map();','cashDays=new Map(), billedDays=new Map(), cashGuard=new Map();')
    src=replace_once(src,'cashDays=new Map();billedDays=new Map();','cashDays=new Map();billedDays=new Map();cashGuard=new Map();\n    for(const [month,item] of Object.entries(integration?.cash_mtd_guard||{})){\n      if(/^\\d{4}-\\d{2}$/.test(month)&&validDate(item?.observedThrough)&&item.observedThrough.slice(0,7)===month)cashGuard.set(month,item);\n    }')
    anchor='  function cashMetric(date,key,record=null){'
    src=replace_once(src,anchor,'''  function cashAtOrBefore(date){
    if(!validDate(date))return null;
    const month=date.slice(0,7);
    const latest=[...cashDays.keys()].filter(d=>d.slice(0,7)===month&&d<=date).sort().pop();
    if(latest)return cash(latest);
    // A receiving automatic month has no right to silently read a
    // short archived subset, even when no complete automatic day survived.
    return cashGuard.has(month)?{date:null,cashTotal:null,cashOOO:null,cashIP:null}:null;
  }
  function cashCoverage(date){return validDate(date)?cashGuard.get(date.slice(0,7))||null:null}
'''+anchor)
    src=replace_once(src,'    if(!row)return undefined;\n    if(key===\'factTotal\')return row.cashTotal;','    if(!row)return date===null?null:undefined;\n    if(key===\'factTotal\')return row.cashTotal;')
    src=replace_once(src,'const plan=record?.date===date?moneyCents(record.plan):null;','const plan=validDate(record?.date)&&validDate(date)&&record.date.slice(0,7)===date.slice(0,7)?moneyCents(record.plan):null;')
    src=replace_once(src,"  function cashMetric(date,key,record=null){\n    const row=cash(date);","  function cashMetric(date,key,record=null){\n    if(!['factTotal','cashTotal','cashOOO','cashIP','execution'].includes(key))return undefined;\n    const row=cash(date)||cashAtOrBefore(date);\n    if(row?.date===null)return null;")
    src=replace_once(src,"    if(!visit(date)&&!cash(date)&&!billed(date))return status;","    const protectedCash=cashAtOrBefore(date);\n    if(protectedCash&&protectedCash.date!==date)return (status?status+' ': '')+(protectedCash.date?'Касса: на '+protectedCash.date.slice(8,10)+'.'+protectedCash.date.slice(5,7)+'. Обновление неполное.':'Касса: обновление неполное, итог не подтвержден.');\n    if(!visit(date)&&!cash(date)&&!billed(date))return status;")
    return replace_once(src,'cash,latestCash,cashMetric,periodCash,','cash,latestCash,cashAtOrBefore,cashCoverage,cashMetric,periodCash,')

def patch_daily_period(src):
    # For exact selected month bounds, choose at-or-before, never a later
    # row. No archive fallback in an automatic month that has a gap.
    a=src.index('  function periodCash(rows,from,to){');b=src.index('  function billed(date)',a)
    old=src[a:b]
    new=replace_once(old,'    for(const d of cashDays.keys())if(d>=from&&d<=to)months.add(d.slice(0,7));','    for(const d of cashDays.keys())if(d>=from&&d<=to)months.add(d.slice(0,7));\n    for(const m of cashGuard.keys())if(m>=from.slice(0,7)&&m<=to.slice(0,7))months.add(m);')
    new=replace_once(new,'''      const manual=selected.get(month),automatic=latestCash(month);
      const auto=automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;
      if(!source)continue;
      if(auto){used=true;if(!manual||manual.date!==source.date)aligned=false}
      dates.push(source.date);''','''      const manual=selected.get(month),end=month===to.slice(0,7)?to:month+'-'+String(new Date(Date.UTC(+month.slice(0,4),+month.slice(5,7),0)).getUTCDate()).padStart(2,'0');
      const automatic=cashAtOrBefore(end);
      const auto=!!automatic&&(automatic.date===null||automatic.date>=from);
      const source=auto?automatic:manual;
      if(!source)continue;
      if(auto){used=true;if(!manual||manual.date!==source.date)aligned=false}
      if(source.date)dates.push(source.date);''')
    return src[:a]+new+src[b:]

def patch_date_ui(src):
    # Do not change exact payer functions: a delayed cash average must use
    # precisely the same earlier date's numerator AND denominator.
    anchor='  function monthlyReportColumn(year,month,store){'
    src=replace_once(src,anchor,'''  function datedCashEconomics(date,record,cash,store){
    if(cash&&cash.date===null)return {avgCheck:null,dentAvg:null,clinicAvg:null};
    const actual=cash?.date||date;
    return paidEconomicsForDate(actual,actual===date?record:store[actual]||null);
  }
'''+anchor)
    src=replace_once(src,'''    const latestCash=window.azManagementIdentDaily?.latestCash?.(key);
    const cash=latestCash&&(!r||latestCash.date>=target)?latestCash:window.azManagementIdentDaily?.cash?.(target);''',
'''    const cash=window.azManagementIdentDaily?.cashAtOrBefore?.(target);
    const cashEconomics=datedCashEconomics(target,r,cash,store);''')
    src=replace_once(src,'payers:selectedPayers,visit,cash,billed};','payers:selectedPayers,visit,cash,cashEconomics,billed};')
    src=replace_once(src,'''window.azManagementIdentDaily?.cashMetric?.(m.cash.date,key,m.target===m.cash.date?m.r:null)''',
'''window.azManagementIdentDaily?.cashMetric?.(m.cash.date,key,m.r)''')
    src=replace_once(src,"m.cash?'Касса по '+m.cash.date","m.cash?'Касса по '+m.cash.date") if False else src
    src=replace_once(src,"'Касса по '+m.cash.date","(m.cash.date?'Касса по '+m.cash.date:'Касса не подтверждена')")
    src=replace_once(src,'''      const economics=paidEconomicsForDate(target,r);
      return {month,target,r,d:r?{...derive(r),...economics}:null,economics,paidParts:paid.length?paid:r?[r]:[],visit:window.azManagementIdentDaily?.visit?.(target),cash:window.azManagementIdentDaily?.cash?.(target),billed:window.azManagementIdentDaily?.billed?.(target)};''',
'''      const economics=paidEconomicsForDate(target,r);
      const cash=window.azManagementIdentDaily?.cashAtOrBefore?.(target);
      const cashEconomics=datedCashEconomics(target,r,cash,store);
      return {month,target,r,d:r?{...derive(r),...economics}:null,economics,cashEconomics,paidParts:paid.length?paid:r?[r]:[],visit:window.azManagementIdentDaily?.visit?.(target),cash,billed:window.azManagementIdentDaily?.billed?.(target)};''')
    src=replace_once(src,"m.cash&&m.cash.date!==m.target?'<br>касса по '+m.cash.date.split('-').reverse().join('.'):''",
'''m.cash&&m.cash.date!==m.target?(m.cash.date?'<br>касса и средний чек по '+m.cash.date.slice(8,10)+'.'+m.cash.date.slice(5,7):'<br>касса не подтверждена'):'' ''')
    src=replace_once(src,'m=>rawOrNull(m.monthly?m.d?.avgCheck:m.economics?.avgCheck)','m=>rawOrNull(m.cash?m.cashEconomics?.avgCheck:(m.monthly?m.d?.avgCheck:m.economics?.avgCheck))')
    src=replace_once(src,'m=>m.monthly?(comparisonPayer(m,\'dent\')','m=>m.cash&&m.cash.date!==m.target?m.cashEconomics?.dentAvg:m.monthly?(comparisonPayer(m,\'dent\')')
    src=replace_once(src,'m=>m.monthly?(comparisonPayer(m,\'structure\')','m=>m.cash&&m.cash.date!==m.target?m.cashEconomics?.clinicAvg:m.monthly?(comparisonPayer(m,\'structure\')')
    return src

def patch_downstream(src):
    # Keep stored report_data untouched. Consumers of the read view must not
    # consider an archived subset after an automatic source has taken over.
    def f(old):
        fn=ast.parse(old).body[0]
        def downstream_target(t):
            return isinstance(t,ast.Subscript) and isinstance(t.value,ast.Name) and t.value.id=="result" and isinstance(t.slice,ast.Constant) and t.slice.value=="downstream_rows"
        assignments=[n for n in fn.body if isinstance(n,ast.Assign) and len(n.targets)==1 and downstream_target(n.targets[0])]
        if len(assignments)!=1:raise RuntimeError('DOWNSTREAM_ASSIGNMENT_COUNT '+str(len(assignments)))
        n=assignments[0]
        if not isinstance(n.value,ast.Call) or not isinstance(n.value.func,ast.Name) or n.value.func.id!='_derive_downstream_report_rows':raise RuntimeError('DOWNSTREAM_CALL_CHANGED')
        lines=old.splitlines(keepends=True)
        before='''    cash_guard=(ident_status or {}).get("cash_mtd_guard",{})
    cash_exact={entry["date"] for entry in (ident_status or {}).get("cash_core_days",[])}
    for day in tuple(result["paid_cash"]):
        if day[:7] in cash_guard and day not in cash_exact:
            result["paid_cash"].pop(day)
'''
        after='''    for day,record in result["downstream_rows"].items():
        if day[:7] in cash_guard and day not in cash_exact:
            for field in ("cashTotal","cashOOO","cashIP","factMedicine","factLab",
                          "cashUnallocated","_cashAsOf","labCashOOO","labCashIP"):
                record.pop(field,None)
            record["averageCash"]={"medicine":None,"dent":None,"structure":None}
'''
        return ''.join(lines[:n.lineno-1])+before+''.join(lines[n.lineno-1:n.end_lineno])+after+''.join(lines[n.end_lineno:])
    return alter(src,'_build_management_view',f)

def patch_index(src):
    import re
    for name in ('management-ident-daily.js','period-view.js'):
        src,n=re.subn(r'('+re.escape(name)+r'\?v=)[^"&]+',r'\g<1>20261219-cash-guard-r1',src)
        if n!=1:raise RuntimeError('INDEX_ASSET_ANCHOR '+name)
    return src

LIVE_CHECK=zlib.decompress(base64.b64decode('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'))
TEST_FILES={
'cash_guard_patch.py':zlib.decompress(base64.b64decode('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')),
'test_cash_guard_core.py':zlib.decompress(base64.b64decode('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')),
'test_cash_guard_ui.js':zlib.decompress(base64.b64decode('eNqtVN+vmjAYfd9f4RuaIJefghgfELnTTMUg3GQzpumgKguCK2B2Y/zf16Kg250a416atD3f6fnO+VI/idOsBtMU4ayL0c88xKjOxEmA9OPhS5rh0M+YRueTf8RuwzOQe9nAGK7QBsVZMwzoGsAweud8GAdhADPE/UjPtWRdhniDgu6e3umMyIutpiA2BZVhfZiu3SSDkS6rWktWhOLEtm1d0HhRaR/3w6kutjVJa/GHkjUiVPgDY/uSURFlTVO1ilHkVVWRKkZJUAVJVivGVQ4x0ViSMfo++U7M2KHAXeMkX63/eqds6+Mt6QujDIYxCvrwPdUF9VC9ArG/DnfotnJBpt3ylXJFamsyXwpvK5pCdtsIxrqAaAMkHq7Qs8pJQPMFW9tTLPATjEBAJcwruYuCBmyyABQd68V6IHEds+dIzDCqF5QEWL+U2GDjPIquQY3Mxj20TOiMXBZxVWPsKeSHGFqEgZr14NtCU+LvCB4jOub1P4Jj0C/k51mYxAx7yqrBcjd0bxEOk8CkVs1PBQu2ouQF5ryRBNLKDkY5Sv/tyf0YH0zvaiR3DT15QyEss4R+Voi98ORa8dN+lMQPzDRb/Ab/wxut9OZyKJ4Y+NMf9KRRhawbg0O/liRCXJSs6oxpzAbAG4LPnuH0u1NjNuvUJjYwHHMwfLPAqzEa9QzzCzn0RiMwsV3wzXLsAvPquZ5jdWpje+IOQM/2Jn3D+dqpGZ5rjw13aALHMu03i57NjLEFjsDpyJhQk34Df94Fog==')),
}
import ast,base64,fcntl,grp,hashlib,http.client,json,os,pwd,shutil,signal,stat,subprocess as sp,sys,tempfile,time,zlib
from pathlib import Path
R=Path('/opt/az-baze-auth');SITE=Path('/var/www/az-baze.ru/reports');U='az-baze-auth.service';V=R/'venv/bin/python'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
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
            den=tuple(status(p) for p in ('/reports/management/','/api/reports/data','/reports/provider-links/','/accounting/bookkeeping/payment-schedule/'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in den) and (expected is None or expected==den):return den
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')
def context():
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID');env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid;need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-mtd-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def scope(before,after,changed):
    def top(s):
        return {(n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else '#'+str(i)):ast.dump(n) for i,n in enumerate(ast.parse(s).body)}
    a,b=top(before),top(after);need(a.keys()==b.keys(),'TOP_SCOPE');need({k for k in a if a[k]!=b[k]}==set(changed),'FUNCTION_SCOPE')
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077);need(R.resolve()==R and SITE.resolve()==SITE and prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    fd=os.open('/run/lock/az-mtd-guard-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    r,s=R/'ident_az_reports.py',R/'report_storage.py';j,p,i=SITE/'management-ident-daily.js',SITE/'period-view.js',SITE/'index.html'
    expected={r:'816c4d9ac8c4c2740c97a4c71df53ce9b07ddcafd3cff3d41dbac402ca2d6dde',s:'6eae6d761ba1537bf7cfb18cc052507482ac9aba94082e377bed6e886d45193f',j:'76db4be64dbafb8593130c966a9430ec066074b24b5a9577ec396f5edfd0d45d',p:'9e26e148a3cef5be8f3f5cc7eea918c14a80b36dfb7a153ed730b24d43c9155c',i:'0eb025261974d2da49620c01c6f76e105b4251b6268c6cd7c83a1b84f1df133f'}
    old={x:read(x) for x in expected}
    for x,b in old.items():need(sha(b)==expected[x],'EXACT_BASE_CHANGED '+x.name+' '+sha(b))
    new={r:patch_status(patch_projection(old[r].decode())).encode(),s:patch_downstream(patch_api(old[s].decode())).encode(),
         j:patch_daily_period(patch_daily_ui(old[j].decode())).encode(),p:patch_date_ui(old[p].decode()).encode(),i:patch_index(old[i].decode()).encode()}
    for x,changed in ((r,{'merge_cash_core','project'}),(s,{'_build_management_view','_management_ident_projection'})):
        scope(old[x].decode(),new[x].decode(),changed);compile(new[x],str(x),'exec')
    protected={x:read(x) for x in (R/'app.py',R/'ident_az_v2.py',R/'cash_payments.py',R/'report_view_cache.py',R/'finrez.py',R/'doctor_economics.py',R/'payment_schedule.py',R/'provider_resolution.py',SITE/'management-lab.js')}
    need(sha(protected[R/'cash_payments.py'])=='d5131d1b760af371689824140e37e5a11536fc9c1bbc66c0a25b72d8314f44f7','CASH_ALGORITHM_CHANGED')
    need(sha(protected[R/'report_view_cache.py'])=='8ad9c2f48035ca8cf6f051720e39d94a2eb803164176bb82b5abdd0f72c4f778','CACHE_CHANGED')
    den=health();env,identity=context();node=shutil.which('node');need(node is not None,'NODE_REQUIRED')
    with tempfile.TemporaryDirectory(prefix='az-mtd-guard-test-') as td:
        stage=Path(td);stage.chmod(0o755)
        for x,b in new.items():(stage/x.name).write_bytes(b);(stage/x.name).chmod(0o644)
        for name,b in TEST_FILES.items():(stage/name).write_bytes(b);(stage/name).chmod(0o644)
        (stage/'management-ident-daily.candidate.js').write_bytes(new[j])
        for x in (j,p):sp.run([node,'--check',str(stage/x.name)],check=True,timeout=30)
        sp.run([str(V),'-B',str(stage/'test_cash_guard_core.py')],cwd=stage,env={'LANG':'C.UTF-8','AZ_CASH_GUARD_TEST_SOURCE':str(r)},check=True,timeout=45,**identity)
        sp.run([node,str(stage/'test_cash_guard_ui.js')],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=45,**identity)
        def check(mode):sp.run([str(V),'-B','-c',LIVE_CHECK.decode(),mode,str(stage)],cwd=R,env=env,check=True,timeout=240,**identity)
        check('pre')
        print('AZ_MTD_GUARD_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        need(sys.stdin.isatty(),'INTERACTIVE_APPROVAL_REQUIRED')
        if input('Установить проверенное исправление управленческих отчётов? (ДА/нет): ').strip().upper()!='ДА':
            print('INSTALL_CANCELLED; NO_CHANGES');return
        need(all(read(x)==b for x,b in {**old,**protected}.items()),'PRE_DRIFT')
        backup=Path(tempfile.mkdtemp(prefix='management-mtd-guard-r2-',dir='/var/backups/az-baze'))
        metas={x:meta(x) for x in old}
        for x,b in old.items():(backup/x.name).write_bytes(b);need((backup/x.name).read_bytes()==b,'BACKUP_VERIFY')
        print('BACKUP='+str(backup),flush=True);attempted=[]
        def interrupt(*args):raise RuntimeError('INTERRUPTED')
        signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
        try:
            svc('stop')
            need(all(read(x)==b for x,b in {**old,**protected}.items()),'LIVE_DRIFT')
            for x,b in new.items():
                attempted.append(x);put(x,b,metas[x]);need(read(x)==b,'INSTALL_READBACK '+x.name)
            check('post')
            need(all(read(x)==b for x,b in {**new,**protected}.items()),'POST_DRIFT')
            svc('start');health(den)
            for x,b in new.items():print('RUNTIME_SHA256 '+x.name+'='+sha(b),flush=True)
            print('AZ_MANAGEMENT_MTD_GUARD_R2=PASS; RETAIN_CONFIRMED_CASH; NO_ARCHIVE_FALLBACK; CASH_DATE_LABEL; EXACT_AVERAGES; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_RULES_RIGHTS_SQL_UNCHANGED',flush=True)
        except BaseException:
            try:
                svc('stop')
                for x in reversed(attempted):put(x,old[x],metas[x]);need(read(x)==old[x],'ROLLBACK_CODE')
            finally:svc('start');health(den)
            print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
