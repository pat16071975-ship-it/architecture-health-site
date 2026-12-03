#!/usr/bin/env python3
"""Install the approved end-to-end medical document workflow.

Only the existing Medsupplies modules/templates and its receipt schema.
Never conduct a real receipt during installation. Keep the existing database,
auth, clinical presentations, imported balances, manual movements and originals.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

from jinja2 import Environment

ROOT=Path("/opt/az-baze-auth")
PY=ROOT/"venv/bin/python"
DB=Path("/var/lib/az-baze/auth.db")
UNIT="az-baze-auth"
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/496171189350f8af90c98861db004e38fac2285b/az-baze-auth/"
FILES=[["medical_supplies.py","226437cd0ccce5ceef6fe84f3e9f43b7e355aed0","222ad2ef4b2c53048cd54ab2034c2c9baa912d28",21804],["medical_supplies_daily.py","a54998c954084985fe1866899e8940514d1486df","97cb35bdeb259a819275351ad2d833c96f3d23ae",28090],["medical_supplies_documents.py","defd9a729d65daf88d22ffd8088685177ba37d92","5c6c3c26e26b2f39561c652416fb39d0654903af",33768],["medical_supplies_ocr.py","764008a3683491e95794382548b7f235e956067b","f08722a7447300f0fd0596b6c2121c722fd233f3",96787],["medical_supplies_receipts.py","","4afa897016c30b8ae771f6276b18cf2c63f9c47f",26613],["templates/medical_supplies_daily.html","5eccbce7093256b95412e9744cdc8902bc2434f6","9005c12489c0343b9f22e5a4df4b801aa2e8f6fc",24501],["templates/medical_supplies_documents.html","19e4d10ee3571cad52b1f486da3b4c9b311c01b5","255785adbbeb19cade2c2a588d052934aa0e0935",17941],["templates/medical_supplies_ocr.html","eec96ff781bcf3bcfef0781bfd2c22e8dfb4b846","d2f6d8cf3b329ef076a9443155f003c1cb266000",37230],["templates/medical_supplies_receipt.html","","94e64886202331161eb7403a0cbb0f82c473bd53",7006]]
MIGRATION= r"""
import sqlite3
from pathlib import Path
import medical_supplies_receipts as receipt
db=Path('/var/lib/az-baze/auth.db')
conn=sqlite3.connect(db,timeout=10)
conn.row_factory=sqlite3.Row
conn.execute('PRAGMA foreign_keys=ON')
try:
    if receipt.ready(conn):
        assert conn.execute('SELECT count(*) FROM med_supply_document_receipts').fetchone()[0]==0
        assert conn.execute('SELECT count(*) FROM med_supply_document_receipt_lines').fetchone()[0]==0
    receipt.init_schema(conn)
    assert receipt.ready(conn)
    assert conn.execute('SELECT count(*) FROM med_supply_document_receipts').fetchone()[0]==0
    assert conn.execute('SELECT count(*) FROM med_supply_document_receipt_lines').fetchone()[0]==0
    print('RECEIPT_SCHEMA=PASS; EXISTING_DAILY_ROWS_PRESERVED; REAL_POSTINGS=0',flush=True)
finally:
    conn.close()
"""
SMOKE=r"""
from datetime import timedelta
from decimal import Decimal
import json,sqlite3
import medical_supplies as med
import medical_supplies_daily as daily
import medical_supplies_documents as inbox
import medical_supplies_receipts as receipt
import medical_supplies_ocr as ocr
c=sqlite3.connect(':memory:')
c.row_factory=sqlite3.Row
c.execute('PRAGMA foreign_keys=ON')
c.execute('CREATE TABLE users(id INTEGER PRIMARY KEY)')
c.execute('INSERT INTO users VALUES(1)');c.commit()
med.init_schema(c)
fid=c.execute('SELECT id FROM med_supply_folders LIMIT 1').fetchone()[0]
raw=b'%PDF-1.7\n1 0 obj\n<</Type/Catalog>>\nendobj\n%%EOF\n'
doc,created=inbox.save_upload(c,raw,'synthetic.pdf',{},1)
assert created and receipt.stages(c)[doc]=='queue'
rows=[dict(name='Synthetic material',unit='шт',quantity='2',value='25.00',action='new',item_id=None,folder_id=fid,note='')]
state={'page_count':1,'pages':{'1':{'checked':True,'no_items':False,'rows':rows}}}
c.execute("UPDATE med_supply_documents SET fields_json=?,version=2,status='reviewed' WHERE id=?",(json.dumps({ocr.KEY:state}),doc));c.commit()
p=receipt.plan(c,doc);assert not p['errors'] and len(p['lines'])==1 and p['total']==2500
assert receipt.stages(c)[doc]=='ready'
d=daily.today().isoformat()
args=(c,doc,2,p['token'],d,1,{'manage','in','catalog'},True,'stock')
assert receipt.finish(*args) is True
assert receipt.finish(*args) is False
r=daily.snapshot(c,d[:7])[0]
assert (r['end'],r['in_total'],r['end_value'])==(Decimal(2),Decimal(2),Decimal(25))
assert receipt.stages(c)[doc]=='archive'
assert c.execute('SELECT original_bytes FROM med_supply_documents WHERE id=?',(doc,)).fetchone()[0]==raw
assert c.execute('SELECT count(*) FROM med_supply_days').fetchone()[0]==0
assert c.execute('PRAGMA foreign_key_check').fetchone() is None
print('RECEIPT_LOCAL_SMOKE=PASS; SYNTHETIC_ONLY=YES',flush=True)
c.close()
"""
DOC1=r"""
import sqlite3
import medical_supplies_receipts as receipt
c=sqlite3.connect('file:/var/lib/az-baze/auth.db?mode=ro',uri=True,timeout=2)
c.row_factory=sqlite3.Row
try:
    c.execute('PRAGMA query_only=ON')
    stage=receipt.stages(c).get(1)
    if stage:
        print('DOCUMENT_1_STAGE='+stage,flush=True)
        if stage=='ready':
            p=receipt.plan(c,1)
            print('DOCUMENT_1_RECEIPT_ROWS='+str(len(p['lines']))+
                  '; NEW_MATERIALS='+str(p['new_count'])+
                  '; SKIPPED='+str(p['skipped'])+
                  '; ROWS_NEED_CLARIFICATION='+str(len(p['errors'])),flush=True)
