"""AZ BAZE: separate payroll/prosthetics fact and plan entry, matched provisional physician margin."""
import hashlib,os,stat,tempfile,fcntl,shutil,subprocess as sp,http.client,time,signal,base64,zlib,ast
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; T=R/'templates/doctor_economics.html'; F=R/'templates/fot_workspace.html'; N=R/'templates/doctor_prosthetics.html'; A=R/'app.py'; Q=R/'templates/user_form.html'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='9c70138ff61239ba1e7ab1856f53975a09f0fa3cb26064f702028f9e2b55071d'
OLD_TEMPLATE='e8afeee1a23468168a7d925c7697a0d45ba3f5c46aaf441f1b76b2b9ae1aa4a7'
OLD_PAYROLL='8539bb4a3bc7e1eda142935f4d28c9a1064e706fcda38881d680331689449736'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()

def patch(source):
    def once(a,b):
        nonlocal source
        if source.count(a)!=1: raise RuntimeError('EXACT_ANCHOR_CHANGED '+a[:100])
        source=source.replace(a,b,1)
    once("            inc,margin=profit(amount(paid.get('paid')),fot,prot)", """            inc,margin=profit(amount(paid.get('paid')),fot,prot)
            base_inc,base_margin=profit(amount(paid.get('paid')),fot,Decimal(0)) if prot is None else (None,None)""")
    once("'income':inc,'margin':margin,'paidSource':paid.get('source')", "'income':inc,'margin':margin,'incomeWithoutProsthetics':base_inc,'marginWithoutProsthetics':base_margin,'paidSource':paid.get('source')")
    once("def form_signature(month,source,manual):\n    rows,closed,_=payroll_month(month,source,manual)", """def entry_mode(month,mode=None,for_write=False):
    bounds(month)
    if mode not in (None,'','actual','plan'): raise ValueError('Неизвестный режим')
    if month>current_month():
        if for_write and mode!='plan': raise ValueError('Будущий месяц — только план')
        return 'plan'
    return mode or 'actual'


def payroll_entry_view(month,source,manual,mode):
    if mode=='actual': return payroll_month(month,source,manual)
    if mode!='plan': raise ValueError('Неизвестный режим')
    # Reuse assignment validation and layout; never read actual salaries into a plan.
    saved=manual.get('payroll_plans',{}).get(month)
    staff=roster(source,manual)
    if saved is not None:
        if not set(saved['values'])<=set(staff): raise ValueError('Изменился состав назначений ФОТ')
        return [{**staff[k],'id':k,'amount':v,'included':True} for k,v in saved['values'].items()],False,'План'
    return [{**r,'id':k,'amount':None,'included':True} for k,r in staff.items()],False,'План'


def cost_providers():
    return read_json(STATE/'snapshot.json',{'providers':{}})['providers']


def prosthetics_bucket(mode):
    if mode=='plan': return 'prosthetics_plans'
    if mode=='actual': return 'prosthetics'
    raise ValueError('Неизвестный режим')


def form_signature(month,source,manual,mode='actual'):
    rows,closed,_=payroll_entry_view(month,source,manual,mode)""")
    once("        before=json.loads(json.dumps({k:data[k] for k in ('staff','months','prosthetics')}))", """        for key in ('payroll_plans','prosthetics_plans'):
            data.setdefault(key,{})
        before=json.loads(json.dumps({k:data[k] for k in ('staff','months','prosthetics','payroll_plans','prosthetics_plans')}))""")
    once("        try: month=validate_month(request.args.get('month') or current_month())", """        try:
            month=request.args.get('month') or current_month()
            mode=entry_mode(month,request.args.get('mode'))""")
    once("        rows,closed,origin=payroll_month(month,source,manual)","        rows,closed,origin=payroll_entry_view(month,source,manual,mode)")
    once("""        snapshot=read_json(STATE/'snapshot.json',{'providers':{}})
        doctors=sorted(snapshot['providers'].values(),key=lambda p:p['name'])
        saved=manual['months'].get(month,{})""", """        saved=manual.get('payroll_plans' if mode=='plan' else 'months',{}).get(month,{})""")
    once("details=saved.get('details',{}),components=COMPONENTS,inputs=INPUTS,form_signature=form_signature(month,source,manual),","details=saved.get('details',{}),components=COMPONENTS,inputs=INPUTS,form_signature=form_signature(month,source,manual,mode),")
    once("revision=manual['revision'],staff_signature=roster_signature(all_staff),csrf=csrf_token(),doctors=doctors,prosthetics=manual['prosthetics'].get(month,{}),","revision=manual['revision'],staff_signature=roster_signature(all_staff),csrf=csrf_token(),mode=mode,current=current_month(),planned=manual.get('payroll_plans',{}).get(month,{}).get('values',{}),has_plan=month in manual.get('payroll_plans',{}),")
    once("total=money(sum_known(amount(r['amount']) for r in rows if r['included'])) if closed else None,","total=money(sum_known(amount(r['amount']) for r in rows if r['included'])) if closed or mode=='plan' else None,")
    once("            month=validate_month(request.form.get('month'));source=payroll_sources()\n            close=request.form.get('action')=='close'","""            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True);source=payroll_sources()
            action=request.form.get('action')
            if action not in ('draft','close'): raise ValueError('Неизвестное действие')
            close=action=='close'
            if close and mode=='plan': raise ValueError('План не является фактическим начислением')""")
    once("form_signature(month,source,data):", "form_signature(month,source,data,mode):")
    once("current_rows,was_closed,_=payroll_month(month,source,data)","current_rows,was_closed,_=payroll_entry_view(month,source,data,mode)")
    once("                data['months'][month]={'values':values,'details':details,'closed':close,'at':now_iso()}\n            mutate_manual(request.form.get('revision'),g.user['id'],'fot_'+month,apply)", """                data['payroll_plans' if mode=='plan' else 'months'][month]={'values':values,'details':details,'closed':close,'at':now_iso()}
            mutate_manual(request.form.get('revision'),g.user['id'],'fot_'+mode+'_'+month,apply)""")
    once("""        return redirect(url_for('fot_page',month=month))

    @app.post('/accounting/bookkeeping/fot/staff')""", """        return redirect(url_for('fot_page',month=month,mode=mode))

    @app.post('/accounting/bookkeeping/fot/staff')""")
    once("            month=validate_month(request.form.get('month'));source=payroll_sources()\n            record=", "            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True);source=payroll_sources()\n            record=")
    once("""        return redirect(url_for('fot_page',month=month))

    @app.post('/accounting/bookkeeping/fot/import')""", """        return redirect(url_for('fot_page',month=month,mode=mode))

    @app.post('/accounting/bookkeeping/fot/import')""")
    once("    @app.post('/accounting/bookkeeping/fot/prosthetics')", """    @app.get('/accounting/bookkeeping/prosthetics/')
    @permission_required('accounting')
    @owner_only
    def prosthetics_page():
        try:
            month=request.args.get('month') or current_month()
            mode=entry_mode(month,request.args.get('mode'))
        except ValueError as exc: return validation_error(exc)
        manual=load_manual();providers=cost_providers()
        doctors=sorted(providers.values(),key=lambda p:p['name'])
        return render_template('doctor_prosthetics.html',month=month,mode=mode,csrf=csrf_token(),
            revision=manual['revision'],provider_signature=roster_signature(providers),doctors=doctors,
            prosthetics=manual.get(prosthetics_bucket(mode),{}).get(month,{}),
            planned=manual.get('prosthetics_plans',{}).get(month,{}))

    @app.post('/accounting/bookkeeping/fot/prosthetics')""")
    once("""            month=validate_month(request.form.get('month'))
            providers=read_json(STATE/'snapshot.json',{'providers':{}})['providers']
            def apply(data):
                vals={}
                for pid in providers:
                    raw=request.form.get('prost_'+pid)
                    if raw not in (None,''):
                        val=amount(raw)
                        if val<0: raise ValueError('Расходы не могут быть отрицательными')
                        vals[pid]=money(val)
                data['prosthetics'][month]=vals
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_'+month,apply)""", """            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True)
            def apply(data):
                providers=cost_providers()
                if request.form.get('provider_signature')!=roster_signature(providers): raise ValueError('Состав врачей изменился. Обновите страницу.')
                vals=dict(data[prosthetics_bucket(mode)].get(month,{}))
                for pid in providers:
                    raw=request.form.get('prost_'+pid)
                    if raw is None: raise ValueError('Неполная форма')
                    if raw=='': vals.pop(pid,None);continue
                    val=amount(raw)
                    if val is None or val<0: raise ValueError('Расходы не могут быть отрицательными')
                    vals[pid]=money(val)
                data[prosthetics_bucket(mode)][month]=vals
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_'+mode+'_'+month,apply)""")
    once("""        return redirect(url_for('fot_page',month=month))

    @app.post('/accounting/bookkeeping/fot/prosthetics-import')""","""        return redirect(url_for('prosthetics_page',month=month,mode=mode))

    @app.post('/accounting/bookkeeping/fot/prosthetics-import')""")
    once("            month=validate_month(request.form.get('month'));f=request.files.get('file')","            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True);f=request.files.get('file')")
    once("                m=validate_month(m);candidates=names[norm_name(r['ФИО'])];v=amount(r['Протетика'])","                entry_mode(m,mode,True);candidates=names[norm_name(r['ФИО'])];v=amount(r['Протетика'])")
    once("""                for (m,pid),v in values.items(): data['prosthetics'].setdefault(m,{})[pid]=v
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_import',apply)""","""                if cost_providers()!=providers: raise ValueError('Состав врачей изменился. Обновите страницу.')
                for (m,pid),v in values.items(): data[prosthetics_bucket(mode)].setdefault(m,{})[pid]=v
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_import_'+mode,apply)""")
    once("""        return redirect(url_for('fot_page',month=month))

    @app.after_request""","""        return redirect(url_for('prosthetics_page',month=month,mode=mode))

    @app.after_request""")
    once("""            if '/accounting/bookkeeping/fot/' not in html:
                html=html.replace('<p class="accounting-empty">Данные пока не добавлены.</p>','<a class="btn" href="/accounting/bookkeeping/fot/">ФОТ</a>',1)
                response.set_data(html)""","""            if response.status_code==200 and '/accounting/bookkeeping/prosthetics/' not in html:
                tiles='<div class="az-doctor-cost-tiles" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;margin:12px 0"><a class="card btn" style="display:block;text-align:left;padding:18px" href="/accounting/bookkeeping/fot/"><strong>Зарплата (ФОТ)</strong><div>Начисления · факт и план</div></a><a class="card btn" style="display:block;text-align:left;padding:18px" href="/accounting/bookkeeping/prosthetics/"><strong>Протетика</strong><div>Расходы по врачам · факт и план</div></a></div>'
                empty='<div class="card"><p class="accounting-empty">Данные пока не добавлены.</p></div>'
                if html.count(empty)==1:
                    html=html.replace(empty,tiles,1)
                else:
                    anchor=re.search(r'<h2 class="accounting-title">[^<]*</h2>',html)
                    if anchor: html=html[:anchor.end()]+tiles+html[anchor.end():]
                response.set_data(html)""")
    ast.parse(source)
    return source
