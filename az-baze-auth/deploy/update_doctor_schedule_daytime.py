#!/usr/bin/env python3
"""Change existing timers only; no source, report, payroll or data modifications."""
import fcntl,os,stat,subprocess as sp
from pathlib import Path
ROOT=Path("/etc/systemd/system")
UNITS={
    "az-baze-doctor-economics.timer":("06:00:00","04:15:00"),
    "az-baze-doctor-economics-freshness.timer":("09,12,15,18,21:00:00","*:10,25,40,55:00"),
}
NAME="90-az-daytime-schedule.conf"

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def prop(unit,key):
    return sp.check_output(["systemctl","show",unit,"-p",key,"--value"],text=True,timeout=10).strip()

def ctl(*args):
    sp.run(["systemctl",*args],check=True,timeout=60)

def spec(t):return "*-*-* "+t+" Asia/Novosibirsk"
def content(t):return ("[Timer]\nOnCalendar=\nOnCalendar="+spec(t)+"\nPersistent=false\n").encode()

def verified_calendar(t):
    out=sp.check_output(["systemd-analyze","calendar",spec(t)],text=True,timeout=10)
    norm=next((x.split(":",1)[1].strip() for x in out.splitlines() if "Normalized form:" in x),None)
    need(bool(norm),"CALENDAR_PARSE")
    return norm

def main():
    need(os.geteuid()==0 and os.uname().nodename.split(".")[0]=="vdska","WRONG_HOST")
    norms={u:(verified_calendar(new),verified_calendar(old)) for u,(new,old) in UNITS.items()}
    files={};existing=set()
    for u,(new,old) in UNITS.items():
        need(prop(u,"LoadState")=="loaded" and prop(u,"ActiveState")=="active" and prop(u,"UnitFileState")=="enabled","TIMER_NOT_ACTIVE "+u)
        directory=ROOT/(u+".d");path=directory/NAME
        need(not directory.is_symlink() and (not directory.exists() or directory.is_dir()),"UNSAFE_DROPIN_DIRECTORY "+u)
        value=content(new);files[path]=value
        if os.path.lexists(path):
            z=path.lstat();need(stat.S_ISREG(z.st_mode) and not path.is_symlink() and z.st_uid==0 and path.read_bytes()==value,"EXISTING_DROPIN_CONFLICT "+u)
            existing.add(path)
        before=prop(u,"TimersCalendar")
        need(norms[u][1] in before or (path in existing and norms[u][0] in before),"UNEXPECTED_CURRENT_SCHEDULE "+u)
        need(before.count("OnCalendar=")==1,"MULTIPLE_CURRENT_CALENDARS "+u)
        print("BEFORE "+u+" "+before,flush=True)
    if len(existing)==len(files) and all(norms[u][0] in prop(u,"TimersCalendar") and prop(u,"Persistent")=="no" for u in UNITS):
        print("AZ_DOCTOR_DAYTIME_SCHEDULE=PASS; ALREADY_CONFIGURED; NO_CHANGES",flush=True);return
    created=[];dirs=[]
    try:
        for path,value in files.items():
            if path in existing:continue
            if not path.parent.exists():
                path.parent.mkdir(mode=0o755);dirs.append(path.parent)
                os.chmod(path.parent,0o755)
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
            created.append(path)
            with os.fdopen(fd,"wb") as f:
                os.fchmod(f.fileno(),0o644);f.write(value);f.flush();os.fsync(f.fileno())
        ctl("daemon-reload")
        # Reload only the timers, never trigger the snapshot or payroll service.
        for u in UNITS:ctl("restart",u)
        for u in UNITS:
            after=prop(u,"TimersCalendar")
            need(norms[u][0] in after and after.count("OnCalendar=")==1 and prop(u,"Persistent")=="no" and prop(u,"ActiveState")=="active" and prop(u,"UnitFileState")=="enabled","POST_TIMER_CHECK "+u)
            print("AFTER "+u+" "+after+"; NEXT_UTC="+prop(u,"NextElapseUSecRealtime"),flush=True)
    except BaseException:
        for p in reversed(created):p.unlink(missing_ok=True)
        for directory in reversed(dirs):
            try:directory.rmdir()
            except OSError:pass
        ctl("daemon-reload")
        for u in UNITS:ctl("restart",u)
        print("SCHEDULE_ROLLBACK=PASS",flush=True)
        raise
    print("AZ_DOCTOR_DAYTIME_SCHEDULE=PASS; NOVOSIBIRSK_06_09_12_15_18_21; NO_NIGHT_CATCHUP; EXISTING_SERVICE_CODE_AND_DATA_UNCHANGED; TWO_FIXED_DROPINS",flush=True)

if __name__=="__main__":
    os.umask(0o077)
    with open("/run/lock/az-doctor-company-paid.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
