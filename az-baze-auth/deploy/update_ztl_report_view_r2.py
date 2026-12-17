# AZ BAZE ZTL report UI R2: two static files, exact source guards.
# Only after owner authorization. No receiver, SQL, rights, cash, services or order-count changes.
import hashlib,os,pwd,grp,subprocess as sp,stat,tempfile,time,http.client,sys,json,signal,fcntl,shutil
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python';SITE=Path('/var/www/az-baze.ru/reports')
S=R/'report_storage.py';M=SITE/'management-lab.js';P=SITE/'period-view.js';I=SITE/'index.html';Z=R/'ident_ztl.py'
# Known live Q08 consumer + exact additive ZTL receiver hook.
OLD_STORAGE='02370196cf443501a66d848e11b685cfc99d2181'
HOOK=b'    import ident_ztl\n    ident_ztl.register(app)\n'
ANCHOR=b'    ident_az_v2.register(app, refresh_lookup=lambda store, now: ident_az_refresh.machine_request(db(), store.reg.source, now))\n'
EXPECTED={P:'67076317d198c93085bd27b4bbd988123301625e',M:'2554f71a393af68d76393450a58ac11545a29140',I:'4fd2d24943b36021c27353b552c6d27bbbe3f517'}
PROTECTED={R/'ident_az_reports.py':'936f84116c5f64e3fdef3281fc4ae8e640ed9e3b',R/'finrez.py':'76b7ef955ea98c10555808f1e88e000c6961c64a',R/'report_view_cache.py':'eb4dfa19fa39d91cadea5a91d16599a15d72cb82'}
ZSHA='10699ec67e9abadb04b96e8336306654839422255ccc984811d12bb9528e4dca'
def req(ok,msg):
    if not ok:raise RuntimeError(msg)
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
def read(p):
    st=p.lstat();req(p.resolve()==p and stat.S_ISREG(st.st_mode) and st.st_nlink==1,'UNSAFE_FILE '+str(p));return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(denied=None):
    for _ in range(25):
        try:
            h=status('/health');a=(status('/reports/management/'),status('/api/reports/data'),status('/api/ident-bridge/v2/ztl/status'))
            if h==200 and all(x in (301,302,303,307,308,400,401,403) for x in a) and (denied is None or a==denied):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')
def procenv():
    pid=int(prop('MainPID'));req(pid>0,'SERVICE_PID');env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in x);u=prop('User');pw=pwd.getpwnam(u);gid=grp.getgrnam(prop('Group')).gr_gid if prop('Group') else pw.pw_gid;return env,pw.pw_uid,gid,os.getgrouplist(u,gid)
def replace(p,raw,meta):
    st,attrs=meta;fd,t=tempfile.mkstemp(prefix='.azztl-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(raw);f.flush();os.fsync(f.fileno())
        for k,val in attrs.items():os.setxattr(t,k,val)
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)

