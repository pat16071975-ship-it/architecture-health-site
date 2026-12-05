#!/usr/bin/env python3
"""Guarded, source-pinned AZ BAZE PR315 release (no database writes)."""
import ast
import fcntl
import hashlib
import json
import os
import pwd
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

HEAD = 'ba45030b044fb3c15399518c1fccbfa15aecdd7a'
BASE = '12eff0f070abb1edbc5755039e70a91a0deaaa39'
ROOT = Path('/opt/az-baze-auth')
SITE = Path('/var/www/az-baze.ru')
BACKUPS = Path('/var/backups/az-baze')
POLICY = Path('/etc/az-ident007-az-v2/service-policy.json')
AZDB = Path('/var/lib/az-baze/auth.db')
STORE = Path('/var/lib/az-ident007-az-v2/state/az-v2.sqlite3')
UNIT = 'az-baze-auth'
# (repository path, live destination, expected old blob or absent, new Git blob)
FILES = (
    ('az-baze-auth/attention.py', ROOT/'attention.py', '6cda96587f04652a20c9a450d19e7986adca11b1', 'bb2f0493b361ffd7c7ef7f557c745b911988dc40'),
    ('az-baze-auth/ident_az_reports.py', ROOT/'ident_az_reports.py', '271f660c0b57958c84243197325e2daa33c80012', '23f2376686bc077330654336ea6341fb5944460f'),
    ('az-baze-auth/ident_service_compare.py', ROOT/'ident_service_compare.py', None, '93545a0237ba09aeffc4928b933c1880848f18b3'),
    ('az-baze-auth/services_upload.py', ROOT/'services_upload.py', '0ce260c7822963f043a1d7946e66f3e597f15301', '8b987dfd298a39db9edf27d803dbca96d6043ed3'),
    ('az-baze-auth/templates/uploads.html', ROOT/'templates/uploads.html', '72514769a271cc7ea2f36f5b225b6339b52d523d', 'c5e98a257ea30f434c62c9462a67a86924c2ee81'),
    ('reports/index.html', SITE/'reports/index.html', 'c6a87386729f90a54ff9ea79577b9df7a1c99771', '2df5240e4280183c36869bd73a682e8390c9de86'),
    ('reports/menu.html', SITE/'reports/menu.html', '8a525287e8b3be532ed44eafdf5d3a37be3ded72', 'e2cd43272a84e85b24c684eecf47cdf3bba35667'),
    ('assets/ident-service-alert.js', SITE/'assets/ident-service-alert.js', None, 'f005ba1d100985fdc2fc729f18be9860be023a8a'),
)

def need(ok, code):
    if not ok: raise RuntimeError(code)

def gitblob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()

def regular(path):
    need(not path.is_symlink() and path.is_file(), 'FILE_NOT_REGULAR_'+path.name)
    s=path.lstat();need(stat.S_ISREG(s.st_mode) and s.st_nlink==1, 'FILE_LINK_'+path.name)
    return path.read_bytes(), s

