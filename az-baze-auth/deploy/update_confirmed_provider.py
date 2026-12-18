#!/usr/bin/env python3
"""One owner-approved AZ BAZE provider classification. No IDENT source writes."""
import contextlib, fcntl, grp, hashlib, http.client, json, os, pwd, re, sqlite3, stat, subprocess, sys, tempfile, time
from pathlib import Path
from datetime import datetime, timezone, date, timedelta
from decimal import Decimal
ROOT=Path('/opt/az-baze-auth')
UNIT='az-baze-auth.service'
COLS=('source_name','display_name','direction','source_filename','first_seen_at','last_seen_at','confirmed_by','confirmed_at')
KEYS=('medicine','dent','structure')

def need(ok,msg):
    if not ok: raise RuntimeError(msg)

def norm(s): return ' '.join(str(s or '').casefold().split()).replace('ё','е')
def short(name):
    p=name.split();return p[0]+' '+ ' '.join(x[0]+'.' for x in p[1:])

def selection(rows, maps, ignored, links, pid, name, direction):
    names={norm(name),norm(short(name))}
    matches=[row for row in rows if norm(row['source_name']) in names or norm(row['display_name']) in names]
    need(len(matches)<=1,'MULTIPLE_REGISTRY_ALIASES_REVIEW_REQUIRED')
    old=matches[0] if matches else None
    if old: need(old['direction'] in ('pending',direction),'EXISTING_DIRECTION_CONFLICT')
    known=[(k,v,d) for d,m in maps.items() for k,v in m.items() if norm(k) in names or norm(v) in names]
    need(all(d==direction for k,v,d in known),'EXISTING_MAPPING_CONFLICT')
    need(not any(norm(x) in names for x in ignored),'EXISTING_IGNORE_CONFLICT')
    if old: alias=old['source_name'];display=old['display_name'] if old['direction']==direction else name
    elif known:
        need(len(known)==1,'MULTIPLE_STATIC_ALIASES_REVIEW_REQUIRED');alias,display,_=known[0]
    else: alias=name;display=name
    need(norm(display) in names,'DISPLAY_IDENTITY_CONFLICT')
    need(all(k==alias and v==display for k,v,d in known),'ALIAS_COLLISION_REVIEW_REQUIRED')
    need(links.get(pid) in (None,alias),'EXISTING_ID_LINK_CONFLICT')
    need(not any(k!=pid and norm(v) in names|{norm(alias),norm(display)} for k,v in links.items()),'OTHER_ID_LINK_CONFLICT')
    return old,alias,display

def summarize(view,day):
    p=view['payer_by_date'].get(day,{})
    c=view['paid_cash'].get(day,{})
    return {'date':day,'payers':{k:p.get(k) for k in KEYS},'cash':{k:c.get(k) for k in KEYS},'from':c.get('from'),'to':c.get('to'),'unknown':p.get('payerUnknownScopes',[])}

def verify_summary(row):
    need(all(type(row['payers'][k]) is int and row['payers'][k]>=0 for k in KEYS) and not row['unknown'],'PAYER_COUNTS_NOT_EXACT')
    need(row['payers']['medicine']>0 and row['payers']['dent']>0,'PAYER_COUNTS_EMPTY')
    need(row['from']==row['date'][:7]+'-01' and row['to']==row['date'],'CASH_PERIOD_NOT_EXACT')
    need(all(type(row['cash'][k]) in (int,float) and row['cash'][k]>=0 for k in KEYS),'DIRECTION_CASH_UNAVAILABLE')
    v={k:Decimal(str(row['cash'][k])) for k in KEYS}
    need(abs(v['medicine']-v['dent']-v['structure'])<Decimal('0.01'),'CASH_DIRECTION_RECONCILIATION')
    return {k:str((v[k]/row['payers'][k]).quantize(Decimal('0.01'))) if row['payers'][k] else None for k in KEYS}

