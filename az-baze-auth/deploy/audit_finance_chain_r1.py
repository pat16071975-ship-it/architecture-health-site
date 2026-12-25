"""AZ-BAZE accounting 2026 audit. No application writes, imports, payments, network or service actions."""
import ast,base64,calendar,hashlib,io,json,os,re,sqlite3,sys,tempfile,types
from collections import Counter,defaultdict
from datetime import date,datetime
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
from copy import deepcopy

R=Path('/opt/az-baze-auth')
YEAR=2026
MONTHS=[f'{YEAR}-{m:02d}' for m in range(1,13)]
ASOF=datetime.now(ZoneInfo('Asia/Novosibirsk')).date()
EXPECTED={
'bank_ledger.py':'5af6cf4aa8d6a614e44a192581975b236cb4fa97632d38ec5818d6ebe9049263',
'bank_bookkeeping.py':'84dfd387abbe1a701af38034f3cc09511625a12266f64be0d2d483e41b6cb5dc',
'bank_registry.py':'e340a07e0c501cec8b214ac0f5374601062400d724d5cca3826b2b805e3cac7a',
'payment_schedule.py':'c178fe4ab298bb398304b5666fd7e5692af5b560a1b65e89bfcfb2c48a9a20ec',
'book_registry.py':'c8815b0c29cf0a6e1eea1d24ce727422dbbfefb6e901cb51d63761704b3e8c74',
'book_repair.py':'b22dc0a6c14d692333f853c1af2d2faf496f13451309378613b3c87b93dca611',
'book_google_source.py':'8db7eb7baa053b83f05396575416f5ae7ce8eac629e9d033c66db39d3fb8fdee',
'book_formula.py':'42402c108d7842c40f027ef4f09b84d250fb835c651cf774603d46170d4237d7',
'unified_bookkeeping.py':'5fd8041552e56038ef75d6cc49012d01e13bbbc50c69c2f73e08471bdff078db'}
STATE=Path('/var/lib/az-baze')
WATCH=[STATE/'bank-bookkeeping-v1/ledger.enc',STATE/'bookkeeping-registers-v1/payments.enc',
       STATE/'bookkeeping-registers-v1/payroll.enc',STATE/'payment-schedule-v1/schedule.enc',
       STATE/'economics-control.json',STATE/'payroll-registry.json',
       STATE/'doctor-economics-v1/payroll-input.json',STATE/'doctor-economics-v1/payroll-import.json',
       STATE/'doctor-economics-v1/snapshot.json']
ISSUES=Counter(); REVIEWS=Counter(); BLOCKED=Counter()
def emit(k,data):print(k+'='+json.dumps(data,ensure_ascii=False,separators=(',',':'),sort_keys=True,default=str),flush=True)
def digest(b):return hashlib.sha256(b).hexdigest()
def hashfile(p):return digest(p.read_bytes()) if p.is_file() else None
def check(ok,key):
    if not ok:ISSUES[key]+=1
def review(key,count=1):
    if count:REVIEWS[key]+=count
def sumfield(rows,key):return sum(r.get(key,0) or 0 for r in rows)
def countsum(rows,field='debit'):
    return {'count':len(rows),'kopecks':sumfield(rows,field)}
def cents(v):
    if v is None or v=='' or isinstance(v,bool):return None
    d=Decimal(str(v))
    if not d.is_finite():return None
    return int(d.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)*100)
def delta(a,b):return None if a is None or b is None else a-b
def yearrows(rows):return [r for r in rows if str(r.get('date','')).startswith(str(YEAR)+'-')]
def step(name,fn,*args):
    try:return fn(*args)
    except Exception as e:
        # Never echo detailed exceptions or source values (payroll, commercial docs, tokens).
        BLOCKED[name]+=1
        tb=e.__traceback__
        while tb and tb.tb_next:tb=tb.tb_next
        location={'file':Path(tb.tb_frame.f_code.co_filename).name,'line':tb.tb_lineno} if tb else {}
        emit('AUDIT_SECTION_BLOCKED',{'section':name,'error_class':type(e).__name__,**location});return None

