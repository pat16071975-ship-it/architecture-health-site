"""AZ BAZE: bookkeeping menu and manually maintained compact cost workspaces."""
import hashlib,os,stat,tempfile,fcntl,subprocess as sp,http.client,time,signal,base64,zlib,ast
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; A=R/'app.py'; T=R/'templates'; F=T/'fot_workspace.html'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD_P='ea869b8c0184e7962a477395d49f7caaaeb82fa2b22c985eac1dfa2bfbbb0e2d'
OLD_A='1a49423538b5ff86c175690611c1a7f52e712cef6d2adf96b452ac55c87c58e3'
def need(ok,why):
    if not ok: raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
import ast

def once(s,a,b):
    if s.count(a)!=1:raise RuntimeError('EXACT_ANCHOR_CHANGED '+a[:120])
    return s.replace(a,b,1)

def patch_app(s):
    # Existing access controls stay intact. The section route becomes a menu, with a separate statement view.
    a='''        bank_context = {}
        if section == "bookkeeping" and can_view_bank(g.user):
            try:
                bank_context = app.extensions["az_bank_bookkeeping_context"]()
            except ValueError as exc:
                abort(400, description=str(exc))
        return render_template("accounting.html", title=title + " — УЧЕТ — AZ-BAZE",
                               sections=ACCOUNTING_SECTIONS, section_title=title, **bank_context)'''
    b='''        if section == "bookkeeping":
            # Compatibility for the existing bank import redirect and operation back links.
            if can_view_bank(g.user) and ("year" in request.args or "imported" in request.args):
                return redirect(url_for("bookkeeping_statement", **{k:request.args[k] for k in ("year","imported") if k in request.args}))
            items=[]
            if can_view_bank(g.user): items.append(("/accounting/bookkeeping/bank/","Выписка"))
            if can_view_doctor_cost(g.user,"payroll"): items.append(("/accounting/bookkeeping/fot/","ЗП"))
            if can_view_doctor_cost(g.user,"prosthetics"): items.append(("/accounting/bookkeeping/prosthetics/","Протетика"))
            if is_owner(g.user): items.append(("/accounting/bookkeeping/payment-schedule/","График оплат"))
            return render_template("bookkeeping_menu.html",items=items)
        return render_template("accounting.html", title=title + " — УЧЕТ — AZ-BAZE",
                               sections=ACCOUNTING_SECTIONS, section_title=title)

    @app.get("/accounting/bookkeeping/bank/")
    @login_required
    def bookkeeping_statement():
        if not can_view_bank(g.user): abort(403)
        try:
            context=app.extensions["az_bank_bookkeeping_context"]()
        except ValueError as exc:
            abort(400,description=str(exc))
        return render_template("bookkeeping_statement.html", title="Выписка — Бухгалтерия",**context)

    @app.get("/accounting/bookkeeping/payment-schedule/")
    @login_required
    def bookkeeping_payment_schedule():
        if not is_owner(g.user): abort(403)
        return render_template("bookkeeping_schedule.html",title="График оплат — Бухгалтерия")'''
    s=once(s,a,b)
    compile(s,'app.py','exec');return s

