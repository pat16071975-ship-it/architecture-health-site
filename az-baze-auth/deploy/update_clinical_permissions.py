#!/usr/bin/env python3
"""Add the already defined clinical permission to the installed AZ BAZE editor.
No database migration, new grants, changes to other permissions, or case sharing.
"""
import ast
import hashlib
import http.client
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import time
from types import SimpleNamespace

ROOT=Path("/opt/az-baze-auth")
PY=ROOT/"venv/bin/python"
UNIT="az-baze-auth"
PERM="clinical_presentations_create"
APP="app.py"
FORM="templates/user_form.html"
SITE="clinical_presentations/file_site.py"
MENU="menu_order.py"
MENU_ANCHOR="        ('control', 'Контроль', '/control/'),\n"
MENU_ENTRY="        ('clinical-presentations', 'Клинические презентации', '/clinical-presentations/'),\n"
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/4dde85e95dd0c69f9efb0d03ecbab18d6a6393c6/az-baze-auth/"
OLD={
    APP:("sha256","e263691ad7b4f8722b25b5fef4eead551f9298f970ac5f637ce2cbfbd35aba4f"),
    FORM:("sha256","28d00ec47675f1ec5e26c885128c11caa2d8f71cff4f8a9d5297d03a38edb7b3"),
    SITE:("git","1e8c857d82dab79e67f0f284508a6c5a5da22064"),
}
APP_EDITS=[
    ('    ("accounting", "УЧЕТ"),\n',
     '    ("accounting", "УЧЕТ"),\n    ("clinical_presentations_create", "Клинические презентации"),\n'),
    ('EXPLICIT_PERMISSION_KEYS = set(SURVEY_PERMISSION_KEYS) | set(NN_PERMISSION_KEYS)',
     'EXPLICIT_PERMISSION_KEYS = set(SURVEY_PERMISSION_KEYS) | set(NN_PERMISSION_KEYS) | {"clinical_presentations_create"}'),
    ('else (user_permissions(row) - NN_PERMISSION_KEYS)',
     'else (user_permissions(row) - NN_PERMISSION_KEYS - {"clinical_presentations_create"})'),
    ('or "admins_reopen" in explicit_permissions(user["id"])',
     'or bool(explicit_permissions(user["id"]) & {"admins_reopen", "clinical_presentations_create"})'),
    ('    clean = set(permissions) & SECTION_KEYS\n    db().execute("DELETE FROM permissions WHERE user_id=?", (user_id,))',
     '    clean = set(permissions) & SECTION_KEYS\n    actor = getattr(g, "user", None)\n    if not is_owner(actor):\n        clinical = {"clinical_presentations_create"}\n        clean = (clean - clinical) | (explicit_permissions(user_id) & clinical)\n    db().execute("DELETE FROM permissions WHERE user_id=?", (user_id,))'),
    ('        allowed.discard("admins_reopen")',
     '        allowed.discard("admins_reopen")\n        allowed.discard("clinical_presentations_create")'),
]
FORM_EDITS=[
    ('{% for key,label in sections %}<label class="check">',
     "{% for key,label in sections %}{% if key != 'clinical_presentations_create' or can_manage_nn %}<label class=\"check\">"),
    ('{% else %}{{ label }}{% endif %}</label>{% endfor %}',
     '{% else %}{{ label }}{% endif %}</label>{% endif %}{% endfor %}'),
]


def need(value,message):
    if not value:
        raise RuntimeError(message)


def git_blob(data):
    return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()


def read_regular(path):
    s=path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"UNEXPECTED_FILE_"+path.name)
    return path.read_bytes()


def patch(data,edits):
    for old,new in edits:
        old,new=old.encode(),new.encode()
        need(data.count(old)==1,"PATCH_ANCHOR_MISMATCH")
        data=data.replace(old,new,1)
    return data


def run(args,**kw):
    return subprocess.run([str(x) for x in args],check=True,**kw)


