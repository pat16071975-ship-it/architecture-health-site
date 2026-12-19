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
    # Do not replace the surrounding column constructor: it contains
    # independently updated Q08 doctor totals and source-selection fields.
    src=replace_once(src,'window.azManagementIdentDaily?.cash?.(target)',
                          'window.azManagementIdentDaily?.cashAtOrBefore?.(target)')
    src=replace_once(src,"m.cash&&m.cash.date!==m.target?'<br>касса по '+m.cash.date.split('-').reverse().join('.'):''",
"""m.cash&&m.cash.date!==m.target?(m.cash.date?'<br>касса и средний чек по '+m.cash.date.slice(8,10)+'.'+m.cash.date.slice(5,7):'<br>касса не подтверждена'):''""")
    # Centralize the earlier-date average override; keep ALL existing
    # target-date doctor and payer calculations in the live renderer.
    anchor="  function addDateDoctorMetric(tbody,label,cls,months,getter,formatter,key='',important=false){"
    src=replace_once(src,anchor,anchor+"""
    if(['avgCheck','dentAvg','clinicAvg'].includes(key)){
      const originalGetter=getter;
      const store=loadStore();
      getter=m=>m.cash&&m.cash.date!==m.target?
        rawOrNull(datedCashEconomics(m.target,m.r,m.cash,store)[key]):originalGetter(m);
    }""")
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
'test_cash_guard_renderer.js':zlib.decompress(base64.b64decode('eNq1U2tv2jAU/d5fkW9OhJtCKOWlMGWQPjQGFdBpE0ORaxuaNbGZbSgV5b/PToBRWmmatEkQJfdxjs+515gzqSwkJRXKF/TnIhbUBowT2siDZ1KJGCvgwKk8KphKHV2mR9FlCpzmCc5wJV8ITP2pdAVF5DJO6PCZYXsuOKZSukjMlmNv8vISRSQWDKW0AM7mVMScnC5j+uRixEhMkKLuDwkgWKhpzYBPFwyrmDOLrpRAWNmm1VmfWNaWViGtJid3Y0boqj+1gWXt+0AhJ7MNmrWV7/JHO+ts+UWYITb3iJSRN3jf2SEizFoL5SNA3djKMjBnNEg5qaBqIdjWIlcmMaY5PdQlumKz8xDzOfXXCUdkqLigDdvxW/YaeEXv4rTknZaqoLE2HjUOQ5uNAwV66oveIkkaK7+18n2mXz+w7BvqA8xRTELNwdMYy0suOgbDJlBofOPlXoYeL0p04hA/k3BUIVxzDEi2ua3ANVrO2g8UPzZK1XOv5paK9YpXrpmnBwllKljOGl6lVvHcavHi3POKpVq5AnESsxibXLVcq7iV+sV5veR5tWJ1Y+A3RgEi5DM169mwo3tOnmGUoHuawAgnEqacqQcJZ1QpaiTl326K5nbqt/KwbdyA2SN1HA28TF2sV1XRtq7W22Vn7jtZQizYDdvFd5sHjGTSRvJhbyVwCno3QGFfoo9pvO1wrOeXH1hfnB1yPmXBn6Q/Xuv565MdTLIOoHgz3jrYQKwp3527MeZdnIMOo1hX/qnsFeNm0jx5Ne5MgPuOuNxVAMzP6IJmY6vVam402O0DcMbFCXy7FM6/5ylNsth/QPYmUMd/AxNK52EGHgiBnt2p4Olf8nje+ZbH3NBbpGJ9SfRWOXBsUtv/ZLs6PKFuwmc2aAfD62gQ9jrhIBz4t8Fw2LTCYNC9CQdRJxiFUfg1aI+i4Es4CK7CpnUbfNOZdv+uN4rueu3roHcVdprWx26//SnsRL27blcDZD1X4Wika/dV5vb/AlMKAIQ=')),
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
    den=health();env,identity=context();node=shutil.which('node') or shutil.which('nodejs')
    with tempfile.TemporaryDirectory(prefix='az-mtd-guard-test-') as td:
        stage=Path(td);stage.chmod(0o755)
        for x,b in new.items():(stage/x.name).write_bytes(b);(stage/x.name).chmod(0o644)
        for name,b in TEST_FILES.items():(stage/name).write_bytes(b);(stage/name).chmod(0o644)
        test_js=stage/'management-ident-daily.candidate.js';test_js.write_bytes(new[j]);test_js.chmod(0o644)
        if node:
            for x in (j,p):sp.run([node,'--check',str(stage/x.name)],check=True,timeout=30)
        else:
            def helper(source,name):
                source=source.decode();start=source.index('  function '+name+'(');end=source.index('\n  function ',start+3)
                return source[start:end].encode()
            expected_helpers={'cashAtOrBefore': '93c9167659476ba7166a7dc3c07a326c75d3ad2fbf459ce08d9d761c7a7e95af', 'cashCoverage': '403029a01eaf89ebda7a9bb4bf545afec78f2c7dbdcd8a13d356007daefe2677', 'datedCashEconomics': '335f27f09e201bdbea579c58f276bb0da7ba3e9939b3b49188bbe09d6b1becd3'}
            for name,h in expected_helpers.items():
                need(sha(helper(new[p] if name=='datedCashEconomics' else new[j],name))==h,'JS_TESTED_HELPER_MISMATCH '+name)
            for tag in (b'cashAtOrBefore?.(target)',b'datedCashEconomics(m.target,m.r,m.cash,store)[key]','касса и средний чек по'.encode()):
                need(tag in new[p],'JS_RENDERER_CONTRACT')
            print('JS_TESTED_HELPER_CONTRACT=PASS; NODE_NOT_INSTALLED; ON_HOST_JS_EXECUTION_NOT_RUN; NO_SYSTEM_PACKAGE_INSTALL',flush=True)
        sp.run([str(V),'-B',str(stage/'test_cash_guard_core.py')],cwd=stage,env={'LANG':'C.UTF-8','AZ_CASH_GUARD_TEST_SOURCE':str(r)},check=True,timeout=45,**identity)
        if node:
            sp.run([node,str(stage/'test_cash_guard_ui.js')],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=45,**identity)
            sp.run([node,str(stage/'test_cash_guard_renderer.js'),str(stage/p.name)],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=45,**identity)
        def check(mode):sp.run([str(V),'-B','-c',LIVE_CHECK.decode(),mode,str(stage)],cwd=R,env=env,check=True,timeout=240,**identity)
        check('pre')
        print('AZ_MTD_GUARD_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        need(sys.stdin.isatty(),'INTERACTIVE_APPROVAL_REQUIRED')
        if input('Установить проверенное исправление управленческих отчётов? (ДА/нет): ').strip().upper()!='ДА':
            print('INSTALL_CANCELLED; NO_CHANGES');return
        need(all(read(x)==b for x,b in {**old,**protected}.items()),'PRE_DRIFT')
        backup=Path(tempfile.mkdtemp(prefix='management-mtd-guard-r4-',dir='/var/backups/az-baze'))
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
            print('AZ_MANAGEMENT_MTD_GUARD_R4=PASS; RETAIN_CONFIRMED_CASH; NO_ARCHIVE_FALLBACK; CASH_DATE_LABEL; EXACT_AVERAGES; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_RULES_RIGHTS_SQL_UNCHANGED',flush=True)
        except BaseException:
            try:
                svc('stop')
                for x in reversed(attempted):put(x,old[x],metas[x]);need(read(x)==old[x],'ROLLBACK_CODE')
            finally:svc('start');health(den)
            print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
