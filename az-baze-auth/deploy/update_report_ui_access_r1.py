#!/usr/bin/env python3
"""AZ BAZE: reports-inherited doctor analytics, separate roster mutation right, compact billed freshness.
No changes to SQL, IDENT, finance formulas, data, or existing grants."""
import ast,fcntl,hashlib,http.client,os,signal,stat,subprocess as sp,sys,tempfile,time,shutil,re,inspect,pwd,grp
from pathlib import Path
R=Path('/opt/az-baze-auth');SITE=Path('/var/www/az-baze.ru/reports');U='az-baze-auth.service';V=R/'venv/bin/python'
KEY='doctor_economics_full'
EXPECTED={
 R/'app.py':'6376d3b6bfb96c09af17bcd35708f96c05917adfcadb8fcf7a4af318b4f4286a',
 R/'doctor_economics.py':'0e068c799967b3f5ff46745f802a6639e91cac37419cdbb326972c4c569138ee',
 R/'templates/user_form.html':'0033952064c3a98d1690c875df78c22b9e7b8959be8ee0d057f68899e96655c5',
 R/'templates/doctor_economics.html':'38a9c0e258def000035c97bc52e4faebeea0cada5768a6d83a94882608634809',
 SITE/'index.html':'26ca3563f975a5213d2ce147474bd2e30b6d1453c56dd5ba373cb8cadc8afb77',
 SITE/'period-view.js':'096e3a44a06d6d0814def15fc6877b97f51364a68c6cce61f10c10571773acc8',
}
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'EXACT_ANCHOR_CHANGED '+a[:120])
    return s.replace(a,b,1)
