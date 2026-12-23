#!/usr/bin/env python3
import re,fcntl,hashlib,http.client,os,stat,subprocess as sp,tempfile,time,shutil
from pathlib import Path
R=Path('/opt/az-baze-auth');SITE=Path('/var/www/az-baze.ru/reports');U='az-baze-auth.service'
import re

def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def sub_once(s,pattern,repl,label):
    s,n=re.subn(pattern,repl,s);need(n==1,'ANCHOR_CHANGED '+label+' count='+str(n));return s

def patch_daily(s):
    # The numerical evidence, date selectors and all API methods are unchanged.
    a=s.index('  function dateStatus(date,manual){');b=s.index('  function visitLegacyDateStatus(date,manual){',a)
    t=s[a:b];need('visitForDate(date)' in t and 'visitLegacyDateStatus(date,manual)' in t,'DATE_STATUS_ANCHOR')
    new='''  function dateStatus(date,manual){
    // Comparison columns already carry their own actual dates and cash status.
    const mode=typeof document!=='undefined'?document.getElementById('dateViewMode')?.value:'single';
    if(mode==='compare'||mode==='monthly')return '';
    if(!validDate(date))return '';
    const notes=[],short=d=>d.slice(8)+'.'+d.slice(5,7);
    const v=visitForDate(date),c=cashForDate(date);
    if(v&&v.date!==date)notes.push(v.date?'Приёмы на '+short(v.date):'Приёмы не подтверждены');
    if(c&&c.date!==date)notes.push(c.date?'Касса на '+short(c.date):'Касса не подтверждена');
    if(c?.cashPartial){const q=cashQuality(c);if(q)notes.push(q.replace(/^На проверке/,'Касса: на проверке'));}
    return notes.join(' · ');
  }
'''
    return s[:a]+new+s[b:]

def patch_period(s):
    # Remove only the status-expression text, retain the actual date and quality expressions that follow it.
    s=sub_once(s,r"<br>\$\{m\.r\?'есть ручные данные':[^{}\n]*?'нет данных'\}",'','DATE_HEADER_SOURCE_TEXT')
    s=once(s,"<br>данных: ${pd.rows.length} из ${pd.expected} мес.",'')
    s=once(s,"${!pd.a&&pd.paidParts.length?'<br>есть выручка врачей':''}",'')
    s=once(s,"${pd.visits?'<br>приёмы: '+pd.visits.dates.length+' мес.':''}",'')
    # Preserve genuine partial cash warning; drop the redundant number of months.
    before="${pd.cashPeriod?'<br>касса: '+pd.cashPeriod.dates.length+' мес.'+(pd.cashPeriod.partial?' · неполная':''):''}"
    if before in s:s=once(s,before,"${pd.cashPeriod?.partial?'<br>Касса неполная':''}")
    else:s=once(s,"${pd.cashPeriod?'<br>касса: '+pd.cashPeriod.dates.length+' мес.':''}",'')
    s=sub_once(s,r"note\.textContent=any\?'[^'\n]*':'[^'\n]*';","note.textContent=any?'':'Нет данных за выбранный период.';",'PERIOD_NOTE')
    s=sub_once(s,r"document\.getElementById\('dateCompareHint'\)\.textContent=[^;\n]*;","document.getElementById('dateCompareHint').textContent='';",'DATE_HINT')
    s=sub_once(s,r"note\.textContent='[^'\n]*';(?=\s*const cols=months\.length\+1;)","note.textContent='';",'DATE_NOTE')
    # Keep only useful context: the name of the affected source, rather than a vague 'on review'.
    s=once(s,"escapeHtml(window.azManagementIdentDaily.cashQuality(m.cash))","escapeHtml(window.azManagementIdentDaily.cashQuality(m.cash).replace(/^На проверке/,'Касса: на проверке'))")
    s=s.replace('<div class="muted">Все ручные показатели — в одном окне</div>','')
    return s

