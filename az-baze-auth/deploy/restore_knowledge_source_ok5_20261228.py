#!/usr/bin/env python3
"""AZ-KB: restore only the 5 historic 1980-timestamp accepted MP4 registrations.
No media writes, transcoding, cache changes, service/worker changes, or catalog/ACL writes.
"""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from werkzeug.test import EnvironBuilder
from werkzeug.utils import send_file

ROOT = Path("/mnt/qnap-obuchenie")
DB = Path("/var/lib/az-baze/auth.db")
APP = Path("/opt/az-baze-auth")
BLOBS = {"knowledge_catalog.py":"5913a73639f517f48737a80667ef3007940a374c",
         "knowledge_video_compat.py":"0aadec2e8fd3347a93ccb61689e42870cecb214b"}
# Report AZ-VIDEO-COMPAT-20261221-200040-4b36da.txt, exact original SHA-256:
REPORT_SHA256 = "412e7e8615bb38e30f04f5f72b574fc25db8d0c7c0c9f7029efebe1f5eb22a8b"
# Only 5 COMPATIBLE rows skipped by restore250 due to the Windows date 1980-01-01.
# All 5 were previously accepted from batch001. Historic QNAP_MTIME=315511200
# physically recorded for Sklyarov in handover ch14; exact same Windows displayed
# timestamp for the 4 Wilson MP4s. Require this specific epoch (not an mtime bypass).
# Preserve existing catalog mtime, require actual file/catalog equality and historical byte size.
MANIFEST_TEXT = r'''[["143cbf414ced059b0a32dcbc005ed297",785831174,315511200,"yuvj420p","YES"],["f8db7c42d27eb460483eb515a7d12eb2",1050895455,315511200,"yuvj420p","YES"],["26f489cb4f3e3c4b7114e8aa9f94323a",985728625,315511200,"yuvj420p","YES"],["af7f53230e98591448158f465f282ac8",570845531,315511200,"yuvj420p","YES"],["6930d5d05c83b55433830ea3ccc4e6b2",289624276,315511200,"yuv420p","YES"]]
'''
MANIFEST_SHA256 = "fd67acf9823b930c679d5480824e803187388c27286fc7e5ec782bb33d722b71"
MANIFEST = json.loads(MANIFEST_TEXT)
COLUMNS = {
 "knowledge_entries": ("id","relative_path","parent_path","name","entry_type","extension","media_kind","size_bytes","modified_at","hidden","indexed_at"),
 "knowledge_policies": ("relative_path","allow_download","updated_at","updated_by"),
 "knowledge_video_compat": ("entry_id","relative_path","source_size","source_mtime","status","requested_at","updated_at","last_accessed_at","codec_name","pix_fmt","output_size","error"),
}
KNOWN = {'f8db7c42d27eb460483eb515a7d12eb2', '26f489cb4f3e3c4b7114e8aa9f94323a', '6930d5d05c83b55433830ea3ccc4e6b2', 'af7f53230e98591448158f465f282ac8', '143cbf414ced059b0a32dcbc005ed297'}

def say(message):
    print(message, flush=True)

def require(condition, reason):
    if not condition: raise RuntimeError(reason)

def sid(path):
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]

def manifest_guard():
    require(hashlib.sha256(MANIFEST_TEXT.encode()).hexdigest()==MANIFEST_SHA256,"MANIFEST_SHA256")
    require(len(MANIFEST)==5 and {r[0] for r in MANIFEST}==KNOWN,"MANIFEST_SCOPE")
    require(sum(r[1] for r in MANIFEST)==3682925061,"MANIFEST_BYTES")
    require(KNOWN <= {r[0] for r in MANIFEST},"MANIFEST_KNOWN_EXAMPLES")
    require(collections.Counter(r[4] for r in MANIFEST)=={"YES":5},"MANIFEST_FASTSTART")
    for eid,size,mtime,pixel,fast in MANIFEST:
        require(re.fullmatch(r"[a-f0-9]{32}",eid) and type(size) is int and size>64
                and type(mtime) is int and mtime==315511200
                and pixel in ("yuv420p","yuvj420p"),"MANIFEST_ROW")

def guard_mount():
    fs=json.loads(subprocess.check_output(
        ["findmnt","-J","-M",str(ROOT),"-o","TARGET,SOURCE,FSTYPE,VFS-OPTIONS"],encoding="utf-8",timeout=5))["filesystems"]
    require(len(fs)==1 and fs[0].get("target")==str(ROOT)
            and fs[0].get("source")=="//192.168.0.233/обучение"
            and fs[0].get("fstype")=="cifs"
            and "ro" in fs[0].get("vfs-options","").split(","),"QNAP_MOUNT_GUARD")
    route=subprocess.check_output(["ip","-4","route","get","192.168.0.233"],text=True,timeout=5)
    require("dev az-qnap " in route,"QNAP_VPN_GUARD")

