"""Owner-controlled IDENT executor directory; only AZ BAZE metadata is mutable."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TABLE='az_ident_provider_links'
AUDIT='az_ident_provider_link_history'
DIRECTIONS={'dent':'Стоматология','structure':'Отдельная структура','lab':'ЗТЛ','ignore':'Не учитывать в медицинских направлениях'}
COLS=('source_name','display_name','direction','source_filename','first_seen_at','last_seen_at','confirmed_by','confirmed_at')
KEYS=('medicine','dent','structure')

def exists(c,table):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())

def link_rows(c):
    if not exists(c,TABLE):return {}
    return {str(x[0]):str(x[1]) for x in c.execute('SELECT provider_id,source_name FROM '+TABLE+' ORDER BY provider_id')}

def effective_policy(c,policy):
    """Keep the protected receiver configuration unchanged; extend only AZ links."""
    links=dict(policy['provider_links'])
    claimed={alias:pid for pid,alias in links.items()}
    for pid,alias in link_rows(c).items():
        if pid in links and links[pid]!=alias:raise ValueError('PROVIDER_LINK_CONFIG_CONFLICT')
        if alias in claimed and claimed[alias]!=pid:raise ValueError('PROVIDER_ALIAS_COLLISION')
        links[pid]=alias;claimed[alias]=pid
    return {**policy,'provider_links':links}

def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()

def registry_rows(c):
    if not exists(c,'provider_registry'):return []
    cur=c.execute('SELECT '+','.join(COLS)+' FROM provider_registry ORDER BY source_name')
    return [dict(zip(COLS,x)) for x in cur]

def revision(c):
    # The cache must not serve a prior classification after a POST. No writes on GET.
    links=link_rows(c)
    if not links:return 'no-local-links-v1'
    aliases=set(links.values())
    return digest([links,[r for r in registry_rows(c) if r['source_name'] in aliases]])

def ensure_view(conn,result,builder):
    current=revision(conn)
    if result.get('_az_provider_resolution_revision')==current:return result
    result=builder(conn)
    if result.get('_az_provider_resolution_revision')!=revision(conn):raise RuntimeError('PROVIDER_REVISION_CHANGED_RETRY')
    return result

def normalized(s):return ' '.join(str(s or '').casefold().replace('ё','е').split())
def short(name):
    p=name.split();return p[0]+' '+ ' '.join(t[0]+'.' for t in p[1:]) if len(p)>1 else name

def dictionary(store):
    import ident_az_reports as r
    sid=r.registered_stream(store,'providers_v1')
    if not sid:raise ValueError('Справочник исполнителей не получен')
    with store.connect() as c:
        c.execute('BEGIN')
        h=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',(sid,)).fetchone()
        if not h:raise ValueError('Справочник исполнителей не получен')
        result={}
        for row in c.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? ORDER BY external_id',(sid,h[0])):
            raw=json.loads(row[0]);pid=str(raw['external_id']);d=raw['data'];name=str(d.get('display_name') or '').strip()
            if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',pid) or not -2**31<=int(pid)<2**31 or not name or pid in result:raise ValueError('Некорректный справочник исполнителей')
            result[pid]={'id':pid,'name':name,'active':d.get('active'),'specialty':d.get('specialty')}
        if not result:raise ValueError('Пустой справочник исполнителей')
        return str(h[0]),result

def load_state(c):
    import ident_az_reports as r, ident_az_v2 as v, report_storage as s
    store=v.configured_store()
    if store is None:raise ValueError('IDENT не подключён')
    base=r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY))
    policy=effective_policy(c,base);maps,ignored=s._management_doctor_provider_mappings(c);known=r.approved_names(maps,ignored)
    head,people=dictionary(store);regs=registry_rows(c);byid=policy['provider_links'];items={}
    for pid,p in people.items():
        alias=byid.get(pid);approved=known.get(alias,set())
        direction,display=next(iter(approved)) if len(approved)==1 else (None,None)
        items[pid]={**p,'alias':alias,'direction':direction,'display':display,'linked':direction in DIRECTIONS,'ambiguous':len(approved)>1}
    for pid,alias in byid.items():
        if pid not in items:
            approved=known.get(alias,set());direction,display=next(iter(approved)) if len(approved)==1 else (None,None)
            items[pid]={'id':pid,'name':display or alias,'active':False,'specialty':None,'alias':alias,'direction':direction,'display':display,'linked':direction in DIRECTIONS,'ambiguous':len(approved)>1,'absent':True}
    return {'store':store,'base':base,'policy':policy,'maps':maps,'ignored':ignored,'known':known,'people':items,'registry':regs,'revision':digest([head,people,policy,regs])}

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS '+TABLE+' (provider_id TEXT PRIMARY KEY, source_name TEXT NOT NULL UNIQUE, confirmed_by INTEGER NOT NULL, confirmed_at TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS '+AUDIT+' (id INTEGER PRIMARY KEY AUTOINCREMENT, provider_id TEXT NOT NULL, source_name TEXT NOT NULL, previous_direction TEXT, new_direction TEXT NOT NULL, actor_id INTEGER NOT NULL, created_at TEXT NOT NULL)')

def choose(state,pid,separate):
    p=state['people'][pid];name=p['name'];names={normalized(name),normalized(short(name))};links=state['policy']['provider_links'];alias=p['alias']
    rows=state['registry'];byalias={x['source_name']:x for x in rows}
    claimed={v:k for k,v in links.items() if k!=pid}
    if alias:
        if alias in claimed:raise ValueError('Сопоставление конфликтует с другим IDENT ID')
        previous=byalias.get(alias);display=previous['display_name'] if previous else (p['display'] or name)
    else:
        options=[x for x in rows if normalized(x['source_name']) in names or normalized(x['display_name']) in names]
        # Never silently merge two distinct IDs with identical names.
        collision=any(normalized(a) in names or normalized(state['people'].get(other,{}).get('name')) in names for a,other in claimed.items())
        if len(options)>1 or any(x['source_name'] in claimed for x in options) or collision:
            if not separate:raise ValueError('Совпадение ФИО. Если это отдельный сотрудник, подтвердите отдельную карточку с IDENT ID.')
            alias=name+' [IDENT '+pid+']';display=alias;previous=byalias.get(alias)
            if previous or alias in claimed:raise ValueError('Отдельная карточка уже существует; обновите страницу')
        else:
            previous=options[0] if options else None
            alias=previous['source_name'] if previous else name
            display=previous['display_name'] if previous and previous['direction']!='pending' else name
    # Prevent same display from representing two independent IDENT IDs.
    for other,other_alias in links.items():
        if other==pid:continue
        for _dir,other_display in state['known'].get(other_alias,set()):
            if normalized(other_display)==normalized(display):raise ValueError('Такое отображаемое имя уже сопоставлено с другим IDENT ID')
    return alias,display,previous

def confirm(c,pid,direction,token,actor,separate=False,change=False):
    if not re.fullmatch(r'-?(?:0|[1-9][0-9]*)',pid) or not -2**31<=int(pid)<2**31 or direction not in DIRECTIONS:raise ValueError('Некорректное назначение')
    if c.in_transaction:raise ValueError('Обновите страницу и повторите')
    c.execute('BEGIN IMMEDIATE')
    try:
        state=load_state(c)
        if not hmac.compare_digest(str(token),state['revision']):raise ValueError('Справочник обновился. Проверьте назначение ещё раз.')
        if pid not in state['people']:raise ValueError('Исполнитель отсутствует в актуальном справочнике')
        p=state['people'][pid];old_dir=p['direction']
        if old_dir in DIRECTIONS and old_dir!=direction and not change:raise ValueError('Подтвердите изменение направления за все периоды')
        alias,display,previous=choose(state,pid,separate)
        if previous and previous['direction'] not in ('pending',direction) and not change:raise ValueError('Существующее направление отличается. Подтвердите изменение за все периоды.')
        if old_dir==direction and p['alias']==alias:
            c.rollback();return False
        if tuple(x[1] for x in c.execute('PRAGMA table_info(provider_registry)'))!=COLS:raise ValueError('Схема справочника изменилась')
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='provider_registry'").fetchone():raise ValueError('Справочник требует дополнительной проверки')
        init(c);now=datetime.now(timezone.utc).isoformat()
        if previous:
            c.execute('UPDATE provider_registry SET display_name=?,direction=?,last_seen_at=?,confirmed_by=?,confirmed_at=? WHERE source_name=?',(display,direction,now,actor,now,alias))
        else:
            c.execute('INSERT INTO provider_registry('+','.join(COLS)+') VALUES(?,?,?,?,?,?,?,?)',(alias,display,direction,None,now,now,actor,now))
        c.execute('INSERT INTO '+TABLE+'(provider_id,source_name,confirmed_by,confirmed_at) VALUES(?,?,?,?) ON CONFLICT(provider_id) DO UPDATE SET confirmed_by=excluded.confirmed_by,confirmed_at=excluded.confirmed_at WHERE source_name=excluded.source_name',(pid,alias,actor,now))
        links=effective_policy(c,state['base'])['provider_links']
        if links.get(pid)!=alias:raise ValueError('Сопоставление не сохранилось')
        import report_storage as s, ident_az_reports as r
        m,i=s._management_doctor_provider_mappings(c);known=r.approved_names(m,i);target=known.get(alias,set())
        if len(target)!=1 or next(iter(target))[0]!=direction or any(other!=pid and bool(known.get(other_alias,set()) & target) for other,other_alias in links.items()):raise ValueError('Направление или имя неоднозначно; запись не изменена')
        c.execute('INSERT INTO '+AUDIT+'(provider_id,source_name,previous_direction,new_direction,actor_id,created_at) VALUES(?,?,?,?,?,?)',(pid,alias,old_dir or (previous or {}).get('direction'),direction,actor,now))
        c.commit();return True
    except BaseException:
        c.rollback();raise

def current_subset(c,state):
    """Display lower bounds separately; never feed them into exact report formulas."""
    import ident_az_reports as r, ident_az_v2 as v, report_storage as s
    store=state['store'];q=store if r.registered_stream(store,'paid_services_period_v1') else v.configured_paid_period_store(store)
    if q is None:return None
    sid=r.registered_stream(q,'paid_services_period_v1')
    if not sid:return None
    today=datetime.now(timezone.utc).astimezone(q.reg.zone).date();a=today.replace(day=1).isoformat()
    with q.connect() as qc:
        qc.execute('BEGIN')
        x=qc.execute("SELECT snapshot_id,end,coverage,applied_at,observed_at,row_count,first_seq FROM snapshots WHERE stream_id=? AND dataset='paid_services_period_v1' AND start=? AND end>? AND end<=? ORDER BY end DESC,last_seq DESC LIMIT 1",(sid,a,a,(today+timedelta(days=1)).isoformat())).fetchone()
        if not x:return None
        snap,b,coverage,applied,observed,count,seq=x;day=v.day(b)-timedelta(days=1);ob=datetime.fromisoformat(observed.replace('Z','+00:00')).astimezone(q.reg.zone).date()
        if coverage not in ('partial_window',v.FULL) or (coverage==v.FULL and applied is None) or (v.day(b)>ob and (day!=today or ob!=today)):return None
        if qc.execute('SELECT 1 FROM day_heads WHERE stream_id=? AND day>=? AND day<? AND invalidated=1 LIMIT 1',(sid,a,b)).fetchone():return None
        rows=[json.loads(y[0]) for y in qc.execute('SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? ORDER BY external_id',(sid,snap))]
        if len(rows)!=count or not any(y['data'].get('source_status') in v.Q08_INVENTORY_MARKERS for y in rows):return None
        maps,ignored,links,known=state['maps'],state['ignored'],state['policy']['provider_links'],state['known']
        sc=r.normalize_scoped_paid_membership(rows,a,b,links,maps,ignored)
        certain=s._paid_patient_interval(sc['payload'],a,day.isoformat(),maps,ignored,membership_subset=True)
        if certain is None:return None
        combined=s._combine_paid_patient_sets([certain]);exact=s._scoped_automatic_paid_counts(sc,maps,ignored) or {}
        ids=set()
        for row in rows:
            d=row['data'];pid=d.get('provider_id');status=d.get('source_status')
            if status in v.Q08_INVENTORY_MARKERS or (status==v.Q08_KNOWN_STATUS and v.money(d['paid'],10)<=0):continue
            if len(known.get(links.get(pid),set()))!=1:ids.add(pid)
        result={'from':a,'to':day.isoformat(),'known_payers':{k:len(combined[k]) for k in KEYS},'exact_payers':{k:exact.get(k) for k in KEYS},'unmapped_ids':ids,'unknown_payment_members':len(sc['unmapped'])}
        if not ids:return result
        # All rows must first pass the existing R5 money contract. Unmapped
        # IDs are excluded only from this explicitly labeled diagnostic.
        if seq>=r.Q08_R5_FIRST_SEQUENCE and v.ticks(observed)>=v.ticks(r.Q08_R5_OBSERVED_FROM):
            try:
                ll=dict(links);ii=set(ignored)
                for pid in ids:
                    tag='__AZ_UNASSIGNED_DIAGNOSTIC__'+str(pid)
                    if tag in known:raise ValueError('diagnostic alias collision')
                    ll[pid]=tag;ii.add(tag)
                out=r.normalize_r5_doctor_money(rows,a,b,ll,maps,ii)
                result['known_credited']={'dent':sum(out['dentists'].values()),'structure':sum(out['clinicDocs'].values())}
                result['known_doctors']={'dent':out['dentists'],'structure':out['clinicDocs']}
                result['unclassified_credited']=sum(v.money(y['data']['paid'],10) for y in rows if y['data'].get('provider_id') in ids and y['data'].get('source_status')==v.Q08_KNOWN_STATUS)/10**10
            except (ValueError,TypeError,KeyError,ArithmeticError):pass
        return result

def current_cash_unmapped(state):
    """Detect current-month receipt links independently of credited Q08 money."""
    import ident_az_reports as r, ident_az_v2 as v
    store=state['store'];sid=r.registered_stream(store,'cash_operations_v1')
    if sid is None:return set()
    today=datetime.now(timezone.utc).astimezone(store.reg.zone).date();start=today.replace(day=1).isoformat();ids=set()
    known=state['known'];links=state['policy']['provider_links']
    with store.connect() as c:
        c.execute('BEGIN')
        for day,coverage,observed,applied,rows in v.finished_fact_days(c,sid,start):
            if day>today.isoformat() or coverage not in (v.FULL,'partial_window'):continue
            for row in rows:
                d=row['data']
                if d.get('status')!='posted' or d.get('operation_kind')!='receipt' or d.get('source_kind')!='PaymentsIn' or d.get('cash_bill_match_count')!=1 or d.get('cash_bill_id') is None or v.money(d['amount'],10)<=0:continue
                if d.get('source_status')=='no_fiscal_check' and d.get('kkm_id') is None:continue
                pid=d.get('cash_bill_provider_id')
                if len(known.get(links.get(pid),set()))!=1:ids.add(pid)
    return ids

def financial_pending_ids(c,state,partial=None):
    if partial is None:
        try:partial=current_subset(c,state)
        except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):partial=None
    ids=set(partial.get('unmapped_ids',())) if partial else set()
    try:ids.update(current_cash_unmapped(state))
    except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):pass
    return ids

def known_cash_subset(c,state,ids,target,actual):
    """Temporary ignore aliases ONLY for diagnostic lower-bound cash display.
    Credited Q08 and fiscal cash never share a numerator or modify report_data.
    """
    import ident_az_reports as r
    if not ids or not actual:return None
    ll=dict(state['policy']['provider_links']);ii=set(state['ignored'])
    for pid in ids:
        if pid is None:return None
        tag='__AZ_UNASSIGNED_CASH_DIAGNOSTIC__'+str(pid)
        if tag in state['known']:return None
        ll[pid]=tag;ii.add(tag)
    store=state['store']
    with store.connect() as sc:
        sc.execute('BEGIN');cash,_=r.merge_cash_core(c,sc,store,{**state['policy'],'provider_links':ll},{},mappings=state['maps'],ignored=ii)
    row=cash.get(target,{})
    if any(row.get(k)!=actual.get(k) for k in r.CASH_CORE_FIELDS):return None
    p=row.get('cash_report')
    if not isinstance(p,dict):return None
    return {'date':target,'total':row['cashTotal'],'dent':sum(p['dentists'].values()),'structure':sum(p['clinicDocs'].values())}

def summary(c,state):
    import report_storage as s
    pending={pid for pid,p in state['people'].items() if not p['linked'] and p['active'] is True}
    try:partial=current_subset(c,state)
    except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):partial=None
    ids=financial_pending_ids(c,state,partial)
    pending|=ids
    result={'pending':len(pending),'financial_pending':len(ids),'partial':None,'last_exact':None,'source_available':partial is not None,'cash_direction_unavailable':False,'known_cash':None}
    if not pending:return result
    if partial:
        result['partial']={k:x for k,x in partial.items() if k!='unmapped_ids'}
    if partial or ids:
        view=s.read_management_view(c);payers=view['payer_by_date'];cash=view['paid_cash'];month=datetime.now(timezone.utc).astimezone(ZoneInfo('Asia/Novosibirsk')).date().isoformat()[:7]
        entries={x['date']:x for x in (view.get('ident_status') or {}).get('cash_core_days',[]) if isinstance(x,dict) and str(x.get('date','')).startswith(month+'-')}
        target=max(list(entries)+([partial['to']] if partial else []),default=None)
        if target:
            result['cash_direction_unavailable']=target not in cash
            if result['cash_direction_unavailable']:
                try:result['known_cash']=known_cash_subset(c,state,ids,target,entries.get(target))
                except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):pass
            dates=[d for d,p in payers.items() if d[:7]==target[:7] and d<=target and all(type(p.get(k)) is int for k in KEYS) and all(type(cash.get(d,{}).get(k)) in (int,float) for k in KEYS)]
            if dates and (ids or result['cash_direction_unavailable']):
                d=max(dates);result['last_exact']={'date':d,'payers':{k:payers[d][k] for k in KEYS},'cash':{k:cash[d][k] for k in KEYS}}
    return result

def home_link(c):
    try:
        st=load_state(c);pending={pid for pid,p in st['people'].items() if not p['linked'] and p['active'] is True}
        try: pending.update(financial_pending_ids(c,st))
        except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):pass
        n=len(pending);label=f'Сотрудники IDENT · требуют назначения: {n}' if n else 'Сотрудники IDENT'
    except (ValueError,TypeError,KeyError,sqlite3.Error,OSError):label='Сотрудники IDENT · проверка недоступна'
    return '<a class="menu-btn active" href="/reports/provider-links/" id="az-provider-links">'+label+'</a>\n'

def register(app,db,is_owner,login_required,require_csrf,csrf_token,user_permissions):
    from flask import Response,abort,g,jsonify,redirect,render_template,request,url_for
    @app.route('/reports/provider-links/',methods=['GET','POST'])
    @login_required
    def az_provider_links():
        if not is_owner(g.user):abort(403)
        error=None;message=request.args.get('saved')
        if request.method=='POST':
            require_csrf()
            try:
                changed=confirm(db(),request.form.get('id',''),request.form.get('direction',''),request.form.get('revision',''),g.user['id'],request.form.get('separate')=='1',request.form.get('change')=='1')
                flag='ok'
                if changed:
                    # Snapshot analytics are a derived file, not payroll writes.
                    import doctor_economics as d, report_storage as s
                    from contextlib import closing
                    try:
                        with closing(sqlite3.connect(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
                            c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN');d.refresh(c)
                    except Exception:
                        app.logger.exception('Provider assignment saved; derived doctor snapshot refresh deferred');flag='deferred'
                return redirect(url_for('az_provider_links',saved=flag))
            except (ValueError,sqlite3.Error) as e:error=str(e) if isinstance(e,ValueError) else 'Не удалось сохранить назначение. Обновите страницу.'
        try:state=load_state(db())
        except (ValueError,sqlite3.Error,OSError,KeyError,TypeError):return render_template('provider_resolution.html',error='Справочник IDENT пока недоступен. Назначения не изменены.',pending=[],inactive=[],confirmed=[],directions=DIRECTIONS,csrf=csrf_token(),revision='',message=message),503
        try:financial=financial_pending_ids(db(),state)
        except (ValueError,TypeError,KeyError,ArithmeticError,sqlite3.Error,OSError):financial=set()
        people=sorted(({**p,'financial':pid in financial} for pid,p in state['people'].items()),key=lambda x:(normalized(x['name']),x['id']))
        pending=[p for p in people if not p['linked'] and (p['active'] is True or p['financial'])]
        return render_template('provider_resolution.html',error=error,pending=pending,inactive=[p for p in people if p['active'] is not True and p not in pending],confirmed=[p for p in people if p['active'] is True and p['linked']],directions=DIRECTIONS,csrf=csrf_token(),revision=state['revision'],message=message,missing_ids=sorted(str(x) for x in financial if x not in state['people'])),409 if error else 200
    @app.get('/api/reports/provider-resolution-status')
    @login_required
    def az_provider_status():
        if not is_owner(g.user) and 'reports' not in user_permissions(g.user):abort(403)
        try:out=summary(db(),load_state(db()))
        except (ValueError,TypeError,KeyError,sqlite3.Error,OSError,RuntimeError):return jsonify({'unavailable':True,'can_manage':is_owner(g.user)}),503
        out['can_manage']=is_owner(g.user);res=jsonify(out);res.headers['Cache-Control']='no-store';return res
    @app.get('/reports/provider-resolution-banner.js')
    @login_required
    def az_provider_banner_script():
        if not is_owner(g.user) and 'reports' not in user_permissions(g.user):abort(403)
        return Response(Path(__file__).with_name('provider_resolution_banner.js').read_text(encoding='utf-8'),mimetype='application/javascript',headers={'Cache-Control':'no-cache'})
    @app.after_request
    def az_provider_banner(response):
        if (request.path.startswith('/reports/') and request.path!='/reports/provider-links/' and response.status_code==200 and response.mimetype=='text/html' and not response.direct_passthrough and not response.headers.get('Content-Encoding') and getattr(g,'user',None) and (is_owner(g.user) or 'reports' in user_permissions(g.user))):
            raw=response.get_data();marker=b'</body>'
            if marker in raw and b'/reports/provider-resolution-banner.js' not in raw:
                response.set_data(raw.replace(marker,b'<script defer src="/reports/provider-resolution-banner.js?v=1"></script></body>',1));response.headers.pop('ETag',None)
        return response
