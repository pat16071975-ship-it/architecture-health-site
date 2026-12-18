import ast
def patch_app(s):
    a='''    @app.get("/accounting/bookkeeping/payment-schedule/")
    @login_required
    def bookkeeping_payment_schedule():
        if not is_owner(g.user): abort(403)
        return render_template("bookkeeping_schedule.html",title="График оплат — Бухгалтерия")
'''
    b='''    import bank_bookkeeping
    bank_bookkeeping.register(app, login_required, can_edit_bank, can_view_bank, csrf_token, require_csrf)
    import provider_resolution
    provider_resolution.register(app, db, is_owner, login_required, require_csrf, csrf_token, user_permissions)
    return app'''
    if s.count(a)!=1 or s.count(b)!=1:raise RuntimeError('EXACT_APP_ANCHOR_CHANGED')
    z=s.replace(a,'',1).replace(b,b.replace('    return app','    import payment_schedule\n    payment_schedule.register(app, login_required, is_owner, csrf_token, require_csrf)\n    return app'),1)
    compile(z,'app.py','exec')
    def funcs(x):return {n.name:ast.dump(n) for n in ast.parse(x).body if isinstance(n,ast.FunctionDef)}
    old,new=funcs(s),funcs(z)
    if set(old)!=set(new) or {k for k in old if old[k]!=new[k]}!={'create_app'}:raise RuntimeError('APP_SCOPE_CHANGED')
    return z
