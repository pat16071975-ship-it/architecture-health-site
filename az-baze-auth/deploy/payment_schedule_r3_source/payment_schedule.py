"""Isolated payment schedule; no bank/IDENT/SQL writes. Incoming documents are drafts."""
from datetime import datetime, date
from zoneinfo import ZoneInfo
from pathlib import Path
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, quote
import os, stat, json, hashlib, secrets, re, unicodedata, fcntl, tempfile, hmac, socket, ipaddress, ssl, http.client, io, shutil, subprocess

STATE=Path('/var/lib/az-baze/payment-schedule-v1')
CONFIG=Path('/etc/az-baze/payment-schedule.json')
ZONE=ZoneInfo('Asia/Novosibirsk')
MAX_FILE=10*1024*1024
MAX_TOTAL=500*1024*1024
MAX_ROWS=10000
MAX_ATTACH=12
BASE='/accounting/bookkeeping/payment-schedule/'
# Importance is a manual business decision; time urgency is based on the unpaid due date.
PRIORITIES={'critical':(1,'1 · Критический','red'),'high':(2,'2 · Высокий','amber'),'normal':(3,'3 · Обычный',''),'low':(4,'4 · Можно отложить','neutral')}
URGENCIES={'overdue':('Просрочено','red',0),'today':('Сегодня','red',1),'soon':('1–3 дня','amber',2),'week':('4–7 дней','',3),'later':('Позже','neutral',4),'undated':('Без даты','neutral',5),'paid':('Оплачено','',6)}

def priority(r):return PRIORITIES.get(r.get('priority'),PRIORITIES['normal'])
def urgency(r,asof=None):
    if r.get('state')=='scheduled' and r.get('amount') is not None and r.get('paid',0)>=r['amount']:return 'paid'
    if not r.get('due'):return 'undated'
    days=(date.fromisoformat(r['due'])-date.fromisoformat(asof or today())).days
    return 'overdue' if days<0 else 'today' if days==0 else 'soon' if days<=3 else 'week' if days<=7 else 'later'
def immediate(r,asof=None):
    return r.get('state')=='scheduled' and urgency(r,asof) not in ('paid','undated') and (r.get('urgent') is True or urgency(r,asof) in ('overdue','today','soon'))
def ordering(r,sort='urgency',asof=None):
    u=urgency(r,asof);p=priority(r)[0];rank=URGENCIES[u][2]
    if r.get('urgent') is True and u not in ('paid','undated'):rank=min(rank,1)
    lead=(p,rank) if sort=='priority' else (r.get('due') or '9999',p,rank) if sort=='date' else (rank,p)
    return (u=='paid',*lead,r.get('due') or '9999',r.get('supplier','').casefold(),r['id'])
def select_rows(rows,priority_filter='',urgency_filter='',sort='urgency',asof=None):
    if priority_filter and priority_filter not in PRIORITIES:raise ValueError('Некорректный разряд')
    if urgency_filter and urgency_filter not in (*URGENCIES,'urgent'):raise ValueError('Некорректный фильтр срочности')
    if sort not in ('urgency','priority','date'):raise ValueError('Некорректная сортировка')
    return sorted((r for r in rows if (not priority_filter or r.get('priority','normal')==priority_filter) and (not urgency_filter or (r.get('urgent') is True and urgency(r,asof)!='paid' if urgency_filter=='urgent' else urgency(r,asof)==urgency_filter))),key=lambda r:ordering(r,sort,asof))

class Duplicate(ValueError):
    def __init__(self,row,kind):self.row=row;self.kind=kind;super().__init__('Возможный дубль: '+(row.get('supplier') or 'входящий документ'))

def now():return datetime.now(ZONE).isoformat(timespec='seconds')
def today():return datetime.now(ZONE).date().isoformat()
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def sha(data):return hashlib.sha256(data).hexdigest()
def normalize(s):return ''.join(c for c in unicodedata.normalize('NFKC',str(s or '')).casefold().replace('ё','е') if c.isalnum())
def field(v,n=200):
    s=str(v or '').strip()
    if len(s)>n or '\x00' in s:raise ValueError('Слишком длинное или недопустимое поле')
    return s

