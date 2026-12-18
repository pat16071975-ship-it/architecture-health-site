import sys, tempfile, pathlib, os, ast, json, io, re, sqlite3, types
from functools import wraps
from flask import Flask, g, request, abort, redirect, render_template, url_for, session
from jinja2 import DictLoader
root=pathlib.Path(sys.argv[1]).resolve();sys.path.insert(0,str(root))
import payment_schedule as m
if (root/'app.py').exists():
    source=(root/'app.py').read_text()
    assert 'payment_schedule.register(app, login_required, can_view_payment_schedule, can_edit_payment_schedule, csrf_token, require_csrf)' in source
    assert source.count('def bookkeeping_payment_schedule')==0
with tempfile.TemporaryDirectory() as tmp:
    m.STATE=pathlib.Path(tmp)/'state';m.CONFIG=pathlib.Path(tmp)/'config.json';m.today=lambda:'2026-12-18'
    m.read_text=lambda a,b:'Счёт № 55 от 18.12.2026\nИНН 1111111111\nИтого к оплате: 1 200,50' if b.endswith(b'first') else ''
    real_config=m.config
    m.config=lambda:{'telegram':{'enabled':True,'chat_id':'-100500','secret':'T'*40,'token':'123456789:'+'a'*35},'max':{'enabled':True,'chat_id':'-500','secret':'M'*40,'file_hosts':['cdn.example.invalid']}}
    m.telegram_file=lambda c,r:b'%PDF-1.4\nfirst' if r['file_id']=='same' else b'%PDF-1.4\nother'
    m.fetch=lambda url,hosts,limit=m.MAX_FILE:b'%PDF-1.4\nfirst' if 'same' in url else b'%PDF-1.4\nnew'
    app=Flask(__name__);app.secret_key='test';app.config['MAX_CONTENT_LENGTH']=2*1024*1024
    app.jinja_loader=DictLoader({'base.html':(root/'base.html').read_text() if (root/'base.html').exists() else '{% block content %}{% endblock %}','bookkeeping_schedule.html':(root/'bookkeeping_schedule.html').read_text()})
    @app.before_request
    def actor():
        who=request.headers.get('Actor');g.user={'id':{'owner':1,'staff':2,'view':3,'full':4}[who],'name':who} if who in ('owner','staff','view','full') else None
    def login(fn):
        @wraps(fn)
        def w(*a,**k):
            if not g.user:abort(401)
            return fn(*a,**k)
        return w
    def view(u):return bool(u and u['id'] in (1,3,4))
    def full(u):return bool(u and u['id'] in (1,4))
    def require_csrf():
        if request.form.get('csrf')!='synthetic':abort(403)
    sys.modules.setdefault('bank_ledger',types.SimpleNamespace(CATEGORIES={'review':('review','Не распределено'),'med':('expense','Медицинские расходы'),'income':('income','Доходы')}))
    sqlite3.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('SQL forbidden'))
    m.register(app,login,view,full,lambda:'synthetic',require_csrf)
    c=app.test_client();base=m.BASE;ownerh={'Actor':'owner'};staffh={'Actor':'staff'};th={'X-Telegram-Bot-Api-Secret-Token':'T'*40};mh={'X-Max-Bot-Api-Secret':'M'*40}
    assert c.get(base,headers=ownerh).status_code==200 and not m.STATE.exists()
    assert c.get(base+'?new=1',headers=ownerh).status_code==200 and not m.STATE.exists()
    assert c.get(base).status_code==401 and c.get(base,headers=staffh).status_code==403
    assert c.post(base+'save',headers=ownerh,data={}).status_code==403
    tg=lambda n,chat=-100500,f='same':{'message':{'chat':{'id':chat,'type':'supergroup'},'message_id':n,'from':{'id':42},'document':{'file_id':f,'file_name':'Invoice.pdf'},'caption':'Поставка'}}
    mx=lambda n,chat=-500,u='same':{'update_type':'message_created','message':{'recipient':{'chat_id':chat,'chat_type':'chat'},'sender':{'user_id':42},'body':{'mid':n,'text':'Поставка','attachments':[{'type':'file','payload':{'url':'https://cdn.example.invalid/'+u,'filename':'Invoice.pdf'}}]}}}
    assert c.post('/api/payment-schedule/telegram',json=tg(1)).status_code==403
    assert c.post('/api/payment-schedule/telegram',headers=th,json=tg(1,111)).status_code==200 and not m.STATE.exists()
    assert c.post('/api/payment-schedule/max',headers=mh,json=mx('A',111)).status_code==200 and not m.STATE.exists()
    a=c.post('/api/payment-schedule/telegram',headers=th,json=tg(1));assert a.status_code==200,a.data
    s=m.load();assert len(s['rows'])==1 and len(s['blobs'])==1
    r=next(iter(s['rows'].values()));rid=r['id'];assert r['amount']==120050 and r['state']=='draft' and r['number']=='55'
    snapshot=(m.STATE/'schedule.enc').read_bytes();assert c.post('/api/payment-schedule/telegram',headers=th,json=tg(1)).json['replay'];assert snapshot==(m.STATE/'schedule.enc').read_bytes()
    a=c.post('/api/payment-schedule/max',headers=mh,json=mx('A'));assert a.status_code==200,a.data
    s=m.load();r=s['rows'][rid];assert len(s['rows'])==1 and len(r['origins'])==2 and len(s['blobs'])==1
    assert c.get(base+'?edit='+rid,headers=ownerh).status_code==200
    key=r['attachments'][0]['sha'];url=base+'document/'+rid+'/'+key
    assert c.get(url,headers=ownerh).data==b'%PDF-1.4\nfirst';assert c.get(url,headers=staffh).status_code==403
    assert b'%PDF-1.4' not in (m.STATE/('doc-'+key+'.enc')).read_bytes();assert b'1111111111' not in (m.STATE/'schedule.enc').read_bytes()
    form={'csrf':'synthetic','month':'2026-12','id':rid,'rev':str(r['rev']),'supplier':'Тест поставщик','inn':'1111111111','kind':'invoice','number':'55','doc_date':'2026-12-18','amount':'1200.50','due':'2026-12-20','payer':'Тест ООО','priority':'normal','category':'med','note':'','action':'schedule'}
    a=c.post(base+'save',headers=ownerh,data=form);assert a.status_code==303,a.data[:200]
    r=m.load()['rows'][rid];assert r['state']=='scheduled'
    # Distinct bytes with the same invoice identity cannot create a second payment.
    a=c.post('/api/payment-schedule/max',headers=mh,json=mx('B',u='changed'));assert a.status_code==200
    s=m.load();other=next(x for x in s['rows'].values() if x['id']!=rid)
    bform={**form,'id':other['id'],'rev':str(other['rev']),'distinct':'yes'}
    a=c.post(base+'save',headers=ownerh,data=bform);assert a.status_code==409,a.data[:200]
    assert sum(x['state']=='scheduled' for x in m.load()['rows'].values())==1
    merge={'csrf':'synthetic','month':'2026-12','id':other['id'],'rev':str(other['rev']),'target':rid,'target_rev':str(r['rev']),'op':'merge'}
    assert c.post(base+'change',headers=ownerh,data=merge).status_code==303
    s=m.load();r=s['rows'][rid];assert len(r['attachments'])==2 and s['rows'][other['id']]['state']=='cancelled'
    # Manual exact invoice duplicate also blocked, even without attached file.
    a=c.post(base+'save',headers=ownerh,data={**form,'id':'','rev':''});assert a.status_code==409,a.data[:100]
    # Actual manual entry, no invoice or amount invented, partial payments preserve history.
    a=c.post(base+'save',headers=ownerh,data={**form,'id':'','rev':'','kind':'other','number':'','supplier':'Другой','inn':'2222222222','amount':'500.00'});assert a.status_code==303,a.data[:100]
    r=m.load()['rows'][rid];pay={'csrf':'synthetic','month':'2026-12','id':rid,'rev':str(r['rev']),'op':'pay','payment':'200.50','payment_date':'2026-12-18'}
    assert c.post(base+'change',headers=ownerh,data=pay).status_code==303
    assert c.post(base+'change',headers=ownerh,data=pay).status_code==400
    assert m.load()['rows'][rid]['paid']==20050
    assert c.get(base,headers=ownerh).status_code==200
    assert c.get(base+'?edit='+rid,headers=ownerh).status_code==200
    # MAX forwarded attachment fallback and cross-platform duplicate go to the existing card.
    event=mx('F');event['message']['link']={'type':'forward','message':event['message']['body'].copy()};event['message']['body']={'mid':'F','text':''}
    assert c.post('/api/payment-schedule/max',headers=mh,json=event).status_code==200
    assert len(m.load()['rows'])==3
    # Four independent priorities; time urgency and manual override never alter amount/date.
    def sample(i,due,pri='normal',urgent=False,paid=0):
        return {'id':str(i),'state':'scheduled','priority':pri,'urgent':urgent,'due':due,'amount':100,'paid':paid,'supplier':str(i)}
    z=[sample(1,'2026-12-17','low'),sample(2,'2026-12-18','normal'),sample(3,'2026-12-21','high'),sample(4,'2026-12-22','high'),sample(5,'2026-12-25','critical'),sample(6,'2026-12-26','low'),sample(7,'2027-01-03','normal',True),sample(8,'2026-12-17','critical',True,100)]
    assert [m.urgency(x) for x in z]==['overdue','today','soon','week','week','later','later','paid']
    assert [x['id'] for x in m.select_rows(z,sort='urgency')]==['1','2','7','3','5','4','6','8']
    assert m.select_rows(z,sort='priority')[0]['id']=='5'
    assert [x['id'] for x in m.select_rows(z,'critical')]==['5','8']
    assert [x['id'] for x in m.select_rows(z,urgency_filter='urgent')]==['7']
    assert [x['id'] for x in m.select_rows(z,urgency_filter='week')]==['5','4']
    assert [x['id'] for x in z if m.immediate(x)]==['1','2','3','7']
    assert m.urgency(z[6],'2027-01-03')=='today' and z[6]['due']=='2027-01-03'
    assert m.urgency({**z[0],'state':'draft','due':''})=='undated'
    r=m.load()['rows'][rid];old_amount=r['amount'];old_paid=r['paid'];old_due=r['due']
    a=c.post(base+'save',headers=ownerh,data={**form,'rev':str(r['rev']),'priority':'critical','urgent':'yes'});assert a.status_code==303,a.data[:200]
    r=m.load()['rows'][rid];assert r['priority']=='critical' and r['urgent'] is True and (r['amount'],r['paid'],r['due'])==(old_amount,old_paid,old_due)
    old_bytes=(m.STATE/'schedule.enc').read_bytes()
    a=c.get(base+'?priority=critical&urgency=urgent&sort=priority',headers=ownerh);assert a.status_code==200 and 'Тест поставщик'.encode() in a.data and 'Другой'.encode() not in a.data
    a=c.get(base+'?priority=low',headers=ownerh);assert a.status_code==200 and 'Тест поставщик'.encode() not in a.data and '1 500 ₽'.encode() in a.data
    assert c.get(base+'?priority=invalid',headers=ownerh).status_code==400
    assert (m.STATE/'schedule.enc').read_bytes()==old_bytes
    a=c.post(base+'save',headers=ownerh,data={**form,'rev':str(r['rev']),'priority':'invalid'});assert a.status_code==400 and (m.STATE/'schedule.enc').read_bytes()==old_bytes
    a=c.post(base+'save',headers=ownerh,data={**form,'rev':str(r['rev']),'priority':'low'});assert a.status_code==303
    r=m.load()['rows'][rid];assert r['priority']=='low' and r['urgent'] is False and r['paid']==old_paid and r['due']==old_due
    # All actual read-only endpoints and attempts to bypass disabled controls.
    vh={'Actor':'view'};fh={'Actor':'full'}
    before=(m.STATE/'schedule.enc').read_bytes()
    for url2 in (base,base+'?new=1',base+'?edit='+rid,base+'?priority=low'):
        v=c.get(url2,headers=vh);assert v.status_code==200 and 'Только просмотр' in v.text
        assert '+ Добавить вручную' not in v.text and 'Сохранить изменения' not in v.text and 'Отметить оплату' not in v.text and 'Отменить запись' not in v.text and 'method="post"' not in v.text
    assert c.get(url,headers=vh).data==b'%PDF-1.4\nfirst'
    for route,data in ((base+'save',form),(base+'change',pay),(base+'change',merge)):
        assert c.post(route,headers=vh,data=data).status_code==403
    assert (m.STATE/'schedule.enc').read_bytes()==before
    assert c.get(base+'?new=1',headers=fh).status_code==200 and '+ Добавить вручную' in c.get(base,headers=fh).text
    assert c.post(base+'save',headers=fh,data={**form,'id':'','rev':'','kind':'other','number':'','supplier':'Новый полный доступ','inn':'3333333333','amount':'123'}).status_code==303
    assert c.post(base+'save',headers=fh,data={}).status_code==403
    print('PAYMENT_ACCESS_ROUTES=PASS; VIEW_DOCUMENTS; NO_VIEW_MUTATIONS; FULL_WRITE; CSRF; ANONYMOUS_DENIED')
    # Run the real disabled-configuration path, not only mocked active receivers.
    active_config=m.config
    m.config=real_config
    empty_state=m.STATE.parent/'disabled-state';m.STATE=empty_state
    def make_disabled():
        disabled=Flask(__name__);disabled.secret_key='test';disabled.jinja_loader=app.jinja_loader
        disabled.before_request(actor)
        m.register(disabled,login,view,full,lambda:'synthetic',require_csrf)
        return disabled
    assert not m.CONFIG.exists()
    disabled=make_disabled();dc=disabled.test_client()
    assert not any(rule.rule.startswith('/api/payment-schedule/') for rule in disabled.url_map.iter_rules())
    assert dc.get(base,headers=ownerh).status_code==200 and dc.get(base+'?new=1',headers=ownerh).status_code==200
    assert all(dc.post('/api/payment-schedule/'+k,json={}).status_code==404 for k in ('telegram','max'))
    assert not empty_state.exists()
    # Inaccessible/malformed configuration must not break owner UI or open any route.
    def inaccessible():raise PermissionError('synthetic inaccessible config')
    m.config=inaccessible
    disabled=make_disabled();dc=disabled.test_client()
    assert not any(rule.rule.startswith('/api/payment-schedule/') for rule in disabled.url_map.iter_rules())
    assert dc.get(base,headers=ownerh).status_code==200 and not empty_state.exists()
    m.config=lambda:{'telegram':active_config()['telegram']}
    tgonly=make_disabled();tc=tgonly.test_client()
    assert [rule.rule for rule in tgonly.url_map.iter_rules() if rule.rule.startswith('/api/payment-schedule/')]==['/api/payment-schedule/telegram']
    assert tc.post('/api/payment-schedule/max',json={}).status_code==404
    assert tc.post('/api/payment-schedule/telegram',json={}).status_code==403
    m.config=real_config # disabling after restart is also effective in a running worker
    assert tc.post('/api/payment-schedule/telegram',headers=th,json=tg(101)).status_code==404 and not empty_state.exists()
    print('PAYMENT_CONNECTOR_DISABLED=PASS; NO_RECEIVER_RULES; CONFIG_UNREADABLE_UI_READY; SINGLE_SOURCE; DISABLE_LIVE; NO_GET_WRITES',flush=True)
    print('PAYMENT_PRIORITY_URGENCY=PASS; FOUR_RANKS; DUE_BOUNDARIES; MANUAL_URGENT_INDEPENDENT; PAID_EXCLUDED; FILTERS; SORTING; MONTH_TOTALS_UNCHANGED; NO_GET_WRITES',flush=True)
    print('PAYMENT_SCHEDULE_HTTP=PASS; OWNER_VIEW_FULL; CSRF; NO_GET_WRITES; ENCRYPTED_ORIGINALS; GROUP_ALLOWLIST; WEBHOOK_SECRET; REPLAY; CROSS_PLATFORM_FILE_HASH; INVOICE_IDENTITY; MANUAL_ENTRY; MERGE; PARTIAL_PAYMENT; STALE_REVISION; NO_SQL',flush=True)