def protect(sandbox):
    """Allow scratch-only openpyxl temporary files; block filesystem mutations, subprocess, network and writable DB."""
    root=Path(sandbox).resolve()
    tempfile.tempdir=str(root)
    def inside(p):
        if isinstance(p,int):
            try:return Path(os.readlink(f'/proc/self/fd/{p}')).resolve().is_relative_to(root)
            except OSError:return False
        if not isinstance(p,(str,bytes,os.PathLike)):return False
        return Path(os.fsdecode(p)).resolve().is_relative_to(root)
    def hook(event,args):
        if event=='open':
            p,mode,flags=args
            if (flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)) and not inside(p):
                raise PermissionError('AUDIT_READ_ONLY')
        elif event in ('os.remove','os.rmdir','os.mkdir','os.chmod','os.chown','os.truncate','os.utime','os.setxattr','os.removexattr'):
            if not inside(args[0]):raise PermissionError('AUDIT_READ_ONLY')
        elif event in ('os.rename','os.link','os.symlink'):
            if not all(inside(p) for p in args[:2]):raise PermissionError('AUDIT_READ_ONLY')
        elif event.startswith(('subprocess.','socket.connect','socket.bind','socket.getaddrinfo','os.exec','os.spawn','os.posix_spawn','os.system','os.fork','os.kill')):
            raise PermissionError('AUDIT_NO_EXTERNAL_ACTION')
        elif event=='sqlite3.connect':
            path=str(args[0])
            if not (path.startswith('file:') and 'mode=ro' in path):raise PermissionError('AUDIT_READ_ONLY_SQLITE')
    sys.addaudithook(hook)

def legacy_app_stub(dbpath,site):
    # Import the real reporting modules without importing app.py, whose module-level
    # create_app() initializes production state. Only the read-only DB hook is usable.
    a=types.ModuleType('app');a.DB_PATH=dbpath;a.SITE_ROOT=site;a.BASE_DIR=R
    def forbidden(*args,**kw):raise PermissionError('AUDIT_NO_APP_ACTION')
    def connect():
        if Path(str(dbpath)+'-wal').exists() and not Path(str(dbpath)+'-shm').exists():raise PermissionError('AUDIT_SQLITE_SHM_MISSING')
        conn=sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True,timeout=5)
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON')
        return conn
    a.db=connect
    a.iso_now=lambda:datetime.now(ZoneInfo('Asia/Novosibirsk')).isoformat()
    # Other application symbols are route/authorization placeholders, never invoked.
    for p in R.glob('*.py'):
        try:
            t=ast.parse(p.read_text(encoding='utf-8'))
            for n in ast.walk(t):
                if isinstance(n,ast.ImportFrom) and n.module=='app':
                    for alias in n.names:
                        if alias.name!='*' and not hasattr(a,alias.name):setattr(a,alias.name,forbidden)
        except (OSError,SyntaxError,UnicodeError):pass
    sys.modules['app']=a
    return connect

def audit_bank(st,l):
    rec=st['records'];actual=yearrows(rec.values());debits=[r for r in actual if r['debit']>0];credits=[r for r in actual if r['credit']>0]
    immutable=('id','account','last4','date','doc','debit','credit','counter_hash','own_owner','name','purpose','type')
    for k,r in rec.items():
        check(k==r['id']==l.digest([r['account'],r['date'],r['doc'],'debit' if r['debit'] else 'credit']),'BANK_ID')
        check(r['fingerprint']==l.digest({f:r[f] for f in immutable}),'BANK_FINGERPRINT')
        check(min(r['debit'],r['credit'])>=0 and (r['debit']>0)!=(r['credit']>0),'BANK_DIRECTION')
        check(r['category'] in (l.DEBIT if r['debit'] else l.CREDIT),'BANK_CATEGORY_DIRECTION')
        if r.get('own_owner') or r.get('counter_hash') in st['accounts']:
            if l.expense_article(r['category']):review('OWN_ACCOUNT_AS_EXPENSE')
    seen=set();sources=defaultdict(list)
    for k,s in st['sources'].items():
        sources[s['account']].append(s);check(k==l.digest(s),'BANK_SOURCE_ID')
        ids=[i for i,f in s['operations']];check(len(ids)==len(set(ids)),'BANK_DUPLICATE_IN_SOURCE')
        rows=[]
        for i,f in s['operations']:
            r=rec.get(i);check(bool(r),'BANK_SOURCE_ORPHAN')
            if r:
                check(r['fingerprint']==f and r['account']==s['account'] and s['from']<=r['date']<=s['to'],'BANK_SOURCE_RECORD')
                rows.append(r);seen.add(i)
        c=s['control']
        check(sumfield(rows,'debit')==c['debit'] and sumfield(rows,'credit')==c['credit'] and c['opening']+c['credit']-c['debit']==c['closing'],'BANK_STATEMENT_CONTROL')
    check(seen==set(rec),'BANK_RECORD_WITHOUT_SOURCE')
    for ss in sources.values():
        for j,a in enumerate(ss):
            for b in ss[j+1:]:
                start=max(a['from'],b['from']);end=min(a['to'],b['to'])
                if start<=end:
                    def interval(x):return {(i,f) for i,f in x['operations'] if i in rec and start<=rec[i]['date']<=end}
                    check(interval(a)==interval(b),'BANK_OVERLAP_CONFLICT')
    summary=l.summarize(st,YEAR,ASOF.isoformat())
    monthly={}
    for m in MONTHS:
        d=[r for r in debits if r['date'].startswith(m)];c=[r for r in credits if r['date'].startswith(m)]
        mm={'coverage':summary['months'][int(m[-2:])-1]['status'],'debit':countsum(d),'credit':countsum(c,'credit')}
        for g in ('expense','other','review'):
            z=[r for r in d if l.CATEGORIES[r['category']][0]==g]
            mm[g]=countsum(z)
            group=next(x for x in summary['groups'] if x['key']==g)
            value=group['total']['values'][int(m[-2:])-1]
            check(value==mm[g]['kopecks'] or value is None and not z,'BANK_MONTH_REPORT_MISMATCH')
        check(sum(mm[g]['kopecks'] for g in ('expense','other','review'))==mm['debit']['kopecks'],'BANK_MONTH_DOUBLE_COUNT')
        group=next(x for x in summary['groups'] if x['key']=='income')
        check(group['total']['values'][int(m[-2:])-1]==mm['credit']['kopecks'] or not c and group['total']['values'][int(m[-2:])-1] is None,'BANK_MONTH_CREDIT_MISMATCH')
        mm['unallocated']=countsum([r for r in d if r['category']=='review'])
        monthly[m]=mm;emit('BANK_MONTH',{'month':m,**mm})
    groups={g:countsum([r for r in debits if l.CATEGORIES[r['category']][0]==g]) for g in ('expense','other','review')}
    for g,v in groups.items():check(next(x for x in summary['groups'] if x['key']==g)['total']['total']==v['kopecks'],'BANK_YEAR_REPORT_MISMATCH')
    cats={k:countsum([r for r in debits if r['category']==k]) for k in sorted(l.DEBIT) if any(r['category']==k for r in debits)}
    status=Counter(r['status'] for r in debits)
    registry_changed=[r for r in debits if any(h.get('action')=='registry_match' for h in r.get('history',[]))]
    emit('BANK_REGISTRY_CLASSIFICATION_HISTORY',{'ever_classified_by_registry':countsum(registry_changed),'still_registry_reason':countsum([r for r in registry_changed if r.get('reason')=='Подтверждено по реестру оплат']),'current_expense':countsum([r for r in registry_changed if l.expense_article(r['category'])]),'current_unallocated':countsum([r for r in registry_changed if r['category']=='review'])})
    emit('BANK_YEAR',{'records':len(actual),'accounts':len(st['accounts']),'statements':len(st['sources']),'last':summary['last'],'full_months':summary['count_full'],'debit':countsum(debits),'credit':countsum(credits,'credit'),'groups':groups,'statuses':dict(status),'categories':cats})
    return monthly

