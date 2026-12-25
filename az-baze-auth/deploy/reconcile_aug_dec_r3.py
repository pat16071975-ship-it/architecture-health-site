"""AZ BAZE: Aug-Dec bank evidence and advertising cash links; isolated OPU period adapter."""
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
OPU_SHA='7e0fb6a16467de0be527f6e093c88073ac0502fbd6e3ae2603625a05ac32ace1'
OPU_ID_SHA='a163413bbf9995011ecf74a0e9246ec61399a9b28a5126aab25ad7269bbf1435'
ACTOR='owner-20261225-finance-reconcile-r3'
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
    fd,name=tempfile.mkstemp(prefix=path.name+'.r3-',dir=d)
    with os.fdopen(fd,'wb') as f:f.write(path.read_bytes());f.flush();os.fsync(f.fileno())
    return name

def evidence_rows(ev):
    return {(r['where'],r['amount'],r['date']) for r in ev['rows']}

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

def load_opu_snapshot():
    enc=os.environ.get('AZ_OPU_SNAPSHOT_Z64','')
    require(0<len(enc)<12000,'OPU_SNAPSHOT_MISSING')
    b=zlib.decompress(base64.b64decode(enc,validate=True));require(len(b)<30000 and digest(b)==OPU_SHA,'OPU_SOURCE_CHECKSUM')
    p=json.loads(b);require(digest(p['source_id'].encode())==OPU_ID_SHA and p['months']==MONTHS[7:11] and p['cols']==[35,38,41,43] and p['asof']=='2026-12-25','OPU_SOURCE_IDENTITY')
    return p

def opu_projection(econ,p):
    rows={}
    for n,label,*vals in p['rows']:
        require(n not in rows and len(vals)==len(p['months']) and isinstance(label,str),'OPU_SOURCE_ROW')
        require(all(v is None or v=='' or isinstance(v,(int,float)) and not isinstance(v,bool) for v in vals),'OPU_SOURCE_NONNUMERIC')
        rows[n]={4:label,**dict(zip(p['cols'],vals))}
    for n in (40,88,139,142,143,158,159,214,223):
        require(n in rows and all(rows[n].get(c) not in (None,'') for c in p['cols']),'OPU_REQUIRED_SOURCE_VALUE')
    original_period,original_cols=econ.PERIOD,econ.OPU_COLS
    try:
        econ.PERIOD=p['months'];econ.OPU_COLS=p['cols']
        opu=econ._parse_opu(econ._Sheet(rows,max(rows)))
        ident=econ._ident_revenue()
    finally:econ.PERIOD=original_period;econ.OPU_COLS=original_cols
    for m in p['months']:
        require(opu['revenue_net'][m]>0 and opu['direct_expenses'][m]>0 and opu['indirect_expenses'][m]>0,'OPU_EMPTY_CLOSED_PERIOD')
        require(econ._close(sum(x['months'][m] for x in opu['expense_lines']),opu['direct_expenses'][m]+opu['indirect_expenses'][m]),'OPU_EXPENSE_CONTROL')
    return opu,ident

def rowkey(x):return (x['section'],x['normalized_name'],x['category'])

def subset_snapshot(snapshot,months):
    ii=[snapshot['months'].index(m) for m in months]
    return {**snapshot,'months':months,'cols':[snapshot['cols'][i] for i in ii],
            'rows':[[n,label,*[v[i] for i in ii]] for n,label,*v in snapshot['rows']]}