HELPERS='''def workspace_staff(manual,kind,active_only=True):
    # No implicit enrolment from payroll, snapshot, or historical data.
    rows=manual.get('workspace_rosters',{}).get(kind,{})
    return {k:v for k,v in rows.items() if not active_only or v.get('active') is True}


def workspace_choices(manual,kind,source=None,providers=None):
    rows=workspace_staff(manual,kind,False)
    if kind=='payroll':
        catalog=roster(source,manual)
    elif kind=='prosthetics':
        catalog={k:{'name':p['name'],'role':'','department':'','group':''} for k,p in providers.items()}
    else: raise ValueError('Неизвестный список')
    result={k:{**v,'id':k} for k,v in catalog.items() if not rows.get(k,{}).get('active')}
    for k,v in rows.items():
        if not v.get('active'): result[k]={**v,'id':k}
    return sorted(result.values(),key=lambda v:(v['name'].casefold(),v.get('role',''),v['id']))


def workspace_signature(staff,reference):
    return roster_signature({'workspace':staff,'source':reference})


def workspace_record(data,kind,form,source=None,providers=None):
    rows=data['workspace_rosters'].setdefault(kind,{})
    action=form.get('staff_action')
    key=form.get('staff_id','')
    def names():
        return {k:safe_text(form.get(k)) for k in ('name','role','department','group')} if kind=='payroll' else {'name':safe_text(form.get('name'))}
    groups=('Врачи','Вспомогательный персонал','АУП','Администраторы','Лаборатория','Штатный маркетинг')
    if action=='delete':
        if not rows.get(key,{}).get('active'): raise ValueError('Сотрудник не найден')
        rows[key]['active']=False
        return
    if action=='edit':
        if not rows.get(key,{}).get('active'): raise ValueError('Сотрудник не найден')
        record=names()
        if kind=='payroll' and record['group'] not in groups:raise ValueError('Неизвестная группа персонала')
        # A local, unused assignment may be corrected. Linked or used identities stay stable.
        if kind=='payroll' and key in data['staff']:
            imported={str(r.get('assignment_id')) for r in source.get('assignments',[]) or source.get('employees',[])}
            used=any(key in m.get('values',{}) for bucket in ('months','payroll_plans') for m in data.get(bucket,{}).values())
            if key not in imported and not used:
                all_staff=roster(source,data)
                if any(k!=key and all(norm_name(r.get(f))==norm_name(record[f]) for f in record) for k,r in all_staff.items()):
                    raise ValueError('Такое назначение уже существует')
                import payroll_registry as pr
                identities={r['employee_id'] for k,r in all_staff.items() if k!=key and norm_name(r['name'])==norm_name(record['name'])}
                if len(identities)>1:raise ValueError('Неоднозначный сотрудник')
                base={**data['staff'][key],**record,'employee_id':next(iter(identities),pr._employee_id(record['name'])),'function':pr._function_for(record['role'],record['group'])}
                assignment=(base['employee_id'],base['group'],pr._norm_role(base['role']),pr._canonical_assignment_scope(base))
                new_key=hashlib.sha256(repr(assignment).encode()).hexdigest()[:20]
                if new_key!=key:
                    if new_key in all_staff or new_key in rows:raise ValueError('Такое назначение уже существует')
                    del data['staff'][key]
                    rows[new_key]=rows.pop(key)
                    key=new_key
                data['staff'][key]=base
        rows[key].update(record)
        return
    if action!='add':raise ValueError('Неизвестное действие')
    chosen=form.get('existing_id','')
    if chosen:
        choices={p['id']:p for p in workspace_choices(data,kind,source,providers)}
        if chosen not in choices:raise ValueError('Выберите доступного сотрудника')
        record=choices[chosen]
        key=chosen
        if key in rows:
            rows[key]['active']=True
            return
        rows[key]={k:record.get(k,'') for k in ('name','role','department','group')}
        rows[key]['active']=True
        return
    record=names()
    if kind=='payroll':
        if record['group'] not in groups:raise ValueError('Неизвестная группа персонала')
        all_staff=roster(source,data)
        if any(all(norm_name(r.get(k))==norm_name(record[k]) for k in record) for r in all_staff.values()):
            raise ValueError('Назначение уже существует. Выберите его из списка.')
        identities={r['employee_id'] for r in all_staff.values() if norm_name(r['name'])==norm_name(record['name'])}
        if len(identities)>1:raise ValueError('Неоднозначный сотрудник')
        import payroll_registry as pr
        base={**record,'employee_id':next(iter(identities),pr._employee_id(record['name'])),'function':pr._function_for(record['role'],record['group'])}
        assignment=(base['employee_id'],base['group'],pr._norm_role(base['role']),pr._canonical_assignment_scope(base))
        key=hashlib.sha256(repr(assignment).encode()).hexdigest()[:20]
        if key in all_staff:raise ValueError('Назначение уже существует. Выберите его из списка.')
        data['staff'][key]=base
    else:
        if any(norm_name(p['name'])==norm_name(record['name']) for p in providers.values()) or any(norm_name(r['name'])==norm_name(record['name']) for r in rows.values()):
            raise ValueError('Сотрудник уже существует. Выберите его из списка.')
        import uuid
        key='local-'+uuid.uuid4().hex
    rows[key]={**record,'active':True}


def workspace_payroll_rows(month,source,manual,mode):
    staff=workspace_staff(manual,'payroll')
    rows,closed,origin=payroll_entry_view(month,source,manual,mode)
    by_id={r['id']:r for r in rows}
    return sorted([{**r,'id':k,'amount':by_id.get(k,{}).get('amount')} for k,r in staff.items()],key=lambda r:(r.get('group',''),r['name'],r.get('role',''))),closed,origin


def save_workspace_payroll(data,source,month,mode,form):
    staff=workspace_staff(data,'payroll')
    if not staff:raise ValueError('Сначала добавьте сотрудника')
    reference=roster(source,data)
    if not set(staff)<=set(reference):raise ValueError('Назначение отсутствует в источнике. Проверьте состав сотрудников.')
    if form.get('staff_signature')!=workspace_signature(staff,reference):raise ValueError('Состав сотрудников изменился. Обновите страницу.')
    if form.get('form_signature')!=form_signature(month,source,data,mode):raise ValueError('Начисления изменились. Обновите страницу.')
    old_rows,was_closed,_=payroll_entry_view(month,source,data,mode)
    action=form.get('action')
    if action not in ('draft','close'):raise ValueError('Неизвестное действие')
    if action=='close' and (mode=='plan' or month>=current_month()):raise ValueError('Можно закрыть только прошедший фактический месяц')
    bucket=data['payroll_plans' if mode=='plan' else 'months']
    previous=bucket.get(month)
    # Copy all existing values, including those outside the visible roster. A closed source remains closed.
    values=dict(previous['values']) if previous is not None else {r['id']:r['amount'] for r in old_rows if r['amount'] is not None}
    details=deepcopy(previous.get('details',{})) if previous is not None else {}
    before_values=values.copy();before_details=deepcopy(details)
    new_close=mode=='actual' and (was_closed or action=='close')
    if was_closed and form.get('reopen_confirm')!='yes':raise ValueError('Подтвердите изменение закрытого месяца')
    for key in staff:
        raw=form.get('amount_'+key)
        if raw is None:raise ValueError('Неполная форма')
        if form.get('detailed_'+key)=='yes' and form.get('detail_mode_'+key)!='manual':
            fields={field:money(amount(form.get('detail_'+key+'_'+field))) for field in [x[0] for x in COMPONENTS]+[x[0] for x in INPUTS]}
            value=money(accrued_from_details(fields))
            if value is None:raise ValueError('Укажите расчёт (O)')
            values[key]=value;details[key]={'detailed':True,'fields':fields}
        elif raw!='':
            value=money(amount(raw))
            if value is None:raise ValueError('Некорректная сумма')
            if values.get(key)!=value or (details.get(key,{}).get('detailed') and form.get('detail_mode_'+key)=='manual'):
                values[key]=value
                details[key]={**details.get(key,{}),'detailed':False}
        # Blank never erases confirmed data. Explicit 0 is saved as 0.
    if action=='close' and (any(values.get(k) is None for k in staff) or not values or any(v is None for v in values.values())):
        raise ValueError('Заполните зарплату всех добавленных сотрудников')
    if not values and action!='close':return
    if values==before_values and details==before_details and new_close==was_closed:return
    if previous is not None or any(values.get(k) is not None for k in staff):
        bucket[month]={'values':values,'details':details,'closed':new_close,'at':now_iso()}


'''
ROUTES='''    @app.get('/accounting/bookkeeping/fot/')
    @login_required
    @cost_required('payroll')
    def fot_page():
        try:
            month=request.args.get('month') or current_month()
            mode=entry_mode(month,request.args.get('mode'))
        except ValueError as exc:return validation_error(exc)
        source=payroll_sources();manual=load_manual()
        staff=workspace_staff(manual,'payroll')
        rows,closed,origin=workspace_payroll_rows(month,source,manual,mode)
        saved=manual.get('payroll_plans' if mode=='plan' else 'months',{}).get(month,{})
        edit=can_edit_doctor_cost(g.user,'payroll')
        return render_template('cost_workspace.html',kind='payroll',title='ЗП — Бухгалтерия',can_edit=edit,month=month,mode=mode,current=current_month(),rows=rows,closed=closed,origin=origin,
            details=saved.get('details',{}),components=COMPONENTS,inputs=INPUTS,form_signature=form_signature(month,source,manual,mode),
            revision=manual['revision'],staff_signature=workspace_signature(staff,roster(source,manual)),csrf=csrf_token(),
            choices=workspace_choices(manual,'payroll',source=source) if edit else [],
            planned=manual.get('payroll_plans',{}).get(month,{}).get('values',{}),
            total=money(sum((amount(r['amount']) for r in rows if r['amount'] is not None),Decimal(0))) if any(r['amount'] is not None for r in rows) else None,
            source_ready=edit and __import__('payroll_registry').google_source_status().get('configured',False))

    @app.post('/accounting/bookkeeping/fot/save')
    @login_required
    @cost_required('payroll',write=True)
    def fot_save():
        require_csrf()
        try:
            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True);source=payroll_sources()
            mutate_manual(request.form.get('revision'),g.user['id'],'fot_workspace_'+mode+'_'+month,lambda data:save_workspace_payroll(data,source,month,mode,request.form))
        except ValueError as exc:return validation_error(exc)
        return redirect(url_for('fot_page',month=month,mode=mode))

    @app.post('/accounting/bookkeeping/fot/staff')
    @login_required
    @cost_required('payroll',write=True)
    def fot_staff():
        require_csrf()
        try:
            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True);source=payroll_sources()
            mutate_manual(request.form.get('revision'),g.user['id'],'payroll_roster_'+str(request.form.get('staff_action')),lambda data:workspace_record(data,'payroll',request.form,source=source))
        except ValueError as exc:return validation_error(exc)
        return redirect(url_for('fot_page',month=month,mode=mode))

'''
PROT_ROUTES='''    @app.get('/accounting/bookkeeping/prosthetics/')
    @login_required
    @cost_required('prosthetics')
    def prosthetics_page():
        try:
            month=request.args.get('month') or current_month()
            mode=entry_mode(month,request.args.get('mode'))
        except ValueError as exc:return validation_error(exc)
        manual=load_manual();providers=cost_providers();staff=workspace_staff(manual,'prosthetics')
        vals=manual.get(prosthetics_bucket(mode),{}).get(month,{})
        rows=sorted([{**r,'id':k,'amount':vals.get(k),'unlinked':k not in providers} for k,r in staff.items()],key=lambda r:r['name'])
        edit=can_edit_doctor_cost(g.user,'prosthetics')
        return render_template('cost_workspace.html',kind='prosthetics',title='Протетика — Бухгалтерия',can_edit=edit,month=month,mode=mode,current=current_month(),rows=rows,closed=False,
            revision=manual['revision'],csrf=csrf_token(),staff_signature=workspace_signature(staff,providers),
            choices=workspace_choices(manual,'prosthetics',providers=providers) if edit else [],
            planned=manual.get('prosthetics_plans',{}).get(month,{}),
            total=money(sum((amount(r['amount']) for r in rows if r['amount'] is not None),Decimal(0))) if any(r['amount'] is not None for r in rows) else None)

    @app.post('/accounting/bookkeeping/prosthetics/staff')
    @login_required
    @cost_required('prosthetics',write=True)
    def prosthetics_staff():
        require_csrf()
        try:
            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True)
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_roster_'+str(request.form.get('staff_action')),lambda data:workspace_record(data,'prosthetics',request.form,providers=cost_providers()))
        except ValueError as exc:return validation_error(exc)
        return redirect(url_for('prosthetics_page',month=month,mode=mode))

    @app.post('/accounting/bookkeeping/fot/prosthetics')
    @login_required
    @cost_required('prosthetics',write=True)
    def fot_prosthetics():
        require_csrf()
        try:
            month=request.form.get('month');mode=entry_mode(month,request.form.get('mode'),True)
            def apply(data):
                providers=cost_providers();staff=workspace_staff(data,'prosthetics')
                if not staff:raise ValueError('Сначала добавьте сотрудника')
                if request.form.get('staff_signature')!=workspace_signature(staff,providers):raise ValueError('Состав врачей изменился. Обновите страницу.')
                vals=dict(data[prosthetics_bucket(mode)].get(month,{}))
                for pid in staff:
                    raw=request.form.get('prost_'+pid)
                    if raw is None:raise ValueError('Неполная форма')
                    if raw=='':continue
                    val=amount(raw)
                    if val is None or val<0:raise ValueError('Расходы не могут быть отрицательными')
                    vals[pid]=money(val)
                if vals:data[prosthetics_bucket(mode)][month]=vals
            mutate_manual(request.form.get('revision'),g.user['id'],'prosthetics_workspace_'+mode+'_'+month,apply)
        except ValueError as exc:return validation_error(exc)
        return redirect(url_for('prosthetics_page',month=month,mode=mode))

'''

