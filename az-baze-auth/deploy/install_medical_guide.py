#!/usr/bin/env python3
"""Install the Medsupplies Word instruction and its authenticated download link.

Only the guide file, Medsupplies route, and existing Medsupplies templates.
No database, permissions, inventory, OCR, or infrastructure changes.
"""
import hashlib
import http.client
import io
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time
import zipfile

from jinja2 import Environment

ROOT=Path("/opt/az-baze-auth")
UNIT="az-baze-auth"
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/44feedb70b54e2fbe84de605d0348bf9170e390e/az-baze-auth/"
FILES=[["medical_supplies.py","222ad2ef4b2c53048cd54ab2034c2c9baa912d28","19f32961a1be1511a8fad6932b48998feb7e304f",22543],["templates/medical_supplies.html","0314a1a4608db48ba96574fb9bbcf8551b3af8be","ce84dc86745837130d16072493f2467b06f3224f",14474],["templates/medical_supplies_daily.html","9005c12489c0343b9f22e5a4df4b801aa2e8f6fc","83e6ded3437ba1e55be3ec1a993841b51a63f6f3",24664],["templates/medical_supplies_documents.html","255785adbbeb19cade2c2a588d052934aa0e0935","100694de35d7ba50de1e2af2b01e6754bedc59f4",18104],["templates/medical_supplies_stock.html","97e66d537759e3731ef9056e9ce7934fd162bbd0","a4bd8c5d5ca719a4daac9548dc6cd8837275cc96",7801],["templates/medical_supplies_ocr.html","d2f6d8cf3b329ef076a9443155f003c1cb266000","541a8998f4af8feba556680ac129b365b80534eb",37415],["templates/medical_supplies_receipt.html","94e64886202331161eb7403a0cbb0f82c473bd53","8984fda5573ffb55ee4954c432f7b08e8d57f0a9",7191],["medical_supplies_guide.docx","","c65abd49b77a885cbe22e91ac893953e3b6a1f29",22317]]
GUIDE="medical_supplies_guide.docx"
GUIDE_SHA256="3e6aab54c40695435de68bae982175f15d2cecb8f6be296c5f6c52cb6e98fa1c"
ROUTE="/accounting/medical-supplies/instruction"


def need(ok,message):
    if not ok:raise RuntimeError(message)


def blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()


def read_regular(path):
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_TYPE_"+path.name)
    return path.read_bytes()


def run(args):
    subprocess.run([str(x) for x in args],check=True)


def status(path):
    c=http.client.HTTPConnection("127.0.0.1",8001,timeout=4)
    try:
        c.request("GET",path,headers={"Host":"az-baze.ru"})
        return c.getresponse().status
    finally:
        c.close()


def active():
    return subprocess.run(["systemctl","is-active","--quiet",UNIT]).returncode==0


def healthy(guide=False):
    for _ in range(20):
        try:
            if active() and status("/health")==200 and (
                    not guide or status(ROUTE) in (302,303,401,403)):
                return True
        except (OSError,http.client.HTTPException):
            pass
        time.sleep(1)
    return False


def replace(path,data,metadata):
    uid,gid,mode=metadata
    fd,tmp=tempfile.mkstemp(prefix=".az-med-guide-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),uid,gid)
            os.fchmod(f.fileno(),mode)
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def baseline():
    old={};metadata={}
    for name,want,_,_ in FILES:
        path=ROOT/name
        need(path.parent.resolve()==path.parent,"PARENT_SYMLINK_"+name)
        if want:
            raw=read_regular(path)
            need(blob(raw)==want,"BASELINE_CHANGED_"+name)
            s=path.lstat()
            old[name]=raw;metadata[name]=(s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))
        else:
            need(not path.exists() and not path.is_symlink(),"NEW_TARGET_EXISTS_"+name)
            old[name]=None
            metadata[name]=(0,0,0o644)
    return old,metadata


def main():
    need(os.geteuid()==0,"ROOT_REQUIRED")
    need(ROOT.resolve()==ROOT,"APP_ROOT")
    need(healthy(),"SITE_NOT_HEALTHY")
    old,metadata=baseline()
    new={}
    with tempfile.TemporaryDirectory(prefix="az-med-guide-src-") as directory:
        for index,(name,_,want,size) in enumerate(FILES):
            target=Path(directory)/str(index)
            run(["curl","-fsSL","--retry","3","--connect-timeout","15",
                 "--max-time","120",ORIGIN+name,"-o",target])
            raw=target.read_bytes()
            need(len(raw)==size and blob(raw)==want,"SOURCE_HASH_"+name)
            if name.endswith(".py"):
                compile(raw,name,"exec")
            elif name.endswith(".html"):
                Environment().parse(raw.decode("utf-8"))
                need(raw.count(b"data-medical-guide")==1,"GUIDE_LINK_"+name)
            else:
                need(hashlib.sha256(raw).hexdigest()==GUIDE_SHA256,"WORD_HASH")
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    need(z.testzip() is None and "word/document.xml" in z.namelist(),
                         "WORD_INTEGRITY")
            new[name]=raw
    print("SOURCE_CHECK=PASS; WORD_CHECK=PASS; LINKS=6",flush=True)
    need(baseline()[0]==old,"LIVE_DRIFT")
    backup=Path(tempfile.mkdtemp(prefix="medical-guide-",dir="/var/backups/az-baze"))
    for name,raw in old.items():
        if raw is not None:
            dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(raw);os.chmod(dest,0o600)
    print("BACKUP="+str(backup),flush=True)
    attempted=[]
    try:
        # Keep new template routes and the running application consistent.
        run(["systemctl","stop",UNIT])
        need(not active(),"SERVICE_STOP")
        need(baseline()[0]==old,"STOPPED_BASELINE_DRIFT")
        for name,raw in new.items():
            attempted.append(name);replace(ROOT/name,raw,metadata[name])
        for name,raw in new.items():
            need(read_regular(ROOT/name)==raw,"READBACK_"+name)
        run(["systemctl","start",UNIT])
        need(healthy(guide=True),"RESTART_OR_AUTH_CHECK")
        print("MEDICAL_GUIDE=PASS; SERVICE=ACTIVE; ANONYMOUS_DOWNLOAD_DENIED; DB_UNCHANGED",flush=True)
        print("URL=https://az-baze.ru"+ROUTE,flush=True)
        print("AUTHENTICATED_DOWNLOAD=NOT_YET_OBSERVED",flush=True)
    except BaseException:
        run(["systemctl","stop",UNIT])
        for name in reversed(attempted):
            path=ROOT/name
            if old[name] is None:
                if path.exists() or path.is_symlink():
                    need(read_regular(path)==new[name],"ROLLBACK_DRIFT_"+name)
                    path.unlink()
            else:
                observed=read_regular(path)
                need(observed in (old[name],new[name]),"ROLLBACK_DRIFT_"+name)
                if observed==new[name]:
                    replace(path,old[name],metadata[name])
        run(["systemctl","start",UNIT])
        print("ROLLBACK="+("PASS" if healthy() else "FAIL"),flush=True)
        raise


if __name__=="__main__":
    main()