def correct_aug(data,aug,econ):
    """Replace only the closed August source breakdown, using the existing parser."""
    m='2026-08';out=deepcopy(data);old=out['opu'];period=list(old['revenue_net'])
    require(m in period,'AUGUST_MISSING')
    # The source-revenue control uses its original IDENT comparison. Do not
    # change its historical source or silently substitute another revenue series.
    require(cents(old['revenue_net'][m])==cents(aug['revenue_net'][m]),'AUGUST_REVENUE_MISMATCH')
    for k,v in aug.items():
        if isinstance(v,dict):old[k][m]=v[m]
    by={rowkey(x):x for x in aug['expense_lines']};idx={rowkey(x):x for x in old['expense_lines']}
    require(len(by)==len(aug['expense_lines']) and len(idx)==len(old['expense_lines']),'AUGUST_DUPLICATE_LINE')
    for key,line in idx.items():
        n=by[key]['months'][m] if key in by else 0.0
        if line['months'][m]!=n:
            line['months'][m]=n;line['total']=sum(line['months'].values())
    for key,line in by.items():
        if key not in idx:
            row=deepcopy(line);row['months']={mm:row['months'][m] if mm==m else 0.0 for mm in period};old['expense_lines'].append(row)
    if [x for x in old['expense_entries'] if x['month']==m]!=aug['expense_entries']:
        old['expense_entries']=[x for x in old['expense_entries'] if x['month']!=m]+deepcopy(aug['expense_entries'])
    norm=sum(x['months'][m] for x in old['expense_lines']);v=old['direct_expenses'][m]+old['indirect_expenses'][m]
    require(econ._close(norm,v),'AUGUST_EXPENSE_CONTROL')
    out['control']['expense_month_reconcile'][m]={'normalized':norm,'source':v,'difference':norm-v,'ok':True}
    # These legacy summary fields cover the original stored period; update only
    # their August component, without redefining their financial aggregation.
    for field,key in (('materials_jan_jun','materials'),('assistants_jan_jun','assistant_salary')):
        if field in out['control'] and old[key][m]!=data['opu'][key][m]:
            out['control'][field]+=old[key][m]-data['opu'][key][m]
    for k,v in data['opu'].items():
        if isinstance(v,dict):require(all(old[k][mm]==a for mm,a in v.items() if mm!=m),'AUGUST_OUTSIDE_SCOPE')
    require([x for x in old['expense_entries'] if x['month']!=m]==[x for x in data['opu']['expense_entries'] if x['month']!=m],'AUGUST_OUTSIDE_ENTRIES')
    for line in data['opu']['expense_lines']:
        other=next(x for x in old['expense_lines'] if rowkey(x)==rowkey(line))
        require(all(other['months'][mm]==a for mm,a in line['months'].items() if mm!=m),'AUGUST_OUTSIDE_LINE')
    require(out['payroll']==data['payroll'],'AUGUST_PAYROLL_CHANGED')
    return out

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
    out['opu_supplement']={'source_id_sha256':OPU_ID_SHA,'source_sheet':'ОПУ','source_sha256':OPU_SHA,'asof':'2026-12-25','period':MONTHS[7:11],'jan_jul_unchanged':True,'december':'SOURCE_INCOMPLETE'}
    # Preserve the old OPU identity of every existing value & every old entry.
    for k,v in data['opu'].items():
        if isinstance(v,dict):require(all(old[k][m]==a for m,a in v.items()),'OPU_HISTORICAL_VALUE_CHANGED')
    require(old['expense_entries'][:len(data['opu']['expense_entries'])]==data['opu']['expense_entries'],'OPU_HISTORICAL_ENTRY_CHANGED')
    require(out['payroll']==data['payroll'],'OPU_PAYROLL_CHANGED')
    return out

SCOPE=set(MONTHS[7:12])
SERVICE='az-baze-auth.service'
ECON_BASE='e896949240025257d272bcaa4d5b152e773b1f5d34e2044a7b72b437dbfbac00'
FIXED_HASHES={
    'doctor_economics.py':'d532e0fc96cbe29e8cd96b718aab5b70500c37b75c6e6c624e21093f01b06660',
    'payroll_registry.py':'ab7ed7a4134ef52c735a8007c084baf64ea2a05614f9a4c6090deb15bc7d4a9d',
    'advertising_report.py':'28697eae3edccfa6f517904ea578b332bac13978437eab27295f373c9d855502',
    'advertising_monthly_costs.py':'596a8ac881d94ca03ad1e6b0192d838a93588caea48ff0128646b18c406e34d3'}
# Exact accountant article labels observed in Aug-Dec sheets; no vendor-wide rule
# and no permanent change to the installed matching/classifying algorithm.
EXTRA_ALIASES={
    'услуги доставки':'supplies','гипс для зтл':'med','порошок для полировки для зтл':'med',
    'ремонт фотоаппарата':'repair','мелкие ремонтные работы':'repair','чистка и замена ковров':'utilities',
    'хэдхантер':'professional','размещение вакансии':'professional','юридическое сопровождение':'professional',
    'эдо':'it','обучение охрана труда':'training','санитарно эпидемиологическая экспертиза смывы':'med',
    'продокторов':'marketing','оплата лицензии сервиса напоправку':'marketing',
    'продюссирование сентяыбрь эксперт':'marketing','маркетинг сео продвижение контекстная реклама':'marketing',
    'общехозяйственные расходы вода др':'supplies'}
OPU_ADAPTER = '''    # OPU reporting coverage is independent of historical payroll source coverage.
    if data.get("opu_period"):
        data.setdefault("payroll_period", list(data.get("period") or []))
        data["period"] = list(data["opu_period"])
'''
def scoped(r):
    return r['date'][:7] in SCOPE and r['debit']>0 and not r['credit'] and not r.get('own_owner')

def get_source_rows(match,raw):
    src,meta=match.sources(raw)
    by={}
    for s in src:
        for w in s['where'].split('; '):
            require(w not in by,'SOURCE_ROW_DUPLICATE')
            by[w]=s
    return src,by,meta