def patch_doctor(s):
    s=once(s,"for key in ('payroll_plans','prosthetics_plans'):","for key in ('payroll_plans','prosthetics_plans','workspace_rosters'):")
    s=once(s,"('staff','months','prosthetics','payroll_plans','prosthetics_plans')","('staff','months','prosthetics','payroll_plans','prosthetics_plans','workspace_rosters')")
    s=once(s,'def register(app):',HELPERS+'def register(app):')
    a=s.index("    @app.get('/accounting/bookkeeping/fot/')")
    b=s.index("    @app.post('/accounting/bookkeeping/fot/import')",a)
    s=s[:a]+ROUTES+s[b:]
    a=s.index("    @app.get('/accounting/bookkeeping/prosthetics/')")
    b=s.index("    @app.post('/accounting/bookkeeping/fot/prosthetics-import')",a)
    s=s[:a]+PROT_ROUTES+s[b:]
    # Imports remain explicit, with no automatic enrolment. Existing records stay untouched.
    a=s.index("        elif request.path=='/accounting/bookkeeping/':",s.index('    def insert_tiles(response):'))
    b=s.index('        return response\n',a)
    # Only the obsolete injected bookkeeping cards are removed; the menu is rendered by app.py.
    s=s[:a]+s[b:]
    s=once(s,"        if request.path.startswith('/accounting/bookkeeping/fot/') or request.path.startswith('/accounting/bookkeeping/prosthetics/'):", "        if request.path.startswith('/accounting/bookkeeping/'):")
    compile(s,'doctor_economics.py','exec')
    return s