def audit_book(b,reg,kind):
    if not b:raise ValueError('PRIVATE_IMPORT_REQUIRED')
    check(b['kind']==kind and digest(base64.b64decode(b['source'],validate=True))==b['source_sha'],'ORIGINAL_HASH_'+kind)
    # audit() mutates only sheet audit metadata; use an in-memory copy.
    stats,bad=reg.audit(deepcopy(b),live=True)
    bymonth=Counter()
    for x in bad:bymonth[b['sheets'][x['sheet']]['title']]+=1
    check(not bad,'FORMULA_ERRORS_'+kind)
    emit('FORMULA_'+kind.upper(),{'sheets':len(b['sheets']),'stats':stats,'issues':len(bad),'issue_sheets':dict(bymonth),'stored_issues':len(b.get('formula_issues',[])),'archives':len(b.get('archived',[]))})

def audit_matching(st,b,reg,matching,l):
    raw=reg.matching_xlsx(b);source,sc=matching.sources(raw)
    proposals,counts=matching.proposals(st,raw)
    classified=counts['classified_rows'];unresolved=counts['unresolved_rows']
    ids=[x['id'] for x in proposals+classified];check(len(ids)==len(set(ids)),'MATCH_DUPLICATE_BANK_CLAIM')
    eligible=[x for x in source if x['year']==YEAR];eligible_actual=[x for x in source if x['date'].startswith(str(YEAR)+'-')]
    srcbywhere={w:x for x in source for w in x['where'].split('; ')}
    evidence=st.get('registry_evidence',{});linked=[];occupied=defaultdict(set);stale=Counter()
    for ident,ev in evidence.items():
        r=st['records'].get(ident)
        check(bool(r),'REGISTRY_LINK_ORPHAN_BANK')
        if not r:continue
        check(ev['source']==b['source_sha'],'REGISTRY_LINK_SOURCE_HASH')
        check(sumfield(ev['rows'],'amount')==r['debit'],'REGISTRY_LINK_AMOUNT_SUM')
        parts=[]
        for part in ev['rows']:
            for where in part['where'].split('; '):
                occupied[where].add(ident);parts.append(where)
                live=srcbywhere.get(where)
                if not live:stale['missing_or_edited_row']+=1
                elif live['amount']!=part['amount'] or live['date']!=part['date'] or matching.name_quality(live['name'],part['name'])<95:stale['changed_payment_data']+=1
        check(len(parts)==len(set(parts)),'REGISTRY_LINK_REPEATED_ROW')
        if ev.get('article')!=r['category']:stale['changed_bank_article']+=1
        if r['date'].startswith(str(YEAR)+'-'):linked.append(r)
    check(all(len(v)==1 for v in occupied.values()),'REGISTRY_ROW_REUSED_ACROSS_BANK_PAYMENTS')
    for k,v in stale.items():review('REGISTRY_LINK_'+k,v)
    p=yearrows(proposals);already=yearrows(classified)
    def locations(x):return {w for part in (x.get('source_rows') or [x]) for w in part['where'].split('; ')}
    def available(x):return x['id'] not in evidence and not any(w in occupied for w in locations(x))
    auto=[x for x in p if x['default'] and x['strong'] and available(x)]
    linkable=[x for x in already if x['strong'] and available(x)]
    conflicting=[x for x in already if 'расхождение' in x.get('comparison','').casefold()]
    unmapped=[x for x in p if not x.get('category')]
    grouped=[x for x in p+already if x.get('source_rows')]
    review('BANK_UNALLOCATED_EXACT_CANDIDATES',len(auto))
    review('BANK_EXISTING_STRONG_LINK_CANDIDATES',len(linkable))
    review('BANK_ARTICLE_CONFLICTS',len(conflicting))
    unresolved26=[x for x in unresolved if x['year']==YEAR]
    unresolved_by=Counter('ambiguous' if 'Несколько' in x.get('why','') else 'unmatched' for x in unresolved26)
    emit('REGISTRY_BANK_MATCH',{'source_year_sheet_rows':len(eligible),'source_actual_2026_rows':len(eligible_actual),'source_actual_2026_kopecks':sumfield(eligible_actual,'amount'),'source_latest':sc.get('source_latest'),'all_workbook_counts':{k:v for k,v in counts.items() if isinstance(v,(int,str))},'existing_evidence_2026':countsum(linked),'source_rows_in_existing_links':len(occupied),'linked_stale':dict(stale),'matched_classified_2026':countsum(already),'strong_existing_without_link':countsum(linkable),'conflicting_articles_2026':countsum(conflicting),'new_candidates_2026':countsum(p),'strong_unallocated_unoccupied':countsum(auto),'requires_review_or_already_linked':countsum([x for x in p if x not in auto]),'unmapped_article':countsum(unmapped),'grouped_bank_payments':countsum(grouped),'grouped_registry_rows':sum(len(x['source_rows']) for x in grouped),'unresolved_2026_by_reason':dict(unresolved_by),'unresolved_kopecks':sumfield(unresolved26,'amount')})
    for m in MONTHS:
        cc=[r for r in eligible_actual if r['date'].startswith(m)]
        emit('REGISTRY_MATCH_MONTH',{'month':m,'source':countsum(cc,'amount'),'linked':countsum([x for x in linked if x['date'].startswith(m)]),'auto_candidates':countsum([x for x in auto if x['date'].startswith(m)]),'review_candidates':countsum([x for x in p if x['date'].startswith(m) and x not in auto])})
    return evidence

