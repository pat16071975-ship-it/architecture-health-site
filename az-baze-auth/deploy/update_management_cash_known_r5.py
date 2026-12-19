"""Known fiscal cash projection, without changing fiscal classification."""
import ast,re

def once(s,a,b):
    if s.count(a)!=1:raise RuntimeError('EXACT_ANCHOR_CHANGED '+a[:110])
    return s.replace(a,b,1)

def alter(s,name,f):
    nodes=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:raise RuntimeError('FUNCTION '+name)
    n=nodes[0];lines=s.splitlines(keepends=True)
    return ''.join(lines[:n.lineno-1])+f(''.join(lines[n.lineno-1:n.end_lineno]))+''.join(lines[n.end_lineno:])

def patch_reports(src):
    def core(s):
        s=once(s,'    retained=set()\n    rejected={}\n','    retained=set()\n    rejected={}\n    partial_days=set()\n')
        a=s.index("    # Today's independently controlled observation")
        b=s.index('    diagnostics=[',a)
        s=s[:a]+'''    # A finished, validated partial window may contain independently proven
    # receipts. Use only those rows, never present its sum as complete.
    # Preserve applied full days unless the new window actually contains
    # unresolved operations for that day; never sum two versions of a day.
    registers=_cash_register_ids(c,store)
    for day,coverage,observed,applied,rows in v2.finished_fact_days(c,sid,start):
        if day>today.isoformat() or day not in heads or heads[day][3] or coverage!="partial_window":
            continue
        proof=c.execute(
            "SELECT b.raw FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id "
            "AND s.snapshot_id=h.latest_snapshot_id JOIN batches b ON b.stream_id=s.stream_id "
            "AND b.sequence=s.last_seq WHERE h.stream_id=? AND h.day=? AND h.invalidated=0",
            (sid,day)).fetchone()
        if proof is None:
            continue
        packet=json.loads(proof[0])
        if (packet.get("query_sha256") not in v2.CASH_CORE_QUERIES
                or not packet.get("date_from") or not packet.get("date_to_exclusive")
                or not packet["date_from"]<=day<packet["date_to_exclusive"]):
            continue
        observation=datetime.fromisoformat(observed.replace("Z","+00:00")).astimezone(store.reg.zone).date()
        exact_today=(day==today.isoformat() and observation==today and
                     packet["date_from"]==day and
                     packet["date_to_exclusive"]==(today+timedelta(days=1)).isoformat() and
                     packet["control"].get("cash_observed_complete") is True)
        if day in fulls and not exact_today:
            # Latest partial copies of otherwise complete days must not
            # replace independently applied evidence. A newly unresolved
            # operation does need a visible known-only result.
            try:
                _,_,unresolved=_cash_fact_candidate(rows,registers)
            except (ValueError,TypeError,KeyError,ArithmeticError,v2.Rejected):
                continue
            if not unresolved:
                continue
        fulls[day]=rows
        if not exact_today:
            partial_days.add(day)
        retained.discard(day)
        rejected.pop(day,None)
'''+s[b:]
        # register dictionary already loaded, no duplicate read
        s=once(s,'    registers=_cash_register_ids(c,store)\n    updates={}\n','    updates={}\n')
        s=once(s,'        auto={}\n        direction_days={}\n','        auto={}\n        uncertainty={}\n        direction_days={}\n')
        s=once(s,'                v2.need(not unresolved,"CASH_RECEIPTS_UNRESOLVED")\n                candidate=_cash_core_cents(payload)','''                candidate=_cash_core_cents(payload)
                known_rows=rows
                pending=0
                if unresolved:
                    # Reuse the *same* approved row classifier. No guessed
                    # legal entity, no ad-hoc change to fiscal rules.
                    known_rows=[]
                    actual_unresolved=0
                    for row in rows:
                        _,_,unknown=_cash_fact_candidate([row],registers)
                        if unknown:
                            pending+=v2.money(row["data"]["amount"],10)
                            actual_unresolved+=unknown
                        else:
                            known_rows.append(row)
                    v2.need(actual_unresolved==unresolved,"CASH_EXCEPTION_RECONCILIATION")
                    v2.need(_cash_core_cents(_cash_fact_candidate(known_rows,registers)[0])==candidate,
                            "CASH_KNOWN_RECONCILIATION")
                uncertainty[day]={"partial":day in partial_days or bool(unresolved),
                                  "count":unresolved,"amount":pending}''')
        s=once(s,'            # A damaged or differing manual control cannot suppress a valid\n            # automatic day. An unresolved automatic fiscal receipt still can.','            # An individual unresolved row does not suppress valid receipts.')
        s=once(s,'                        amounts=_cash_direction_cents(rows,registers,policy["provider_links"],known)','                        amounts=_cash_direction_cents(known_rows,registers,policy["provider_links"],known)')
        s=once(s,'            diagnostics.append({"date":day,"control":control,"used_in_report":False,\n                                "retained_full":day in retained})','''            diag={"date":day,"control":control,"used_in_report":False,"retained_full":day in retained}
            if candidate is not None and uncertainty[day]["partial"]:
                diag.update({"control":"known_only","unresolved_count":uncertainty[day]["count"],
                             "unresolved_amount":v2.fmt(uncertainty[day]["amount"],10)})
            diagnostics.append(diag)''')
        s=once(s,'                entry={field:core[field]/100 for field in CASH_CORE_FIELDS}\n','''                entry={field:core[field]/100 for field in CASH_CORE_FIELDS}
                if uncertainty[day]["partial"]:
                    entry["_cashPartial"]=True
                    entry["_cashUnresolvedCount"]=uncertainty[day]["count"]
                    entry["_cashUnresolvedAmount"]=float(v2.fmt(uncertainty[day]["amount"],10))
''')
        s=once(s,'        used=set()\n        cursor=','        used=set()\n        missing_days=0\n        partial_count=0\n        pending_count=0\n        pending_amount=0\n        cursor=')
        s=once(s,'''            if day not in days:
                break
            for field in CASH_CORE_FIELDS:''','''            if day not in days:
                # Do not synthesize a total on a date with no observation.
                # Later observed dates retain all known cash, with a gap flag.
                missing_days+=1
                direction_ready=False
                cursor+=timedelta(days=1)
                continue
            quality=uncertainty[day]
            partial_count+=int(quality["partial"])
            pending_count+=quality["count"]
            pending_amount+=quality["amount"]
            for field in CASH_CORE_FIELDS:''')
        s=once(s,'                    if direction_ready:\n                        try:\n                            updates[day]["cash_report"]','''                    if partial_count or missing_days:
                        updates[day].update({"cashPartial":True,"cashPartialDays":partial_count,
                            "cashMissingDays":missing_days,"cashUnresolvedCount":pending_count,
                            "cashUnresolvedAmount":float(v2.fmt(pending_amount,10))})
                    if direction_ready:
                        try:
                            updates[day]["cash_report"]''')
        return s
    def project(s):
        s=once(s,'                        if day not in records or "cash_report" not in entry:\n                            continue','''                        if day not in records or ("cash_report" not in entry and not entry.get("cashPartial")):
                            continue''')
        s=once(s,'                        record.update(entry["cash_report"])\n','''                        if "cash_report" in entry:
                            record.update(entry["cash_report"])
                        elif entry.get("cashPartial"):
                            for field in ("factMedicine","factLab","cashUnallocated","dentCashOOO","dentCashIP",
                                          "clinicCashOOO","clinicCashIP","labCashOOO","labCashIP"):
                                record.pop(field,None)
                        if entry.get("cashPartial"):
                            record["_cashPartial"]=True
                            for field in ("cashPartialDays","cashMissingDays","cashUnresolvedCount","cashUnresolvedAmount"):
                                record["_"+field]=entry[field]
''')
        s=once(s,'                            cash_guard[cash_day[:7]]["confirmedThrough"]=cash_day','''                            month_state=cash_guard[cash_day[:7]]
                            month_state["knownThrough"]=cash_day
                            if not cash[cash_day].get("cashPartial"):
                                month_state["confirmedThrough"]=cash_day''')
        return s
    return alter(alter(src,'merge_cash_core',core),'project',project)

