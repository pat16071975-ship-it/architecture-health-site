#!/usr/bin/env python3
"""PR327 restricted AZ BAZE publication; no IDENT, SQL or nginx actions."""
import argparse
import base64
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import tempfile
import time

BASE = "d01126f9dab5ad4001fbbd55af4a3080427fe222"
HEAD = "d5a90447413a70144424fb97e5f02ae39f4cd85a"
PAYLOAD_SHA = "1adcfebf9ec234e3c71f1107447de5877966d565d1005ab11e422f827840301b"
ROOT = Path("/opt/az-baze-auth")
SITE = Path("/var/www/az-baze.ru")
BACKUPS = Path("/var/backups/az-baze")
UNIT = "az-baze-auth"
HOST = "az-baze.ru"
RECEIVER_BLOB = "1c04d904bfad13cb569b7a9fd9b74be5f37664ba"
EXPECTED = [["assets/ident-service-alert.js","f2124643617e293e4ec02004d91e84c157ca969b","80836dadc12c6b4415a118c918134c7c0849b87a",3104],["az-baze-auth/attention.py","bb2f0493b361ffd7c7ef7f557c745b911988dc40","73b79082ed882b4aa7d92f07883e23157e2e141b",24570],["az-baze-auth/report_storage.py","e104667962b510ec2581fef0da6b98fc636731ed","e2cd832cdb8433fb225f73cb31a365e7eadf14b3",74909],["az-baze-auth/services_upload.py","8b987dfd298a39db9edf27d803dbca96d6043ed3","0396d9a296735558d52b238c2d4f00d6900495c6",27377],["az-baze-auth/templates/uploads.html","af06d68a1d53efbb9df5fb502218486e0f0a5b73","34b1bd93cb5d03f3bc6d4bd3252f15b33b232de0",58027],["reports/doctor-balance.js","a137194411374afac45969290d041f30f526c00d","8e4ba60dc5b4d478cda55fadbc4a577ce060591e",14673],["reports/index.html","f9d81469b7bf3224656220d54411a7b7d722332b","4fd2d24943b36021c27353b552c6d27bbbe3f517",32052],["reports/menu.html","d215b4ff2a12e787a6ed5b66ae3ef04c4ccdf3e5","c47787de43c0484dc4ea8c5324ea7684d67dd7a0",10280],["reports/period-view.js","c896c89f747ae8faad0041fc43819ab3cd47a05f","57750ac88d405179f944a10b04580942818b6b02",75542]]

def need(ok, code):
    if not ok:
        raise RuntimeError(code)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def regular(path):
    need(path.is_absolute() and path.resolve(strict=True) == path, "PATH_" + path.name)
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, "FILE_TYPE_" + path.name)
    data = path.read_bytes()
    t = path.lstat()
    need((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns) ==
         (t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns), "FILE_RACE_" + path.name)
    return data, (s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode))

def destination(path):
    if path.startswith("az-baze-auth/"):
        return ROOT / path.removeprefix("az-baze-auth/")
    return SITE / path

def payload(path):
    raw = path.read_bytes()
    need(len(raw) < 2_000_000 and sha(raw) == PAYLOAD_SHA, "PACKAGE_SHA")
    d = json.loads(raw)
    need(d["format"] == "az-pr327-runtime-v1" and d["base"] == BASE and d["head"] == HEAD, "PACKAGE_BINDING")
    need(len(d["files"]) == len(EXPECTED) == 9, "FILE_COUNT")
    out = []
    for row, expected in zip(d["files"],EXPECTED):
        name,old,new,size = expected
        need((row["path"],row["base_blob"],row["target_blob"],row["size"]) ==
             (name,old,new,size), "PACKAGE_MANIFEST")
        data = base64.b64decode(row["base64"], validate=True)
        need(len(data) == size and sha(data) == row["sha256"] and blob(data) == new, "TARGET_HASH_" + name)
        if name.endswith(".py"):
            compile(data,name,"exec")
        out.append((destination(name),old,new,data))
    return out

def replace(path, data, meta):
    uid,gid,mode = meta
    fd,tmp = tempfile.mkstemp(prefix=".az327-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchown(stream.fileno(),uid,gid)
            os.fchmod(stream.fileno(),mode)
            os.fsync(stream.fileno())
        os.replace(tmp,path)
        dirfd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
        need(regular(path)==(data,meta),"FILE_READBACK_"+path.name)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)

def command(*args, timeout=30):
    r=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout)
    need(r.returncode==0,"COMMAND_"+Path(args[0]).name)
    return r.stdout

def mainpid():
    return int(command("systemctl","show",UNIT,"--property=MainPID","--value").strip())

def service_paths():
    need(command("systemctl","is-active",UNIT).strip()==b"active","SERVICE_INACTIVE")
    pid=mainpid()
    need(pid>1,"SERVICE_PID")
    proc=Path("/proc")/str(pid)
    need((proc/"cwd").resolve()==ROOT,"RUNTIME_PATH")
    site=SITE
    for raw in (proc/"environ").read_bytes().split(b"\0"):
        key,sep,value=raw.partition(b"=")
        if sep and key==b"AZBAZE_SITE_ROOT":
            site=Path(os.fsdecode(value))
    need(site==SITE and SITE.resolve(strict=True)==SITE,"SITE_PATH")
    return pid

