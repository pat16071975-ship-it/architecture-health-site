#!/usr/bin/env python3
"""Restore only the already accepted October 15 knowledge static-route fix."""
import os, sys, stat, socket, time, subprocess, tempfile, hashlib
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import build_opener, ProxyHandler

APP=Path("/opt/az-baze-auth/app.py")
WEB=Path("/var/www/az-baze.ru/knowledge")
BACKUPS=Path("/var/lib/az-baze/backups")
SERVICE="az-baze-auth"
HEALTH="http://127.0.0.1:8001/health"
CONFIRM="AZ-KNOWLEDGE-STATIC-RESTORE-2DED90CF"
# Exact route block from migration source 608b0598 and accepted fix 2ded90cf.
OLD="    @app.get(\"/knowledge/\")\n    @permission_required(\"knowledge\")\n    def knowledge_index():\n        root = SITE_ROOT / \"knowledge\"\n        if not (root / \"index.html\").exists():\n            return \"Раздел «База знаний» пока готовится.\", 200\n        return send_from_directory(root, \"index.html\")\n\n    @app.get(\"/knowledge/<path:filename>\")\n    @permission_required(\"knowledge\")\n    def knowledge_file(filename):\n        return send_from_directory(SITE_ROOT / \"knowledge\", filename)\n\n"
NEW="    def knowledge_static_response(filename):\n        root = SITE_ROOT / \"knowledge\"\n        target = filename + \"index.html\" if filename.endswith(\"/\") else filename\n        response = send_from_directory(root, target)\n        if response.mimetype == \"text/html\":\n            response.direct_passthrough = False\n        return response\n\n    @app.get(\"/knowledge/\")\n    @permission_required(\"knowledge\")\n    def knowledge_index():\n        root = SITE_ROOT / \"knowledge\"\n        if not (root / \"index.html\").exists():\n            return \"Раздел «База знаний» пока готовится.\", 200\n        return knowledge_static_response(\"index.html\")\n\n    @app.get(\"/knowledge/<path:filename>\")\n    @permission_required(\"knowledge\")\n    def knowledge_file(filename):\n        return knowledge_static_response(filename)\n\n"
def require(ok, reason):
    if not ok: raise RuntimeError(reason)

def candidate(data):
    before=OLD.encode("utf-8"); after=NEW.encode("utf-8")
    if data.count(after)==1 and data.count(before)==0:
        return data, False
    require(data.count(before)==1 and b"def knowledge_static_response(" not in data, "UNKNOWN_KNOWLEDGE_ROUTE_BLOCK")
    result=data.replace(before,after,1)
    require(result.count(after)==1 and result.replace(after,before,1)==data,"OUTSIDE_SCOPE_CHANGE")
    compile(result,str(APP),"exec")
    return result,True

def health():
    try:
        if subprocess.run(["systemctl","is-active","--quiet",SERVICE],check=False).returncode: return False
        with build_opener(ProxyHandler({})).open(HEALTH,timeout=5) as r:
            return r.status==200 and r.read(64).strip()==b"ok"
    except Exception: return False

def wait_health():
    for _ in range(15):
        if health(): return True
        time.sleep(2)
    return False

def atom_write(path,data,st,expected):
    require(path.is_file() and not path.is_symlink() and path.read_bytes()==expected,"LIVE_FILE_CHANGED")
    fd,tmp=tempfile.mkstemp(prefix=".az-knowledge-static-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode))
            f.write(data); f.flush(); os.fsync(f.fileno())
        require(path.read_bytes()==expected and not path.is_symlink(),"CONCURRENT_APP_CHANGE")
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    require(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","HOST_GUARD")
    require(sys.argv[1:] in [["--preflight"],["--apply",CONFIRM]],"MODE_GUARD")
    os.umask(0o077)
    require(APP.is_file() and not APP.is_symlink(),"APP_PATH_GUARD")
    st=APP.stat(); base=APP.read_bytes(); target,changed=candidate(base)
    require(hashlib.sha1(b"blob "+str((APP.parent/"knowledge_catalog.py").stat().st_size).encode()+b"\0"+(APP.parent/"knowledge_catalog.py").read_bytes()).hexdigest()=="5913a73639f517f48737a80667ef3007940a374c","CATALOG_RUNTIME_GUARD")
    for p in (WEB/"index.html",*(WEB/name/"index.html" for name in ("doctor","assistant","manager","administrator"))):
        require(p.is_file() and not p.is_symlink(),"STATIC_INDEX_MISSING="+str(p))
        subprocess.run(["runuser","-u","azadmin","-g","www-data","--","test","-r",str(p)],check=True)
        print("STATIC_INDEX=PASS "+str(p.relative_to(WEB)),flush=True)
    require(health(),"SERVICE_HEALTH_PRE")
    print("LIVE_ROUTE_STATE="+("HISTORIC_BASE" if changed else "ALREADY_FIXED"),flush=True)
    print("BASE_SHA256="+hashlib.sha256(base).hexdigest(),flush=True)
    print("TARGET_SHA256="+hashlib.sha256(target).hexdigest(),flush=True)
    if sys.argv[1]=="--preflight":
        print("KNOWLEDGE_STATIC_PREFLIGHT=PASS; LIVE_CHANGES=NONE",flush=True);return
    if not changed:
        print("KNOWLEDGE_STATIC_RESTORE=PASS; ALREADY_FIXED; SERVICE_RESTART=NONE",flush=True);return
    BACKUPS.mkdir(mode=0o700,parents=True,exist_ok=True)
    d=Path(tempfile.mkdtemp(prefix="knowledge-static-restore-",dir=BACKUPS)); bak=d/"app.py"
    bak.write_bytes(base); bak.chmod(0o600)
    require(bak.read_bytes()==base,"BACKUP_CHECK")
    print("BACKUP="+str(bak),flush=True)
    installed=False
    try:
        atom_write(APP,target,st,base); installed=True
        require(APP.read_bytes()==target,"TARGET_READBACK")
        subprocess.run(["systemctl","restart",SERVICE],check=True)
        require(wait_health(),"SERVICE_HEALTH_POST")
        require(APP.read_bytes()==target,"APP_POSTCHECK")
    except BaseException:
        if installed:
            if APP.read_bytes()==target:
                atom_write(APP,base,st,target)
                subprocess.run(["systemctl","restart",SERVICE],check=True)
                print("ROLLBACK="+("PASS" if wait_health() else "FAIL"),flush=True)
            else:
                print("ROLLBACK_STOP=CONCURRENT_APP_CHANGE; BACKUP_PRESERVED",flush=True)
        raise
    print("KNOWLEDGE_STATIC_RESTORE=PASS; CHANGED_RUNTIME_FILES=1; OTHER_CODE_UNCHANGED; QNAP_WRITES=NONE; DB_WRITES_BY_SCRIPT=NONE; ACL_UNCHANGED",flush=True)
    print("SERVICE=active; HEALTH=ok; ROLE_BROWSING=PENDING",flush=True)

if __name__=="__main__":
    main()
