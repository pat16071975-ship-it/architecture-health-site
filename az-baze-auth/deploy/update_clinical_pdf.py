#!/usr/bin/env python3
"""Narrow clinical PDF and passport typography update; actual install only by owner.
No changes to project data, rights, SQL, IDENT, app.py, nginx or other modules.
"""
import argparse
import hashlib
import http.client
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import urllib.request

ROOT=Path("/opt/az-baze-auth")
PY=ROOT/"venv/bin/python"
UNIT="az-baze-auth.service"
BASE="9df86f401df84634009c11561f6646395f0101df"
OLD={'clinical_presentations/file_project.py': 'b52d6d3e549d8eb2ce9ba1e8e8ceb41bea9f34e47898fdcfe2ce31e31f9b1309',
 'clinical_presentations/file_site.py': '2fc4a277ab5f628290eca60cde8ca96fdf94882816934952bcf84e60821dbc2e',
 'templates/clinical_presentations_files.html': '10f10bc3337c9fc2a5929069e30c6202483d9d27e8efa0d9d6d87f3de7bdda61'}
NEW={'clinical_presentations/file_project.py': 'd0f746ef7a2b44022ee409b4c4e23069308558e02a694cdacf48e84708585c98',
 'clinical_presentations/file_site.py': 'aaabc58efe8a82aacd97d4ac3f5fb11e066545923c310d77286f435ff1b09e38',
 'templates/clinical_presentations_files.html': '8499758518f8cc3f03240c9dea99ff36e054e5cdc22bab03ae43c05140758a5d',
 'clinical_presentations/test_file_presentations.py': '45185bc441677efc4630e64c7c68b58738d8dc395326b333acd11d26e0122a49'}
DEPENDENCIES={'clinical_presentations/__init__.py': '43c8c369f47584fd91994bd0976d8a3d85af91c3415e49b12f8e6c1b0583ae54',
 'clinical_presentations/engine.py': 'b17c6a895e1656f5df283f482862bb94bb6e204b8384cf31768eaabd40022c23',
 'clinical_presentations/template_geometry.py': '46014ac01350b892bd6e831a5bc282cc36020eb077267ec39482deff266e8894',
 'clinical_presentations/assets/logo-black-original.png': '2c36ca5387657c38808e9445ef55887eb2d553eeb690bb3a277be84c4e9de68f',
 'clinical_presentations/assets/Montserrat.ttf': '0f7b311b2f3279e4eef9b2f968bcdbab6e28f4daeb1f049f4f278a902bcd82f7'}


def need(ok,message):
    if not ok:raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    st=path.lstat()
    need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_nlink==1,
         "UNSAFE_SOURCE_"+path.name)
    return path.read_bytes()


def stage_file(stage,name,raw):
    path=stage/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(raw)


def run(args,**kw):
    subprocess.run([str(x) for x in args],check=True,**kw)


def status(path):
    con=http.client.HTTPConnection("127.0.0.1",8001,timeout=3)
    try:
        con.request("GET",path,headers={"Host":"az-baze.ru"})
        return con.getresponse().status
    finally:
        con.close()


def healthy():
    for _ in range(20):
        try:
            if status("/health")==200 and status("/clinical-presentations/")==403:
                return True
        except (OSError,http.client.HTTPException):
            pass
        time.sleep(1)
    return False


def replace(path,raw):
    st=path.lstat()
    fd,temp=tempfile.mkstemp(prefix=".azcp-pdf-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            os.fchown(out.fileno(),st.st_uid,st.st_gid)
            os.fchmod(out.fileno(),stat.S_IMODE(st.st_mode))
            out.write(raw);out.flush();os.fsync(out.fileno())
        os.replace(temp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def main(source):
    need(os.geteuid()==0 and os.uname().nodename.split(".")[0]=="vdska","WRONG_HOST_OR_USER")
    need(ROOT.resolve()==ROOT and ROOT.is_dir(),"APP_ROOT")
    need(re.fullmatch(r"[a-f0-9]{40}",source) is not None,"EXACT_SOURCE_REQUIRED")
    need(subprocess.check_output(["systemctl","show",UNIT,"-p","WorkingDirectory","--value"],
                                 text=True).strip()==str(ROOT),"WORKING_DIRECTORY")
    run(["systemctl","is-active","--quiet",UNIT])
    need(healthy(),"CURRENT_SITE_NOT_HEALTHY")
    old={name:read(ROOT/name) for name in OLD}
    for name,want in OLD.items():
        need(sha(old[name])==want,"BASELINE_CHANGED_"+name)
    dependencies={name:read(ROOT/name) for name in DEPENDENCIES}
    for name,want in DEPENDENCIES.items():
        need(sha(dependencies[name])==want,"DEPENDENCY_CHANGED_"+name)
    new={}
    with tempfile.TemporaryDirectory(prefix="azcp-pdf-check-") as directory:
        stage=Path(directory)
        for name,raw in dependencies.items():stage_file(stage,name,raw)
        for name,want in NEW.items():
            url=("https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/"
                 +source+"/az-baze-auth/"+name)
            with urllib.request.urlopen(url,timeout=30) as reply:
                raw=reply.read(2*1024*1024+1)
            need(sha(raw)==want,"SOURCE_HASH_"+name)
            stage_file(stage,name,raw)
            if name in OLD:new[name]=raw
        run([PY,"-B","-m","unittest","-v","clinical_presentations.test_file_presentations"],
            cwd=stage,env={**os.environ,"PYTHONPATH":str(stage)})
    print("PDF_CLINICAL_TESTS=PASS",flush=True)
    for name,raw in {**old,**dependencies}.items():
        need(read(ROOT/name)==raw,"LIVE_DRIFT_"+name)
    parent=Path("/var/backups/az-baze")
    parent.mkdir(parents=True,exist_ok=True)
    need(parent.resolve()==parent,"UNSAFE_BACKUP_ROOT")
    backup=Path(tempfile.mkdtemp(prefix="clinical-pdf-",dir=parent))
    for name,raw in old.items():
        target=backup/name;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(raw);target.chmod(0o600)
        need(target.read_bytes()==raw,"BACKUP_VERIFY_"+name)
    print("BACKUP="+str(backup),flush=True)
    attempted=[]
    try:
        for name,raw in new.items():
            need(read(ROOT/name)==old[name],"LIVE_DRIFT_"+name)
            attempted.append(name);replace(ROOT/name,raw)
        run(["systemctl","restart",UNIT])
        need(healthy(),"RESTART_HEALTH")
        for name,raw in new.items():need(read(ROOT/name)==raw,"READBACK_"+name)
        print("CLINICAL_PDF=PASS; PASSPORT_FONT=UPDATED; SERVICE=ACTIVE; ANONYMOUS_DENIED; "
              "DATA_RIGHTS_SQL_IDENT=UNCHANGED",flush=True)
    except BaseException:
        for name in reversed(attempted):
            observed=read(ROOT/name)
            need(observed in (old[name],new[name]),"ROLLBACK_DRIFT_"+name)
            if observed==new[name]:
                need((backup/name).read_bytes()==old[name],"BACKUP_DRIFT_"+name)
                replace(ROOT/name,old[name])
        run(["systemctl","restart",UNIT])
        print("ROLLBACK="+("PASS" if healthy() else "FAIL"),flush=True)
        raise


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",required=True)
    main(parser.parse_args().source)
