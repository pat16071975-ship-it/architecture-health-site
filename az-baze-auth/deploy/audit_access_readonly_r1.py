"""Static, read-only inventory of deployed AZ BAZE ACL and routes. No imports of app modules."""
import ast, base64, hashlib, json, os, re, sys, zlib
from pathlib import Path
from collections import Counter

ROOT=Path('/opt/az-baze-auth')
SKIP={'venv','.venv','__pycache__','deploy','tests','test','backup','backups','.git','static','templates','data','logs','uploads','node_modules'}
SAFE_ROUTE=re.compile(r'^/[a-zA-Z0-9_./<>:-]*$')
OPTION_NAME=re.compile(r'^(?:SECTIONS|ACCOUNTING_SECTIONS|[A-Z_]*(?:PERMISSION_OPTIONS|PERMISSION_KEYS|CAPABILITY_OPTIONS|ACCESS_OPTIONS|ACL_OPTIONS|RIGHTS_OPTIONS))$')
GUARD_NAME=re.compile(r'(?:^|_)(?:can|has|require|permission|permissions|allowed|access|acl|guard|owner|admin|view_only|readonly|read_only|authorize|authorization|editable|writable)(?:_|$)',re.I)
MUTATION_NAME=re.compile(r'(?:^|_)(?:save|store|write|update|delete|purge|remove|insert|commit|replace|import|upload|create|edit|archive|restore|reset|revoke|grant|assign|apply|confirm|send|submit|publish|restart|sync|refresh|merge|execute|executemany|executescript|mkdir|unlink|rename|touch|open)(?:_|$)',re.I)
SQL_WRITE=re.compile(r'^\s*(?:INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|VACUUM|REINDEX|ATTACH|DETACH)\b',re.I)
SECURE_WORD=re.compile(r'(?:password|secret|token|key|credential|cookie|csrf|auth)',re.I)
def emit(tag,x): print(tag+'='+json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True),flush=True)
def name(x):
    if isinstance(x,ast.Name):return x.id
    if isinstance(x,ast.Attribute):return name(x.value)+'.'+x.attr
    if isinstance(x,ast.Call):return name(x.func)
    return ''
def lit(x,default=None):
    try:return ast.literal_eval(x)
    except (ValueError,TypeError,SyntaxError):return default
def excerpt(s):
    # Only emit permission keys, not arbitrary string literals or credentials.
    return s if isinstance(s,str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,80}',s) else None
def leaf(x):return name(x).rsplit('.',1)[-1]
def labels(x):
    v=lit(x)
    if isinstance(v,(list,tuple,set)):
        out=[]
        for a in v:
            if isinstance(a,(list,tuple)) and len(a)>=2 and excerpt(a[0]) and isinstance(a[1],str) and len(a[1])<=200:
                out.append([a[0],a[1]])
            elif excerpt(a):out.append(a)
        return out
    if isinstance(v,dict):
        return [[k,b] for k,b in v.items() if excerpt(k) and isinstance(b,str) and len(b)<=200]
    return []
def safe_permission_args(call):
    return [v for a in call.args for v in [excerpt(lit(a))] if v is not None][:5]
def safe_path(x):
    v=lit(x)
    # Flask route syntax; avoid printing arbitrary literals.
    return v if isinstance(v,str) and len(v)<=250 and SAFE_ROUTE.fullmatch(v) else '<dynamic>'
def event_details(fn):
    calls=set();guards=set();mut=set();perms=set();sql=set();method_conditions=set()
    for x in ast.walk(fn):
        if isinstance(x,ast.Call):
            n=name(x.func); short=n.rsplit('.',1)[-1]
            if GUARD_NAME.search(short) or short in {'abort','login_required','is_owner','is_admin','user_permissions','require_csrf'}:
                vals=safe_permission_args(x);guards.add(n+('('+','.join(vals)+')' if vals else ''))
                perms.update(vals)
            if MUTATION_NAME.search(short):mut.add(n)
            if short in ('execute','executemany','executescript') and x.args:
                st=lit(x.args[0])
                if isinstance(st,str):
                    m=SQL_WRITE.search(st)
                    if m:sql.add(m.group(0).strip().upper())
            if (n.startswith(('app.','app_core.','core.')) or GUARD_NAME.search(short)) and n:
                calls.add(n)
        if isinstance(x,ast.Compare):
            code=ast.unparse(x)
            if 'request.method' in code:
                method_conditions.update(v for y in ast.walk(x) if isinstance(y,ast.Constant) and (v:=y.value) in ('GET','POST','PUT','PATCH','DELETE'))
            if re.search(r'\b(?:permissions|perms|permission|user_permissions|explicit_permissions)\b',code):
                for y in ast.walk(x):
                    if isinstance(y,ast.Constant) and (v:=excerpt(y.value)):
                        perms.add(v)
    return {'guards':sorted(guards),'permission_literals':sorted(perms),'mutation_calls':sorted(mut),'sql_write':sorted(sql),'method_conditions':sorted(method_conditions)}
