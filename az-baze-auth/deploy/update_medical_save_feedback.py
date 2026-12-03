#!/usr/bin/env python3
"""AZ BAZE: replace only the OCR save-feedback template.

No SQL, OCR, document storage, stock, permissions, or clinical changes.
"""
import hashlib
import http.client
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time

from jinja2 import Environment

ROOT=Path("/opt/az-baze-auth")
TARGET=ROOT/"templates/medical_supplies_ocr.html"
BACKEND=ROOT/"medical_supplies_ocr.py"
OLD="71543d02782726c7dcb986db82df487a7bf16d920d4d436b3ce0ece4dae66d7e"
NEW="b41550ef788c294307ae20eaa1f4f4ca8e890968136ea79344824ec11cc48627"
OCR="749f37dbff5a4eb57d5da6480a5f6449403159525f36c3f3cac33f7617d9e4a0"
URL="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/5771cc45df34d44eb1a557c5e76d7b90e1619ce6/az-baze-auth/templates/medical_supplies_ocr.html"
SERVICE="az-baze-auth"


def need(condition,message):
    if not condition:raise RuntimeError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def regular(path):
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_TYPE_"+path.name)
    return path.read_bytes()


def run(args,**kw):
    return subprocess.run([str(x) for x in args],check=True,**kw)


def active():
    return subprocess.run(["systemctl","is-active","--quiet",SERVICE]).returncode==0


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


def replace(path,raw):
    st=path.lstat()
    fd,tmp=tempfile.mkstemp(prefix=".az-med-save-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode))
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def main():
    need(os.geteuid()==0,"ROOT_REQUIRED")
    need(ROOT.resolve()==ROOT,"APP_ROOT")
    old=regular(TARGET)
    need(digest(old)==OLD,"TEMPLATE_BASELINE_CHANGED")
    need(digest(regular(BACKEND))==OCR,"SAVE_BACKEND_BASELINE_CHANGED")
    need(active() and health(),"SITE_NOT_HEALTHY")
    with tempfile.TemporaryDirectory(prefix="az-med-save-") as directory:
        p=Path(directory)/"medical_supplies_ocr.html"
        run(["curl","-fsSL","--retry","3","--connect-timeout","15",
             "--max-time","120",URL,"-o",p])
        new=p.read_bytes()
        need(digest(new)==NEW,"SOURCE_HASH")
        # Compile Jinja structure without importing the live app or reading DB.
        Environment().parse(new.decode("utf-8"))
    need(regular(TARGET)==old and digest(regular(BACKEND))==OCR,"LIVE_DRIFT")
    backup=Path(tempfile.mkdtemp(prefix="medical-save-feedback-",dir="/var/backups/az-baze"))
    (backup/TARGET.name).write_bytes(old)
    os.chmod(backup/TARGET.name,0o600)
    print("SOURCE_CHECK=PASS; TEMPLATE_PARSE=PASS",flush=True)
    print("BACKUP="+str(backup),flush=True)
    try:
        replace(TARGET,new)
        run(["systemctl","restart",SERVICE])
        need(wait_health(),"RESTART_HEALTH")
        need(digest(regular(TARGET))==NEW,"TEMPLATE_READBACK")
        need(digest(regular(BACKEND))==OCR,"BACKEND_READBACK")
        print("MEDICAL_SAVE_FEEDBACK=PASS; SERVICE=ACTIVE; OCR_UNCHANGED; SQL=NO; STOCK_WRITES=NO",flush=True)
        print("BROWSER_ACCEPTANCE=NOT_YET_OBSERVED",flush=True)
    except BaseException:
        observed=regular(TARGET)
        need(observed in (old,new),"ROLLBACK_DRIFT")
        if observed==new:replace(TARGET,old)
        run(["systemctl","restart",SERVICE])
        print("ROLLBACK="+("PASS" if wait_health() else "FAIL"),flush=True)
        raise


if __name__=="__main__":
    main()
