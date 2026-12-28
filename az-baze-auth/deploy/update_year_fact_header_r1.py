#!/usr/bin/env python3
"""AZ BAZE: presentation-only arrangement of the right-hand comparison column."""
import fcntl, hashlib, http.client, os, re, shutil, stat, subprocess, tempfile
from pathlib import Path

SITE=Path('/var/www/az-baze.ru/reports')
APP=Path('/opt/az-baze-auth')
BAL=SITE/'doctor-balance.js'
INDEX=SITE/'index.html'
PERIOD=SITE/'period-view.js'
DAILY=SITE/'management-ident-daily.js'
BACKUP=Path('/var/backups/az-baze')
TAG='20261228-year-fact-r1'
UNIT='az-baze-auth.service'

OLD_HEADER = '''    const header=document.createElement('th');header.className='doctor-balance-heading';
    header.innerHTML='Не закрыто<span class="period-months">'+(start?dateLabel(start):'—')+' — '+(end?dateLabel(end):'—')+'</span>';
    header.title='Оплаты минус услуги с выбранного месяца по последний сопоставимый день, по загруженным записям. Плюс — оплат больше, минус — услуг больше.';'''
NEW_HEADER = '''    const header=document.createElement('th');header.className='doctor-balance-heading';
    const showYearFact=head.id==='dateCompareHead';
    const balancePeriod=(start?dateLabel(start):'—')+' — '+(end?dateLabel(end):'—');
    const balanceTitle='Оплаты минус услуги с выбранного месяца по последний сопоставимый день, по загруженным записям. Плюс — оплат больше, минус — услуг больше.';
    if(showYearFact){
      // Same source selection as the existing annual report's "Факт" row.
      // Full available calendar months of the displayed year, NOT the same-day comparison slices.
      const yearNumber=Number(year);
      let fact=null;
      if(Number.isInteger(yearNumber)&&yearNumber>=1000&&yearNumber<=9999&&
         typeof latestMonthlyRecords==='function'&&typeof aggregate==='function'){
        const rows=latestMonthlyRecords(yearNumber,1,12);
        const cashPeriod=window.azManagementIdentDaily?.periodCash?.(rows,yearNumber+'-01-01',yearNumber+'-12-31');
        fact=cashPeriod&&Object.hasOwn(cashPeriod.values,'factTotal')?
          cashPeriod.values.factTotal:aggregate(rows)?.factTotal??null;
      }
      const amount=typeof fact==='number'&&Number.isFinite(fact)?
        new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0}).format(fact)+' ₽':'—';
      header.innerHTML='Факт года<span class="period-months doctor-year-fact-amount">'+escape(amount)+'</span>';
      header.title='Факт за '+yearNumber+' год, по действующему годовому отчёту и последним доступным данным каждого месяца.';
    }else{
      header.innerHTML='Не закрыто<span class="period-months">'+balancePeriod+'</span>';
      header.title=balanceTitle;
    }'''
OLD_GROUP = """      if(row.classList.contains('group-row')||row.classList.contains('sub-row')){if(!balanceOnly)row.cells[0].colSpan+=1;continue}"""
NEW_GROUP = """      if(row.classList.contains('group-row')||row.classList.contains('sub-row')){
        const name=row.cells[0]?.textContent.trim();
        const statusRow=showYearFact&&row.classList.contains('group-row')&&row.classList.contains('group-general')&&name==='Основные показатели';
        const periodRow=showYearFact&&row.classList.contains('sub-row')&&row.classList.contains('sub-general')&&name==='План и выполнение';
        if(statusRow||periodRow){
          let meta=row.querySelector('td.doctor-balance-meta');
          if(!meta&&!balanceOnly){
            // Preserve the original colspan; use the existing final column.
            meta=document.createElement('td');meta.className='doctor-balance-meta';row.appendChild(meta);
          }
          if(meta){meta.textContent=statusRow?'Не закрыто':balancePeriod;meta.title=balanceTitle}
        }else if(!balanceOnly)row.cells[0].colSpan+=1;
        continue;
      }"""
STYLE_OLD=".doctor-balance-value .period-months{display:block;font-size:10px;line-height:14px;white-space:normal}"
STYLE_NEW=STYLE_OLD+".doctor-balance-heading .doctor-year-fact-amount{display:block;font-size:14px!important;font-weight:700;color:inherit;white-space:nowrap;line-height:1.2}.doctor-balance-meta{font-size:11px!important;text-align:center!important;white-space:nowrap;letter-spacing:normal!important;text-transform:none!important;font-weight:600}"
def need(condition,message):
    if not condition:raise RuntimeError(message)
def sha(b):return hashlib.sha256(b).hexdigest()
def patch_balance(raw):
    s=raw.decode('utf-8')
    for old,new in ((OLD_HEADER,NEW_HEADER),(OLD_GROUP,NEW_GROUP),(STYLE_OLD,STYLE_NEW)):
        need(s.count(old)==1,'DOCTOR_BALANCE_ANCHOR_CHANGED')
        s=s.replace(old,new,1)
    return s.encode('utf-8')
SCRIPT=re.compile(r'(?<=src="\./doctor-balance\.js\?v=)[^"&<>]+(?=")')
def patch_index(raw):
    s=raw.decode('utf-8')
    matches=SCRIPT.findall(s)
    need(len(matches)==1,'INDEX_DOCTOR_BALANCE_SCRIPT_CHANGED')
    need(matches[0]!=TAG,'INDEX_ALREADY_VERSIONED')
    return SCRIPT.sub(TAG,s,count=1).encode('utf-8')