def candidate_evidence(state,x,src_by,source_sha,match,reg,ledger):
    b=state['records'][x['id']]
    if not scoped(b) or b.get('counter_hash') in state['accounts']:return None
    parts=x.get('source_rows') or [dict(name=x['source_name'],date=x['source_date'],amount=x['debit'],where=x['where'],article=x['article'],source_article=x['source_article'],purpose='')]
    resolved=[]
    for part in parts:
        keys=part['where'].split('; ')
        ss=[src_by.get(w) for w in keys]
        if not ss or not ss[0] or any(z!=ss[0] for z in ss):return None
        a=ss[0]
        if a['amount']!=part['amount'] or a['date']!=part['date']:return None
        resolved.append(a)
    if sum(s['amount'] for s in resolved)!=b['debit']:return None
    cats={s['category'] for s in resolved}
    if len(cats)!=1 or None in cats:return None
    cat=next(iter(cats))
    allowed=ORDINARY|{'payroll','payroll_tax','lease','advance','equipment','tax_review'}
    if cat not in allowed:return None
    # No protected classifications are moved between cost/non-cost groups.
    if cat not in ORDINARY and cat!=b['category']:
        if b['category']!='review' or ledger.classify(b)[0]!=cat:return None
    bi=match.invoice_details(b['purpose'])
    for a in resolved:
        q=match.name_quality(a['name'],b['name'])
        si=match.invoice_details(a['purpose'])
        same_inv=bool(a['invoice'] and a['invoice']==match.invoice_reference(b['purpose']))
        if si and bi:
            common=set(si)&set(bi)
            if not common or any(si[n] and bi[n] and not si[n]&bi[n] for n in common):return None
            if len(resolved)>1 and not set(si)<=set(bi):return None
        if a['date']!=b['date']:
            if not same_inv or q<85 or len(resolved)!=1:return None
            if abs((date.fromisoformat(a['date'])-date.fromisoformat(b['date'])).days)>3:return None
        elif q<95:
            # Explicit, unique initials or a dated invoice, never surname alone.
            if q==85:pass
            elif q>=65 and same_inv and len(resolved)==1:pass
            else:return None
    allw=[w for a in resolved for w in a['where'].split('; ')]
    if len(allw)!=len(set(allw)):return None
    ev={'source':source_sha,'rows':[{k:a[k] for k in ('name','date','amount','article','source_article','purpose','where')} for a in resolved],
        'article':cat,'source_article':' / '.join(dict.fromkeys(a['source_article'] for a in resolved)),
        'match':x['match']+'; подтверждено повторной сверкой реестра','strong':True}
    return cat,ev

def plan_from_source(state,raw,source_sha,match,reg,ledger):
    src,by,meta=get_source_rows(match,raw)
    new,report=match.proposals(state,raw)
    items=new+report['classified_rows']
    require(len({x['id'] for x in items})==len(items),'MATCH_DUPLICATE')
    candidates={}
    for x in items:
        p=candidate_evidence(state,x,by,source_sha,match,reg,ledger)
        if p:candidates[x['id']]=p
    return candidates,report,src,items