def fetch(stage,name,expected):
    dest=stage/name
    dest.parent.mkdir(parents=True,exist_ok=True)
    run(["curl","-fsSL","--retry","3","--connect-timeout","15",
         "--max-time","120",ORIGIN+name,"-o",dest])
    data=dest.read_bytes()
    need(git_blob(data)==expected,"SOURCE_HASH_"+dest.name)
    return data


def verify_rights(app_code,form_code):
    # Exercise the actual patched functions without importing production app
    # or opening its database. No accounts or grants are created here.
    from jinja2 import Environment, DictLoader
    defs={"selected_permissions","set_permissions","protected_admin_target","user_permissions"}
    module=ast.parse(app_code)
    nodes=[n for n in module.body if isinstance(n,ast.FunctionDef) and n.name in defs]
    need({n.name for n in nodes}==defs,"RIGHTS_FUNCTIONS")
    current={8:set(),9:{PERM}}
    actor={"id":7,"owner":True}
    g=SimpleNamespace(user=actor)
    req=SimpleNamespace(form={"perm_"+PERM:"1","perm_reports":"1"})
    class DB:
        def execute(self,sql,params):
            need(sql.startswith("DELETE FROM permissions"),"UNEXPECTED_TEST_SQL")
            current[params[0]]=set()
        def executemany(self,sql,rows):
            need(sql.startswith("INSERT INTO permissions"),"UNEXPECTED_TEST_SQL")
            for uid,key in rows:current.setdefault(uid,set()).add(key)
    ns=dict(g=g,request=req,SECTION_KEYS={"reports",PERM},NN_PERMISSION_KEYS=set(),
            EXPLICIT_PERMISSION_KEYS={PERM},SURVEY_PERMISSION_KEYS=set(),
            is_owner=lambda u:bool(u and u.get("owner")),
            explicit_permissions=lambda uid:set(current.get(uid,set())),
            control_center=SimpleNamespace(protected_user=lambda *_:False),
            db=DB)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<permission-check>","exec"),ns)
    need(PERM in ns["selected_permissions"](),"OWNER_GRANT_FORM")
    ns["set_permissions"](8,{PERM,"reports"})
    need(PERM in current[8],"OWNER_GRANT")
    g.user={"id":10,"owner":False}
    need(PERM not in ns["selected_permissions"](),"NONOWNER_FORM_GRANT")
    ns["set_permissions"](10,{PERM,"reports"})
    need(PERM not in current[10],"NONOWNER_CANNOT_GRANT")
    ns["set_permissions"](9,{"reports"})
    need(PERM in current[9],"NONOWNER_PRESERVE")
    need(ns["protected_admin_target"]({"id":9}),"PROTECTED_ACCOUNT")
    need(PERM not in ns["user_permissions"]({"id":10,"is_admin":1}),"NO_AUTO_ADMIN_GRANT")
    need(PERM in ns["user_permissions"]({"id":9,"is_admin":0}),"EXPLICIT_ACCESS")
    g.user=actor
    ns["set_permissions"](8,{"reports"})
    need(PERM not in current[8],"OWNER_REVOKE")
    env=Environment(loader=DictLoader({"user_form.html":form_code.decode(),
        "base.html":"{% block content %}{% endblock %}"}),autoescape=True)
    tpl=env.get_template("user_form.html")
    for owner in (True,False):
        rendered=tpl.render(sections=[(PERM,"Клинические презентации")],
                            can_manage_nn=owner,user=None,current_permissions={PERM})
        need(('name="perm_'+PERM+'"') in rendered if owner else
             ('name="perm_'+PERM+'"') not in rendered,"FORM_VISIBILITY")


def status(path):
    c=http.client.HTTPConnection("127.0.0.1",8001,timeout=3)
    try:
        c.request("GET",path,headers={"Host":"az-baze.ru"})
        return c.getresponse().status
    finally:
        c.close()


def healthy():
    for _ in range(20):
        try:
            if status("/health")==200 and status("/clinical-presentations/")==403:
                return True
        except (OSError,http.client.HTTPException):
            pass
        time.sleep(1)
    return False


