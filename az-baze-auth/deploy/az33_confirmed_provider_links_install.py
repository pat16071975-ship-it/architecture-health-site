#!/usr/bin/env python3
"""AZ33: guarded update of only service-policy.json from owner-confirmed IDENT IDs.

Never change AZ report history, provider_registry, IDENT, receiver, or application code.
All validation reads are performed as the existing v2 private-store owner.
"""
import collections
import hashlib
import json
import os
import pwd
import socket
import stat
import subprocess
import sys
import tempfile
import fcntl
from pathlib import Path

POLICY=Path("/etc/az-ident007-az-v2/service-policy.json")
STORE=Path("/var/lib/az-ident007-az-v2/state/az-v2.sqlite3")
ROOT=Path("/opt/az-baze-auth")
BACKUPS=Path("/var/backups/az-baze")
LOCK=Path("/run/lock/az-ident007-v2-deploy.lock")
EXPECTED_START="2026-11-04"
# User-confirmed correspondences, with full IDENT dictionary name as an identity guard.
# Administrative identities use EXISTING AZ ignored aliases, not fabricated doctors.
ADDITIONS={
 "9138": ("Назыров Уктамжон Жумавоевич", "Назыров У. Ж.", "dent"),
 "18646": ("Беседина Мария Юрьевна", "Беседина М. Ю.", "dent"),
 "2493": ("Казанцев Леонид Евгеньевич", "Казанцев Л. Е.", "lab"),
 "18419": ("Филатова Анна Дмитриевна", "Филатова А. Д.", "dent"),
 "2688": ("Старшийадминистратор -", "Старшийадминистратор -.", "ignore"),
 "17399": ("Любаева Алена Юрьевна", "Любаева А. Ю.", "structure"),
 "10414": ("Diers Исследования", "Diers И.", "structure"),
 "18789": ("Мамедова Анна Эльшановна", "Мамедова А. Э.", "dent"),
 "18583": ("Контонистова София Георгиевна", "Контонистова С. Г.", "structure"),
 "17710": ("Крылова Анастасия Александровна", "Крылова А. А.", "structure"),
 "18440": ("Иванова Анастасия Владимировна", "Иванова А. В.", "dent"),
 "17087": ("Алатарцева Полина Владиславовна", "Алатарцева П. В.", "structure"),
 "17388": ("Борисовская Алина Игоревна", "Борисовская А. И.", "structure"),
 "2496": ("Администраторы -", "Администраторы -.", "ignore")
}
EXPECTED_PREVIOUS_LINKS=13
EXPECTED_BLOCKED=31

CHILD=r'''
import ast,collections,json,sqlite3,sys
from contextlib import closing
from pathlib import Path
import ident_az_reports as az
import ident_az_v2 as v2

def need(ok,why):
    if not ok: raise RuntimeError(why)
def parse_staff(path):
    tree=ast.parse(path.read_text(encoding="utf-8"))
    nodes={}
    for n in tree.body:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
            nodes[n.targets[0].id]=n.value
    base={k:ast.literal_eval(nodes[k]) for k in ("DENTISTS","STRUCTURE_DOCTORS","LAB_DOCTORS")}
    def staff(node):
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.BitOr):
            return staff(node.left)|staff(node.right)
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=="set" and len(node.args)==1 and isinstance(node.args[0],ast.Name) and node.args[0].id in base:
            return set(base[node.args[0].id])
        if isinstance(node,ast.Set): return ast.literal_eval(node)
        raise RuntimeError("STAFF_LITERAL")
    return base,staff(nodes["KNOWN_STAFF"])
obj=json.load(sys.stdin)
policy=obj["policy"]
additions=obj["additions"]
base,ignored=parse_staff(Path("/opt/az-baze-auth/ident_import.py"))
mappings={"dent":dict(base["DENTISTS"]),"structure":dict(base["STRUCTURE_DOCTORS"]),"lab":dict(base["LAB_DOCTORS"])}
for a in mappings.values(): ignored.difference_update(a)
with closing(sqlite3.connect("file:/var/lib/az-baze/auth.db?mode=ro",uri=True)) as manual:
    manual.execute("PRAGMA query_only=ON")
    if manual.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_registry'").fetchone():
        for source,display,direction in manual.execute("SELECT source_name,display_name,direction FROM provider_registry WHERE direction<>'pending' ORDER BY source_name"):
            for a in mappings.values(): a.pop(source,None)
            ignored.discard(source)
            if direction in mappings: mappings[direction][source]=display
            elif direction=="ignore": ignored.add(source)
    known=az.approved_names(mappings,ignored)
    store=v2.configured_store()
    need(store is not None,"V2_NOT_CONFIGURED")
    with store.connect() as c:
        sid=az.registered_stream(store,"providers_v1")
        need(sid is not None,"PROVIDER_STREAM")
        head=c.execute("SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",(sid,)).fetchone()
        need(head is not None,"PROVIDER_DICTIONARY")
        found={external:json.loads(raw).get("data",{}).get("display_name")
               for external,raw in c.execute("SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,head[0]))
               if external in additions}
        need(len(found)==len(additions),"PROVIDER_IDS_NOT_IN_DICTIONARY")
        for provider,(expected,alias,kind) in additions.items():
            need(found.get(provider)==expected,"IDENT_NAME_MISMATCH_"+provider)
            targets=known.get(alias,set())
            need(len(targets)==1,"EXISTING_AZ_MAPPING_MISSING_"+provider)
            direction,display=next(iter(targets))
            need(direction==kind,"EXISTING_AZ_DIRECTION_MISMATCH_"+provider)
            # Correct FIO has already been confirmed by the owner. Never
            # silently display the known obsolete name after mapping the ID.
            if provider=="9138":
                need(display=="Назыров Уктамжон Жумавоевич" or
                     display=="Назыров Уктам Алиевич" or
                     alias=="Назыров У. Ж.","NAZYROV_RECORD_MISMATCH")
        doctors,laboratory,meta=az.merge_services(
            manual,c,store,policy,[],[],mappings,ignored)
        blocked=collections.Counter(x.get("reason","UNKNOWN")
                                    for x in meta["comparison_days"]
                                    if x["status"]=="blocked")
        result={"automatic_days":len(meta["automatic_days"]),
                "blocked_days":len(meta["blocked_days"]),
                "block_reasons":dict(blocked),
                "approved_id_links":len(policy["provider_links"]),
                "correct_nazyrov_name_in_az":next(iter(known["Назыров У. Ж."]))[1]}
        print(json.dumps(result,ensure_ascii=False,sort_keys=True))
'''
def need(ok,code):
    if not ok:raise RuntimeError(code)
