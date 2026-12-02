#!/usr/bin/env python3
"""Actual, narrow AZ BAZE clinical presentation installation, owner approved.

No replacement of app.py or whole server.py, no new database, no SQL
migration, no new key store, scanner, nginx change, or merge.
"""
from __future__ import annotations

import ast
import hashlib
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error

ROOT=Path("/opt/az-baze-auth")
DATA=Path("/var/lib/az-baze/clinical-presentations")
UNIT="az-baze-auth"
PY=ROOT/"venv/bin/python"
SOURCE="dfcdeb5bf3149eb535c9ff6d3fd78a3cd0802d18"
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/"+SOURCE+"/az-baze-auth/"
FILES=[["clinical_presentations/__init__.py","0cdbb66496d17d09f2a7822fb9bf971bddfb321c",83],["clinical_presentations/engine.py","72de16610efe7ed31c6e1ebcd4a22c463d7db9ca",12314],["clinical_presentations/template_geometry.py","745c3d62fa6b2b5e2ff06be16cd0296d0e236e0b",3943],["clinical_presentations/assets/logo-black-original.png","456466a8869ad5ee9251d3dfdb3868f063b009b6",18271],["clinical_presentations/file_project.py","a2c7d037304f1096c08cb445c5f72b3d05e19d56",20488],["clinical_presentations/file_site.py","1e8c857d82dab79e67f0f284508a6c5a5da22064",7292],["templates/clinical_presentations_files.html","a44386c4935d4d0f8366963eeb0c49d56d8f69fc",9485],["clinical_presentations/test_file_presentations.py","daf06c691ad2a8b0e7138184e2fbe592c46084a0",5214]]
FONTS=[["clinical_presentations/assets/Montserrat.ttf","https://raw.githubusercontent.com/google/fonts/76fca9fd0bb4ea46583f92e978660f3984ab9442/ofl/montserrat/Montserrat%5Bwght%5D.ttf","c97aca18592834d8706549c279cb8d5ac5d85f69",744936],["clinical_presentations/assets/Montserrat-OFL.txt","https://raw.githubusercontent.com/google/fonts/76fca9fd0bb4ea46583f92e978660f3984ab9442/ofl/montserrat/OFL.txt","fe576a2ee1f96353b05d030c0b7620d525cc53a8",4400]]
BASELINE={
    "app.py":"e263691ad7b4f8722b25b5fef4eead551f9298f970ac5f637ce2cbfbd35aba4f",
    "server.py":"4abf8da4b9979a9920b7276f6d14162871b6dea2b7deb9dc0a97b5d92dca3fce",
    "requirements.txt":"3ba4aa27602d01e0e099f5256da53f3c4e937d973f8e02685b8409b03902711c",
    "templates/user_form.html":"28d00ec47675f1ec5e26c885128c11caa2d8f71cff4f8a9d5297d03a38edb7b3",
}
HOOK=b"\n\n# AZ-CP-FILES: add only the owner-authenticated clinical presentation section.\nfrom clinical_presentations.file_site import register as _az_cp_files_register\n_az_cp_files_register(app, app_core)\n"


class Stop(RuntimeError):pass


def require(ok,code):
    if not ok:raise Stop(code)


def run(args,**kw):
    return subprocess.run([str(x) for x in args],check=True,**kw)


def readcmd(args):
    return subprocess.check_output([str(x) for x in args],text=True).strip()


def prop(name):
    return readcmd(["systemctl","show",UNIT,"--property",name,"--value"])


def digest(raw):return hashlib.sha256(raw).hexdigest()


def blob(raw):return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()


def regular(path):
    s=path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_TYPE_"+path.name)
    return s


