#!/usr/bin/env python3
"""One-shot catalogue recovery: no product-code changes, media writes or conversions."""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
from zoneinfo import ZoneInfo

ROOT = Path("/mnt/qnap-obuchenie")
DB = Path("/var/lib/az-baze/auth.db")
CATALOG = Path("/opt/az-baze-auth/knowledge_catalog.py")
CATALOG_BLOB = "5913a73639f517f48737a80667ef3007940a374c"
COLUMNS = ("id", "relative_path", "parent_path", "name", "entry_type", "extension",
           "media_kind", "size_bytes", "modified_at", "hidden", "indexed_at")
KINDS = {".mp4":"video", ".mov":"video", ".mkv":"video", ".avi":"video",
         ".mpeg":"video", ".mts":"video", ".m4a":"audio", ".mp3":"audio",
         ".wav":"audio", ".aac":"audio", ".jpg":"image", ".jpeg":"image",
         ".png":"image", ".webp":"image", ".gif":"image", ".pdf":"pdf",
         ".doc":"document", ".docx":"document", ".ppt":"document", ".pptx":"document",
         ".xls":"document", ".xlsx":"document", ".txt":"document", ".fb2":"document",
         ".zip":"archive", ".rar":"archive", ".7z":"archive"}
TECH_DIRS = {"@Recycle", "@Recently-Snapshot"}

def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)

def say(s):
    print(s, flush=True)

def stable_id(path):
    return hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]

def is_excluded_dir(name, top):
    return name.startswith("._") or name in TECH_DIRS or (top and name == "Скляров")

def scan(root, adopted_dir, adopted_prefix, excluded_root_files):
    now = datetime.datetime.now(ZoneInfo("Asia/Novosibirsk")).isoformat(timespec="seconds")
    files = []
    directories = set()
    adopted = []
    visited = 0
    last_progress = time.monotonic()
    def descend(path, rel):
        nonlocal visited, last_progress
        visited += 1
        if visited == 1 or len(rel.parts) == 1:
            say("SCAN_FOLDER=" + (str(rel) if rel.parts else "."))
        if time.monotonic() - last_progress >= 15:
            say(f"SCAN_PROGRESS directories={visited} materials={len(files)}")
            last_progress = time.monotonic()
        with os.scandir(path) as iterator:
            items = list(iterator)
        # Match only already accepted Wilson originals with their exact MP4 counterparts.
        approved_matches = set()
        if rel == adopted_dir:
            exact = {item.name.casefold(): item for item in items
                     if not item.is_symlink() and item.is_file(follow_symlinks=False)}
            for i in range(1, 5):
                stem = f"{adopted_prefix} {i} часть"
                old = exact.get((stem + ".MOV").casefold())
                new = exact.get((stem + ".mp4").casefold())
                if old and new and new.stat(follow_symlinks=False).st_size > 0:
                    approved_matches.add(old.name)
        for ent in sorted(items, key=lambda x: x.name.casefold()):
            name = ent.name
            if name.startswith("._") or name in TECH_DIRS or ent.is_symlink():
                continue
            child = rel / name
            if ent.is_dir(follow_symlinks=False):
                if not is_excluded_dir(name, not rel.parts):
                    descend(Path(ent.path), child)
                continue
            if not rel.parts and name in excluded_root_files:
                continue
            if name in approved_matches:
                adopted.append(child.as_posix())
                continue
            ext = Path(name).suffix.lower()
            if ext not in KINDS or not ent.is_file(follow_symlinks=False):
                continue
            st = ent.stat(follow_symlinks=False)
            relative = child.as_posix()
            parent = "" if not child.parent.parts else child.parent.as_posix()
            files.append((stable_id(relative), relative, parent, name, "file",
                          ext, KINDS[ext], int(st.st_size), str(int(st.st_mtime)), 0, now))
            while child.parent.parts:
                child = child.parent
                directories.add(child.as_posix())
    descend(root, Path())
    out = []
    for rel in sorted(directories, key=lambda x: (x.count("/"), x.casefold())):
        p = Path(rel)
        out.append((stable_id(rel), rel, "" if not p.parent.parts else p.parent.as_posix(),
                    p.name, "directory", "", "directory", 0, None, 0, now))
    out += files
    require(len({r[1] for r in out}) == len(out), "DUPLICATE_PATH")
    require(len({r[0] for r in out}) == len(out), "DUPLICATE_ID")
    return out, adopted