def route_decorator(d):
    if not isinstance(d,ast.Call):return None
    n=name(d.func); op=n.rsplit('.',1)[-1]
    if op not in {'get','post','put','patch','delete','route','websocket'} or not d.args:return None
    p=safe_path(d.args[0])
    if p=='<dynamic>' and op not in {'route','websocket'}:return None
    methods=next((lit(k.value) for k in d.keywords if k.arg=='methods'),None)
    if isinstance(methods,(list,tuple,set)):methods=sorted(str(x).upper() for x in methods if str(x).upper() in {'GET','HEAD','POST','PUT','PATCH','DELETE','OPTIONS'})
    else:methods=[op.upper()] if op!='route' else ['GET']
    return [p,methods]
def presentation_dec(d):
    n=name(d.func) if isinstance(d,ast.Call) else name(d)
    if isinstance(d,ast.Call):
        vals=safe_permission_args(d)
        if vals:n+='('+','.join(vals)+')'
    return n or '<dynamic>'
def relative(p,root):return str(p.relative_to(root))
def guard_outline(node):
    # AST shape only. Preserve identifier-like permission names and method
    # names, but redact arbitrary source strings, byte strings and numbers.
    clone=ast.parse(ast.unparse(node)).body[0]
    class Redact(ast.NodeTransformer):
        def visit_Constant(self,n):
            v=n.value
            if isinstance(v,str) and not excerpt(v):return ast.copy_location(ast.Constant('<redacted>'),n)
            if isinstance(v,bytes):return ast.copy_location(ast.Constant('<redacted-bytes>'),n)
            return n
    return ast.unparse(Redact().visit(clone))[:3000]
