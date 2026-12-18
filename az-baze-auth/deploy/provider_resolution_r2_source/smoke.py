"""Synthetic directory, real Q08 validators, temporary DBs, no production I/O."""
import ast,copy,importlib.util,json,sqlite3,sys,types,tempfile,contextlib
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
HERE=Path(__file__).parent
MODE=sys.argv[1] if len(sys.argv)>1 else 'local'
if MODE=='local':
    runtime=HERE.parent/'azfin-base';reports=HERE.parent/'azfin-candidate-r2/ident_az_reports.py';storage=HERE.parent/'azfin-r2/report_storage.py'
    try:import flask
    except ImportError:
        fake=types.ModuleType('flask');fake.Response=object;fake.request=None;sys.modules['flask']=fake
else:
    runtime=Path(sys.argv[2]);reports=HERE/'ident_az_reports.py';storage=HERE/'report_storage.py'
for name in ('doctor_service_totals','management_lab','cash_payments','completed_visit_totals'):
    sys.modules[name]=types.ModuleType(name)
def mod(name,path):
    spec=importlib.util.spec_from_file_location(name,path);obj=importlib.util.module_from_spec(spec);sys.modules[name]=obj;spec.loader.exec_module(obj);return obj
v=mod('ident_az_v2',runtime/'ident_az_v2.py');r=mod('ident_az_reports',reports);m=mod('provider_resolution',HERE/'provider_resolution.py')
source=ast.parse(storage.read_text());s=types.ModuleType('report_storage');sys.modules['report_storage']=s
wanted={'_paid_patient_interval','_combine_paid_patient_sets','_scoped_automatic_paid_counts'}
nodes=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name in wanted];assert {n.name for n in nodes}==wanted
exec(compile(ast.Module(body=nodes,type_ignores=[]),'real-counts','exec'),s.__dict__)
class Clock(datetime):
    @classmethod
    def now(cls,tz=None):return cls(2026,12,18,8,tzinfo=timezone.utc).astimezone(tz) if tz else cls(2026,12,18,8)