def service_identity():
    pid=subprocess.check_output(["systemctl","show","az-baze-auth","-p","MainPID","--value"],text=True,timeout=5).strip()
    require(pid.isdigit() and int(pid)>0,"NO_LIVE_SERVICE")
    proc=Path("/proc")/pid
    status={line.split(":",1)[0]:line.split(":",1)[1].split()
            for line in (proc/"status").read_text().splitlines() if ":" in line}
    env=dict(item.split(b"=",1) for item in (proc/"environ").read_bytes().split(b"\0")
             if item.startswith((b"AZBAZE_DB=",b"AZBAZE_KNOWLEDGE_ROOT=")))
    require(Path(os.fsdecode(env.get(b"AZBAZE_DB",os.fsencode(DB)))).resolve()==DB,"DB_PATH_GUARD")
    require(Path(os.fsdecode(env.get(b"AZBAZE_KNOWLEDGE_ROOT",os.fsencode(ROOT))))==ROOT,"ROOT_PATH_GUARD")
    return int(status["Uid"][1]),int(status["Gid"][1]),list(map(int,status["Groups"]))

@contextlib.contextmanager
def as_service(uid,gid,groups):
    old_groups,old_gid=os.getgroups(),os.getegid()
    os.setgroups(groups)
    try:
        os.setegid(gid)
        try:
            os.seteuid(uid)
            yield
        finally:
            os.seteuid(0)
    finally:
        os.setegid(old_gid)
        os.setgroups(old_groups)

def schema_guard(c):
    for table,cols in COLUMNS.items():
        require(tuple(r[1] for r in c.execute("PRAGMA table_info("+table+")"))==cols,"SCHEMA_GUARD="+table)
        require(not c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(table,)).fetchall(),"TRIGGER_GUARD="+table)
    for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        q='"'+name.replace('"','""')+'"'
        for fk in c.execute("PRAGMA foreign_key_list("+q+")"):
            require(fk[2] not in COLUMNS and name not in COLUMNS,"FOREIGN_KEY_GUARD="+name)

def snapshot(c):
    return {t:[tuple(r) for r in c.execute("SELECT * FROM "+t+" ORDER BY "+cols[0])]
            for t,cols in COLUMNS.items()}

def indexed(data,table):
    return {row[0]:row for row in data[table]}

def ro(path):
    c=sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=10)
    c.execute("PRAGMA query_only=ON")
    return c

def check_entry(row,receipt):
    eid,size,mtime,pixel,fast=receipt
    require(row is not None,"CATALOG_MISSING")
    path=PurePosixPath(row[1])
    require(row[0]==eid==sid(row[1]) and row[1]==path.as_posix()
            and not path.is_absolute() and len(path.parts)>1
            and path.parts[0]!="Скляров" and all(
                p not in (".","..") and not p.startswith(("._","@"))
                and p.casefold() not in ("оригиналы","зуботехническое обучение")
                for p in path.parts),"PATH_GUARD")
    require(row[2]==path.parent.as_posix() and row[3]==path.name
            and row[4]=="file" and row[5]==path.suffix.lower()==".mp4"
            and row[6]=="video" and row[9]==0,"CATALOG_NOT_VISIBLE_MP4")
    require(row[7]==size,"CATALOG_SIZE_MISMATCH")
    require(row[8] is not None and abs(int(row[8])-mtime)<=1,"CATALOG_MTIME_MISMATCH; ACTUAL="+str(row[8]))
    return ROOT/path

def signature(state,entry):
    return state is not None and (state[1],state[2],str(state[3]))==(entry[1],entry[7],str(entry[8]))

def state_decision(state,entry):
    if state is None: return "REGISTER_MISSING"
    if not signature(state,entry): return "STATE_SIGNATURE_MISMATCH"
    if state[4]=="source_ok": return "ALREADY_SOURCE_OK"
    if state[4] in ("pending","error","evicted"): return "RESTORE_"+state[4].upper()
    if state[4] in ("ready","probing","converting"): return "PRESERVE_"+state[4].upper()
    return "UNKNOWN_STATE"

def check_ranges(path,size):
    # Local Werkzeug range reads (two 32-byte ranges only). No public HTTP
    # request, no media processing, no application import or worker.
    for start in (0,size-32):
        with contextlib.closing(EnvironBuilder(path="/",headers={"Range":f"bytes={start}-{start+31}"})) as e:
            response=send_file(path,e.get_environ(),mimetype="video/mp4",
                               download_name=path.name,conditional=True,etag=True,max_age=0)
            try:
                require(response.status_code==206 and response.headers.get("Content-Range")==
                        f"bytes {start}-{start+31}/{size}","LOCAL_RANGE_RESPONSE")
                response.direct_passthrough=False
                require(len(response.get_data())==32,"LOCAL_RANGE_BYTES")
            finally:
                response.close()

