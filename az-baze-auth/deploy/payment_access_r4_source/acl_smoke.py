"""Run real patched ACL and navigation functions on synthetic in-memory accounts."""
import ast,sys,types,sqlite3
from pathlib import Path
from functools import wraps
from flask import Flask,g,request,abort,redirect,render_template,url_for,session
from jinja2 import DictLoader
root=Path(sys.argv[1]);source=(root/'app.py').read_text();tree=ast.parse(source)
conn=sqlite3.connect(':memory:');conn.row_factory=sqlite3.Row
conn.execute('CREATE TABLE permissions (user_id INTEGER,section TEXT,PRIMARY KEY(user_id,section))')
users={k:{'id':i,'email':k+'@example.invalid','is_admin':int(k in ('owner','admin')),'full_name':k,'active':1} for i,k in enumerate(('owner','admin','view','full','bank','staff'),1)}
def user(k):return users[k]
app=Flask(__name__);app.secret_key='synthetic'
app.jinja_loader=DictLoader({'base.html':(root/'base.html').read_text(),'user_form.html':(root/'user_form.html').read_text(),'bookkeeping_menu.html':(root/'bookkeeping_menu.html').read_text(),'accounting.html':'{% for k,v in sections.items() %}{{ k }}:{{ v }} {% endfor %}'})
@app.before_request
def actor():g.user=users.get(request.headers.get('Actor'))
@app.get('/login')
def login():return 'login'
ns={'app':app,'g':g,'request':request,'session':session,'abort':abort,'redirect':redirect,'render_template':render_template,'url_for':url_for,'wraps':wraps,'OWNER_EMAIL':'owner@example.invalid','db':lambda:conn,'control_center':types.SimpleNamespace(protected_user=lambda *x:False)}
names={'SECTIONS','ACCOUNTING_SECTIONS','SECTION_KEYS','EXPLICIT_PERMISSION_KEYS'}
funcs={'login_required','permission_required','explicit_permissions','is_owner','user_permissions','can_view_bank','can_edit_bank','bank_admin_sections','selected_permissions','protected_admin_target','set_permissions','can_edit_doctor_cost','can_view_doctor_cost','can_open_bookkeeping','can_edit_payment_schedule','can_view_payment_schedule'}
constants=[]
for n in tree.body:
    if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and (t.id in names or t.id.endswith(('_PERMISSION_KEYS','_PERMISSION_OPTIONS'))) for t in n.targets):
        for x in ast.walk(n.value):
            assert isinstance(x,(ast.Constant,ast.Name,ast.Load,ast.Store,ast.Set,ast.List,ast.Tuple,ast.Dict,ast.BinOp,ast.BitOr,ast.BitAnd,ast.Sub,ast.SetComp,ast.ListComp,ast.DictComp,ast.comprehension,ast.Call,ast.Starred)),type(x)
            if isinstance(x,ast.Call):assert isinstance(x.func,ast.Name) and x.func.id in ('set','frozenset','list','tuple','dict')
        constants.append(n)
nodes=constants+[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in funcs]
assert {n.name for n in nodes if isinstance(n,ast.FunctionDef)}==funcs
creator=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='create_app')
nodes += [n for n in creator.body if isinstance(n,ast.FunctionDef) and n.name in ('accounting_index','accounting_section')]
exec(compile(ast.Module(body=nodes,type_ignores=[]),'test-app','exec'),ns)
view='payment_schedule_view';full='payment_schedule_full';keys={view,full}
assert keys<=ns['EXPLICIT_PERMISSION_KEYS'] and keys<=ns['SECTION_KEYS']
def auth(who):return {'Actor':who}
with app.test_request_context('/admin',method='POST',data={'perm_'+view:'1','perm_'+full:'1'}):
    g.user=user('owner');assert keys<=ns['selected_permissions'](True)
    ns['set_permissions'](user('view')['id'],{view});ns['set_permissions'](user('full')['id'],{full})
    ns['set_permissions'](user('bank')['id'],{'bank_bookkeeping_view'})
    assert keys<=dict(ns['bank_admin_sections']()).keys()
    for k in ('view','full'):assert ns['protected_admin_target'](user(k))
for who in users:
    allowed=who in ('owner','view','full');write=who in ('owner','full')
    assert ns['can_view_payment_schedule'](user(who))==allowed
    assert ns['can_edit_payment_schedule'](user(who))==write
    if who=='admin':assert not keys&ns['user_permissions'](user(who))
    assert ns['can_view_bank'](user(who))==(who in ('owner','bank'))
c=app.test_client()
for who in users:
    page=c.get('/accounting/bookkeeping/',headers=auth(who))
    assert ('/accounting/bookkeeping/payment-schedule/' in page.text)==(who in ('owner','view','full')),(who,page.status_code,page.text[:200])
    if who in ('view','full'):
        assert c.get('/accounting/',headers=auth(who)).status_code==200
        assert c.get('/accounting/ztl/',headers=auth(who)).status_code==403
        assert '/accounting/bookkeeping/bank/' not in page.text
for who in ('owner','admin'):
    with app.test_request_context('/admin',method='POST',data={'perm_'+view:'1','perm_'+full:'1'}):
        g.user=user(who)
        html=render_template('user_form.html',title='Тест',user=None,current_permissions=set(),sections=ns['bank_admin_sections'](),can_manage_nn=who=='owner',csrf='synthetic',error=None)
        assert ('name="perm_'+view+'"' in html)==(who=='owner')
        assert ('name="perm_'+full+'"' in html)==(who=='owner')
        assert ('class="rights-heading">График оплат</h3>' in html)==(who=='owner')
        if who=='admin':
            assert not keys & ns['selected_permissions'](False)
            ns['set_permissions'](user('staff')['id'],{full})
            assert not ns['can_view_payment_schedule'](user('staff'))
            ns['set_permissions'](user('view')['id'],{full})
            assert ns['can_view_payment_schedule'](user('view')) and not ns['can_edit_payment_schedule'](user('view'))
with app.test_request_context('/admin'):
    g.user=user('owner');ns['set_permissions'](user('view')['id'],set())
assert not ns['can_view_payment_schedule'](user('view'))
assert c.get('/accounting/bookkeeping/',headers=auth('view')).status_code==403
assert ns['can_edit_payment_schedule'](user('full'))
print('PAYMENT_EXPLICIT_ACL=PASS; SEPARATE_GROUP; OWNER_GRANTS_ONLY; ADMIN_NO_DEFAULT; TARGET_PROTECTED; FORGED_GRANT_DENIED; REVOKE_IMMEDIATE; MENU_ISOLATION')
