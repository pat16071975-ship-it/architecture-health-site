#!/usr/bin/env python3
"""PR328 restricted AZ BAZE publication; read-only database access; no IDENT or nginx actions."""
import argparse
import grp
import sqlite3
import sys
from types import SimpleNamespace, ModuleType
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

BASE = "d5a90447413a70144424fb97e5f02ae39f4cd85a"
HEAD = "6cbf4353e57c61775a519f59ddc68dee160cee73"
PAYLOAD_SHA = "ec24faf43839559716f3627322bb9127e3576d9eed8694d8f2b846b40ca3a989"
ROOT = Path("/opt/az-baze-auth")
SITE = Path("/var/www/az-baze.ru")
BACKUPS = Path("/var/backups/az-baze")
UNIT = "az-baze-auth"
HOST = "az-baze.ru"
RECEIVER_BLOB = "1c04d904bfad13cb569b7a9fd9b74be5f37664ba"
EXPECTED = [["az-baze-auth/report_storage.py","e2cd832cdb8433fb225f73cb31a365e7eadf14b3","aa991859c35b92118dae942d02056217b44ffd2b",77302]]
DB = Path("/var/lib/az-baze/auth.db")
CONFIG = DB.parent / "paid-period-confirmations-v1.json"
APPROVED_SHA = "8fe1f6e18ffa04c081d67b5011fe1ec20fc12f0dec678a25b61bb7a634679b69"
HELPER_BLOB = "dc3f409877e6d28bfbba4a90bd539e99f01b76cb"
APPROVED_BACKUP = Path("/var/lib/az-baze/backups/paid-history-20261029T061609Z-ko5p_bus/configuration.json")
BALANCE_BLOB = "8e4ba60dc5b4d478cda55fadbc4a577ce060591e"
SELECTIONS = (
    ("period","2026-01-05","2026-01-31","2026-10-28T15:28:19.184976+00:00","2026-01"),
    ("period","2026-02-02","2026-02-28","2026-10-28T15:28:09.486699+00:00","2026-02"),
    ("period","2026-03-02","2026-03-31","2026-10-28T15:27:57.066651+00:00","2026-03"),
    ("snapshot","2026-05-01","2026-05-30","2026-10-28T15:27:28.184442+00:00","2026-05"),
)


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
    name,old,new,size = EXPECTED[0]
    need(len(raw)==size and sha(raw)==PAYLOAD_SHA and blob(raw)==new,"PACKAGE_SHA")
    compile(raw,name,"exec")
    return [(destination(name),old,new,raw)]

def read_config():
    if not os.path.lexists(CONFIG):
        return None
    data,meta = regular(CONFIG)
    need(meta[0]==0 and meta[2] in (0o600,0o640),"CONFIG_PERMISSIONS")
    return data,meta

def load_helper():
    data,_ = regular(ROOT/"paid_period_confirmation.py")
    need(blob(data)==HELPER_BLOB,"CONFIRMATION_HELPER_CHANGED")
    scope={"__name__":"isolated_confirmation"}
    exec(compile(data,"paid_period_confirmation.py","exec"),scope)
    return SimpleNamespace(**scope)

