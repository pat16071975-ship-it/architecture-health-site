"""AZ payment schedule ACL + isolated Telegram configuration. No production grants."""
import os,stat,hashlib,base64,zlib,tempfile,fcntl,subprocess as sp,http.client,time,signal,ast,pwd,grp,sys
from pathlib import Path
R=Path('/opt/az-baze-auth');T=R/'templates';A=R/'app.py';N=R/'payment_schedule.py';P=T/'bookkeeping_schedule.html';F=T/'user_form.html';S=Path('/var/lib/az-baze/payment-schedule-v1');C=Path('/etc/az-baze-payment-schedule/payment-schedule.json');OLD_C=Path('/etc/az-baze/payment-schedule.json');U='az-baze-auth.service';V=R/'venv/bin/python'

def need(ok,why):
    if not ok:raise RuntimeError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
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

SMOKE=zlib.decompress(base64.b64decode('eNrdO+1u29iV//MUtx1ML5nQsiTbSSqB2Cq2nAh1JFeSJxO4BkGRVxbH/FBJyrYSCJiZ7m6x6GAXCxSL/bHTRfcJZrsTdDqzSV5BfoU+Sc+595Ii9WU7SYHFOogl3o9zzz3f5/DY8YZBGJNoHGkkZt6w77hMI0MzHrhOTyMBDJtRrJHPosDXiBNoJIT56FeuE7Mt2DIesuhOPww80h/5VhwEbkQcAfMiNIfJnGtGZ8n4Pj5o5BRB/WrEELrZgwl8tp2QWfybb7PQQIxcM4YTR6Fr9IMQjmZR5AS+gPuZ439mlhPAe44VHwQmbLwTBkGsy1sUDuFTgRsWzPD0/Lh0ohZCFgXuOVPUKg7juoLjRyyMlaIWxaGC21X1joQ7NMce82MjsgbMHrkMKEK8O06f8HWb1BwOC8MxVQvs0oniSFErdwj8RMEotJg+vyhkpg0Xu4wVlS8zIzyY0PlTYOEpgGOhAls14ganjm8gxYBEtkYs0zfOHXZhzO8TU0DJeNlUFPaNODhjvqA+wDJwTKXE8SXGWazESMEKRn6sUJv1SS8Izs4YGzr+6QJ8qup68c6FEw9SWSp0GRLRDMd7nLVBOFZUJGDsDQWZvEKnW+vW89yCWXWTRjHwnla9wm6rud94vGyJFfh957SA4okL48A2x7prej3brNBysXx/o1TeKD2k8qiU+HINMbVehU7/cPWbq3+9+pL85e//jezskOkb+F56WCiVCwjil/7036dfT78mpfQHh66+nL6Z/s/0DZl+Dzumb6c/TL+BsVcVUiLlYlHbKQJRgWAFkOUIiaL0aN8Jo5iqhLkRI1RgBTi5hriH7hXEF4muHJX3eUlj5rLT0PQofGe+2XOZTSvdcMQ0ag3M2HDgkW6UisWdYpFqNGJWyGIY6tK720WNcsbDY6m8tb1z/8HDn1boPWrSu1s7E4165uV6sHMwnwqYyGRjEIDc08oxtWwftMAErWWgUeemC1tPJhN5nQR9AzclHLC0sNKjHx/u7W+UCtu/9AWJkHLhsYCOMHSdRqbHqKBcdn0QD1iY8LfPYmuQQAaboXHMNNfxnBiI+7T2qbHfOKivOFAeAZoAWxdP8tmFOAcUUudWTDEMH7YYhlpF/Ra0Mc7YWAdWAVA+Kph4TPFwEORuvdk1DurNx90ncK3y3VKxvM1/JaAL3KoZLrdk+syoKS9pz4xYYRB7Lq1IszIbyVkWMrNO2RWJgZLy9/Jj0nMD64wAijEoMvl4AkMgrmL04wnwO6vvqWnKo7ByRQ6liTB3P8Mb9hjYcmZI+8/H0baYaB8S84k/F4NAl4sKA4ZEiAqnDCxRDVdStXpaGIGd0l9SFNGXNLjwQRYqJQ1NR79PK2WNopGklS2Q1JELSG9PjgHqiUaRcbQC3ydILPhEvisSRAJAbpebJd2agc9SnLldVvp+Buufcc+HY+kQrrxQ7pra3btnmZX4A4eDDBNxkwr3hMp2saTmFoFYjUKf9P0Exp25mYsUIURYGakVOQHccZURMX2bjI6RTCf8niVtS9tW1XQX3u8mu7J7sg4kyzWnn3j2ArDZExzDRVT9Eajx2AeNjR2LppfdEjDRF3sBik8EqhTDEebIha090z8zwCadImN4xFHoOGhimsDCaGhaTNkFD/K41W7UOyALIRM8V5JvGgXz/YpcfQ4G+ovpW/h8Nf0W/v8A/19P31AVrB+aPIWyyyGDQAB3/Adf9N3VP06/m76Gbd/DZwLj6h/A4H979Vvc6fhWgJKkJN9g7+/Ag6RLJpJkMmhCe+CDJ0yslGBoRTEIEIsYnM6qWogHYXCh1LgbhninHoagGrTziwNc1nNsGyy5BOzlQwUukRpeXEOuaok3nBFey7l+DsPSUS/RaBmW64AtgNgILQcYzUe1Tr3K1WIAxBWaV5F6MqlyPclOCMWZVGMc/HSjK23+xqMg3qgNnY0ON5IbXemLuGuaVD2x+ql5Obcw8TSTbFhicZlC/DRpFnSBoFrAmGEUgT+1ma6DG+YyjAom44zUBi6Hd4/+HZh5vUQ/NOA5AKDhHMCSmwiKLqzfysMdgmOTGEfmOZvHV7PN2NRfTlaAiZOggvgaunhdBg1aX/pZMKagW5F5yr/iEvxEK4vfIZQANURmj4YsPA2D0ZBiCCF28HjBB5sJIXqya7sM83ZgjTBgxMHEs1f6MoYQ9pg2/PPAgZBzaPcRpGUOUfxhYvqfoFRfQID1zfSPoIzf0CSsuJy/Ct5jNLvHaAi0YIbEOMERZAtGbapl7wkRqjN0JIZp6CNuzB8lEE6PCQZDmKbwQ4AtRnrRXmCPOQklJdADLruCRs04Nq0BEgXjp5cJXZEiMAsBNoYB/IAQnBcdxPEwqmxuLomzNum9kSDlMkpOIAqbLJEgumkOnU0ZyG8k7nszDTQ1jKz1+FQpqTeSyGvhJWIaD2agNYio1XfWsHXnYlCbHunJI71LCCDoux2qv889VQgTBdbmwrmaWUCVFZ4CrC7yXUnXA1OV6JiCS4joCWRZwnjIUYjWenJYJBS6jxGXgw4h3VQAIQGXDK5FrYaOrYfCrScHwKPpYZaHoXapjMaAHwHjIgvDCNwOzT5EynLcH3k9EH6c2NkRgXHkQ+AzgNRbkdSDHC6JCJlvJQFhbxwjJtUPIDrAQfwOt2RD1xzPLpSicjNcbsTdNdL0DqwN9ZQ5x8CRk+t5DUQPQge8u5gorxOCZZ4NiwI6vQeHXevdOAxMZFAwMjbq5Lh4AiIxMIHSYJJ0ATkx7Jsc+D0Kn7B3EQ+ekc2dzB2VvpiQVVfuvImDnMGjXJsxqkrkQEF8NziK96iQheWC2aOzjH8RzLXihMEvRDU88s2FX9SDfGtA0wIFjKCjQL5gyEorvAZ1zL+fQIgJXnYIQRlGV9P/mr5CF0Kmb2e+5OqfIDb9HqH4PL2fIa3RM8fH7N0RzgAGpNpWUGm5SzbQPdJctURLjAHWCorFwg5m/vYou6pcFP5pDqvf4z+cCR0Q1Ri8IPWBDKZL0ZfH7DQIx9wLo+cFiiJIPM6SXj4tJU3yGnldpIO0XqWCW8UtqYLHFbjNiTSSiSIuVcKc3UuQsoWV+4jsgUuAaB8kBNlNRMVrwAiGHESSmjgQosdAAqzHoeyIiIOYJGKQAthJWbHwfqbnEcVYBwIS/xTwW2eG5u0PL5wIV3HJc49LXgNccBiYz10Kb/EjHWgkhLsnpPvuXfwU8ssBioUZOZajiSzbknTA6zGLbsvm3jo+bxd/usjnxB2MPOVyOU9nd5+XiJnPTKyqB9Euu41O34gmsQlQY2kAxIOxzA4EQ646ME8nK7MBIQrLycf3qgvacRvPNO8PUj8025K580mW5KAHFnMzavTU9EemSyCQteJUbewR2DqLa4obBaJAhQVvds58rmnBCDjPUWA24TXm28lQTmbR+HBSUzq5iVyVErn6iEDCi9h78hJ+HI41cBLpRUCqhBXFEZjGSwxNyOZhtdTviAxDBkeeMzIAvQDb+IHuktp9UR3NWH2adye/u/r86tdYxZ7+OfUf5fQn6wggqyoUi6uplLWypeusLNz/g3hGrhEATPgikVvS1GMl7ycWHdy7qQ/AW6E87w9pWxpoCWkp2Y7hRqIYzgP0d6yIfLDwEBS49ilazwsztEEXZ3aB9E3X7ZnWmahxhEEUbeCLPJTVjIKfBiQOuOPkSZbjn4KvDG2hA6jvMXdx+1St8qfjNFcHUriOfwakmKXMAo9sQr+4iSfmJwUrGI4VdVJdtUCXqTscnSbvdPKeaSc/bD070MDOcx4M7JYk934wCsGY2GyIdQcgs4yyHBZVSexA7DEC++5bY052aZiCcxYCSxnxAQEwSW7MEsO0iYpRSOu5Ea8nKI4GkZ4GoPU0dONgY30fLDLMgAzqxUy9V9aMRaEHFdRRNWn2Kxk/mw0K4ZtGBVRaEZ8ywMSzU6MDdkQTMl/B31nTJc4RPHmhH0vcS9pMyx/AiW5wQVVNTpa1fIwrb5fOb83myxg6D5zTwWx2OzNbXpjdycxiXG0hW6ws9PuZFffnUXvAJx9sFEsbxa0Zahq+hEsXPZy7XHoGX6YBsdRczHPsFaQ8KJfqLMp5AfYDEkkQBiQ4vhW0uQGNAojANXrB2NnsA9++h5lPYYByp8jYMBtGRZCzWxDDgAArL7QoCMGuSFSoyo9H+iIV8R54YaTZNvxHyjzMH7AcXCpLKs9I5TtCWYe4MWoZPnG0dhaPvx6IvBm+1QQi6YlcC4gP3hcaZ8QMu+3r4L3AeN0rOB7kWA5wDXifo/gWp/ochRM5eXF8/yQnimB9pIBwm4Lzx1xRkdqZdcvBQXjyAtgzswaigpTkkhBMAJSRb/NK7NqAIXBtQ1gFPVOq4sPcHoWJb+RDAB5HOJ7vGFAtizYySe1M91IzJvKZD5yEpkfyADo5NCnByaNPiBMRtAF8XMkQSEvpoiX0AJIrM2pqCQU1STeR3eEDz21vWT3LRBMJ5nqC9U+kVOgC659wPU7vNx9yrM5j+SXXFkIQQ1iNqatPBNHlpmy4O1slKzuZMt2qu6DR/ttgmsNBbCwRiLnJX758vexCK6O4FNek/2J9MDcXd96I3bqeysffRrsS1NekZIK4/zfQRalYp/jvousIc5ma8xgsmUjSgUSJk3FpoKVKJ/mq62KHBcaESJ2NwHfH2OwxDBzMRHErRPDMG8IDhOW98RBQI7YT8YYg3iMSBm4k4sXz7Ctf/pJ9Us29BuYNEyI8E90e+q0Kp9iBU+blVp7T5F/NLuYry/Q0E6Ge62kVuZxy+nymuuerVffN9Ierr6bfY5sXNg6AAk//F/vDrj7njULnBUwP0oOSZr57BHsApv/N3/R9B6u/IqDzYHuufjN9Db//OS0nCwDyuD9g3wC2GExfJ7u+m/4JDsQ+hVd88F+W7/w9mBVYBr/lvrQh7erXa3fMTvoTHPsWHr64+mrpDo/Fg8DWf4yq8+O5FetL/edryvwpw8NgFDOud5ztOeXkVT9tLq/GHHp+TBS4MpzPp2vijBlaQs3x1/q3CTc0M0LQb9pY0F/VVHAT6QESLUn5EeQiO1bauv6HqiJ9Ddj+8eq30z9zHwdy91o8fCscHrjct2l1aSv9yb9m2KKTWxRXVlxkVb8DGAZsYD2sPX+K7Xe13d16p2O0W0fdekc/rHU6VfJJo/7M2GvtHuEKeG62DD709Ag432g1YWj/6ODAeNZudOtVsttp71dJrdlqPn/aOuoYe/Vmo75HVWls2yOfFzawuTO1oRuiFXAUmvi2g3dZa1yPuCn2eKETTbRzjhstBp+htLdidH2baKaRVFRQwJSPDR5668nb7KEZ8vd0KUppj63ows3sSesCnnnGjGRDttErGVtohkwmlnREplO5Lsf5tseFI+ZaBhXeKjjrgsu0QCU73q0PKlPPSABlZVA0Boh25HxnQEqLOWpVbUtPL5Hrr5qHa/pjJeSN3/gLWBDGom14RZGJipweV6M5SA/BVnnPHBbw/b+Bs/gCI3uYfdv2Kftd+qOyJ5quq9jrS2b03pkoky3R4W1+0TPRoDnrB+Aty+oCHTMinGfRR6Thm5aFf0DQ40U6F62eCG0yaumNIgGoBwp1Rvj9yFED6/nBkPnIJ+GsZpUzJwMXFCQ0HYjRDlnoOfyPFWTzXip4ufXydKrmlTm75P+9gK1l27o2+JxZxMg6nTqZyEY3tK0LNIstXcyspthxSqocFeS2ZTTgja+3oi8vzFzT9pKr1MQ3qDuv1KJbAJrr/1rpV5f5HtAzQWms55t9LDeHjFMD8xf+Uo/1+0y4OcxngWi+j4svgvBM2v7bormsN6i4pGdt+3p5m4sVwNg367vdVtvYa3Rqjw7qezJggAChXd+tNz6pt4320UEdhoRjMI6a7XptD9caRw0Dvz+vkk6j+RgGOq2j9i7EDxKYcQD7OazH9a6ILToQ77qjaKDz4u8ylA7bjRasfG4ctR/Xm7vPJUL7ANpo15o/h+97R3XjUeuouVfDpugqeVprHtUOxIau0Wju1Q/r8KvZrZLDWmPPqH+6e3C0V98DKI2Dbr0NWzqtdhdwhr2tZveJ0W11awcduNvuk1rzMa68HdKd3Sf1PSCT8aTbPZQYt541gXg8zMLYKomqcoCrBK7Yfn7Yre8ZcOvHjSagUSWPIXg7NGoHB61nB40OXONZ/dGTVuvnRqe+267Dc7t+eFADuu+2WxDqwffufqv9lP/5h/Gk1nlSJY3mJ63Gbt1oIB2AnCmV4LGNT3WgFtIH6ACj8iJAGCBEHdj6SaMDcSFHt/OLgzwB/goQ2c6j'))
assert sha(SMOKE)=='b68fd0a61964e0f5c96cb0c443b5874d88b5ad8197690a5ec85a03a94b45efa3'
ACL_SMOKE=zlib.decompress(base64.b64decode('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'))
assert sha(ACL_SMOKE)=='c01663104cd166e690c9ee54ecdff0761ee7fa2b7457a9cad624c17557ea9500'
LIVE_ROUTES=zlib.decompress(base64.b64decode('eNqNVG1zmzgQ/s6v0E0/CKcYknM713FKb+xCc8w54AJpr580MshBF0BUEkncm/73W14c10nbqWd2Bu2un3322ZWeobTgCsm2VogqpAuGaKZbWiLF5C3PGOI5qzXXOwvdcV2gRoq8zTQXNfKWKBN1zfqTMp6hrZAbnkO+DagA1DSoapVGlWhr3WNXtO6wrwK0aTWqhUYMQJlEd2xTCHFjG7xqhNRIfS65ZjNLKGMrRYUaqouSb9AYXsPRkIyW7phoj0yMnG0RBHJRlzszp5puqGLWCZXXyjo5ubnrPiZzA8GPb9E+4TcXzytWCbmbY0TrvKdmcsVrpWmdsQOS0nLSZ+w9NmRIrTpxTLzlJZvjIWGoZV8zbeJW8tGL/6xEzlwpMOL1A8hkLilXDMUgFK+YL6WQJk7er8jHOEh98jYKQ/9tGkQheRfFy8Dz/JAEIYmjK4imfpLiSd/TYSBuJ88PFTg/JNrsnmWtZiZex4uLywX63DK5I52AbhTiyblkupX1N9DGI9HdveD76cHkrYbuKtgcorKC5W3JuvWqDOpCzAYzpICayi250ia1W1mSijY2wEoiIV2Zk4lBFWzhsCe03pnS7iJHgju04c5Yarov5YDWsItIdhIPdSZG74CgVTFdiLwLmWZlLxeJb+ELHwS0xuNzrOgtwxZeR8mROytoff29QC6ytmPgvJY8f+O8vmG7N3hEHZdtbEW11diG68peFdiJAyNpD9/qCX/XPbPMb/gfGuo7wY5knfTKgQt6C3dWTkte3ygHaPQaPQlLpkTZduOcgqC6VfiY6UHwkeljRlbnNTKX2nDSJCs5KGAOvGpajbw0K9m1pBXwqOj9vsa9m9mNgMn/aIDPOwTrXwV7/N9Xq9tgAivi4kLrZu449Mt0Q78woDfu/Uj63h56IRlcsp7A7PTMmp3+DjYD+wPslfXi9BTsDGwG9gLsJQwTe0GyWK58j8RXYRpc+tjqSRxhDtUayaHVX/qDtS1bVbipbNnDPmf9ozDu3k97+8V2+lYe4Csbnot3wYXrds8kSMx0tkedPpH6scPuRAdVxx7Xi0+XfpiSVfDBH56bxF0vkuQc+f8ESRqEF2QdRx8Cz4+JF8TwSEXxp3MURuSjv/wriv4GcVY+pHtLEvsLj0ThCuIDQxIk0WqR+h4+kul/8yMv6w=='))
assert sha(LIVE_ROUTES)=='df9c8b0d4645500b03b85f483784206220b11fffe280daebcad776422b115e26'
CONNECTOR=zlib.decompress(base64.b64decode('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'))
assert sha(CONNECTOR)=='492a12d9e82b7ff54d4a10458e7b351e586099928a39a66f3502c79b41713233'

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077);need(R.resolve()==R and T.resolve()==T and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    need(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    lock=os.open('/run/lock/az-payment-schedule-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    old={p:read(p) for p in (A,N,P,F)}
    expected={A:'58eeee0954e6a72eb971745c33e8dae625a15777da6263b41499372b4ad0039c',N:'d9d5150e1d139728d5d35e61bc3ef16e7c67b0134f18e9ce92653a4800b54465',P:'9885ece6e013d244193c613817ed3cfc9e4896b3f6a18a023562e2378a8290cc',F:'f1b248937a2bcc40871492dd7274273f2d402410553716e620168ede168768ae'}
    for p,h in expected.items():need(sha(old[p])==h,'EXACT_BASE_CHANGED '+p.name+' '+sha(old[p]))
    need(not OLD_C.exists() and not OLD_C.is_symlink() and not C.exists() and not C.is_symlink(),'CONNECTOR_ALREADY_CONFIGURED')
    need(S.resolve()==S and S.is_dir(),'STATE_ABSENT')
    new={p:fn(old[p].decode()).encode() for p,fn in ((A,patch_app),(N,patch_module),(P,patch_schedule),(F,patch_user_form))}
    need(sha(new[N])=='24f2f7e1a5af2eefb1692e82655901cc32d3a7bf68fe6930f827146926377b60','MODULE_CANDIDATE_HASH')
    need(sha(new[P])=='ba4520e2acda94f39bea3c4b9cf312e260a2771487f35107a2e85ee603b05583','TEMPLATE_CANDIDATE_HASH')
    need(sha(new[F])=='0033952064c3a98d1690c875df78c22b9e7b8959be8ee0d057f68899e96655c5','USER_FORM_CANDIDATE_HASH')
    protected={p:read(p) for p in (R/'doctor_economics.py',R/'ident_az_reports.py',R/'report_storage.py',R/'bank_bookkeeping.py',R/'bank_ledger.py',T/'bookkeeping_menu.html',T/'bookkeeping_statement.html',T/'cost_workspace.html',T/'base.html',R/'provider_resolution.py',R/'provider_resolution_banner.js',T/'provider_resolution.html')}
    pw=pwd.getpwnam(prop('User'));g=prop('Group');gid=grp.getgrnam(g).gr_gid if g else pw.pw_gid;need(pw.pw_uid!=0,'SERVICE_MUST_RUN_NONROOT')
    identity=dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(pw.pw_name,gid))
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x)
    den=health();paths=('/reports/management/','/reports/provider-links/','/accounting/bookkeeping/payment-schedule/')
    denial={p:status(p) for p in paths};need(all(x in (301,302,303,307,308,401,403) for x in denial.values()),'PROTECTED_BASELINE')
    with tempfile.TemporaryDirectory(prefix='az-payment-acl-test-') as td:
        d=Path(td)
        for p,b in new.items():(d/p.name).write_bytes(b)
        for p in (T/'base.html',T/'bookkeeping_menu.html'):(d/p.name).write_bytes(protected[p])
        for name,data in (('smoke.py',SMOKE),('acl_smoke.py',ACL_SMOKE)):(d/name).write_bytes(data)
        os.chown(d,pw.pw_uid,gid);os.chmod(d,0o700)
        for f in d.iterdir():os.chown(f,pw.pw_uid,gid);os.chmod(f,0o600)
        for name in ('smoke.py','acl_smoke.py'):sp.run([str(V),'-B',str(d/name),str(d)],cwd=d,env={'LANG':'C.UTF-8'},check=True,timeout=120,**identity)
    print('PAYMENT_ACCESS_PRE=PASS; NO_PRODUCTION_WRITES',flush=True)
    backup=Path(tempfile.mkdtemp(prefix='payment-access-r4-',dir='/var/backups/az-baze'))
    for p,b in old.items():
        dest=backup/p.name;dest.write_bytes(b);need(dest.read_bytes()==b,'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    metas={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in old};attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        svc('stop');need(all(read(p)==b for p,b in {**old,**protected}.items()),'LIVE_DRIFT')
        need(not OLD_C.exists() and not C.exists() and not OLD_C.is_symlink() and not C.is_symlink(),'CONFIG_DRIFT')
        for p,b in new.items():attempted.append(p);put(p,b,metas[p]);need(read(p)==b,'INSTALL_READBACK')
        sp.run([str(V),'-B','-c',LIVE_ROUTES.decode()],cwd=R,env=env,check=True,timeout=90,**identity)
        svc('start');health(den)
        need(all(status(p)==code for p,code in denial.items()),'AUTH_DRIFT')
        for source in ('telegram','max'):need(status('/api/payment-schedule/'+source,'POST')==404,'WEBHOOK_MUST_REMAIN_DISABLED')
        need(all(read(p)==b for p,b in {**new,**protected}.items()),'POST_DRIFT')
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_PAYMENT_ACCESS_R4=PASS; RUNTIME_FILES=4; SEPARATE_VIEW_FULL; OWNER_GRANTS_ONLY; NO_GRANTS; CONFIG_PATH_ISOLATED; SERVICE=ACTIVE; ANONYMOUS_DENIED; DATA_CASH_IDENT_SQL_EXISTING_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        try:
            svc('stop')
            for p in reversed(attempted):put(p,old[p],metas[p]);need(read(p)==old[p],'ROLLBACK_CODE')
        finally:svc('start');health(den)
        print('ROLLBACK=PASS',flush=True);raise
    finally:
        os.close(lock)
    # Separate transaction: a Telegram setup error must not roll back ACL.
    if sys.stdin.isatty() and input('Подключить Telegram сейчас? (ДА/нет): ').strip().upper()=='ДА':
        print('START_TELEGRAM_SETUP; PAYMENT_ACCESS_ALREADY_INSTALLED',flush=True)
        namespace={'__name__':'az_payment_connector'}
        exec(compile(CONNECTOR.decode(),'connect_payment_telegram.py','exec'),namespace)
        namespace['APP_SHA']=sha(new[A]);namespace['MODULE_SHA']=sha(new[N])
        try:namespace['main']()
        except namespace['Stop'] as e:print('STOP='+str(e),flush=True);sys.exit(1)
        except (OSError,sp.SubprocessError,http.client.HTTPException,ValueError,TypeError,KeyError,AttributeError,KeyboardInterrupt,EOFError) as e:
            print('STOP='+type(e).__name__,flush=True);sys.exit(1)
    else:print('TELEGRAM_SETUP_DEFERRED',flush=True)

if __name__=='__main__':main()