def replace(path,data):
    st=path.lstat()
    fd,tmp=tempfile.mkstemp(prefix=".azcp-perm-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode))
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def main():
    need(os.geteuid()==0,"ROOT_REQUIRED")
    need(ROOT.resolve()==ROOT,"APP_ROOT")
    old={name:read_regular(ROOT/name) for name in OLD}
    for name,(kind,want) in OLD.items():
        got=git_blob(old[name]) if kind=="git" else hashlib.sha256(old[name]).hexdigest()
        need(got==want,"BASELINE_CHANGED_"+name)
    need(healthy(),"CURRENT_SITE_NOT_HEALTHY")
    new={APP:patch(old[APP],APP_EDITS),FORM:patch(old[FORM],FORM_EDITS)}
    compile(new[APP],APP,"exec")
    verify_rights(new[APP],new[FORM])
    # Also finish the previously requested order-list fix if not applied yet.
    menu=read_regular(ROOT/MENU)
    if menu.count(MENU_ENTRY.encode())==0:
        need(b"'clinical-presentations'" not in menu,"MENU_CATALOG_CONFLICT")
        old[MENU]=menu
        new[MENU]=patch(menu,[(MENU_ANCHOR,MENU_ANCHOR+MENU_ENTRY)])
        compile(new[MENU],MENU,"exec")
    else:
        need(menu.count(MENU_ENTRY.encode())==1,"MENU_CATALOG_DUPLICATE")
    with tempfile.TemporaryDirectory(prefix="azcp-perm-check-") as directory:
        stage=Path(directory)
        new[SITE]=fetch(stage,SITE,"8d81d4cd8d18f8b9ee40fab3a6b49581fdff7cd2")
        fetch(stage,"clinical_presentations/test_file_presentations.py",
              "ff2deae733bf0dfb662f128390855b9c7b24b9c9")
        compile(new[SITE],SITE,"exec")
        for name in (
            "clinical_presentations/__init__.py","clinical_presentations/file_project.py",
            "clinical_presentations/engine.py","clinical_presentations/template_geometry.py",
            "clinical_presentations/assets/logo-black-original.png",
            "clinical_presentations/assets/Montserrat.ttf",
            "templates/clinical_presentations_files.html",
        ):
            target=stage/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(read_regular(ROOT/name))
        run([PY,"-B","-m","clinical_presentations.test_file_presentations"],
            cwd=stage,env={**os.environ,"PYTHONPATH":str(stage)})
    print("CLINICAL_ACCESS_CHECK=PASS; EXISTING_CASE_ISOLATION=PASS",flush=True)
    for name in old:
        need(read_regular(ROOT/name)==old[name],"LIVE_DRIFT_"+name)
    backup=Path(tempfile.mkdtemp(prefix="clinical-permissions-",dir="/var/backups/az-baze"))
    for name in old:
        dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(old[name]);os.chmod(dest,0o600)
    print("BACKUP="+str(backup),flush=True)
    attempted=[]
    try:
        for name in (APP,FORM,SITE,MENU):
            if name in new:
                attempted.append(name);replace(ROOT/name,new[name])
        run(["systemctl","restart",UNIT])
        need(healthy(),"RESTART_HEALTH")
        for name in new:
            need(read_regular(ROOT/name)==new[name],"READBACK_"+name)
        print("CLINICAL_PERMISSION=PASS; CLINICAL_MENU_ORDER=PASS; SERVICE=ACTIVE; NO_GRANTS_CHANGED; NO_DB_MIGRATION")
    except BaseException:
        for name in reversed(attempted):
            observed=read_regular(ROOT/name)
            need(observed in (old[name],new[name]),"ROLLBACK_DRIFT_"+name)
            if observed==new[name]:replace(ROOT/name,old[name])
        run(["systemctl","restart",UNIT])
        print("ROLLBACK="+("PASS" if healthy() else "FAIL"),flush=True)
        raise


if __name__=="__main__":
    main()