def actual_baseline():
    require(os.geteuid()==0,"ROOT_REQUIRED")
    require(ROOT.is_dir() and ROOT.resolve()==ROOT,"APP_ROOT")
    require(readcmd(["systemctl","is-active",UNIT])=="active","SERVICE_NOT_ACTIVE")
    require(prop("WorkingDirectory")==str(ROOT),"WORKING_DIRECTORY")
    require("server:app" in prop("ExecStart") and "127.0.0.1:8001" in prop("ExecStart"),"SERVICE_ENTRY")
    user=prop("User")
    require(bool(user) and user!="root","SERVICE_USER")
    pw=pwd.getpwnam(user)
    pid=int(prop("MainPID"))
    require(pid>0,"MAIN_PID")
    env=Path("/proc")/str(pid)/"environ"
    # Check only the existence of the configured owner, never output values.
    owner_present=any(v.startswith(b"AZBAZE_OWNER_EMAIL=") and v.split(b"=",1)[1].strip()
                      for v in env.read_bytes().split(b"\0"))
    require(owner_present,"OWNER_NOT_CONFIGURED")
    for name,want in BASELINE.items():
        path=ROOT/name;regular(path)
        require(digest(path.read_bytes())==want,"BASELINE_CHANGED_"+name.replace("/","_"))
    for name in ("clinical_presentations","templates/clinical_presentations_files.html"):
        p=ROOT/name
        require(not p.exists() and not p.is_symlink(),"TARGET_ALREADY_EXISTS_"+p.name)
    require(not DATA.exists() and not DATA.is_symlink(),"CLINICAL_DIRECTORY_ALREADY_EXISTS")
    for p in (DATA.parent,*DATA.parent.parents):
        require(not p.is_symlink(),"DATA_PATH_SYMLINK")
    require(DATA.parent.is_dir(),"EXISTING_DATA_DIRECTORY_MISSING")
    require(PY.is_file(),"VENV_PYTHON_MISSING")
    server=(ROOT/"server.py").read_bytes()
    nodes=ast.parse(server).body
    has_core=any(isinstance(n,ast.Import) and any(a.name=="app" and a.asname=="app_core" for a in n.names) for n in nodes)
    has_app=any(isinstance(n,ast.ImportFrom) and n.module=="app" and any(a.name=="app" and a.asname in (None,"app") for a in n.names) for n in nodes)
    require(has_core and has_app and b"_az_cp_files_register" not in server,"SERVER_HOOK_CONFLICT")
    compile(server+HOOK,"server.py","exec")
    require(http("/health")==200,"BASELINE_HEALTH")
    return user,pw.pw_uid,pw.pw_gid,server


def fetch(url,path,expected,size):
    path.parent.mkdir(parents=True,exist_ok=True)
    run(["curl","-fsSL","--retry","3","--connect-timeout","15","--max-time","120",url,"-o",path])
    raw=path.read_bytes()
    require(len(raw)==size and blob(raw)==expected,"SOURCE_HASH_"+path.name)