def bank_plan(state,inputs,match,reg,ledger):
    original=deepcopy(match.ALIASES);match.ALIASES.update(EXTRA_ALIASES)
    try:
        plans=[plan_from_source(state,raw,sha,match,reg,ledger) for raw,sha in inputs]
    finally:
        match.ALIASES.clear();match.ALIASES.update(original)
    out=deepcopy(state);links=out.setdefault('registry_evidence',{})
    own=out['accounts']
    occupied={w:ident for ident,ev in links.items() for row in ev['rows'] for w in row['where'].split('; ')}
    candidates={};blocked=Counter()
    for ident in set().union(*(set(plan[0]) for plan in plans)):
        alternatives=[p[0][ident] for p in plans if ident in p[0]]
        if len({a[0] for a in alternatives})!=1:blocked['google_local_conflict']+=1;continue
        # The local editable registry wins for identical classification; Google
        # only supplements if the current registry has no contrary candidate.
        if len(plans)>1:
            for p in plans:
                cp=[r for r in p[3] if r['id']==ident]
                if cp and cp[0].get('category') not in (None,alternatives[0][0]):
                    blocked['google_local_conflict']+=1;break
            else:candidates[ident]=alternatives[0];continue
            continue
        candidates[ident]=alternatives[0]
    claims=defaultdict(set)
    for ident,(cat,ev) in candidates.items():
        for row in ev['rows']:
            for w in row['where'].split('; '):claims[w].add(ident)
    changed=[];attached=[];manual=[]
    for ident,(cat,ev) in sorted(candidates.items()):
        r=out['records'][ident]
        if not scoped(r) or r.get('counter_hash') in own:continue
        if any(len(claims[w])!=1 or occupied.get(w,ident)!=ident for row in ev['rows'] for w in row['where'].split('; ')):
            blocked['source_claimed_elsewhere']+=1;continue
        old=links.get(ident)
        if old and (evidence_rows(old)!=evidence_rows(ev) or old['source']!=ev['source']):
            blocked['existing_evidence_preserved']+=1;continue
        if r['category']!=cat:
            if (r['status'] not in ('rule','review','proposed') or r.get('history') or
                r['category'] not in ORDINARY|{'review','rent_review'} or ident in state.get('advertising_links',{})):
                manual.append(r);continue
            r['history'].append({k:r[k] for k in ('category','status','reason')}|{'action':'registry_match','actor':ACTOR})
            oldcat=r['category'];r.update(category=cat,status='confirmed',reason='Подтверждено по реестру оплат')
            changed.append(dict(id=ident,debit=r['debit'],old=oldcat,new=cat,date=r['date']))
        if not old:
            links[ident]=ev;attached.append(ident)
            for row in ev['rows']:
                for w in row['where'].split('; '):occupied[w]=ident
    if changed or attached:
        out['revision']+=1
        if attached:out.setdefault('registry_evidence_history',[]).append({'at':reg.now(),'actor':ACTOR,'action':'link','ids':attached})
    elif 'registry_evidence' not in state:
        del out['registry_evidence']
    # Summaries are only for August-Dec; previous months unchanged.
    original=deepcopy(match.ALIASES);match.ALIASES.update(EXTRA_ALIASES)
    try:
        _,meta=match.proposals(out,inputs[0][0])
    finally:match.ALIASES.clear();match.ALIASES.update(original)
    conflict=[r for r in meta['classified_rows'] if r['date'][:7] in SCOPE and 'расхождение' in r.get('comparison','').casefold()]
    report={'reclassified':counts(changed),'new_evidence':len(attached),'confirmed_conflict_preserved':counts(manual),
        'remaining_conflicts':counts(conflict),'blocked':dict(blocked),'accountant_source_rows':[{'source':'AZ_BAZE' if i==0 else 'LIVE_GOOGLE','rows':sum(a['date'][:7] in SCOPE for a in plan[2]),'unmatched':sum(a['date'][:7] in SCOPE for a in plan[1].get('unresolved_rows',[]))} for i,plan in enumerate(plans)]}
    for m in sorted(SCOPE):
        rr=[r for r in out['records'].values() if scoped(r) and r['date'].startswith(m) and r.get('counter_hash') not in own]
        report[m]={'unallocated':counts([r for r in rr if r['category']=='review']),
                   'special_review':counts([r for r in rr if r['category'] in ('rent_review','tax_review')]),
                   'article_conflicts':counts([r for r in conflict if r['date'].startswith(m)]),
                   'bank_outflow':counts(rr),'linked':counts([r for r in rr if r['id'] in links])}
    return out,report

# Names follow the existing advertising registry, not guesses about vendor-wide service.
AD_MARKERS={
    'yandex_ads':r'\b(?:яндекс|янднекс)\s+директ\b|\byandex\s+direct\b|\bконтекстн\w*\s+реклам\w*\s+яндекс\b',
    'prodoctorov':r'\bпро\s*докторов\b|\bprodoctorov\b',
    '2gis':r'\b(?:2\s*гис|дубль\s*гис|2\s*gis)\b',
    'napopravku':r'\bна\s*поправку\b|\bnapopravku\b',
    '32top':r'\b32\s*(?:top|топ)\b',
    'instagram':r'\b(?:instagram|инстаграм)\b'}
MONTH_FORMS={'январь':1,'января':1,'февраль':2,'февраля':2,'март':3,'марта':3,'апрель':4,'апреля':4,'май':5,'мая':5,'июнь':6,'июня':6,'июль':7,'июля':7,'август':8,'августа':8,'сентябрь':9,'сентября':9,'октябрь':10,'октября':10,'ноябрь':11,'ноября':11,'декабрь':12,'декабря':12}
def explicit_period(text):
    hits=set()
    for m in re.finditer(r'\bза\s+('+'|'.join(MONTH_FORMS)+r')\b(?:\s+(20\d\d))?',text):
        hits.add(f"{m.group(2) or '2026'}-{MONTH_FORMS[m.group(1)]:02}")
    return hits

def ad_source(texts,sources,match):
    t=' '.join(match.words(t) for t in texts)
    hits=set()
    for key,pattern in AD_MARKERS.items():
        if re.search(pattern,t):
            matches=[k for k,name in sources.items() if k==key or re.search(pattern,match.words(name))]
            if len(matches)==1:hits.add(matches[0])
            elif len(matches)>1:return None
    return next(iter(hits)) if len(hits)==1 else None