def verify_scope(before,after,added,changed):
    def funcs(source):return {n.name:ast.dump(n) for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
    a,z=funcs(before),funcs(after)
    need(set(z)-set(a)==added and set(a)<=set(z),'FUNCTION_SET')
    need({k for k in a if a[k]!=z[k]}==changed,'FUNCTION_SCOPE_CHANGED')
MENU=zlib.decompress(base64.b64decode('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'))
assert sha(MENU)=='b20938dbb070a6792c43855143ded5702e493783b86aaa853c17d9a51314918d'
STATEMENT=zlib.decompress(base64.b64decode('eNpVjlEKAiEYhN87xY+wr3kB16ss6lq7aBqrWwtLEEW9VjcJIgi6hF6hk6REUG8zwzDzjQXIwUtTO0CcOTlt/EIjKDaTsQCurVAgrEkFnzNStysQmjlXos6uESXsa7k3CJpOzkqEmRC2N741c8ytVUrKZdaIvo5nCJe4j4dwC9fwjLtwj9vwiCeCGSU4zdN83Bqh+1pmJKOqn43KM67/IRP7hzPZN/ZpToE='))
assert sha(STATEMENT)=='7fe033e571159ed67561d930f71111cd9505919ffcb46a1b088e6eecd7e8f2ad'
SCHEDULE=zlib.decompress(base64.b64decode('eNo1j0sKwjAYhPee4ifQpQa6TnOXNEZbWhMx8QFFkPrYqniRggjFgl7hzxU8iSnibmYYhm+qCNTGKT22QFJh1Shzs5JAtB1UEaSlkQVIo0PB9Rkb5yuQpbA2IQuzJpyJv02dJpAt1CQhVEhpltrlekpTY4pCqXmvCf+cLoBXv/dHvGODna/x4XfY+jOjgrMs/q9ZJV1u9NDlrlSE4y20Gn/AFp+AL3xjF2zNaBZzRgMU73HDix9xIP0CUc5ZYg=='))
assert sha(SCHEDULE)=='d35f1fe76f40c4706ce0e5eb6601ad950295f289d73dd06f44ca95ce17b3a81a'
WORKSPACE=zlib.decompress(base64.b64decode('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'))
assert sha(WORKSPACE)=='de911a971b5e2af9545b02b55de146a17954e6892efb9b5d13fa95f243ce5e53'
SMOKE=zlib.decompress(base64.b64decode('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'))
assert sha(SMOKE)=='e51507f8053183fea17e8118cb8e25e6320281a42c958bf7d377f06e355317f2'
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
    need(R.resolve()==R and T.resolve()==T and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-doctor-workspace-r3.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (P,A)}
    need(sha(old[P])==OLD_P,'EXACT_DOCTOR_BASE_CHANGED '+sha(old[P]))
    need(sha(old[A])==OLD_A,'EXACT_APP_BASE_CHANGED '+sha(old[A]))
    new={P:patch_doctor(old[P].decode('utf-8')).encode('utf-8'),A:patch_app(old[A].decode('utf-8')).encode('utf-8')}
    verify_scope(old[P],new[P],{'workspace_staff','workspace_choices','workspace_signature','workspace_record','workspace_payroll_rows','save_workspace_payroll'},{'mutate_manual','register'})
    verify_scope(old[A],new[A],set(),{'create_app'})
    extra={T/'bookkeeping_menu.html':MENU,T/'bookkeeping_statement.html':STATEMENT,T/'bookkeeping_schedule.html':SCHEDULE,T/'cost_workspace.html':WORKSPACE}
    need(all(not p.exists() and not p.is_symlink() for p in extra),'NEW_TEMPLATE_EXISTS')
    new.update(extra)
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'bank_bookkeeping.py',T/'accounting.html',T/'accounting_menu.html',T/'bank_bookkeeping_table.html',T/'bank_operations.html',T/'base.html',T/'doctor_economics.html',T/'doctor_prosthetics.html',T/'user_form.html',F)}
    den=health()
    with tempfile.TemporaryDirectory(prefix='az-doctor-workspace-test-') as td:
        d=Path(td)
        for p,b in new.items():(d/p.name).write_bytes(b)
        (d/'base.html').write_bytes(protected[T/'base.html'])
        (d/'smoke.py').write_bytes(SMOKE)
        sp.run([str(V),'-B',str(d/'smoke.py'),str(d)],cwd=d,check=True,timeout=90)
    print('DOCTOR_WORKSPACE_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    root=Path('/var/backups/az-baze');need(root.is_dir() and root.resolve()==root,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='doctor-workspace-r3-',dir=root))
    for p,b in old.items():
        f=backup/p.name;f.write_bytes(b);f.chmod(0o600);need(f.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
    metas={p:meta(p) for p in old};metas.update({p:meta(F) for p in extra})
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop')
        need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        need(all(not p.exists() and not p.is_symlink() for p in extra),'NEW_TEMPLATE_DRIFT')
        for p,b in new.items():
            attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        svc('start');health(den)
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        for path,method in [('/accounting/bookkeeping/','GET'),('/accounting/bookkeeping/bank/','GET'),('/accounting/bookkeeping/payment-schedule/','GET'),('/accounting/bookkeeping/prosthetics/','GET'),('/accounting/bookkeeping/fot/save','POST'),('/accounting/bookkeeping/fot/staff','POST'),('/accounting/bookkeeping/prosthetics/staff','POST'),('/accounting/bookkeeping/fot/prosthetics','POST')]:
            need(status(path,method) in (301,302,303,307,308,401,403),'ANONYMOUS_ACCESS '+path)
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_DOCTOR_WORKSPACE_R3=PASS; RUNTIME_FILES=6; FOUR_TILES; EMPTY_ROSTERS; STAFF_CRUD; HISTORY_PRESERVED; FACT_PLAN_SEPARATE; EMPTY_SCHEDULE; SERVICE=ACTIVE; ANONYMOUS_DENIED; RIGHTS_SQL_CASH_IDENT_UNCHANGED',flush=True)
    except BaseException:
        svc('stop')
        for p in reversed(attempted):
            if p in extra:
                if p.exists():
                    need(read(p)==new[p],'ROLLBACK_NEW_TEMPLATE_DRIFT');p.unlink()
                need(not p.exists() and not p.is_symlink(),'ROLLBACK_NEW_TEMPLATE')
            else:
                put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        svc('start');health(den);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':main()