m.datetime=Clock
A,B='2026-12-01','2026-12-18';OBS='2026-12-18T04:30:00Z';P='p-'+'a'*64;Q='p-'+'b'*64;T='p-'+'c'*64
policy={'activate_from':A,'provider_links':{'1':'Alpha','2':'Beta'}};original=copy.deepcopy(policy)
class Reg:zone=ZoneInfo('Asia/Novosibirsk');streams={'p':{'dataset':'providers_v1'},'q':{'dataset':'paid_services_period_v1'}}
with tempfile.TemporaryDirectory() as td:
    path=Path(td);source_db=path/'source.db';main_db=path/'az.db';db=sqlite3.connect(main_db);db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE provider_registry(source_name TEXT PRIMARY KEY,display_name TEXT NOT NULL,direction TEXT NOT NULL,source_filename TEXT,first_seen_at TEXT NOT NULL,last_seen_at TEXT NOT NULL,confirmed_by INTEGER,confirmed_at TEXT)');db.execute('CREATE TABLE protected(value TEXT)');db.execute("INSERT INTO protected VALUES('untouched')");db.commit()
    sc=sqlite3.connect(source_db);sc.executescript(v.SCHEMA)
    class Store:
        reg=Reg()
        @contextlib.contextmanager
        def connect(self):
            c=sqlite3.connect(source_db.as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
            try:yield c
            finally:c.close()
    store=Store();v.configured_store=lambda:store;v.private_config=lambda _:copy.deepcopy(policy)
    def mappings(c):
        maps={'dent':{'Alpha':'Alpha'},'structure':{'Beta':'Beta'},'lab':{}};ignored=set()
        for row in m.registry_rows(c):
            if row['direction']=='pending':continue
            for a in maps.values():a.pop(row['source_name'],None)
            if row['direction']=='ignore':ignored.add(row['source_name'])
            else:maps[row['direction']][row['source_name']]=row['display_name']
        return maps,ignored
    s._management_doctor_provider_mappings=mappings;s.DB_PATH=main_db
    def person(pid,name,active=True):return {'external_id':pid,'operation':'upsert','data':{'display_name':name,'active':active,'specialty':None}}
    people=[person('1','Alpha'),person('2','Beta'),person('3','Gamma Test Person')]
    def dictionary(rev,items):
        sc.executemany('INSERT INTO snapshot_rows VALUES(?,?,?,?,?)',[('p',rev,z['external_id'],None,json.dumps(z)) for z in items]);sc.execute('INSERT OR REPLACE INTO dictionary_heads VALUES(?,?)',('p',rev));sc.commit()
    dictionary('a',people)
    def moneyrow(pid,token,n):return {'operation':'upsert','external_id':'q08:'+pid+':'+token,'data':{'provider_id':pid,'patient_key':token,'period_from':A,'period_to_exclusive':B,'group_id':None,'level':'patient_provider','opening':'0','billed':str(n),'paid':str(n),'closing':'0','evidence_complete':True,'source_status':v.Q08_KNOWN_STATUS}}
    marker={'operation':'upsert','external_id':v.Q08_MEMBERSHIP_MARKER,'data':{'provider_id':None,'patient_key':None,'period_from':A,'period_to_exclusive':B,'group_id':None,'level':'residual','opening':None,'billed':None,'paid':None,'closing':None,'evidence_complete':False,'source_status':v.Q08_MEMBERSHIP_STATUS}}
    rows=[moneyrow('1',P,1000),moneyrow('2',Q,2000),moneyrow('3',T,3000),marker];seq=max(1600,r.Q08_R5_FIRST_SEQUENCE)
    sc.execute('INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',('q','snap','paid_services_period_v1',seq,seq,A,B,OBS,OBS,'partial_window',len(rows),'{}',None));sc.executemany('INSERT INTO snapshot_rows VALUES(?,?,?,?,?)',[('q','snap',z['external_id'],A,json.dumps(z)) for z in rows]);sc.commit();source_before=source_db.read_bytes()
    def view(c):
        st=m.load_state(c);link=st['policy']['provider_links'];maps,ignored=mappings(c);scope=r.normalize_scoped_paid_membership(rows,A,B,link,maps,ignored);counts=s._scoped_automatic_paid_counts(scope,maps,ignored);return {'_az_provider_resolution_revision':m.revision(c),'payer_by_date':{'2026-12-16':{'medicine':2,'dent':1,'structure':1},'2026-12-17':counts},'paid_cash':{'2026-12-16':{'medicine':3000,'dent':1000,'structure':2000},**({'2026-12-17':{'medicine':6000,'dent':4000,'structure':2000}} if counts.get('medicine')==3 else {})}}
    s.read_management_view=view
    a=db.total_changes;st=m.load_state(db);assert not m.exists(db,m.TABLE);assert st['people']['3']['linked'] is False;assert '1' in m.home_link(db);subset=m.current_subset(db,st);assert subset['unmapped_ids']=={'3'} and subset['known_payers']=={'medicine':2,'dent':1,'structure':1};assert subset['known_credited']=={'dent':1000.0,'structure':2000.0} and subset['unclassified_credited']==3000;note=m.summary(db,st);assert note['pending']==1 and note['last_exact']['date']=='2026-12-16' and 'unmapped_ids' not in note['partial'];assert db.total_changes==a
    # Independent cash-only unmatched employee, without polluting Q08.
    cashfn=v.finished_fact_days
    store.reg.streams['cash']={'dataset':'cash_operations_v1'}
    receipt={'status':'posted','operation_kind':'receipt','source_kind':'PaymentsIn','amount':'123','cash_bill_match_count':1,'cash_bill_id':'7','cash_bill_provider_id':'99','source_status':'known','kkm_id':'1'}
    v.finished_fact_days=lambda *args:iter([('2026-12-17',v.FULL,OBS,OBS,[{'data':receipt},{'data':{**receipt,'cash_bill_provider_id':'98','amount':'0'}},{'data':{**receipt,'cash_bill_provider_id':'97','source_status':'no_fiscal_check','kkm_id':None}}])])
    assert m.current_cash_unmapped(st)=={'99'} and m.financial_pending_ids(db,st,subset)=={'3','99'}
    assert m.summary(db,st)['financial_pending']==2
    cash_merge=r.merge_cash_core
    actual={'cashOOO':1200,'cashIP':1800,'cashTotal':3000}
    def fake_cash(c,sc,store,p,records,mappings,ignored):
        assert p['provider_links']['99']=='__AZ_UNASSIGNED_CASH_DIAGNOSTIC__99' and p['provider_links']['99'] in ignored
        return {'2026-12-17':{**actual,'cash_report':{'dentists':{'Alpha':1000},'clinicDocs':{'Beta':1100}}}},[]
    r.merge_cash_core=fake_cash
    assert m.known_cash_subset(db,st,{'99'},'2026-12-17',actual)=={'date':'2026-12-17','total':3000,'dent':1000,'structure':1100}
    assert m.known_cash_subset(db,st,{'99'},'2026-12-17',{**actual,'cashTotal':2999}) is None
    assert st['policy']==original
    r.merge_cash_core=cash_merge;v.finished_fact_days=cashfn;del store.reg.streams['cash']
    print('CASH_ONLY_UNMAPPED=PASS; CASH_DIAGNOSTIC_RECONCILIATION; NO_CROSS_SOURCE_SUM')
    stale=view(db);oldrev=st['revision'];assert m.confirm(db,'3','dent',oldrev,1);assert policy==original;assert source_db.read_bytes()==source_before;st=m.load_state(db);assert st['people']['3']['direction']=='dent';assert m.current_subset(db,st)['exact_payers']=={'medicine':3,'dent':2,'structure':1};assert m.ensure_view(db,stale,view)['payer_by_date']['2026-12-17']['medicine']==3
    try:m.confirm(db,'3','structure',oldrev,1)
    except ValueError:pass
    else:raise AssertionError('stale accepted')
    try:m.confirm(db,'3','structure',st['revision'],1)
    except ValueError:pass
    else:raise AssertionError('unconfirmed direction edit')
    assert m.confirm(db,'3','structure',st['revision'],1,change=True);st=m.load_state(db);assert st['people']['3']['direction']=='structure';assert len(list(db.execute('SELECT * FROM '+m.AUDIT)))==2
    renamed=person('3','Gamma New Surname',False);dictionary('b',[people[0],people[1],renamed]);st=m.load_state(db);assert st['people']['3']['linked'] and st['people']['3']['display']=='Gamma Test Person';assert st['people']['3']['name']=='Gamma New Surname';assert not st['people']['3']['active']
    dictionary('c',[people[0],people[1]]);st=m.load_state(db);assert st['people']['3']['linked'] and st['people']['3']['absent']
    if MODE=='local':
        import patch
        doc_source=patch.patch_doctor((HERE.parent/'az-doctor-workspace-r3/doctor_economics.py').read_text())
    else:doc_source=(HERE/'doctor_economics.py').read_text()
    doc_nodes=[n for n in ast.parse(doc_source).body if isinstance(n,ast.FunctionDef) and n.name in ('provider_catalog','rows_for')]
    ns={'json':json};exec(compile(ast.Module(body=doc_nodes,type_ignores=[]),'catalog','exec'),ns)
    with store.connect() as read_source:
        retained=ns['provider_catalog'](read_source,store,st['policy'],st['maps'],st['ignored']);assert retained['3']['active'] is False and retained['3']['name']=='Gamma Test Person' and retained['3']['direction']=='structure'
    dictionary('d',[people[0],people[1],person('3','Gamma Test Person'),person('4','Gamma Test Person')]);st=m.load_state(db)
    try:m.confirm(db,'4','dent',st['revision'],1)
    except ValueError:pass
    else:raise AssertionError('duplicate FIO auto-linked')
    assert m.confirm(db,'4','dent',st['revision'],1,separate=True);st=m.load_state(db);assert st['people']['4']['display']!=st['people']['3']['display'];assert m.link_rows(db)['3']!=m.link_rows(db)['4']
    assert db.execute('SELECT value FROM protected').fetchone()[0]=='untouched';assert policy==original
    print('DIRECTORY_SYNTHETIC=PASS; NO_GET_WRITES; R5_KNOWN_SUBSET; EXACT_AFTER_ASSIGNMENT; CACHE_REVISION; STALE; RENAME; INACTIVE; REMOVED_ID; DUPLICATE; AUDIT; PROTECTED_DB_UNCHANGED')
    if MODE!='local':
        from flask import Flask,Response,g,request,abort,redirect
        from functools import wraps
        import shutil
        templates=path/'templates';templates.mkdir();shutil.copy(HERE/'provider_resolution.html',templates/'provider_resolution.html');shutil.copy(HERE/'base.html',templates/'base.html')
        app=Flask(__name__,template_folder=str(templates));app.secret_key='synthetic';app.testing=True
        d=types.ModuleType('doctor_economics');d.refresh=lambda conn:None;sys.modules['doctor_economics']=d
        @app.before_request
        def actor():
            k=request.headers.get('X-Synthetic-Actor');g.user={'id':1,'who':k} if k else None
        def owner(u):return bool(u and u['who']=='owner')
        def rights(u):return {'reports'} if u and u['who'] in ('owner','reports') else set()
        def login(fn):
            @wraps(fn)
            def wrapped(*a,**kw):return fn(*a,**kw) if g.user else redirect('/login')
            return wrapped
        def csrf():
            if request.form.get('csrf')!='synthetic':abort(400)
        m.register(app,lambda:db,owner,login,csrf,lambda:'synthetic',rights)
        @app.get('/reports/management/')
        def managed():return Response('<html><body>report</body></html>',mimetype='text/html')
        cli=app.test_client();u='/reports/provider-links/';api='/api/reports/provider-resolution-status';o={'X-Synthetic-Actor':'owner'};staff={'X-Synthetic-Actor':'reports'};other={'X-Synthetic-Actor':'other'}
        dictionary('e',[people[0],people[1],person('3','Gamma Test Person'),person('4','Gamma Test Person'),person('5','Delta Test Person')]);rev=m.load_state(db)['revision'];n=db.total_changes
        assert cli.get(u).status_code==302 and cli.get(u,headers=staff).status_code==403 and cli.get(u,headers=other).status_code==403
        assert cli.get(api,headers=other).status_code==403;assert cli.get(api,headers=staff).status_code==200
        page=cli.get(u,headers=o);assert page.status_code==200 and 'Delta Test Person'.encode() in page.data and db.total_changes==n
        assert b'provider-resolution-banner.js' in cli.get('/reports/management/',headers=staff).data
        assert b'provider-resolution-banner.js' not in cli.get('/reports/management/',headers=other).data
        data={'id':'5','direction':'lab','revision':rev};assert cli.post(u,data=data,headers=o).status_code==400;data['csrf']='synthetic';assert cli.post(u,data=data,headers=staff).status_code==403
        assert cli.post(u,data=data,headers=o).status_code==302;assert m.load_state(db)['people']['5']['direction']=='lab';assert cli.post(u,data=data,headers=o).status_code==409
        print('PROVIDER_HTTP_SYNTHETIC=PASS; OWNER_ONLY; REPORT_STATUS_ACL; CSRF; STALE; SOURCE_LINK; NOTICE; NO_GET_WRITES')
    sc.close();db.close()
