#!/usr/bin/env python3
"""AZ BAZE management calendar and year separator; static assets only."""
import fcntl,hashlib,http.client,json,os,re,shutil,stat,subprocess,tempfile
from pathlib import Path
HELPER="  // Calendar selection and header decoration only. All metric getters,\n  // source selection, period boundaries and annual calculations stay in\n  // the existing report renderer.\n  const azCompareNewRange=range=>range==='rolling12'||range==='sameMonthYears';\n  function azCompareCalendar(range,year,month,legacy,firstYear=2025){\n    if(range==='rolling12'){\n      const end=year*12+month-1;\n      return Array.from({length:12},(_,i)=>{\n        const n=end-11+i;return {year:Math.floor(n/12),month:n%12+1};\n      });\n    }\n    if(range==='sameMonthYears'){\n      const first=Math.min(year,Number.isInteger(firstYear)?firstYear:2025);\n      return Array.from({length:year-first+1},(_,i)=>({year:first+i,month}));\n    }\n    return legacy(range,month).map(m=>({year,month:m}));\n  }\n  function azCompareFirstYear(year){\n    const years=Array.from(document.getElementById('year')?.options||[],o=>Number(o.value))\n      .filter(y=>Number.isInteger(y)&&y>=2000&&y<=year);\n    return years.length?Math.min(...years):Math.min(2025,year);\n  }\n  function azCompareDecorate(head,tbody,months,range,year,day,selectedMonth,monthly){\n    // Do not insert a second thead row or change its column count: the\n    // existing sticky-header clone, staff controls, mobile layout and\n    // doctor-balance refresh depend on the original header structure.\n    let style=document.getElementById('az-compare-year-style');\n    if(style)style.textContent='';\n    if(!azCompareNewRange(range))return;\n    const cells=Array.from(head.rows[0]?.cells||[]);\n    if(cells.length<months.length+1)return;\n    const groups=[];\n    months.forEach((m,i)=>{\n      const y=String(m.target).slice(0,4);\n      let g=groups[groups.length-1];\n      if(!g||g.year!==y){g={year:y,start:i,count:0};groups.push(g)}\n      g.count++;\n      const cell=cells[i+1];cell.dataset.azCompareTarget=m.target;\n      const band=document.createElement('span');band.className='az-compare-year-band';\n      band.setAttribute('aria-hidden','true');\n      if(Number(y)===year)band.classList.add('az-compare-year-current');\n      cell.prepend(band);\n    });\n    const boundary=[];\n    groups.forEach((g,i)=>{\n      const middle=g.start+Math.floor((g.count-1)/2)+1;\n      const band=cells[middle].querySelector('.az-compare-year-band');\n      const label=document.createElement('strong');label.textContent=g.year;\n      if(g.count%2===0)label.className='az-compare-year-even';\n      band.appendChild(label);\n      if(i>0){cells[g.start+1].classList.add('az-compare-year-boundary');boundary.push(g.start+2)}\n    });\n    // Existing right-hand year fact/doctor balance cell is not decorated\n    // or replaced. Its heading and value are still managed by doctor-balance.\n    if(!style){style=document.createElement('style');style.id='az-compare-year-style';document.head.appendChild(style)}\n    style.textContent=`\n      #dateCompareHead th:has(.az-compare-year-band),#dateCompareStickyHead th:has(.az-compare-year-band){vertical-align:top!important}\n      .az-compare-year-band{display:block;min-height:22px;line-height:20px;margin:0 0 5px;text-align:center;border-bottom:1px solid #d5cdbf;color:#68756b;font:700 12px/20px Inter,sans-serif;white-space:nowrap;letter-spacing:.03em}\n      .az-compare-year-current{color:#315d47;border-bottom:2px solid #96ad9c}\n      .az-compare-year-band strong{display:block;font:inherit;color:inherit}\n      .az-compare-year-even{transform:translateX(50%)}\n      #dateCompareHead th.az-compare-year-boundary,#dateCompareStickyHead th.az-compare-year-boundary{border-left:3px solid #53695b!important}\n      ${boundary.map(n=>`#dateCompareBody tr:not(.group-row):not(.sub-row)>td:nth-child(${n}):not([colspan]){border-left:3px solid #53695b!important}`).join('\\n')}\n    `;\n    const title=document.getElementById('dateCompareTitle');\n    if(title){\n      const full=monthly||day===new Date(year,selectedMonth,0).getDate();\n      const caption=range==='rolling12'?'последние 12 месяцев':\n        new Intl.DateTimeFormat('ru-RU',{month:'long'}).format(new Date(year,selectedMonth-1,15))+' по годам';\n      title.textContent=(full?'Итоги месяцев':'На '+day+' число')+' · '+caption;\n    }\n  }\n"
"""Verified narrow UI patch; the numeric report renderer remains unchanged."""
import re

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def unique(s,pat,label):
    ms=list(re.finditer(pat,s,re.S));need(len(ms)==1,'ANCHOR_MISMATCH_'+label);return ms[0]