def audit_schedule(st,b,s,p,reg,matching,l):
    rows=s['rows'];active=[r for r in rows.values() if r['state']!='cancelled'];files=defaultdict(set);inv=defaultdict(list)
    for k,r in rows.items():
        check(k==r['id'],'SCHEDULE_ID')
        check(sumfield(r['payment_log'],'amount')==r['paid'],'SCHEDULE_PAID_LOG_SUM')
        check((not r['paid'] or r['state']=='scheduled' and r['amount'] is not None and 0<=r['paid']<=r['amount']),'SCHEDULE_PAID_BOUND')
        check(all(x['amount']>0 and x['date']<=ASOF.isoformat() for x in r['payment_log']),'SCHEDULE_PAYMENT_LOG_INVALID')
        check(len({a['sha'] for a in r['attachments']})==len(r['attachments']),'SCHEDULE_ROW_ATTACHMENT_DUPLICATE')
        for a in r['attachments']:
            check(s['blobs'].get(a['sha'])==a['size'],'SCHEDULE_BLOB_INDEX')
            if r['state']!='cancelled':files[a['sha']].add(k)
        if r['state']!='cancelled' and p.normalize(r['number']) and r['doc_date']:
            inv[(p.normalize(r['number']),r['doc_date'],r['kind'])].append(r)
    check(all(len(v)==1 for v in files.values()),'SCHEDULE_SAME_FILE_ACTIVE_DUPLICATE')
    for key in files:
        raw=p.decrypted(p.blob_path(key),('AZ-PAYMENT-DOC:'+key).encode())
        check(digest(raw)==key and len(raw)==s['blobs'][key],'SCHEDULE_ORIGINAL_HASH')
    for group in inv.values():
        for i,a in enumerate(group):
            for z in group[i+1:]:
                same=(a['inn'] and z['inn'] and a['inn']==z['inn']) or (not(a['inn'] and z['inn']) and bool(p.normalize(a['supplier'])) and p.normalize(a['supplier'])==p.normalize(z['supplier']))
                check(not same,'SCHEDULE_SAME_INVOICE_ACTIVE_DUPLICATE')
    for k,ids in s['events'].items():check(all(i in rows for i in ids),'SCHEDULE_EVENT_ORPHAN')
    links=b['schedule_links'];check(len(links.values())==len(set(links.values())),'SCHEDULE_REUSED_REGISTRY_LINK')
    link_stats=Counter()
    for key,rid in links.items():
        i,j=map(int,key.split(':'));r=rows.get(rid)
        if not r or i>=len(b['sheets']) or j not in reg.data_rows(b,i) or key in b['archived']:
            link_stats['orphan_or_archived']+=1;continue
        sh=b['sheets'][i];h={v:k for k,v in sh['headers'].items()}
        def val(n):return sh['cells'].get(h.get(n,'')+str(j),{}).get('v')
        if r['state']=='cancelled':link_stats['cancelled_schedule']+=1
        if l.counterparty_key(val('Контрагент'))!=l.counterparty_key(r['supplier']):link_stats['supplier_changed']+=1
        try:
            if matching.registry_money(val('Сумма счета'))!=r['amount']:link_stats['invoice_amount_changed']+=1
        except ValueError:link_stats['invoice_amount_invalid']+=1
        bl=reg.bank_links(b,i,j,st)
        if bl:
            link_stats['with_bank_evidence']+=1
            if len(bl)!=1:check(False,'SCHEDULE_REGISTRY_MULTIPLE_BANK_IDS')
            else:
                # The evidence can be a multi-invoice bank debit: compare the row allocation, not full debit.
                where=f'{sh["title"].strip()} · строка {j}'
                allocations=[x['amount'] for x in bl[0]['evidence']['rows'] if where in x['where'].split('; ')]
                if len(allocations)==1 and r['paid']!=allocations[0]:link_stats['manual_paid_vs_bank_difference']+=1
        else:link_stats['without_bank_evidence']+=1
    for k,v in link_stats.items():
        if k not in ('with_bank_evidence','without_bank_evidence'):review('SCHEDULE_'+k,v)
    planned=[r for r in active if r['state']=='scheduled'];draft=[r for r in active if r['state']=='draft']
    emit('SCHEDULE_AUDIT',{'states':dict(Counter(r['state'] for r in rows.values())),'active_attachments':len(files),'origins_events':len(s['events']),'scheduled':countsum(planned,'amount'),'scheduled_paid':sumfield(planned,'paid'),'draft_preliminary':countsum(draft,'amount'),'registry_links':len(links),'link_status':dict(link_stats),'scheduled_without_registry_link':sum(r['id'] not in links.values() for r in planned),'manual_payment_records':sum(len(r['payment_log']) for r in rows.values()),'bank_paid_not_automatically_reentered':True})
    for m in MONTHS:
        due=[r for r in planned if r['due'].startswith(m)]
        paid=sum(x['amount'] for r in planned for x in r['payment_log'] if x['date'].startswith(m))
        if due or paid:emit('SCHEDULE_MONTH',{'month':m,'scheduled':countsum(due,'amount'),'remaining_kopecks':sum(r['amount']-r['paid'] for r in due),'manual_paid_kopecks':paid})