def day(v,required=False):
    s=field(v,10)
    if not s:
        if required:raise ValueError('Укажите дату оплаты')
        return ''
    try:
        d=date.fromisoformat(s)
        if d.isoformat()!=s or not 2000<=d.year<=2099:raise ValueError
    except ValueError:raise ValueError('Некорректная дата') from None
    return s

def cents(v,required=False):
    if v in ('',None):
        if required:raise ValueError('Укажите сумму')
        return None
    s=str(v).replace(' ','').replace('\u00a0','').replace(',','.')
    if not re.fullmatch(r'\d{1,12}(?:\.\d{1,2})?',s):raise ValueError('Некорректная сумма')
    return int(Decimal(s)*100)
def money(c):
    if c is None:return '—'
    a,b=divmod(c,100);return f'{a:,}'.replace(',',' ')+(f',{b:02}' if b else '')+' ₽'
def amount_input(c):return '' if c is None else f'{Decimal(c)/100:.2f}'
def empty():return {'version':1,'rev':0,'rows':{},'events':{},'blobs':{}}

def checked(p,directory=False):
    st=p.lstat()
    if p.resolve()!=p or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=(0o700 if directory else 0o600) or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink==1):raise ValueError('Хранилище графика оплат недоступно')

def atomic(p,b):
    fd,t=tempfile.mkstemp(prefix='.pending-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:os.fchmod(f.fileno(),0o600);f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(t,p);d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(t):os.unlink(t)

@contextmanager
def lock():
    STATE.mkdir(mode=0o700,exist_ok=True);checked(STATE,True)
    fd=os.open(STATE/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        checked(STATE/'lock');fcntl.flock(fd,fcntl.LOCK_EX);yield
    finally:fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)

def cipher(create=False):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    k=STATE/'key'
    if create and not k.exists():atomic(k,AESGCM.generate_key(bit_length=256))
    checked(k);return AESGCM(k.read_bytes())
def encrypted(p,data,aad):
    n=os.urandom(12);atomic(p,n+cipher(True).encrypt(n,data,aad))
def decrypted(p,aad):
    checked(p);b=p.read_bytes();return cipher().decrypt(b[:12],b[12:],aad)
def load():
    if not STATE.exists() and not STATE.is_symlink():return empty()
    checked(STATE,True);p=STATE/'schedule.enc'
    if not p.exists() and not p.is_symlink():return empty()
    try:
        s=json.loads(decrypted(p,b'AZ-PAYMENT-SCHEDULE-R1'))
        if s['version']!=1:raise ValueError
        return s
    except Exception:raise ValueError('Не удалось прочитать график оплат') from None

def save(s):
    s['rev']+=1;encrypted(STATE/'schedule.enc',canonical(s),b'AZ-PAYMENT-SCHEDULE-R1')

def blob_path(key):
    if not re.fullmatch(r'[0-9a-f]{64}',key):raise ValueError('Неверный файл')
    return STATE/('doc-'+key+'.enc')

def file_type(b):
    if b.startswith(b'%PDF-'):return '.pdf'
    if b.startswith(b'\xff\xd8\xff'):return '.jpg'
    if b.startswith(b'\x89PNG\r\n\x1a\n'):return '.png'
    if b.startswith(b'PK\x03\x04'):
        # Only actual XLSX/DOCX containers, never arbitrary archives/executables.
        import zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                entries=z.infolist()
                if len(entries)>2000 or sum(x.file_size for x in entries)>64*1024*1024 or any(x.flag_bits&1 for x in entries):raise ValueError('Архив слишком большой или защищён паролем')
                names=set(z.namelist())
                if '[Content_Types].xml' not in names:raise ValueError
                if 'xl/workbook.xml' in names and not any('vbaProject' in n for n in names):return '.xlsx'
                if 'word/document.xml' in names and not any('vbaProject' in n for n in names):return '.docx'
        except (ValueError,zipfile.BadZipFile):pass
    raise ValueError('Поддерживаются PDF, JPG, PNG, XLSX, DOCX')

def attachment(name,b):
    if not b or len(b)>MAX_FILE:raise ValueError('Файл пустой или больше 10 МБ')
    ext=file_type(b);name=Path(str(name or 'Документ')).name.replace('\\','_')[:140]
    if not name.lower().endswith(ext):name+=ext
    return {'sha':sha(b),'name':name,'size':len(b),'type':ext},b

def store_blob(s,a,b):
    key=a['sha'];p=blob_path(key)
    if key in s['blobs']:
        if sha(decrypted(p,('AZ-PAYMENT-DOC:'+key).encode()))!=key:raise ValueError('Повреждён оригинал документа')
        return
    if sum(s['blobs'].values())+len(b)>MAX_TOTAL:raise ValueError('Достигнут лимит хранилища документов')
    if p.exists():
        if sha(decrypted(p,('AZ-PAYMENT-DOC:'+key).encode()))!=key:raise ValueError('Повреждён оригинал документа')
    else:encrypted(p,b,('AZ-PAYMENT-DOC:'+key).encode())
    s['blobs'][key]=len(b)

def blank(origin,text='',warning=''):
    return {'id':secrets.token_hex(16),'rev':1,'state':'draft','kind':'invoice','supplier':'','inn':'','number':'','doc_date':'','amount':None,'paid':0,'due':'','payer':'','category':'review','priority':'normal','urgent':False,'note':'','text':text[:16000],'warning':warning,'origins':[origin],'attachments':[],'created':now(),'updated':now(),'payment_log':[],'history':[]}
def evidence(s,key):
    matches=[r for r in s['rows'].values() if any(a['sha']==key for a in r['attachments'])]
    return next((r for r in matches if r['state']!='cancelled'),matches[0] if matches else None)
def add_origin(r,origin):
    if origin not in r['origins']:r['origins'].append(origin);r['rev']+=1;r['updated']=now()

def read_text(a,b,timeout=4):
    # Optional local-only extraction. No document is forwarded to an OCR service.
    ext=a['type']
    cmd=None
    if ext=='.pdf' and shutil.which('pdftotext'):cmd=['pdftotext','-f','1','-l','5','-layout','-','-']
    elif ext in ('.jpg','.png') and shutil.which('tesseract'):cmd=['tesseract','stdin','stdout','-l','rus+eng']
    if cmd:
        try:
            with tempfile.TemporaryFile() as out:
                z=subprocess.run(cmd,input=b,stdout=out,stderr=subprocess.DEVNULL,timeout=timeout,check=False)
                if z.returncode==0:out.seek(0);return out.read(16000).decode('utf-8','replace').strip()
        except (OSError,subprocess.TimeoutExpired):pass
    return ''

def suggestions(text):
    text=text[:16000];out={}
    nums=set(re.findall(r'(?iu)\bИНН\s*[:№]?\s*(\d{10}(?:\d{2})?)\b',text))
    if len(nums)==1:out['inn']=next(iter(nums))
    m=re.search(r'(?iu)\b(сч[её]т|заказ)\s*(?:на оплату\s*)?№\s*([\w./-]{1,60})\s+от\s+(\d{1,2})[./](\d{1,2})[./](\d{4})',text)
    if m:
        out['kind']='order' if m[1].lower()=='заказ' else 'invoice';out['number']=m[2]
        try:out['doc_date']=date(int(m[5]),int(m[4]),int(m[3])).isoformat()
        except ValueError:pass
    amounts=set()
    for match in re.finditer(r'(?im)^(?:\s*)(?:всего\s+к\s+оплате|итого\s+к\s+оплате|сумма\s+к\s+оплате)\s*[:=]?\s*([\d \u00a0]+(?:[,.]\d{2})?)',text):
        try:
            v=cents(match[1]);
            if v:amounts.add(v)
        except ValueError:pass
    if len(amounts)==1:out['amount']=next(iter(amounts))
    return out

def duplicate(s,r,exclude=''):
    # Exact evidence and stable invoice identity block; a weak match always needs a human decision.
    hits=[]
    for v in s['rows'].values():
        if v['id']==exclude or v['state']=='cancelled':continue
        if set(a['sha'] for a in r['attachments']) & set(a['sha'] for a in v['attachments']):return v,'file'
        same_vendor=(bool(r['inn'] and v['inn']) and r['inn']==v['inn']) or (not(r['inn'] and v['inn']) and bool(normalize(r['supplier'])) and normalize(r['supplier'])==normalize(v['supplier']))
        same_num=bool(normalize(r['number'])) and normalize(r['number'])==normalize(v['number'])
        same_date=bool(r['doc_date']) and r['doc_date']==v['doc_date']
        same_amount=r['amount'] is not None and r['amount']==v['amount']
        same_due=bool(r['due']) and r['due']==v['due']
        if same_vendor and same_num and same_date and r['kind']==v['kind']:return v,'identity'
        if (same_num and same_date and same_amount) or (same_vendor and same_amount and (same_date or same_due or same_num)) or (same_vendor and same_num and not(r['doc_date'] and v['doc_date'])) or (same_num and same_date and same_vendor):hits.append(v)
    return (hits[0],'review') if hits else (None,None)

def ingest(source,chat,mid,text,files,warning=''):
    origin={'source':source,'chat':str(chat),'message':str(mid)}
    event=sha(canonical(origin))
    # OCR outside the critical section; exact file bytes remain authoritative.
    items=[(a,b,read_text(a,b) if len(files)==1 else '') for a,b in files]
    with lock():
        s=load()
        if event in s['events']:return s['events'][event],True
        ids=[]
        if len(s['rows'])+max(len(items),1)>MAX_ROWS:raise ValueError('Достигнут лимит графика')
        if not items:
            r=blank(origin,text,warning);r.update(suggestions(text));s['rows'][r['id']]=r;ids.append(r['id'])
        for a,b,raw in items:
            r=evidence(s,a['sha'])
            if r:add_origin(r,origin)
            else:
                r=blank(origin,text+'\n'+raw,warning or ('' if raw or text else 'Заполните реквизиты по оригиналу'));r.update(suggestions(r['text']));store_blob(s,a,b);r['attachments'].append(a);s['rows'][r['id']]=r
            ids.append(r['id'])
        s['events'][event]=ids;save(s);return ids,False

def values(form,categories):
    r={k:field(form.get(k),n) for k,n in [('supplier',200),('inn',12),('number',100),('payer',160),('note',2000)]}
    if r['inn'] and not re.fullmatch(r'\d{10}|\d{12}',r['inn']):raise ValueError('ИНН: 10 или 12 цифр')
    r['kind']=field(form.get('kind'),20);r['priority']=field(form.get('priority'),20);r['category']=field(form.get('category'),40)
    if r['kind'] not in ('invoice','order','other') or r['priority'] not in PRIORITIES or r['category'] not in categories:raise ValueError('Некорректный тип, приоритет или статья')
    manual_urgent=form.get('urgent','')
    if manual_urgent not in ('','yes'):raise ValueError('Некорректная отметка срочности')
    r['urgent']=manual_urgent=='yes'
    r.update(doc_date=day(form.get('doc_date')),due=day(form.get('due')),amount=cents(form.get('amount')))
    return r

def check_ready(r):
    if not r['supplier'] or not r['due'] or not r['amount'] or not r['payer']:raise ValueError('Для включения в график укажите поставщика, сумму, плательщика и дату оплаты')
    if r['kind']=='invoice' and (not r['number'] or not r['doc_date']):raise ValueError('Для счёта укажите номер и дату документа; для платежа без счёта выберите «Прочее»')

def update_row(form,actor,categories,files=()):
    action=form.get('action');rid=form.get('id','');v=values(form,categories)
    if action not in ('draft','schedule'):raise ValueError('Некорректное действие')
    with lock():
        s=load();old=s['rows'].get(rid) if rid else None
        if rid and not old:raise ValueError('Запись не найдена')
        if old:
            if str(old['rev'])!=form.get('rev') or old['state']=='cancelled':raise ValueError('Запись изменилась, обновите страницу')
            r=json.loads(json.dumps(old))
        else:
            if len(s['rows'])>=MAX_ROWS:raise ValueError('Достигнут лимит графика')
            r=blank({'source':'manual','actor':str(actor)})
        r.update(v)
        if r['paid'] and (r['amount'] is None or r['amount']<r['paid']):raise ValueError('Сумма меньше уже учтённой оплаты')
        for a,b in files:
            if not any(x['sha']==a['sha'] for x in r['attachments']):r['attachments'].append(a)
        if len(r['attachments'])>MAX_ATTACH:raise ValueError('Не более 12 документов на платёж')
        if action=='schedule' or r['state']=='scheduled':check_ready(r);r['state']='scheduled'
        other,kind=duplicate(s,r,r['id'])
        # Exact identity/file can only be joined with an existing card. Never allow a second obligation.
        if other and (kind in ('file','identity') or (r['state']=='scheduled' and form.get('distinct')!='yes')):raise Duplicate(other,kind)
        for a,b in files:store_blob(s,a,b)
        r['rev']+=1;r['updated']=now();r['history'].append({'at':now(),'actor':str(actor),'action':action})
        s['rows'][r['id']]=r;save(s);return r['id']

def change(form,actor):
    with lock():
        s=load();r=s['rows'].get(form.get('id'))
        if not r or str(r['rev'])!=form.get('rev'):raise ValueError('Запись изменилась, обновите страницу')
        op=form.get('op');log={'at':now(),'actor':str(actor),'action':op}
        if op=='cancel':
            if r['paid']:raise ValueError('Нельзя отменить запись с учтённой оплатой')
            r['state']='cancelled'
        elif op=='pay':
            if r['state']!='scheduled':raise ValueError('Сначала подтвердите платёж')
            n=cents(form.get('payment'),True);dt=day(form.get('payment_date'),True)
            if dt>today() or n<=0 or n>r['amount']-r['paid']:raise ValueError('Некорректная дата или сумма оплаты')
            r['paid']+=n;log.update(amount=n,date=dt);r['payment_log'].append(log)
        elif op=='recognize':
            if r['state']!='draft':raise ValueError('Распознавание доступно для черновика')
            texts=[]
            for a in r['attachments'][:3]:
                raw=decrypted(blob_path(a['sha']),('AZ-PAYMENT-DOC:'+a['sha']).encode())
                found=read_text(a,raw,timeout=4)
                if found:texts.append(found)
            if texts:
                r['text']=(r['text']+'\n'+'\n'.join(texts))[:16000]
                for k,v in suggestions(r['text']).items():
                    if not r.get(k) or (k=='kind' and not r['number']):r[k]=v
            else:r['warning']='Не удалось извлечь текст автоматически. Проверьте оригинал и внесите реквизиты.'
        elif op=='merge':
            choice=form.get('target_choice','')
            tid,trev=choice.split(':',1) if ':' in choice else (form.get('target'),form.get('target_rev'))
            target=s['rows'].get(tid)
            if r['state']!='draft' or not target or target['id']==r['id'] or target['state']=='cancelled':raise ValueError('Объединять можно только входящий черновик с другой записью')
            if str(target['rev'])!=trev:raise ValueError('Запись назначения изменилась')
            unique={a['sha']:a for a in target['attachments']+r['attachments']}
            if len(unique)>MAX_ATTACH:raise ValueError('Не более 12 документов на платёж')
            target['attachments']=list(unique.values())
            for o in r['origins']:add_origin(target,o)
            target['rev']+=1;target['updated']=now();target['history'].append({**log,'from':r['id']});r['state']='cancelled';r['merged_into']=target['id']
        else:raise ValueError('Некорректное действие')
        r['rev']+=1;r['updated']=now();r['history'].append(log);save(s)


# Webhook connectors are disabled unless an owner-provisioned, private configuration exists.
def config():
    # Absence is disabled. A private/inaccessible parent is fail-closed,
    # never an error on the manual schedule or a way to enable a webhook.
    try:
        CONFIG.lstat()
    except FileNotFoundError:return {}
    except OSError:raise ValueError('Конфигурация мессенджеров недоступна') from None
    try:
        checked(CONFIG)
        d=json.loads(CONFIG.read_bytes())
        if not isinstance(d,dict):raise ValueError
        return d
    except (ValueError,OSError,TypeError):raise ValueError('Конфигурация мессенджеров недоступна') from None

def settings(source):
    c=config().get(source)
    if not isinstance(c,dict) or c.get('enabled') is not True:return None
    if not re.fullmatch(r'-?\d{1,20}',str(c.get('chat_id',''))) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',str(c.get('secret',''))):raise ValueError('Некорректная конфигурация группы')
    if source=='telegram' and not re.fullmatch(r'\d{5,20}:[A-Za-z0-9_-]{20,100}',str(c.get('token',''))):raise ValueError('Некорректный токен')
    if source=='max' and (not isinstance(c.get('file_hosts'),list) or not c['file_hosts'] or any(not re.fullmatch(r'[a-z0-9.-]+',x) or '.' not in x for x in c['file_hosts'])):raise ValueError('Укажите разрешённые хосты файлов MAX')
    return c

class PinnedHTTPS(http.client.HTTPSConnection):
    def connect(self):
        # Enforce public destinations and pin the resolved IP during the TLS connection.
        infos=socket.getaddrinfo(self.host,443,type=socket.SOCK_STREAM)
        addresses=list(dict.fromkeys(x[4][0] for x in infos))
        if not addresses or any(not ipaddress.ip_address(x).is_global for x in addresses):raise ValueError('Запрещённый адрес вложения')
        err=None
        for addr in addresses[:2]:
            sock=None
            try:
                sock=socket.create_connection((addr,443),timeout=self.timeout)
                self.sock=self._context.wrap_socket(sock,server_hostname=self.host);return
            except OSError as ex:
                err=ex
                if sock:sock.close()
        raise OSError('Недоступен сервер вложений') from err

def fetch(url,hosts,limit=MAX_FILE):
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname not in hosts or u.username or u.password or u.port not in (443,None) or u.fragment:raise ValueError('Запрещённый источник файла')
    conn=PinnedHTTPS(u.hostname,443,timeout=5,context=ssl.create_default_context())
    try:
        conn.request('GET',(u.path or '/')+('?' + u.query if u.query else ''),headers={'Accept':'*/*','Connection':'close'})
        res=conn.getresponse()
        if res.status!=200:raise OSError('Не удалось получить вложение')
        length=res.getheader('Content-Length')
        if length and int(length)>limit:raise ValueError('Размер файла превышает лимит')
        data=res.read(limit+1)
        if len(data)>limit:raise ValueError('Размер файла превышает лимит')
        return data
    finally:conn.close()

def telegram_file(c,ref):
    if ref.get('file_size',0)>MAX_FILE:raise ValueError('Файл Telegram больше 10 МБ')
    fid=field(ref.get('file_id'),500)
    if not fid:raise ValueError('Нет идентификатора файла')
    base='https://api.telegram.org/'
    response=json.loads(fetch(base+'bot'+c['token']+'/getFile?file_id='+quote(fid,safe=''),{'api.telegram.org'},1024*1024))
    path=response.get('result',{}).get('file_path')
    if not response.get('ok') or not isinstance(path,str) or not re.fullmatch(r'[A-Za-z0-9_./-]{1,500}',path) or '..' in path.split('/') or path.startswith('/'):raise OSError('Файл Telegram недоступен')
    return fetch(base+'file/bot'+c['token']+'/'+path,{'api.telegram.org'})

def parse_event(source,c,payload):
    if not isinstance(payload,dict):raise ValueError('Некорректное событие')
    if source=='telegram':
        m=payload.get('message')
        if not isinstance(m,dict):return None
        chat=m.get('chat',{});sender=m.get('from',{})
        if chat.get('type') not in ('group','supergroup') or str(chat.get('id'))!=str(c['chat_id']) or sender.get('is_bot') or not sender.get('id'):return None
        mid=str(m.get('message_id',''));text=m.get('caption') or m.get('text') or ''
        refs=[];warnings=[]
        if isinstance(m.get('document'),dict):refs.append((m['document'].get('file_name') or 'Документ',m['document']))
        elif m.get('photo'):refs.append(('Фото.jpg',m['photo'][-1]))
        elif any(k in m for k in ('video','voice','audio','sticker','animation')):warnings.append('Вложение не является счётом PDF/изображением/офисным файлом')
        return str(chat['id']),mid,text,refs,warnings
    if payload.get('update_type')!='message_created':return None
    m=payload.get('message',{});chat=m.get('recipient',{});sender=m.get('sender',{})
    if chat.get('chat_type')!='chat' or str(chat.get('chat_id'))!=str(c['chat_id']) or sender.get('is_bot') or not sender.get('user_id'):return None
    body=m.get('body',{});mid=body.get('mid','');text=body.get('text') or '';refs=[];warnings=[]
    link=m.get('link') or {};forward=link.get('message') or {} if link.get('type')=='forward' else {}
    if not text:text=forward.get('text') or ''
    for a in body.get('attachments') or forward.get('attachments') or []:
        kind=a.get('type');p=a.get('payload') or {}
        if kind in ('file','image'):refs.append((p.get('filename') or a.get('filename') or ('Фото' if kind=='image' else 'Документ'),p))
        else:warnings.append('Неподдерживаемое вложение')
    return str(chat['chat_id']),mid,text,refs,warnings

def receiver(source,c,payload):
    parsed=parse_event(source,c,payload)
    if parsed is None:return [],True
    chat,mid,text,refs,warnings=parsed
    if not mid or len(mid)>200:raise ValueError('Нет идентификатора сообщения')
    text=field(text,16000)
    if text.startswith('/') and not refs:return [],True
    e=sha(canonical({'source':source,'chat':chat,'message':mid}))
    s=load()
    if e in s['events']:return s['events'][e],True
    if not text and not refs and not warnings:return [],True
    if len(refs)>MAX_ATTACH:raise ValueError('Слишком много вложений')
    files=[]
    for name,ref in refs:
        try:
            if source=='telegram':raw=telegram_file(c,ref)
            else:
                if ref.get('size',0)>MAX_FILE:raise ValueError('Файл MAX больше 10 МБ')
                raw=fetch(ref.get('url',''),set(c['file_hosts']))
            files.append(attachment(name,raw))
        except ValueError as exc:
            # Unsupported or oversized original is surfaced as a draft warning. Unreachable CDN retries.
            if 'Запрещённый' in str(exc):raise
            warnings.append(str(exc))
    return ingest(source,chat,mid,text,files,'; '.join(dict.fromkeys(warnings)))

def register(app,login_required,is_owner,csrf_token,require_csrf):
    from flask import g,request,abort,render_template,redirect,url_for,send_file,make_response
    import bank_ledger
    cats={k:label for k,(group,label) in bank_ledger.CATEGORIES.items() if group!='income'}
    def available(source):
        try:return bool(settings(source))
        except (ValueError,TypeError,OSError):return False
    # No public receiver rules at all until a private, valid connector
    # configuration is supplied and the service is restarted.
    enabled=frozenset(k for k in ('telegram','max') if available(k))
    def owned():
        if not is_owner(g.user):abort(403)
    def private(body):
        r=make_response(body);r.headers['Cache-Control']='no-store';return r
    def upload():
        return [attachment(f.filename,f.stream.read(MAX_FILE+1)) for f in request.files.getlist('documents') if f.filename]
    def page(month=None,edit=None,err='',form=None,dupe=None):
        s=load();month=month or today()[:7]
        if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',month):raise ValueError('Некорректный месяц')
        allrows=list(s['rows'].values());drafts=sorted([r for r in allrows if r['state']=='draft'],key=lambda r:r['created'],reverse=True)
        asof=today();priority_filter=request.args.get('priority','');urgency_filter=request.args.get('urgency','');sort=request.args.get('sort','urgency')
        planned=[r for r in allrows if r['state']=='scheduled' and r['due'].startswith(month)]
        overdue=[r for r in allrows if r['state']=='scheduled' and r['due']<asof and r['paid']<r['amount'] and not r['due'].startswith(month)]
        # Counts and sums only verified, scheduled obligations. Drafts never count.
        metrics={'remaining':sum(r['amount']-r['paid'] for r in planned),'overdue':sum(r['amount']-r['paid'] for r in allrows if r['state']=='scheduled' and r['due']<today()),'paid':sum(p['amount'] for r in allrows for p in r['payment_log'] if p['date'].startswith(month))}
        metrics['immediate']=sum(r['amount']-r['paid'] for r in allrows if immediate(r,asof))
        planned=select_rows(planned,priority_filter,urgency_filter,sort,asof)
        overdue=select_rows(overdue,priority_filter,urgency_filter,sort,asof)
        r=s['rows'].get(edit) if edit else None
        if edit and not r:abort(404)
        if r and r['state']=='cancelled':abort(404)
        if r is not None and not dupe:
            d,k=duplicate(s,r,r['id']);dupe=(d,k) if d else None
        current=blank({'source':'manual'}) if r is None else r
        if form:
            current={**current,**{k:form.get(k,'') for k in ('supplier','inn','number','doc_date','due','payer','category','priority','note','kind')},'urgent':form.get('urgent')=='yes'}
        connections={k:k in enabled and available(k) for k in ('telegram','max')}
        return private(render_template('bookkeeping_schedule.html',title='График оплат — Бухгалтерия',month=month,today=today(),drafts=drafts,planned=planned,overdue=overdue,metrics=metrics,edit=r,current=current,show_form=bool(edit or form or request.args.get('new')),amount_value=form.get('amount','') if form else amount_input(current['amount']),error=err,dupe=dupe,csrf=csrf_token(),categories=cats,money=money,amount_input=amount_input,connections=connections,priorities=PRIORITIES,urgencies=URGENCIES,priority_of=priority,urgency_of=lambda z:urgency(z,asof),priority_filter=priority_filter,urgency_filter=urgency_filter,sort=sort,merge_targets=[z for z in allrows if z['state']!='cancelled' and (not r or z['id']!=r['id'])]))
    @app.get(BASE)
    @login_required
    def bookkeeping_payment_schedule():
        owned()
        try:return page(request.args.get('month'),request.args.get('edit'))
        except ValueError as e:return private((str(e),400))
    @app.post(BASE+'save')
    @login_required
    def payment_schedule_save():
        owned();require_csrf()
        try:
            rid=update_row(request.form,g.user['id'],cats,upload());return redirect(url_for('bookkeeping_payment_schedule',month=request.form.get('month'),edit=rid),303)
        except Duplicate as e:return page(request.form.get('month'),request.form.get('id') or None,str(e),request.form,(e.row,e.kind)),409
        except ValueError as e:return page(request.form.get('month'),request.form.get('id') or None,str(e),request.form),400
    @app.post(BASE+'change')
    @login_required
    def payment_schedule_change():
        owned();require_csrf()
        try:
            change(request.form,g.user['id']);return redirect(url_for('bookkeeping_payment_schedule',month=request.form.get('month'),**({'edit':request.form.get('id')} if request.form.get('op')=='recognize' else {})),303)
        except ValueError as e:return private((str(e),400))
    @app.get(BASE+'document/<rid>/<key>')
    @login_required
    def payment_schedule_document(rid,key):
        owned();s=load();r=s['rows'].get(rid);a=next((x for x in r['attachments'] if x['sha']==key),None) if r else None
        if not a:abort(404)
        try:
            b=decrypted(blob_path(key),('AZ-PAYMENT-DOC:'+key).encode())
            if sha(b)!=key:raise ValueError
        except Exception:abort(404)
        return private(send_file(io.BytesIO(b),as_attachment=True,download_name=a['name'],mimetype='application/octet-stream',max_age=0))
    def payment_schedule_hook(source):
        if source not in enabled:abort(404)
        try:c=settings(source)
        except (ValueError,TypeError,OSError):abort(503)
        if not c:abort(404)
        header='X-Telegram-Bot-Api-Secret-Token' if source=='telegram' else 'X-Max-Bot-Api-Secret'
        if not hmac.compare_digest(request.headers.get(header,''),c['secret']):abort(403)
        try:
            ids,replayed=receiver(source,c,request.get_json());return private({'ok':True,'accepted':len(ids),'replay':replayed})
        except (ValueError,OSError,TypeError,KeyError,AttributeError,http.client.HTTPException):return private(({'ok':False,'error':'temporary_import_failure'},503))

    for source in sorted(enabled):
        # Fix each source in its own rule; no generic webhook wildcard.
        def hook(source=source):return payment_schedule_hook(source)
        app.add_url_rule('/api/payment-schedule/'+source,endpoint='payment_schedule_hook_'+source,view_func=hook,methods=['POST'])
