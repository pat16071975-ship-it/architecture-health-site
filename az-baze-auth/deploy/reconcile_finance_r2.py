"""AZ BAZE: scoped data reconciliation. No runtime source, payments, rights or service changes."""
import ast,base64,calendar,hashlib,io,json,os,re,sqlite3,sys,tempfile,types,zlib
from collections import Counter,defaultdict
from copy import deepcopy
from datetime import date,datetime
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo
import stat

ROOT=Path('/opt/az-baze-auth')
STATE=Path('/var/lib/az-baze')
YEAR=2026
MONTHS=[f'2026-{i:02}' for i in range(1,13)]
NEW=MONTHS[8:11]
ASOF=datetime.now(ZoneInfo('Asia/Novosibirsk')).date()
EXPECTED={
'bank_ledger.py':'5af6cf4aa8d6a614e44a192581975b236cb4fa97632d38ec5818d6ebe9049263',
'bank_bookkeeping.py':'84dfd387abbe1a701af38034f3cc09511625a12266f64be0d2d483e41b6cb5dc',
'bank_registry.py':'e340a07e0c501cec8b214ac0f5374601062400d724d5cca3826b2b805e3cac7a',
'book_registry.py':'c8815b0c29cf0a6e1eea1d24ce727422dbbfefb6e901cb51d63761704b3e8c74',
'book_repair.py':'b22dc0a6c14d692333f853c1af2d2faf496f13451309378613b3c87b93dca611',
'book_formula.py':'42402c108d7842c40f027ef4f09b84d250fb835c651cf774603d46170d4237d7',
'payment_schedule.py':'c178fe4ab298bb398304b5666fd7e5692af5b560a1b65e89bfcfb2c48a9a20ec',
'unified_bookkeeping.py':'5fd8041552e56038ef75d6cc49012d01e13bbbc50c69c2f73e08471bdff078db'}
OPU_SHA='bf93a553ef1b3e86e987a3060c36aae8a97269fe70507d8efa0b6768b7678c1f'
OPU_ID_SHA='a163413bbf9995011ecf74a0e9246ec61399a9b28a5126aab25ad7269bbf1435'
ACTOR='owner-20261225-finance-reconcile-r2'
ORDINARY={'rent','utilities','med','it','repair','supplies','training','professional','marketing'}
MONTH_RU='январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь'.split()
RESULT={}
def emit(k,v):print(k+'='+json.dumps(v,ensure_ascii=False,sort_keys=True,default=str),flush=True)
def require(ok,code):
    if not ok:raise ValueError(code)
def digest(b):return hashlib.sha256(b).hexdigest()
def cents(v):
    if v is None or v=='':return None
    d=Decimal(str(v))
    require(d.is_finite(),'NONFINITE_AMOUNT')
    return int(d.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)*100)
def counts(rows):return {'count':len(rows),'kopecks':sum(r['debit'] for r in rows)}
def section(name,fn,*args):
    try:
        res=fn(*args);RESULT[name]=res if isinstance(res,str) else 'DONE';return res
    except Exception as e:
        tb=e.__traceback__
        while tb and tb.tb_next:tb=tb.tb_next
        RESULT[name]='BLOCKED'
        emit('SECTION_BLOCKED',{'name':name,'error':type(e).__name__,'code':str(e) if isinstance(e,ValueError) and re.fullmatch(r'[A-Z0-9_]+',str(e)) else None,'file':Path(tb.tb_frame.f_code.co_filename).name if tb else None,'line':tb.tb_lineno if tb else None})
        return None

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
    return connect

def private_backup(path):
    # Backup the exact pre-write bytes while the caller owns the bank lock,
    # or immediately before replacing OPU. Do not copy any keys.
    d=path.parent/'finance-reconcile-backups'
    d.mkdir(mode=0o700,exist_ok=True)
    s=d.lstat();require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,'BACKUP_DIRECTORY')
    fd,name=tempfile.mkstemp(prefix=path.name+'.r2-',dir=d)
    with os.fdopen(fd,'wb') as f:f.write(path.read_bytes());f.flush();os.fsync(f.fileno())
    return name

