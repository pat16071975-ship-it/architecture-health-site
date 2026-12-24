#!/usr/bin/env python3
"""Bind a dedicated Telegram bot to one verified group. Never print tokens."""
import os,sys,stat,pwd,grp,hashlib,hmac,re,json,secrets,getpass,http.client,ssl,socket,time,fcntl,tempfile,subprocess as sp,signal,ast
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service';V=R/'venv/bin/python';C=Path('/etc/az-baze-payment-schedule/payment-schedule.json');S=Path('/var/lib/az-baze/payment-schedule-v1');HOST='az-baze.ru';PATH='/api/payment-schedule/telegram';WEBHOOK='https://'+HOST+PATH
BOT='az_baze_accounts_bot';GROUP='АЗ Счета'
MODULE_SHA='24f2f7e1a5af2eefb1692e82655901cc32d3a7bf68fe6930f827146926377b60'
SERVICE_IDENTITY=None
class Stop(RuntimeError):pass
def need(test,code):
    if not test:raise Stop(code)
def sha(b):return hashlib.sha256(b).hexdigest()
def checked_read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE');return p.read_bytes()
def checked_app(p):
    data=checked_read(p)
    tree=ast.parse(data)
    expected=ast.parse("""def can_edit_payment_schedule(user):
    return bool(user and (is_owner(user) or "payment_schedule_full" in user_permissions(user)))
def can_view_payment_schedule(user):
    return bool(user and (can_edit_payment_schedule(user) or "payment_schedule_view" in user_permissions(user)))
""")
    for node in expected.body:
        hits=[q for q in tree.body if isinstance(q,ast.FunctionDef) and q.name==node.name]
        need(len(hits)==1 and ast.dump(hits[0])==ast.dump(node),'PAYMENT_ACL_WIRING_CHANGED')
    call=ast.parse("payment_schedule.register(app, login_required, can_view_payment_schedule, can_edit_payment_schedule, csrf_token, require_csrf)").body[0].value
    calls=[q for q in ast.walk(tree) if isinstance(q,ast.Call) and isinstance(q.func,ast.Attribute) and isinstance(q.func.value,ast.Name) and q.func.value.id=='payment_schedule' and q.func.attr=='register']
    need(len(calls)==1 and ast.dump(calls[0])==ast.dump(call),'PAYMENT_REGISTER_WIRING_CHANGED')
    compile(data,str(p),'exec')
    return sha(data)
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def request(host,path,body=None,headers=None,local=False):
    # Direct TLS: no proxies, redirects, shell arguments or token logging.
    class LocalHTTPS(http.client.HTTPSConnection):
        def connect(self):
            raw=socket.create_connection(('127.0.0.1',443),timeout=self.timeout)
            self.sock=self._context.wrap_socket(raw,server_hostname=self.host)
    need(local and host==HOST,'LOCAL_HTTPS_ONLY')
    con=LocalHTTPS(host,443,timeout=15,context=ssl.create_default_context())
    try:
        con.request('POST' if body is not None else 'GET',path,body=json.dumps(body).encode() if body is not None else None,headers={'Accept':'application/json','Content-Type':'application/json',**(headers or {})})
        res=con.getresponse();data=res.read(2*1024*1024+1)
        need(len(data)<=2*1024*1024,'RESPONSE_TOO_LARGE')
        return res.status,data
    finally:con.close()
# Use precisely the service account and existing pinned TLS implementation
# that passed the VPS connectivity test. Tokens never appear in argv/environ.
TELEGRAM_CLIENT="""import json,ssl,sys,pathlib,re
import payment_schedule as p
assert pathlib.Path(p.__file__).resolve()==pathlib.Path('/opt/az-baze-auth/payment_schedule.py')
x=json.load(sys.stdin)
assert re.fullmatch(r'\\d{5,20}:[A-Za-z0-9_-]{20,100}',x['token'])
assert x['method'] in ('getMe','getWebhookInfo','getUpdates','getChat','getChatMember','setWebhook','deleteWebhook')
c=p.PinnedHTTPS('api.telegram.org',443,timeout=12,context=ssl.create_default_context())
try:
    c.request('POST','/bot'+x['token']+'/'+x['method'],body=json.dumps(x['data']).encode(),headers={'Content-Type':'application/json','Accept':'application/json','Connection':'close'})
    r=c.getresponse()
    b=r.read(2*1024*1024+1)
    assert len(b)<=2*1024*1024
    print(json.dumps({'status':r.status,'body':json.loads(b)},separators=(',',':')),flush=True)
finally:c.close()
"""
def telegram_request(token,method,data):
    need(SERVICE_IDENTITY is not None,'SERVICE_IDENTITY_NOT_READY')
    payload=json.dumps({'token':token,'method':method,'data':data}).encode()
    try:
        proc=sp.run([str(V),'-B','-c',TELEGRAM_CLIENT],input=payload,stdout=sp.PIPE,stderr=sp.DEVNULL,cwd=R,**SERVICE_IDENTITY,check=True,timeout=60)
        result=json.loads(proc.stdout)
        need(isinstance(result,dict) and type(result.get('status')) is int and isinstance(result.get('body'),dict),'TELEGRAM_RESPONSE_PROTOCOL')
        return result['status'],result['body']
    except (OSError,ValueError,TypeError,sp.SubprocessError,Stop):raise OSError('TELEGRAM_SERVICE_TRANSPORT') from None