def splice(s,m,new):return s[:m.start()]+new+s[m.end():]

def period(s,helper):
    need('azCompareCalendar' not in s and 'az-compare-year-style' not in s,'ALREADY_PATCHED_PERIOD')
    # Prepend new options inside existing select only; preserve old options,
    # their order and values. The previous default is explicitly removed.
    m=unique(s,r'(<select\b[^>]*\bid=["\']compareRange["\'][^>]*>)(.*?)(</select>)','FILTER')
    old_options=m.group(2)
    opts=re.sub(r'\s+selected(?:\s*=\s*["\']selected["\'])?(?=[\s>])','',old_options)
    need(all(re.search(r'value=["\']'+v+r'["\']',opts) for v in ('ytd','q1','q2','q3','q4','h1','h2','year')),'OLD_FILTER_OPTIONS')
    added='<option value="rolling12" selected>Последние 12 месяцев</option><option value="sameMonthYears">Этот месяц по годам</option>'
    out=splice(s,m,m.group(1)+added+opts+m.group(3))
    # Date comparison function only. A callback-local year uses the year
    # of each column; the outer selected year continues to supply annual fact
    # and end-of-selected-month policy (important for leap years).
    start=unique(out,r'function\s+renderDateComparison\s*\(\s*\)\s*\{','RENDER_FUNCTION').start()
    end=out.find('let dateStickyRaf',start);need(end>start,'RENDER_FUNCTION_END')
    block=out[start:end]
    m=unique(block,r'const\s+months\s*=\s*compareMonths\s*\(\s*range\s*,\s*selectedMonth\s*\)\s*\.map\(\s*month\s*=>\s*\{','MONTH_MAP')
    hdr=unique(block,r'const\s+head\s*=\s*document\.getElementById\(["\']dateCompareHead["\']\)','MONTH_MAP_END')
    need(hdr.start()>m.end(),'MONTH_MAP_SCOPE')
    body=block[m.end():hdr.start()]
    need(re.search(r'monthlyReportColumn\s*\(\s*year\s*,\s*month\s*,\s*store\s*\)',body) and re.search(r'clampDate\s*\(\s*year\s*,\s*month\s*,',body),'DATE_COLUMN_CONTRACT')
    # Keep the existing last-day decision anchored to the user's chosen year
    # instead of the column's year. No changes to the clamp or source getters.
    body=re.sub(r'new Date\(\s*year\s*,\s*selectedMonth\s*,\s*0\s*\)',lambda m:m.group(0).replace('year','azCompareSelectedYear',1),body)
    mapping='const azCompareSelectedYear=year;\n    const months=azCompareCalendar(range,year,selectedMonth,compareMonths,azCompareFirstYear(year)).map(({year,month})=>{'
    block=block[:m.start()]+mapping+body+block[hdr.start():]
    # Preserve the selected year handed to the existing year-fact renderer.
    verify=unique(block,r'window\.azDoctorBalance\.render\(\{head,tbody,columns:months\.map\(.*?\),\s*date\s*,\s*year\s*\}\)','ANNUAL_FACT_CALL')
    q=unique(block,r'queueDateStickyClone\(\);','STICKY_CLONE')
    need(q.start()>verify.end(),'DECORATION_AFTER_BALANCE')
    block=block[:q.start()]+'azCompareDecorate(head,tbody,months,range,year,day,selectedMonth,monthly);\n    '+block[q.start():]
    return out[:start]+helper+'\n'+block+out[end:]

def mobile(s):
    # Only the existing marketing-source comparison consumes the exact same
    # displayed dates in the two new modes. Keep original visibility gates,
    # column count checks, formulas, and the previous modes unchanged.
    a=unique(s,r'function\s+dateSourceColumns\s*\(\s*\)\s*\{','MARKETING_FUNCTION').start()
    b=unique(s,r'function\s+appendComparisonSources\s*\(','MARKETING_FUNCTION_END').start()
    need(b>a,'MARKETING_SCOPE')
    block=s[a:b]
    m=unique(block,r'return\s+comparisonMonths\(\s*range\s*,\s*selectedMonth\s*\)\.map\(','MARKETING_MONTHS')
    added='''if (range === 'rolling12' || range === 'sameMonthYears') {
      const targets = Array.from(document.querySelectorAll('#dateCompareHead th[data-az-compare-target]'), cell => cell.dataset.azCompareTarget);
      if (!targets.length || targets.some(date => !DATE_RE.test(date)) || new Set(targets).size !== targets.length) return [];
      return targets.map(target => cleanSources(store?.[target]?.marketingSources));
    }
    '''
    block=block[:m.start()]+added+block[m.start():]
    return s[:a]+block+s[b:]