def evidence_rows(ev):
    return {(r['where'],r['amount'],r['date']) for r in ev['rows']}

def safe_bank_candidate(state,book,x,reg,match):
    r=state['records'][x['id']]
    if not (x['strong'] and not x.get('mixed_articles') and x.get('category') in ORDINARY and r['date'].startswith('2026-') and r['debit']>0 and not r['credit'] and not r.get('own_owner') and r.get('counter_hash') not in state['accounts']):return False
    if r['category'] not in ORDINARY|{'review','rent_review'} or r['category']==x['category'] or r['status'] not in ('rule','proposed','review') or r.get('history'):return False
    if r['id'] in state.get('advertising_links',{}):return False
    new=reg.evidence(x,book['source_sha'])
    # Strong single/group matches only; exact day & normalized name in every constituent.
    if sum(z['amount'] for z in new['rows'])!=r['debit'] or any(z['date']!=r['date'] or match.name_quality(z['name'],r['name'])<95 for z in new['rows']):return False
    occupied={w:ident for ident,ev in state.get('registry_evidence',{}).items() for v in ev['rows'] for w in v['where'].split('; ')}
    if any(w in occupied and occupied[w]!=r['id'] for z in new['rows'] for w in z['where'].split('; ')):return False
    old=state.get('registry_evidence',{}).get(r['id'])
    if old and (old['source']!=book['source_sha'] or evidence_rows(old)!=evidence_rows(new)):return False
    return True

def bank_candidate(state,book,reg,match,ledger):
    raw=reg.matching_xlsx(book);new,meta=match.proposals(state,raw)
    items=new+meta['classified_rows']
    require(len({x['id'] for x in items})==len(items),'MATCH_DUPLICATE')
    out=deepcopy(state);changed=[]
    for x in items:
        if not safe_bank_candidate(state,book,x,reg,match):continue
        r=out['records'][x['id']];old=r['category']
        r['history'].append({k:r[k] for k in ('category','status','reason')}|{'action':'registry_match','actor':ACTOR})
        r.update(category=x['category'],status='confirmed',reason='Подтверждено по реестру оплат')
        ev=reg.evidence(x,book['source_sha']);ev['article']=x['category']
        out.setdefault('registry_evidence',{})[x['id']]=ev
        changed.append({'old':old,'new':x['category'],'debit':r['debit'],'id':r['id']})
    # Attach existing matching articles for audit without modifying their state.
    # Do not silently link conflicting or unknown classifications.
    linked=[r['id'] for r in changed]
    for x in items:
        r=out['records'][x['id']]
        if not (x['strong'] and not x.get('mixed_articles') and x.get('category')==r['category'] and ledger.expense_article(r['category']) and r['date'].startswith('2026-')):continue
        if r['id'] in out.get('registry_evidence',{}):continue
        ev=reg.evidence(x,book['source_sha'])
        if sum(z['amount'] for z in ev['rows'])!=r['debit'] or any(z['date']!=r['date'] or match.name_quality(z['name'],r['name'])<95 for z in ev['rows']):continue
        occupied={w:ident for ident,old in out.get('registry_evidence',{}).items() for v in old['rows'] for w in v['where'].split('; ')}
        if any(w in occupied for z in ev['rows'] for w in z['where'].split('; ')):continue
        ev['article']=r['category'];out.setdefault('registry_evidence',{})[r['id']]=ev;linked.append(r['id'])
    if linked:
        out['revision']+=1
        out.setdefault('registry_evidence_history',[]).append({'at':reg.now(),'actor':ACTOR,'action':'link','ids':linked})
    after,mt=match.proposals(out,raw)
    diffs=[x for x in mt['classified_rows'] if 'расхождение' in x.get('comparison','').casefold()]
    report={'reclassified':counts(changed),'transitions':dict(Counter(x['old']+'->'+x['new'] for x in changed)),'bank_links_before':len(state.get('registry_evidence',{})),'bank_links_after':len(out.get('registry_evidence',{})),'remaining_conflicts':counts(diffs),'new_candidates':counts(after),'unmatched_rows':mt.get('unmatched',0),'ambiguous_rows':mt.get('ambiguous',0),'invalid_registry_rows':mt.get('invalid',0),'remaining_unallocated':counts([r for r in out['records'].values() if r['category']=='review' and r['debit']>0 and r['date'].startswith('2026-')])}
    return out,report