def ads_plan(state,reg,match,ads,conn):
    store=ads._load_cost_store(conn);adstate=ads.advertising_monthly_costs.load(conn)
    rows=ads.advertising_monthly_costs.records(ads._monthly_core,store,adstate)
    sources={r['source_key']:r['source_name'] for r in ads._source_registry(conn,store)}
    index=defaultdict(list)
    for a in rows:
        try:
            if a.get('month') and a.get('source') in sources and cents(a.get('amount')) is not None:index[(a['source'],a['month'])].append(a)
        except (ValueError,TypeError,ArithmeticError):continue
    out=deepcopy(state);new=[];blocked=Counter();cash_basis=Counter()
    marketing=[r for r in state['records'].values() if scoped(r) and r['category']=='marketing' and r.get('counter_hash') not in state['accounts']]
    for b in marketing:
        if b['id'] in out.get('advertising_links',{}):continue
        ev=state.get('registry_evidence',{}).get(b['id'],{})
        texts=[b['purpose']]+[r.get('purpose','') for r in ev.get('rows',[])]
        key=ad_source(texts,sources,match)
        month=b['date'][:7]
        periods=set().union(*(explicit_period(match.words(t)) for t in texts))
        if len(periods)>1:blocked['ambiguous_service_period']+=1;continue
        if periods:
            p=next(iter(periods))
            if p not in SCOPE:blocked['outside_scope_period']+=1;continue
        else:p=month
        basis='explicit_service_period' if periods else 'cash_payment_month'
        if key is None:
            # An existing fixed cost is evidence only when the exact amount
            # and distinctive source identity both agree, with exactly one row.
            candidates=[]
            for (s,m),aa in index.items():
                if m!=p:continue
                for a in aa:
                    if cents(a['amount'])!=b['debit']:continue
                    label=a.get('label','')
                    if match.name_quality(sources[s],b['name'])>=95 or (label and match.name_quality(label,b['name'])>=95):
                        candidates.append((s,a['id']))
            if len(candidates)==1 and sum(1 for other in marketing if other['date'][:7]==month and other['debit']==b['debit'])==1 and not any(link.get('source_key')==candidates[0][0] and link.get('period')==p and state['records'][ident]['debit']==b['debit'] for ident,link in out.get('advertising_links',{}).items()):
                key=candidates[0][0];basis='exact_fixed_cost_source'
            else:blocked['source_not_proved']+=1;continue
        out=reg.advertising_link(out,b['id'],out['revision'],key,p,ACTOR)
        # Existing link is informational only; never change a report cost or Direct spend.
        out['advertising_link_history'][-1]['basis']=basis
        new.append(b);cash_basis[basis]+=1
    links=out.get('advertising_links',{})
    result={'new_links':counts(new),'remaining':counts([r for r in marketing if r['id'] not in links]),
            'basis':dict(cash_basis),'blocked':dict(blocked),'fixed_cost_and_direct_unchanged':True}
    for m in sorted(SCOPE):
        rr=[r for r in marketing if r['date'].startswith(m)]
        first=date.fromisoformat(m+'-01');last=min(ASOF,first.replace(day=calendar.monthrange(first.year,first.month)[1]))
        v=ads.advertising_monthly_costs.period_costs(ads._monthly_core,conn,first,last)
        result[m]={'cash':counts(rr),'linked_by_payment_date':counts([r for r in rr if r['id'] in links]),
                   'unlinked':counts([r for r in rr if r['id'] not in links]),'fixed_kopecks':cents(v.get('fixed')),
                   'direct_kopecks':cents(v.get('direct')),'report_complete':bool(v.get('complete')),
                   'report_total_kopecks':cents(v.get('total')),'cash_not_added_to_report':True}
    return out,result

def check_scope(before,after):
    invariant(before,after)
    for ident,r in before['records'].items():
        if r['date'][:7] not in SCOPE:
            require(r==after['records'][ident],'OLD_BANK_ROW_CHANGED')
            for k in ('registry_evidence','advertising_links'):
                require(before.get(k,{}).get(ident)==after.get(k,{}).get(ident),'OLD_LINK_CHANGED')
    for ident,ev in before.get('registry_evidence',{}).items():
        require(after.get('registry_evidence',{}).get(ident)==ev,'OLD_REGISTRY_LINK_CHANGED')

def bank_and_ads(bank,reg,match,ledger,connect):
    require((bank.STATE/'ledger.enc').is_file(),'BANK_STATE_MISSING')
    # Try the already configured, authorized Google read-only export first.
    fresh=None
    try:
        import book_google_source as google
        fresh=reg.parse_workbook('payments',google.fetch('payments'))
        emit('GOOGLE_PAYMENTS_SOURCE',{'status':'READ_ONLY_FETCHED'})
    except Exception as e:
        emit('GOOGLE_PAYMENTS_SOURCE',{'status':'LIVE_FETCH_UNAVAILABLE_USING_IMPORTED_ACCOUNTANT_REGISTER','error':type(e).__name__})
    with reg.locked(),bank.locked():
        book=reg.load('payments');require(book is not None,'PAYMENT_BOOK_MISSING')
        inputs=[(reg.matching_xlsx(book),book['source_sha'])]
        if fresh is not None:
            inputs.append((reg.matching_xlsx(fresh),fresh['source_sha']))
        b=bank.load_state();after,report=bank_plan(b,inputs,match,reg,ledger)
        replay,_=bank_plan(after,inputs,match,reg,ledger);require(replay==after,'BANK_REPLAY_CHANGED')
        ads_ok=True
        try:
            import advertising_report as ads
            with connect() as c:
                a,ad=ads_plan(after,reg,match,ads,c);a2,_=ads_plan(a,reg,match,ads,c)
                require(a==a2,'ADS_REPLAY_CHANGED');after=a
            emit('ADVERTISING_AUG_DEC',ad)
        except Exception as e:
            ads_ok=False;emit('ADVERTISING_BLOCKED',{'error':type(e).__name__})
        check_scope(b,after)
        if b!=after:
            backing=private_backup(bank.STATE/'ledger.enc')
            bank.save_state(after)
            require(bank.load_state()==after,'BANK_READBACK')
            emit('BANK_BACKUP',backing)
        emit('BANK_AUG_DEC',report)
        return ads_ok