def on_timeout(signum,frame):
    raise TimeoutError("MEDIA_READ_TIMEOUT")

def check_media(entry,receipt):
    path=check_entry(entry,receipt)
    require(path.resolve(strict=True)==path,"SOURCE_SYMLINK_OR_DRIFT")
    st=path.stat()
    require(stat.S_ISREG(st.st_mode) and st.st_size==receipt[1]
            and str(int(st.st_mtime))==str(entry[8])
            and abs(int(st.st_mtime)-receipt[2])<=1,"SOURCE_FINGERPRINT_MISMATCH")
    check_ranges(path,st.st_size)
    last=path.stat()
    require((st.st_ino,st.st_size,st.st_mtime_ns)==(last.st_ino,last.st_size,last.st_mtime_ns),
            "SOURCE_CHANGED_DURING_READ")

def verify_scope(data):
    entries=indexed(data,"knowledge_entries")
    states=indexed(data,"knowledge_video_compat")
    verified={}
    outcomes={}
    signal.signal(signal.SIGALRM,on_timeout)
    for i,rec in enumerate(MANIFEST,1):
        eid=rec[0]
        try:
            signal.setitimer(signal.ITIMER_REAL,30)
            entry=entries.get(eid)
            check_entry(entry,rec)
            decision=state_decision(states.get(eid),entry)
            if decision in ("STATE_SIGNATURE_MISMATCH","UNKNOWN_STATE") or decision.startswith("PRESERVE_"):
                outcomes[eid]=decision
            else:
                check_media(entry,rec)
                verified[eid]=(entry,rec)
                outcomes[eid]="VERIFIED_"+decision
        except (RuntimeError, ValueError, OSError) as exc:
            # No files or paths in status report.
            outcomes[eid]=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        finally:
            signal.setitimer(signal.ITIMER_REAL,0)
        if i%1==0:
            say(f"MEDIA_CHECK={i}/{len(MANIFEST)}; VERIFIED={len(verified)}")
    return verified,outcomes