MARK=r'''window.azMarkBilledFreshness=function(cell,date){
  if(!cell)return;
  // The missing-value predicate and the displayed numerical cell are untouched.
  // Only the repeated prose moves into the tooltip.
  cell.querySelector('.az-billed-freshness')?.remove();
  const previous=cell.dataset.azBilledFreshnessLabel;
  if(previous!==undefined&&cell.title===previous)cell.title=cell.dataset.azBilledFreshnessPrevious||'';
  delete cell.dataset.azBilledFreshnessLabel;delete cell.dataset.azBilledFreshnessPrevious;
  const label=window.azBilledFreshness(date);
  if(label){cell.dataset.azBilledFreshnessPrevious=cell.title||'';cell.dataset.azBilledFreshnessLabel=label;cell.title=label;}
};'''
CSS='''<style id="az-management-clean-r1">
#appView > .topbar > div > .muted,#appView > .notice {display:none!important}
#periodSummaryNote:empty,#dateSummaryNote:empty,#dateCompareHint:empty,#status:empty {display:none!important}
</style>'''
def patch_index(s):
    a='window.azMarkBilledFreshness=function(cell,date){';b='\n};'
    p=s.index(a);q=s.index(b,p)+len(b);old=s[p:q];need("note.textContent=label;" in old and "window.azBilledFreshness(date)" in old,'BILLED_TOOLTIP_ANCHOR');s=s[:p]+MARK+s[q:]
    # Empty normal status must not trigger the old manual-record fallback.
    s=sub_once(s,r"window\.azManagementIdentDaily\?\.dateStatus\(date,!!store\[date\]\)\|\|\(store\[date\]\?`[^`]*`:'[^']*'\)","(window.azManagementIdentDaily?.dateStatus(date,!!store[date])??'')",'LOAD_DATE_STATUS')
    a='// Read-only IDENT service amounts are selected by the existing service source projection.'
    s=once(s,a,a+'''
{
  const proof=window.azManagementIdentDaily?.visitForDate?.(r.date);
  for(const key of ['primary','repeat','dentPrimary','dentRepeat','clinicPrimary','clinicRepeat','ppDay','dentPPDay','clinicPPDay']){
    const field=document.querySelector('[data-key="'+key+'"]');if(!field)continue;
    if(field.dataset.azVisitDateLabel!==undefined&&field.title===field.dataset.azVisitDateLabel)field.title=field.dataset.azVisitDatePrevious||'';
    delete field.dataset.azVisitDateLabel;delete field.dataset.azVisitDatePrevious;
    if(proof&&proof.date!==r.date){const label=proof.date?'Приёмы на '+proof.date.slice(8)+'.'+proof.date.slice(5,7):'Приёмы не подтверждены';field.dataset.azVisitDatePrevious=field.title||'';field.dataset.azVisitDateLabel=label;field.title=label;}
  }
}''')
    s=once(s,'</head>',CSS+'\n</head>')
    for n in ('management-ident-daily.js','period-view.js'):
        s=sub_once(s,r'('+re.escape(n)+r'\?v=)[^"\']+',r'\g<1>20261223-management-clean-r1','CACHE_VERSION '+n)
    return s


def sha(b):return hashlib.sha256(b).hexdigest()

def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+p.name);return p.read_bytes()

def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()

def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()

def health(expected=None):
    for _ in range(25):
        try:
            den=tuple(status(p) for p in ('/reports/management/','/api/reports/data','/reports/doctor-economics/','/api/reports/doctor-economics'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in den) and (expected is None or expected==den):return den
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')

def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}