def run(root,fixture=False):
    catalog=[]; routes=[]; dynamic=[]; hashes={}; helpers=[]; parse_errors=[]; templates=[]
    inventory=[]; ui=[]
    for base,dirs,files in os.walk(root,followlinks=False):
        dirs[:]=sorted(d for d in dirs if d not in SKIP and not d.startswith('.') and not any(k in d.lower() for k in ('backup','test_','archive','snapshot')))
        for f in sorted(files):
            if not f.endswith('.py') or f.startswith(('test_','audit_','update_','fix_','install_','deploy_')):continue
            p=Path(base)/f
            if p.is_symlink():continue
            if p.stat().st_size>3*1024*1024:parse_errors.append([relative(p,root),'TOO_LARGE']);continue
            b=p.read_bytes(); rel=relative(p,root)
            try: t=ast.parse(b,filename=rel)
            except (SyntaxError,UnicodeError) as e:parse_errors.append([rel,type(e).__name__]);continue
            inventory.append(rel);hashes[rel]=hashlib.sha256(b).hexdigest()
            for node in ast.walk(t):
                if isinstance(node,(ast.Assign,ast.AnnAssign)):
                    targets=node.targets if isinstance(node,ast.Assign) else [node.target]
                    for ta in targets:
                        var=name(ta)
                        if OPTION_NAME.fullmatch(var):
                            vals=labels(node.value)
                            if vals:catalog.append({'file':rel,'line':node.lineno,'name':var,'values':vals})
                        if isinstance(ta,ast.Subscript) and name(ta.value).endswith('.view_functions'):
                            endpoint=excerpt(lit(ta.slice))
                            dynamic.append({'file':rel,'line':node.lineno,'override':endpoint or '<dynamic>','handler':name(node.value) or '<dynamic>'})
                if isinstance(node,ast.Call):
                    fun=name(node.func)
                    if fun.endswith('.add_url_rule'):
                        dynamic.append({'file':rel,'line':node.lineno,'add_url_rule':safe_path(node.args[0]) if node.args else '<dynamic>',
                                        'handlers':[name(x) for x in node.args[1:] if name(x)]+[name(k.value) for k in node.keywords if k.arg=='view_func']})
                    elif ('SECTION_KEYS' in fun or 'PERMISSION_KEYS' in fun or 'EXPLICIT_PERMISSION_KEYS' in fun) and fun.endswith(('.update','.add','.discard','.remove')):
                        dynamic.append({'file':rel,'line':node.lineno,'permission_mutation':fun,
                                        'keys':[v for x in node.args for y in ast.walk(x) if isinstance(y,ast.Constant) for v in [excerpt(y.value)] if v]})
                if not isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):continue
                rd=[a for d in node.decorator_list if (a:=route_decorator(d))]
                dec=[presentation_dec(d) for d in node.decorator_list if not route_decorator(d)]
                if rd:
                    detail=event_details(node)
                    for path,methods in rd:
                        routes.append({'file':rel,'line':node.lineno,'endpoint':node.name,'path':path,'methods':methods,'decorators':dec,**detail})
                elif GUARD_NAME.search(node.name) or any(x.endswith(('.before_request','.before_app_request')) for x in dec):
                    d=event_details(node)
                    if d['guards'] or d['permission_literals'] or d['sql_write'] or node.name in ('user_permissions','explicit_permissions','selected_permissions','set_permissions','permission_required','admin_required','load_user','login_required'):
                        entry={'file':rel,'line':node.lineno,'name':node.name,'decorators':dec,**d}
                        if node.name in ('user_permissions','explicit_permissions','selected_permissions','set_permissions','permission_required','admin_required','login_required','is_owner','protected_admin_target') or node.name.startswith(('can_view','can_edit','can_write','_can_view','_can_edit','_can_write')):
                            entry['outline']=guard_outline(node)
                        helpers.append(entry)
    tp=root/'templates'
    if tp.is_dir():
        for p in sorted(tp.rglob('*.html')):
            if p.is_symlink() or p.stat().st_size>3*1024*1024:continue
            raw=p.read_bytes()
            try:s=raw.decode('utf-8')
            except UnicodeError:continue
            if p.name in ('user_form.html','admin.html') or ('perm_' in s and ('current_permissions' in s or 'permission_options' in s)):
                fields=sorted(set(re.findall(r'name\s*=\s*[\x22\x27]perm_([A-Za-z0-9_]+)',s)))
                loops=sorted(set(re.findall(r'\{%-?\s*for\s+[^%]+?\s+in\s+([A-Za-z0-9_]+)',s)))
                templates.append({'file':relative(p,root),'sha256':hashlib.sha256(raw).hexdigest(),'fields':fields,'loops':loops})
    # Inventory potentially mutating controls in application templates and
    # deployed report pages. Record only actions/methods, control IDs and
    # recognized action words; never input values or rendered personal data.
    action_ru=re.compile(r'добав|созда|редакт|измен|сохран|удал|отмен|провес|провед|спис|объедин|привяз|распредел|загру|импорт|экспорт|отправ|обнов|подтверд|восстанов|архив|закрыть|оплат|переимен|назнач|замен|пересчит|синхрон|перезапуск',re.I)
    site=Path('/var/www/az-baze.ru')
    scans=[(tp,'templates/')] if tp.is_dir() else []
    if not fixture and site.is_dir():
        for sub in ('reports','accounting','knowledge','nn','section4','section5','assets'):
            d=site/sub
            if d.is_dir() and not d.is_symlink():scans.append((d,'site/'+sub+'/'))
    for directory,prefix in scans:
        for base,dirs,files in os.walk(directory,followlinks=False):
            dirs[:]=[d for d in dirs if not d.startswith('.') and d not in SKIP and not any(k in d.lower() for k in ('backup','upload','archive','snapshot','video','media','images','fonts'))]
            for f in files:
                p=Path(base)/f
                if p.suffix.lower() not in ('.html','.js') or p.is_symlink() or p.stat().st_size>3*1024*1024:continue
                try:s=p.read_text(encoding='utf-8')
                except (UnicodeError,OSError):continue
                found=[]
                for m in re.finditer(r'<form\b[^>]*>',s,re.I):
                    tag=m.group()
                    mm=re.search(r'\bmethod\s*=\s*[\x22\x27]?([A-Za-z]+)',tag,re.I)
                    method=mm.group(1).upper() if mm else 'GET'
                    if method not in ('POST','PUT','PATCH','DELETE'):continue
                    a=re.search(r'\baction\s*=\s*[\x22\x27]([^\x22\x27]*)',tag,re.I)
                    path=a.group(1) if a and SAFE_ROUTE.fullmatch(a.group(1)) else '<dynamic-or-self>'
                    found.append(['form',s.count('\n',0,m.start())+1,method,path])
                for m in re.finditer(r'<(?:button|a)\b([^>]*?)>([\s\S]{0,300}?)</(?:button|a)>',s,re.I):
                    tag,body=m.groups()
                    w=action_ru.search(re.sub(r'<[^>]+>',' ',body))
                    handler=re.search(r'\bonclick\s*=\s*[\x22\x27]([A-Za-z_$][A-Za-z0-9_$.]*)',tag,re.I)
                    if not w and not handler:continue
                    i=re.search(r'\bid\s*=\s*[\x22\x27]([A-Za-z][A-Za-z0-9_-]{0,80})[\x22\x27]',tag,re.I)
                    found.append(['control',s.count('\n',0,m.start())+1,w.group(0).lower() if w else '',handler.group(1) if handler else '',i.group(1) if i else ''])
                for m in re.finditer(r'\bmethod\s*:\s*[\x22\x27](POST|PUT|PATCH|DELETE)[\x22\x27]',s,re.I):
                    found.append(['js_write',s.count('\n',0,m.start())+1,m.group(1).upper()])
                if found:ui.append({'file':prefix+relative(p,directory),'candidates':found,'sha256':hashlib.sha256(s.encode()).hexdigest()})
    for a in sorted(catalog,key=lambda z:(z['file'],z['line'])):emit('ACL_CATALOG',a)
    for a in templates:emit('ACL_FORM',a)
    # Emit a readable module summary and a compact, lossless route inventory.
    # This avoids tens of thousands of duplicated terminal lines.
    summary={}
    for a in routes:
        m=summary.setdefault(a['file'],{'routes':0,'write_method':0,'get_mutation_review':0,'no_visible_guard_review':0})
        m['routes']+=1
        m['write_method']+=bool(set(a['methods'])&{'POST','PUT','PATCH','DELETE'})
        m['get_mutation_review']+=bool('GET' in a['methods'] and (a['sql_write'] or a['mutation_calls']))
        m['no_visible_guard_review']+=not(bool(a['decorators'] or a['guards'] or a['permission_literals']))
    emit('ACL_MODULE_REVIEW',summary)
    packet={'catalog':catalog,'templates':templates,'routes':routes,'dynamic':dynamic,'helpers':helpers,'hashes':hashes,'parse_errors':parse_errors,'ui':ui}
    raw=json.dumps(packet,ensure_ascii=False,separators=(',',':'),sort_keys=True).encode()
    emit('ACL_UI_REVIEW',{'files':len(ui),'control_candidates':sum(len(z['candidates']) for z in ui)})
    emit('ACL_MATRIX_SHA256',hashlib.sha256(raw).hexdigest())
    # Base64 contains only the static source inventory, no accounts, sessions,
    # credentials, customer records or financial data.
    packed=base64.b64encode(zlib.compress(raw,9)).decode()
    for i in range(0,len(packed),4000):
        print(f'ACL_MATRIX_Z64_{i//4000+1:02d}='+packed[i:i+4000],flush=True)
    counts=Counter(m for a in routes for m in a['methods'])
    emit('AZ_ACCESS_AUDIT_R1',{'status':'INVENTORY_ONLY','source_files':len(inventory),'catalogs':len(catalog),'routes':len(routes),'methods':dict(counts),'dynamic_registrations':len(dynamic),'parse_errors':parse_errors,'app_imported':False,'db_opened':False,'production_writes':False,'service_restart':False,'fixture':fixture})
if __name__=='__main__':
    args=sys.argv[1:]
    if args:
        if len(args)!=2 or args[0]!='--fixture':raise SystemExit('STOP=BAD_ARGUMENTS')
        root=Path(args[1]).resolve()
        if root==ROOT or ROOT in root.parents:raise SystemExit('STOP=FIXTURE_IS_PRODUCTION')
        run(root,True)
    else:
        if os.geteuid()!=0 or os.uname().nodename.split('.')[0]!='vdska' or Path.cwd()!=ROOT:raise SystemExit('STOP=WRONG_HOST_OR_DIRECTORY')
        run(ROOT)