OLD_SECTION=b"  function addLaboratoryRows(tbody,bounds,cols){\n    const model=window.azManagementLab;\n    const values=bounds.map(b=>({a:model.view(b.from,b.to,b.calendar===true),bounds:b}));\n    function metric(label,cls,key,fmt,important=false){\n      const row=addMetric(tbody,label,cls,values,a=>a[key],fmt,important,'lab'+key);\n      row.dataset.managementLab=key;\n      values.forEach((pd,i)=>row.cells[i+1].title=model.title(key,pd.a,pd.bounds.from,pd.bounds.to));\n      return row;\n    }\n    addGroup(tbody,'\xd0\x9b\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd1\x8f','group-lab',cols);\n    addSub(tbody,'\xd0\x9e\xd0\xb1\xd1\x8a\xd1\x91\xd0\xbc','sub-lab-volume',cols);\n    const ordersRow=metric('\xd0\x9a\xd0\xbe\xd0\xbb\xd0\xb8\xd1\x87\xd0\xb5\xd1\x81\xd1\x82\xd0\xb2\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xba\xd0\xb0\xd0\xb7\xd0\xbe\xd0\xb2','row-lab-volume','orders',fmtCount);\n    const orderCaption=document.createElement('span');orderCaption.className='az-lab-comparison-label';orderCaption.textContent='\xd0\x9f\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xb3\xd1\x80\xd1\x83\xd0\xb6\xd0\xb5\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xbc \xd0\xb4\xd0\xb0\xd1\x82\xd0\xb0\xd0\xbc';ordersRow.cells[0].appendChild(orderCaption);\n    addSub(tbody,'\xd0\x92\xd1\x8b\xd1\x80\xd1\x83\xd1\x87\xd0\xba\xd0\xb0 \xd0\xb8 \xd1\x8d\xd0\xba\xd0\xbe\xd0\xbd\xd0\xbe\xd0\xbc\xd0\xb8\xd0\xba\xd0\xb0','sub-lab-money',cols);\n    const row=metric('\xd0\x92\xd1\x8b\xd1\x80\xd1\x83\xd1\x87\xd0\xba\xd0\xb0 \xd0\xbb\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd0\xb8','row-lab-money','paid',model.fmtPaid,true);\n    row.classList.add('az-lab-comparison-row');\n    const caption=document.createElement('span');caption.className='az-lab-comparison-label';caption.textContent='\xd0\x9e\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b / \xd0\xa3\xd1\x81\xd0\xbb\xd1\x83\xd0\xb3\xd0\xb8 \xd0\xbf\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xb3\xd1\x80\xd1\x83\xd0\xb6\xd0\xb5\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xbc \xd0\xb4\xd0\xb0\xd1\x82\xd0\xb0\xd0\xbc';row.cells[0].appendChild(caption);\n    values.forEach((pd,i)=>{\n      const cell=row.cells[i+1],top=document.createElement('span'),bottom=document.createElement('span');\n      top.className='az-lab-comparison-line az-lab-paid';top.innerHTML=cell.innerHTML;\n      top.title=model.title('paid',pd.a,pd.bounds.from,pd.bounds.to);\n      const coverage=model.paidCaption(pd.a);\n      if(coverage){const span=document.createElement('span');span.className='az-lab-comparison-label';span.textContent=coverage;top.appendChild(span);}\n      if(model.partialPaid(pd.a)){\n        top.textContent=fmtMoney(model.paidDisplay(pd.a));\n        // The numeric cell has exactly two lines, just like a full payment.\n        // Keep evidence limitations in the existing tooltip, not its width.\n      }\n      bottom.className='az-lab-comparison-line az-lab-services';\n      bottom.textContent=fmtMoney(pd.a.services);bottom.title=model.title('services',pd.a,pd.bounds.from,pd.bounds.to);\n      cell.replaceChildren(top,bottom);\n    });\n    metric('\xd0\x9e\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b \xd0\xbf\xd0\xb0\xd1\x86\xd0\xb8\xd0\xb5\xd0\xbd\xd1\x82\xd0\xbe\xd0\xb2','row-lab-money','patientPaid',model.fmtPaid);\n    metric('\xd0\x9a\xd0\xbe\xd1\x80\xd0\xbf\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xb8\xd0\xb2\xd0\xbd\xd1\x8b\xd0\xb5 \xd0\xbe\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b','row-lab-money','corporatePaid',model.fmtPaid);\n    metric('\xd0\xa1\xd1\x80\xd0\xb5\xd0\xb4\xd0\xbd\xd0\xb8\xd0\xb9 \xd1\x87\xd0\xb5\xd0\xba \xd0\xbb\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd0\xb8','row-lab-money','avg',fmtMoney);\n  }\n\n"
NEW_SECTION=b"  function addLaboratoryRows(tbody,bounds,cols){\n    const model=window.azManagementLab;\n    const values=bounds.map(b=>{\n      const a=model.view(b.from,b.to,b.calendar===true);\n      // The exact-date calculation remains unchanged. When the source has\n      // only a calendar month total, render it as separately dated evidence.\n      // Never use that amount in an exact-date calculation or heat comparison.\n      const sameMonth=b.from.slice(0,7)===b.to.slice(0,7)&&b.from.slice(8)==='01';\n      const latest=!b.calendar&&sameMonth&&a.paidSource!=='ztl_paid_period_v1'\n        ?model.view(b.from,b.to,true):null;\n      const fallback=latest?.paidSource==='ztl_paid_period_v1'&&latest.paidTo!==b.to;\n      return {a,bounds:b,payment:fallback?latest:a,fallback:!!fallback};\n    });\n    const paymentKeys=new Set(['paid','patientPaid','corporatePaid']);\n    const actualDay=d=>d.slice(8,10)+'.'+d.slice(5,7);\n    function paymentCaption(pd){\n      const p=pd.payment;\n      if(p.paidSource!=='ztl_paid_period_v1')return '';\n      if(pd.fallback)return '\xd0\xa4\xd0\xb0\xd0\xba\xd1\x82 '+actualDay(p.paidFrom)+'\xe2\x80\x93'+actualDay(p.paidTo);\n      return model.paidCaption(p);\n    }\n    function appendCaption(cell,caption){\n      if(!caption)return;\n      const span=document.createElement('span');span.className='az-lab-comparison-label';\n      span.textContent=caption;cell.appendChild(span);\n    }\n    function metric(label,cls,key,fmt,important=false){\n      const isPayment=paymentKeys.has(key);\n      const row=addMetric(tbody,label,cls,values,(a,_rows,pd)=>{\n        if(pd.fallback&&(isPayment||key==='avg'))return null;\n        return a[key];\n      },fmt,important,'lab'+key);\n      row.dataset.managementLab=key;\n      values.forEach((pd,i)=>{\n        const cell=row.cells[i+1];\n        const shown=isPayment?pd.payment:pd.a;\n        cell.title=model.title(key,shown,pd.bounds.from,pd.bounds.to);\n        if(pd.fallback&&isPayment){\n          cell.textContent=fmt(shown[key]);\n          cell.style.removeProperty('background');\n          cell.title+=' \xd0\xa1\xd1\x80\xd0\xb5\xd0\xb7 \xd0\xbd\xd0\xb0 \xd0\xb2\xd1\x8b\xd0\xb1\xd1\x80\xd0\xb0\xd0\xbd\xd0\xbd\xd1\x83\xd1\x8e \xd0\xb4\xd0\xb0\xd1\x82\xd1\x83 \xd0\xbe\xd1\x82\xd1\x81\xd1\x83\xd1\x82\xd1\x81\xd1\x82\xd0\xb2\xd1\x83\xd0\xb5\xd1\x82; \xd0\xbf\xd0\xbe\xd0\xba\xd0\xb0\xd0\xb7\xd0\xb0\xd0\xbd \xd0\xbe\xd1\x82\xd0\xb4\xd0\xb5\xd0\xbb\xd1\x8c\xd0\xbd\xd1\x8b\xd0\xb9 \xd1\x84\xd0\xb0\xd0\xba\xd1\x82\xd0\xb8\xd1\x87\xd0\xb5\xd1\x81\xd0\xba\xd0\xb8\xd0\xb9 \xd0\xbf\xd0\xb5\xd1\x80\xd0\xb8\xd0\xbe\xd0\xb4, \xd0\xbd\xd0\xb5 \xd1\x81\xd1\x80\xd0\xb0\xd0\xb2\xd0\xbd\xd0\xb8\xd0\xb2\xd0\xb0\xd0\xb5\xd1\x82\xd1\x81\xd1\x8f \xd0\xbf\xd0\xbe \xd0\xb2\xd1\x8b\xd0\xb1\xd1\x80\xd0\xb0\xd0\xbd\xd0\xbd\xd0\xbe\xd0\xbc\xd1\x83 \xd1\x87\xd0\xb8\xd1\x81\xd0\xbb\xd1\x83.';\n        }\n        if(pd.fallback&&key==='avg'){\n          cell.title='\xd0\xa1\xd1\x80\xd0\xb5\xd0\xb4\xd0\xbd\xd0\xb8\xd0\xb9 \xd1\x87\xd0\xb5\xd0\xba \xd0\xbd\xd0\xb0 \xd0\xb2\xd1\x8b\xd0\xb1\xd1\x80\xd0\xb0\xd0\xbd\xd0\xbd\xd1\x83\xd1\x8e \xd0\xb4\xd0\xb0\xd1\x82\xd1\x83 \xd0\xbd\xd0\xb5 \xd1\x80\xd0\xb0\xd1\x81\xd1\x81\xd1\x87\xd0\xb8\xd1\x82\xd0\xb0\xd0\xbd: \xd0\xbf\xd0\xb5\xd1\x80\xd0\xb8\xd0\xbe\xd0\xb4\xd1\x8b \xd0\xb0\xd0\xb2\xd1\x82\xd0\xbe\xd0\xbc\xd0\xb0\xd1\x82\xd0\xb8\xd1\x87\xd0\xb5\xd1\x81\xd0\xba\xd0\xb8\xd1\x85 \xd0\xbe\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82 \xd0\xb8 \xd0\xb7\xd0\xb0\xd0\xba\xd0\xb0\xd0\xb7\xd0\xbe\xd0\xb2 \xd0\xbd\xd0\xb5 \xd1\x81\xd0\xbe\xd0\xb2\xd0\xbf\xd0\xb0\xd0\xb4\xd0\xb0\xd1\x8e\xd1\x82.';\n          cell.style.removeProperty('background');\n        }\n        if(isPayment&&key!=='paid')appendCaption(cell,paymentCaption(pd));\n      });\n      return row;\n    }\n    addGroup(tbody,'\xd0\x9b\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd1\x8f','group-lab',cols);\n    addSub(tbody,'\xd0\x9e\xd0\xb1\xd1\x8a\xd1\x91\xd0\xbc','sub-lab-volume',cols);\n    const ordersRow=metric('\xd0\x9a\xd0\xbe\xd0\xbb\xd0\xb8\xd1\x87\xd0\xb5\xd1\x81\xd1\x82\xd0\xb2\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xba\xd0\xb0\xd0\xb7\xd0\xbe\xd0\xb2','row-lab-volume','orders',fmtCount);\n    appendCaption(ordersRow.cells[0],'\xd0\x9f\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xb3\xd1\x80\xd1\x83\xd0\xb6\xd0\xb5\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xbc \xd0\xb4\xd0\xb0\xd1\x82\xd0\xb0\xd0\xbc');\n    addSub(tbody,'\xd0\x92\xd1\x8b\xd1\x80\xd1\x83\xd1\x87\xd0\xba\xd0\xb0 \xd0\xb8 \xd1\x8d\xd0\xba\xd0\xbe\xd0\xbd\xd0\xbe\xd0\xbc\xd0\xb8\xd0\xba\xd0\xb0','sub-lab-money',cols);\n    const row=metric('\xd0\x92\xd1\x8b\xd1\x80\xd1\x83\xd1\x87\xd0\xba\xd0\xb0 \xd0\xbb\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd0\xb8','row-lab-money','paid',model.fmtPaid,true);\n    row.classList.add('az-lab-comparison-row');\n    appendCaption(row.cells[0],values.some(pd=>pd.fallback)\n      ?'\xd0\x9e\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b \xe2\x80\x94 \xd1\x84\xd0\xb0\xd0\xba\xd1\x82 \xd0\xb7\xd0\xb0 \xd0\xbf\xd0\xbe\xd0\xb4\xd0\xbf\xd0\xb8\xd1\x81\xd0\xb0\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xb9 \xd0\xbf\xd0\xb5\xd1\x80\xd0\xb8\xd0\xbe\xd0\xb4 / \xd1\x83\xd1\x81\xd0\xbb\xd1\x83\xd0\xb3\xd0\xb8 \xd0\xbd\xd0\xb0 \xd0\xb2\xd1\x8b\xd0\xb1\xd1\x80\xd0\xb0\xd0\xbd\xd0\xbd\xd1\x83\xd1\x8e \xd0\xb4\xd0\xb0\xd1\x82\xd1\x83'\n      :'\xd0\x9e\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b / \xd0\xa3\xd1\x81\xd0\xbb\xd1\x83\xd0\xb3\xd0\xb8 \xd0\xbf\xd0\xbe \xd0\xb7\xd0\xb0\xd0\xb3\xd1\x80\xd1\x83\xd0\xb6\xd0\xb5\xd0\xbd\xd0\xbd\xd1\x8b\xd0\xbc \xd0\xb4\xd0\xb0\xd1\x82\xd0\xb0\xd0\xbc');\n    values.forEach((pd,i)=>{\n      const cell=row.cells[i+1],top=document.createElement('span'),bottom=document.createElement('span');\n      top.className='az-lab-comparison-line az-lab-paid';top.innerHTML=cell.innerHTML;top.title=cell.title;\n      if(model.partialPaid(pd.payment))top.textContent=fmtMoney(model.paidDisplay(pd.payment));\n      appendCaption(top,paymentCaption(pd));\n      bottom.className='az-lab-comparison-line az-lab-services';\n      bottom.textContent=fmtMoney(pd.a.services);bottom.title=model.title('services',pd.a,pd.bounds.from,pd.bounds.to);\n      cell.replaceChildren(top,bottom);\n    });\n    metric('\xd0\x9e\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b \xd0\xbf\xd0\xb0\xd1\x86\xd0\xb8\xd0\xb5\xd0\xbd\xd1\x82\xd0\xbe\xd0\xb2','row-lab-money','patientPaid',model.fmtPaid);\n    metric('\xd0\x9a\xd0\xbe\xd1\x80\xd0\xbf\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xb8\xd0\xb2\xd0\xbd\xd1\x8b\xd0\xb5 \xd0\xbe\xd0\xbf\xd0\xbb\xd0\xb0\xd1\x82\xd1\x8b','row-lab-money','corporatePaid',model.fmtPaid);\n    metric('\xd0\xa1\xd1\x80\xd0\xb5\xd0\xb4\xd0\xbd\xd0\xb8\xd0\xb9 \xd1\x87\xd0\xb5\xd0\xba \xd0\xbb\xd0\xb0\xd0\xb1\xd0\xbe\xd1\x80\xd0\xb0\xd1\x82\xd0\xbe\xd1\x80\xd0\xb8\xd0\xb8','row-lab-money','avg',fmtMoney);\n  }\n\n"
CHECK="import json\nfrom decimal import Decimal\nfrom datetime import date,timedelta\nfrom pathlib import Path\nimport ident_ztl as z,report_storage as s\ndef need(ok,msg):\n    if not ok: raise RuntimeError(msg)\nx=z.read_latest();need(x is not None and x['dataset']=='ztl_paid_period_v1','SOURCE_UNAVAILABLE')\noriginal=z.read_latest;z.read_latest=lambda:x\ntry: out=s._automatic_ztl_paid_periods([])\nfinally: z.read_latest=original\nneed(len(out)==len(x['months']) and len(out)>=91,'SOURCE_MONTHS')\nfor row,source in zip(out,x['months']):\n    need(row['source']=='ztl_paid_period_v1' and row['from']==source['period_from'] and row['to']==(date.fromisoformat(source['period_to_exclusive'])-timedelta(days=1)).isoformat(),'PERIOD')\n    for k,j in (('paid','combined_paid'),('patientPaid','patient_paid'),('corporatePaid','corporate_paid')):\n        v=source[j];need(row[k] is None if v is None else Decimal(str(row[k]))==Decimal(v),'AMOUNT '+k)\nprint('ZTL_READ_ONLY_SOURCE=PASS; SEQUENCE='+str(x['sequence'])+'; MONTHS='+str(len(out))+'; COVERAGE='+x['coverage'],flush=True)\nprint('ZTL_LATEST='+json.dumps(out[-1],ensure_ascii=False),flush=True)\n"

