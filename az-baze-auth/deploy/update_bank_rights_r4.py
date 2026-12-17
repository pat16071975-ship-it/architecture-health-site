"""Install separate bookkeeping view/full permission group; no permission-row writes."""
import os,stat,hashlib,subprocess as sp,tempfile,fcntl,http.client,time,signal,shutil
from pathlib import Path
R=Path('/opt/az-baze-auth');SITE=Path('/var/www/az-baze.ru/reports');U='az-baze-auth.service';V=R/'venv/bin/python'
def need(x,label):
    if not x:raise RuntimeError(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    st=p.lstat();need(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def active():return sp.check_output(['systemctl','is-active',U],text=True).strip()=='active'
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=4)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});r=c.getresponse();r.read();return r.status
    finally:c.close()
def health(expected=None):
    urls=('/reports/management/','/api/reports/data','/accounting/bookkeeping/','/accounting/bookkeeping/bank/operations/','/accounting/bookkeeping/fot/')
    for _ in range(25):
        try:
            a=tuple(status(u) for u in urls)
            if status('/health')==200 and all(x in (301,302,303,307,308,400,401,403) for x in a) and (expected is None or a==expected) and active():return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def replace(p,b,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azmobile-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(t,k,v)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)
def restart():sp.run(['systemctl','restart',U],check=True,timeout=90)

"""Extend installed R3 bank rights only. No changes to existing grant rows."""
KEYS='{"bank_bookkeeping_view", "bank_bookkeeping_full"}'
def once(s,old,new):
    if s.count(old)!=1: raise RuntimeError('EXACT_ANCHOR_CHANGED '+old[:100])
    return s.replace(old,new,1)

def patch_app(s):
    if 'bank_bookkeeping_full' in s:raise RuntimeError('FULL_KEY_ALREADY_PRESENT')
    s=once(s,'    ("bank_bookkeeping_view", "Бухгалтерия — просмотр"),','    ("bank_bookkeeping_view", "Бухгалтерия — просмотр"),\n    ("bank_bookkeeping_full", "Бухгалтерия — полные права"),')
    s=once(s,' | {"bank_bookkeeping_view"}',' | '+KEYS)
    s=once(s,'def can_view_bank(user):\n    return bool(user and (is_owner(user) or "bank_bookkeeping_view" in user_permissions(user)))',
        'def can_edit_bank(user):\n    return bool(user and (is_owner(user) or "bank_bookkeeping_full" in user_permissions(user)))\n\ndef can_view_bank(user):\n    return bool(user and (can_edit_bank(user) or "bank_bookkeeping_view" in user_permissions(user)))')
    s=once(s,'bank_bookkeeping.register(app, login_required, is_owner, can_view_bank, csrf_token, require_csrf)','bank_bookkeeping.register(app, login_required, can_edit_bank, can_view_bank, csrf_token, require_csrf)')
    s=once(s,'item[0] != "bank_bookkeeping_view" or is_owner(g.user)','item[0] not in '+KEYS+' or is_owner(g.user)')
    s=once(s,'if user and "bank_bookkeeping_view" in explicit_permissions(user["id"]):','if user and '+KEYS+' & explicit_permissions(user["id"]):')
    s=once(s,'(set(permissions) - {"bank_bookkeeping_view"}) | (explicit_permissions(user_id) & {"bank_bookkeeping_view"})','(set(permissions) - '+KEYS+') | (explicit_permissions(user_id) & '+KEYS+')')
    s=once(s,'allowed.discard("bank_bookkeeping_view")','allowed.difference_update('+KEYS+')')
    compile(s,'app.py','exec');return s