def patch_storage(src):
    def average(s):
        a='        selected = [(observed, entry) for observed, entry in by_month.get(month, []) if observed <= day]'
        return once(s,a,'''        # Known-only cash requires its own same-period direction witness,
        # not a historical archive numerator.
        if auto.get("cashPartial"):
            continue
'''+a)
    def downstream(s):
        a='    for day,record in result["downstream_rows"].items():'
        return once(s,a,'''    known_cash={entry["date"]:entry for entry in (ident_status or {}).get("cash_core_days",[])}
    for day,record in result["downstream_rows"].items():
        entry=known_cash.get(day,{})
        if entry.get("cashPartial"):
            record["_cashPartial"]=True
            for field in ("cashPartialDays","cashMissingDays","cashUnresolvedCount","cashUnresolvedAmount"):
                record["_"+field]=entry[field]
            if not isinstance(entry.get("cash_report"),dict):
                for field in ("factMedicine","factLab","cashUnallocated","dentCashOOO","dentCashIP",
                              "clinicCashOOO","clinicCashIP","labCashOOO","labCashIP"):
                    record.pop(field,None)
                record["averageCash"]={"medicine":None,"dent":None,"structure":None}''')
    return alter(alter(src,'_historical_paid_cash_by_date',average),'_build_management_view',downstream)