def sha(b):return hashlib.sha256(b).hexdigest()
def patch_app(s):
    a='    ("payment_schedule_full", "График оплат — полные права"),'
    s=once(s,a,a+'\n    ("doctor_economics_full", "Аналитика врачей — полные права"),')
    s=once(s,'EXPLICIT_PERMISSION_KEYS = ','DOCTOR_ECONOMICS_PERMISSION_KEYS = {"doctor_economics_full"}\nEXPLICIT_PERMISSION_KEYS = ')
    n=next(n for n in ast.parse(s).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPLICIT_PERMISSION_KEYS' for t in n.targets))
    expr=ast.get_source_segment(s,n)
    s=once(s,expr,expr+' | DOCTOR_ECONOMICS_PERMISSION_KEYS')
    sensitive='( {"bank_bookkeeping_view", "bank_bookkeeping_full"} | DOCTOR_COST_PERMISSION_KEYS | PAYMENT_SCHEDULE_PERMISSION_KEYS )'
    need(s.count(sensitive)==5,'EXACT_SENSITIVE_SCOPES')
    s=s.replace(sensitive,sensitive[:-2]+' | DOCTOR_ECONOMICS_PERMISSION_KEYS )')
    s=once(s,'else (user_permissions(row) - NN_PERMISSION_KEYS - CLINICAL_FILE_PERMISSION_KEYS - PAYMENT_SCHEDULE_PERMISSION_KEYS)',
           'else (user_permissions(row) - NN_PERMISSION_KEYS - CLINICAL_FILE_PERMISSION_KEYS - PAYMENT_SCHEDULE_PERMISSION_KEYS - DOCTOR_ECONOMICS_PERMISSION_KEYS)')
    return s

def patch_doctor(s):
    s=once(s,'from app import permission_required,is_owner,csrf_token,require_csrf,login_required,can_view_doctor_cost,can_edit_doctor_cost',
             'from app import permission_required,is_owner,csrf_token,require_csrf,login_required,can_view_doctor_cost,can_edit_doctor_cost,user_permissions')
    a='''    def owner_only(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not is_owner(g.user): abort(403)
            return fn(*a,**kw)
        return wrapped'''
    b='''    def can_manage_roster(user):
        return bool(user and "reports" in user_permissions(user) and
                    (is_owner(user) or "doctor_economics_full" in user_permissions(user)))

    def roster_write_required(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not can_manage_roster(g.user): abort(403)
            return fn(*a,**kw)
        return wrapped'''
    s=once(s,a,b)
    for name in ('doctor_economics_page','doctor_economics_data'):
        s=once(s,"    @permission_required('reports')\n    @owner_only\n    def "+name+"():","    @permission_required('reports')\n    def "+name+"():")
    s=once(s,"    @owner_only\n    def doctor_economics_visibility():","    @roster_write_required\n    def doctor_economics_visibility():")
    s=once(s,"        data['visibilityCsrf']=csrf_token()","        data['visibilityCsrf']=csrf_token() if can_manage_roster(g.user) else None")
    s=once(s,"        # Keep report owner-only; allow only expressly granted cost tiles.","        # Reports grants read access; roster writes require their separate explicit right.")
    s=once(s,"        if request.path=='/reports/' and is_owner(g.user):\n            html=response.get_data(as_text=True)",
             "        if request.path=='/reports/' and response.status_code==200 and 'reports' in user_permissions(g.user):\n            response.direct_passthrough=False\n            response.headers['Cache-Control']='no-store'\n            html=response.get_data(as_text=True)")
    # GET page is protected against shared browser/proxy cache too.
    s=once(s,"        if request.path.startswith('/accounting/bookkeeping/'):", "        if request.path.startswith(('/accounting/bookkeeping/','/reports/doctor-economics/')):")
    return s

def patch_form(s):
    s=once(s,"('payment','График оплат'),('clinical'","('payment','График оплат'),('doctor_report','Аналитика врачей'),('clinical'")
    s=once(s,"'payment' if key.startswith('payment_schedule_') else","'doctor_report' if key.startswith('doctor_economics_') else 'payment' if key.startswith('payment_schedule_') else")
    s=once(s,"('clinical','bank','payroll','prosthetics','payment')","('clinical','bank','payroll','prosthetics','payment','doctor_report')")
    s=once(s,"{% elif key == 'payment_schedule_full' %}Полные права{% else %}","{% elif key == 'payment_schedule_full' %}Полные права{% elif key == 'doctor_economics_full' %}Полные права (изменение состава врачей){% else %}")
    s=once(s,'    <h3 class="rights-heading">{{ heading }}</h3>','    <h3 class="rights-heading">{{ heading }}</h3>\n    {% if group == "doctor_report" %}<p class="muted" style="margin:3px 0 7px">Просмотр — у всех с правом «Отчёты». Полные права выдаёт владелец, вместе с правом «Отчёты».</p>{% endif %}')
    return s

def patch_template(s):
    s=once(s,'id="manageRoster" class="btn"','id="manageRoster" hidden class="btn"')
    s=once(s,'.roster-panel[hidden]{display:none}', '.roster-panel[hidden],#manageRoster[hidden]{display:none!important}')
    a=" $('includeHiddenLabel').hidden=!counts.hidden;$('includeHidden').checked=includeHidden;"
    s=once(s,a,a+"""
 $('manageRoster').hidden=!D.visibilityCsrf;
 if(!D.visibilityCsrf){$('rosterPanel').hidden=true;$('rosterList').innerHTML='';return;}
""".rstrip())
    s=once(s,"$('manageRoster').onclick=()=>{const p=", "$('manageRoster').onclick=()=>{if(!D.visibilityCsrf)return;const p=")
    return s

# Presentation only: read exactly the existing published billed day series.
# No prior-date money is substituted and no status endpoint or technical alert is changed.
JS=r"""
window.azBilledFreshness=function(date){
  const api=window.azManagementIdentDaily;
  if(!api||typeof date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(date))return '';
  const row=api.billed?.(date);
  if(row?.billedTotal!==null&&row?.billedTotal!==undefined)return '';
  const month=date.slice(0,7),latest=api.latestBilled?.(month);
  const pretty=d=>d.slice(8,10)+'.'+d.slice(5,7);
  if(latest?.date&&latest.date<date)return 'Данные по '+pretty(latest.date);
  if(latest?.date)return 'Нет среза на '+pretty(date);
  // Only a genuinely automatic month can be flagged when every billed day is missing.
  const prev=new Date(Date.UTC(+date.slice(0,4),+date.slice(5,7)-2,1)).toISOString().slice(0,7);
  if(api.latestBilled?.(prev)&&(api.cash?.(date)||api.visit?.(date)))return 'Нет данных на '+pretty(date);
  return '';
};
window.azMarkBilledFreshness=function(cell,date){
  if(!cell)return;
  const label=window.azBilledFreshness(date);
  let note=cell.querySelector('.az-billed-freshness');
  if(!label){note?.remove();return;}
  if(!note){note=document.createElement('span');note.className='az-billed-freshness';cell.appendChild(note);}
  note.textContent=label;
};
"""
def patch_index(s):
    a='<script id="az-ident-service-alert-script" src="/assets/ident-service-alert.js?v=20261207-owner-1"></script>'
    s=once(s,a,'<!-- Service freshness is rendered beside the affected billed metric. -->')
    s=once(s,'</head>','<style>.az-billed-freshness{display:block;color:#807053;font-size:10px;font-weight:500;line-height:1.2;margin-top:1px;white-space:normal}</style>\n<script>'+JS+'</script>\n</head>')
    a='// Read-only IDENT service amounts are selected by the existing service source projection.'
    s=once(s,a,a+'''
const billedInput=document.querySelector('[data-key="billedTotal"]');
if(billedInput?.readOnly&&window.azBilledFreshness(r.date))billedInput.value='—';
window.azMarkBilledFreshness(billedInput?.closest('.metric'),r.date);''')
    s=once(s,'period-view.js?v=20261219-cash-known-r5','period-view.js?v=20261221-report-ui-r1')
    return s

def patch_period(s):
    # A missing confirmed automatic billed slice must not show legacy cash as billed.
    # This masks presentation only; existing source records and all formulas stay intact.
    a="const values=months.map(m=>key==='billedTotal'?\n        window.azManagementIdentDaily?.billedMetric?.(m.billed?.date,key):"
    s=once(s,a,"const values=months.map(m=>key==='billedTotal'?\n        (window.azBilledFreshness(m.target)?null:window.azManagementIdentDaily?.billedMetric?.(m.billed?.date,key)):")
    a="if(values.every(v=>v===undefined))return addDateMetric(tbody,label,cls,months,getter,formatter,key,important);"
    b="""if(values.every(v=>v===undefined)){
        addDateMetric(tbody,label,cls,months,getter,formatter,key,important);
        if(key==='billedTotal')months.forEach((m,i)=>window.azMarkBilledFreshness(tbody.lastElementChild?.cells?.[i+1],m.target));
        return;
      }"""
    s=once(s,a,b)
    a="if(values[i]!==undefined&&row?.cells?.[i+1])row.cells[i+1].title=(key==='billedTotal'?'Выставлено счетов по '+m.billed.date:(m.cash.date?'Касса по '+m.cash.date:'Касса не подтверждена'))+' (с начала месяца)';"
    s=once(s,a,a.replace("'Выставлено счетов по '+m.billed.date","(m.billed?.date?'Выставлено счетов по '+m.billed.date:'Нет подтверждённого среза услуг')")+"\n        if(key==='billedTotal')window.azMarkBilledFreshness(row?.cells?.[i+1],m.target);")
    a="if(pd.billedPeriod&&key==='billedTotal')tr.cells[i+1].title='Выставлено счетов: срезы по '+pd.billedPeriod.dates.join(', ');"
    # Period views: mark the actual most recent requested record, not a future calendar end.
    s=once(s,a,a+"""
      if(key==='billedTotal'&&Array.isArray(pd.rows)){
        const missing=pd.rows.map(r=>r.date).filter(d=>window.azBilledFreshness(d)).sort().pop();
        if(missing)window.azMarkBilledFreshness(tr.cells[i+1],missing);
      }""")
    return s

PATCHES=(patch_app,patch_doctor,patch_form,patch_template,patch_index,patch_period)

def smoke(appsrc,doctorsrc,form,template):
    # Compile selected production ACL functions in an isolated Flask app and SQLite in-memory DB.
    # No production import, DB, filesystem state, or credentials.
    import sqlite3,types
    from flask import Flask,abort,g,request,redirect,url_for,Response
    from functools import wraps
    from jinja2 import Environment,DictLoader
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.execute('CREATE TABLE permissions(user_id INTEGER,section TEXT,PRIMARY KEY(user_id,section))')
    users={1:dict(id=1,email='owner@example.invalid',is_admin=True),
           2:dict(id=2,email='viewer@example.invalid',is_admin=False),
           3:dict(id=3,email='admin@example.invalid',is_admin=True),
           4:dict(id=4,email='full@example.invalid',is_admin=False),
           5:dict(id=5,email='none@example.invalid',is_admin=False),
           6:dict(id=6,email='fullnoreports@example.invalid',is_admin=False)}
    c.executemany('INSERT INTO permissions VALUES(?,?)',[(2,'reports'),(4,'reports'),(4,KEY),(6,KEY)])
    ns=dict(abort=abort,g=g,request=request,redirect=redirect,url_for=url_for,wraps=wraps,db=lambda:c,OWNER_EMAIL=users[1]['email'],control_center=types.SimpleNamespace(protected_user=lambda *args:False))
    names={'SECTIONS','SECTION_KEYS','SURVEY_PERMISSION_OPTIONS','SURVEY_PERMISSION_KEYS','NN_PERMISSION_OPTIONS','NN_PERMISSION_KEYS','CLINICAL_FILE_PERMISSION_KEYS','DOCTOR_COST_PERMISSION_KEYS','PAYMENT_SCHEDULE_PERMISSION_KEYS','DOCTOR_ECONOMICS_PERMISSION_KEYS','EXPLICIT_PERMISSION_KEYS'}
    funcs={'permission_required','explicit_permissions','is_owner','user_permissions','selected_permissions','set_permissions','bank_admin_sections','protected_admin_target'}
    nodes=[n for n in ast.parse(appsrc).body if (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets)) or (isinstance(n,ast.FunctionDef) and n.name in funcs)]
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'test-app.py','exec'),ns)
    need(KEY in ns['SECTION_KEYS'] and KEY in ns['EXPLICIT_PERMISSION_KEYS'],'ACL_KEY_NOT_EXPLICIT')
    need(KEY not in ns['user_permissions'](users[3]),'ADMIN_DEFAULT_FULL')
    with Flask('grant').test_request_context('/',method='POST',data={'perm_'+KEY:'1','perm_reports':'1'}):
        g.user=users[3]
        need(KEY not in ns['selected_permissions'](),'FORGED_GRANT')
        need(KEY not in dict(ns['bank_admin_sections']()),'ADMIN_SEES_PROTECTED_KEY')
        ns['set_permissions'](2,{'reports',KEY})
        need(KEY not in ns['explicit_permissions'](2),'FORGED_WRITE')
        ns['set_permissions'](4,{'reports'})
        need(KEY in ns['explicit_permissions'](4),'ADMIN_CAN_REVOKE')
        need(ns['protected_admin_target'](users[4]),'TARGET_NOT_PROTECTED')
        g.user=users[1]
        need(KEY in ns['selected_permissions']() and KEY in dict(ns['bank_admin_sections']()),'OWNER_CANNOT_GRANT')
        ns['set_permissions'](4,{'reports',KEY});need(KEY in ns['explicit_permissions'](4),'OWNER_GRANT')
    env=Environment(loader=DictLoader({'base.html':'{% block content %}{% endblock %}','form.html':form}))
    for owner in (True,False):
        with Flask('form').test_request_context('/'):
            g.user=users[1 if owner else 3]
            html=env.get_template('form.html').render(sections=ns['bank_admin_sections'](),can_manage_nn=owner,current_permissions={'reports'},user=None)
            need(('name="perm_'+KEY+'"' in html)==owner,'FORM_RIGHTS')
            if owner:need('Просмотр — у всех с правом «Отчёты»' in html,'FORM_INHERITED_VIEW')
    app=Flask('reports-test');app.testing=True
    @app.before_request
    def user():g.user=users.get(int(request.headers.get('X-User','0')))
    @app.get('/login')
    def login():return 'login'
    @app.get('/reports/')
    @ns['permission_required']('reports')
    def reports():return Response('<a class="btn active" href="/reports/services.html">Услуги</a>',content_type='text/html',direct_passthrough=True)
    calls=[]
    def csrf():return 'csrf-test'
    def require_csrf():
        if request.form.get('csrf')!='csrf-test':abort(400)
    def change(pid,status,revision):
        calls.append((pid,status,revision));return revision=='1',{'revision':2}
    # Register only these real routes and real tile hook, independent of cost workspaces.
    reg=next(n for n in ast.parse(doctorsrc).body if isinstance(n,ast.FunctionDef) and n.name=='register')
    wanted={'can_manage_roster','roster_write_required','doctor_economics_page','doctor_economics_data','doctor_economics_visibility','insert_tiles'}
    body=[n for n in reg.body if isinstance(n,ast.FunctionDef) and n.name in wanted]
    reg.body=body
    from flask import jsonify
    x=dict(ns,app=app,Response=Response,jsonify=jsonify,csrf_token=csrf,require_csrf=require_csrf,
           render_template=lambda *a,**kw:template,report_data=lambda:{'providers':{},'months':{},'sentinel':123},
           doctor_visibility=lambda p:{'revision':1,'items':{}},set_doctor_visibility=change)
    exec(compile(ast.Module(body=[reg],type_ignores=[]),'test-doctor.py','exec'),x);x['register'](app)
    cl=app.test_client()
    for uid in range(7):
        access=uid in (1,2,3,4);write=uid in (1,4);h={'X-User':str(uid)}
        for path in ('/reports/','/reports/doctor-economics/','/api/reports/doctor-economics'):
            res=cl.get(path,headers=h)
            need((res.status_code==200)==access,'READ_ACL '+str(uid)+' '+path+' '+str(res.status_code))
            if access and path=='/reports/':need(b'/reports/doctor-economics/' in res.data,'TILE_MISSING')
            if access and path.startswith('/api/'):need(bool(res.json['visibilityCsrf'])==write and res.json['sentinel']==123,'VIEW_CSRF_OR_DATA')
        n=len(calls)
        res=cl.post('/api/reports/doctor-economics/visibility',headers=h,data={'csrf':'csrf-test','id':'p','status':'hidden','revision':'1'})
        need((res.status_code==200)==write and len(calls)==n+int(write),'WRITE_ACL '+str(uid))
        if write:
            need(cl.post('/api/reports/doctor-economics/visibility',headers=h,data={}).status_code==400,'CSRF')
            need(cl.post('/api/reports/doctor-economics/visibility',headers=h,data={'csrf':'csrf-test','revision':'0'}).status_code==409,'STALE')
    with app.test_request_context('/'):
        g.user=users[1];ns['set_permissions'](4,{'reports'})
    need(cl.post('/api/reports/doctor-economics/visibility',headers={'X-User':'4'},data={'csrf':'csrf-test'}).status_code==403,'REVOKE_NOT_IMMEDIATE')
    print('DOCTOR_ANALYTICS_ACL=PASS; REPORTS_VIEW; SEPARATE_FULL; FORGED_GRANT_DENIED; ADMIN_NO_DEFAULT; CSRF; STALE; REVOKE; NO_REAL_DB',flush=True)