def patch_bank(s):
    s=once(s,'"""Bank bookkeeping: explicit read access, owner-only writes."""','"""Bank bookkeeping: explicit read and full access; owner always authorized."""')
    s=once(s,'def register(app,login_required,is_owner,can_view_bank,csrf_token,require_csrf):','def register(app,login_required,can_edit_bank,can_view_bank,csrf_token,require_csrf):')
    s=once(s,'def owner_only(fn):','def full_only(fn):')
    s=once(s,'if not is_owner(g.user): abort(403)','if not can_edit_bank(g.user): abort(403)')
    if s.count('    @owner_only')!=2:raise RuntimeError('WRITE_GUARDS_CHANGED')
    s=s.replace('    @owner_only','    @full_only')
    if s.count('is_owner(g.user)')!=3:raise RuntimeError('EDIT_FLAGS_CHANGED')
    s=s.replace('is_owner(g.user)','can_edit_bank(g.user)')
    compile(s,'bank_bookkeeping.py','exec');return s

def patch_form(s):
    s=once(s,"('main','Доступ к разделам'),('clinical','Клинические презентации')","('main','Доступ к разделам'),('bank','Бухгалтерия'),('clinical','Клинические презентации')")
    s=once(s,"'clinical' if key.startswith('clinical_presentations_') else","'bank' if key.startswith('bank_bookkeeping_') else 'clinical' if key.startswith('clinical_presentations_') else")
    s=once(s,"(group != 'clinical' or can_manage_nn)","(group not in ('clinical','bank') or can_manage_nn)")
    # The grouped heading is the context; label only the two actual capabilities.
    s=once(s,"{% elif key == 'section5' %}Загрузка данных{% else %}{{ label }}{% endif %}</span>","{% elif key == 'section5' %}Загрузка данных{% elif key == 'bank_bookkeeping_view' %}Просмотр{% elif key == 'bank_bookkeeping_full' %}Полные права (загрузка выписок, изменение статей){% else %}{{ label }}{% endif %}</span>")
    return s

