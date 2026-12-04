#!/usr/bin/env python3
"""Guarded AZ v2 placement and later receipt-based registration. Never alter v1."""
import argparse
from contextlib import closing, contextmanager
import fcntl
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

ROOT=Path("/opt/az-baze-auth")
PY=ROOT/"venv/bin/python"
UNIT="az-baze-auth"
HOST="az-baze.ru"
V1_CONFIG=Path("/etc/az-ident006b/config.json")
V1_STORE=Path("/var/lib/az-ident006b/state/ident-shadow.sqlite3")
V1_INCLUDE=Path("/etc/nginx/az-ident006b-locations.conf")
V1_HTTP=Path("/etc/nginx/conf.d/az-ident006b-http.conf")
CONFIG=Path("/etc/az-ident007-az-v2/config.json")
STATE=Path("/var/lib/az-ident007-az-v2/state")
STORE=STATE/"az-v2.sqlite3"
POLICY=CONFIG.parent/"service-policy.json"
ROUTES=Path("/etc/nginx/az-ident007-az-v2-locations.conf")
HTTP=Path("/etc/nginx/conf.d/az-ident007-az-v2-http.conf")
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/3dabc6ab3abddeb9ceed740061b09266e97be42f/az-baze-auth/"
PARSER_ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/7069d6adfd00cc08927c06e841e6b056b4b21dbb/integrations/ident-006-receiver/deploy/nginx_edit.py"
FILES=(
    ("report_storage.py","3d55e7d33391bb2c23cbfe1edf18340a9946f024","0779ce4561fc16a7da24a19919d33e10882784c1",67554),
    ("ident_az_v2.py",None,"694272863ba992ed2e9c1ef4c73ba823ca10d1f4",35191),
    ("ident_az_reports.py",None,"271f660c0b57958c84243197325e2daa33c80012",12401),
)
NGINX_HTTP=b"""# Independent v2 limits; never share the installed v1 zones.
limit_req_zone $binary_remote_addr zone=az_ident007_v2_rate:1m rate=120r/m;
limit_conn_zone $server_name zone=az_ident007_v2_conn:1m;
"""
def route(name,method):
    args_guard='    if ($args != "") { return 404; }\n' if name=="batches" else ""
    return f"""location = /api/ident-bridge/v2/{name} {{
    if ($request_method != {method}) {{ return 405; }}
    if ($scheme != https) {{ return 400; }}
    if ($host != az-baze.ru) {{ return 404; }}
    if ($ssl_server_name != az-baze.ru) {{ return 404; }}
{args_guard}    if ($http_transfer_encoding != "") {{ return 400; }}
    if ($http_content_encoding != "") {{ return 400; }}
    auth_basic off;
    auth_request off;
    access_log off;
    error_log /dev/null crit;
    client_max_body_size 512k;
    client_body_buffer_size 512k;
    client_body_timeout 15s;
    limit_req zone=az_ident007_v2_rate burst=16 nodelay;
    limit_req_status 429;
    limit_conn az_ident007_v2_conn 1;
    limit_conn_status 429;
    proxy_http_version 1.1;
    proxy_request_buffering on;
    proxy_buffering off;
    proxy_pass_request_headers off;
    proxy_set_header Host az-baze.ru;
    proxy_set_header Authorization $http_authorization;
    proxy_set_header Content-Type $http_content_type;
    proxy_set_header Content-Length $content_length;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header Connection close;
    proxy_connect_timeout 3s;
    proxy_send_timeout 20s;
    proxy_read_timeout 40s;
    proxy_next_upstream off;
    proxy_redirect off;
    proxy_intercept_errors off;
    proxy_pass http://127.0.0.1:8001;
}}
"""
NGINX_ROUTES=(route("batches","POST")+route("status","GET")).encode()

def need(ok,code):
    if not ok:
        raise RuntimeError(code)

def blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def absent(path):
    return not os.path.lexists(path)

def read_regular(path):
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"FILE_TYPE_"+path.name)
    return path.read_bytes()

def root_file(path):
    raw=read_regular(path)
    s=path.lstat()
    need(s.st_uid==0 and not s.st_mode&0o022 and path.resolve()==path,"ROOT_FILE_"+path.name)
    return raw

def meta(path):
    s=path.lstat()
    return s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode)

def run(*args,env=None,cwd=None):
    subprocess.run([str(x) for x in args],check=True,env=env,cwd=cwd)

