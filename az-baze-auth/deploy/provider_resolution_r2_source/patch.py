import ast

def require(ok,msg):
    if not ok:raise RuntimeError(msg)

def once(s,a,b):
    require(s.count(a)==1,'EXACT_ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)

def fn(s,name):
    matches=[n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name==name]
    require(len(matches)==1,'FUNCTION '+name);return matches[0]

def alter(s,name,f):
    n=fn(s,name);ls=s.splitlines(keepends=True);old=''.join(ls[n.lineno-1:n.end_lineno]);new=f(old);return ''.join(ls[:n.lineno-1])+new+''.join(ls[n.end_lineno:])

def insert_body(s,name,statement):
    n=fn(s,name);i=n.body[0].lineno-1
    if isinstance(n.body[0],ast.Expr) and isinstance(n.body[0].value,ast.Constant) and isinstance(n.body[0].value.value,str):i=n.body[0].end_lineno
    ls=s.splitlines(keepends=True);return ''.join(ls[:i])+statement+''.join(ls[i:])

def patch_app(s):
    def create(old):
        return once(old,'    return app\n','    import provider_resolution\n    provider_resolution.register(app, db, is_owner, login_required, require_csrf, csrf_token, user_permissions)\n    return app\n')
    def home(old):
        return once(old,'    perms = user_permissions(g.user)\n','    perms = user_permissions(g.user)\n    if is_owner(g.user):\n        import provider_resolution\n        html = html.replace("</nav>", provider_resolution.home_link(db()) + "</nav>", 1)\n')
    return alter(alter(s,'create_app',create),'render_home_for_user',home)

def patch_reports(s):
    def project(old):
        anchor='            if paid_periods is not None:\n'
        require(old.count('v2.private_config(path)')==7,'POLICY_CALLS_CHANGED')
        old=old.replace('v2.private_config(path)','resolved_policy')
        return once(old,anchor,'            import provider_resolution\n            resolved_policy=provider_resolution.effective_policy(conn, v2.private_config(path))\n'+anchor)
    def merge(old):
        # A historical confirmed ID may disappear from the latest staff roster.
        # Its immutable association still classifies historical source rows.
        return once(old,'    v2.need(set(links)<=known_ids,"PROVIDER_DICTIONARY_MISMATCH")\n','    # Historical linked IDs remain valid even if absent from the latest dictionary.\n')
    return alter(alter(s,'project',project),'merge_services',merge)

def patch_doctor(s):
    def build(old):
        a='    policy=r.policy_value(v2.private_config(os.environ.get(\'AZ_IDENT_V2_SERVICE_POLICY\') or v2.DEFAULT_POLICY))\n'
        return once(old,a,'    import provider_resolution\n    policy=provider_resolution.effective_policy(conn, r.policy_value(v2.private_config(os.environ.get(\'AZ_IDENT_V2_SERVICE_POLICY\') or v2.DEFAULT_POLICY)))\n')
    def catalog(old):
        a='    return result\n'
        b='''    # A linked historical ID may be absent from today's staff dictionary.
    # Keep its confirmed classification and history; do not mark it active.
    for pid,alias in policy['provider_links'].items():
        if pid in result: continue
        approved=known.get(alias,set())
        if len(approved)==1:
            direction,name=next(iter(approved))
            result[pid]={'id':pid,'name':name,'direction':direction,'active':False,'specialty':None}
    return result
'''
        return once(old,a,b)
    return alter(alter(s,'build_snapshot',build),'provider_catalog',catalog)

def patch_storage(s):
    s=insert_body(s,'_build_management_view','    import provider_resolution\n    _provider_revision=provider_resolution.revision(conn)\n')
    def build(old):
        return once(old,'    return result\n','    result["_az_provider_resolution_revision"]=_provider_revision\n    return result\n')
    def cache(old):
        a='    result=report_view_cache.read(conn,DB_PATH,_view_cache_inputs(),_build_management_view)\n'
        return once(old,a,a+'    import provider_resolution\n    result=provider_resolution.ensure_view(conn,result,_build_management_view)\n')
    return alter(alter(s,'_build_management_view',build),'read_management_view',cache)

def verify_scope(before,after,changed):
    def top(s):
        t=ast.parse(s);return {(n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else '#'+str(i)):ast.dump(n) for i,n in enumerate(t.body)}
    a,b=top(before),top(after);require(a.keys()==b.keys(),'TOP_LEVEL_SCOPE');require({k for k in a if a[k]!=b[k]}==set(changed),'FUNCTION_SCOPE')