def child(mode, arg):
    real=sqlite3.connect
    def ro(database,*args,**kw):
        if database==':memory:':return real(database,*args,**kw)
        need(isinstance(database,str) and database.startswith('file:') and kw.get('uri') and '?mode=ro' in database,'SQL_READ_ONLY_REQUIRED')
        c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
    sqlite3.connect=ro
    sys.path.insert(0,str(ROOT))
    import report_storage as s, ident_az_reports as r, ident_az_v2 as v, doctor_economics as d
    dbpath=Path(s.DB_PATH).resolve(strict=True)
    config=Path(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)
    pid,name,direction,day=(arg[k] for k in ('pid','name','direction','day'))
    # The only disk-write branch opens the AZ registry DB, not any IDENT store.
    if mode in ('apply','rollback'):
        need(str(dbpath)==arg['dbpath'],'REGISTRY_DB_DRIFT')
        with contextlib.closing(real(dbpath.as_uri()+'?mode=rw',uri=True,timeout=10)) as c:
            c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('BEGIN IMMEDIATE')
            schema_guard(c)
            before,after=arg['old'],arg['new'];alias=after['source_name']
            x=c.execute('SELECT * FROM provider_registry WHERE source_name=?',(alias,)).fetchone();actual=dict(x) if x else None
            expected,desired=(before,after) if mode=='apply' else (after,before)
            if actual==desired: c.rollback();return {'registry':mode,'changed':False}
            need(actual==expected,'REGISTRY_ROW_CHANGED')
            if desired is None:c.execute('DELETE FROM provider_registry WHERE source_name=?',(alias,))
            elif actual is None:c.execute('INSERT INTO provider_registry('+','.join(COLS)+') VALUES('+','.join('?'*len(COLS))+')',tuple(desired[k] for k in COLS))
            else:c.execute('UPDATE provider_registry SET '+','.join(k+'=?' for k in COLS[1:])+' WHERE source_name=?',tuple(desired[k] for k in COLS[1:])+(alias,))
            x=c.execute('SELECT * FROM provider_registry WHERE source_name=?',(alias,)).fetchone();need((dict(x) if x else None)==desired,'REGISTRY_READBACK')
            c.commit();return {'registry':mode,'changed':True}
    with contextlib.closing(ro(dbpath.as_uri()+'?mode=ro',uri=True)) as c:
        c.row_factory=sqlite3.Row;c.execute('BEGIN');schema_guard(c)
        policy_digest=hashlib.sha256(config.read_bytes()).hexdigest();policy=r.policy_value(v.private_config(config));maps,ignored=s._management_doctor_provider_mappings(c)
        if mode=='post':
            need(policy['provider_links'].get(pid)==arg['new']['source_name'],'POLICY_READBACK')
            need(maps[direction].get(arg['new']['source_name'])==arg['new']['display_name'],'MAPPING_READBACK')
            view=s._build_management_view(c);fresh=summarize(view,day);avg=verify_summary(fresh)
            cached=summarize(s.read_management_view(c),day);need(cached==fresh,'MANAGEMENT_CACHE_STALE')
            nxt=(date.fromisoformat(day)+timedelta(days=1)).isoformat();n= summarize(view,nxt)
            if nxt in view['payer_by_date']:
                verify_summary(n);need(summarize(s.read_management_view(c),nxt)==n,'NEXT_DAY_CACHE_STALE')
            return {'verified':fresh,'average':avg,'cache_exact':True,'next_day':n,'downstream_built':'downstream_rows' in view}
        need(mode=='pre','MODE')
        store=v.configured_store();need(store is not None,'IDENT_RECEIVER_NOT_CONFIGURED')
        with store.connect() as sc:
            sc.execute('BEGIN');cat=d.provider_catalog(sc,store,policy,maps,ignored);person=cat.get(pid,{})
        need(person.get('active') is True and norm(person.get('name')) in {norm(name),norm(short(name))},'PROVIDER_IDENTITY_NOT_CONFIRMED')
        old,alias,display=selection([dict(x) for x in c.execute('SELECT * FROM provider_registry')],maps,ignored,policy['provider_links'],pid,name,direction)
        known=r.approved_names(maps,ignored);need(not known.get(alias) or known[alias]=={(direction,display)},'APPROVED_ALIAS_CONFLICT')
        owner=os.environ.get('AZBAZE_OWNER_EMAIL','').strip().lower();need(bool(owner),'OWNER_NOT_CONFIGURED')
        owners=c.execute('SELECT id FROM users WHERE lower(email)=? AND active=1',(owner,)).fetchall();need(len(owners)==1,'OWNER_NOT_UNIQUE')
        now=datetime.now(timezone.utc).isoformat();new=dict(old) if old else dict(source_name=alias,source_filename=None,first_seen_at=now)
        if not old or old['direction']=='pending':new.update(display_name=display,direction=direction,last_seen_at=now,confirmed_by=owners[0][0],confirmed_at=now)
        before=s._build_management_view(c)
        real_config=v.private_config;real_maps=s._management_doctor_provider_mappings
        def patched_config(path):
            x=real_config(path)
            if Path(path)==config:x={**x,'provider_links':{**x['provider_links'],pid:alias}}
            return x
        def patched_maps(conn):
            m,i=real_maps(conn);m={k:dict(z) for k,z in m.items()};m[direction][alias]=display;return m,i
        v.private_config=patched_config;s._management_doctor_provider_mappings=patched_maps
        try: candidate=s._build_management_view(c)
        finally:v.private_config=real_config;s._management_doctor_provider_mappings=real_maps
        previous=(date.fromisoformat(day)-timedelta(days=1)).isoformat()
        need(summarize(before,previous)==summarize(candidate,previous),'PREVIOUS_DAY_CHANGED')
        sm=summarize(candidate,day);avg=verify_summary(sm);nxt=(date.fromisoformat(day)+timedelta(days=1)).isoformat();n=summarize(candidate,nxt)
        if nxt in candidate['payer_by_date']:verify_summary(n)
        need(hashlib.sha256(config.read_bytes()).hexdigest()==policy_digest,'POLICY_CHANGED_DURING_PREVIEW')
        return {'old':old,'new':new,'dbpath':str(dbpath),'config':str(config),'config_sha256':policy_digest,'before':summarize(before,day),'candidate':sm,'average':avg,'next_day':n}

