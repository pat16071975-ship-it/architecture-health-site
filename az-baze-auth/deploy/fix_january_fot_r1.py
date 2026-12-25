"""AZ BAZE: January 2026 payroll input correction; prosthetics evidence inventory, read only."""
import ast, io, json, os, re, sqlite3, sys, tempfile, types, hashlib, stat
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
from contextlib import contextmanager
ROOT=Path('/opt/az-baze-auth')
STATE=Path('/var/lib/az-baze')
JAN='2026-01'
OLD=415042719
NEW=386217209
EXPECTED_MONTHS=dict(zip([f'2026-{i:02}' for i in range(2,12)],[383887615,414992348,408122940,464608677,451139006,417820402,421363610,545897388,420893088,423240251]))
EXPECTED={
'bank_ledger.py':'5af6cf4aa8d6a614e44a192581975b236cb4fa97632d38ec5818d6ebe9049263',
'bank_bookkeeping.py':'84dfd387abbe1a701af38034f3cc09511625a12266f64be0d2d483e41b6cb5dc',
'bank_registry.py':'e340a07e0c501cec8b214ac0f5374601062400d724d5cca3826b2b805e3cac7a',
'book_registry.py':'c8815b0c29cf0a6e1eea1d24ce727422dbbfefb6e901cb51d63761704b3e8c74',
'book_repair.py':'b22dc0a6c14d692333f853c1af2d2faf496f13451309378613b3c87b93dca611',
'book_formula.py':'42402c108d7842c40f027ef4f09b84d250fb835c651cf774603d46170d4237d7',
'payment_schedule.py':'c178fe4ab298bb398304b5666fd7e5692af5b560a1b65e89bfcfb2c48a9a20ec',
'unified_bookkeeping.py':'5fd8041552e56038ef75d6cc49012d01e13bbbc50c69c2f73e08471bdff078db',
'doctor_economics.py':'d532e0fc96cbe29e8cd96b718aab5b70500c37b75c6e6c624e21093f01b06660',
'economics_control.py':'e896949240025257d272bcaa4d5b152e773b1f5d34e2044a7b72b437dbfbac00',
'payroll_registry.py':'ab7ed7a4134ef52c735a8007c084baf64ea2a05614f9a4c6090deb15bc7d4a9d'}
def need(ok,key):
    if not ok: raise ValueError(key)
def emit(k,v):print(k+'='+json.dumps(v,ensure_ascii=False,sort_keys=True,default=str),flush=True)
def digest(b):return hashlib.sha256(b).hexdigest()
def cents(v):
    if v is None or v=='':return None
    d=Decimal(str(v));need(d.is_finite(),'NONFINITE_AMOUNT');return int(d.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)*100)