def patch_daily(src):
    src=once(src,'        cashDays.set(row.date,Object.freeze({date:row.date,...Object.fromEntries(cashFields.map((k,i)=>[k,cents[i]/100]))}));','''        const quality=row.cashPartial===true?{cashPartial:true,cashPartialDays:validCount(row.cashPartialDays)?row.cashPartialDays:0,
          cashMissingDays:validCount(row.cashMissingDays)?row.cashMissingDays:0,
          cashUnresolvedCount:validCount(row.cashUnresolvedCount)?row.cashUnresolvedCount:0,
          cashUnresolvedAmount:moneyCents(row.cashUnresolvedAmount)!==null?moneyCents(row.cashUnresolvedAmount)/100:null}:{};
        cashDays.set(row.date,Object.freeze({date:row.date,...Object.fromEntries(cashFields.map((k,i)=>[k,cents[i]/100])),...quality}));''')
    src=once(src,'  function cashCoverage(date){','''  function cashForDate(date){
    if(!validDate(date))return null;
    return cash(date)||(cashGuard.has(date.slice(0,7))?{date:null,cashTotal:null,cashOOO:null,cashIP:null}:null);
  }
  function cashQuality(row){
    if(!row?.cashPartial)return '';
    const n=row.cashUnresolvedAmount;
    return n>0?'На проверке '+new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(n)+' ₽'+(row.cashMissingDays?' · есть пропуски':''):
      'Касса неполная'+(row.cashMissingDays?' · есть пропуски':'');
  }
  function cashCoverage(date){''')
    src=once(src,'    const row=cash(date)||cashAtOrBefore(date);','    const row=cashForDate(date);')
    a=src.index('  function periodCash(');b=src.index('  function billed(date)',a);part=src[a:b]
    part=once(part,'    let used=false,aligned=true;\n    for(const month','    let used=false,aligned=true,partial=false;\n    for(const month')
    part=once(part,'      if(auto){used=true;if(!manual||manual.date!==source.date)aligned=false}','      if(auto){used=true;partial=partial||!!source.cashPartial||!source.date;if(!manual||manual.date!==source.date)aligned=false}')
    part=once(part,'    return {values,dates,aligned};','    return {values,dates,aligned,partial};')
    src=src[:a]+part+src[b:]
    src=once(src,'    const protectedCash=cashAtOrBefore(date);','    const protectedCash=cashForDate(date);')
    src=once(src,"      ' (с начала месяца). Оплаты по счетам отдельно.':'')+","      ' (с начала месяца). '+(cashQuality(cash(date))?cashQuality(cash(date))+'. ':'')+'Оплаты по счетам отдельно.':'')+")
    return once(src,'cashAtOrBefore,cashCoverage,cashMetric,','cashAtOrBefore,cashForDate,cashQuality,cashCoverage,cashMetric,')