def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path,method='GET'):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request(method,path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(expected=None):
    for _ in range(30):
        try:
            den=tuple(status(p) for p in ('/reports/','/reports/doctor-economics/','/api/reports/doctor-economics','/reports/management/','/api/reports/data','/reports/provider-links/','/accounting/bookkeeping/payment-schedule/'))
            post=status('/api/reports/doctor-economics/visibility','POST')
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in (*den,post)) and (expected is None or expected==(*den,post)):
                return (*den,post)
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-report-ui-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    with open('/run/lock/az-baze-report-ui-access.lock','w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old={p:read(p) for p in EXPECTED}
        for p,b in old.items():need(sha(b)==EXPECTED[p],'EXACT_BASE_CHANGED '+p.name+' '+sha(b))
        new={p:f(b.decode()).encode() for (p,b),f in zip(old.items(),PATCHES)}
        for p,b in new.items():
            if p.suffix=='.py':compile(b,str(p),'exec')
        protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'ident_az_v2.py',R/'finrez.py',R/'cash_payments.py',R/'payment_schedule.py',R/'provider_resolution.py',R/'ident_ztl.py',R/'ident_service_compare.py',SITE/'management-ident-daily.js',SITE/'management-lab.js')}
        # Flask is in the existing application venv, not necessarily system Python.
        # Execute isolated tests unprivileged, with no loaded service secrets.
        user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
        need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
        with tempfile.TemporaryDirectory(prefix='az-report-ui-acl-') as td:
            stage=Path(td);stage.chmod(0o755)
            files=[]
            for p in list(new)[:4]:
                f=stage/p.name;f.write_bytes(new[p]);f.chmod(0o644);files.append(str(f))
            code='import ast,sys\nfrom pathlib import Path\nKEY='+repr(KEY)+'\n'+inspect.getsource(need)+inspect.getsource(smoke)+'\nsmoke(*(Path(p).read_text() for p in sys.argv[1:]))\n'
            sp.run([str(V),'-B','-c',code,*files],cwd=stage,env={'LANG':'C.UTF-8'},check=True,timeout=90,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
        need('az-ident-service-alert-script' not in new[SITE/'index.html'].decode(),'GLOBAL_BANNER_REMAINS')
        need(new[SITE/'period-view.js'].count(b'azMarkBilledFreshness')==3,'ROW_LABEL_CONTRACT')
        node=shutil.which('node') or shutil.which('nodejs')
        if node:
            with tempfile.TemporaryDirectory(prefix='az-report-ui-test-') as td:
                p=Path(td)/'period.js';p.write_bytes(new[SITE/'period-view.js']);sp.run([node,'--check',str(p)],check=True,timeout=30)
                for name in ('index.html','doctor_economics.html'):
                    html=next(b.decode() for p,b in new.items() if p.name==name)
                    for i,js in enumerate(re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>',html,re.S)):
                        if not js.strip():continue
                        p=Path(td)/f'{name}.{i}.js';p.write_text(js);sp.run([node,'--check',str(p)],check=True,timeout=30)
            print('JS_SYNTAX=PASS',flush=True)
        else:
            print('JS_CHECKED_HELPER_AND_ANCHORS; NODE_NOT_INSTALLED_ON_HOST; NO_PACKAGE_INSTALL',flush=True)
        den=health()
        print('AZ_REPORT_UI_ACCESS_PREFLIGHT=PASS; NO_PRODUCTION_WRITES',flush=True)
        need(all(read(p)==b for p,b in {**old,**protected}.items()),'PRE_DRIFT')
        backup=Path(tempfile.mkdtemp(prefix='report-ui-access-r1-',dir='/var/backups/az-baze'))
        metas={p:meta(p) for p in old}
        for p,b in old.items():
            dst=backup/(p.parent.name+'-'+p.name);dst.write_bytes(b);need(dst.read_bytes()==b,'BACKUP_VERIFY')
        print('BACKUP='+str(backup),flush=True);attempted=[]
        def interrupt(*args):raise RuntimeError('INTERRUPTED')
        signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
        try:
            svc('stop')
            need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
            for p,b in new.items():attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK '+p.name)
            need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
            svc('start');health(den)
            print('AZ_REPORT_UI_ACCESS_R1=PASS; REPORTS_VIEW; FULL_ROSTER_EXPLICIT; NO_GRANTS; MANAGEMENT_BANNER_REMOVED; BILLED_FRESHNESS_INLINE; SERVICE_ACTIVE; ANONYMOUS_DENIED; FINANCIAL_SOURCE_FORMULAS_SQL_UNCHANGED',flush=True)
        except BaseException:
            try:
                svc('stop')
                for p in reversed(attempted):put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
            finally:svc('start');health(den)
            print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