def schema_guard(c):
    need(tuple(x[1] for x in c.execute('PRAGMA table_info(provider_registry)'))==COLS,'REGISTRY_SCHEMA_CHANGED')
    need(not c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='provider_registry'").fetchone(),'REGISTRY_TRIGGER_REVIEW_REQUIRED')

def prop(n):return subprocess.check_output(['systemctl','show',UNIT,'-p',n,'--value'],text=True).strip()
def svc(action):subprocess.run(['systemctl',action,UNIT],check=True,timeout=90)
def health(expected=None):
    def status(path):
        h=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
        try:h.request('GET',path,headers={'Host':'az-baze.ru'});return h.getresponse().status
        finally:h.close()
    for _ in range(25):
        try:
            a=status('/reports/management/')
            if status('/health')==200 and a in (301,302,303,307,308,401,403) and (expected is None or a==expected):return a
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('SERVICE_HEALTH_OR_ACCESS')

def put(path,data,st,attrs):
    fd,tmp=tempfile.mkstemp(prefix='.az-provider-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(data);f.flush();os.fsync(f.fileno())
        for k,vv in attrs.items():os.setxattr(tmp,k,vv)
        os.replace(tmp,path);fd2=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd2)
        finally:os.close(fd2)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST_OR_USER')
    need(len(sys.argv)==5,'USAGE: provider_id name direction date')
    pid,name,direction,day=sys.argv[1:];need(bool(re.fullmatch(r'[0-9]+',pid)) and len(name.split())>=2 and direction in ('dent','structure','lab','ignore'),'PROVIDER_ARGUMENTS');need(date.fromisoformat(day).day>1,'DAY')
    os.umask(0o077)
    lock=os.open('/run/lock/az-provider-link-r1.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    denied=health();mainpid=int(prop('MainPID'));need(mainpid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path(f'/proc/{mainpid}/environ').read_bytes().split(b'\0') if b'=' in x)
    pw=pwd.getpwnam(prop('User'));gid=grp.getgrnam(prop('Group')).gr_gid if prop('Group') else pw.pw_gid;need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    # Send source over -c; service identity has no access to the root temp file.
    source=Path(__file__).read_text();code=source.rsplit("\nif __name__=='__main__':",1)[0]+"\nprint('RESULT='+json.dumps(child(sys.argv[1],json.load(sys.stdin)),ensure_ascii=False),flush=True)\n"
    def run(mode,arg):
        x=subprocess.run([str(ROOT/'venv/bin/python'),'-B','-c',code,mode],input=json.dumps(arg,ensure_ascii=False),capture_output=True,text=True,cwd=ROOT,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(pw.pw_name,gid),timeout=240)
        if x.returncode:
            print(x.stderr[-4000:],file=sys.stderr);raise RuntimeError('CHILD_'+mode.upper()+'_FAILED')
        entries=[l[7:] for l in x.stdout.splitlines() if l.startswith('RESULT=')];need(len(entries)==1,'CHILD_RESULT');return json.loads(entries[0])
    arg={'pid':pid,'name':name,'direction':direction,'day':day};plan=run('pre',arg);arg.update(plan)
    print('PREVIEW='+json.dumps({k:plan[k] for k in ('before','candidate','average','next_day')},ensure_ascii=False),flush=True)
    path=Path(plan['config']);st=path.lstat();need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode) in (0o600,0o640),'POLICY_PATH_MODE')
    old=path.read_bytes();need(hashlib.sha256(old).hexdigest()==plan['config_sha256'],'POLICY_PREFLIGHT_DRIFT');attrs={k:os.getxattr(path,k) for k in os.listxattr(path)}
    policy=json.loads(old);alias=plan['new']['source_name'];need(policy['provider_links'].get(pid) in (None,alias),'LINK_DRIFT');updated={**policy,'provider_links':{**policy['provider_links'],pid:alias}};new=(json.dumps(updated,ensure_ascii=False,indent=2)+'\n').encode() if updated!=policy else old
    backup=Path(tempfile.mkdtemp(prefix='provider-link-r1-',dir='/var/backups/az-baze'));(backup/'service-policy.json').write_bytes(old);(backup/'registry-row.json').write_text(json.dumps(arg,ensure_ascii=False,indent=2));print('BACKUP='+str(backup),flush=True)
    attempted=False
    try:
        svc('stop');need(path.read_bytes()==old,'POLICY_DRIFT');attempted=True;run('apply',arg)
        if new!=old:put(path,new,st,attrs)
        need(path.read_bytes()==new,'POLICY_WRITE_READBACK');svc('start');health(denied)
        post=run('post',arg);print('POST='+json.dumps(post,ensure_ascii=False),flush=True)
        need(path.read_bytes()==new,'POLICY_POST_DRIFT');print('AZ_PROVIDER_LINK_R1=PASS; ONE_PROVIDER; MANAGEMENT_CACHE_EXACT; SERVICE=ACTIVE; ANONYMOUS_DENIED; IDENT_SOURCE_CASH_FORMULAS_RIGHTS_UNCHANGED',flush=True)
    except BaseException:
        try:
            svc('stop')
            if attempted:
                need(path.read_bytes() in (old,new),'POLICY_ROLLBACK_DRIFT')
                if path.read_bytes()!=old:put(path,old,st,attrs)
                run('rollback',arg)
        finally:
            svc('start');health(denied)
        print('ROLLBACK=PASS',flush=True);raise

if __name__=='__main__':main()