def read_only(path):
    c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    c.execute("PRAGMA query_only=ON")
    return c

def guard_db(c):
    cols = tuple(r[1] for r in c.execute("PRAGMA table_info(knowledge_entries)"))
    require(cols == COLUMNS, "UNEXPECTED_CATALOG_SCHEMA")
    require(not c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='knowledge_entries'").fetchall(),
            "UNEXPECTED_CATALOG_TRIGGERS")
    require(not c.execute("PRAGMA foreign_key_list(knowledge_entries)").fetchall(),
            "UNEXPECTED_CATALOG_FOREIGN_KEYS")
    require(c.execute("SELECT count(*) FROM knowledge_entries").fetchone()[0] == 0,
            "CATALOG_ALREADY_POPULATED")
    return {t:c.execute("SELECT count(*) FROM " + t).fetchone()[0]
            for t in ("knowledge_policies", "knowledge_video_compat")}

def insert(c, rows, expected):
    c.execute("BEGIN IMMEDIATE")
    try:
        require(guard_db(c) == expected, "CONCURRENT_KNOWLEDGE_CHANGE")
        sql = "INSERT INTO knowledge_entries(" + ",".join(COLUMNS) + ") VALUES(" + ",".join("?" for _ in COLUMNS) + ")"
        c.executemany(sql, rows)
        require(c.execute("SELECT count(*) FROM knowledge_entries").fetchone()[0] == len(rows),
                "COUNT_MISMATCH")
        for t, n in expected.items():
            require(c.execute("SELECT count(*) FROM " + t).fetchone()[0] == n, "POLICY_OR_VIDEO_STATE_CHANGED")
        c.commit()
    except BaseException:
        c.rollback()
        raise

def mount_guard(source, address, interface):
    filesystems = json.loads(subprocess.check_output(
        ["findmnt", "-J", "-M", str(ROOT), "-o", "TARGET,SOURCE,FSTYPE,VFS-OPTIONS"],
        encoding="utf-8"))["filesystems"]
    require(isinstance(filesystems, list) and len(filesystems) == 1, "QNAP_MOUNT_GUARD")
    fs = filesystems[0]
    require(fs.get("target") == str(ROOT) and fs.get("source") == source
            and fs.get("fstype") == "cifs"
            and "ro" in fs.get("vfs-options", "").split(","), "QNAP_MOUNT_GUARD")
    route = subprocess.check_output(["ip", "-4", "route", "get", address], text=True)
    require(f"dev {interface} " in route, "VPN_ROUTE_GUARD")

def service_identity():
    pid = subprocess.check_output(["systemctl", "show", "az-baze-auth", "-p", "MainPID", "--value"], text=True).strip()
    require(pid.isdigit() and int(pid)>0, "NO_LIVE_SERVICE")
    proc = Path("/proc")/pid
    status = {line.split(":")[0]: line.split(":",1)[1].split()
              for line in (proc/"status").read_text().splitlines() if ":" in line}
    env = dict(item.split(b"=",1) for item in (proc/"environ").read_bytes().split(b"\0")
               if item.startswith((b"AZBAZE_DB=", b"AZBAZE_KNOWLEDGE_ROOT=")))
    require(Path(os.fsdecode(env.get(b"AZBAZE_DB", os.fsencode(DB)))).resolve()==DB,
            "DATABASE_PATH_GUARD")
    require(Path(os.fsdecode(env.get(b"AZBAZE_KNOWLEDGE_ROOT", os.fsencode(ROOT))))==ROOT,
            "ROOT_PATH_GUARD")
    return int(status["Uid"][1]), int(status["Gid"][1]), list(map(int,status["Groups"]))

