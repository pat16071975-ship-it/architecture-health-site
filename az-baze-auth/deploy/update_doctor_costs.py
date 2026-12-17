"""AZ BAZE: separate payroll/prosthetics fact and plan entry, matched provisional physician margin."""
import hashlib,os,stat,tempfile,fcntl,shutil,subprocess as sp,http.client,time,signal,base64,zlib,ast
from pathlib import Path
R=Path('/opt/az-baze-auth'); P=R/'doctor_economics.py'; T=R/'templates/doctor_economics.html'; F=R/'templates/fot_workspace.html'; N=R/'templates/doctor_prosthetics.html'; U='az-baze-auth.service'; V=R/'venv/bin/python'
OLD='9c70138ff61239ba1e7ab1856f53975a09f0fa3cb26064f702028f9e2b55071d'
OLD_TEMPLATE='e8afeee1a23468168a7d925c7697a0d45ba3f5c46aaf441f1b76b2b9ae1aa4a7'
OLD_PAYROLL='7fd7148872a450e504c24ba35d4c322d42d83c3e1480e556e69779ee885121d7'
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

def candidate(b):
    need(sha(b)==OLD,'EXACT_DOCTOR_BASE_CHANGED '+sha(b))
    old=b.decode('utf-8');new=patch(old)
    def funcs(source):return {n.name:ast.dump(n) for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)}
    a,z=funcs(old),funcs(new)
    need(set(z)-set(a)=={'entry_mode','payroll_entry_view','cost_providers','prosthetics_bucket'} and set(a)<=set(z),'FUNCTION_SET')
    need({k for k in a if a[k]!=z[k]}=={'report_data','form_signature','mutate_manual','register'},'FINANCIAL_SCOPE_CHANGED')
    compile(new,str(P),'exec')
    return new.encode()
REPORT_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(REPORT_HTML)=='38a9c0e258def000035c97bc52e4faebeea0cada5768a6d83a94882608634809'
PAYROLL_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(PAYROLL_HTML)=='67b0f0e84bb877447753c0d0b96a90d771c46f37b21b90d67fb395248e669919'
PROSTHETICS_HTML=zlib.decompress(base64.b64decode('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'))
assert sha(PROSTHETICS_HTML)=='626e5e6c99fe4d196775da698a2a39b05dda75eadbd41dfd6349a7e881423fd4'
SMOKE=zlib.decompress(base64.b64decode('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'))
assert sha(SMOKE)=='4005f5b08a4df0c1eedc563f479e4cc58c850f6bcc233e0bb031139d4306db8f'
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
    lock=os.open('/run/lock/az-doctor-costs-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (P,T,F)}
    need(sha(old[T])==OLD_TEMPLATE,'EXACT_REPORT_TEMPLATE_CHANGED '+sha(old[T]))
    need(sha(old[F])==OLD_PAYROLL,'EXACT_PAYROLL_TEMPLATE_CHANGED '+sha(old[F]))
    need(not N.exists() and not N.is_symlink() and N.parent.resolve()==N.parent,'PROSTHETICS_TEMPLATE_EXISTS')
    new={P:candidate(old[P]),T:REPORT_HTML,F:PAYROLL_HTML,N:PROSTHETICS_HTML}
    protected={p:read(p) for p in (R/'ident_az_reports.py',R/'report_storage.py',R/'app.py',R/'bank_bookkeeping.py',R/'templates/accounting.html')}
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
    backup=Path(tempfile.mkdtemp(prefix='doctor-costs-r1-',dir=root))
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
        for path,method in [('/api/reports/doctor-economics/visibility','POST'),('/accounting/bookkeeping/prosthetics/','GET'),('/accounting/bookkeeping/fot/save','POST'),('/accounting/bookkeeping/fot/prosthetics','POST'),('/accounting/bookkeeping/fot/prosthetics-import','POST')]:
            need(status(path,method) in (301,302,303,307,308,401,403),'ANONYMOUS_ACCESS '+path)
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_DOCTOR_COSTS_R1=PASS; RUNTIME_FILES=4; FACT_PLAN_SEPARATE; TWO_BOOKKEEPING_TILES; PROVISIONAL_MARGIN; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_SQL_RIGHTS_UNCHANGED',flush=True)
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
