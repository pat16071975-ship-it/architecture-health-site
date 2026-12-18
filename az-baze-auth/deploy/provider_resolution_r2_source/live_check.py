import ast,contextlib,json,os,sqlite3,sys
from pathlib import Path
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,ident_az_reports as r
mode=sys.argv[1];stage=Path(sys.argv[2])
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    if mode=='pre':
        before=s._build_management_view(c)
        sys.path.insert(0,str(stage))
        import provider_resolution as p
        for mod,filename,functions in ((r,'ident_az_reports.py',{'project','merge_services'}),(s,'report_storage.py',{'_build_management_view','read_management_view'})):
            nodes=[n for n in ast.parse((stage/filename).read_text()).body if isinstance(n,ast.FunctionDef) and n.name in functions]
            assert {n.name for n in nodes}==functions
            exec(compile(ast.Module(body=nodes,type_ignores=[]),str(stage/filename),'exec'),mod.__dict__)
        after=s._build_management_view(c)
        for k in ('data','plans','payer_by_date','paid_cash','lab_paid','lab_days','doctor_days','daily_facts','doctor_paid_snapshots','doctor_paid_periods','staff_layout','downstream_rows'):
            if before.get(k)!=after.get(k):raise RuntimeError('EXISTING_REPORT_PROJECTION_CHANGED '+k)
        print('EXISTING_REPORT_PROJECTION=EXACT',flush=True)
    else:
        import provider_resolution as p
        after=s._build_management_view(c);cached=s.read_management_view(c)
        for k in ('payer_by_date','paid_cash','doctor_paid_periods','downstream_rows'):
            if after.get(k)!=cached.get(k):raise RuntimeError('CACHE_OR_REPORT_MISMATCH '+k)
        print('REPORT_CACHE=EXACT',flush=True)
    assert after['_az_provider_resolution_revision']==p.revision(c)
    assert not p.exists(c,p.TABLE) and not p.exists(c,p.AUDIT)
    state=p.load_state(c);subset=p.current_subset(c,state)
    print('DIRECTORY_READ_ONLY=PASS; PROVIDERS='+str(len(state['people']))+'; ACTIVE_UNASSIGNED='+str(sum(x['active'] is True and not x['linked'] for x in state['people'].values())),flush=True)
    for day in ('2026-12-17','2026-12-18'):
        pp=after['payer_by_date'].get(day,{});cash=after['paid_cash'].get(day,{})
        # Do not silently deploy over the known restored December period.
        if day=='2026-12-17':assert all(type(pp.get(k)) is int and type(cash.get(k)) in (int,float) for k in ('medicine','dent','structure'))
        print('DECEMBER_CHECK',day,json.dumps({'payers':{k:pp.get(k) for k in ('medicine','dent','structure')},'cash':{k:cash.get(k) for k in ('medicine','dent','structure')}},ensure_ascii=False),flush=True)
    assert c.execute('PRAGMA query_only').fetchone()[0]==1
    print('AZ_PROVIDER_RESOLUTION_'+mode.upper()+'=PASS; DB_READ_ONLY; LIVE_SOURCE_UNCHANGED',flush=True)