def replace(path,raw):
    old=regular(path)
    fd,tmp=tempfile.mkstemp(prefix=".azcp-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),stat.S_IMODE(old.st_mode))
            os.fchown(f.fileno(),old.st_uid,old.st_gid)
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def http(path):
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    try:
        with opener.open(urllib.request.Request("http://127.0.0.1:8001"+path,headers={"Host":"az-baze.ru"}),timeout=4) as r:
            return r.status
    except urllib.error.HTTPError as e:return e.code
    except (OSError,urllib.error.URLError):return 0


def wait_health(clinical=False):
    for _ in range(25):
        if http("/health")==200 and (not clinical or http("/clinical-presentations/")==403):
            time.sleep(1)
            if http("/health")==200 and (not clinical or http("/clinical-presentations/")==403):return True
        time.sleep(1)
    return False


def main():
    user,uid,gid,server=actual_baseline()
    print("LIVE_BASELINE=PASS; EXISTING_SITE_PRESERVED",flush=True)
    installed_package=False;installed_template=False;created_data=False;changed_server=False;changed_requirements=False
    original_requirements=(ROOT/"requirements.txt").read_bytes()
    new_requirements=original_requirements.rstrip()+b"\nPillow==13.0.0\n"
    new_server=server+HOOK
    package=ROOT/"clinical_presentations"
    template=ROOT/"templates/clinical_presentations_files.html"
    backup=None
    with tempfile.TemporaryDirectory(prefix="azcp-source-") as tmp:
        stage=Path(tmp)
        for name,want,size in FILES:fetch(ORIGIN+name,stage/name,want,size)
        for name,url,want,size in FONTS:fetch(url,stage/name,want,size)
        for name,_,_ in FILES:
            if name.endswith(".py"):compile((stage/name).read_bytes(),name,"exec")
        require(digest((stage/"clinical_presentations/assets/logo-black-original.png").read_bytes())=="2c36ca5387657c38808e9445ef55887eb2d553eeb690bb3a277be84c4e9de68f","BRAND_LOGO")
        print("SOURCE_FILES=PASS; BRAND=PASS",flush=True)
        run([PY,"-m","pip","--isolated","install","--disable-pip-version-check","--index-url","https://pypi.org/simple","--only-binary=:all:","--no-deps","Pillow==13.0.0"])
        run([PY,"-B","-c","from importlib.metadata import version; assert version('Pillow')=='13.0.0'; assert version('Flask')=='3.1.2'"])
        run([PY,"-B","-m","clinical_presentations.test_file_presentations"],cwd=stage,
            env={**os.environ,"PYTHONPATH":str(stage)})
        print("PRESENTATION_FUNCTIONAL_CHECK=PASS; RAW_UPLOAD_ARCHIVE=NO",flush=True)
        # Recheck the live bytes immediately before any application changes.
        for name,want in BASELINE.items():require(digest((ROOT/name).read_bytes())==want,"LIVE_DRIFT_"+name.replace("/","_"))
        for p in (package,template,DATA):require(not p.exists() and not p.is_symlink(),"LIVE_TARGET_DRIFT_"+p.name)
        bparent=Path("/var/backups/az-baze")
        bparent.mkdir(parents=True,exist_ok=True)
        backup=Path(tempfile.mkdtemp(prefix="clinical-files-",dir=bparent))
        for name in ("server.py","requirements.txt"):
            shutil.copy2(ROOT/name,backup/name)
            os.chmod(backup/name,0o600)
        print("BACKUP="+str(backup),flush=True)
        try:
            # Newly created data directory contains only presentation project files.
            DATA.mkdir(mode=0o700);created_data=True
            os.chown(DATA,uid,gid);os.chmod(DATA,0o700)
            staged_package=Path(tempfile.mkdtemp(prefix=".clinical-files-",dir=ROOT))
            try:
                for name,_,_ in FILES:
                    if not name.startswith("clinical_presentations/") or "/test_" in name:continue
                    relative=Path(name).relative_to("clinical_presentations")
                    dest=staged_package/relative
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(stage/name,dest);os.chmod(dest,0o644)
                for name,_,_,_ in FONTS:
                    dest=staged_package/Path(name).relative_to("clinical_presentations")
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(stage/name,dest);os.chmod(dest,0o644)
                os.chmod(staged_package,0o755)
                for d in staged_package.rglob("*"):
                    if d.is_dir():os.chmod(d,0o755)
                os.rename(staged_package,package);installed_package=True
            finally:
                if staged_package.exists():shutil.rmtree(staged_package)
            fd=os.open(template,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
            installed_template=True
            with os.fdopen(fd,"wb") as f:
                f.write((stage/"templates/clinical_presentations_files.html").read_bytes())
                f.flush();os.fsync(f.fileno())
            run(["runuser","-u",user,"--",str(PY),"-B","-c",
                 "from clinical_presentations.file_project import ProjectStore; "
                 "from clinical_presentations.file_site import ROOT,FONT; "
                 "from PIL import ImageFont; ProjectStore(ROOT); "
                 "assert 'montserrat' in ImageFont.truetype(str(FONT),24).getname()[0].casefold()"],
                cwd=ROOT,env={**os.environ,"PYTHONPATH":str(ROOT)})
            changed_requirements=True
            replace(ROOT/"requirements.txt",new_requirements)
            changed_server=True
            replace(ROOT/"server.py",new_server)
            run(["systemctl","restart",UNIT])
            require(wait_health(clinical=True),"CLINICAL_STARTUP_OR_AUTH")
            require(digest((ROOT/"app.py").read_bytes())==BASELINE["app.py"],"APP_CHANGED")
            require(digest((ROOT/"templates/user_form.html").read_bytes())==BASELINE["templates/user_form.html"],"USER_FORM_CHANGED")
            require((ROOT/"server.py").read_bytes()==new_server,"SERVER_VERIFY")
            require(readcmd(["systemctl","is-active",UNIT])=="active","SERVICE_STATUS")
            print("CLINICAL_INSTALL=PASS; SERVICE=ACTIVE; ANONYMOUS_CLINICAL=403",flush=True)
            print("OWNER_MENU_READY; URL=https://az-baze.ru/clinical-presentations/",flush=True)
            print("EXISTING_APP=UNCHANGED; SQL_MIGRATION=NO; NGINX=NO; NEW_KEYS=NO; AV_INSTALL=NO; ORIGINAL_UPLOAD_STORAGE=NO",flush=True)
            print("AUTHENTICATED_OWNER_SCREEN=NOT_YET_OBSERVED",flush=True)
        except BaseException as exc:
            print("INSTALL_FAILED="+(str(exc) if isinstance(exc,Stop) else type(exc).__name__),flush=True)
            rollback=True
            try:
                if changed_server:
                    observed=(ROOT/"server.py").read_bytes()
                    require(observed in (server,new_server),"ROLLBACK_SERVER_DRIFT")
                    if observed==new_server:replace(ROOT/"server.py",server)
                if changed_requirements:
                    observed=(ROOT/"requirements.txt").read_bytes()
                    require(observed in (original_requirements,new_requirements),"ROLLBACK_REQUIREMENTS_DRIFT")
                    if observed==new_requirements:replace(ROOT/"requirements.txt",original_requirements)
                # Retain any clinical data created by an actual user; no
                # rollback deletion of patient material.
                if installed_template:template.unlink()
                if installed_package:shutil.rmtree(package)
                if created_data and not any(DATA.iterdir()):DATA.rmdir()
                if changed_server:run(["systemctl","restart",UNIT])
                rollback=wait_health()
            except BaseException:rollback=False
            print("ROLLBACK="+("PASS" if rollback else "NEEDS_OPERATOR")+"; PILLOW_MAY_REMAIN=YES",flush=True)
            raise Stop("INSTALL_NOT_COMPLETED") from None


if __name__=="__main__":
    try:main()
    except Stop as exc:
        print("STOP="+str(exc),file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print("STOP="+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