@contextlib.contextmanager
def as_service(uid, gid, groups):
    old_groups, old_gid = os.getgroups(), os.getegid()
    os.setgroups(groups)
    os.setegid(gid)
    try:
        os.seteuid(uid)
        try:
            yield
        finally:
            os.seteuid(0)
    finally:
        os.setegid(old_gid)
        os.setgroups(old_groups)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--adopted-dir", required=True, help="Previously accepted Wilson course relative path")
    parser.add_argument("--adopted-prefix", required=True)
    parser.add_argument("--exclude-root-file", action="append", default=[])
    parser.add_argument("--mount-source", required=True)
    parser.add_argument("--vpn-address", required=True)
    parser.add_argument("--vpn-interface", required=True)
    args = parser.parse_args()
    adopted = Path(args.adopted_dir)
    require(not adopted.is_absolute() and ".." not in adopted.parts, "ADOPTION_PATH_GUARD")
    require(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska", "HOST_GUARD")
    os.umask(0o077)
    payload = CATALOG.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(payload)).encode()+b"\0"+payload).hexdigest()
    require(blob==CATALOG_BLOB, "RUNTIME_CATALOG_BLOB_MISMATCH="+blob)
    mount_guard(args.mount_source,args.vpn_address,args.vpn_interface)
    uid,gid,groups=service_identity()
    with as_service(uid,gid,groups):
        with contextlib.closing(read_only(DB)) as c:
            expected=guard_db(c)
        rows, adopted_paths=scan(ROOT, adopted, args.adopted_prefix, set(args.exclude_root_file))
    stats=collections.Counter(r[6] for r in rows if r[4]=="file")
    say("SCAN_COMPLETE="+json.dumps(dict(stats),ensure_ascii=False,sort_keys=True))
    say("ACCEPTED_OLD_MOV_SKIPPED="+str(len(adopted_paths)))
    require(stats["video"]>0 and len(rows)>0, "EMPTY_SCAN")
    mount_guard(args.mount_source,args.vpn_address,args.vpn_interface)
    require(service_identity()==(uid,gid,groups), "SERVICE_IDENTITY_CHANGED")
    need=2*(DB.stat().st_size+Path(str(DB)+"-wal").stat().st_size if Path(str(DB)+"-wal").exists() else DB.stat().st_size)+64*1024*1024
    require(shutil.disk_usage(DB.parent).free>need, "INSUFFICIENT_BACKUP_SPACE")
    backup=Path(tempfile.mkdtemp(prefix="knowledge-catalog-recovery-",dir=DB.parent))
    os.chown(backup,uid,gid)
    backup_file=backup/"auth-before-index.db"
    try:
        with as_service(uid,gid,groups):
            with contextlib.closing(read_only(DB)) as src, contextlib.closing(sqlite3.connect(backup_file)) as dst:
                require(guard_db(src)==expected, "CONCURRENT_KNOWLEDGE_CHANGE")
                src.backup(dst)
                require(dst.execute("PRAGMA quick_check").fetchall()==[("ok",)], "BACKUP_CHECK_FAILED")
            say("BACKUP="+str(backup_file))
            with contextlib.closing(sqlite3.connect(DB,timeout=10,isolation_level=None)) as c:
                c.execute("PRAGMA foreign_keys=ON")
                insert(c,rows,expected)
        say("CATALOG_RESTORE=PASS; ENTRIES="+str(len(rows))+"; FILES="+str(sum(stats.values()))+"; VIDEO="+str(stats["video"]))
        say("POLICIES_UNCHANGED; VIDEO_STATE_UNCHANGED; QNAP_READ_ONLY; CONVERSION=NONE; SERVICE_RESTART=NONE")
    finally:
        for p in backup.iterdir():
            if p.is_file(): os.chown(p,0,0); os.chmod(p,0o600)
        os.chown(backup,0,0); os.chmod(backup,0o700)

if __name__=="__main__":
    main()