def advertising_candidate(state,reg,match,ads,conn,book):
    store=ads._load_cost_store(conn);adstate=ads.advertising_monthly_costs.load(conn)
    rows=ads.advertising_monthly_costs.records(ads._monthly_core,store,adstate)
    reg_sources={r['source_key']:r['source_name'] for r in ads._source_registry(conn,store)}
    index=defaultdict(list)
    for r in rows:
        try:m=r['month'];a=cents(r['amount'])
        except (KeyError,ValueError,TypeError,ArithmeticError):continue
        if not m or not m.startswith('2026-') or not a or r.get('source') not in reg_sources:continue
        index[(m,a)].append(r)
    marketing=[r for r in state['records'].values() if r['category']=='marketing' and r['date'].startswith('2026-') and r['debit']>0 and not r['credit'] and not r.get('own_owner') and r.get('counter_hash') not in state['accounts']]
    # Existing links identify a source and month, not a unique advertising cost row.
    # Reserve any already-linked exact source/month/amount even if its wording changed.
    original=state.get('advertising_links',{});claims=Counter();candidates={};reasons=Counter()
    reserved={(link['source_key'],link['period'],state['records'][ident]['debit']) for ident,link in original.items() if ident in state['records']}
    src,_=match.sources(reg.matching_xlsx(book))
    accountant={w:z for z in src for w in z['where'].split('; ')}
    for b in marketing:
        # Payment evidence must identify the same source, month and exact amount.
        # Neither amount alone nor a broad marketing article is sufficient.
        ev=state.get('registry_evidence',{}).get(b['id'],{})
        texts=[b['purpose']]+[x.get('purpose','') for x in ev.get('rows',[])]
        if ev.get('source')==book['source_sha']:
            for x in ev.get('rows',[]):
                for w in x['where'].split('; '):
                    z=accountant.get(w)
                    if z and (z['date'],z['amount'])==(x['date'],x['amount']) and match.name_quality(z['name'],x['name'])>=95:texts.append(z.get('purpose',''))
        pool=[]
        for a in index[(b['date'][:7],b['debit'])]:
            label=a.get('label','');source_name=reg_sources[a['source']]
            if match.name_quality(label,b['name'])>=95 or match.name_quality(source_name,b['name'])>=95:
                pool.append(a);continue
            # Explicit, distinctive full source phrase in a payment purpose.
            # Generic labels, personal-name partials and amount coincidences are excluded.
            phrases={match.words(s) for s in (label,source_name)}
            phrases={s for s in phrases if len(s.split())>=2 and len(s)>=10 and s not in {'платная реклама','подрядчик яндекс рекламы','рекламные услуги','маркетинговые услуги','прочие расходы'}}
            if any(' '+phrase+' ' in ' '+match.words(t)+' ' for phrase in phrases for t in texts):pool.append(a)
        if len(pool)==1:
            a=pool[0];claims[a['id']]+=1;candidates[b['id']]=a
        else:reasons['no_unique_source_payment' if not pool else 'several_source_payments']+=1
    out=deepcopy(state);applied=[]
    for b in marketing:
        a=candidates.get(b['id'])
        if b['id'] in original or not a or claims[a['id']]!=1 or (a['source'],a['month'],b['debit']) in reserved:continue
        out=reg.advertising_link(out,b['id'],out['revision'],a['source'],a['month'],ACTOR)
        applied.append(b)
    report={'bank_marketing':counts(marketing),'new_links':counts(applied),'linked':counts([r for r in marketing if r['id'] in out.get('advertising_links',{})]),'remaining':counts([r for r in marketing if r['id'] not in out.get('advertising_links',{})]),'reasons':dict(reasons),'cost_store_unchanged':True}
    return out,report