def api(token,method,data=None):
    need(re.fullmatch(r'\d{5,20}:[A-Za-z0-9_-]{20,100}',token) is not None,'TOKEN_FORMAT')
    # Only read methods are retried; mutations retain the original checked rollback.
    tries=3 if method in ('getMe','getWebhookInfo','getUpdates','getChat','getChatMember') else 1
    for attempt in range(tries):
        try:
            status,obj=telegram_request(token,method,{} if data is None else data)
            break
        except (OSError,ValueError,http.client.HTTPException,Stop):
            if attempt+1==tries:raise Stop('TELEGRAM_TRANSPORT_'+method) from None
            time.sleep(2)
    need(status==200 and isinstance(obj,dict) and obj.get('ok') is True,'TELEGRAM_API_'+method+'_HTTP_'+str(status))
    return obj.get('result')
def local_http(path,body=None,headers=None):
    con=http.client.HTTPConnection('127.0.0.1',8001,timeout=10)
    try:
        con.request('POST' if body is not None else 'GET',path,body=json.dumps(body).encode() if body is not None else None,headers={'Host':HOST,'Content-Type':'application/json',**(headers or {})})
        res=con.getresponse();return res.status,res.read(1024*1024)
    finally:con.close()
def health():
    for _ in range(30):
        try:
            if prop('ActiveState')=='active' and local_http('/health')[0]==200:return
        except (OSError,sp.SubprocessError,http.client.HTTPException):pass
        time.sleep(1)
    raise Stop('SERVICE_HEALTH')
def match_group(updates,marker):
    hits={}
    for u in updates:
        msg=u.get('message',{}) if isinstance(u,dict) else {}
        chat=msg.get('chat',{});sender=msg.get('from',{})
        if msg.get('text')==marker and chat.get('type') in ('group','supergroup') and chat.get('title')==GROUP and type(chat.get('id')) is int and chat['id']<0 and sender.get('is_bot') is not True and type(sender.get('id')) is int:
            hits[chat['id']]=chat
    need(len(hits)<=1,'MULTIPLE_MATCHING_GROUPS')
    return next(iter(hits),None)