def norm(s):return ' '.join(str(s or '').casefold().replace('ё','е').split())
def canonical(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def contents(p):return p.read_bytes() if p.is_file() else None
def sha_file(p):
    b=contents(p);return digest(b) if b is not None else None
def app_stub():
    module=types.ModuleType('app');dbpath=Path(os.environ.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
    module.DB_PATH=dbpath;module.SITE_ROOT=Path(os.environ.get('AZBAZE_SITE_ROOT','/var/www/az-baze.ru'));module.BASE_DIR=ROOT
    def connect():
        if Path(str(dbpath)+'-wal').exists() and not Path(str(dbpath)+'-shm').exists():raise ValueError('SQLITE_SHM_MISSING')
        c=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=5);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');return c
    def forbidden(*a,**k):raise RuntimeError('APPLICATION_ACTION_FORBIDDEN')
    module.db=connect;module.iso_now=lambda:datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat()
    for path in ROOT.glob('*.py'):
        try:
            for n in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if isinstance(n,ast.ImportFrom) and n.module=='app':
                    for x in n.names:
                        if x.name!='*' and not hasattr(module,x.name):setattr(module,x.name,forbidden)
        except (OSError,SyntaxError,UnicodeError):pass
    sys.modules['app']=module
def key(pr,r):
    n=dict(r);n['employee_id']=pr._employee_id(n.get('name') or '')
    return pr._assignment_merge_key(n)
def amap(pr,p,month=JAN):
    result={}
    for r in p.get('assignments') or p.get('employees') or []:
        if month not in r.get('months',{}):continue
        k=key(pr,r)
        need(k not in result,'AMBIGUOUS_EFFECTIVE_ASSIGNMENT')
        result[k]=r['months'][month]
    return result
def parse_january(ws,pr):
    # Source has two deductions, two vacation cells, then sick leave and advance.
    # The unchanged algorithm expects three deductions, two vacation cells, sick leave.
    h=lambda c:norm(ws[c+'2'].value)
    need('расчет' in h('O') and 'вычет' in h('T') and 'отпуск' in h('V') and 'больнич' in h('X') and 'аванс' in h('Y'),'JANUARY_HEADER_MISMATCH')
    def parsed():
        rows,errors=pr._sheet_records(ws);need(not errors,'JANUARY_FORMULA_ERROR')
        return amap(pr,{'assignments':pr._combine_assignments({JAN:rows})})
    raw=parsed()
    # Temporary values-only normalization. No cell in the original book is written.
    for i in range(2,ws.max_row+1):
        a,b,c=(ws.cell(i,j).value for j in (22,23,24))
        ws.cell(i,22).value=None;ws.cell(i,23).value=a;ws.cell(i,24).value=b;ws.cell(i,25).value=c
    fixed=parsed()
    need(cents(sum(raw.values()))==OLD and cents(sum(fixed.values()))==NEW,'ACCOUNTANT_TOTAL_CHANGED')
    need(set(fixed)<=set(raw),'UNEXPECTED_NEW_JANUARY_ASSIGNMENT')
    changed={k:(raw.get(k,0),fixed.get(k,0)) for k in raw if cents(raw[k])!=cents(fixed.get(k,0))}
    need(len(raw)==58 and len(fixed)==57 and len(changed)==30,'JANUARY_SOURCE_ROWS_CHANGED')
    need(cents(sum(b-a for a,b in changed.values()))==NEW-OLD,'JANUARY_DELTA_CHANGED')
    return raw,fixed,changed
def source_projection(pr,reg,book):
    from openpyxl import load_workbook
    raw=reg.fot_snapshot(book);w=load_workbook(io.BytesIO(raw),data_only=True)
    try:
        sheets=[ws for ws in w if re.fullmatch(r'расч[её]т[ _]+зп[ _]+январь\s*(26|2026)\s*',ws.title.casefold())]
        need(len(sheets)==1,'JANUARY_SOURCE_MISSING_OR_DUPLICATED')
        return parse_january(sheets[0],pr)
    finally:w.close()
def same_cents(a,b):return cents(a)==cents(b)
def patch_payroll(p,pr,changes):
    """Update only preexisting Jan rows proved equal to raw accountant values.
    All non-January amounts, stable IDs, roles, dates and existing payment IDs stay intact."""
    src=deepcopy(p);out=deepcopy(p)
    rr=out.get('assignments') or out.get('employees') or []
    if not rr:return out,0
    before=src.get('assignments') or src.get('employees') or []
    got={}
    for r in rr:
        k=key(pr,r)
        if k not in changes or JAN not in r['months']:continue
        a,b=changes[k]
        if same_cents(r['months'][JAN],b):continue
        if not same_cents(r['months'][JAN],a):continue
        need(k not in got,'DUPLICATE_JANUARY_SOURCE_ASSIGNMENT')
        need(r['assignment_id'] not in {x[0] for x in got.values()},'DUPLICATE_SOURCE_ID')
        got[k]=(r['assignment_id'],r['months'][JAN],b)
        r['months'][JAN]=b
        r['total']=sum(float(v or 0) for v in r['months'].values())
    if not got:return p,0
    changed_ids={v[0] for v in got.values()}
    old_by_id={r['assignment_id']:r for r in before};new_by_id={r['assignment_id']:r for r in rr}
    need(len(old_by_id)==len(before) and len(new_by_id)==len(rr),'DUPLICATE_SOURCE_ID')
    if 'assignments' in out:out['assignments']=rr
    if 'employees' in out:
        need(src['employees']==before,'SOURCE_ASSIGNMENT_MIRROR_CHANGED')
        out['employees']=deepcopy(rr)
    employees={new_by_id[i]['employee_id'] for i in changed_ids}
    groups={new_by_id[i]['group'] for i in changed_ids}
    need('people' in out and 'groups' in out and 'payments' in out and 'total_by_month' in out,'SOURCE_PROJECTION_MISSING')
    for emp in employees:
        ps=[x for x in out['people'] if x['employee_id']==emp]
        need(len(ps)==1,'SOURCE_PERSON_ID')
        q=ps[0];old=sum(r['months'].get(JAN,0) or 0 for r in before if r['employee_id']==emp);new=sum(r['months'].get(JAN,0) or 0 for r in rr if r['employee_id']==emp)
        need(JAN in q['months'] and same_cents(q['months'][JAN],old),'PERSON_JANUARY_INCONSISTENT')
        q['months'][JAN]=new;q['total']=sum(float(v or 0) for v in q['months'].values())
    for g in groups:
        q=out['groups'][g];old=sum(r['months'].get(JAN,0) or 0 for r in before if r['group']==g);new=sum(r['months'].get(JAN,0) or 0 for r in rr if r['group']==g)
        need(JAN in q['months'] and same_cents(q['months'][JAN],old),'GROUP_JANUARY_INCONSISTENT')
        q['months'][JAN]=new;q['total']=sum(float(v or 0) for v in q['months'].values())
    old_total=sum(r['months'].get(JAN,0) or 0 for r in before);new_total=sum(r['months'].get(JAN,0) or 0 for r in rr)
    need(same_cents(out['total_by_month'][JAN],old_total),'SOURCE_JANUARY_TOTAL_INCONSISTENT')
    out['total_by_month'][JAN]=new_total;out['total']=sum(float(v or 0) for v in out['total_by_month'].values())
    # These are generated accrued-FOT projection rows, not transfers or bank payments.
    new_payments=[];seen=set()
    for r in out['payments']:
        ident=r['assignment_id']
        if r['month']!=JAN or ident not in changed_ids:
            new_payments.append(r);continue
        need(ident not in seen and same_cents(r['amount'],old_by_id[ident]['months'][JAN]),'SOURCE_ACCRUAL_PAYMENT_INCONSISTENT')
        seen.add(ident)
        proposals=[x for x in pr._payments([new_by_id[ident]],source=r['source']) if x['month']==JAN]
        if proposals:
            need(len(proposals)==1,'SOURCE_ACCRUAL_PAYMENT_DUPLICATE')
            new_payments.append({**r,'amount':proposals[0]['amount'],'payment_id':proposals[0]['payment_id']})
    need(seen==changed_ids,'MISSING_OLD_ACCRUAL_PAYMENT')
    out['payments']=new_payments
    need(len({x['payment_id'] for x in new_payments})==len(new_payments),'DUPLICATE_ACCRUAL_PAYMENT')
    for amount in (sum(x['total'] for x in out['people']),sum(x['total'] for x in out['groups'].values()),sum(x['total'] for x in rr),sum(x['amount'] for x in new_payments)):
        need(same_cents(amount,out['total']),'SOURCE_TOTAL_RECONCILIATION')
    need([x for x in src['payments'] if x['month']!=JAN]==[x for x in out['payments'] if x['month']!=JAN],'OTHER_ACCRUAL_PAYMENTS_CHANGED')
    for a,b in zip(before,rr):
        need({k:v for k,v in a.items() if k not in ('months','total')}=={k:v for k,v in b.items() if k not in ('months','total')},'ASSIGNMENT_IDENTITY_CHANGED')
        need({k:v for k,v in a['months'].items() if k!=JAN}=={k:v for k,v in b['months'].items() if k!=JAN},'OTHER_MONTH_CHANGED')
    return out,len(changed_ids)
def payroll_invariants(pr,before,after,changes,require_full):
    b=amap(pr,before);a=amap(pr,after)
    for k,(old,new) in changes.items():
        need(k in b and k in a and cents(b[k]) in (cents(old),cents(new)) and same_cents(a[k],new),'JANUARY_EFFECTIVE_ASSIGNMENT_NOT_PROVED')
    need({k:v for k,v in b.items() if k not in changes}=={k:v for k,v in a.items() if k not in changes},'UNAFFECTED_JANUARY_ASSIGNMENT_CHANGED')
    need(same_cents(sum(a.values()),NEW/100),'EFFECTIVE_JANUARY_TOTAL')
    if require_full:need(cents(sum(b.values())) in (OLD,NEW),'EFFECTIVE_JANUARY_BASE_TOTAL')
    for field in ('period','partial_period','month_status','month_errors'):
        need(before.get(field)==after.get(field),'PAYROLL_PERIOD_CHANGED')
    def nonjan(p):
        return {r['assignment_id']:({k:v for k,v in r.items() if k not in ('months','total')},{m:v for m,v in r['months'].items() if m!=JAN}) for r in p.get('assignments') or p.get('employees') or []}
    need(nonjan(before)==nonjan(after),'EFFECTIVE_OTHER_MONTH_OR_ID_CHANGED')
    need([r for r in before.get('payments',[]) if r['month']!=JAN]==[r for r in after.get('payments',[]) if r['month']!=JAN],'EFFECTIVE_OTHER_ACCRUALS_CHANGED')
    for m in set(before.get('total_by_month',{}))|set(after.get('total_by_month',{})):
        if m!=JAN:need(before['total_by_month'].get(m)==after['total_by_month'].get(m),'EFFECTIVE_OTHER_TOTAL_CHANGED')
def effective(pr,econ,fot,paths,payloads):
    """Invoke the unchanged consumers with private candidate inputs in this process only."""
    data_path,reg_path,local_path=paths
    oldpath=econ.DATA_PATH;oldload=pr.load_registry;oldread=fot.read_json
    with tempfile.TemporaryDirectory(prefix='az-jan-fot-candidate-') as d:
        p=Path(d)/'economics-control.json';p.write_bytes(canonical(payloads[data_path]));p.chmod(0o600)
        try:
            econ.DATA_PATH=p
            pr.load_registry=lambda *a,**k:deepcopy(payloads[reg_path])
            fot.read_json=lambda p,default:deepcopy(payloads[local_path]) if Path(p)==local_path and payloads[local_path] is not None else (default if Path(p)==local_path else oldread(p,default))
            result=fot.payroll_sources()
            dashboard=econ._load_data()['payroll']
            return result,dashboard
        finally:
            econ.DATA_PATH=oldpath;pr.load_registry=oldload;fot.read_json=oldread
def private_backup(p,b):
    d=p.parent/'finance-january-backups';d.mkdir(mode=0o700,exist_ok=True)
    s=d.lstat();need(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,'BACKUP_DIRECTORY')
    fd,name=tempfile.mkstemp(prefix=p.name+'.r1-',dir=d)
    with os.fdopen(fd,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    return Path(name)
def atomic(p,b,original_stat):
    fd,tmp=tempfile.mkstemp(prefix='.az-jan-r1-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(original_stat.st_mode))
            if os.fstat(f.fileno()).st_gid!=original_stat.st_gid:os.fchown(f.fileno(),-1,original_stat.st_gid)
            f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p);tmp=None
        fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if tmp:os.unlink(tmp)
def totals(fot,source,manual):
    result={}
    for m in [JAN,*EXPECTED_MONTHS,'2026-12']:
        rows,closed,_=fot.payroll_month(m,source,manual)
        need(len({r['id'] for r in rows})==len(rows),'EFFECTIVE_DUPLICATE_ID')
        result[m]=cents(fot.sum_known([fot.amount(r['amount']) for r in rows if r.get('included')])) if closed else None
    return result
def correction(reg,pr,econ,fot):
    with reg.locked(),fot.lock('payroll'):
        book=reg.load('payroll');need(book is not None,'PAYROLL_REGISTER_MISSING')
        raw,fixed,changes=source_projection(pr,reg,book)
        emit('JANUARY_SOURCE_CONTROL',{'raw_kopecks':cents(sum(raw.values())),'corrected_kopecks':cents(sum(fixed.values())),'corrected_assignments':len(changes),'source_sha256':book['source_sha'],'source_formulas_unchanged':True})
        manual=fot.load_manual();need(JAN not in manual.get('months',{}),'MANUAL_JANUARY_OVERRIDE_DO_NOT_REPLACE')
        paths=(econ.DATA_PATH,pr.DATA_PATH,fot.STATE/'payroll-import.json')
        saved={p:contents(p) for p in paths}
        need(saved[paths[0]] is not None,'BASE_ECONOMICS_MISSING')
        initial={p:json.loads(b) if b is not None else None for p,b in saved.items()}
        current=fot.payroll_sources();dash=econ._load_data()['payroll']
        staged_current,staged_dash=effective(pr,econ,fot,paths,initial)
        need(staged_current==current and staged_dash==dash,'SOURCE_PROJECTION_BASELINE')
        t=totals(fot,current,manual)
        need(t[JAN] in (OLD,NEW) and all(t[m]==v for m,v in EXPECTED_MONTHS.items()) and t['2026-12'] is None,'FOT_MONTH_BASELINE_CHANGED')
        # There may be multiple historic source copies; correct only copies
        # that carry proved old values. Prefer a plan fixing both existing consumers,
        # without touching a separate nonmatching legacy summary by assumption.
        possible={};counts_by_path={}
        for p,original in initial.items():
            obj=deepcopy(original)
            if obj is None or not obj.get('payroll'):continue
            payroll=obj['payroll']
            try:
                projected,n=patch_payroll(payroll,pr,changes)
                if not n:continue
                obj['payroll']=projected
                obj['january_2026_input_correction']={'source_sha256':book['source_sha'],'normalization':'01/2026 V:W vacation -> W:X, X sick -> Y, Y advance excluded, V deduction absent','changed_assignments':n,'applied_at':datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat(timespec='seconds')}
                if p==paths[0]:
                    control=econ._validate_payload(obj)
                    obj['control'].update(control)
                    need(obj['opu']==initial[p]['opu'],'OPU_CHANGED')
                possible[p]=obj;counts_by_path[p]=n
            except ValueError as ex:
                emit('JANUARY_SOURCE_COPY_NOT_SAFE',{'file':p.name,'code':str(ex) if re.fullmatch(r'[A-Z0-9_]+',str(ex)) else 'INCONSISTENT_SOURCE'})
        from itertools import combinations
        selected=None;errors=Counter()
        for size in range(len(possible)+1):
            for subset in combinations(possible,size):
                cand=dict(initial);cand.update({p:possible[p] for p in subset})
                try:
                    fc,dc=effective(pr,econ,fot,paths,cand)
                    payroll_invariants(pr,current,fc,changes,True)
                    nt=totals(fot,fc,manual)
                    need(nt[JAN]==NEW and all(nt[m]==t[m] for m in t if m!=JAN),'FOT_OTHER_MONTH_CHANGED')
                except ValueError as ex:
                    errors[str(ex) if re.fullmatch(r'[A-Z0-9_]+',str(ex)) else 'FOT_INVARIANT']+=1;continue
                try:
                    payroll_invariants(pr,dash,dc,changes,True)
                    score=2;status='CORRECTED'
                except ValueError:
                    # An independently sourced dashboard cannot be assumed
                    # to carry the same accrual measure. Leave it byte-semantically
                    # unchanged unless all Jan assignments match the accountant.
                    if dc!=dash:continue
                    score=1;status='INDEPENDENT_SOURCE_UNCHANGED'
                # Prefer exact complete dashboard correction; then fewest files.
                if selected is None or score>selected[0]:
                    selected=(score,cand,subset,fc,dc,nt,status)
            if selected and selected[0]==2:break
        if selected is None:emit('JANUARY_PLAN_REJECTED',dict(errors));raise ValueError('NO_PROVED_JANUARY_DATA_PLAN')
        _,candidate,subset,new_current,new_dash,nt,dash_status=selected
        changed_files={p:counts_by_path[p] for p in subset}
        emit('JANUARY_DASHBOARD_CONTROL',{'status':dash_status,'before_kopecks':cents(dash.get('total_by_month',{}).get(JAN)),'after_kopecks':cents(new_dash.get('total_by_month',{}).get(JAN))})
        # Candidate replay must be a no-op across every source.
        for p,obj in candidate.items():
            if p in changed_files and obj and obj.get('payroll'):need(patch_payroll(obj['payroll'],pr,changes)[1]==0,'REPLAY_NOT_IDEMPOTENT')
        need(all(contents(p)==saved[p] for p in paths),'CONCURRENT_SOURCE_CHANGE')
        backups={};replacement={};meta={}
        for p in changed_files:
            st=p.lstat();need(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid(),'SOURCE_FILE_PERMISSIONS')
            meta[p]=st;backups[p]=private_backup(p,saved[p]);replacement[p]=canonical(candidate[p])
        applied=[]
        try:
            for p in changed_files:
                need(contents(p)==saved[p],'CONCURRENT_SOURCE_CHANGE')
                atomic(p,replacement[p],meta[p]);applied.append(p)
                need(contents(p)==replacement[p],'SOURCE_READBACK')
            # Verify actual installed consumers, not just the temporary projections.
            need(fot.payroll_sources()==new_current and econ._load_data()['payroll']==new_dash,'LIVE_FOT_READBACK')
            need(totals(fot,fot.payroll_sources(),manual)==nt,'LIVE_FOT_TOTALS')
            need(all(contents(p)==(replacement[p] if p in replacement else saved[p]) for p in paths),'SOURCE_READBACK')
        except BaseException:
            for p in reversed(applied):
                if contents(p)==replacement[p]:atomic(p,saved[p],meta[p])
                else:emit('ROLLBACK_CONCURRENT_REVIEW',p.name)
            raise
        for p,b in backups.items():emit('BACKUP',{'file':p.name,'path':str(b)})
        emit('FOT_JANUARY_R1',{'status':'APPLIED' if changed_files else 'ALREADY_APPLIED','files':{p.name:n for p,n in changed_files.items()},'before_kopecks':t[JAN],'after_kopecks':nt[JAN],'delta_kopecks':NEW-OLD,'other_months_unchanged':True,'december_open':True,'actual_cash_payments_unchanged':True,'formula_code_unchanged':True,'readback':True,'dashboard':dash_status})
        return new_current
def prosthetics_search(source,manual,reg,bank,pay):
    # Inventory only, since the current ZTL/IDENT stream is received payments,
    # and accountant cash entries do not establish doctor-specific accrued cost.
    pat=re.compile(r'протет|зуботех|зтл|лаборатор',re.I)
    doctors={norm(r['name']) for r in source.get('assignments',[]) if r.get('group')=='Врачи' and len(norm(r['name']).split())>=2}
    surnames={n.split()[0] for n in doctors}
    def mentions(t):
        t=' '+re.sub(r'[^а-яa-z0-9]+',' ',norm(t))+' '
        return any(' '+n+' ' in t for n in doctors),any(' '+n+' ' in t for n in surnames)
    def count(matches,t):
        if not pat.search(t):return
        f,s=mentions(t);matches['lab_related_rows']+=1
        matches['doctor_full_name_mentions']+=int(f);matches['doctor_surname_mentions']+=int(s)
    book=reg.load('payments');need(book is not None,'PAYMENT_BOOK_MISSING');r=Counter()
    for ix,s in enumerate(book['sheets']):
        if not s['title'].strip().endswith('2026') or not s.get('headers'):continue
        names=s['headers'];cols=[c for c,n in names.items() if n in ('Контрагент','Назначение платежа','Статья расходов','Комментарий','Направление','Статья затрат для финансистов')]
        for row in reg.data_rows(book,ix):
            if f'{ix}:{row}' in book['archived']:continue
            text=' '.join(str(s['cells'].get(c+str(row),{}).get('v') or '') for c in cols)
            count(r,text)
    emit('PROSTHETICS_ACCOUNTANT_PAYMENT_REGISTER',dict(r))
    st=bank.load_state();br=Counter()
    for x in st['records'].values():
        if x['date'].startswith('2026-') and x['debit']>0 and not x['credit'] and not x.get('own_owner'):
            count(br,str(x.get('name',''))+' '+str(x.get('purpose','')))
    emit('PROSTHETICS_BANK',dict(br))
    sr=Counter()
    for x in pay.load()['rows'].values():
        text=' '.join(str(x.get(k) or '') for k in ('supplier','recognized_purpose','comment','note','raw_text','raw'))
        count(sr,text)
    emit('PROSTHETICS_INVOICE_REGISTER',dict(sr))
    emit('PROSTHETICS_EXISTING_DOCTOR_COSTS',{'monthly_counts':{m:len(v) for m,v in manual.get('prosthetics',{}).items() if m.startswith('2026-')},'no_automatic_cost_allocation':True,'requires_accrual_date_doctor_and_cost':True,'read_only':True})
def main():
    need(os.geteuid()!=0 and os.uname().nodename.split('.')[0]=='vdska' and Path.cwd()==ROOT,'WRONG_RUNTIME')
    for name,h in EXPECTED.items():need(sha_file(ROOT/name)==h,'RUNTIME_VERSION_CHANGED')
    sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True;app_stub()
    import book_registry as reg,payroll_registry as pr,economics_control as econ,doctor_economics as fot
    import bank_bookkeeping as bank,payment_schedule as pay
    # Files that must not be modified by this task, including invoice and actual payment records.
    watch=[reg.STATE/'payroll.enc',reg.STATE/'payments.enc',bank.STATE/'ledger.enc',STATE/'payment-schedule-v1/schedule.enc',fot.STATE/'payroll-input.json',fot.STATE/'snapshot.json']
    before={p:sha_file(p) for p in watch}
    fixed=correction(reg,pr,econ,fot)
    try:prosthetics_search(fixed,fot.load_manual(),reg,bank,pay)
    except Exception as e:emit('PROSTHETICS_SEARCH_BLOCKED',{'error':type(e).__name__})
    need(all(sha_file(p)==h for p,h in before.items()),'PROTECTED_STATE_CONCURRENT_CHANGE')
    need(all(sha_file(ROOT/name)==h for name,h in EXPECTED.items()),'RUNTIME_SOURCE_CHANGED')
    emit('AZ_FOT_JANUARY_R1_COMPLETE',{'status':'PASS','january_kopecks':NEW,'source_registers_and_formulas_unchanged':True,'bank_schedule_prosthetics_unchanged':True,'other_services_unchanged':True,'service_restart':False})
if __name__=='__main__':
    try:main()
    except Exception as e:
        tb=e.__traceback__
        while tb and tb.tb_next:tb=tb.tb_next
        emit('AZ_FOT_JANUARY_R1_STOP',{'error':type(e).__name__,'code':str(e) if isinstance(e,ValueError) and re.fullmatch(r'[A-Z0-9_]+',str(e)) else None,'line':tb.tb_lineno if tb else None})
        sys.exit(1)