def invariant(before,after):
    require(set(before['records'])==set(after['records']),'BANK_IDS_CHANGED')
    require(all(before[k]==after[k] for k in ('accounts','sources','owner')),'BANK_SOURCE_CHANGED')
    for ident,r in before['records'].items():
        z=after['records'][ident]
        require({k:v for k,v in r.items() if k not in ('category','reason','status','history')}=={k:v for k,v in z.items() if k not in ('category','reason','status','history')},'BANK_PAYMENT_CHANGED')
    occupied={}
    for ident,ev in after.get('registry_evidence',{}).items():
        require(ident in after['records'] and sum(x['amount'] for x in ev['rows'])==after['records'][ident]['debit'],'REGISTRY_AMOUNT')
        for x in ev['rows']:
            for where in x['where'].split('; '):
                require(where not in occupied or occupied[where]==ident,'REGISTRY_ROW_REUSED')
                occupied[where]=ident
    for ident,ev in before.get('advertising_links',{}).items():require(after.get('advertising_links',{}).get(ident)==ev,'AD_LINK_OVERWRITE')

def bank_and_ads(bank,reg,match,ledger,connect):
    require((bank.STATE/'ledger.enc').is_file(),'BANK_STATE_MISSING')
    with reg.locked(),bank.locked():
        book=reg.load('payments');require(book is not None,'PAYMENT_BOOK_MISSING')
        before=bank.load_state()
        after,report=bank_candidate(before,book,reg,match,ledger)
        # Reapplying the same accountant evidence must be idempotent.
        repeat,_=bank_candidate(after,book,reg,match,ledger)
        require(repeat==after,'BANK_REPLAY_CHANGED')
        try:
            import advertising_report as ads
            with connect() as c:
                ad_candidate,ar=advertising_candidate(after,reg,match,ads,c,book)
                replay,_=advertising_candidate(ad_candidate,reg,match,ads,c,book)
                require(replay==ad_candidate,'AD_REPLAY_CHANGED')
                after=ad_candidate
            emit('AD_RECONCILIATION',ar);RESULT['ADVERTISING']='REVIEW' if ar['remaining']['count'] else 'PASS'
        except Exception as e:
            RESULT['ADVERTISING']='BLOCKED';emit('AD_RECONCILIATION_BLOCKED',{'error':type(e).__name__})
        invariant(before,after)
        if after!=before:
            backup=private_backup(bank.STATE/'ledger.enc')
            bank.save_state(after)
            require(bank.load_state()==after,'BANK_READBACK')
            emit('BANK_BACKUP',backup)
        emit('BANK_RECONCILIATION',report)
        return 'REVIEW' if report['remaining_conflicts']['count'] or report['unmatched_rows'] or report['ambiguous_rows'] or report['new_candidates']['count'] or report['remaining_unallocated']['count'] else 'PASS'