BANK_R3='bd116094c2f3856627fe881c95006976dcc564a1c5c9fb4e1f7f969e53e886fc'
SMOKE='import ast,sys,sqlite3,tempfile,types,io,re\nfrom pathlib import Path\nfrom functools import wraps\nfrom flask import Flask, request, g, abort, redirect, render_template, url_for\nfrom jinja2 import DictLoader,ChoiceLoader\nimport bank_bookkeeping as bank\nimport openpyxl\n\ndef run(root):\n    source=(root/\'app.py\').read_text()\n    t=ast.parse(source)\n    app=Flask(__name__,template_folder=str(root));app.secret_key=\'synthetic-only\'\n    app.jinja_loader=ChoiceLoader([app.jinja_loader,DictLoader({\'base.html\':\'{% block content %}{% endblock %}\',\'accounting_menu.html\':\'{% for k,v in sections.items() %}{{k}} {% endfor %}\',\'accounting.html\':\'{% if section_title %}{% if bank is defined %}{% include "bank_bookkeeping_table.html" %}{% endif %}{% else %}{% for k,v in sections.items() %}{{k}} {% endfor %}{% endif %}\'})])\n    dbconn=sqlite3.connect(\':memory:\');dbconn.row_factory=sqlite3.Row\n    dbconn.executescript(\'CREATE TABLE permissions(user_id,section); INSERT INTO permissions VALUES(2,"bank_bookkeeping_view"),(3,"accounting"),(6,"bank_bookkeeping_full");\')\n    users={\'owner\':{\'id\':1,\'email\':\'owner@example.invalid\',\'is_admin\':1},\'viewer\':{\'id\':2,\'email\':\'viewer@example.invalid\',\'is_admin\':0},\'accounting\':{\'id\':3,\'email\':\'accounting@example.invalid\',\'is_admin\':0},\'admin\':{\'id\':4,\'email\':\'admin@example.invalid\',\'is_admin\':1},\'other\':{\'id\':5,\'email\':\'other@example.invalid\',\'is_admin\':0},\'full\':{\'id\':6,\'email\':\'full@example.invalid\',\'is_admin\':0}}\n    @app.before_request\n    def load():g.user=users.get(request.headers.get(\'X-Test-User\'))\n    @app.get(\'/login\')\n    def login():return \'login\'\n    ns={\'app\':app,\'g\':g,\'request\':request,\'abort\':abort,\'redirect\':redirect,\'render_template\':render_template,\'url_for\':url_for,\'wraps\':wraps,\'OWNER_EMAIL\':\'owner@example.invalid\',\'db\':lambda:dbconn,\'control_center\':types.SimpleNamespace(protected_user=lambda *x:False)}\n    names={\'SECTIONS\',\'ACCOUNTING_SECTIONS\',\'SECTION_KEYS\',\'EXPLICIT_PERMISSION_KEYS\'}\n    funcs={\'login_required\',\'permission_required\',\'explicit_permissions\',\'is_owner\',\'user_permissions\',\'can_view_bank\',\'can_edit_bank\',\'bank_admin_sections\',\'selected_permissions\',\'protected_admin_target\',\'set_permissions\'}\n    # Load the actual declarative permission definitions, including installed clinical\n    # rights, not a hardcoded empty set. Do not execute imports or production init.\n    constants=[]\n    for n in t.body:\n        if not isinstance(n,ast.Assign):continue\n        targets=[x.id for x in n.targets if isinstance(x,ast.Name)]\n        if not any(k in names or k.endswith((\'_PERMISSION_KEYS\',\'_PERMISSION_OPTIONS\')) for k in targets):continue\n        safe=(ast.Constant,ast.Name,ast.Load,ast.Store,ast.Set,ast.List,ast.Tuple,ast.Dict,\n              ast.BinOp,ast.BitOr,ast.BitAnd,ast.Sub,ast.SetComp,ast.ListComp,\n              ast.DictComp,ast.comprehension,ast.Call,ast.Starred)\n        for x in ast.walk(n.value):\n            assert isinstance(x,safe),(\'UNSUPPORTED_PERMISSION_DEFINITION\',targets,type(x).__name__)\n            if isinstance(x,ast.Call):assert isinstance(x.func,ast.Name) and x.func.id in (\'set\',\'frozenset\',\'list\',\'tuple\',\'dict\'),(\'NONDECLARATIVE_PERMISSION_DEFINITION\',targets)\n        constants.append(n)\n    nodes=constants+[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in funcs]\n    assert {n.name for n in nodes if isinstance(n,ast.FunctionDef)}==funcs\n    creator=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==\'create_app\')\n    nodes += [n for n in creator.body if isinstance(n,ast.FunctionDef) and n.name in (\'accounting_index\',\'accounting_section\')]\n    exec(compile(ast.Module(body=nodes,type_ignores=[]),\'test-app\',\'exec\'),ns)\n    real_page_data=bank.page_data\n    bank.page_data=lambda year:({\'records\':{\'example\':{\'date\':\'2026-01-01\',\'id\':\'example\',\'last4\':\'0000\',\'doc\':\'1\',\'name\':\'TEST_COUNTERPARTY\',\'purpose\':\'TEST_PURPOSE\',\'debit\':100,\'credit\':0,\'category\':next(iter(bank.ledger.DEBIT)),\'reason\':\'test\'}},\'revision\':1},2026,[2026],{\'count_full\':1,\'last\':\'2026-01-31\',\'months\':[],\'groups\':[]})\n    def csrf():return \'synthetic\'\n    def require_csrf():\n        if request.form.get(\'csrf\')!=\'synthetic\':abort(403)\n    bank.register(app,ns[\'login_required\'],ns[\'can_edit_bank\'],ns[\'can_view_bank\'],csrf,require_csrf)\n    c=app.test_client()\n    def get(path,who):return c.get(path,headers={\'X-Test-User\':who})\n    def post(path,who):return c.post(path,headers={\'X-Test-User\':who})\n    main=\'/accounting/bookkeeping/\';ops=main+\'bank/operations/\'\n    for who in (\'owner\',\'viewer\',\'full\'):\n        a=get(main,who);b=get(ops,who)\n        assert a.status_code==b.status_code==200,(who,a.status_code,b.status_code)\n        assert \'no-store\' in a.headers[\'Cache-Control\'] and \'no-store\' in b.headers[\'Cache-Control\']\n        assert \'TEST_COUNTERPARTY\' in b.text\n        assert (\'Загрузить выписку\' in a.text)==(who in (\'owner\',\'full\'))\n        assert (\'name="category"\' in b.text)==(who in (\'owner\',\'full\'))\n        assert \'Все операции\' in a.text\n    for who in (\'accounting\',\'admin\',\'other\',\'\'):\n        assert get(ops,who).status_code in (302,403)\n        assert \'Банковские оплаты и расходы\' not in get(main,who).text\n    for who in (\'viewer\',\'accounting\',\'admin\',\'other\',\'\'):\n        for route in (\'bank/import\',\'bank/classify\'):\n            assert post(main+route,who).status_code in (302,403)\n    assert post(main+\'bank/import\',\'owner\').status_code==403\n    assert post(main+\'bank/import\',\'full\').status_code==403\n    assert \'bookkeeping\' in get(\'/accounting/\',\'viewer\').text\n    assert \'medical-supplies\' not in get(\'/accounting/\',\'viewer\').text\n    assert get(\'/accounting/ztl/\',\'viewer\').status_code==403\n    assert get(\'/accounting/medical-supplies/\',\'viewer\').status_code==403\n    assert \'bookkeeping\' in get(\'/accounting/\',\'full\').text\n    assert get(\'/accounting/ztl/\',\'full\').status_code==403\n    assert get(\'/accounting/medical-supplies/\',\'full\').status_code==403\n    keys={\'bank_bookkeeping_view\',\'bank_bookkeeping_full\'}\n    assert keys <= ns[\'SECTION_KEYS\'] and keys <= ns[\'EXPLICIT_PERMISSION_KEYS\']\n    with app.test_request_context(\'/\',method=\'POST\',data={\'perm_\'+k:\'1\' for k in keys}):\n        g.user=users[\'admin\'];assert not keys & ns[\'selected_permissions\']();assert not any(k in keys for k,v in ns[\'bank_admin_sections\']())\n        assert ns[\'protected_admin_target\'](users[\'full\'])\n        ns[\'set_permissions\'](6,{\'reports\'});assert ns[\'explicit_permissions\'](6)=={\'bank_bookkeeping_full\',\'reports\'}\n        assert ns[\'protected_admin_target\'](users[\'viewer\'])\n        ns[\'set_permissions\'](2,{\'accounting\'})\n        assert ns[\'explicit_permissions\'](2)=={\'accounting\',\'bank_bookkeeping_view\'}\n        ns[\'set_permissions\'](5,keys)\n        assert not keys & ns[\'explicit_permissions\'](5)\n        ns[\'set_permissions\'](2,set())\n        assert ns[\'explicit_permissions\'](2)=={\'bank_bookkeeping_view\'}\n        g.user=users[\'owner\'];assert keys <= ns[\'selected_permissions\']();assert keys <= {k for k,v in ns[\'bank_admin_sections\']()}\n        ns[\'set_permissions\'](5,{\'bank_bookkeeping_full\'});assert ns[\'can_edit_bank\'](users[\'other\']) and ns[\'can_view_bank\'](users[\'other\'])\n        ns[\'set_permissions\'](5,{\'bank_bookkeeping_view\'});assert ns[\'explicit_permissions\'](5)=={\'bank_bookkeeping_view\'}\n        ns[\'set_permissions\'](5,set());assert ns[\'explicit_permissions\'](5)==set()\n    clinical=ns.get(\'CLINICAL_FILE_PERMISSION_KEYS\',set())\n    if clinical:\n        assert clinical <= ns[\'SECTION_KEYS\'] and clinical <= ns[\'EXPLICIT_PERMISSION_KEYS\']\n        assert not clinical & ns[\'user_permissions\'](users[\'admin\'])\n        with app.test_request_context(\'/\',method=\'POST\',data={\'perm_\'+k:\'1\' for k in clinical|keys}):\n            g.user=users[\'owner\']\n            assert clinical <= ns[\'selected_permissions\']()\n            ns[\'set_permissions\'](5,clinical)\n            assert ns[\'explicit_permissions\'](5)==clinical\n            g.user=users[\'admin\']\n            assert not clinical & ns[\'selected_permissions\']()\n            assert ns[\'protected_admin_target\'](users[\'other\'])\n            ns[\'set_permissions\'](5,{\'reports\'}|keys)\n            assert ns[\'explicit_permissions\'](5)==clinical|{\'reports\'}\n            ns[\'set_permissions\'](4,clinical|{\'reports\'}|keys)\n            assert ns[\'explicit_permissions\'](4)=={\'reports\'}\n            g.user=users[\'owner\']\n            ns[\'set_permissions\'](5,set())\n            assert ns[\'explicit_permissions\'](5)==set()\n        print(\'EXISTING_CLINICAL_ACL=PASS; KEYS=\'+str(len(clinical)),flush=True)\n    # Check the real, currently installed user-form template, if supplied.\n    if (root/\'user_form.html\').is_file():\n        with app.test_request_context(\'/admin/users/2/edit\'):\n            ctx={\'user\':dict(users[\'viewer\'],full_name=\'Synthetic viewer\',active=1),\'current_permissions\':{\'bank_bookkeeping_view\'},\'csrf\':\'synthetic\'}\n            for who in (\'owner\',\'admin\'):\n                g.user=users[who]\n                html=render_template(\'user_form.html\',**ctx,sections=ns[\'bank_admin_sections\'](),can_manage_nn=(who==\'owner\'))\n                for k in keys:assert (\'name="perm_\'+k+\'"\' in html)==(who==\'owner\')\n                if who==\'owner\':\n                    heads=list(re.finditer(r\'<h3[^>]*>(.*?)</h3>\',html,re.S))\n                    block=next(i for i,h in enumerate(heads) if h.group(1).strip()==\'Бухгалтерия\')\n                    snippet=html[heads[block].end():heads[block+1].start()]\n                    assert all(snippet.count(\'name="perm_\'+k+\'"\')==1 for k in keys)\n                    assert \'Полные права (загрузка выписок, изменение статей)\' in snippet\n                    assert \'Просмотр\' in snippet\n                    assert re.search(r\'name="perm_bank_bookkeeping_view"[^>]*checked\',snippet)\n                    assert not re.search(r\'name="perm_bank_bookkeeping_full"[^>]*checked\',snippet)\n        print(\'LIVE_ACCESS_FORM=PASS\',flush=True)\n    dbconn.execute(\'DELETE FROM permissions WHERE user_id=2\')\n    assert get(ops,\'viewer\').status_code==403\n    print(\'BANK_ACL_SYNTHETIC=PASS; OWNER_WRITE; VIEWER_READ; ADMIN_DEFAULT_DENIED; REVOKE_IMMEDIATE; NO_OTHER_ACCOUNTING_ACCESS\',flush=True)\n    # Exercise genuine XLSX import, encryption, revision checks and classification,\n    # only in a private synthetic temporary ledger. No live ledger is opened.\n    bank.page_data=real_page_data\n    with tempfile.TemporaryDirectory() as td:\n        bank.STATE=Path(td)/\'state\'\n        raw=sample()\n        imp=main+\'bank/import\';cls=main+\'bank/classify\'\n        def upload(who,csrf=\'synthetic\'):\n            return c.post(imp,headers={\'X-Test-User\':who},data={\'csrf\':csrf,\'statement\':(io.BytesIO(raw),\'synthetic.xlsx\')})\n        assert get(main,\'full\').status_code==200 and not bank.STATE.exists()\n        assert upload(\'viewer\').status_code==403 and not bank.STATE.exists()\n        assert upload(\'full\',\'bad\').status_code==403 and not bank.STATE.exists()\n        assert upload(\'full\').status_code==303\n        st=bank.load_state();assert len(st[\'records\'])==1 and st[\'revision\']==1\n        assert upload(\'full\').status_code==303 and bank.load_state()==st\n        ident=next(iter(st[\'records\']))\n        form={\'csrf\':\'synthetic\',\'id\':ident,\'category\':\'med\',\'revision\':1}\n        assert c.post(cls,headers={\'X-Test-User\':\'viewer\'},data=form).status_code==403\n        assert c.post(cls,headers={\'X-Test-User\':\'full\'},data=form).status_code==303\n        assert c.post(cls,headers={\'X-Test-User\':\'full\'},data=form).status_code==400\n        assert bank.load_state()[\'records\'][ident][\'category\']==\'med\'\n        assert get(main,\'full\').status_code==200 and get(ops+\'?year=2026\',\'full\').status_code==200\n        # The full permission can be revoked independently, taking effect immediately.\n        dbconn.execute(\'DELETE FROM permissions WHERE user_id=6 AND section="bank_bookkeeping_full"\')\n        assert upload(\'full\').status_code==403 and get(ops,\'full\').status_code==403\n        assert get(ops,\'owner\').status_code==200\n    print(\'BANK_FULL_IMPORT_CLASSIFY_REVOKE=PASS; CSRF; DUPLICATES; STALE_REVISION; OWNER_UNCHANGED\',flush=True)\n\ndef sample():\n    w=openpyxl.Workbook(); s=w.active\n    s.cell(1,1,\'Выписка по счёту\');s.cell(1,2,\'40800000000000000001\')\n    s.cell(2,2,\'01.01.2026 — 16.12.2026\');s.cell(4,2,\'1234567890\')\n    for row,bal,de in ((7,2000,1100),(8,900,0)):\n        s.cell(row,2,bal);s.cell(row,3,\'RUR\');s.cell(row,5,de);s.cell(row,6,\'RUR\')\n    for i,x in enumerate((\'Дата\',\'Номер документа\',\'Дебет\',\'Кредит\'),1):s.cell(11,i,x)\n    for i,x in enumerate((\'15.01.2026\',\'TEST-1\',1100,0,\'TEST\',\'\',\'\',\'\',\'\',\'\',\'аренда помещения\',\'\'),1):\n        if x!=\'\':s.cell(13,i,x)\n    f=io.BytesIO();w.save(f);return f.getvalue()\nif __name__==\'__main__\':run(Path(sys.argv[1]))\n'
import pwd,grp,json,ast
PATHS={'app.py':R/'app.py','bank_bookkeeping.py':R/'bank_bookkeeping.py','user_form.html':R/'templates/user_form.html'}
def prop(name):return sp.check_output(['systemctl','show',U,'-p',name,'--value'],text=True).strip()
def identity():
    need(prop('WorkingDirectory')==str(R),'WORKING_DIRECTORY')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    raw=Path(f'/proc/{pid}/environ').read_bytes()
    env=dict(os.fsdecode(x).split('=',1) for x in raw.split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_MUST_BE_NONROOT')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))

def rights(env,who):
    code="""import os,sqlite3,re,hashlib,json
from pathlib import Path
p=Path(os.environ['AZBAZE_DB'])
assert p.is_absolute() and p.is_file() and p.resolve()==p
with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) as c:
 c.execute('PRAGMA query_only=ON')
 c.execute('BEGIN')
 match=[u for u,n in c.execute('SELECT id,full_name FROM users WHERE active=1') if re.sub(r'[.\\s]+','',n.casefold()) in ('зубачевроманниколаевич','зубачеврн')]
 assert len(match)==1,'ZUBACHEV_MATCH'
 rows=list(c.execute('SELECT user_id,section FROM permissions ORDER BY user_id,section'))
 assert (match[0],'bank_bookkeeping_view') in rows,'VIEW_GRANT_MISSING'
 assert not any(k=='bank_bookkeeping_full' for u,k in rows),'UNEXPECTED_FULL_GRANT'
 print(hashlib.sha256(json.dumps(rows,ensure_ascii=False,separators=(',',':')).encode()).hexdigest())
"""
    return sp.check_output([str(V),'-B','-c',code],cwd=R,env={'AZBAZE_DB':env.get('AZBAZE_DB','/var/lib/az-baze/auth.db'),'LANG':'C.UTF-8'},text=True,timeout=30,**who).strip()

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(R.resolve()==R and active() and V.is_file(),'APP_ROOT')
    env,who=identity()
    old={k:read(p) for k,p in PATHS.items()}
    need(sha(old['bank_bookkeeping.py'])==BANK_R3,'BANK_R3_BASE_CHANGED')
    new={'app.py':patch_app(old['app.py'].decode()).encode(),'bank_bookkeeping.py':patch_bank(old['bank_bookkeeping.py'].decode()).encode(),'user_form.html':patch_form(old['user_form.html'].decode()).encode()}
    # Validate exactly the candidate to be installed using the actual declarative auth definitions.
    with tempfile.TemporaryDirectory(prefix='azbank-full-test-') as td:
        d=Path(td);d.chmod(0o755)
        files={**new,'bank_ledger.py':read(R/'bank_ledger.py'),'bank_bookkeeping_table.html':read(R/'templates/bank_bookkeeping_table.html'),'bank_operations.html':read(R/'templates/bank_operations.html'),'test.py':SMOKE.encode()}
        for k,b in files.items():
            f=d/k;f.write_bytes(b);f.chmod(0o644)
        sp.run([str(V),'-B',str(d/'test.py'),str(d)],cwd=d,env={'LANG':'C.UTF-8'},check=True,timeout=90,**who)
    acl_before=rights(env,who);print('BANK_RIGHTS_PRE=PASS; EXISTING_ZUBACHEV_VIEW; FULL_GRANTED_TO_NOBODY; DB_READ_ONLY',flush=True)
    before=health();root=Path('/var/backups/az-baze');need(root.resolve()==root and root.is_dir(),'BACKUP_DIR')
    backup=Path(tempfile.mkdtemp(prefix='bank-rights-r4-',dir=root));meta={}
    for k,p in PATHS.items():
        meta[k]=(p.lstat(),{a:os.getxattr(p,a) for a in os.listxattr(p)})
        (backup/k).write_bytes(old[k]);need((backup/k).read_bytes()==old[k],'BACKUP_VERIFY')
    need(all(read(p)==old[k] for k,p in PATHS.items()),'BASE_DRIFT');print('BACKUP='+str(backup),flush=True)
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        for k,p in PATHS.items():
            attempted.append(k);replace(p,new[k],meta[k]);need(read(p)==new[k],'READBACK '+k)
        restart();health(before)
        current=rights(env,who)
        need(acl_before==current,'PERMISSION_ROWS_CHANGED_EXTERNALLY')
        print('AZ_BANK_RIGHTS_R4=PASS; RUNTIME_FILES=3; SEPARATE_BOOKKEEPING_GROUP; VIEW_AND_FULL; ZUBACHEV=VIEW_ONLY; FULL_GRANTED_TO_NOBODY; SERVICE=ACTIVE; ANONYMOUS_DENIED; DB_RIGHTS_DATA_FINREZ_CASH_IDENT=UNCHANGED',flush=True)
    except BaseException:
        for k in reversed(attempted):replace(PATHS[k],old[k],meta[k])
        restart();health(before);print('ROLLBACK_SOURCE=PASS',flush=True);raise
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-bank-bookkeeping-r1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
