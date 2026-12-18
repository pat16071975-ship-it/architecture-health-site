# This runs as the actual service identity, with production DB connections
# forbidden. The app must mount the manual UI but not either webhook.
import sqlite3,os
from pathlib import Path
real=sqlite3.connect
def readonly(database,*args,**kwargs):
    if database!=':memory:' and not (isinstance(database,str) and database.startswith('file:') and kwargs.get('uri') and '?mode=ro' in database):raise RuntimeError('SQL_WRITE_CONNECTION_FORBIDDEN_IN_ROUTE_TEST')
    connection=real(database,*args,**kwargs);connection.execute('PRAGMA query_only=ON');return connection
sqlite3.connect=readonly
import app,payment_schedule as m
a=app.app
routes=list(a.url_map.iter_rules())
assert not any(r.rule.startswith('/api/payment-schedule/') for r in routes)
for rule,method in ((m.BASE,'GET'),(m.BASE+'save','POST'),(m.BASE+'change','POST'),(m.BASE+'document/<rid>/<key>','GET')):
    assert sum(r.rule==rule and method in r.methods for r in routes)==1,(rule,method)
for rule in ('/reports/provider-links/','/api/reports/provider-resolution-status'):
    assert any(r.rule==rule for r in routes),rule
c=a.test_client()
for name in ('telegram','max'):
    x=c.post('/api/payment-schedule/'+name,json={},base_url='http://az-baze.ru')
    assert x.status_code in (301,302,303,307,308,400,401,403,404,405),('DISABLED_RUNTIME',name,x.status_code)
    print('DISABLED_RUNTIME',name,x.status_code,flush=True)
assert c.get(m.BASE,base_url='http://az-baze.ru').status_code in (301,302,303,307,308,401,403)
assert m.CONFIG==Path('/etc/az-baze-payment-schedule/payment-schedule.json')
print('PAYMENT_LIVE_ROUTES=PASS; EXISTING_PROVIDER_DIRECTORY; NO_WEBHOOK_RULES; DB_READ_ONLY; CONFIG_ISOLATED',flush=True)