def serialize(entries):
    return (json.dumps({"version":1,"confirmations":sorted(entries,key=lambda e:e["reportMonth"])},
                       ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()

def approved_original(helper, current):
    if current and sha(current[0])==APPROVED_SHA:
        return helper.validate_config(json.loads(current[0]))
    if os.path.lexists(APPROVED_BACKUP):
        raw,meta=regular(APPROVED_BACKUP)
        need(meta[0]==0 and not meta[2]&0o077,"APPROVED_BACKUP_PERMISSIONS")
        if sha(raw)==APPROVED_SHA:
            return helper.validate_config(json.loads(raw))
    return []

def plan_config(conn, helper, current):
    # First reproduce the exact originally approved binding. If only the
    # import timestamp changed, allow the identical original file and
    # payload fingerprints to prove the same source. No changed data are
    # rebound automatically. No arbitrary expansion of a different report.
    sources=helper.read_sources(conn)
    entries=[]
    fields=("kind","sourceFrom","sourceTo","importedAt")
    exact=True
    for kind,start,end,stamp,month in SELECTIONS:
        matches=[row for row in sources if tuple(row[k] for k in fields)==(kind,start,end,stamp)]
        if len(matches)!=1:
            exact=False
            break
        row=matches[0]
        if (row["payload"].get("paid_patient_evidence_complete") is not True
                or not isinstance(row["payload"].get("paid_patients"),dict)):
            exact=False
            break
        entries.append(helper.make_confirmation(row,month))
    approved=serialize(entries)
    original=entries if exact and sha(approved)==APPROVED_SHA else approved_original(helper,current)
    if not original:
        raise RuntimeError("ORIGINAL_APPROVED_BINDING_UNAVAILABLE")
    original_by_month={row["reportMonth"]:row for row in original}
    entries=[]
    for kind,start,end,stamp,month in SELECTIONS:
        prior=original_by_month.get(month)
        need(prior is not None and (prior["kind"],prior["sourceFrom"],prior["sourceTo"],prior["importedAt"])
             ==(kind,start,end,stamp),"ORIGINAL_BINDING_MISMATCH_"+month)
        candidates=[row for row in sources if tuple(row[k] for k in fields[:3])==(kind,start,end)]
        matches=[row for row in candidates if row["sourceSha256"]==prior["sourceSha256"]
                 and row["payloadSha256"]==prior["payloadSha256"]]
        if len(matches)!=1:
            print("APPROVED_SOURCE_COMPARE="+json.dumps({"month":month,"range_matches":len(candidates),
                "source_hash_matches":sum(row["sourceSha256"]==prior["sourceSha256"] for row in candidates),
                "payload_hash_matches":sum(row["payloadSha256"]==prior["payloadSha256"] for row in candidates),
                "exact_source_matches":len(matches)}),flush=True)
            raise RuntimeError("APPROVED_CONTENT_CHANGED_"+month)
        row=matches[0]
        need(row["payload"].get("paid_patient_evidence_complete") is True
             and isinstance(row["payload"].get("paid_patients"),dict),"PAYER_EVIDENCE_"+month)
        entries.append(helper.make_confirmation(row,month))
    prior=helper.validate_config(json.loads(current[0])) if current else []
    by_month={row["reportMonth"]:row for row in prior}
    for entry in entries:
        month=entry["reportMonth"]
        need(month not in by_month or by_month[month] in (entry,original_by_month[month]),
             "EXISTING_BINDING_CONFLICT_"+month)
        by_month[month]=entry
    combined=list(by_month.values())
    helper.validate_config({"version":1,"confirmations":combined})
    projected=helper.read_sources(conn,combined)
    need({row["confirmedMonth"] for row in projected if row["confirmedMonth"]} >=
         {x[4] for x in SELECTIONS},"APPROVED_BINDINGS_NOT_EFFECTIVE")
    raw=current[0] if current and sorted(prior,key=lambda e:e["reportMonth"])==sorted(combined,key=lambda e:e["reportMonth"]) else serialize(combined)
    meta=current[1] if current else (0,grp.getgrnam("www-data").gr_gid,0o640)
    return raw,meta

def source_diagnostics(conn, helper):
    # Only calendar bounds, import stamps and evidence flags. No hashes of
    # private content, raw reports, patient names or individual tokens.
    sources=helper.read_sources(conn)
    for kind,start,end,stamp,month in SELECTIONS:
        rows=[row for row in sources if row["sourceFrom"][:7]==month]
        print("HISTORICAL_SOURCE="+json.dumps({"month":month,"sources":[
            {"kind":row["kind"],"from":row["sourceFrom"],"to":row["sourceTo"],
             "importedAt":row["importedAt"],"original_stamp":row["importedAt"]==stamp,
             "payer_evidence":row["payload"].get("paid_patient_evidence_complete") is True}
            for row in rows]}),flush=True)

def check_projection(conn, target, config, historical=True):
    # Execute only the reviewed target in the installed dependency context.
    # No live app startup, authentication bypass, or database writes.
    import math
    original_connect=sqlite3.connect
    def read_only_connect(path,*args,**kwargs):
        if str(path)==":memory:":
            return original_connect(path,*args,**kwargs)
        need(kwargs.get("uri") and "?mode=ro" in str(path),"WRITE_CONNECTION_BLOCKED")
        c=original_connect(path,*args,**kwargs)
        c.execute("PRAGMA query_only=ON")
        return c
    sqlite3.connect=read_only_connect
    previous_path=list(sys.path)
    previous_module=sys.modules.get("report_storage")
    prior_env={k:os.environ.get(k) for k in ("AZBAZE_DB","AZBAZE_SECRET_KEY")}
    try:
        os.environ["AZBAZE_DB"]=str(DB)
        os.environ["AZBAZE_SECRET_KEY"]="local-read-only-projection"
        sys.path.insert(0,str(ROOT))
        module=ModuleType("report_storage")
        module.__file__=str(ROOT/"report_storage.py")
        sys.modules["report_storage"]=module
        exec(compile(target,module.__file__,"exec"),module.__dict__)
        helper=module.paid_period_confirmation
        previous_load=helper.load_config
        helper.load_config=lambda _: json.loads(config)["confirmations"]
        try:
            intervals=module._paid_patient_intervals(conn)
            counts=module._management_paid_patients_by_date(conn,intervals)
            targets=("2026-01-06","2026-02-06","2026-03-06") if historical else ()
            amounts=module._historical_paid_cash_by_date(conn,
                {day:counts[day] for day in targets if day in counts},intervals=intervals)
            def number(value):
                if isinstance(value,bool) or value is None or value=="":
                    return None
                try:
                    n=float(value)
                    return n if math.isfinite(n) and n>=0 else None
                except (ValueError,TypeError):
                    return None
            def direction(row,key):
                values=row.get(key)
                if not isinstance(values,dict):return None
                nums=[number(v) for v in values.values()]
                return sum(nums) if all(v is not None for v in nums) else None
            for day in targets:
                need(day in counts,"HISTORICAL_PAYER_NOT_RESTORED_"+day)
                p=counts[day]
                raw=conn.execute("SELECT payload FROM report_data WHERE date=?",(day,)).fetchone()
                row=json.loads(raw[0]) if raw else {}
                same=(row.get("date")==day and row.get("_reportSourceDate",day)==day and
                      row.get("_cashAsOf",day)==day)
                values={"medicine":number(row.get("factMedicine")),
                        "dent":direction(row,"dentists"),"structure":direction(row,"clinicDocs")} if same else {}
                for key in ("medicine","dent","structure"):
                    if values.get(key) is None:
                        values[key]=number(amounts.get(day,{}).get(key))
                    need(values[key] is not None or not p[key],"HISTORICAL_NUMERATOR_UNAVAILABLE_"+day+"_"+key)
                print("HISTORICAL_RESULT="+json.dumps({"date":day,"counts":{k:p[k] for k in values},
                    "average":{k:round(values[k]/p[k],2) if p[k] and values[k] is not None else None
                               for k in values}},ensure_ascii=False),flush=True)
            paid=module._management_doctor_paid_periods(conn)
            for rows in module._management_doctor_paid_snapshots(conn).values():
                paid.extend(rows)
            old="Назыров Уктам Алиевич"
            new="Назыров Уктамжон Жумавоевич"
            need(any(old in row["dentists"] for row in paid) and
                 all(new not in row["dentists"] for row in paid),"NAZIROV_PAID_KEY_NOT_RESTORED")
            print("NAZIROV_PAID_KEY=PASS; HISTORICAL_PROJECTION="+("PASS" if historical else "NOT_RESTORED"),flush=True)
        finally:
            helper.load_config=previous_load
    finally:
        sqlite3.connect=original_connect
        sys.path[:]=previous_path
        if previous_module is None:sys.modules.pop("report_storage",None)
        else:sys.modules["report_storage"]=previous_module
        for key,value in prior_env.items():
            if value is None:os.environ.pop(key,None)
            else:os.environ[key]=value

def config_plan(target=None):
    need(DB.resolve(strict=True)==DB and stat.S_ISREG(DB.lstat().st_mode),"DATABASE_PATH")
    helper=load_helper()
    current=read_config()
    c=sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True,timeout=10)
    c.row_factory=sqlite3.Row
    try:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        reason=None
        try:
            candidate=plan_config(c,helper,current)
        except RuntimeError as exc:
            code=str(exc)
            # Restore no configuration when original evidence fails. The
            # independent, already approved runtime fix can still be applied.
            if not code.startswith(("ORIGINAL_APPROVED_BINDING_UNAVAILABLE","ORIGINAL_BINDING_MISMATCH_",
                                    "APPROVED_CONTENT_CHANGED_","PAYER_EVIDENCE_",
                                    "EXISTING_BINDING_CONFLICT_","APPROVED_BINDINGS_NOT_EFFECTIVE")):
                raise
            candidate=current
            reason=code
        if target is not None:
            if reason:
                source_diagnostics(c,helper)
                print("HISTORICAL_BINDING=NOT_CHANGED; REASON="+reason,flush=True)
            raw=candidate[0] if candidate else b'{"version":1,"confirmations":[]}'
            check_projection(c,target,raw,historical=reason is None)
        c.rollback()
        return current,candidate,reason
    finally:
        c.close()

def config_readable(meta, data):
    # Use the service's configured User and Group, not a new account/ACL.
    user=command("systemctl","show",UNIT,"--property=User","--value").strip().decode()
    group=command("systemctl","show",UNIT,"--property=Group","--value").strip().decode()
    if not user or user=="root":
        need(regular(CONFIG)==(data,meta),"CONFIG_READBACK")
        return
    args=["runuser","-u",user]
    if group:args.extend(["-g",group])
    args.extend(["--",str(ROOT/"venv/bin/python"),"-I","-B","-c",
                 "import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())",str(CONFIG)])
    need(command(*args).strip().decode()==sha(data),"SERVICE_CANNOT_READ_CONFIG")

def remove_exact_config(candidate):
    need(read_config()==candidate,"ROLLBACK_CONFIG_CHANGED")
    CONFIG.unlink()
    fd=os.open(CONFIG.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def replace(path, data, meta):
    uid,gid,mode = meta
    fd,tmp = tempfile.mkstemp(prefix=".az328-",dir=path.parent)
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
    dbpath=DB
    for raw in (proc/"environ").read_bytes().split(b"\0"):
        key,sep,value=raw.partition(b"=")
        if sep and key==b"AZBAZE_SITE_ROOT":
            site=Path(os.fsdecode(value))
        if sep and key==b"AZBAZE_DB":
            dbpath=Path(os.fsdecode(value))
    need(site==SITE and SITE.resolve(strict=True)==SITE,"SITE_PATH")
    need(dbpath==DB,"DATABASE_PATH_MISMATCH")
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
    need(blob(regular(SITE/"reports/doctor-balance.js")[0])==BALANCE_BLOB,"BALANCE_CHANGED")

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

def backup(before, current, candidate):
    need(BACKUPS.resolve(strict=True)==BACKUPS and BACKUPS.is_dir(),"BACKUP_ROOT")
    directory=Path(tempfile.mkdtemp(prefix="pr328-physical-",dir=BACKUPS))
    rows=[]
    for i,(path,data,meta) in enumerate(before):
        target=directory/f"{i:02d}.before"
        target.write_bytes(data)
        need(target.read_bytes()==data,"BACKUP_READBACK")
        rows.append({"path":str(path),"file":target.name,"sha256":sha(data),"uid_gid_mode":meta})
    if current:
        (directory/"config.before").write_bytes(current[0])
        need((directory/"config.before").read_bytes()==current[0],"CONFIG_BACKUP_READBACK")
    if candidate:
        (directory/"config.approved").write_bytes(candidate[0])
        need((directory/"config.approved").read_bytes()==candidate[0],"CONFIG_CANDIDATE_BACKUP")
    receipt=directory/"manifest.json"
    receipt.write_text(json.dumps({"base":BASE,"head":HEAD,"files":rows,
        "configPreviouslyAbsent":current is None,"configPreviousMeta":current[1] if current else None,
        "configPreviousSha256":sha(current[0]) if current else None,
        "configTargetSha256":sha(candidate[0]) if candidate else None},indent=2)+"\n")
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
    lock=BACKUPS/".pr328-install.lock"
    with os.fdopen(os.open(lock,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),"rb+") as held:
        fcntl.flock(held,fcntl.LOCK_EX|fcntl.LOCK_NB)
        pid=service_paths()
        health()
        before=inspect(entries)
        current,candidate,reason=config_plan(entries[0][3])
        need(service_paths()==pid,"SERVICE_RESTARTED")
        directory=backup(before,current,candidate)
        attempted=False
        changed=False
        config_changed=False
        try:
            attempted=True
            command("systemctl","stop",UNIT)
            need(mainpid()==0,"SERVICE_NOT_STOPPED")
            need(inspect(entries)==before,"BASE_CHANGED_DURING_STOP")
            need(config_plan()==(current,candidate,reason),"APPROVED_BINDING_CHANGED")
            need(blob(regular(ROOT/"ident_az_v2.py")[0])==RECEIVER_BLOB,"RECEIVER_CHANGED")
            for (path,_,_,data),(_,_,meta) in zip(entries,before):
                changed=True
                replace(path,data,meta)
            if current!=candidate:
                config_changed=True
                replace(CONFIG,*candidate)
            if candidate and reason is None:
                config_readable(candidate[1],candidate[0])
            command("systemctl","start",UNIT)
            wait_health()
            for path,_,expected,_ in entries:
                need(blob(regular(path)[0])==expected,"TARGET_READBACK_"+path.name)
            need(read_config()==candidate,"CONFIG_FINAL_READBACK")
            print("AZ_PR328=PASS; HEAD="+HEAD+"; RUNTIME_FILES=1; SOURCE_HASHES=PASS")
            print("HISTORICAL_BINDING="+("PASS" if reason is None else "NOT_RESTORED")+"; DOCTOR_BALANCE=UNCHANGED; DATABASE_WRITES=NONE")
            print("SERVICE=ACTIVE; HEALTH=OK; LOGIN=PASS; AUTH_REDIRECT=PASS; RECEIVER=UNCHANGED")
            print("INSTALLER_SQL=READ_ONLY; IDENT=UNCHANGED; NGINX=UNCHANGED; MERGE=NONE")
        except Exception:
            try:
                if changed or config_changed:
                    command("systemctl","stop",UNIT)
                    need(mainpid()==0,"ROLLBACK_SERVICE_NOT_STOPPED")
                    for i,(path,data,meta) in enumerate(before):
                        saved=(directory/f"{i:02d}.before").read_bytes()
                        need(saved==data,"ROLLBACK_BACKUP_HASH")
                        replace(path,saved,meta)
                    if config_changed and read_config()!=current:
                        need(read_config()==candidate,"ROLLBACK_CONFIG_CONFLICT")
                        if current is None:
                            remove_exact_config(candidate)
                        else:
                            saved=(directory/"config.before").read_bytes()
                            need(saved==current[0],"ROLLBACK_CONFIG_BACKUP_HASH")
                            replace(CONFIG,saved,current[1])
                if attempted:
                    command("systemctl","start",UNIT)
                    wait_health()
                if changed:
                    need(inspect(entries)==before,"ROLLBACK_VERIFY")
                need(read_config()==current,"ROLLBACK_CONFIG_VERIFY")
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
        print("PACKAGE=PASS; FILES=1; HEAD="+HEAD,flush=True)
        if args.apply:
            apply(entries)
        else:
            print("MODE=PACKAGE_VERIFY_ONLY; PRODUCTION_CHANGES=NONE")
    except Exception as exc:
        code=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        print("STOP="+code)
        raise SystemExit(1)