def historical_fot(reg,pr,fot):
    from openpyxl import load_workbook
    book=reg.load('payroll');require(book is not None,'PAYROLL_BOOK_MISSING')
    w=load_workbook(io.BytesIO(reg.fot_snapshot(book)),data_only=True)
    found={}
    for ws in w:
        title=ws.title
        m=re.fullmatch(r'расч[её]т[ _]+зп[ _]+('+'|'.join(MONTH_RU)+r')\s*(26|2026)\s*',title.casefold())
        if not m:continue
        mon=MONTHS[MONTH_RU.index(m.group(1))]
        require(mon not in found,'PAYROLL_DUPLICATE_MONTH')
        found[mon]=ws
        if pr._month_from_title(title)!=mon:ws.title='Расчёт ЗП '+m.group(1)+' 2026'
    require(all(m in found for m in MONTHS),'PAYROLL_HISTORY_MONTH_MISSING')
    # The January source has two deduction columns, then two vacation columns
    # and sick leave (V:X). Move them into the later layout W:Y only in memory.
    jan=found['2026-01']
    def norm(v):return str(v or '').lower().replace('ё','е')
    require('отпуск' in norm(jan['V2'].value) and 'больнич' in norm(jan['X2'].value) and 'аванс' in norm(jan['Y2'].value),'JANUARY_HEADER_CHANGED')
    for row in range(2,jan.max_row+1):
        vv=[jan.cell(row,c).value for c in (22,23,24)]
        jan.cell(row,22).value=None
        for c,v in zip((23,24,25),vv):jan.cell(row,c).value=v
    for month,ws in found.items():
        if month=='2026-01':continue
        require('отпуск' in norm(ws['W2'].value) and 'больнич' in norm(ws['Y2'].value),'PAYROLL_HEADER_CHANGED')
    buf=io.BytesIO();w.save(buf);w.close()
    # Parsing to the last historical month requested never writes FOT.
    # Current month remains partial under the existing parser.
    parsed=pr.parse_registry(buf,start_month='2026-01')['payroll']
    source=fot.payroll_sources();manual=fot.load_manual()
    diffs=0;incomplete=0
    for month in MONTHS:
        registry=cents(parsed.get('total_by_month',{}).get(month)) if month in parsed['period'] else None
        rr,closed,origin=fot.payroll_month(month,source,manual)
        vals=[fot.amount(x['amount']) for x in rr if x.get('included')]
        effective=cents(fot.sum_known(vals)) if closed else None
        difference=registry-effective if registry is not None and effective is not None else None
        if month!='2026-12':
            diffs+=int(difference is not None and difference!=0);incomplete+=int(difference is None)
        emit('FOT_HISTORY_MONTH',{'month':month,'accountant_kopecks':registry,'existing_fot_kopecks':effective,'delta_kopecks':difference,'source_closed':month in parsed['period'],'effective_closed':closed,'effective_source':origin,'formula_error_rows':len(parsed.get('month_errors',{}).get(month,[]))})
    emit('FOT_HISTORY_CONTROL',{'closed':parsed['period'],'partial':parsed['partial_period'],'different_closed_months':diffs,'unavailable_comparisons':incomplete,'formulas_and_paid_unchanged':True})
    return 'REVIEW' if diffs or incomplete else 'PASS'

def load_opu_snapshot():
    enc=os.environ.get('AZ_OPU_SNAPSHOT_Z64','')
    require(0<len(enc)<12000,'OPU_SNAPSHOT_MISSING')
    b=zlib.decompress(base64.b64decode(enc,validate=True));require(len(b)<30000 and digest(b)==OPU_SHA,'OPU_SOURCE_CHECKSUM')
    p=json.loads(b);require(digest(p['source_id'].encode())==OPU_ID_SHA and p['months']==NEW and p['cols']==[38,41,43] and p['asof']=='2026-12-25','OPU_SOURCE_IDENTITY')
    return p