def index(s):
    out=s
    for n in ('period-view.js','management-mobile-layout.js'):
        m=unique(out,r'(<script\b[^>]*\bsrc=["\'](?:\./|/reports/)?'+re.escape(n)+r')([^"\']*)(["\'][^>]*>\s*</script>)','CACHE_'+n)
        suffix=m.group(2);need('crossyear=' not in suffix,'ALREADY_VERSIONED')
        out=splice(out,m,m.group(1)+suffix+('&amp;' if suffix else '?')+'crossyear=20270102-r1'+m.group(3))
    return out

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


SITE=Path('/var/www/az-baze.ru/reports')
APP=Path('/opt/az-baze-auth')
BACKUP=Path('/var/backups/az-baze')
UNIT='az-baze-auth.service'
BASE={
    'index.html':'6c0602501d01681ec02776bb64fbda08780992ece61753b42ec1fd8872f18471',
    'period-view.js':'452884b2550f7c339d3558263e16d472b76418b14403ae3a66c1bd1b081a80e7',
    'management-mobile-layout.js':'3c939223a4c6ccafc55a34495b49ea82000c4c1dc34782a1d0dcf1d73d05ba1b',
}
PROTECTED_EXPECTED={
    APP/'report_storage.py':'e0e3288133822bf8a8917f6778dcff004fc144efdd4d4496d17482484a872209',
    SITE/'management-monthly-plan.js':'602817702527fed2b769e9ef21f75fb47b35c40c68f6481e1a349ac5a60ab53c',
    SITE/'management-retail-paid.js':'616173b8c587b3ad975349d6a45b66e51e9191a2f1307b4a96fe169f5f030d6b',
    APP/'retail_report.py':'27b9d3275f85c7a4c9828845a670f257aa7e4477244e2e5fbce86c6b46b72d48',
    APP/'ident_retail.py':'5b3812ce38e43f42e82f6307b41c2f6b51f10a3b37a8bb17eb4aefeaacd8bfd2',
}
WATCH=(*PROTECTED_EXPECTED,SITE/'doctor-balance.js',SITE/'management-ident-daily.js',SITE/'management-lab.js',SITE/'management-staff-layout.js',APP/'ident_az_reports.py',APP/'ident_az_v2.py',APP/'ident_ztl.py',APP/'az_readonly_access.py',APP/'completed_visit_totals.py',APP/'cash_payments.py',APP/'server.py',APP/'app.py')
ORDER=('period-view.js','management-mobile-layout.js','index.html')

def sha(b):return hashlib.sha256(b).hexdigest()

def candidate(old):
    for n,h in BASE.items():need(sha(old[n])==h,'RUNTIME_HASH_CHANGED '+n+' '+sha(old[n]))
    p=old['period-view.js'].decode();m=old['management-mobile-layout.js'].decode();i=old['index.html'].decode()
    result={'period-view.js':period(p,HELPER).encode(),'management-mobile-layout.js':mobile(m).encode(),'index.html':index(i).encode()}
    # Runtime invariant: the entire installed date metric-rendering body,
    # including all source-row renderers and the year-fact call, is identical.
    a=unique(p,r'const\s+head\s*=\s*document\.getElementById\(["\']dateCompareHead["\']\)','VERIFY_METRIC_START').start()
    stop=p.index('queueDateStickyClone();',a);q=result['period-view.js'].decode()
    aa=unique(q,r'const\s+head\s*=\s*document\.getElementById\(["\']dateCompareHead["\']\)','VERIFY_CANDIDATE_START').start()
    bb=q.index('azCompareDecorate(head,tbody,months',aa)
    need(p[a:stop]==q[aa:bb],'METRIC_RENDERER_CHANGED')
    # Original periodic aggregation, calendar source helper, yearly balance,
    # formulas, and monthly-plan/retail code are untouched by this patch.
    for token in ('azManagementMonthlyPlan?.dateValue','azManagementMonthlyPlan?.cashExecution','azManagementRetailPaid?.period','azManagementRetailPaid?.month'):
        need(p.count(token)==q.count(token) and p.count(token)>0,'SOURCE_CONTRACT_CHANGED '+token)
    need('management-monthly-plan.js' in i and 'management-retail-paid.js' in i,'PREVIOUS_FIX_MISSING')
    need(all(result[n]!=old[n] for n in ORDER),'EMPTY_PATCH')
    return result