def validate_contract(index,period,daily):
    # Fail closed if the live annual "Факт" source is different from the one
    # audited locally. No new calculation or fallback is introduced.
    i=index.decode();p=period.decode();d=daily.decode()
    need('function latestMonthlyRecords(year,startMonth,endMonth)' in i and 'function aggregate(rows)' in i,'ANNUAL_FUNCTIONS_CHANGED')
    need('latestMonthlyRecords(year,def.sm,def.em)' in p and
         'a:aggregate(rows)' in p and
         'periodCash?.(data.rows,from,to)' in p and
         "if(pd.cashPeriod&&Object.hasOwn(pd.cashPeriod.values,key))return pd.cashPeriod.values[key];" in p and
         re.search(r"addMetric\(tbody,'Факт','row-general',pds,a=>a\.factTotal,fmtMoney,true,'factTotal'\)",p) is not None and
         'sm:1,em:12' in p,'ANNUAL_FACT_RENDERER_CHANGED')
    need('function periodCash(rows,from,to)' in d and 'values.factTotal=values.cashTotal' in d,'CASH_SOURCE_CONTRACT_CHANGED')

def read(path):
    s=path.lstat();need(path.resolve()==path and stat.S_ISREG(s.st_mode) and s.st_nlink==1,'UNSAFE_FILE '+str(path))
    return path.read_bytes()
def metadata(path):
    s=path.lstat();return (s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode),{k:os.getxattr(path,k) for k in os.listxattr(path)})
def replace(path,raw,meta):
    uid,gid,mode,attrs=meta
    fd,tmp=tempfile.mkstemp(prefix='.az-year-fact-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),uid,gid);os.fchmod(f.fileno(),mode)
            f.write(raw);f.flush();os.fsync(f.fileno())
        for k,v in attrs.items():os.setxattr(tmp,k,v)
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
        need(metadata(path)==meta,'METADATA_READBACK '+path.name)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def health():
    need(subprocess.check_output(['systemctl','is-active',UNIT],text=True,timeout=10).strip()=='active','SERVICE_NOT_ACTIVE')
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=5)
    try:
        c.request('GET','/health',headers={'Host':'az-baze.ru'})
        need(c.getresponse().status==200,'HEALTH_FAILED')
    finally:c.close()
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(SITE.resolve()==SITE and APP.resolve()==APP and BACKUP.resolve()==BACKUP and BACKUP.is_dir(),'WRONG_PATH')
    with open('/run/lock/az-year-fact-header-r1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        health()
        watched=(PERIOD,DAILY,APP/'report_storage.py',APP/'ident_az_reports.py')
        old={p:read(p) for p in (BAL,INDEX,*watched)}
        for p in (BAL,INDEX,PERIOD,DAILY):print('BASE_SHA256 '+p.name+'='+sha(old[p]),flush=True)
        validate_contract(old[INDEX],old[PERIOD],old[DAILY])
        if SCRIPT.findall(old[INDEX].decode())==[TAG] and all(x in old[BAL].decode() for x in (NEW_HEADER,NEW_GROUP,STYLE_NEW)):
            health();print('AZ_YEAR_FACT_HEADER_R1=ALREADY_INSTALLED; NO_WRITES; SERVICE_ACTIVE',flush=True);return
        new={BAL:patch_balance(old[BAL]),INDEX:patch_index(old[INDEX])}
        for p in new:need(new[p]!=old[p],'EMPTY_PATCH')
        node=shutil.which('node')
        if node:
            subprocess.run([node,'--check','-'],input=new[BAL],check=True,timeout=30)
            print('JAVASCRIPT_SYNTAX=PASS',flush=True)
        else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
        print('AZ_YEAR_FACT_HEADER_PREFLIGHT=PASS; EXISTING_ANNUAL_FACT_CONTRACT; NO_PRODUCTION_WRITES',flush=True)
        backup=Path(tempfile.mkdtemp(prefix='year-fact-header-r1-',dir=BACKUP))
        meta={p:metadata(p) for p in new}
        for p in new:
            target=backup/p.name;target.write_bytes(old[p]);target.chmod(0o600)
            need(read(target)==old[p],'BACKUP_READBACK')
        print('BACKUP='+str(backup),flush=True)
        attempted=[]
        try:
            need(all(read(p)==b for p,b in old.items()),'PREINSTALL_DRIFT')
            for p,b in new.items():
                need(metadata(p)==meta[p],'METADATA_DRIFT')
                attempted.append(p);replace(p,b,meta[p]);need(read(p)==b,'INSTALL_READBACK')
                print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
            need(all(read(p)==old[p] for p in watched),'PROTECTED_FILES_CHANGED')
            health()
            print('AZ_YEAR_FACT_HEADER_R1=PASS; TWO_STATIC_FILES; YEAR_FACT_EXISTING_FORMULA; BALANCE_ROWS_AND_DATE_RANGE_PRESERVED; OTHER_REPORTS_UNCHANGED; NO_DATA_WRITES; NO_SERVICE_RESTART; SERVICE_ACTIVE',flush=True)
        except BaseException:
            for p in reversed(attempted):
                need(read(p) in (old[p],new[p]),'ROLLBACK_DRIFT')
                replace(p,old[p],meta[p]);need(read(p)==old[p],'ROLLBACK_READBACK')
            health();print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