def https(path):
    return command("curl","-q","-sS","--noproxy","*","--proto","=https",
        "--resolve",HOST+":443:127.0.0.1","--connect-timeout","4","--max-time","12",
        "-o","/dev/null","-w","%{http_code}", "https://"+HOST+path).strip()

def health():
    c=http.client.HTTPConnection("127.0.0.1",8001,timeout=5)
    try:
        c.request("GET","/health",headers={"Host":HOST})
        need(c.getresponse().status==200,"HEALTH")
    finally:
        c.close()
    need(https("/login")==b"200","LOGIN")
    need(https("/reports/") in (b"301",b"302",b"303",b"307",b"308",b"401",b"403"),"REPORT_AUTH")
    need(https("/api/ident-bridge/v2/status")==b"401","RECEIVER_AUTH")
    need(blob(regular(ROOT/"ident_az_v2.py")[0])==RECEIVER_BLOB,"RECEIVER_CHANGED")

def wait_health():
    for _ in range(20):
        try:
            service_paths()
            health()
            return
        except (RuntimeError,OSError,ValueError,subprocess.SubprocessError):
            time.sleep(2)
    raise RuntimeError("POSTSTART_HEALTH")

def inspect(entries):
    before=[]
    for path,old,new,data in entries:
        previous,meta=regular(path)
        need(blob(previous)==old,"BASE_MISMATCH_"+path.name)
        before.append((path,previous,meta))
    return before

def backup(before):
    need(BACKUPS.resolve(strict=True)==BACKUPS and BACKUPS.is_dir(),"BACKUP_ROOT")
    directory=Path(tempfile.mkdtemp(prefix="pr327-physical-",dir=BACKUPS))
    rows=[]
    for i,(path,data,meta) in enumerate(before):
        target=directory/f"{i:02d}.before"
        target.write_bytes(data)
        need(target.read_bytes()==data,"BACKUP_READBACK")
        rows.append({"path":str(path),"file":target.name,"sha256":sha(data),"uid_gid_mode":meta})
    receipt=directory/"manifest.json"
    receipt.write_text(json.dumps({"base":BASE,"head":HEAD,"files":rows},indent=2)+"\n")
    for item in directory.iterdir():
        with item.open("rb") as stream:
            os.fsync(stream.fileno())
    dirfd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
    print("BACKUP="+str(directory),flush=True)
    return directory

def apply(entries):
    need(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","WRONG_HOST")
    os.umask(0o077)
    need(BACKUPS.resolve(strict=True)==BACKUPS,"BACKUP_PATH")
    lock=BACKUPS/".pr327-install.lock"
    with os.fdopen(os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),"rb+") as held:
        fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
        pid=service_paths()
        health()
        before=inspect(entries)
        need(service_paths()==pid,"SERVICE_RESTARTED")
        directory=backup(before)
        attempted=False
        changed=False
        try:
            attempted=True
            command("systemctl","stop",UNIT)
            need(mainpid()==0,"SERVICE_NOT_STOPPED")
            need(inspect(entries)==before,"BASE_CHANGED_DURING_STOP")
            need(blob(regular(ROOT/"ident_az_v2.py")[0])==RECEIVER_BLOB,"RECEIVER_CHANGED")
            for (path,_,_,data),(_,_,meta) in zip(entries,before):
                changed=True
                replace(path,data,meta)
            command("systemctl","start",UNIT)
            wait_health()
            for path,_,expected,_ in entries:
                need(blob(regular(path)[0])==expected,"TARGET_READBACK_"+path.name)
            print("AZ_PR327=PASS; HEAD="+HEAD+"; RUNTIME_FILES=9; SOURCE_HASHES=PASS")
            print("SERVICE=ACTIVE; HEALTH=OK; LOGIN=PASS; AUTH_REDIRECT=PASS; RECEIVER=UNCHANGED")
            print("INSTALLER_SQL=NONE; IDENT=UNCHANGED; NGINX=UNCHANGED; MERGE=NONE")
        except Exception:
            try:
                if changed:
                    command("systemctl","stop",UNIT)
                    need(mainpid()==0,"ROLLBACK_SERVICE_NOT_STOPPED")
                    for i,(path,data,meta) in enumerate(before):
                        saved=(directory/f"{i:02d}.before").read_bytes()
                        need(saved==data,"ROLLBACK_BACKUP_HASH")
                        replace(path,saved,meta)
                if attempted:
                    command("systemctl","start",UNIT)
                    wait_health()
                if changed:
                    need(inspect(entries)==before,"ROLLBACK_VERIFY")
                print("ROLLBACK=PASS; BACKUP_PRESERVED",flush=True)
            except Exception:
                print("ROLLBACK=STOP; BACKUP="+str(directory),flush=True)
            raise

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("payload",type=Path)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    try:
        entries=payload(args.payload)
        print("PACKAGE=PASS; FILES=9; HEAD="+HEAD,flush=True)
        if args.apply:
            apply(entries)
        else:
            print("MODE=PACKAGE_VERIFY_ONLY; PRODUCTION_CHANGES=NONE")
    except Exception as exc:
        code=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        print("STOP="+code)
        raise SystemExit(1)