def atomic(path, raw, owner, group, mode):
    fd, temp = tempfile.mkstemp(prefix='.az315-', dir=str(path.parent))
    try:
        os.fchmod(fd,mode);os.fchown(fd,owner,group)
        with os.fdopen(fd,'wb') as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
        pfd=os.open(str(path.parent),os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(pfd)
        finally:os.close(pfd)
    finally:
        if os.path.lexists(temp):os.unlink(temp)

def cmd(*args):
    return subprocess.run(args,capture_output=True,text=True,timeout=150 if args[0]=='curl' else 45)

def live():
    x=cmd('systemctl','is-active',UNIT)
    return x.returncode==0 and x.stdout.strip()=='active'

def healthy():
    x=cmd('curl','-q','-fsS','--connect-timeout','4','--max-time','10','http://127.0.0.1:8001/health')
    return x.returncode==0 and 'ok' in x.stdout.lower()

def fetch(path, dest, expected):
    url=('https://raw.githubusercontent.com/pat16071975-ship-it/'
         'architecture-health-site/'+HEAD+'/'+path)
    x=cmd('curl','-q','-fsSL','--proto','=https','--proto-redir','=https',
          '--retry','3','--connect-timeout','15','--max-time','100','-o',str(dest),url)
    need(x.returncode==0, 'SOURCE_DOWNLOAD_'+path.split('/')[-1])
    raw=dest.read_bytes()
    need(gitblob(raw)==expected,'SOURCE_BLOB_'+path.split('/')[-1])
    if path.endswith('.py'):compile(raw, path, 'exec')
    return raw

def mapping():
    # Match source provider identities only to the existing, approved AZ mapping.
    raw,_=regular(ROOT/'ident_import.py')
    tree=ast.parse(raw.decode('utf-8'))
    built={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            name=node.targets[0].id
            if name in ('DENTISTS','STRUCTURE_DOCTORS','LAB_DOCTORS'):
                built[name]=ast.literal_eval(node.value)
    need(len(built)==3,'KNOWN_PROVIDER_SOURCE')
    mappings={'dent':dict(built['DENTISTS']), 'structure':dict(built['STRUCTURE_DOCTORS']), 'lab':dict(built['LAB_DOCTORS'])}
    with closing(sqlite3.connect(AZDB.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON')
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_registry'").fetchone():
            for source,display,direction in c.execute("SELECT source_name,display_name,direction FROM provider_registry WHERE direction<>'pending'"):
                for providers in mappings.values():providers.pop(source,None)
                if direction in mappings:mappings[direction][source]=display
    known={}
    for direction,names in mappings.items():
        for short,display in names.items():
            for alias in (short,display):known.setdefault(alias,set()).add((direction,display))
    registration=json.loads((POLICY.parent/'config.json').read_text(encoding='utf-8'))
    registered={item['dataset']:item['stream_id'] for item in registration['streams']}
    provider=registered.get('providers_v1')
    service=registered.get('service_lines_v1')
    need(provider is not None and service is not None,'V2_STREAM_REGISTRATION')
    with closing(sqlite3.connect(STORE.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON')
        head=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',(provider,)).fetchone()
        need(head is not None,'PROVIDER_DICTIONARY_MISSING')
        links={}
        targets=set()
        for external,raw in c.execute('SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',(provider,head[0])):
            name=json.loads(raw)['data']['display_name']
            if isinstance(name,str) and len(known.get(name,set()))==1:
                target=next(iter(known[name]))
                if target not in targets:
                    links[str(external)]=name
                    targets.add(target)
        full=c.execute("SELECT count(*) FROM snapshots WHERE stream_id=? AND coverage='full_window' AND applied_at IS NOT NULL",(service,)).fetchone()[0]
        need(full>0,'FULL_SNAPSHOT_NOT_FOUND')
    need(links,'NO_APPROVED_PROVIDER_LINKS')
    return {'activate_from':'2026-11-04','comparison_from':'2026-11-04','provider_links':links},mappings

def backup_sqlite(src,dst):
    with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True,timeout=15)) as old:
        old.execute('PRAGMA query_only=ON')
        with closing(sqlite3.connect(dst)) as copy:
            old.backup(copy,pages=1000,sleep=.1)
            need(copy.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLITE_BACKUP_INVALID')
    os.chmod(dst,0o600)
    with dst.open('rb') as f:os.fsync(f.fileno())


def verify_projection_as_app_owner(mappings):
    # v2.Store.connect().safe_private() deliberately requires the database
    # owner to equal the process euid. A root installer may BACK UP the store
    # but must NOT test its v2 read path as root: that deterministically raises
    # PRIVATE_MODE even while the unprivileged Gunicorn workers are healthy.
    # Run only this READ-ONLY check in a separate, least-privileged child.
    sm=STORE.lstat()
    dm=STORE.parent.lstat()
    need(stat.S_ISREG(sm.st_mode) and sm.st_nlink==1 and not stat.S_IMODE(sm.st_mode)&0o077,
         'V2_STORE_PRIVATE_MODE')
    need(stat.S_ISDIR(dm.st_mode) and dm.st_uid==sm.st_uid
         and not stat.S_IMODE(dm.st_mode)&0o077, 'V2_STORE_DIR_PRIVATE_MODE')
    child = r"""
import json, sqlite3, sys
from contextlib import closing
from pathlib import Path
try:
    import ident_az_reports, ident_az_v2 as v2
    mappings=json.load(sys.stdin)
    store=v2.configured_store()
    v2.need(store is not None, 'V2_NOT_CONFIGURED')
    policy=v2.private_config(str(v2.DEFAULT_POLICY))
    manual=Path('/var/lib/az-baze/auth.db')
    with closing(sqlite3.connect(manual.as_uri()+'?mode=ro',uri=True)) as m:
        m.execute('PRAGMA query_only=ON')
        with store.connect() as c:
            doctors,laboratory,meta=ident_az_reports.merge_services(
                m,c,store,policy,[],[],mappings,set())
    v2.need(len(meta['automatic_days'])>0, 'NO_AUTOMATIC_SERVICE_DAYS')
    print(json.dumps({'automatic_days':len(meta['automatic_days']),
                      'blocked_days':len(meta['blocked_days'])}))
except Exception as exc:
    code=getattr(exc,'code','PROJECTION_RUNTIME')
    if not isinstance(code,str) or not code.replace('_','').isalnum() or not code.isupper():
        code='PROJECTION_RUNTIME'
    print('PROJECTION_CODE='+code)
    sys.exit(1)
"""
    # Retain this account's normal OS group memberships: the running AZ
    # worker may read the root-owned 0640 registration via a supplementary
    # group. Empty extra_groups would remove legitimate read access.
    user=pwd.getpwuid(sm.st_uid).pw_name
    groups=os.getgrouplist(user,sm.st_gid)
    result=subprocess.run([str(ROOT/'venv/bin/python'),'-B','-c',child],
        cwd=str(ROOT), user=sm.st_uid, group=sm.st_gid, extra_groups=groups,
        input=json.dumps(mappings,ensure_ascii=False),text=True,
        capture_output=True,timeout=60)
    if result.returncode:
        code='PROJECTION_RUNTIME'
        for line in result.stdout.splitlines():
            if line.startswith('PROJECTION_CODE='):
                candidate=line.partition('=')[2]
                if candidate.replace('_','').isalnum() and candidate.isupper():
                    code=candidate
        raise RuntimeError(code)
    try:
        proof=json.loads(result.stdout)
        need(type(proof.get('automatic_days')) is int
             and proof['automatic_days']>0
             and type(proof.get('blocked_days')) is int
             and proof['blocked_days']>=0, 'PROJECTION_RECEIPT')
    except (ValueError,TypeError,KeyError,AttributeError):
        raise RuntimeError('PROJECTION_RECEIPT')
    return proof

def main():
    need(os.geteuid()==0,'ROOT_REQUIRED')
    need(socket.gethostname().split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077)
    need(ROOT.is_dir() and SITE.is_dir() and BACKUPS.is_dir(),'AZ_BASELINE_DIR')
    need(not POLICY.is_symlink(),'POLICY_LINK')
    need((ROOT/'venv/bin/python').is_file(),'VENV_ABSENT')
    need(live() and healthy(),'AZ_SERVICE_NOT_HEALTHY')
    lockfd=os.open('/run/lock/az-ident007-v2-deploy.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix='az315-sources-') as tmp:
            stage=Path(tmp)
            src={p:fetch(p,stage/(str(i)+'.data'),new) for i,(p,_,old,new) in enumerate(FILES)}
            current={}
            already=0
            for path,target,old,new in FILES:
                need(target.parent.is_dir() and not target.parent.is_symlink(),'TARGET_PARENT_'+target.name)
                if target.exists() or target.is_symlink():
                    raw,meta=regular(target); sha=gitblob(raw)
                    need(sha in (old,new),'LIVE_BASELINE_CHANGED_'+target.name)
                    if sha==new:already+=1
                    current[path]=(raw,meta)
                else:
                    need(old is None,'MISSING_BASELINE_'+target.name)
                    current[path]=(None,None)
            need(already in (0,len(FILES)),'PARTIAL_PREVIOUS_INSTALL')
            if already==len(FILES) and POLICY.exists():
                print('AZ_PR315=ALREADY_INSTALLED; HEAD='+HEAD+'; MANUAL_UNCHANGED=YES')
                return
            need(already==0 and not POLICY.exists(),'POLICY_OR_FILES_DRIFT')
            policy,mappings=mapping()
            backup=Path(tempfile.mkdtemp(prefix='pr315-physical-',dir=BACKUPS))
            os.chmod(backup,0o700)
            manifest={'head':HEAD,'state':'backed_up','old':{},'files':{},'policy_created':False}
            def receipt():
                atomic(backup/'receipt.json',(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode(),0,0,0o600)
            for i,(p,target,old,new) in enumerate(FILES):
                raw,meta=current[p]
                manifest['files'][p]={'target':str(target),'new_blob':new,'old_blob':old,'existed':raw is not None}
                if raw is not None:
                    atomic(backup/(str(i)+'.before'),raw,0,0,0o600)
                    manifest['old'][p]={'uid':meta.st_uid,'gid':meta.st_gid,'mode':stat.S_IMODE(meta.st_mode)}
            # Both databases are backed up for recovery evidence only; never restored by this script.
            backup_sqlite(AZDB,backup/'az-baze-auth.before.sqlite3')
            backup_sqlite(STORE,backup/'ident-v2.before.sqlite3')
            receipt()
            print('AZ_PR315_BACKUP='+str(backup),flush=True)
            touched=[]
            try:
                need(live(),'AZ_SERVICE_CHANGED')
                need(cmd('systemctl','stop',UNIT).returncode==0 and not live(),'STOP_FAILED')
                for p,target,old,new in FILES:
                    raw,meta=current[p]
                    if raw is not None:
                        need(gitblob(regular(target)[0])==old,'TARGET_CHANGED_'+target.name)
                        owner,group,mode=meta.st_uid,meta.st_gid,stat.S_IMODE(meta.st_mode)
                    else:
                        need(not os.path.lexists(target),'TARGET_APPEARED_'+target.name)
                        if target.suffix=='.py':
                            # The new module is imported by the same Gunicorn
                            # workers as services_upload.py. Match its proven
                            # effective owner/group/mode; 0640 root:root would
                            # cause PermissionError and worker boot failure.
                            reference=current['az-baze-auth/services_upload.py'][1]
                            need(reference is not None,'PYTHON_ACCESS_BASELINE')
                            owner,group,mode=(reference.st_uid,reference.st_gid,
                                              stat.S_IMODE(reference.st_mode))
                            need(mode & 0o444,'PYTHON_ACCESS_MODE')
                        else:
                            par=target.parent.stat()
                            owner,group,mode=par.st_uid,par.st_gid,0o644
                    atomic(target,src[p],owner,group,mode)
                    touched.append((p,target))
                    need(gitblob(regular(target)[0])==new,'INSTALL_READBACK_'+target.name)
                par=POLICY.parent.stat()
                need(par.st_uid==0 and not par.st_mode&0o022,'POLICY_PARENT')
                need(not os.path.lexists(POLICY),'POLICY_RACE')
                cfgmeta=(POLICY.parent/'config.json').stat()
                need(cfgmeta.st_uid==0 and stat.S_IMODE(cfgmeta.st_mode) in (0o600,0o640),'CONFIG_MODE')
                atomic(POLICY,(json.dumps(policy,ensure_ascii=False,separators=(',',':'))+'\n').encode(),0,cfgmeta.st_gid,stat.S_IMODE(cfgmeta.st_mode))
                manifest['policy_created']=True
                manifest['state']='files_and_policy_applied'
                receipt()
                need(cmd('systemctl','start',UNIT).returncode==0,'START_FAILED')
                import time
                for _ in range(15):
                    if live() and healthy():break
                    time.sleep(1)
                need(live() and healthy(),'AZ_HEALTH_FAILED')
                # The private store must be read as its owner, never as root.
                # Preserve all v2 PRIVATE_MODE checks and the manual DB RO flag.
                proof=verify_projection_as_app_owner(mappings)
                manifest['automatic_days']=proof['automatic_days']
                manifest['blocked_days']=proof['blocked_days']
                manifest['state']='applied'
                receipt()
                print('AZ_PR315=PASS; HEAD='+HEAD+'; SOURCE_BLOBS=PASS; BACKUP='+str(backup),flush=True)
                print('POLICY=ACTIVATED; AUTOMATIC_DAYS='+str(manifest['automatic_days'])+'; BLOCKED_DAYS='+str(manifest['blocked_days'])+'; APPROVED_PROVIDER_LINKS='+str(len(policy['provider_links']))+'; MANUAL_UNCHANGED=YES; V2_DB_RESTORE=NONE; NGINX=UNCHANGED',flush=True)
            except BaseException:
                cmd('systemctl','stop',UNIT)
                if manifest['policy_created'] and POLICY.exists():
                    old_policy=POLICY.read_bytes()
                    if old_policy==(json.dumps(policy,ensure_ascii=False,separators=(',',':'))+'\n').encode():
                        POLICY.unlink()
                for p,target in reversed(touched):
                    raw,meta=current[p]
                    if raw is None:
                        if target.exists() and gitblob(regular(target)[0])==dict((x,(a,b,c)) for x,a,b,c in FILES)[p][2]:target.unlink()
                    elif target.exists() and gitblob(regular(target)[0])==dict((x,(a,b,c)) for x,a,b,c in FILES)[p][2]:
                        atomic(target,raw,meta.st_uid,meta.st_gid,stat.S_IMODE(meta.st_mode))
                cmd('systemctl','start',UNIT)
                restored=all((not os.path.lexists(target) if current[p][0] is None else
                              (target.is_file() and gitblob(regular(target)[0])==gitblob(current[p][0])))
                             for p,target in touched)
                manifest['state']='rolled_back_files_only' if restored else 'rollback_incomplete_manual_recovery_required'
                receipt()
                print('AZ_PR315='+('ROLLED_BACK' if restored else 'STOP_ROLLBACK_INCOMPLETE')+
                      '; BACKUP='+str(backup)+'; MANUAL_DB_RESTORE=NONE',file=sys.stderr,flush=True)
                raise
    finally:
        os.close(lockfd)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('AZ_PR315=STOP; REASON='+str(exc).replace('\n',' ')[:180],file=sys.stderr)
        sys.exit(1)