def prepare_transaction(c,backup_data,verified,initial):
    c.execute("BEGIN IMMEDIATE")
    try:
        schema_guard(c)
        before=snapshot(c)
        entries=indexed(before,"knowledge_entries")
        states=indexed(before,"knowledge_video_compat")
        backed_entries=indexed(backup_data,"knowledge_entries")
        backed_states=indexed(backup_data,"knowledge_video_compat")
        outcomes=dict(initial)
        changed=set()
        now=datetime.datetime.now(datetime.timezone.utc).isoformat()
        for eid,(entry,rec) in verified.items():
            state=states.get(eid)
            if entries.get(eid)!=entry or backed_entries.get(eid)!=entry:
                outcomes[eid]="CATALOG_CHANGED_AFTER_CHECK"
                continue
            decision=state_decision(state,entry)
            if decision=="ALREADY_SOURCE_OK" or decision.startswith("PRESERVE_"):
                outcomes[eid]=decision
                continue
            if state!=backed_states.get(eid):
                outcomes[eid]="STATE_CHANGED_AFTER_BACKUP"
                continue
            if decision=="REGISTER_MISSING":
                c.execute("INSERT INTO knowledge_video_compat VALUES("+",".join("?"*12)+")",
                          (eid,entry[1],entry[7],entry[8],"source_ok",now,now,None,"h264",rec[3],None,None))
            elif decision in ("RESTORE_PENDING","RESTORE_ERROR","RESTORE_EVICTED"):
                cur=c.execute("UPDATE knowledge_video_compat SET status='source_ok',updated_at=?,codec_name='h264',pix_fmt=?,output_size=NULL,error=NULL WHERE entry_id=? AND status=?",
                              (now,rec[3],eid,state[4]))
                require(cur.rowcount==1,"UPDATE_COUNT")
            else:
                outcomes[eid]=decision
                continue
            changed.add(eid)
            outcomes[eid]=decision
        after=snapshot(c)
        require(after["knowledge_entries"]==before["knowledge_entries"],"CATALOG_CHANGED")
        require(after["knowledge_policies"]==before["knowledge_policies"],"POLICIES_CHANGED")
        require([r for r in after["knowledge_video_compat"] if r[0] not in changed]==
                [r for r in before["knowledge_video_compat"] if r[0] not in changed],"UNRELATED_VIDEO_STATE_CHANGED")
        final=indexed(after,"knowledge_video_compat")
        for eid in changed:
            row=final[eid]
            entry,rec=verified[eid]
            require(signature(row,entry) and row[4]=="source_ok" and row[8]=="h264"
                    and row[9]==rec[3] and row[10] is None and row[11] is None,"POSTCONDITION")
        guard_mount()
        c.commit()
        return changed,outcomes
    except BaseException:
        c.rollback()
        raise

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",required=True,choices=["AZ-KB-RESTORE5-FD67ACF9"])
    parser.parse_args()
    require(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","HOST_GUARD")
    os.umask(0o077)
    manifest_guard()
    for name,expected in BLOBS.items():
        raw=(APP/name).read_bytes()
        blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        require(blob==expected,"RUNTIME_BLOB_MISMATCH="+name)
    guard_mount()
    identity=service_identity()
    uid,gid,groups=identity
    worker=subprocess.run(["systemctl","show","az-baze-knowledge-video-worker.service",
                           "-p","LoadState","-p","ActiveState","-p","SubState"],text=True,capture_output=True,timeout=5)
    say("WORKER_READ_ONLY="+worker.stdout.strip().replace("\n",";"))
    say("REPORT_SHA256="+REPORT_SHA256+"; MANIFEST_SHA256=PASS; SCOPE=5; NO_CONVERSION")
    with as_service(uid,gid,groups):
        with contextlib.closing(ro(DB)) as c:
            c.execute("BEGIN")
            schema_guard(c)
            data=snapshot(c)
        states=indexed(data,"knowledge_video_compat")
        say("STATE_BEFORE="+json.dumps(collections.Counter(states[x[0]][4] if x[0] in states else "MISSING" for x in MANIFEST),sort_keys=True))
        verified,initial=verify_scope(data)
    guard_mount()
    require(service_identity()==identity,"SERVICE_IDENTITY_CHANGED")
    if not verified:
        for eid,reason in initial.items(): say("SKIP="+eid+"; "+reason)
        raise RuntimeError("NO_VERIFIED_FILES")
    if not any(initial[eid] != "VERIFIED_ALREADY_SOURCE_OK" for eid in verified):
        changed=set()
        outcomes={eid:("ALREADY_SOURCE_OK" if reason=="VERIFIED_ALREADY_SOURCE_OK" else reason)
                  for eid,reason in initial.items()}
        say("BACKUP=NOT_NEEDED_NO_WRITES")
    else:
        wal=Path(str(DB)+"-wal")
        need=2*(DB.stat().st_size+(wal.stat().st_size if wal.exists() else 0))+64*1024*1024
        require(shutil.disk_usage(DB.parent).free>need,"INSUFFICIENT_BACKUP_SPACE")
        backup=Path(tempfile.mkdtemp(prefix="knowledge-restore5-",dir=DB.parent))
        os.chown(backup,uid,gid)
        dest=backup/"auth-before-restore5.db"
        with as_service(uid,gid,groups):
            with contextlib.closing(ro(DB)) as source,contextlib.closing(sqlite3.connect(dest)) as target:
                source.backup(target)
                require(target.execute("PRAGMA quick_check").fetchall()==[("ok",)],"BACKUP_CHECK_FAILED")
                schema_guard(target)
                backup_data=snapshot(target)
            say("BACKUP="+str(dest))
            with contextlib.closing(sqlite3.connect(DB,timeout=10,isolation_level=None)) as c:
                c.execute("PRAGMA foreign_keys=ON")
                changed,outcomes=prepare_transaction(c,backup_data,verified,initial)
    ok=set(changed)|{eid for eid,v in outcomes.items() if v=="ALREADY_SOURCE_OK"}
    for eid,reason in outcomes.items():
        if eid not in ok: say("SKIP="+eid+"; "+reason)
    for eid in sorted(KNOWN):
        say("SAMPLE="+eid+"; "+outcomes[eid])
    say("RESULT="+json.dumps(collections.Counter(outcomes.values()),sort_keys=True))
    say(f"RESTORE5={'PASS' if len(ok)==5 else 'PARTIAL'}; READY_DIRECT={len(ok)}/5; UPDATED={len(changed)}; "
        f"ALREADY={len(ok)-len(changed)}; LOCAL_RANGE_206={len(verified)}/5")
    say("CATALOG_UNCHANGED; ACL_UNCHANGED; UNRELATED_VIDEO_STATE_UNCHANGED; QNAP_READ_ONLY; ORIGINALS_NOT_ACCESSED; CONVERSION=NONE; SERVICE_RESTART=NONE; WORKER_CHANGES=NONE; LIVE_BROWSER_PLAYBACK=PENDING")

if __name__=="__main__":
    main()