def opu_projection(econ,p):
    rows={}
    for n,label,*vals in p['rows']:
        require(n not in rows and len(vals)==3 and isinstance(label,str),'OPU_SOURCE_ROW')
        require(all(v is None or v=='' or isinstance(v,(int,float)) and not isinstance(v,bool) for v in vals),'OPU_SOURCE_NONNUMERIC')
        rows[n]={4:label,**dict(zip(p['cols'],vals))}
    for n in (40,88,139,142,143,158,159,214,223):
        require(n in rows and all(rows[n].get(c) not in (None,'') for c in p['cols']),'OPU_REQUIRED_SOURCE_VALUE')
    original_period,original_cols=econ.PERIOD,econ.OPU_COLS
    try:
        econ.PERIOD=NEW;econ.OPU_COLS=p['cols']
        opu=econ._parse_opu(econ._Sheet(rows,max(rows)))
        ident=econ._ident_revenue()
    finally:econ.PERIOD=original_period;econ.OPU_COLS=original_cols
    for m in NEW:
        require(opu['revenue_net'][m]>0 and opu['direct_expenses'][m]>0 and opu['indirect_expenses'][m]>0,'OPU_EMPTY_CLOSED_PERIOD')
        require(econ._close(sum(x['months'][m] for x in opu['expense_lines']),opu['direct_expenses'][m]+opu['indirect_expenses'][m]),'OPU_EXPENSE_CONTROL')
    return opu,ident

def rowkey(x):return (x['section'],x['normalized_name'],x['category'])
def extend_opu(data,extra,ident,econ):
    out=deepcopy(data);old=out['opu']
    historical=MONTHS[:8];require(all(m in old['revenue_net'] for m in historical),'OPU_HISTORICAL_MISSING')
    # Existing imported periods are never silently overwritten.
    if all(m in old['revenue_net'] for m in NEW):
        require(all(cents(old[k][m])==cents(extra[k][m]) for k in extra if isinstance(extra[k],dict) for m in NEW),'OPU_NEW_PERIOD_ALREADY_DIFFERENT')
        return out
    require(not any(m in old['revenue_net'] for m in NEW),'OPU_PARTIAL_EXISTING_EXTENSION')
    for k,v in extra.items():
        if isinstance(v,dict):
            require(not set(v)&set(old[k]),'OPU_PERIOD_COLLISION')
            old[k].update(v)
    index={rowkey(x):x for x in old['expense_lines']}
    require(len(index)==len(old['expense_lines']),'OPU_OLD_DUPLICATE_LINE')
    for row in extra['expense_lines']:
        key=rowkey(row)
        if key not in index:
            new=deepcopy(row);new['months']={**{m:0.0 for m in historical},**new['months']};old['expense_lines'].append(new);index[key]=new
        else:
            current=index[key];require(not set(current['months'])&set(row['months']),'OPU_LINE_COLLISION')
            current['months'].update(row['months']);current['total']=sum(current['months'].values())
    for line in old['expense_lines']:
        # A category absent from a closed source period contributes exactly zero
        # only after the installed parser's control totals have reconciled.
        for m in NEW:line['months'].setdefault(m,0.0)
    old['expense_entries'].extend(deepcopy(extra['expense_entries']))
    for m in NEW:
        v=extra['revenue_net'][m];iv=ident.get(m)
        delta=iv-v if iv is not None else None
        pct=abs(delta)/v if delta is not None and v else None
        status='Нет данных IDENT' if iv is None else 'ОК' if pct is not None and pct<=.01 else 'Требует сверки' if pct is not None and pct<=.03 else 'Критическое расхождение'
        out['revenue_control'].append({'month':m,'opu_net':v,'ident_net':iv,'difference':delta,'difference_pct':pct,'status':status})
    existing_period=list(out['period']);require(existing_period==historical,'OPU_UNEXPECTED_PERIOD')
    out['period']=existing_period+NEW
    missing=[m for m in out['period'] if old['hygiene_fot'][m]<=0]
    if 'data_quality' in out and 'Гигиена' in out['data_quality']:
        out['data_quality']['Гигиена']={'status':'missing_fot' if missing else 'complete','message':('ФОТ гигиенистов отсутствует/не подтверждён: '+', '.join(missing)+'. Маржинальность за эти месяцы не считается подтверждённой.' if missing else 'Данные ФОТ подтверждены.')}
    for m in NEW:
        norm=sum(x['months'][m] for x in old['expense_lines']);v=old['direct_expenses'][m]+old['indirect_expenses'][m]
        require(econ._close(norm,v),'OPU_MERGED_EXPENSE_CONTROL')
        out['control']['expense_month_reconcile'][m]={'normalized':norm,'source':v,'difference':norm-v,'ok':True}
    out['opu_supplement']={'source_id_sha256':OPU_ID_SHA,'source_sheet':'ОПУ','source_sha256':OPU_SHA,'asof':'2026-12-25','period':NEW,'previous_periods_unchanged':True,'december':'SOURCE_INCOMPLETE'}
    # Preserve the old OPU identity of every existing value & every old entry.
    for k,v in data['opu'].items():
        if isinstance(v,dict):require(all(old[k][m]==a for m,a in v.items()),'OPU_HISTORICAL_VALUE_CHANGED')
    require(old['expense_entries'][:len(data['opu']['expense_entries'])]==data['opu']['expense_entries'],'OPU_HISTORICAL_ENTRY_CHANGED')
    require(out['payroll']==data['payroll'],'OPU_PAYROLL_CHANGED')
    return out

