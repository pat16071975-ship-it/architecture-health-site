import ast
def need(test,msg):
    if not test:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'EXACT_ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def patch_app(s):
    a='    ("doctor_prosthetics_full", "Протетика — полные права"),'
    s=once(s,a,a+'\n    ("payment_schedule_view", "График оплат — просмотр"),\n    ("payment_schedule_full", "График оплат — полные права"),')
    a='EXPLICIT_PERMISSION_KEYS = '
    s=once(s,a,'PAYMENT_SCHEDULE_PERMISSION_KEYS = {"payment_schedule_view", "payment_schedule_full"}\n'+a)
    n=next(n for n in ast.parse(s).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='EXPLICIT_PERMISSION_KEYS' for t in n.targets))
    expr=ast.get_source_segment(s,n);s=once(s,expr,expr+' | PAYMENT_SCHEDULE_PERMISSION_KEYS')
    sensitive='( {"bank_bookkeeping_view", "bank_bookkeeping_full"} | DOCTOR_COST_PERMISSION_KEYS )'
    need(s.count(sensitive)==5,'SENSITIVE_SCOPE_CHANGED')
    s=s.replace(sensitive,sensitive[:-2]+' | PAYMENT_SCHEDULE_PERMISSION_KEYS )')
    a='def can_open_bookkeeping(user):\n    return can_view_bank(user) or can_view_doctor_cost(user,"payroll") or can_view_doctor_cost(user,"prosthetics")'
    b='''def can_edit_payment_schedule(user):
    return bool(user and (is_owner(user) or "payment_schedule_full" in user_permissions(user)))


def can_view_payment_schedule(user):
    return bool(user and (can_edit_payment_schedule(user) or "payment_schedule_view" in user_permissions(user)))


'''+a+' or can_view_payment_schedule(user)'
    s=once(s,a,b)
    s=once(s,'if is_owner(g.user): items.append(("/accounting/bookkeeping/payment-schedule/","График оплат"))','if can_view_payment_schedule(g.user): items.append(("/accounting/bookkeeping/payment-schedule/","График оплат"))')
    s=once(s,'payment_schedule.register(app, login_required, is_owner, csrf_token, require_csrf)','payment_schedule.register(app, login_required, can_view_payment_schedule, can_edit_payment_schedule, csrf_token, require_csrf)')
    s=once(s,'else (user_permissions(row) - NN_PERMISSION_KEYS - CLINICAL_FILE_PERMISSION_KEYS)','else (user_permissions(row) - NN_PERMISSION_KEYS - CLINICAL_FILE_PERMISSION_KEYS - PAYMENT_SCHEDULE_PERMISSION_KEYS)')
    compile(s,'app.py','exec');return s
def patch_user_form(s):
    s=once(s,"('prosthetics','Протетика'),('clinical'","('prosthetics','Протетика'),('payment','График оплат'),('clinical'")
    s=once(s,"'bank' if key.startswith('bank_bookkeeping_') else","'payment' if key.startswith('payment_schedule_') else 'bank' if key.startswith('bank_bookkeeping_') else")
    s=once(s,"('clinical','bank','payroll','prosthetics')","('clinical','bank','payroll','prosthetics','payment')")
    s=once(s,"('doctor_payroll_view','doctor_prosthetics_view')","('doctor_payroll_view','doctor_prosthetics_view','payment_schedule_view')")
    s=once(s,"Полные права (ввод и изменение данных){% else %}","Полные права (ввод и изменение данных){% elif key == 'payment_schedule_full' %}Полные права{% else %}")
    return s
def patch_module(s):
    s=once(s,"CONFIG=Path('/etc/az-baze/payment-schedule.json')","CONFIG=Path('/etc/az-baze-payment-schedule/payment-schedule.json')")
    s=once(s,'def register(app,login_required,is_owner,csrf_token,require_csrf):','def register(app,login_required,can_view,can_edit,csrf_token,require_csrf):')
    s=once(s,'    def owned():\n        if not is_owner(g.user):abort(403)','    def readable():\n        if not can_view(g.user):abort(403)\n    def writable():\n        if not can_edit(g.user):abort(403)')
    s=once(s,"        s=load();month=month or today()[:7]","        editable=can_edit(g.user)\n        s=load();month=month or today()[:7]")
    s=once(s,"show_form=bool(edit or form or request.args.get('new'))","can_edit=editable,show_form=bool(edit or (editable and (form or request.args.get('new'))))")
    s=once(s,"csrf=csrf_token(),categories=cats","csrf=csrf_token() if editable else '',categories=cats")
    s=once(s,'        owned()\n        try:return page','        readable()\n        try:return page')
    need(s.count('        owned();require_csrf()')==2,'WRITE_ROUTE_SCOPE')
    s=s.replace('        owned();require_csrf()','        writable();require_csrf()')
    s=once(s,"        owned();s=load();r=s['rows'].get(rid)","        readable();s=load();r=s['rows'].get(rid)")
    compile(s,'payment_schedule.py','exec');return s
def patch_schedule(s):
    a='<a class="btn primary" href="{{ url_for(\'bookkeeping_payment_schedule\',month=month,new=1) }}">+ Добавить вручную</a>'
    s=once(s,a,'{% if can_edit %}'+a+'{% else %}<span class="muted">Только просмотр</span>{% endif %}')
    s=once(s,"{% if edit and edit.state=='draft' %}<form","{% if can_edit and edit and edit.state=='draft' %}<form")
    a='<form action="{{ url_for(\'payment_schedule_save\') }}"'
    s=once(s,a,'{% if can_edit %}'+a)
    a='{% if edit.payment_log %}<details>'
    b='''{% endif %}{% else %}{% if edit %}<div class="forms" style="margin-top:7px">
<div>Поставщик<br><strong>{{ edit.supplier or '—' }}</strong></div><div>ИНН<br><strong>{{ edit.inn or '—' }}</strong></div>
<div>Документ<br><strong>{{ edit.number or '—' }}{% if edit.doc_date %} от {{ edit.doc_date }}{% endif %}</strong></div><div>Дата оплаты<br><strong>{{ edit.due or '—' }}</strong></div>
<div>Плательщик<br><strong>{{ edit.payer or '—' }}</strong></div><div>Статья<br><strong>{{ categories.get(edit.category,'Не распределено') }}</strong></div>
<div>Разряд<br>{{ pr_tag(edit) }}</div><div>Срочность<br>{{ due_tag(edit) }}</div>
<div>Сумма<br><strong>{{ money(edit.amount) }}</strong></div><div>Оплачено<br><strong>{{ money(edit.paid) }}</strong></div>
<div>Остаток<br><strong>{{ money(edit.amount-edit.paid) if edit.amount is not none else '—' }}</strong></div>
<div class="full">Комментарий<br>{{ edit.note or '—' }}</div></div>{% endif %}{% endif %}
{% if edit %}'''+a
    # Close the two nested structures (editable history and its containing edit)
    # before the read-only card, then share the payment history block.
    s=once(s,a,b)
    s=once(s,'>Проверить</a>','>{{ "Проверить" if can_edit else "Открыть" }}</a>')
    return s