def capture(*args):
    return subprocess.run([str(x) for x in args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout

def active(unit):
    return subprocess.run(["systemctl","is-active","--quiet",unit]).returncode==0

def prop(name):
    return capture("systemctl","show",UNIT,"--property="+name,"--value").decode().strip()

def https(path,method="GET",synthetic=False,discard=False):
    cmd=["curl","-q","-sS","--noproxy","*","--proto","=https","--resolve",HOST+":443:127.0.0.1",
         "--connect-timeout","4","--max-time","12","--request",method]
    if synthetic:
        cmd+=["-H","Authorization: Bearer "+"0"*64]
    if method=="POST":
        cmd+=["-H","Content-Type: application/json","--data-binary","{}"]
    if discard:
        cmd+=["-o","/dev/null"]
    raw=capture(*cmd,"-w","\n%{http_code}","https://"+HOST+path)
    body,_,status=raw.rpartition(b"\n")
    return int(status),body

def site_baseline():
    need(active(UNIT),"AZ_SERVICE_INACTIVE")
    need(active("az-ident006b.socket"),"V1_SOCKET_INACTIVE")
    c=http.client.HTTPConnection("127.0.0.1",8001,timeout=5)
    try:
        c.request("GET","/health",headers={"Host":HOST})
        need(c.getresponse().status==200,"AZ_HEALTH")
    finally:
        c.close()
    root=https("/",discard=True)[0]
    need(root in (200,301,302,303,307,308,401,403),"AZ_HOME")
    status,raw=https("/api/ident-bridge/v1/status")
    need(status==401 and json.loads(raw)=={"error":"UNAUTHORIZED"},"V1_HTTPS")
    return root

def v1_prefix():
    cfg=json.loads(root_file(V1_CONFIG))
    with closing(sqlite3.connect(V1_STORE.as_uri()+"?mode=ro",uri=True,timeout=15)) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        need(c.execute("PRAGMA application_id").fetchone()[0]==0x49423641,"V1_STORE_ID")
        actual=c.execute("SELECT organization_id,source_id,stream_id,source_timezone FROM source_identity WHERE singleton=1").fetchone()
        need(actual==tuple(cfg[k] for k in ("organization_id","source_id","stream_id","source_timezone")),"V1_BINDING")
        n,last=c.execute("SELECT count(*),max(sequence) FROM batches").fetchone()
        need(n==last or (n==0 and last is None),"V1_PREFIX")
    return cfg,n

def nginx_dump():
    raw=capture("/usr/sbin/nginx","-T")
    paths=[Path(x.decode()).resolve(strict=True) for x in re.findall(rb"^# configuration file ([^\r\n]+):\r?$",raw,re.M)]
    return raw,paths

def plan_vhost(parser):
    dump,paths=nginx_dump()
    need(b"/api/ident-bridge/v2/" not in dump and str(ROUTES).encode() not in dump,"V2_ROUTE_EXISTS")
    need(paths.count(V1_INCLUDE)==1,"V1_INCLUDE_NOT_UNIQUE")
    candidates=[]
    for p in sorted(set(paths)):
        if p.parent not in (Path("/etc/nginx/sites-available"),Path("/etc/nginx/conf.d")):
            continue
        raw=root_file(p)
        if str(V1_INCLUDE).encode() not in raw:
            continue
        text=raw.decode("utf-8")
        for server in parser.parse(text):
            if server.words!=["server"] or server.children is None:
                continue
            ch=server.children
            includes=[c for c in ch if c.words==["include",str(V1_INCLUDE)]]
            if not includes:
                continue
            names=[c for c in ch if c.words[0]=="server_name"]
            listens=[c for c in ch if c.words[0]=="listen"]
            need(len(includes)==1 and len(names)==1 and HOST in names[0].words[1:],"V1_VHOST_IDENTITY")
            need(listens and all(parser.tls_443(c.words) for c in listens),"V1_TLS_VHOST")
            need(not any(c.words[0] in ("if","rewrite","return","error_page") for c in ch),"VHOST_REWRITE")
            need(server.close is not None,"VHOST_CLOSE")
            newline="\r\n" if "\r\n" in text else "\n"
            candidate=(text[:server.close]+newline+"    include "+str(ROUTES)+";"+newline+text[server.close:]).encode()
            candidates.append((p,raw,candidate))
    need(len(candidates)==1,"VHOST_NOT_UNIQUE")
    return candidates[0]

def probe_closed():
    # A true HTTPS request must reach the new application routes, not a login
    # redirect, generic 404, or a spoofed client forwarding header.
    for name,method in (("status","GET"),("batches","POST")):
        path="/api/ident-bridge/v2/"+name
        status,body=https(path,method)
        need(status==401 and json.loads(body)=={"error":"UNAUTHORIZED"},"V2_ANONYMOUS_"+name)
        status,body=https(path,method,synthetic=True)
        need(status==503 and json.loads(body)=={"error":"V2_NOT_CONFIGURED"},"V2_CLOSED_"+name)

def replace_file(path,raw,metadata):
    uid,gid,mode=metadata
    fd,temp=tempfile.mkstemp(prefix=".az-ident-v2-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),uid,gid)
            os.fchmod(f.fileno(),mode)
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def sync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def get_source(url,target,want,size):
    run("curl","-fsSL","--retry","3","--connect-timeout","15","--max-time","120","-o",target,url)
    raw=read_regular(target)
    need(len(raw)==size and blob(raw)==want,"SOURCE_HASH_"+target.name)
    return raw

def await_site(root_status):
    for _ in range(20):
        try:
            if site_baseline()==root_status:
                return
        except (RuntimeError,OSError,ValueError,subprocess.SubprocessError):
            pass
        time.sleep(1)
    raise RuntimeError("SITE_RESTART_FAILED")

@contextmanager
def lock():
    fd=os.open("/run/lock/az-ident007-v2-deploy.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,"DEPLOY_LOCK")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def stage():
    root_status=site_baseline()
    _,before=v1_prefix()
    v1_bytes={p:root_file(p) for p in (V1_CONFIG,V1_INCLUDE)}
    # Preserve the exact v1 rate configuration if it has this installed name.
    if not absent(V1_HTTP):
        v1_bytes[V1_HTTP]=root_file(V1_HTTP)
    need(all(absent(p) for p in (CONFIG,STORE,POLICY,ROUTES,HTTP)),"V2_ALREADY_PRESENT")
    old={};new={};metadata={}
    for name,expected,_,_ in FILES:
        path=ROOT/name
        if expected is not None:
            old[path]=read_regular(path)
            need(blob(old[path])==expected,"LIVE_BASELINE_"+name)
            metadata[path]=meta(path)
        else:
            need(absent(path),"V2_FILE_EXISTS_"+name)
            old[path]=None
            metadata[path]=(0,0,0o644)
    with tempfile.TemporaryDirectory(prefix="az-ident-v2-source-") as directory:
        d=Path(directory)
        for name,_,expected,size in FILES:
            raw=get_source(ORIGIN+name,d/name,expected,size)
            compile(raw,name,"exec")
            new[ROOT/name]=raw
        parser=d/"nginx_edit.py"
        get_source(PARSER_ORIGIN,parser,"c503cb662a67442134a0628d506426436c944dbe",5905)
        spec=importlib.util.spec_from_file_location("az_v1_nginx_parser",parser)
        mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod
        spec.loader.exec_module(mod)
        vhost,raw,candidate=plan_vhost(mod)
        # Import only the new modules and existing pure calculators, not app.py.
        env=dict(os.environ,PYTHONPATH=str(d)+":"+str(ROOT),PYTHONDONTWRITEBYTECODE="1")
        for k in ("AZ_IDENT_V2_CONFIG","AZ_IDENT_V2_STORE","AZ_IDENT_V2_SERVICE_POLICY"):
            env.pop(k,None)
        smoke="""from flask import Flask
import ident_az_v2 as v, ident_az_reports as r
a=Flask(__name__);v.register(a)
c=a.test_client()
assert v.configured_store() is None
for p,m in (("status","GET"),("batches","POST")):
    u=v.ROUTE+"/"+p
    x=c.open(u,method=m,base_url="https://az-baze.ru")
    assert x.status_code==401 and x.json=={"error":"UNAUTHORIZED"}
    x=c.open(u,method=m,base_url="https://az-baze.ru",headers={"Authorization":"Bearer "+"0"*64})
    assert x.status_code==503 and x.json=={"error":"V2_NOT_CONFIGURED"}
assert r.project(None,[],[],{},set())==([],[],None)
print("V2_SYNTHETIC_CLOSED_SMOKE=PASS")
"""
        run(PY,"-B","-c",smoke,env=env,cwd=d)
    old.update({vhost:raw,HTTP:None,ROUTES:None})
    new.update({vhost:candidate,HTTP:NGINX_HTTP,ROUTES:NGINX_ROUTES})
    metadata.update({vhost:meta(vhost),HTTP:(0,0,0o644),ROUTES:(0,0,0o644)})
    backup=Path(tempfile.mkdtemp(prefix="ident-az-v2-",dir="/var/backups/az-baze"))
    records=[]
    for i,(p,value) in enumerate(old.items()):
        if value is not None:
            target=backup/f"{i:02d}.before"
            target.write_bytes(value);os.chmod(target,0o600)
            need(target.read_bytes()==value,"BACKUP_READBACK")
        records.append({"path":str(p),"backup":f"{i:02d}.before" if value is not None else None,
                        "before":sha(value) if value is not None else None,"after":sha(new[p]),"metadata":metadata[p]})
    receipt=backup/"manifest.json"
    receipt.write_text(json.dumps(records,indent=2));os.chmod(receipt,0o600)
    print("SOURCE_CHECK=PASS; V1_PREFIX_BEFORE="+str(before),flush=True)
    print("BACKUP="+str(backup),flush=True)
    changed=[];app_stopped=False;nginx_changed=False
    def apply(path):
        previous=old[path]
        need(absent(path) if previous is None else read_regular(path)==previous,"LIVE_DRIFT_"+path.name)
        changed.append(path)
        replace_file(path,new[path],metadata[path])
        need(read_regular(path)==new[path],"READBACK_"+path.name)
    try:
        app_stopped=True
        run("systemctl","stop",UNIT)
        need(not active(UNIT),"AZ_STOP_FAILED")
        for name,_,_,_ in FILES:
            apply(ROOT/name)
        run("systemctl","start",UNIT);app_stopped=False
        await_site(root_status)
        for p in (HTTP,ROUTES,vhost):
            nginx_changed=True
            apply(p)
        capture("/usr/sbin/nginx","-t")
        _,paths=nginx_dump()
        need(all(paths.count(p)==1 for p in (HTTP,ROUTES,vhost,V1_INCLUDE)),"NGINX_INCLUDE")
        run("systemctl","reload","nginx.service")
        for _ in range(15):
            try:
                probe_closed()
                break
            except (RuntimeError,OSError,ValueError,subprocess.SubprocessError):
                time.sleep(1)
        else:
            raise RuntimeError("V2_HTTPS_PROBE_FAILED")
        need(site_baseline()==root_status,"SITE_BASELINE_CHANGED")
        _,after=v1_prefix()
        need(after>=before and all(root_file(p)==b for p,b in v1_bytes.items()),"V1_CHANGED")
        print("V1_PREFIX_AFTER="+str(after),flush=True)
        print("AZ_IDENT_V2_INSTALL=PASS; HTTPS=PASS; UNAUTHORIZED=401; V1_PRESERVED=YES",flush=True)
        print("V2_REGISTRATION=PENDING; DELIVERY=DISABLED; REPORT_PROJECTION=DISABLED",flush=True)
    except BaseException:
        # Restore only our own exact targets. The original v1 configuration
        # and both v1 and business database files are never replaced.
        errors=[]
        try:
            if nginx_changed:
                for p in reversed([p for p in changed if p not in [ROOT/f[0] for f in FILES]]):
                    restore(p,old[p],new[p],metadata[p])
                capture("/usr/sbin/nginx","-t")
                run("systemctl","reload","nginx.service")
        except Exception:
            errors.append("NGINX")
        try:
            if app_stopped or any(p in changed for p in [ROOT/f[0] for f in FILES]):
                run("systemctl","stop",UNIT)
                try:
                    for p in reversed([p for p in changed if p in [ROOT/f[0] for f in FILES]]):
                        restore(p,old[p],new[p],metadata[p])
                finally:
                    run("systemctl","start",UNIT)
            await_site(root_status)
        except Exception:
            errors.append("AZ")
        if errors:
            print("ROLLBACK=STOP; COMPONENTS="+",".join(errors)+"; BACKUP="+str(backup),flush=True)
        else:
            print("ROLLBACK=PASS; BACKUP_PRESERVED",flush=True)
        raise

def restore(path,old,new,metadata):
    if old is None:
        if not absent(path):
            need(read_regular(path)==new,"ROLLBACK_DRIFT_"+path.name)
            path.unlink();sync_dir(path.parent)
    else:
        observed=read_regular(path)
        need(observed in (old,new),"ROLLBACK_DRIFT_"+path.name)
        if observed==new:
            replace_file(path,old,metadata)

def register_receipt(raw):
    # The sender receipt contains only verifier hashes, never bearer secrets.
    sys.path.insert(0,str(ROOT))
    import ident_az_v2 as v2
    for name,_,expected,size in FILES:
        b=read_regular(ROOT/name)
        need(len(b)==size and blob(b)==expected,"V2_INSTALLED_SOURCE")
    need(root_file(HTTP)==NGINX_HTTP and root_file(ROUTES)==NGINX_ROUTES,"V2_NGINX_DRIFT")
    site_baseline();probe_closed()
    cfg,before=v1_prefix()
    need(absent(CONFIG) and absent(STORE) and absent(POLICY),"V2_ALREADY_REGISTERED")
    receipt=v2.json_value(raw)
    v2.fields(receipt,("organization_id","source_id","source_timezone","scope","streams"))
    need(all(receipt[k]==cfg[k] for k in ("organization_id","source_id","source_timezone")),"V1_SOURCE_MISMATCH")
    need(type(receipt["streams"]) is list and len(receipt["streams"])==7,"REGISTRATION_SEVEN_STREAMS")
    config={**receipt,"max_store_bytes":8*1024**3,
            "min_free_bytes":max(512*1024**2,cfg["min_free_bytes"])}
    reg=v2.Registration(config)
    need({s["dataset"] for s in reg.streams.values()}==set(v2.DATA),"REGISTRATION_DATASETS")
    need(cfg["stream_id"] not in reg.streams and
         all(s["token_sha256"]!=cfg["token_sha256"] for s in reg.streams.values()),"V1_CREDENTIAL_REUSE")
    need(prop("User")=="azadmin" and prop("Group")=="www-data","AZ_SERVICE_IDENTITY")
    need(prop("ProtectSystem") in ("no","false","full","yes","true"),"STATE_WRITE_SANDBOX")
    import pwd,grp
    uid=pwd.getpwnam("azadmin").pw_uid;gid=grp.getgrnam("www-data").gr_gid
    need(all(absent(p) for p in (CONFIG.parent,STATE.parent,STATE)),"V2_PARTIAL_INSTALL_EXISTS")
    need(shutil.disk_usage(STATE.parent.parent).free>=config["min_free_bytes"]+32*1024**2,"V2_CAPACITY")
    for p,owner,group,mode in ((CONFIG.parent,0,gid,0o750),(STATE.parent,0,gid,0o750),(STATE,uid,gid,0o700)):
        p.mkdir(mode=mode)
        os.chown(p,owner,group);os.chmod(p,mode)
    candidate=CONFIG.parent/"config.pending.json"
    replace_file(candidate,v2.canonical(config).encode(),(0,gid,0o640))
    env=["env","-i","PATH=/usr/bin:/bin","LANG=C.UTF-8",
         "AZ_IDENT_V2_CONFIG="+str(candidate),"AZ_IDENT_V2_STORE="+str(STORE)]
    run("runuser","-u","azadmin","-g","www-data","--",*env,PY,"-B",ROOT/"ident_az_v2.py","--init")
    smoke="""import ident_az_v2 as v
s=v.configured_store()
for sid in s.reg.streams:
    r=s.status(sid)
    assert r["accepted_batches"]==0 and r["max_sequence"] is None
print("V2_STORE_READBACK=PASS; STREAMS=7; ACCEPTED_BATCHES=0")
"""
    run("runuser","-u","azadmin","-g","www-data","--",*env,PY,"-B","-c",smoke,cwd=ROOT)
    need(absent(CONFIG),"V2_CONFIG_ALREADY_PRESENT")
    os.replace(candidate,CONFIG);sync_dir(CONFIG.parent)
    # Do not discard an initialized store or registration if a later probe
    # fails: real delivery may already have started. Keep the receipt durable.
    for name,method in (("status","GET"),("batches","POST")):
        status,body=https("/api/ident-bridge/v2/"+name,method,synthetic=True)
        need(status==401 and json.loads(body)=={"error":"UNAUTHORIZED"},"V2_REGISTERED_PROBE")
    site_baseline()
    _,after=v1_prefix()
    need(after>=before,"V1_PREFIX_CHANGED")
    print("AZ_IDENT_V2_REGISTER=PASS; STREAMS=7; REPORT_PROJECTION=DISABLED; V1_PRESERVED=YES",flush=True)

def main():
    os.umask(0o077)
    need(os.geteuid()==0 and os.uname().nodename.split(".")[0]=="vdska","ROOT_VDSKA_REQUIRED")
    need(ROOT.resolve()==ROOT,"APP_ROOT")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register-stdin",action="store_true")
    args=parser.parse_args()
    with lock():
        if args.register_stdin:
            raw=sys.stdin.buffer.read(256*1024+1)
            need(0<len(raw)<=256*1024,"REGISTRATION_RECEIPT_SIZE")
            register_receipt(raw)
        else:
            stage()

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # No raw config, received row, credential, or nginx dump in console.
        code=str(exc) if isinstance(exc,RuntimeError) and re.fullmatch(r"[A-Z0-9_.-]+",str(exc)) else type(exc).__name__
        print("AZ_IDENT_V2_STOP="+code,file=sys.stderr,flush=True)
        raise SystemExit(1)