# Targeted changes to the previously installed bank access mechanism. No grants.
def acl_once(s,a,b):
    if s.count(a)!=1: raise RuntimeError('EXACT_ACL_ANCHOR_CHANGED '+a[:110])
    return s.replace(a,b,1)

def patch_app(s):
    if 'DOCTOR_COST_PERMISSION_KEYS' in s:raise RuntimeError('DOCTOR_COST_KEYS_ALREADY_PRESENT')
    bank='{"bank_bookkeeping_view", "bank_bookkeeping_full"}'
    keys='( '+bank+' | DOCTOR_COST_PERMISSION_KEYS )'
    def once(a,b):
        nonlocal s
        s=acl_once(s,a,b)
    once('    ("bank_bookkeeping_full", "Бухгалтерия — полные права"),','''    ("bank_bookkeeping_full", "Бухгалтерия — полные права"),
    ("doctor_payroll_view", "Зарплата — просмотр"),
    ("doctor_payroll_full", "Зарплата — полные права"),
    ("doctor_prosthetics_view", "Протетика — просмотр"),
    ("doctor_prosthetics_full", "Протетика — полные права"),''')
    once('EXPLICIT_PERMISSION_KEYS = ','''DOCTOR_COST_PERMISSION_KEYS = {"doctor_payroll_view", "doctor_payroll_full", "doctor_prosthetics_view", "doctor_prosthetics_full"}
EXPLICIT_PERMISSION_KEYS = ''')
    # Extend explicit-only permission definition, preserving all other sensitive rights.
    import ast
    n=next(n for n in ast.parse(s).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPLICIT_PERMISSION_KEYS' for t in n.targets))
    expr=ast.get_source_segment(s,n)
    once(expr,expr+' | DOCTOR_COST_PERMISSION_KEYS')
    once('def bank_admin_sections():','''def can_edit_doctor_cost(user,kind):
    if kind not in ("payroll","prosthetics"): return False
    return bool(user and (is_owner(user) or ("doctor_"+kind+"_full") in user_permissions(user)))


def can_view_doctor_cost(user,kind):
    if kind not in ("payroll","prosthetics"): return False
    return bool(user and (can_edit_doctor_cost(user,kind) or ("doctor_"+kind+"_view") in user_permissions(user)))


def can_open_bookkeeping(user):
    return can_view_bank(user) or can_view_doctor_cost(user,"payroll") or can_view_doctor_cost(user,"prosthetics")


def bank_admin_sections():''')
    once('item[0] not in '+bank+' or is_owner(g.user)','item[0] not in '+keys+' or is_owner(g.user)')
    once('if user and '+bank+' & explicit_permissions(user["id"]):','if user and '+keys+' & explicit_permissions(user["id"]):')
    once('(set(permissions) - '+bank+') | (explicit_permissions(user_id) & '+bank+')','(set(permissions) - '+keys+') | (explicit_permissions(user_id) & '+keys+')')
    once('allowed.difference_update('+bank+')','allowed.difference_update('+keys+')')
    once('elif can_view_bank(g.user):','elif can_open_bookkeeping(g.user):')
    once('section == "bookkeeping" and can_view_bank(g.user)):', 'section == "bookkeeping" and can_open_bookkeeping(g.user)):')
    once('("accounting" in perms or can_view_bank(g.user))','("accounting" in perms or can_open_bookkeeping(g.user))')
    # Bank content itself must retain its independent gate.
    if s.count('if section == "bookkeeping" and can_view_bank(g.user):')!=1: raise RuntimeError('BANK_GATE_CHANGED')
    compile(s,'app.py','exec')
    return s

def patch_form(s):
    def once(a,b):
        nonlocal s
        s=acl_once(s,a,b)
    once("('bank','Бухгалтерия'),('clinical','Клинические презентации')","('bank','Бухгалтерия'),('payroll','Зарплата (ФОТ)'),('prosthetics','Протетика'),('clinical','Клинические презентации')")
    once("'bank' if key.startswith('bank_bookkeeping_') else","'payroll' if key.startswith('doctor_payroll_') else 'prosthetics' if key.startswith('doctor_prosthetics_') else 'bank' if key.startswith('bank_bookkeeping_') else")
    once("(group not in ('clinical','bank') or can_manage_nn)","(group not in ('clinical','bank','payroll','prosthetics') or can_manage_nn)")
    once("{% elif key == 'bank_bookkeeping_full' %}Полные права (загрузка выписок, изменение статей){% else %}","{% elif key == 'bank_bookkeeping_full' %}Полные права (загрузка выписок, изменение статей){% elif key in ('doctor_payroll_view','doctor_prosthetics_view') %}Просмотр{% elif key in ('doctor_payroll_full','doctor_prosthetics_full') %}Полные права (ввод и изменение данных){% else %}")
    return s

def patch_doctor_acl(s):
    def once(a,b):
        nonlocal s
        s=acl_once(s,a,b)
    once('from app import permission_required,is_owner,csrf_token,require_csrf','from app import permission_required,is_owner,csrf_token,require_csrf,login_required,can_view_doctor_cost,can_edit_doctor_cost')
    once('    @app.get(\'/reports/doctor-economics/\')','''    def cost_required(kind,write=False):
        def decorator(fn):
            @wraps(fn)
            def wrapped(*a,**kw):
                allowed=can_edit_doctor_cost if write else can_view_doctor_cost
                if not allowed(g.user,kind): abort(403)
                return fn(*a,**kw)
            return wrapped
        return decorator

    @app.get('/reports/doctor-economics/')''')
    routes={'fot_page':('payroll',False),'fot_save':('payroll',True),'fot_staff':('payroll',True),'fot_import':('payroll',True),'prosthetics_page':('prosthetics',False),'fot_prosthetics':('prosthetics',True),'fot_prosthetics_import':('prosthetics',True)}
    for fn,(kind,write) in routes.items():
        once("    @permission_required('accounting')\n    @owner_only\n    def "+fn+"():","    @login_required\n    @cost_required("+repr(kind)+(",write=True" if write else "")+")\n    def "+fn+"():")
    once("return render_template('fot_workspace.html',month=month,","return render_template('fot_workspace.html',can_edit=can_edit_doctor_cost(g.user,'payroll'),can_other=can_view_doctor_cost(g.user,'prosthetics'),month=month,")
    once("return render_template('doctor_prosthetics.html',month=month,","return render_template('doctor_prosthetics.html',can_edit=can_edit_doctor_cost(g.user,'prosthetics'),can_other=can_view_doctor_cost(g.user,'payroll'),month=month,")
    once("        # No grant of rights. Existing menu + owner-only route protection.\n        if response.mimetype!='text/html' or not getattr(g,'user',None) or not is_owner(g.user): return response\n        if request.path=='/reports/':","""        # Keep report owner-only; allow only expressly granted cost tiles.
        if not getattr(g,'user',None): return response
        if request.path.startswith('/accounting/bookkeeping/fot/') or request.path.startswith('/accounting/bookkeeping/prosthetics/'):
            response.headers['Cache-Control']='no-store'
        if response.mimetype!='text/html': return response
        if request.path=='/reports/' and is_owner(g.user):""")
    # Replace only the tile rendering branch and keep the bank data untouched.
    start=s.index("        elif request.path=='/accounting/bookkeeping/':",s.index('    def insert_tiles(response):'))
    end=s.index('        return response',start)
    s=s[:start]+'''        elif request.path=='/accounting/bookkeeping/':
            if response.status_code!=200: return response
            payroll=can_view_doctor_cost(g.user,'payroll')
            prosthetics=can_view_doctor_cost(g.user,'prosthetics')
            if not (payroll or prosthetics): return response
            response.headers['Cache-Control']='no-store'
            html=response.get_data(as_text=True)
            if 'az-doctor-cost-tiles' not in html:
                cards=[]
                if payroll:cards.append('<a class="card btn" style="display:block;text-align:left;padding:18px" href="/accounting/bookkeeping/fot/"><strong>Зарплата (ФОТ)</strong><div>Начисления · факт и план</div></a>')
                if prosthetics:cards.append('<a class="card btn" style="display:block;text-align:left;padding:18px" href="/accounting/bookkeeping/prosthetics/"><strong>Протетика</strong><div>Расходы по врачам · факт и план</div></a>')
                tiles='<div class="az-doctor-cost-tiles" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:12px;margin:12px 0">'+''.join(cards)+'</div>'
                empty='<div class="card"><p class="accounting-empty">Данные пока не добавлены.</p></div>'
                if html.count(empty)==1:
                    html=html.replace(empty,tiles,1)
                else:
                    anchor=re.search(r'<h2 class="accounting-title">[^<]*</h2>',html)
                    if anchor: html=html[:anchor.end()]+tiles+html[anchor.end():]
                response.set_data(html)
'''+s[end:]
    compile(s,'doctor_economics.py','exec')
    return s

def candidate(b):
    need(sha(b)==OLD,'EXACT_DOCTOR_BASE_CHANGED '+sha(b))
    old=b.decode('utf-8');new=patch_doctor_acl(patch(old))
    def funcs(source):return {n.name:ast.dump(n) for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
    a,z=funcs(old),funcs(new)
    need(set(z)-set(a)=={'entry_mode','payroll_entry_view','cost_providers','prosthetics_bucket'} and set(a)<=set(z),'FUNCTION_SET')
    need({k for k in a if a[k]!=z[k]}=={'report_data','form_signature','mutate_manual','register'},'FINANCIAL_SCOPE_CHANGED')
    compile(new,str(P),'exec')
    return new.encode()
REPORT_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(REPORT_HTML)=='38a9c0e258def000035c97bc52e4faebeea0cada5768a6d83a94882608634809'
PAYROLL_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(PAYROLL_HTML)=='57082b2179656aea13a421a20c5fa09655099f3a7b7e233587a85fee0146ece9'
PROSTHETICS_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(PROSTHETICS_HTML)=='4328ade966b31ba92e9d001d9a00781c66f9339a1f6e558d06f1ba9cfe2ba66d'
SMOKE=zlib.decompress(base64.b64decode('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'))
assert sha(SMOKE)=='8bed53933a1c7ebf9723209ef5f184615643d38c945f644e177bcd9b4ef53f09'
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def status(path,method="GET"):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request(method,path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(denied=None):
    for _ in range(25):
        try:
            h=status('/health');a=(status('/reports/doctor-economics/'),status('/api/reports/doctor-economics'),status('/accounting/bookkeeping/fot/'))
            if h==200 and all(x in (301,302,303,307,308,401,403) for x in a) and (denied is None or a==denied):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def put(p,b,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azdoctor-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(t,k,v)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)


def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(R.resolve()==R and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-doctor-costs-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (P,T,F,A,Q)}
    need(sha(old[T])==OLD_TEMPLATE,'EXACT_REPORT_TEMPLATE_CHANGED '+sha(old[T]))
    need(sha(old[F])==OLD_PAYROLL,'EXACT_PAYROLL_TEMPLATE_CHANGED '+sha(old[F]))
    need(not N.exists() and not N.is_symlink() and N.parent.resolve()==N.parent,'PROSTHETICS_TEMPLATE_EXISTS')
    new={P:candidate(old[P]),T:REPORT_HTML,F:PAYROLL_HTML,N:PROSTHETICS_HTML,A:patch_app(old[A].decode('utf-8')).encode('utf-8'),Q:patch_form(old[Q].decode('utf-8')).encode('utf-8')}
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'bank_bookkeeping.py',R/'templates/accounting.html')}
    need(b'<h2 class="accounting-title">' in protected[R/'templates/accounting.html'],'BOOKKEEPING_TILE_ANCHOR_CHANGED')
    den=health()
    with tempfile.TemporaryDirectory(prefix='az-doctor-costs-test-') as td:
        d=Path(td)
        for p,b in new.items():(d/p.name).write_bytes(b)
        (d/'smoke.py').write_bytes(SMOKE)
        sp.run([str(V),'-B',str(d/'smoke.py'),str(d)],cwd=d,check=True,timeout=90)
        if shutil.which('node'):sp.run(['node','--check','-'],input=new[T].split(b'<script>',1)[1].split(b'</script>',1)[0],check=True,timeout=30)
    print('DOCTOR_COSTS_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='doctor-costs-r2-',dir=root))
    for p,b in old.items():
        f=backup/p.name;f.write_bytes(b);f.chmod(0o600);need(f.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metas={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in old}
    metas[N]=metas[F]
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop')
        need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        need(not N.exists() and not N.is_symlink(),'NEW_TEMPLATE_DRIFT')
        for p,b in new.items():
            attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        svc('start');health(den)
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        for path,method in [('/api/reports/doctor-economics/visibility','POST'),('/accounting/bookkeeping/prosthetics/','GET'),('/accounting/bookkeeping/fot/save','POST'),('/accounting/bookkeeping/fot/staff','POST'),('/accounting/bookkeeping/fot/import','POST'),('/accounting/bookkeeping/fot/prosthetics','POST'),('/accounting/bookkeeping/fot/prosthetics-import','POST')]:
            need(status(path,method) in (301,302,303,307,308,401,403),'ANONYMOUS_ACCESS '+path)
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_DOCTOR_COSTS_R2=PASS; RUNTIME_FILES=6; FACT_PLAN_SEPARATE; TWO_BOOKKEEPING_TILES; PROVISIONAL_MARGIN; COST_VIEW_FULL_KEYS; NO_GRANTS; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_SQL_EXISTING_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for p in reversed(attempted):
            if p==N:
                if p.exists():
                    need(read(p)==new[p],'ROLLBACK_NEW_TEMPLATE_DRIFT');p.unlink()
                need(not p.exists() and not p.is_symlink(),'ROLLBACK_NEW_TEMPLATE')
            else:
                put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