def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-retail-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);df=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(df)
        finally:os.close(df)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    den=health()
    patch={SITE/'management-ident-daily.js':patch_daily,SITE/'period-view.js':patch_period,SITE/'index.html':patch_index}
    expected={SITE/'management-ident-daily.js':'e4b6a652339749d2b99310044a25ccf79e51f47a36f54f6da8420fe0e6e91720',SITE/'period-view.js':'48ebe6b0afc7b760016da3fb67650dcac620ac6b0d286732751fd944c185d1a1',SITE/'index.html':'312c2acaa38869e30e75e4e88e00b3d1bf2ae06ce2add212320c7467c75f5ff9'}
    old={p:read(p) for p in patch}
    for p,b in old.items():need(sha(b)==expected[p],'EXACT_SOURCE_CHANGED '+p.name+' '+sha(b));print('BASE_SHA256 '+p.name+'='+sha(b),flush=True)
    protected={p:read(p) for p in (R/'report_storage.py',R/'ident_az_reports.py',R/'doctor_economics.py',R/'doctor_service_totals.py',R/'provider_resolution.py',R/'finrez.py',R/'attention.py',R/'app.py')}
    need(sha(protected[R/'report_storage.py'])=='a6b8fb297182df8af24c6c0cfa8e44b9ff5a53f3517a3965352f673e75fa99bc','VISIT_BILLING_REVISION_CHANGED')
    new={p:f(old[p].decode()).encode() for p,f in patch.items()}
    daily=new[SITE/'management-ident-daily.js'].decode();period=new[SITE/'period-view.js'].decode();index=new[SITE/'index.html'].decode()
    need('есть ручные данные' not in period and 'insertDirectionBills(tbody,months,false)' in period and 'insertDirectionBills(tbody,pds,true)' in period,'PRESENTATION_CONTRACT')
    # All actual data selectors remain byte-identical; only dateStatus changes in daily JS.
    def without_status(s):
        a=s.index('  function dateStatus(date,manual){');b=s.index('  function visitLegacyDateStatus(date,manual){',a);return s[:a]+s[b:]
    need(without_status(daily)==without_status(old[SITE/'management-ident-daily.js'].decode()),'NUMERIC_JS_CHANGED')
    need('20261223-management-clean-r1' in index and 'az-management-clean-r1' in index,'CACHE_BUST_MISSING')
    # Keep the original persistence/authorization rewrite anchors as-is.
    source=old[SITE/'index.html'].decode()
    for line in source.splitlines():
        if line.startswith(('function saveDate(){','function deleteDate(){','function collectRecord(){','function loadStore(){','function saveStore(','function init(){')):need(line in index,'PERSISTENCE_ANCHOR_CHANGED')
    node=shutil.which('node')
    if node:
        with tempfile.TemporaryDirectory(prefix='az-clean-js-') as name:
            folder=Path(name)
            scripts=[daily,period]+[x for x in re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>',index,re.S) if x.strip()]
            for i,script in enumerate(scripts):q=folder/(str(i)+'.js');q.write_text(script);sp.run([node,'--check',str(q)],check=True,timeout=30)
        print('LIVE_JS_SYNTAX=PASS',flush=True)
    else:print('LOCAL_JS_CHECKS=PASS; NODE_NOT_INSTALLED_ON_HOST; NO_PACKAGE_INSTALL',flush=True)
    print('AZ_MANAGEMENT_CLEAN_PREFLIGHT=PASS; ONLY_PRESENTATION; NUMERIC_API_UNCHANGED; NO_PRODUCTION_WRITES',flush=True)
    if input('Установить компактное оформление без служебных надписей? (ДА/нет): ').strip().casefold()!='да':print('INSTALL_CANCELLED');return
    for p,b in {**old,**protected}.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
    backup=Path(tempfile.mkdtemp(prefix='management-clean-r1-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
    met={p:meta(p) for p in old}
    for p,b in old.items():(backup/p.name).write_bytes(b)
    print('BACKUP='+str(backup),flush=True)
    changed=[]
    try:
        for p,b in new.items():changed.append(p);put(p,b,met[p])
        for p,b in new.items():need(read(p)==b,'VERIFY_ASSET '+p.name)
        for p,b in protected.items():need(read(p)==b,'PROTECTED_FILE_CHANGED '+p.name)
        health(den)
    except BaseException:
        for p in reversed(changed):put(p,old[p],met[p])
        health(den);print('ROLLBACK=PASS',flush=True);raise
    for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
    print('AZ_MANAGEMENT_CLEAN_R1=PASS; THREE_UI_ASSETS; MANUAL_TEXT_REMOVED; BILLED_MISSING_TOOLTIP; ACTUAL_DATES_AND_CASH_WARNINGS_RETAINED; NO_RESTART; FINANCIAL_DATA_ALGORITHMS_RIGHTS_SQL_IDENT_TIMERS_UNCHANGED',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