def patch_period(src):
    n=src.count('window.azManagementIdentDaily?.cashAtOrBefore?.(target)')
    if n!=2:raise RuntimeError('CASH_TARGET_ANCHOR '+str(n))
    src=src.replace('window.azManagementIdentDaily?.cashAtOrBefore?.(target)','window.azManagementIdentDaily?.cashForDate?.(target)')
    # Compact warning in column, no extra financial column or prior-date substitution.
    a="m.cash&&m.cash.date!==m.target?(m.cash.date?'<br>касса и средний чек по '+m.cash.date.slice(8,10)+'.'+m.cash.date.slice(5,7):'<br>касса не подтверждена'):''"
    b="m.cash&&m.cash.date!==m.target?'<br>касса не подтверждена':m.cash?.cashPartial?'<br>'+escapeHtml(window.azManagementIdentDaily.cashQuality(m.cash)):''"
    src=once(src,a,b)
    # Quarterly/annual totals remain actual-snapshot sums; surface the partial state.
    a="pd.cashPeriod?'<br>касса: '+pd.cashPeriod.dates.length+' мес.':''"
    b="pd.cashPeriod?'<br>касса: '+pd.cashPeriod.dates.length+' мес.'+(pd.cashPeriod.partial?' · неполная':''):''"
    src=once(src,a,b)
    return src

def patch_index(src):
    for name in ('management-ident-daily.js','period-view.js'):
        src,n=re.subn(r'('+re.escape(name)+r'\?v=)[^"&]+',r'\g<1>20261219-cash-known-r5',src)
        if n!=1:raise RuntimeError('INDEX_ASSET '+name)
    return src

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