def audit_payroll(b,u,reg,pr):
    total_rows=0;merged=0;archived=0
    for ix,s in enumerate(b['sheets']):
        if not s['header']:continue
        meta,group_order=u.payroll_projection(b,ix)
        cols=u.payroll_columns(s);keys=['pay'+str(i) for i in range(len(cols))]
        items=[]
        for i,m in meta.items():
            if f'{ix}:{i}' in b['archived']:
                archived+=1;continue
            items.append({'selectable':True,'group':m['group'],'dentistry':u.is_dentistry(m['group']),**{k:u.display_cents(s['cells'].get(c+str(i),{}) if c else {},rounding=True) for k,c in zip(keys,cols)}})
            total_rows+=1;merged+=int(m['merged'])
        if not items:continue
        total=u.sum_columns(items,keys)
        groups=[u.sum_columns([r for r in items if r['group']==g],keys) for g in group_order]
        for j,t in enumerate(total):
            known=sum(g[j]['known'] for g in groups)
            check(known==t['known'] and sum(g[j]['missing'] for g in groups)==t['missing'] and (sum(g[j]['amount'] or 0 for g in groups) if known else None)==t['amount'],'PAYROLL_DEPARTMENT_SUM')
            check(t['known']+t['missing']==len(items),'PAYROLL_ROW_SUM')
        label=pr._month_from_title(s['title'])
        emit('PAYROLL_UI_TOTAL',{'sheet':s['title'],'month':label,'rows':len(items),'departments':sum(any(r['group']==g for r in items) for g in group_order),'columns_present':[bool(c) for c in cols],'totals':dict(zip(u.PAY_COLUMNS,total)),'dentistry':dict(zip(u.PAY_COLUMNS,u.sum_columns([r for r in items if r['dentistry']],keys)))})
    emit('PAYROLL_UI_TOTALS',{'calculation_rows':total_rows,'merged_position_rows':merged,'archived_rows_excluded_from_UI':archived,'source_summary_rows_not_added':True})

