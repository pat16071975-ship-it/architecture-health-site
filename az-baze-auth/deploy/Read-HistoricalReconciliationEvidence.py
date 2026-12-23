#!/usr/bin/env python3
"""Identify the source of historical accrual and classification differences. Read only; no patient identities."""
import os,pwd,grp,subprocess as sp
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
BODY=r'''
import ast,base64,contextlib,hashlib,inspect,json,os,re,sqlite3,zlib
from collections import Counter,defaultdict
from pathlib import Path
from datetime import date,datetime,timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,doctor_economics as d,ident_az_v2 as v,ident_az_reports as r,provider_resolution as pr,doctor_service_totals as dst

def emit(k,x):print(k+'='+json.dumps(x,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
def money(x):
    if x is None or isinstance(x,bool):raise ValueError('MONEY')
    a=D(str(x));assert a.is_finite(),'MONEY';return a
def sm(it):return sum(it,D(0))
def add(a,b):
    for key,val in b.items():a[key]+=val
def diff(a,b):return {k:a.get(k,D(0))-b.get(k,D(0)) for k in sorted(set(a)|set(b)) if a.get(k,D(0))!=b.get(k,D(0))}
def compact_map(x):return [{'direction':k[0],'name':k[1],'amount':a} for k,a in sorted(x.items()) if a]
def snapshot_totals(snapshot,month):
    m=snapshot.get('months',{}).get(month,{})
    totals=defaultdict(D)
    for pid,lines in m.get('services',{}).items():
        p=snapshot.get('providers',{}).get(pid,{})
        totals[(p.get('direction','unmapped'),p.get('name') or 'IDENT '+str(pid))]+=sm(money(x['amount']) for x in lines)
    return totals
# Only source code, not config files or connection information.
modules=[(d,('apply_confirmed_history','provider_catalog','collect_month','build_snapshot','report_data')),(s,('_build_management_view','_derive_downstream_report_rows','_management_doctor_provider_mappings','_merge_automatic_doctor_paid_periods','_management_ident_projection')),(r,('project_billed_core','project','merge_cash_core')),(pr,('effective_policy',)),(dst,('service_days',))]
for module,funcs in modules:
    p=Path(module.__file__).resolve();f={name:inspect.getsource(getattr(module,name)) for name in funcs if callable(getattr(module,name,None))}
    emit('SOURCE_RECEIPT',{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'functions':list(f),'zlib_base64':base64.b64encode(zlib.compress(json.dumps(f,ensure_ascii=False).encode(),9)).decode()})
start=date(2026,1,1);stop=min(date(2027,1,1),datetime.now(ZoneInfo('Asia/Novosibirsk')).date())
assert stop>=date(2026,12,23),'AUDIT_PERIOD'
store=v.configured_store();assert store is not None;sid=r.registered_stream(store,'service_lines_v1');assert sid
snap=d.read_json(d.STATE/'snapshot.json',None);assert snap and isinstance(snap.get('months'),dict)
history=d.read_json(d.STATE/'confirmed-history-2026.json',None) or {};assert isinstance(history.get('months',{}),dict)
# The proof is an aggregate metadata object; do not print arbitrary source fields, rows or patient identities.
def safe_proof(proof):
    if not isinstance(proof,dict):return {'type':type(proof).__name__}
    out={}
    for k,value in proof.items():
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,60}',str(k)):continue
        key=str(k).lower()
        if any(z in key for z in ('token','secret','password','patient','invoice','order_id','person','connection','server','credential')):continue
        if isinstance(value,(int,float,bool)) or value is None:out[k]=value
        elif isinstance(value,str) and (re.fullmatch(r'[0-9a-f]{40,64}',value) or re.fullmatch(r'[-+0-9.,:TZ ]+',value) or key in ('scope','status','coverage','source','version') and re.fullmatch(r'[\w:./ -]{1,100}',value)):out[k]=value
        elif isinstance(value,dict):out[k]={'count':len(value)}
        elif isinstance(value,list):out[k]={'count':len(value)}
    return {'keys':[str(k) for k in proof if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,60}',str(k))],'values':out}
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c,store.connect() as sc:
    c.row_factory=sqlite3.Row;c.execute('BEGIN');sc.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==sc.execute('PRAGMA query_only').fetchone()[0]==1
    mappings,ignored=s._management_doctor_provider_mappings(c);policy=pr.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
    catalog=d.provider_catalog(sc,store,policy,mappings,ignored);aliases=defaultdict(set)
    for name,targets in r.approved_names(mappings,ignored).items():aliases[dst._name(name)].update(targets)
    targets=('Морозова','Леонова','Савин','Игнатенко')
    def relevant(name):return isinstance(name,str) and any(name.startswith(x) for x in targets)
    identities=[]
    for pid in sorted(set(catalog)|set(history.get('providers',{}))|set(snap.get('providers',{}))):
        cp=catalog.get(pid,{});hp=history.get('providers',{}).get(pid,{});sp=snap.get('providers',{}).get(pid,{});link=policy['provider_links'].get(pid)
        if any(relevant(x) for x in (cp.get('name'),hp.get('name'),sp.get('name'),link)):
            identities.append({'id':pid,'catalog':{k:cp.get(k) for k in ('name','direction','active')},'history':{k:hp.get(k) for k in ('name','direction','active')},'snapshot':{k:sp.get(k) for k in ('name','direction','active')},'policy_alias':link,'policy_matches':sorted(aliases.get(dst._name(link),set()))})
    emit('PROVIDER_LINK_EVIDENCE',{'identities':identities,'existing_aliases':{direction:{source:display for source,display in tab.items() if relevant(source) or relevant(display)} for direction,tab in mappings.items()},'ignored_matching':sorted(x for x in ignored if relevant(x))})
    # Archive service and retail detail as existing import stored it; never count archive and automatic together on overlapping days.
    archive={};archive_bad=[];cols={x[1] for x in c.execute('PRAGMA table_info(daily_uploads)')}
    if {'data_date','normalized_json','services_sha256'}<=cols:
        for day,raw,sha in c.execute('SELECT data_date,normalized_json,services_sha256 FROM daily_uploads WHERE data_date>=? AND data_date<? ORDER BY data_date',(start.isoformat(),stop.isoformat())):
            if not sha:continue
            try:
                x=json.loads(raw);assert x.get('data_date')==day and isinstance(x.get('items'),list) and isinstance(x.get('retail_items'),list)
                groups={'service':defaultdict(D),'retail':defaultdict(D)}
                for field,kind in (('items','service'),('retail_items','retail')):
                    for row in x[field]:
                        assert row.get('date')==day
                        a=money(row['amount']);t=aliases.get(dst._name(row.get('staff')),set());key=next(iter(t)) if len(t)==1 else ('unmapped','Не сопоставлен: '+str(row.get('staff') or 'Без исполнителя'))
                        groups[kind][key]+=a
                if day in archive:archive_bad.append(day);archive.pop(day,None)
                elif day not in archive_bad:archive[day]=groups
            except (TypeError,ValueError,KeyError,AssertionError,ArithmeticError,AttributeError):archive_bad.append(day);archive.pop(day,None)
    exact=d.exact_days(sc,sid,start,stop);auto={};seen=set();duplicate_count=0
    for day,sid2 in sorted(exact.items()):
        groups={'service':defaultdict(D),'retail':defaultdict(D)}
        for row in d.rows_for(sc,sid,sid2,day):
            x=row['data'];assert row.get('operation')=='upsert' and x.get('status')=='posted' and x.get('report_date')==day
            rid=row['external_id'];duplicate_count+=rid in seen;seen.add(rid)
            pid=x.get('provider_id');p=catalog.get(pid,{});key=(p.get('direction','unmapped'),p.get('name') or ('IDENT '+str(pid) if pid is not None else 'Без исполнителя'))
            groups['retail' if x.get('line_kind')=='retail' else 'service'][key]+=money(x['billed_amount'])
        auto[day]=groups
    view=s._build_management_view(c);status=view.get('ident_status') or {};md={x['date']:x for x in view.get('doctor_days',[]) if isinstance(x,dict) and 'date'in x};data=view.get('data') or {};down=view.get('downstream_rows') or {}
    billed={x['date']:x.get('billedTotal') for x in status.get('billed_core_days',[])};paid_periods=view.get('doctor_paid_periods') or []
    fresh=d.build_snapshot(c,None);finance=d.report_data(source=d.payroll_sources(),manual=d.load_manual(),snapshot=snap)
    for i in range(1,13):
        month=f'2026-{i:02d}';first=date(2026,i,1);end=min(stop,date(2026,i+1,1) if i<12 else date(2027,1,1));days=[(first+timedelta(days=j)).isoformat() for j in range((end-first).days)];last=days[-1]
        hist=history.get('months',{}).get(month,{}) or {};raw_hist=hist.get('services');shape={'type':type(raw_hist).__name__,'count':len(raw_hist) if isinstance(raw_hist,(dict,list)) else None}
        if isinstance(raw_hist,dict) and raw_hist:
            example=next(iter(raw_hist.values()));shape['value_type']=type(example).__name__;shape['value_keys']=[str(k) for k in example if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,60}',str(k))] if isinstance(example,dict) else list(example[0].keys()) if isinstance(example,list) and example and isinstance(example[0],dict) else None
        elif isinstance(raw_hist,list) and raw_hist and isinstance(raw_hist[0],dict):shape['value_keys']=list(raw_hist[0].keys())
        if hist:emit('HISTORY_PROOF',{'month':month,'proof':safe_proof(hist.get('proof')),'service_shape':shape})
        selected={'service':defaultdict(D),'retail':defaultdict(D)};archive_sums={'service':defaultdict(D),'retail':defaultdict(D)};auto_sums={'service':defaultdict(D),'retail':defaultdict(D)};mgmt=defaultdict(D);overlap_diff=[];missing=[];coverage=Counter()
        for day in days:
            a=auto.get(day);h=archive.get(day);m=md.get(day)
            if a:
                for key in auto_sums:add(auto_sums[key],a[key])
            if h:
                for key in archive_sums:add(archive_sums[key],h[key])
            selected_day=a or h
            if selected_day:
                for key in selected:add(selected[key],selected_day[key])
            else:missing.append(day)
            if a and h:
                da=diff(a['service'],h['service']);dr=diff(a['retail'],h['retail'])
                if da or dr:overlap_diff.append({'day':day,'service_auto_minus_archive':compact_map(da),'retail_auto_minus_archive':compact_map(dr),'all_delta':sm(da.values())+sm(dr.values())})
            if m and m.get('complete') is True:
                for key,direction in (('dentists','dent'),('clinicDocs','structure')):
                    for name,val in (m.get(key) or {}).items():
                        if val is not None:mgmt[(direction,name)]+=money(val)
            head=sc.execute('SELECT h.invalidated,h.full_snapshot_id,h.latest_snapshot_id,s.coverage FROM day_heads h LEFT JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id WHERE h.stream_id=? AND h.day=?',(sid,day)).fetchone()
            coverage['no_head' if head is None else 'invalidated' if head[0] else 'exact' if a else 'latest_'+str(head[3])]+=1
        source=selected['service'];published=snapshot_totals(snap,month);fresh_month=snapshot_totals(fresh,month)
        paid=finance.get('months',{}).get(month,{}).get('finance',{});pays=defaultdict(D);known_counts=Counter();paid_missing=Counter()
        for pid,entry in paid.items():
            p=snap.get('providers',{}).get(pid,{});direction=p.get('direction','unmapped')
            if entry.get('paid') is not None:pays[direction]+=money(entry['paid']);known_counts[direction]+=1
            elif pid in snap.get('months',{}).get(month,{}).get('services',{}):paid_missing[direction]+=1
        exact_paid=[x for x in paid_periods if x.get('from')==days[0] and x.get('to')==last];smth=snap['months'].get(month,{})
        emit('MONTH_EVIDENCE',{'month':month,'through':last,'coverage':dict(coverage),'archive_missing_and_no_auto':missing,'archive_invalid_days':[x for x in archive_bad if x[:7]==month],'source_selected_service':sm(source.values()),'source_selected_retail':sm(selected['retail'].values()),'archive_service':sm(archive_sums['service'].values()),'archive_retail':sm(archive_sums['retail'].values()),'automatic_service':sm(auto_sums['service'].values()),'automatic_retail':sm(auto_sums['retail'].values()),'published_services':sm(published.values()),'fresh_services':sm(fresh_month.values()),'published_vs_fresh':compact_map(diff(published,fresh_month)),'source_vs_analytics':compact_map(diff(source,published)),'overlap_money_diff_days':len(overlap_diff),'overlap_money_details':overlap_diff,'management_doctor_vs_selected_nonretail':compact_map(diff(mgmt,{k:v for k,v in source.items() if k[0] in ('dent','structure')})),'selected_retail_by_provider':compact_map(selected['retail']),'management_last_raw_billed':(data.get(last) or {}).get('billedTotal'),'management_last_downstream_billed':(down.get(last) or {}).get('billedTotal'),'management_automatic_billed':billed.get(last),'management_available_dates_in_month':sum(x[:7]==month for x in data),'analytics_paid_by_direction':dict(pays),'analytics_paid_known_counts':dict(known_counts),'analytics_paid_missing_with_services':dict(paid_missing),'analytics_paid_through':smth.get('paidThrough'),'analytics_unassignedPaid':smth.get('unassignedPaid'),'analytics_directionPaid':smth.get('directionPaid'),'exact_management_paid_periods':len(exact_paid),'management_paid_direction':exact_paid[0].get('directionPaid') if len(exact_paid)==1 else None})
    emit('FINAL_STATUS',{'automatic_duplicate_count':duplicate_count,'snapshot_signature_matches_fresh':snap.get('signature')==fresh.get('signature'),'database_read_only':True,'no_deploy':True})
print('AZ_HISTORICAL_RECONCILIATION_EVIDENCE=COMPLETE; READ_ONLY; NO_PATIENT_IDENTITIES',flush=True)
'''
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    sp.run([str(R/'venv/bin/python'),'-B','-c',BODY],cwd=R,env=env,user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid),check=True,timeout=600)
if __name__=='__main__':main()