LIVE_CHECK=zlib.decompress(base64.b64decode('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'))
TEST_FILES={
'test_known_cash.py':zlib.decompress(base64.b64decode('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')),
'test_ui.js':zlib.decompress(base64.b64decode('eNqtVN1u0zAUvucpeudEytIktGuXqqCQBqjWJmVJAWlMkUncNpDGw3E2pqoSL8I7IKTdcAGvEN4I2+lWOspWxHKRxOfnO/6+4+MIZzmtwTxHhHYJ+lAkBEkgwzEyK2M9pySJKJA7DyIRG8F8to5U63OYwSmao4zuJTF/xzBJL9R3+TqF4POuFEOKFIopTJVTSGgC0+4EpjmSu4+khXBy5IAHmFUYX3ueZ2rirz9amVVVlVYIjxfcM6oWJiVFBbIy9OBFburCMkzyPMmmwlLBjTOCcpyeodjGRUZXcWurNRdmQ9e0pblYykvOhkWojNIkmRaM/PGJIuqHcxqH0wKS2FwAQzP293QDmAv8lunHkIIZwcV0Zl659vQDoLzP8Hm21SPwyXxbXgssl2KbYYQJCmPO5piJK/0eojRa7f1GU5eVTU8bKE290dJabYULddPNKjeNRrt95T7hhKsjoLJmw1Sq2HMxET8Sm7lgAiMqmgfkK6B/A0AfUVTQBGdAEcdhU5XTFGYm64V4lrKi3lXjKSY9hrJRRFa39VjhPV7jzCGNZmucFww1oRd3AMtK3XiTM5z6ViDOx6eQFvkm6aoR9fJz+aVW/vj5qfxefi0v2fdbeVnfWT5Du6F/VqTp7sKwdFns8Pa8zar6n1WLLEaTJEPxVohTRBIc2+yXz811cU0H68VDne3kDKYFytVr5FtP086oqwujUvw+J/nOiRSD1dQOGIP/m6kK428Au55TAO5HyOrurm54nCI1xVMJDC3XeuYMHTcIbct/Ho773ZHl+52a7wwcO3B6Yc8KnE7t0PVeuaE/HnZqzmvbGQV9zw1dL+jbzOl64ejIedn3xr4ID59ag8ETyz7s1I4c3xuMeTRn8QuFnCZs')),
}

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077)
    need(R.resolve()==R and SITE.resolve()==SITE and prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    fd=os.open('/run/lock/az-mtd-guard-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    r,s=R/'ident_az_reports.py',R/'report_storage.py';j,p,i=SITE/'management-ident-daily.js',SITE/'period-view.js',SITE/'index.html'
    expected={r:'6a1f570d18f016742e04d2b2a6e31e8401210ea7c258d39df19cb9525ca10b8c',
              s:'334361d1777f1f69d66ca9c7ada3b6c9b00a9ba8f2117801c00ed2b606087831',
              j:'7320f9ffdc554a4fe900f95bc9db0f40a1e84d09695ecab6d46a505ae54b9408',
              p:'cfbc58978365b4b8192ef82b24d8b619da6b8cbc09fe4d90f131a02576410c13',
              i:'31958112941cbfd8f22de9e8a184cdd39bf079b1d671f018d32b2f1f91e5a634'}
    old={x:read(x) for x in expected}
    for x,b in old.items():need(sha(b)==expected[x],'EXACT_BASE_CHANGED '+x.name+' '+sha(b))
    new={r:patch_reports(old[r].decode()).encode(),s:patch_storage(old[s].decode()).encode(),
         j:patch_daily(old[j].decode()).encode(),p:patch_period(old[p].decode()).encode(),i:patch_index(old[i].decode()).encode()}
    for x,changed in ((r,{'merge_cash_core','project'}),(s,{'_build_management_view','_historical_paid_cash_by_date'})):
        scope(old[x].decode(),new[x].decode(),changed);compile(new[x],str(x),'exec')
    protected={x:read(x) for x in (R/'app.py',R/'ident_az_v2.py',R/'cash_payments.py',R/'report_view_cache.py',R/'finrez.py',R/'doctor_economics.py',R/'payment_schedule.py',R/'provider_resolution.py',SITE/'management-lab.js')}
    need(sha(protected[R/'cash_payments.py'])=='d5131d1b760af371689824140e37e5a11536fc9c1bbc66c0a25b72d8314f44f7','CASH_ALGORITHM_CHANGED')
    need(sha(protected[R/'report_view_cache.py'])=='8ad9c2f48035ca8cf6f051720e39d94a2eb803164176bb82b5abdd0f72c4f778','CACHE_CHANGED')
    den=health();env,identity=context();node=shutil.which('node') or shutil.which('nodejs')
    with tempfile.TemporaryDirectory(prefix='az-cash-known-test-') as td:
        stage=Path(td);stage.chmod(0o755)
        for x,b in new.items():(stage/x.name).write_bytes(b);(stage/x.name).chmod(0o644)
        for name,b in TEST_FILES.items():(stage/name).write_bytes(b);(stage/name).chmod(0o644)
        sp.run([str(V),'-B',str(stage/'test_known_cash.py'),str(stage/r.name)],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=45,**identity)
        if node:
            for x in (j,p):sp.run([node,'--check',str(stage/x.name)],check=True,timeout=30)
            sp.run([node,str(stage/'test_ui.js')],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=45,**identity)
        else:
            def helper(source,name):
                source=source.decode();start=source.index('  function '+name+'(');end=source.index('\n  function ',start+3)
                return source[start:end].encode()
            expected_helpers={'cashForDate': '07214744119fd38271bcd1852bf1ef91bc9bcf0212e1a41bfe3fb7273528eca2', 'cashQuality': '640db86473652fe251a7f94954e5349af7b126b70a9a2a1e758a6b8f32fde5c7', 'cashMetric': '43a60d26ca46e5475566ee1f902e30cb722a614fb90bf6bb4e33a59d29a04f6e'}
            for name,h in expected_helpers.items():need(sha(helper(new[j],name))==h,'JS_TESTED_HELPER_MISMATCH '+name)
            for tag in (b'cashForDate?.(target)',b'cashQuality(m.cash)',b'pd.cashPeriod.partial'):
                need(tag in new[p],'JS_RENDERER_CONTRACT')
            print('JS_TESTED_HELPER_CONTRACT=PASS; NODE_NOT_INSTALLED; ON_HOST_JS_EXECUTION_NOT_RUN; NO_SYSTEM_PACKAGE_INSTALL',flush=True)
        def check(mode):sp.run([str(V),'-B','-c',LIVE_CHECK.decode(),mode,str(stage)],cwd=R,env=env,check=True,timeout=240,**identity)
        check('pre')
        print('AZ_CASH_KNOWN_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        need(all(read(x)==b for x,b in {**old,**protected}.items()),'PRE_DRIFT')
        backup=Path(tempfile.mkdtemp(prefix='management-cash-known-r5-',dir='/var/backups/az-baze'))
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
            print('AZ_MANAGEMENT_CASH_KNOWN_R5=PASS; ALL_AUTOMATIC_PERIODS; KNOWN_RECEIPTS; EXCEPTIONS_SEPARATE; NO_PRIOR_DATE_FALLBACK; CASH_SPLIT; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_RULES_RIGHTS_SQL_UNCHANGED',flush=True)
        except BaseException:
            try:
                svc('stop')
                for x in reversed(attempted):put(x,old[x],metas[x]);need(read(x)==old[x],'ROLLBACK_CODE')
            finally:svc('start');health(den)
            print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