def check_source():
    env,uid,gid,groups=procenv()
    req(uid!=0,'SERVICE_NONROOT')
    sp.run([str(V),'-B','-c',CHECK],cwd=R,env=env,user=uid,group=gid,extra_groups=groups,check=True,timeout=60)
def main():
    req(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    req(R.resolve()==R and SITE.resolve()==SITE and prop('WorkingDirectory')==str(R) and V.is_file(),'APP_ROOT')
    req(prop('ActiveState')=='active','SERVICE_NOT_ACTIVE')
    denied=health()
    old={p:read(p) for p in (P,I,M,S,Z)}
    req(blob(old[P])=='0cd4a0608a20b554f39a5208ecb4b7f17ec89aa2','PERIOD_BASE_CHANGED '+blob(old[P]))
    req(hashlib.sha256(old[I]).hexdigest()=='6274e2c8a0001bef2c1c2082213f2614bf57df32bcad117755cebf80d105014b','INDEX_BASE_CHANGED')
    req(blob(old[M])=='55317b702d44ac21bb65977eb03a16fcb3b4baa0','MODEL_BASE_CHANGED')
    req(blob(old[S])=='e2ac1bb3dc4502d20164a6a8a412ee5f7a22cebc','STORAGE_BASE_CHANGED '+blob(old[S]))
    req(hashlib.sha256(old[Z]).hexdigest()==ZSHA,'IDENT_ZTL_BASE_CHANGED')
    marker=b'period-view.js?v=20261125-lab-fix-1'
    req(old[P].count(OLD_SECTION)==1 and old[P].count(b'getter(pd.a,pd.rows,pd)')==1,'RENDERER_ANCHOR_CHANGED')
    req(old[I].count(marker)==1,'CACHE_ANCHOR_CHANGED')
    new={P:old[P].replace(OLD_SECTION,NEW_SECTION,1),I:old[I].replace(marker,b'period-view.js?v=20261217-ztl-r2',1)}
    req(new[P].replace(NEW_SECTION,OLD_SECTION,1)==old[P],'DIFF_SCOPE')
    req(all(new[p]!=old[p] for p in new),'EMPTY_PATCH')
    for p,b in new.items():print('CANDIDATE '+p.name+' '+blob(b),flush=True)
    node=shutil.which('node')
    if node:sp.run([node,'--check','-'],input=new[P],check=True,timeout=30)
    check_source()
    req(all(read(p)==b for p,b in old.items()),'PRE_DRIFT')
    parent=Path('/var/backups/az-baze');req(parent.is_dir() and parent.resolve()==parent,'BACKUP_ROOT')
    backup=Path(tempfile.mkdtemp(prefix='ztl-report-view-r2-',dir=parent))
    meta={p:(p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}) for p in new}
    for p in new:
        t=backup/p.name;t.write_bytes(old[p]);t.chmod(0o600);req(t.read_bytes()==old[p],'BACKUP_VERIFY')
    print('BACKUP='+str(backup),flush=True)
    attempted=[]
    def interrupt(*args):raise RuntimeError('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        # The existing report route reads HTML on every request.
        # Install JS first, then its cache-busted reference. No service restart.
        req(all(read(p)==b for p,b in old.items()),'LIVE_DRIFT')
        for p,b in new.items():
            attempted.append(p);replace(p,b,meta[p]);req(read(p)==b,'INSTALL_READBACK '+p.name)
        health(denied);check_source()
        req(all(read(p)==new.get(p,b) for p,b in old.items()),'DEPENDENCY_OR_TARGET_DRIFT')
        print('AZ_ZTL_REPORT_VIEW_R2=PASS; RUNTIME_FILES=2; ACTUAL_PERIOD_LABELS; EXACT_DATE_CALC_UNCHANGED; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_CASH_SQL_RIGHTS=UNCHANGED',flush=True)
    except BaseException:
        for p in reversed(attempted):replace(p,old[p],meta[p]);req(read(p)==old[p],'ROLLBACK_READBACK '+p.name)
        health(denied);print('ROLLBACK=PASS',flush=True);raise
if __name__=='__main__':
    os.umask(0o077)
    lock=os.open('/run/lock/az-ztl-report-consumer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    main()