def install_config(path,payload,uid,gid):
    fd,tmp=tempfile.mkstemp(prefix='.payment-telegram-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),0o600);os.fchown(f.fileno(),uid,gid);f.write(payload);f.flush();os.fsync(f.fileno())
        # Atomic creation without clobbering any concurrently installed config.
        os.link(tmp,path,follow_symlinks=False);os.unlink(tmp)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def probe(chat_id,secret):
    # Deliberately wrong chat; the correct secret alone must not create data.
    foreign=-9 if chat_id!=-9 else -10
    payload={'update_id':123,'message':{'chat':{'id':foreign,'type':'group','title':'Synthetic probe'},'message_id':987,'from':{'id':123,'is_bot':False},'text':'AZ allowlist probe'}}
    for fn in (local_http,lambda p,b,h:request(HOST,p,b,h,local=True)):
        for header in ({},{'X-Telegram-Bot-Api-Secret-Token':'wrong'}):
            status,_=fn(PATH,payload,header);need(status==403,'WEBHOOK_AUTH_DENIAL_'+str(status))
        status,data=fn(PATH,payload,{'X-Telegram-Bot-Api-Secret-Token':secret})
        need(status==200 and json.loads(data)=={'ok':True,'accepted':0,'replay':True},'FOREIGN_GROUP_NOT_IGNORED_'+str(status))
        status,_=fn('/api/payment-schedule/max',{},{});need(status==404,'MAX_MUST_REMAIN_DISABLED_'+str(status))
def main():
    global SERVICE_IDENTITY
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    os.umask(0o077)
    need(R.resolve()==R and prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','APP_ROOT_OR_SERVICE')
    lock=os.open('/run/lock/az-payment-schedule-r2.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    # Later authorised releases changed app.py; validate the payment wiring
    # directly, then pin the actual bytes for drift checks. No app/code writes.
    files={R/'app.py':checked_app(R/'app.py'),R/'payment_schedule.py':MODULE_SHA}
    need(all(sha(checked_read(p))==h for p,h in files.items()),'EXACT_RUNTIME_CHANGED')
    need(not C.exists() and not C.is_symlink(),'CONNECTOR_CONFIG_ALREADY_EXISTS')
    need(S.resolve()==S and S.is_dir(),'SCHEDULE_STATE_ABSENT')
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid;uid=pw.pw_uid
    need(uid!=0,'SERVICE_MUST_RUN_NONROOT')
    identity=dict(user=uid,group=gid,extra_groups=os.getgrouplist(user,gid))
    SERVICE_IDENTITY=identity
    st=S.lstat();need(st.st_uid==uid and stat.S_IMODE(st.st_mode)==0o700,'SCHEDULE_STATE_MODE')
    # Never change an existing private directory's permissions.
    parent_exists=C.parent.exists()
    if parent_exists:
        st=C.parent.lstat()
        need(C.parent.resolve()==C.parent and stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not (stat.S_IMODE(st.st_mode)&0o022),'UNSAFE_CONFIG_PARENT')
        r=sp.run([str(V),'-B','-c','import os,sys;sys.exit(0 if os.access(sys.argv[1],os.X_OK) else 1)',str(C.parent)],**identity,timeout=10)
        need(r.returncode==0,'CONFIG_PARENT_NOT_TRAVERSABLE; NO_CHANGES')
    health()
    protected_paths=('/reports/management/','/reports/provider-links/','/accounting/bookkeeping/payment-schedule/')
    denial={path:local_http(path)[0] for path in protected_paths}
    need(all(x in (301,302,303,307,308,401,403) for x in denial.values()),'PROTECTED_ROUTE_BASELINE')
    need(local_http(PATH,{})[0]==404,'TELEGRAM_ROUTE_ALREADY_ENABLED')
    status,_=request(HOST,PATH,{},local=True);need(status in (401,403,404,405),'PUBLIC_PATH_BASELINE_'+str(status))
    need(sys.stdin.isatty(),'INTERACTIVE_TERMINAL_REQUIRED')
    # Resolve using the normal system resolver and probe the same TLS transport
    # used by the running payment module, before asking for credentials.
    probe_code="""import payment_schedule as p,ssl,pathlib
assert pathlib.Path(p.__file__).resolve()==pathlib.Path('/opt/az-baze-auth/payment_schedule.py')
c=p.PinnedHTTPS('api.telegram.org',443,timeout=8,context=ssl.create_default_context())
try:
    c.request('GET','/')
    res=c.getresponse()
    assert 200<=res.status<500
    print('TELEGRAM_SERVICE_TLS=PASS; HTTP='+str(res.status),flush=True)
finally:c.close()
"""
    try:
        sp.run([str(V),'-B','-c',probe_code],cwd=R,**identity,check=True,timeout=40,stderr=sp.DEVNULL)
        # No second root-only network test: all Telegram API requests use
        # the same service identity and PinnedHTTPS transport just verified.
    except (OSError,ValueError,http.client.HTTPException,sp.SubprocessError):raise Stop('TELEGRAM_NETWORK_NOT_READY; NO_CHANGES') from None
    print('TELEGRAM_NETWORK=PASS; SYSTEM_DNS_UNCHANGED; PAYMENT_ACL_WIRING_VERIFIED',flush=True)
    print('Введите токен BotFather для @'+BOT+' (ввод скрыт).',flush=True)
    token=getpass.getpass('Telegram token: ').strip()
    me=api(token,'getMe');need(isinstance(me,dict) and me.get('is_bot') is True and me.get('username','').casefold()==BOT.casefold() and type(me.get('id')) is int,'WRONG_BOT')
    old=api(token,'getWebhookInfo');need(isinstance(old,dict) and old.get('url')=='','EXISTING_WEBHOOK_REFUSE_OVERRIDE')
    nonce=secrets.token_hex(6);marker='/azsetup@'+BOT+' '+nonce
    print('В группе «'+GROUP+'» отправьте ровно эту команду:\n'+marker,flush=True)
    input('После отправки нажмите Enter здесь: ')
    chat_id=None
    for _ in range(6):
        # No offset, no dropping existing queued messages.
        updates=api(token,'getUpdates',{'limit':100,'timeout':0})
        need(isinstance(updates,list),'UPDATES_PROTOCOL')
        chat_id=match_group(updates,marker)
        if chat_id is not None:break
        time.sleep(2)
    need(chat_id is not None,'GROUP_MARKER_NOT_FOUND; CHECK_CHAT_AND_BOT')
    chat=api(token,'getChat',{'chat_id':chat_id});need(chat.get('id')==chat_id and chat.get('title')==GROUP and chat.get('type') in ('group','supergroup'),'CHAT_ID_TITLE_MISMATCH')
    member=api(token,'getChatMember',{'chat_id':chat_id,'user_id':me['id']});need(member.get('status') in ('member','administrator'),'BOT_NOT_GROUP_MEMBER')
    need(me.get('can_read_all_group_messages') is True or member.get('status')=='administrator','PRIVACY_MODE_ENABLED; DISABLE_VIA_BOTFATHER_AND_READD')
    print('BOT_VERIFIED @'+BOT+'; GROUP_VERIFIED '+GROUP+'; CHAT_ID='+str(chat_id),flush=True)
    print('Будет подключён только Telegram этой группы. MAX, расчёты и права останутся без изменений. Старые сообщения из очереди не удаляются; документы будут черновиками. Только az-baze-auth будет кратко перезапущен для регистрации маршрута.',flush=True)
    need(input('Для подключения введите ДА: ').strip().upper()=='ДА','CANCELLED')
    need(api(token,'getWebhookInfo').get('url')=='','WEBHOOK_CHANGED')
    need(not C.exists() and not C.is_symlink() and all(sha(checked_read(p))==h for p,h in files.items()),'RUNTIME_DRIFT')
    secret=secrets.token_urlsafe(36)
    cfg=json.dumps({'telegram':{'enabled':True,'chat_id':str(chat_id),'secret':secret,'token':token}},ensure_ascii=False,separators=(',',':')).encode()
    created_dir=False;installed=False;webhook_attempted=False;restart_attempted=False
    def interrupt(*args):raise Stop('INTERRUPTED')
    signal.signal(signal.SIGTERM,interrupt);signal.signal(signal.SIGINT,interrupt)
    try:
        if not parent_exists:
            C.parent.mkdir(mode=0o750);created_dir=True;os.chown(C.parent,0,gid);os.chmod(C.parent,0o750)
        install_config(C,cfg,uid,gid);installed=True
        need(checked_read(C)==cfg,'CONFIG_READBACK')
        restart_attempted=True;svc('restart');health()
        need(all(local_http(path)[0]==status for path,status in denial.items()),'PROTECTED_ROUTE_DRIFT')
        probe(chat_id,secret)
        print('TELEGRAM_CONTRACT=PASS; AUTH_SECRET; FOREIGN_GROUP_IGNORED; HTTPS_LOCAL; MAX_DISABLED',flush=True)
        need(api(token,'getWebhookInfo').get('url')=='','WEBHOOK_CHANGED_BEFORE_ACTIVATION')
        webhook_attempted=True
        need(api(token,'setWebhook',{'url':WEBHOOK,'secret_token':secret,'allowed_updates':['message'],'drop_pending_updates':False,'max_connections':2}) is True,'SET_WEBHOOK_REJECTED')
        result=api(token,'getWebhookInfo')
        need(result.get('url')==WEBHOOK and result.get('allowed_updates')==['message'],'WEBHOOK_READBACK')
        need(all(sha(checked_read(p))==h for p,h in files.items()),'POST_RUNTIME_DRIFT')
        print('AZ_PAYMENT_TELEGRAM_R3=PASS; BOT=@'+BOT+'; GROUP='+GROUP+'; WEBHOOK_REGISTERED; MAX_DISABLED; DRAFTS_ONLY; EXISTING_RIGHTS_CASH_IDENT_UNCHANGED',flush=True)
        print('QUEUED_UPDATES='+str(result.get('pending_update_count','unknown'))+'; SEND_TEST_DOCUMENT_NEXT',flush=True)
    except BaseException:
        remote='NOT_ATTEMPTED'
        if webhook_attempted:
            try:
                current=api(token,'getWebhookInfo').get('url')
                if current==WEBHOOK:
                    need(api(token,'deleteWebhook',{'drop_pending_updates':False}) is True,'DELETE_WEBHOOK_FAILED')
                    need(api(token,'getWebhookInfo').get('url')=='','DELETE_WEBHOOK_READBACK')
                    remote='CLEARED'
                elif current=='':remote='CLEARED'
                else:remote='OTHER_WEBHOOK_PRESERVED'
            except BaseException:remote='UNKNOWN_REMOTE_STATE'
        try:
            if C.exists() or C.is_symlink():
                if checked_read(C)==cfg:C.unlink()
                elif installed:raise Stop('CONFIG_DRIFT; MANUAL_REVIEW')
            if created_dir:
                try:C.parent.rmdir()
                except OSError:pass
        finally:
            if restart_attempted:svc('restart');health()
        print('ROLLBACK_LOCAL=PASS; REMOTE='+remote+'; SCHEDULE_DATA_PRESERVED',flush=True)
        raise
if __name__=='__main__':
    try:main()
    except Stop as e:print('STOP='+str(e),flush=True);sys.exit(1)
    except (OSError,sp.SubprocessError,http.client.HTTPException,ValueError,TypeError,KeyError,AttributeError,KeyboardInterrupt,EOFError) as e:
        # Do not echo URLs, config data or exception strings containing secrets.
        print('STOP='+type(e).__name__,flush=True);sys.exit(1)