def audit_payroll_model(p,label):
    assignments=p.get('assignments') or p.get('employees') or []
    ids=[r.get('assignment_id') for r in assignments]
    check(all(ids) and len(ids)==len(set(ids)) or not assignments,label+'_ASSIGNMENT_ID')
    payments=p.get('payments') or [];pids=[r.get('payment_id') for r in payments]
    check(all(pids) and len(pids)==len(set(pids)) or not payments,label+'_PAYMENT_ID')
    totals=p.get('total_by_month') or {}
    for month,v in totals.items():
        actual=sum(Decimal(str(r['months'][month] or 0)) for r in assignments if month in (r.get('months') or {}))
        check(cents(actual)==cents(v),label+'_MONTH_ASSIGNMENT_TOTAL')
    if p.get('total') is not None:
        check(cents(sum(Decimal(str(v)) for v in totals.values()))==cents(p['total']),label+'_TOTAL')
        for k in ('people','groups','payments'):
            if k not in p:continue
            rr=p[k].values() if isinstance(p[k],dict) else p[k]
            vals=[r.get('amount' if k=='payments' else 'total') for r in rr]
            if all(v is not None for v in vals):check(cents(sum(Decimal(str(v)) for v in vals))==cents(p['total']),label+'_'+k.upper()+'_TOTAL')
    emit(label,{'assignments':len(assignments),'payments':len(payments),'closed_months':p.get('period',[]),'partial_months':p.get('partial_period',[]),'total_by_month_kopecks':{m:cents(v) for m,v in totals.items() if m in MONTHS}})

def audit_fot(b,reg,fot,st):
    import stat
    def verify_state_only():
        st=fot.STATE.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o700:raise ValueError('FOT_STATE')
    # Existing read_json calls ensure_state even for reads; retain the exact
    # ownership/mode checks, without calling mkdir on the live directory.
    fot.ensure_state=verify_state_only
    projected=fot.payroll_file_payload(reg.fot_snapshot(b))['payroll']
    current=fot.payroll_sources();manual=fot.load_manual()
    audit_payroll_model(projected,'PAYROLL_REGISTRY_FOT_PROJECTION')
    audit_payroll_model(current,'FOT_INSTALLED_SOURCE')
    actual=yearrows(st['records'].values())
    for month in MONTHS:
        pt=projected.get('total_by_month',{}).get(month)
        ct=current.get('total_by_month',{}).get(month)
        pclosed=month in projected.get('period',[]) and month not in projected.get('partial_period',[])
        cclosed=month in current.get('period',[]) and month not in current.get('partial_period',[])
        rr,closed,source=fot.payroll_month(month,current,manual)
        vals=[fot.amount(x['amount']) for x in rr if x.get('included')]
        actual_fot=cents(fot.sum_known(vals)) if closed else None
        check(len({r['id'] for r in rr})==len(rr),'FOT_EFFECTIVE_ASSIGNMENT_ID')
        gap=delta(cents(pt),actual_fot) if pclosed and closed else None
        if gap:review('FOT_REGISTRY_EFFECTIVE_DIFFERENCE')
        bank_pay=[r for r in actual if r['date'].startswith(month) and r['category']=='payroll']
        bank_tax=[r for r in actual if r['date'].startswith(month) and r['category']=='payroll_tax']
        emit('FOT_MONTH',{'month':month,'registry_closed':pclosed,'installed_source_closed':cclosed,'effective_closed':closed,'effective_source':source,'registry_accrued_kopecks':cents(pt) if pclosed else None,'installed_accrued_kopecks':cents(ct) if cclosed else None,'effective_accrued_kopecks':actual_fot,'registry_minus_effective_kopecks':gap,'included_assignments':len(vals),'missing_assignments':sum(v is None for v in vals),'bank_payments':countsum(bank_pay),'bank_payroll_tax':countsum(bank_tax),'bank_is_cashflow_not_accrual':True})
    d=fot.report_data(source=current,manual=manual)
    if not d['months']:review('DOCTOR_ECONOMICS_SNAPSHOT_MISSING')
    for month,mm in d['months'].items():
        if month not in MONTHS:continue
        rr=mm['finance'];n=Counter()
        for row in rr.values():
            paid,sal,prot=(fot.amount(row[k]) for k in ('paid','salary','prosthetics'))
            inc,margin=fot.profit(paid,sal,prot)
            alt,altmargin=fot.profit(paid,sal,Decimal(0)) if prot is None else (None,None)
            check(row['income']==inc and row['margin']==margin and row['incomeWithoutProsthetics']==alt and row['marginWithoutProsthetics']==altmargin,'DOCTOR_FINANCE_FORMULA')
            for k,v in row.items():
                if v is not None:n[k]+=1
        emit('DOCTOR_FINANCE_MONTH',{'month':month,'provider_count':len(rr),'providers_with_salary':n['salary'],'providers_with_paid':n['paid'],'providers_with_prosthetics':n['prosthetics'],'providers_with_income':n['income'],'providers_with_income_without_prosthetics':n['incomeWithoutProsthetics']})