def patch_code(raw):
    s=raw.decode('utf-8')
    if OPU_ADAPTER in s:
        require(s.count(OPU_ADAPTER)==1 and digest(s.replace(OPU_ADAPTER,'',1).encode('utf-8'))==ECON_BASE,'UNEXPECTED_PERIOD_ADAPTER')
        return raw
    require(digest(raw)==ECON_BASE,'UNEXPECTED_ECONOMICS_CODE')
    funcs=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name=='_load_data']
    require(len(funcs)==1,'ECON_LOAD_FUNCTION')
    last=funcs[0].body[-1]
    require(isinstance(last,ast.Return) and isinstance(last.value,ast.Name) and last.value.id=='data' and last.col_offset==4,'ECON_RETURN_CONTRACT')
    lines=s.splitlines(keepends=True)
    require(lines[last.lineno-1].strip()=='return data','ECON_RETURN_LINE')
    lines.insert(last.lineno-1,OPU_ADAPTER)
    patched=''.join(lines).encode('utf-8')
    compile(patched,'economics_control.py','exec')
    return patched

def temporary_reader(econ):
    # Preflight the exact candidate method from the installed source in memory.
    s=patch_code((ROOT/'economics_control.py').read_bytes()).decode('utf-8')
    n=next(n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name=='_load_data')
    old=econ._load_data
    exec(compile(ast.Module(body=[n],type_ignores=[]),'economics_control.py','exec'),econ.__dict__)
    return old

def prepare_opu(econ,pr,fot):
    snapshot=load_opu_snapshot();raw=econ.DATA_PATH.read_bytes();data=json.loads(raw)
    require(data['control']['status']=='OK','OPU_BASE_CONTROL')
    econ._validate_payload(data)
    august,_=opu_projection(econ,subset_snapshot(snapshot,['2026-08']))
    extra,ident=opu_projection(econ,subset_snapshot(snapshot,NEW))
    corrected=correct_aug(data,august,econ)
    require(correct_aug(corrected,august,econ)==corrected,'AUGUST_REPLAY_CHANGED')
    if data.get('opu_period'):
        require(data['opu_period']==MONTHS[:11] and data['period']==MONTHS[:8],'UNEXPECTED_OPU_PERIOD')
        out=extend_opu(corrected,extra,ident,econ)
    else:
        out=extend_opu(corrected,extra,ident,econ)
        # Keep the canonical stored payroll scope byte-semantically unchanged.
        # Expose the OPU scope only *after* the existing payroll projection.
        out['opu_period']=out['period']
        out['period']=list(data['period'])
    require(out['period']==data['period'] and out['payroll']==data['payroll'],'RAW_PAYROLL_CHANGED')
    require(extend_opu(out,extra,ident,econ)==out,'OPU_REPLAY_CHANGED')
    period=econ.PERIOD
    try:
        econ.PERIOD=out['opu_period'];validation=econ._validate_payload(out)
    finally:econ.PERIOD=period
    require(validation['status']=='OK','OPU_FULL_VALIDATION')
    return raw,data,out,extra,ident

def verify_opu_projection(econ,pr,fot,data,out,simulate):
    baseline_dashboard=econ._load_data()
    baseline_fot=fot.payroll_sources()
    baseline_manual=fot.load_manual()
    base_months={m:fot.payroll_month(m,baseline_fot,baseline_manual) for m in MONTHS}
    registry=pr.load_registry()
    require(pr.merge_economics_payload(data,registry).get('payroll')==pr.merge_economics_payload(out,registry).get('payroll'),'OPU_WOULD_CHANGE_PAYROLL')
    oldpath=econ.DATA_PATH;oldmethod=econ._load_data
    with tempfile.TemporaryDirectory(prefix='az-opu-preflight-') as td:
        target=Path(td)/'candidate.json';target.write_bytes(json.dumps(out,ensure_ascii=False,separators=(',',':')).encode())
        try:
            econ.DATA_PATH=target
            if simulate:temporary_reader(econ)
            dash=econ._load_data();ff=fot.payroll_sources()
            require(dash['period']==MONTHS[:11],'OPU_DISPLAY_RANGE')
            require(dash['payroll']==baseline_dashboard['payroll'] and ff==baseline_fot,'OPU_OVERLAY_CHANGED_PAYROLL')
            require({m:fot.payroll_month(m,ff,baseline_manual) for m in MONTHS}==base_months,'FOT_MONTH_CHANGED')
        finally:
            econ.DATA_PATH=oldpath;econ._load_data=oldmethod
    return baseline_dashboard['payroll'],baseline_fot,base_months

