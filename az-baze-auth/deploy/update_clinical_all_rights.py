#!/usr/bin/env python3
"""Add three explicit cross-presentation capabilities and compact the access form.
No database migration or changes to existing grant rows or presentation files.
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
CLINICAL_KEYS={"clinical_presentations_create", "clinical_presentations_view_all", "clinical_presentations_edit_all", "clinical_presentations_download_all"}
APP="app.py"
FORM="templates/user_form.html"
ORIGIN="https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/3ffa90d77b49bb09e87d0f54f119bb461280d366/az-baze-auth/"
OLD={
    "app.py": [
        "sha256",
        "35b6076adebfb0ee13b4e1f7037df80f716d900f0ada752167e82fb72e17be9d"
    ],
    "templates/user_form.html": [
        "sha256",
        "8622be2b84c576cedca3a3d6dcee05f0da16779438891fc770c27273535cfa2e"
    ],
    "clinical_presentations/file_project.py": [
        "git",
        "a2c7d037304f1096c08cb445c5f72b3d05e19d56"
    ],
    "clinical_presentations/file_site.py": [
        "git",
        "8d81d4cd8d18f8b9ee40fab3a6b49581fdff7cd2"
    ],
    "templates/clinical_presentations_files.html": [
        "git",
        "a44386c4935d4d0f8366963eeb0c49d56d8f69fc"
    ]
}
RUNTIME={
    "clinical_presentations/file_project.py": "40865814ec3fd199ce53dc95f251bc612ed948ff",
    "clinical_presentations/file_site.py": "53666fba3f434bb8c3bc3b4e36d77708fa430601",
    "templates/clinical_presentations_files.html": "86f9b2450a16979da18c93d615dd579dc5c3efe8",
    "clinical_presentations/test_file_presentations.py": "5d1fa9f58af4ff6b32cb773d5a85802ba46b8dd7"
}
APP_EDITS=[
  [
    "    (\"clinical_presentations_create\", \"Клинические презентации\"),\n",
    "    (\"clinical_presentations_create\", \"Клинические презентации\"),\n    (\"clinical_presentations_view_all\", \"Видеть все презентации\"),\n    (\"clinical_presentations_edit_all\", \"Редактировать все презентации\"),\n    (\"clinical_presentations_download_all\", \"Скачивать все презентации\"),\n"
  ],
  [
    "EXPLICIT_PERMISSION_KEYS = set(SURVEY_PERMISSION_KEYS) | set(NN_PERMISSION_KEYS) | {\"clinical_presentations_create\"}",
    "CLINICAL_FILE_PERMISSION_KEYS = {\"clinical_presentations_create\", \"clinical_presentations_view_all\", \"clinical_presentations_edit_all\", \"clinical_presentations_download_all\"}\nEXPLICIT_PERMISSION_KEYS = set(SURVEY_PERMISSION_KEYS) | set(NN_PERMISSION_KEYS) | CLINICAL_FILE_PERMISSION_KEYS"
  ],
  [
    "else (user_permissions(row) - NN_PERMISSION_KEYS - {\"clinical_presentations_create\"})",
    "else (user_permissions(row) - NN_PERMISSION_KEYS - CLINICAL_FILE_PERMISSION_KEYS)"
  ],
  [
    "or bool(explicit_permissions(user[\"id\"]) & {\"admins_reopen\", \"clinical_presentations_create\"})",
    "or bool(explicit_permissions(user[\"id\"]) & ({\"admins_reopen\"} | CLINICAL_FILE_PERMISSION_KEYS))"
  ],
  [
    "        clinical = {\"clinical_presentations_create\"}",
    "        clinical = CLINICAL_FILE_PERMISSION_KEYS"
  ],
  [
    "        allowed.discard(\"clinical_presentations_create\")",
    "        allowed -= CLINICAL_FILE_PERMISSION_KEYS"
  ]
]
FORM_EDITS=[
  [
    "<div class=\"card\">",
    "<style id=\"az-compact-rights\">\n.az-rights-card{padding:18px 20px}\n.az-rights-card .section-title{font-size:19px;margin:0}\n.az-rights-card .field{gap:4px;margin:8px 0}\n.az-rights-card .field input{font-size:13px;padding:7px 9px;border-radius:6px}\n.az-rights-card .field label{font-size:11px}\n.az-rights-card .checks{grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:5px;margin:6px 0 8px}\n.az-rights-card .check{font-size:11.5px;line-height:1.35;gap:6px;padding:5px 8px;min-height:30px;border-radius:6px;align-items:flex-start}\n.az-rights-card .check input[type=checkbox]{flex:0 0 14px;width:14px;height:14px;margin:1px 0 0;accent-color:var(--green)}\n.az-rights-card form h3{font-size:12px!important;font-weight:600;line-height:1.4;margin:13px 0 5px!important;padding:6px 8px;border-left:3px solid var(--green);background:#eee9df;border-radius:3px;color:#354039}\n.az-rights-card .muted{font-size:11px;line-height:1.4;margin:4px 0 8px}\n.az-rights-card .btn{min-height:34px;padding:6px 11px;font-size:11.5px}\n.az-rights-card form>button[type=submit]{margin-top:8px}\n@media(min-width:850px){.az-rights-card .checks{grid-template-columns:repeat(4,minmax(0,1fr))}}\n@media(max-width:600px){.az-rights-card{padding:12px}.az-rights-card .checks{grid-template-columns:repeat(2,minmax(0,1fr))}}\n@media(max-width:360px){.az-rights-card .checks{grid-template-columns:1fr}}\n</style>\n<div class=\"card az-rights-card\">"
  ],
  [
    "    <h3 style=\"margin:24px 0 8px;font-size:15px\">Доступ к разделам</h3>\n    <div class=\"checks\">\n      {% for key,label in sections %}{% if key != 'clinical_presentations_create' or can_manage_nn %}<label class=\"check\"><input type=\"checkbox\" name=\"perm_{{ key }}\" value=\"1\" {% if key in current_permissions %}checked{% endif %}> {% if key == 'section4' %}Дни рождения сотрудников{% elif key == 'section5' %}Загрузка данных{% else %}{{ label }}{% endif %}</label>{% endif %}{% endfor %}\n    </div>",
    "    {% for group, heading in [('main','Доступ к разделам'),('clinical','Клинические презентации'),('medical','Медрасходка'),('ztl','ЗТЛ'),('fin','Финмодель')] %}\n    {% set grouped = namespace(items=[]) %}\n    {% for key,label in sections %}\n      {% set section_group = 'clinical' if key.startswith('clinical_presentations_') else ('medical' if key.startswith('medical_supplies_') else ('ztl' if key.startswith('ztl_') else ('fin' if key.startswith('financial_model_') else 'main'))) %}\n      {% if section_group == group and (group != 'clinical' or can_manage_nn) %}\n        {% set grouped.items = grouped.items + [(key,label)] %}\n      {% endif %}\n    {% endfor %}\n    {% if grouped.items %}\n    <h3 class=\"rights-heading\">{{ heading }}</h3>\n    <div class=\"checks\">\n      {% for key,label in grouped.items %}<label class=\"check\"><input type=\"checkbox\" name=\"perm_{{ key }}\" value=\"1\" {% if key in current_permissions %}checked{% endif %}> <span>{% if key == 'section4' %}Дни рождения сотрудников{% elif key == 'section5' %}Загрузка данных{% else %}{{ label }}{% endif %}</span></label>{% endfor %}\n    </div>\n    {% if group == 'clinical' %}<p class=\"muted\">Первое право открывает раздел и даёт полный доступ к своим презентациям. Дополнительные права относятся к чужим презентациям. Редактирование и скачивание также позволяют открыть презентацию для соответствующего действия.</p>{% endif %}\n    {% endif %}\n    {% endfor %}"
  ]
]
EXPECTED_APP="b8ed3909ca084c304a453abce5f9ae8db82df0d15a5e749035d26877c1fab944"
EXPECTED_FORM="0bc3736ad37176bf6b90ece6be77d74c9f62d64a1eef3baf5e712d8b74a32080"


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
    from jinja2 import Environment, DictLoader
    defs={"selected_permissions","set_permissions","protected_admin_target","user_permissions"}
    module=ast.parse(app_code)
    nodes=[n for n in module.body if isinstance(n,ast.FunctionDef) and n.name in defs]
    need({n.name for n in nodes}==defs,"RIGHTS_FUNCTIONS")
    current={8:set(),9:set(CLINICAL_KEYS)}
    actor={"id":7,"owner":True}
    g=SimpleNamespace(user=actor)
    req=SimpleNamespace(form={"perm_"+key:"1" for key in CLINICAL_KEYS|{"reports"}})
    class DB:
        def execute(self,sql,params):
            need(sql.startswith("DELETE FROM permissions"),"UNEXPECTED_TEST_SQL")
            current[params[0]]=set()
        def executemany(self,sql,rows):
            need(sql.startswith("INSERT INTO permissions"),"UNEXPECTED_TEST_SQL")
            for uid,key in rows:current.setdefault(uid,set()).add(key)
    ns=dict(g=g,request=req,SECTION_KEYS={"reports"}|CLINICAL_KEYS,
            NN_PERMISSION_KEYS=set(),CLINICAL_FILE_PERMISSION_KEYS=CLINICAL_KEYS,
            EXPLICIT_PERMISSION_KEYS=CLINICAL_KEYS,SURVEY_PERMISSION_KEYS=set(),
            is_owner=lambda u:bool(u and u.get("owner")),
            explicit_permissions=lambda uid:set(current.get(uid,set())),
            control_center=SimpleNamespace(protected_user=lambda *_:False),db=DB)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<permission-check>","exec"),ns)
    need(CLINICAL_KEYS<=ns["selected_permissions"](),"OWNER_FORM_ALL")
    ns["set_permissions"](8,CLINICAL_KEYS|{"reports"})
    need(current[8]==CLINICAL_KEYS|{"reports"},"OWNER_GRANTS")
    g.user={"id":10,"owner":False}
    need(not (CLINICAL_KEYS & ns["selected_permissions"]()),"NONOWNER_FORM_GRANTS")
    ns["set_permissions"](10,CLINICAL_KEYS|{"reports"})
    need(current[10]=={"reports"},"NONOWNER_CANNOT_GRANT")
    ns["set_permissions"](9,{"reports"})
    need(current[9]==CLINICAL_KEYS|{"reports"},"NONOWNER_PRESERVE")
    need(ns["protected_admin_target"]({"id":9}),"PROTECTED_ACCOUNT")
    need(not (CLINICAL_KEYS & ns["user_permissions"]({"id":10,"is_admin":1})),"NO_AUTO_ADMIN_GRANT")
    need(CLINICAL_KEYS<=ns["user_permissions"]({"id":9,"is_admin":0}),"EXPLICIT_ACCESS")
    g.user=actor
    for keep in CLINICAL_KEYS:
        ns["set_permissions"](8,{keep,"reports"})
        need(current[8]=={keep,"reports"},"INDEPENDENT_GRANT")
    ns["set_permissions"](8,{"reports"})
    need(current[8]=={"reports"},"OWNER_REVOKE")
    env=Environment(loader=DictLoader({"user_form.html":form_code.decode(),
        "base.html":"{% block content %}{% endblock %}"}),autoescape=True)
    tpl=env.get_template("user_form.html")
    sections=[("reports","Reports"),("medical_supplies_edit","Med"),("ztl_orders","ZTL"),
              ("financial_model_edit","Fin"),("section4","Birthday"),("extra_section","Other")]
    sections += [(k,k) for k in sorted(CLINICAL_KEYS)]
    for owner in (True,False):
        rendered=tpl.render(sections=sections,can_manage_nn=owner,user=None,current_permissions=CLINICAL_KEYS)
        need('id="az-compact-rights"' in rendered,"COMPACT_STYLE")
        for key,_ in sections:
            needle='name="perm_'+key+'"'
            expected=0 if key in CLINICAL_KEYS and not owner else 1
            need(rendered.count(needle)==expected,"FORM_VISIBILITY_"+key)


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
    need(hashlib.sha256(new[APP]).hexdigest()==EXPECTED_APP,"APP_PATCH_HASH")
    need(hashlib.sha256(new[FORM]).hexdigest()==EXPECTED_FORM,"FORM_PATCH_HASH")
    compile(new[APP],APP,"exec")
    verify_rights(new[APP],new[FORM])
    with tempfile.TemporaryDirectory(prefix="azcp-all-rights-check-") as directory:
        stage=Path(directory)
        for name,want in RUNTIME.items():
            raw=fetch(stage,name,want)
            if name.endswith(".py"):compile(raw,name,"exec")
            if "/test_" not in name:new[name]=raw
        for name in (
            "clinical_presentations/__init__.py","clinical_presentations/engine.py",
            "clinical_presentations/template_geometry.py",
            "clinical_presentations/assets/logo-black-original.png",
            "clinical_presentations/assets/Montserrat.ttf",
        ):
            target=stage/name
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(read_regular(ROOT/name))
        run([PY,"-B","-m","clinical_presentations.test_file_presentations"],
            cwd=stage,env={**os.environ,"PYTHONPATH":str(stage)})
    print("CLINICAL_ALL_RIGHTS_CHECK=PASS; OWN_PRESENTATIONS_FULL_ACCESS=PASS; COMPACT_FORM=PASS",flush=True)
    for name in old:
        need(read_regular(ROOT/name)==old[name],"LIVE_DRIFT_"+name)
    backup=Path(tempfile.mkdtemp(prefix="clinical-all-rights-",dir="/var/backups/az-baze"))
    for name in old:
        dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(old[name]);os.chmod(dest,0o600)
    print("BACKUP="+str(backup),flush=True)
    attempted=[]
    try:
        for name in new:
            attempted.append(name);replace(ROOT/name,new[name])
        run(["systemctl","restart",UNIT])
        need(healthy(),"RESTART_HEALTH")
        for name in new:
            need(read_regular(ROOT/name)==new[name],"READBACK_"+name)
        print("CLINICAL_ALL_RIGHTS=PASS; COMPACT_ACCESS_FORM=PASS; SERVICE=ACTIVE; NO_GRANTS_CHANGED; NO_DB_MIGRATION")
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