def audit_opu(st,econ):
    if not econ.DATA_PATH.is_file():raise ValueError('OPU_SOURCE_MISSING')
    base=json.loads(econ.DATA_PATH.read_text(encoding='utf-8'))
    # Validate the original OPU payload using the installed rules, before any
    # overlay of employees from the newer payroll register.
    try:
        validation=econ._validate_payload(base)
        emit('OPU_ORIGINAL_CONTROL',{'status':validation['status'],'checks':validation['checks']})
    except ValueError:
        check(False,'OPU_ORIGINAL_CONTROL')
        emit('OPU_ORIGINAL_CONTROL',{'status':'DIFFERENCE'})
    data=econ._load_data(); opu=data['opu']
    for month in MONTHS:
        vals={k:cents(opu.get(k,{}).get(month)) for k in ('direct_expenses','indirect_expenses','revenue_net','materials','assistant_salary')}
        normalized=[x['months'].get(month) for x in opu['expense_lines'] if month in x['months']]
        source=(vals['direct_expenses']+vals['indirect_expenses']) if vals['direct_expenses'] is not None and vals['indirect_expenses'] is not None else None
        norm=cents(sum(Decimal(str(x)) for x in normalized)) if normalized and all(x is not None for x in normalized) else None
        if source is not None and norm is not None:check(econ._close(norm/100,source/100),'OPU_EXPENSE_LINES_TOTAL')
        debits=[r for r in st['records'].values() if r['date'].startswith(month) and r['debit'] and r['category'] in ('payroll','payroll_tax','marketing')]
        emit('OPU_MONTH',{'month':month,'source_kopecks':vals,'expense_lines_kopecks':norm,'expense_control_delta_kopecks':delta(norm,source),'bank_payroll_tax_ad_kopecks':sumfield(debits,'debit'),'not_combined_with_bank':True})