def apply_opu(econ,pr):
    p=load_opu_snapshot();require(econ.DATA_PATH.is_file(),'OPU_SOURCE_MISSING')
    raw=econ.DATA_PATH.read_bytes();data=json.loads(raw)
    require(data['control']['status']=='OK','OPU_BASE_CONTROL')
    econ._validate_payload(data)
    extra,ident=opu_projection(econ,p)
    out=extend_opu(data,extra,ident,econ)
    require(extend_opu(out,extra,ident,econ)==out,'OPU_REPLAY_CHANGED')
    # Extending the reporting period must not change the result of the installed
    # payroll overlay. Only the OPU projection receives the three new months.
    registry=pr.load_registry()
    oldpay=pr.merge_economics_payload(data,registry).get('payroll')
    newpay=pr.merge_economics_payload(out,registry).get('payroll')
    # month_status can gain existing closed month keys as a display artifact;
    # all money, assignments, payments, groups and closed/partial months must match.
    for k in ('total','total_by_month','assignments','employees','people','payments','groups','period','partial_period'):
        require(oldpay.get(k)==newpay.get(k),'OPU_CHANGE_WOULD_ALTER_FOT')
    if out!=data:
        backup=private_backup(econ.DATA_PATH)
        require(econ.DATA_PATH.read_bytes()==raw,'OPU_CONCURRENT_EDIT')
        fd,tmp=tempfile.mkstemp(prefix='.opu-r2-',dir=econ.DATA_PATH.parent)
        try:
            mode=stat.S_IMODE(econ.DATA_PATH.stat().st_mode)
            with os.fdopen(fd,'wb') as f:
                os.fchmod(f.fileno(),mode)
                f.write(json.dumps(out,ensure_ascii=False,separators=(',',':')).encode());f.flush();os.fsync(f.fileno())
            require(econ.DATA_PATH.read_bytes()==raw,'OPU_CONCURRENT_EDIT')
            os.replace(tmp,econ.DATA_PATH);tmp=None
        finally:
            if tmp:os.unlink(tmp)
        require(json.loads(econ.DATA_PATH.read_bytes())==out,'OPU_READBACK')
        emit('OPU_BACKUP',backup)
    for m in NEW:emit('OPU_IMPORTED_MONTH',{'month':m,'revenue_net_kopecks':cents(extra['revenue_net'][m]),'expense_kopecks':cents(extra['direct_expenses'][m]+extra['indirect_expenses'][m]),'operating_profit_kopecks':cents(extra['operating_profit'][m]),'net_profit_kopecks':cents(extra['net_profit'][m]),'existing_ident_revenue_kopecks':cents(ident.get(m))})
    emit('OPU_EXTENSION',{'status':'APPLIED' if out!=data else 'ALREADY_APPLIED','months':NEW,'january_august_unchanged':True,'payroll_unchanged':True,'december':'OPEN'})
    return 'PASS'