except Exception as exc:
    print('DOCUMENT_1_PREVIEW_UNAVAILABLE='+type(exc).__name__,flush=True)
finally:
    c.close()
"""


def need(ok,message):
    if not ok:raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()


def read_regular(p):
    s=p.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_TYPE_"+p.name)
    return p.read_bytes()


def run(args,**kw):
    return subprocess.run([str(x) for x in args],check=True,**kw)


def prop(name):
    return subprocess.check_output(["systemctl","show",UNIT,"--property",name,"--value"],text=True).strip()


def active():
    return subprocess.run(["systemctl","is-active","--quiet",UNIT]).returncode==0


def health():
    c=http.client.HTTPConnection("127.0.0.1",8001,timeout=3)
    try:
        c.request("GET","/health",headers={"Host":"az-baze.ru"})
        return c.getresponse().status==200
    except (OSError,http.client.HTTPException):
        return False
    finally:
        c.close()


def wait_health():
    for _ in range(25):
        if active() and health():
            time.sleep(1)
            if active() and health():return True
        time.sleep(1)
    return False


def replace(path,raw,metadata=None):
    if metadata is None:
        uid,gid,mode=0,0,0o644
    else:
        uid,gid,mode=metadata
    fd,tmp=tempfile.mkstemp(prefix=".az-med-receipt-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),uid,gid)
            os.fchmod(f.fileno(),mode)
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def baseline():
    old={};modes={}
    for name,want,_,_ in FILES:
        path=ROOT/name
        need(path.parent.resolve()==path.parent,"PARENT_SYMLINK_"+name)
        if want:
            raw=read_regular(path)
            need(blob(raw)==want,"BASELINE_CHANGED_"+name)
            s=path.lstat();old[name]=raw;modes[name]=(s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))
        else:
            need(not path.exists() and not path.is_symlink(),"NEW_TARGET_EXISTS_"+name)
            old[name]=None
    return old,modes


def db_backup(destination):
    fd=os.open(destination,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
    source=sqlite3.connect("file:"+str(DB)+"?mode=ro",uri=True,timeout=10)
    target=sqlite3.connect(destination)
    try:
        source.backup(target)
        need(target.execute("PRAGMA quick_check").fetchone()[0]=="ok","DB_BACKUP_INTEGRITY")
    finally:
        target.close();source.close()
    os.chmod(destination,0o600)


def posted_count():
    c=sqlite3.connect("file:"+str(DB)+"?mode=ro",uri=True,timeout=5)
    try:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='med_supply_document_receipts'").fetchone():
            return 0
        return c.execute("SELECT count(*) FROM med_supply_document_receipts").fetchone()[0]
    finally:c.close()


def main():
    need(os.geteuid()==0,"ROOT_REQUIRED")
    need(ROOT.resolve()==ROOT and DB.resolve()==DB,"ROOT_OR_DB_PATH")
    need(stat.S_ISREG(DB.lstat().st_mode),"DB_FILE")
    need(active() and health(),"CURRENT_SITE_NOT_HEALTHY")
    need(prop("WorkingDirectory")==str(ROOT),"WORKING_DIRECTORY")
    user=prop("User")
    need(bool(user) and user!="root","DB_SERVICE_USER")
    pwd.getpwnam(user)
    run(["runuser","-u",user,"--","test","-w",DB])
    pid=int(prop("MainPID"))
    need(pid>0,"MAIN_PID")
    env=Path("/proc")/str(pid)/"environ"
    db_env=[v.split(b"=",1)[1] for v in env.read_bytes().split(b"\0") if v.startswith(b"AZBAZE_DB=")]
    need(not db_env or (len(db_env)==1 and Path(os.fsdecode(db_env[0])).resolve()==DB),"DB_ENV_MISMATCH")
    old,modes=baseline()
    need(posted_count()==0,"EXISTING_POSTINGS_WITH_OLD_SOURCE")
    print("LIVE_BASELINE=PASS; EXISTING_DB_AND_SITE",flush=True)
    with tempfile.TemporaryDirectory(prefix="az-med-receipt-src-") as tmp:
        stage=Path(tmp);new={}
        for name,_,want,size in FILES:
            dest=stage/name;dest.parent.mkdir(parents=True,exist_ok=True)
            run(["curl","-fsSL","--retry","3","--connect-timeout","15","--max-time","120",ORIGIN+name,"-o",dest])
            raw=dest.read_bytes()
            need(len(raw)==size and blob(raw)==want,"SOURCE_HASH_"+name)
            if name.endswith(".py"):compile(raw,name,"exec")
            elif name.endswith(".html"):Environment().parse(raw.decode("utf-8"))
            new[name]=raw
        # The staging directory contains only public release source.
        os.chmod(stage,0o755)
        for p in stage.rglob("*"):
            os.chmod(p,0o755 if p.is_dir() else 0o644)
        test_env={**os.environ,"PYTHONPATH":str(stage)+":"+str(ROOT),"PYTHONDONTWRITEBYTECODE":"1"}
        test_env.pop("PYTHONOPTIMIZE",None)
        run([PY,"-B","-c",SMOKE],cwd=stage,env=test_env)
        need(baseline()[0]==old,"LIVE_DRIFT")
        parent=Path("/var/backups/az-baze")
        parent.mkdir(parents=True,exist_ok=True)
        wal=Path(str(DB)+"-wal")
        estimated=DB.stat().st_size+(wal.stat().st_size if wal.exists() else 0)
        need(shutil.disk_usage(parent).free>estimated+16*1024*1024,"BACKUP_DISK_SPACE")
        backup=Path(tempfile.mkdtemp(prefix="medical-receipt-workflow-",dir=parent))
        for name,raw in old.items():
            if raw is None:continue
            p=backup/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(raw);os.chmod(p,0o600)
        print("BACKUP="+str(backup),flush=True)
        attempted=[];schema_applied=False
        try:
            run(["systemctl","stop",UNIT])
            need(not active(),"SERVICE_STOP")
            need(baseline()[0]==old,"STOPPED_BASELINE_DRIFT")
            need(posted_count()==0,"RECEIPTS_ALREADY_EXIST")
            db_backup(backup/"auth.db")
            print("DATABASE_BACKUP=PASS",flush=True)
            run(["runuser","-u",user,"--",str(PY),"-B","-c",MIGRATION],cwd=stage,env=test_env)
            schema_applied=True
            need(posted_count()==0,"UNEXPECTED_POSTING")
            for name in new:
                attempted.append(name);replace(ROOT/name,new[name],modes.get(name))
            for name,raw in new.items():
                need(read_regular(ROOT/name)==raw,"SOURCE_READBACK_"+name)
            run(["systemctl","start",UNIT])
            need(wait_health(),"SITE_RESTART_HEALTH")
            print("MEDICAL_RECEIPT_WORKFLOW=PASS; SERVICE=ACTIVE; REAL_DOCUMENTS_POSTED=NO",flush=True)
            print("QUEUE_READY_ARCHIVE=INSTALLED; EXISTING_STOCK_PRESERVED",flush=True)
            # Metadata only: no document text, names, prices, or credentials.
            try:
                run(["runuser","-u",user,"--",str(PY),"-B","-c",DOC1],cwd=stage,env=test_env)
            except Exception:
                print("DOCUMENT_1_PREVIEW_UNAVAILABLE",flush=True)
            print("AUTHENTICATED_BROWSER=NOT_YET_OBSERVED",flush=True)
        except BaseException:
            try:
                run(["systemctl","stop",UNIT])
                # Old code must never hide a receipt recorded after the new
                # service became accessible. Never restore a DB snapshot over
                # current data. Empty additive schema is backward-compatible.
                need(posted_count()==0,"ROLLBACK_HAS_REAL_RECEIPTS")
                for name in reversed(attempted):
                    p=ROOT/name
                    if old[name] is None:
                        if p.exists() or p.is_symlink():
                            need(read_regular(p)==new[name],"ROLLBACK_NEW_FILE_DRIFT_"+name)
                            p.unlink()
                    else:
                        observed=read_regular(p)
                        need(observed in (old[name],new[name]),"ROLLBACK_FILE_DRIFT_"+name)
                        if observed==new[name]:replace(p,old[name],modes[name])
                run(["systemctl","start",UNIT])
                print("ROLLBACK="+("PASS" if wait_health() else "FAIL")+
                      "; SCHEMA_MAY_REMAIN="+("YES" if schema_applied else "UNKNOWN")+
                      "; DATABASE_NOT_RESTORED",flush=True)
            except BaseException:
                # Preserve actual receipts and files if rollback is unsafe.
                subprocess.run(["systemctl","start",UNIT],check=False)
                print("ROLLBACK=NEEDS_OPERATOR; DATABASE_NOT_RESTORED",flush=True)
            raise


if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("STOP="+(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__),file=sys.stderr)
        sys.exit(1)