def atomic(path,b,meta):
    fd,tmp=tempfile.mkstemp(prefix='.'+path.name+'.r3-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),stat.S_IMODE(meta.st_mode))
            if os.geteuid()==0:os.fchown(f.fileno(),meta.st_uid,meta.st_gid)
            f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);tmp=None
        d=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if tmp:os.unlink(tmp)

def apply_opu(econ,pr,fot,preflight):
    raw,data,out,extra,ident=prepare_opu(econ,pr,fot)
    baseline=verify_opu_projection(econ,pr,fot,data,out,simulate=preflight)
    if preflight:
        emit('OPU_R3_PREFLIGHT',{'status':'PASS','august_reconciled':True,'new_months':NEW,'payroll_and_january_unchanged':True,
             'accountant_source_rechecked':'2026-12-25','december':'SOURCE_OPEN_MISSING','no_writes':True})
        return
    if data!=out:
        path=econ.DATA_PATH;meta=path.lstat()
        require(stat.S_ISREG(meta.st_mode) and meta.st_uid==os.geteuid() and path.read_bytes()==raw,'OPU_FILE_OR_CONCURRENT_EDIT')
        new=json.dumps(out,ensure_ascii=False,separators=(',',':')).encode()
        backup=private_backup(path)
        require(path.read_bytes()==raw,'OPU_CONCURRENT_EDIT')
        try:
            atomic(path,new,meta)
            require(path.read_bytes()==new,'OPU_READBACK')
            d=econ._load_data();f=fot.payroll_sources()
            require(d['period']==MONTHS[:11] and d['payroll']==baseline[0] and f==baseline[1],'OPU_LIVE_PAYROLL_OR_PERIOD')
            require({m:fot.payroll_month(m,f,fot.load_manual()) for m in MONTHS}==baseline[2],'OPU_LIVE_FOT_CHANGED')
        except BaseException:
            if path.read_bytes()==new:atomic(path,raw,meta)
            raise
        emit('OPU_BACKUP',backup)
    emit('OPU_AUGUST_SOURCE',{'before':{k:cents(v['2026-08']) for k,v in data['opu'].items() if isinstance(v,dict)},'after':{k:cents(v['2026-08']) for k,v in out['opu'].items() if isinstance(v,dict)},'expense_breakdown_reconciled':True})
    for m in NEW:
        emit('OPU_MONTH',{'month':m,'revenue_net_kopecks':cents(extra['revenue_net'][m]),
                          'expenses_kopecks':cents(extra['direct_expenses'][m]+extra['indirect_expenses'][m]),
                          'net_profit_kopecks':cents(extra['net_profit'][m]),'ident_revenue_kopecks':cents(ident.get(m))})
    emit('OPU_R3',{'status':'APPLIED' if data!=out else 'ALREADY_APPLIED','months':NEW,'august_reconciled':True,'jan_jul_unchanged':True,'payroll_projection_identical':True,'december':'OPEN'})

def runtime_check():
    require(os.uname().nodename.split('.')[0]=='vdska' and Path.cwd()==ROOT,'WRONG_RUNTIME')
    for k,v in {**EXPECTED,**FIXED_HASHES}.items():
        require(digest((ROOT/k).read_bytes())==v,'UNEXPECTED_RUNTIME_VERSION_'+k.replace('.','_').upper())
    patch_code((ROOT/'economics_control.py').read_bytes())

def worker(mode):
    require(os.geteuid()!=0,'WORKER_MUST_NOT_BE_ROOT')
    runtime_check();sys.path.insert(0,str(ROOT));sys.dont_write_bytecode=True
    connect=app_stub()
    import bank_ledger as ledger,bank_bookkeeping as bank,bank_registry as match,book_registry as reg
    import payroll_registry as pr,doctor_economics as fot,economics_control as econ
    watch=[reg.STATE/'payments.enc',reg.STATE/'payroll.enc',STATE/'payment-schedule-v1/schedule.enc',
           fot.STATE/'payroll-input.json',fot.STATE/'payroll-import.json',STATE/'payroll-registry.json']
    def hashes():return {str(p):digest(p.read_bytes()) if p.is_file() else None for p in watch}
    before=hashes()
    if mode=='preflight':
        apply_opu(econ,pr,fot,True)
        return
    if mode=='opu':
        apply_opu(econ,pr,fot,False)
        require(before==hashes(),'PROTECTED_DATA_CHANGED')
        return
    if mode=='bank':
        ads_ok=bank_and_ads(bank,reg,match,ledger,connect)
        require(before==hashes(),'PROTECTED_DATA_CHANGED')
        emit('AUG_DEC_BANK_ADS_COMPLETE',{'status':'REVIEW_RESULTS','registry_formula_inputs_unchanged':True,
            'new_payments':0,'jan_jul_unchanged':True,'alpha_not_used':True,'ads_pass':ads_ok})
        if not ads_ok:sys.exit(1)
        return
    raise ValueError('UNKNOWN_WORKER')