def sha(b):return hashlib.sha256(b).hexdigest()
def regular(path):
    need(path.is_absolute() and not path.is_symlink() and path.is_file(),"PATH_OR_FILE")
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_LINK")
    return path.read_bytes(),s
def atomic(path,raw,mode,uid,gid):
    fd,name=tempfile.mkstemp(prefix=".az33-policy-",dir=path.parent)
    try:
        os.fchmod(fd,mode)
        os.fchown(fd,uid,gid)
        with os.fdopen(fd,"wb") as w:
            w.write(raw);w.flush();os.fsync(w.fileno())
        os.replace(name,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.lexists(name):os.unlink(name)
def verify(policy,store_stat):
    account=pwd.getpwuid(store_stat.st_uid).pw_name
    result=subprocess.run([str(ROOT/"venv/bin/python"),"-B","-c",CHILD],
        cwd=ROOT,user=store_stat.st_uid,group=store_stat.st_gid,
        extra_groups=os.getgrouplist(account,store_stat.st_gid),
        input=json.dumps({"policy":policy,"additions":ADDITIONS},ensure_ascii=False),
        capture_output=True,text=True,timeout=90)
    if result.returncode:
        # No raw patient content, secrets or SQL are returned by this process.
        last=result.stderr.splitlines()[-1] if result.stderr.splitlines() else ""
        code=last.split("RuntimeError: ")[-1] if "RuntimeError: " in last else "SOURCE_VALIDATION_FAILED"
        raise RuntimeError(code if code.isascii() and len(code)<120 else "SOURCE_VALIDATION_FAILED")
    try:
        info=json.loads(result.stdout)
        need(type(info["automatic_days"]) is int and
             type(info["blocked_days"]) is int,"PROJECTION_RECEIPT")
        return info
    except (ValueError,TypeError,KeyError):
        raise RuntimeError("PROJECTION_RECEIPT")
def main():
    need(os.geteuid()==0 and socket.gethostname().split(".")[0]=="vdska","WRONG_HOST")
    os.umask(0o077)
    need(ROOT.is_dir() and BACKUPS.is_dir(),"ROOT_OR_BACKUP")
    health=subprocess.run(["curl","-q","-fsS","--connect-timeout","4",
                           "--max-time","10","http://127.0.0.1:8001/health"],
                           capture_output=True,text=True,timeout=15)
    need(health.returncode==0 and "ok" in health.stdout.lower(),"AZ_NOT_HEALTHY")
    original,meta=regular(POLICY)
    need(meta.st_uid==0 and stat.S_IMODE(meta.st_mode) in (0o600,0o640),"PRIVATE_POLICY")
    old=json.loads(original)
    need(old.get("activate_from")==EXPECTED_START and
         old.get("comparison_from")==EXPECTED_START,"POLICY_DATE_DRIFT")
    need(isinstance(old.get("provider_links"),dict),"POLICY_LINKS")
    store_meta=STORE.lstat()
    need(stat.S_ISREG(store_meta.st_mode) and store_meta.st_nlink==1,"STORE_PATH")
    lockfd=os.open(LOCK,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        current,_=regular(POLICY)
        need(current==original,"POLICY_CHANGED_DURING_START")
        already=set(ADDITIONS).intersection(old["provider_links"])
        need(len(already) in (0,len(ADDITIONS)),"PARTIALLY_MAPPED_IDS")
        if not already:
            need(len(old["provider_links"])==EXPECTED_PREVIOUS_LINKS,"OLD_POLICY_LINKS_CHANGED")
        candidate=dict(old)
        candidate["provider_links"]=dict(old["provider_links"])
        for provider,(name,alias,direction) in ADDITIONS.items():
            previous=candidate["provider_links"].get(provider)
            need(previous in (None,alias),"SOURCE_ID_COLLISION_"+provider)
            candidate["provider_links"][provider]=alias
        before=verify(old,store_meta)
        if not already:
            need(before["blocked_days"]==EXPECTED_BLOCKED,"LIVE_BLOCKED_BASELINE_CHANGED")
        planned=verify(candidate,store_meta)
        print("AZ_POLICY_PREFLIGHT=PASS; EXISTING_DAYS="+str(before["automatic_days"])+
              "; CANDIDATE_DAYS="+str(planned["automatic_days"])+
              "; CANDIDATE_BLOCKED="+str(planned["blocked_days"]),flush=True)
        need(planned["blocked_days"]==0 and planned["automatic_days"]>=32,
             "PROJECTION_NOT_COMPLETE")
        if already:
            need(old==candidate,"LINKS_NOT_IDEMPOTENT")
            print("AZ_POLICY=ALREADY_ACTIVATED; AUTOMATIC_DAYS="+
                  str(planned["automatic_days"])+"; BLOCKED_DAYS=0")
            return
        backup=Path(tempfile.mkdtemp(prefix="pr315-provider-links-",dir=BACKUPS))
        os.chmod(backup,0o700)
        atomic(backup/"service-policy.before",original,0o600,0,0)
        new=(json.dumps(candidate,ensure_ascii=False,separators=(",",":"))+"\n").encode()
        receipt={"before_sha256":sha(original),"after_sha256":sha(new),
                 "provider_id_links_added":len(ADDITIONS),
                 "state":"prepared"}
        def record():
            atomic(backup/"receipt.json",(json.dumps(receipt,sort_keys=True)+"\n").encode(),
                   0o600,0,0)
        record()
        print("AZ_POLICY_BACKUP="+str(backup),flush=True)
        try:
            need(regular(POLICY)[0]==original,"POLICY_CONCURRENT_EDIT")
            atomic(POLICY,new,stat.S_IMODE(meta.st_mode),meta.st_uid,meta.st_gid)
            need(regular(POLICY)[0]==new,"POLICY_READBACK")
            post=verify(candidate,store_meta)
            need(post["blocked_days"]==0 and post["automatic_days"]>=32,
                 "POST_POLICY_PROJECTION")
            receipt.update(state="applied",automatic_days=post["automatic_days"],
                           blocked_days=post["blocked_days"])
            record()
            print("AZ_POLICY=PASS; AUTOMATIC_DAYS="+str(post["automatic_days"])+
                  "; BLOCKED_DAYS=0; PROVIDER_LINKS="+
                  str(post["approved_id_links"])+
                  "; MANUAL_UNCHANGED=YES; IDENT_UNCHANGED=YES; RESTART=NONE; BACKUP="+str(backup))
            print("AZ_NAZYROV_EXISTING_DISPLAY="+post["correct_nazyrov_name_in_az"])
        except BaseException:
            current,_=regular(POLICY)
            if current==new:
                atomic(POLICY,original,stat.S_IMODE(meta.st_mode),meta.st_uid,meta.st_gid)
                need(regular(POLICY)[0]==original,"POLICY_ROLLBACK_READBACK")
                receipt["state"]="rolled_back"
                record()
                print("AZ_POLICY=ROLLED_BACK; BACKUP="+str(backup),file=sys.stderr)
            else:
                print("AZ_POLICY=STOP_CONCURRENT_CHANGE; BACKUP="+str(backup),file=sys.stderr)
            raise
    finally:
        os.close(lockfd)
if __name__=="__main__":
    try:main()
    except Exception as exc:
        reason=str(exc)
        if len(reason)>120 or not reason.isascii():
            reason=type(exc).__name__
        print("AZ_POLICY=STOP; REASON="+reason,file=sys.stderr)
        sys.exit(1)