def audit_ads(st,ads,connect):
    with connect() as conn:
        store=ads._load_cost_store(conn)
        registry={r['source_key'] for r in ads._source_registry(conn,store)}
        links=st.get('advertising_links',{});by_period=defaultdict(list);valid=[]
        for ident,link in links.items():
            r=st['records'].get(ident)
            valid_record=r and r['category']=='marketing' and r['debit']>0 and not r['credit'] and not r.get('own_owner') and r.get('counter_hash') not in st['accounts']
            check(valid_record,'AD_LINK_INVALID_BANK_RECORD')
            if not valid_record:continue
            if link['source_key'] not in registry:review('AD_LINK_UNKNOWN_SOURCE')
            check(bool(re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',link['period'])),'AD_LINK_INVALID_PERIOD')
            by_period[link['period']].append(r);valid.append(r)
        all_marketing=[r for r in yearrows(st['records'].values()) if r['category']=='marketing']
        emit('AD_BANK_LINKS',{'sources':len(registry),'marketing_bank':countsum(all_marketing),'linked':countsum(yearrows(valid)),'unlinked':countsum([r for r in all_marketing if r['id'] not in links]),'links_do_not_create_ad_payments':True})
        review('AD_UNLINKED_BANK_OPERATIONS',sum(r['id'] not in links for r in all_marketing))
        for month in MONTHS:
            y,m=map(int,month.split('-'));first=date(y,m,1);last=min(date(y,m,calendar.monthrange(y,m)[1]),ASOF)
            if first>last:continue
            period=ads.advertising_monthly_costs.period_costs(ads._monthly_core,conn,first,last)
            report=ads._source_economics(conn,first,last,store)
            budget=report['budget'];cost=cents(period['total'])
            if period['complete']:
                check(cost==cents(Decimal(str(period['fixed']))+Decimal(str(period['direct']))),'AD_PERIOD_COST_TOTAL')
            else:check(cost is None,'AD_INCOMPLETE_AS_ZERO')
            delta_source=report['source_reconciliation_delta']
            if delta_source is not None:check(cents(delta_source)==0,'AD_SOURCE_RECONCILIATION')
            check(budget.get('total_spend')==report['source_total_spend'],'AD_BUDGET_SOURCE_TOTAL')
            rows=[r for r in all_marketing if r['date'].startswith(month)]
            attributed=by_period[month]
            emit('AD_MONTH',{'month':month,'through':last.isoformat(),'bank_cash_debit':countsum(rows),'bank_linked_by_payment_date':countsum([r for r in rows if r['id'] in links]),'bank_linked_by_ad_period':countsum(attributed),'report_fixed_kopecks':cents(period['fixed']),'report_direct_kopecks':cents(period['direct']),'report_cost_kopecks':cost,'report_complete':period['complete'],'source_cost_kopecks':cents(report['source_total_spend']),'source_count':len(report['sources']),'campaign_count':len(report['campaigns']),'campaign_totals_not_added_again':True,'bank_cash_not_added_to_ad_report':True})

def main():
    if os.geteuid()==0 or os.uname().nodename.split('.')[0]!='vdska' or Path.cwd()!=R:raise SystemExit('STOP=WRONG_RUNTIME')
    emit('AUDIT_SCOPE',{'year':YEAR,'as_of':ASOF,'mode':'READ_ONLY','bank_api':'NOT_USED','amount_unit':'kopecks'})
    sys.dont_write_bytecode=True;sys.path.insert(0,str(R))
    hashes={k:hashfile(R/k) for k in EXPECTED}
    mismatch=[k for k,v in hashes.items() if v!=EXPECTED[k]]
    emit('MODULE_VERSIONS',{'verified':len(EXPECTED)-len(mismatch),'mismatch':mismatch,'actual_sha256':{k:hashes[k] for k in mismatch}})
    if mismatch:raise SystemExit('STOP=UNEXPECTED_MODULE_VERSION')
    before={str(p.relative_to(STATE)):hashfile(p) for p in WATCH}
    with tempfile.TemporaryDirectory(prefix='az-finance-audit-') as scratch:
        protect(scratch)
        dbpath=Path(os.environ.get('AZBAZE_DB','/var/lib/az-baze/auth.db'))
        # Use the same DB path as app.py; read-only connection never initializes tables.
        connect=legacy_app_stub(dbpath,Path(os.environ.get('AZBAZE_SITE_ROOT','/var/www/az-baze.ru')))
        import bank_ledger as l,bank_bookkeeping as bank,bank_registry as matching,book_registry as reg,payment_schedule as p,unified_bookkeeping as u
        st=step('BANK_LOAD',bank.load_state)
        b=step('PAYMENT_BOOK_LOAD',reg.load,'payments');payroll=step('PAYROLL_BOOK_LOAD',reg.load,'payroll');s=step('SCHEDULE_LOAD',p.load)
        if st is not None:
            if not st['sources']:BLOCKED['BANK_STATEMENT_MISSING']+=1
            step('BANK',audit_bank,st,l)
        for book,kind in ((b,'payments'),(payroll,'payroll')):
            step('FORMULAS_'+kind,audit_book,book,reg,kind)
        if st is not None and b is not None:step('REGISTRY_BANK',audit_matching,st,b,reg,matching,l)
        if st is not None and b is not None and s is not None:step('SCHEDULE',audit_schedule,st,b,s,p,reg,matching,l)
        if payroll is not None:
            def payroll_step():
                import payroll_registry as pr
                audit_payroll(payroll,u,reg,pr)
            step('PAYROLL_UI',payroll_step)
            if st is not None:
                def fot_step():
                    import doctor_economics as fot
                    audit_fot(payroll,reg,fot,st)
                step('FOT',fot_step)
        if st is not None:
            def opu_step():
                import economics_control as econ
                audit_opu(st,econ)
            step('OPU',opu_step)
            def ads_step():
                import advertising_report as ads
                audit_ads(st,ads,connect)
            step('ADS',ads_step)
        after={str(p.relative_to(STATE)):hashfile(p) for p in WATCH}
        changed=[k for k,v in before.items() if after[k]!=v]
        emit('INPUT_STATE_DURING_AUDIT',{'unchanged':not changed,'concurrent_changes':changed})
        if changed:BLOCKED['CONCURRENT_INPUT_CHANGE']+=1
        emit('AUDIT_ISSUES',dict(ISSUES));emit('AUDIT_REVIEW',dict(REVIEWS));emit('AUDIT_BLOCKED',dict(BLOCKED))
        emit('AZ_FINANCE_CHAIN_READ_ONLY_R1',{'status':'INCOMPLETE' if BLOCKED else 'DIFFERENCES' if ISSUES else 'REVIEW' if REVIEWS else 'PASS','production_writes':False,'financial_algorithms_changed':False,'bank_api_used':False,'scope':'2026'})
if __name__=='__main__':main()