def root_main():
    import subprocess as sp, time,http.client
    require(os.geteuid()==0,'ROOT_REQUIRED');runtime_check();load_opu_snapshot()
    p=ROOT/'economics_control.py';raw=p.read_bytes();patch=patch_code(raw);meta=p.lstat()
    require(stat.S_ISREG(meta.st_mode) and not p.is_symlink(),'ECON_FILE')
    require(sp.check_output(['systemctl','is-active',SERVICE],text=True).strip()=='active','SERVICE_NOT_ACTIVE')
    script=Path(__file__).read_bytes()
    def run(mode):
        r=sp.run(['runuser','-u','azadmin','-g','www-data','--',str(ROOT/'venv/bin/python'),'-B','-','--worker',mode],
                 input=script,cwd=ROOT)
        return r.returncode==0
    def health():
        for i in range(25):
            try:
                c=http.client.HTTPConnection('127.0.0.1',8001,timeout=4)
                c.request('GET','/health',headers={'Host':'az-baze.ru'})
                rr=c.getresponse();rr.read();c.close()
                if rr.status==200 and sp.check_output(['systemctl','is-active',SERVICE],text=True).strip()=='active':return True
            except (OSError,sp.SubprocessError):pass
            time.sleep(1)
        return False
    def restart():
        sp.run(['systemctl','restart',SERVICE],check=True,timeout=90)
        require(health(),'AZ_SERVICE_HEALTH')
    opu_ok=False
    if run('preflight'):
        installed=False
        try:
            if patch!=raw:
                d=Path('/var/backups/az-baze');require(d.is_dir(),'BACKUP_ROOT_MISSING')
                backup=Path(tempfile.mkdtemp(prefix='finance-opu-r3-',dir=d))
                (backup/'economics_control.py').write_bytes(raw)
                require(p.read_bytes()==raw,'ECON_CONCURRENT_EDIT')
                atomic(p,patch,meta);installed=True
                require(p.read_bytes()==patch,'ECON_PATCH_READBACK')
                restart();emit('OPU_PERIOD_ADAPTER',{'backup':str(backup),'source_sha256':digest(patch),'only_az_service_restarted':True})
            opu_ok=run('opu')
            if not opu_ok and installed:
                # The worker rolls back data on failure. Never restore the old
                # adapter if the data marker is already committed and verified.
                require(p.read_bytes()==patch,'ECON_CONCURRENT_EDIT')
                dp=STATE/'economics-control.json'
                if not json.loads(dp.read_bytes()).get('opu_period'):
                    atomic(p,raw,meta);restart()
                else:emit('OPU_REVIEW','adapter retained because OPU data marker exists')
        except Exception as e:
            if installed:
                dp=STATE/'economics-control.json'
                if not json.loads(dp.read_bytes()).get('opu_period') and p.read_bytes()==patch:
                    atomic(p,raw,meta);restart()
            emit('OPU_BLOCKED',{'error':type(e).__name__})
    else:emit('OPU_BLOCKED','preflight rejected; no code or OPU changes')
    bank_ok=run('bank')
    runtime_check()
    emit('AZ_FINANCE_AUG_DEC_R3_COMPLETE',{'opu':opu_ok,'bank_and_ads':bank_ok,'other_services_unchanged':True,
         'financial_formulas_unchanged':True,'payroll_january_prosthetics_unchanged':True,'no_new_payments':True,
         'status':'REVIEW_COUNTS' if opu_ok and bank_ok else 'PARTIAL_REVIEW'})
    if not opu_ok or not bank_ok:sys.exit(1)

if __name__=='__main__':
    try:
        if len(sys.argv)==3 and sys.argv[1]=='--worker':worker(sys.argv[2])
        else:root_main()
    except Exception as e:
        tb=e.__traceback__
        while tb and tb.tb_next:tb=tb.tb_next
        emit('AZ_FINANCE_R3_STOP',{'error':type(e).__name__,'code':str(e) if isinstance(e,ValueError) and re.fullmatch(r'[A-Z0-9_]+',str(e)) else None,'line':tb.tb_lineno if tb else None})
        sys.exit(1)