def prosthetics(fot,reg,econ):
    manual=fot.load_manual();snapshot=fot.read_json(fot.STATE/'snapshot.json',{'providers':{},'months':{},'createdAt':None})
    data=json.loads(econ.DATA_PATH.read_text());opu=data['opu']
    lab=[r for r in opu['expense_lines'] if 'услуги лаборатории'==r['normalized_name']]
    if not lab:lab=[r for r in opu['expense_lines'] if 'услуги лаборатории' in r['source_name'].casefold()]
    for m in MONTHS:
        entries=manual.get('prosthetics',{}).get(m,{})
        emit('PROSTHETICS_SOURCE_MONTH',{'month':m,'actual_doctor_entries':len(entries),'expense_kopecks':sum(cents(v) for v in entries.values() if v is not None),'laboratory_aggregate_kopecks':cents(sum(r['months'][m] for r in lab if m in r['months'])) if any(m in r['months'] for r in lab) else None,'providers_in_snapshot':len(snapshot.get('providers',{}))})
    # The accountant's lab/OПУ totals and lab production counts are not
    # per-doctor accrued costs. They must never be split by revenue or assumed zero.
    emit('PROSTHETICS_CONCLUSION',{'actual_source':'existing doctor-specific records only','aggregate_not_allocated':True,'missing':'verified month + doctor + actual accrued prosthetic expense','no_write':True})
    return 'REVIEW'

def main():
    require(os.geteuid()!=0 and os.uname().nodename.split('.')[0]=='vdska' and Path.cwd()==ROOT,'WRONG_RUNTIME')
    require(ASOF>=date(2026,12,25),'WRONG_DATE')
    for k,v in EXPECTED.items():require(digest((ROOT/k).read_bytes())==v,'UNEXPECTED_RUNTIME_VERSION')
    protected_code={k:digest((ROOT/k).read_bytes()) for k in (*EXPECTED,'economics_control.py','doctor_economics.py','payroll_registry.py','advertising_report.py','advertising_monthly_costs.py')}
    emit('RUNTIME_CODE_BASELINE',{'files':len(protected_code),'sha256':protected_code})
    # Fail before any write if the private source payload is incomplete.
    load_opu_snapshot()
    sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
    connect=app_stub()
    import bank_ledger as ledger,bank_bookkeeping as bank,bank_registry as match,book_registry as reg
    import payroll_registry as pr,doctor_economics as fot,economics_control as econ
    # Installed read_json invokes mkdir on existing directories. No changes
    # occur to the salary/prosthetics state; keep ownership checks in read path.
    def verify_fot_state():
        s=fot.STATE.lstat();require(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o700,'FOT_STATE')
    fot.ensure_state=verify_fot_state
    watch=[reg.STATE/'payments.enc',reg.STATE/'payroll.enc',STATE/'payment-schedule-v1/schedule.enc',fot.STATE/'payroll-input.json',fot.STATE/'payroll-import.json',STATE/'payroll-registry.json']
    before={str(p):digest(p.read_bytes()) if p.is_file() else None for p in watch}
    section('BANK',bank_and_ads,bank,reg,match,ledger,connect)
    section('FOT',historical_fot,reg,pr,fot)
    section('OPU',apply_opu,econ,pr)
    section('PROSTHETICS',prosthetics,fot,reg,econ)
    after={str(p):digest(p.read_bytes()) if p.is_file() else None for p in watch}
    require(before==after,'CONCURRENT_PROTECTED_DATA_CHANGE')
    require(all(digest((ROOT/k).read_bytes())==v for k,v in protected_code.items()),'RUNTIME_CODE_CHANGED')
    emit('AZ_FINANCE_RECONCILE_R2',{'steps':RESULT,'status':'REVIEW' if any(x!='PASS' for x in RESULT.values()) else 'PASS','other_services': 'UNCHANGED','payments_created':0,'financial_algorithms_changed':False,'protected_inputs_unchanged':True,'alpha_api':'NOT_USED'})
if __name__=='__main__':main()