def verify_watch(watched):
    need(all(read(p)==b for p,b in watched.items()),'PROTECTED_FILE_DRIFT')

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    for d in (SITE,APP,BACKUP):need(d.resolve()==d and d.is_dir(),'WRONG_PATH '+str(d))
    with open('/run/lock/az-management-crossyear-r1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        health()
        watched={p:read(p) for p in WATCH}
        for p,h in PROTECTED_EXPECTED.items():need(sha(watched[p])==h,'PROTECTED_BASE_CHANGED '+p.name)
        balance=watched[SITE/'doctor-balance.js'].decode()
        need('Факт года' in balance and 'latestMonthlyRecords(yearNumber,1,12)' in balance,'ANNUAL_FACT_CONTRACT_CHANGED')
        paths={n:SITE/n for n in ORDER}
        old={n:read(p) for n,p in paths.items()}
        for n,b in old.items():print('BASE_SHA256 '+n+'='+sha(b),flush=True)
        # A repeat command is a read-only recheck of the exact prior patch.
        if b'crossyear=20270102-r1' in old['index.html']:
            for previous in sorted(BACKUP.glob('management-crossyear-r1-*'),reverse=True):
                if previous.is_symlink() or not previous.is_dir():continue
                try:
                    originals={n:read(previous/n) for n in ORDER}
                    expected=candidate(originals)
                except (OSError,RuntimeError,ValueError):continue
                if expected==old:
                    verify_watch(watched);health();print('AZ_MANAGEMENT_CROSSYEAR_R1=ALREADY_INSTALLED; EXACT_FILES; NO_WRITES; NO_RESTART',flush=True);return
            raise RuntimeError('UNKNOWN_INSTALLED_VERSION')
        new=candidate(old)
        node=shutil.which('node')
        if node:
            for n in ('period-view.js','management-mobile-layout.js'):
                subprocess.run([node,'--check','-'],input=new[n],check=True,timeout=30)
            print('JAVASCRIPT_SYNTAX=PASS',flush=True)
        else:print('JAVASCRIPT_SYNTAX=LOCAL_PRETEST; NODE_NOT_INSTALLED_ON_SERVER',flush=True)
        print('AZ_MANAGEMENT_CROSSYEAR_PREFLIGHT=PASS; EXISTING_METRIC_RENDERER_BYTE_IDENTICAL; SELECTED_YEAR_FACT; PREVIOUS_PLAN_RETAIL; THREE_STATIC_FILES; NO_DATA_WRITES',flush=True)
        backup=Path(tempfile.mkdtemp(prefix='management-crossyear-r1-',dir=BACKUP))
        meta={n:metadata(p) for n,p in paths.items()}
        for n,b in old.items():
            target=backup/n;target.write_bytes(b);target.chmod(0o600);need(read(target)==b,'BACKUP_READBACK')
        print('BACKUP='+str(backup),flush=True)
        attempted=[]
        try:
            verify_watch(watched);need(all(read(paths[n])==old[n] and metadata(paths[n])==meta[n] for n in ORDER),'PREINSTALL_DRIFT')
            for n in ORDER:
                p=paths[n];need(read(p)==old[n] and metadata(p)==meta[n],'INSTALL_DRIFT '+n)
                attempted.append(n);replace(p,new[n],meta[n]);need(read(p)==new[n],'INSTALL_READBACK '+n)
                print('RUNTIME_SHA256 '+n+'='+sha(new[n]),flush=True)
            verify_watch(watched);health()
            print('AZ_MANAGEMENT_CROSSYEAR_R1=PASS; ROLLING_12_DEFAULT; SAME_MONTH_BY_YEARS; YEAR_BANDS_AND_BORDER; OLD_FILTERS_AND_METRIC_RENDERER_UNCHANGED; YEAR_FACT_FORMULA_UNCHANGED; PLAN_RETAIL_RIGHTS_UNCHANGED; PROTECTED_FILES='+str(len(watched))+'; NO_DATA_WRITES; NO_SERVICE_RESTART; SERVICE_ACTIVE; BROWSER_VISUAL_NOT_RUN',flush=True)
        except BaseException:
            for n in reversed(attempted):
                p=paths[n];need(read(p) in (old[n],new[n]),'ROLLBACK_DRIFT '+n);replace(p,old[n],meta[n]);need(read(p)==old[n],'ROLLBACK_READBACK '+n)
            verify_watch(watched);health();print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
