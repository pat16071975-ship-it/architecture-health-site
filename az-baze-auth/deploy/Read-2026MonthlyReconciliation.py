#!/usr/bin/env python3
"""Reconcile 12 monthly service totals and report views. Read only; no patient identities."""
import os,pwd,grp,subprocess as sp
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3,os
from collections import defaultdict,Counter
from pathlib import Path
from datetime import date,timedelta,datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo
real=sqlite3.connect
def ro(database,*args,**kw):
    if database==':memory:':return real(database,*args,**kw)
    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')
    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c
sqlite3.connect=ro
import report_storage as s,doctor_economics as d,ident_az_v2 as v,ident_az_reports as r,provider_resolution,doctor_service_totals as dst

def emit(k,x):print(k+'='+json.dumps(x,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
def money(x):
    if x is None or isinstance(x,bool):raise ValueError('MONEY')
    a=D(str(x));assert a.is_finite(),'MONEY';return a
def total(vals):return sum(vals,D(0))
def close(a,b):return a is not None and b is not None and abs(money(a)-money(b))<=D('.01')
def add_row(groups,doctors,kind,provider,amt):
    if kind=='retail':groups['retail']+=amt;return
    direction,name=provider
    groups[direction]+=amt
    doctors[(direction,name)]+=amt

def scopes():return dict.fromkeys(('dent','structure','lab','retail','ignore','unmapped'),D(0))
def rows_output(doctor):return [{'direction':k[0],'name':k[1],'amount':a} for k,a in sorted(doctor.items())]
def summap(m):return total(money(x) for x in m.values()) if isinstance(m,dict) and all(x is not None for x in m.values()) else None

def snap_totals(snapshot,month):
    m=snapshot.get('months',{}).get(month,{})
    by=defaultdict(D);groups=scopes()
    for pid,lines in m.get('services',{}).items():
        p=snapshot.get('providers',{}).get(pid,{})
        direction=p.get('direction','unmapped');direction=direction if direction in groups else 'unmapped'
        name=p.get('name') or 'IDENT '+str(pid)
        for row in lines:add_row(groups,by,row.get('kind'),(direction,name),money(row['amount']))
    return m,groups,dict(by)

start=date(2026,1,1);stop=min(date(2027,1,1),datetime.now(ZoneInfo('Asia/Novosibirsk')).date())
assert stop>=date(2026,12,23),'AUDIT_PERIOD'
store=v.configured_store();assert store is not None,'SOURCE_UNAVAILABLE';sid=r.registered_stream(store,'service_lines_v1');assert sid
snap=d.read_json(d.STATE/'snapshot.json',None);assert snap and isinstance(snap.get('months'),dict),'NO_DOCTOR_SNAPSHOT'
history=d.read_json(d.STATE/'confirmed-history-2026.json',None) or {};emit('SNAPSHOT_INFO',{'createdAt':snap.get('createdAt'),'months':sorted(snap['months']),'history_months':sorted(history.get('months',{})),'history_fields':{k:sorted(x.keys()) for k,x in history.get('months',{}).items() if isinstance(x,dict)}})
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c,store.connect() as sc:
    c.row_factory=sqlite3.Row;c.execute('BEGIN');sc.execute('BEGIN');assert c.execute('PRAGMA query_only').fetchone()[0]==sc.execute('PRAGMA query_only').fetchone()[0]==1
    mappings,ignored=s._management_doctor_provider_mappings(c)
    policy=provider_resolution.effective_policy(c,r.policy_value(v.private_config(os.environ.get('AZ_IDENT_V2_SERVICE_POLICY') or v.DEFAULT_POLICY)))
    catalog=d.provider_catalog(sc,store,policy,mappings,ignored)
    names=defaultdict(set)
    for name,targets in r.approved_names(mappings,ignored).items():names[dst._name(name)].update(targets)
    # Audit archive and automatic data independently. Never add two sources for the same date.
    archive={};archive_errors=set();duplicate_archive_days=set()
    cols={x[1] for x in c.execute('PRAGMA table_info(daily_uploads)')}
    if {'data_date','normalized_json','services_sha256'}<=cols:
        for day,raw,sha in c.execute('SELECT data_date,normalized_json,services_sha256 FROM daily_uploads WHERE data_date>=? AND data_date<? ORDER BY data_date',(start.isoformat(),stop.isoformat())):
            if not sha:continue
            if day in archive or day in archive_errors:duplicate_archive_days.add(day);continue
            try:
                x=json.loads(raw);assert x.get('data_date')==day and isinstance(x.get('items'),list) and isinstance(x.get('retail_items'),list)
                gs=scopes();ds=defaultdict(D);n=0
                for field in ('items','retail_items'):
                    for row in x[field]:
                        assert row.get('date')==day
                        a=money(row['amount']);targets=names[dst._name(row.get('staff'))]
                        provider=next(iter(targets)) if len(targets)==1 else ('unmapped','Не сопоставлен: '+str(row.get('staff') or 'Без исполнителя'))
                        if provider[0] not in gs:provider=('unmapped',provider[1])
                        add_row(gs,ds,'retail' if field=='retail_items' else 'service',provider,a);n+=1
                archive[day]=(gs,dict(ds),n,x)
            except (TypeError,ValueError,KeyError,AssertionError,ArithmeticError,AttributeError):archive_errors.add(day)
    for day in duplicate_archive_days:archive.pop(day,None)
    view=s._build_management_view(c);status=view.get('ident_status') or {}
    billed={x['date']:x.get('billedTotal') for x in status.get('billed_core_days',[])};retail={x['date']:x.get('retailBilled') for x in status.get('retail_core_days',[])}
    data=view.get('data') or {};down=view.get('downstream_rows') or {}
    md_days={x['date']:x for x in view.get('doctor_days',[]) if isinstance(x,dict) and 'date'in x}
    lab_days={x['date']:x for x in view.get('lab_days',[]) if isinstance(x,dict) and 'date'in x}
    paid_periods=view.get('doctor_paid_periods') or [];lab_paid=view.get('lab_paid') or []
    try:
        ztl_periods=s._automatic_ztl_paid_periods([])
    except (AttributeError,ValueError,TypeError,KeyError,OSError,sqlite3.Error):ztl_periods=[]
    exact=d.exact_days(sc,sid,start,stop)
    raw={};seen={};dupes=set();invalid=set()
    for day,sid2 in sorted(exact.items()):
        gs=scopes();ds=defaultdict(D);n=0;rows=[]
        for row in d.rows_for(sc,sid,sid2,day):
            x=row['data'];rid=row['external_id']
            if rid in seen:dupes.update((day,seen[rid]))
            else:seen[rid]=day
            if row.get('operation')!='upsert' or x.get('status')!='posted' or x.get('report_date')!=day:invalid.add(day);continue
            a=money(x['billed_amount']);pid=x.get('provider_id');provider=catalog.get(pid,{})
            direction=provider.get('direction','unmapped');direction=direction if direction in gs else 'unmapped'
            add_row(gs,ds,x.get('line_kind'),(direction,provider.get('name') or ('IDENT '+str(pid) if pid is not None else 'Без исполнителя')),a);n+=1;rows.append(row)
        raw[day]=(gs,dict(ds),n,rows)
    # The overlap check uses existing bill signatures, not names of patients or bill identifiers in output.
    conflicts=set();unverified_overlap=set();matched=set()
    known=r.approved_names(mappings,ignored)
    for day in raw.keys() & archive.keys():
        try:
            a=r.bill_signatures(archive[day][3],known);b=r.bill_signatures(r.from_wire(raw[day][3],day,policy['provider_links'],known),known)
            (matched if a==b else conflicts).add(day)
        except Exception:unverified_overlap.add(day)
    def gather(table,days):
        gs=scopes();ds=defaultdict(D);n=0
        for day in days:
            if day not in table:continue
            g,dd,nn,_=table[day]
            for k,a in g.items():gs[k]+=a
            for k,a in dd.items():ds[k]+=a
            n+=nn
        return gs,dict(ds),n
    outcomes=[]
    for i in range(1,13):
        month=f'2026-{i:02d}';first=date(2026,i,1);end=min(stop,date(2026,i+1,1) if i<12 else date(2027,1,1));days=[(first+timedelta(days=j)).isoformat() for j in range((end-first).days)];last=days[-1];dayset=set(days)
        automatic_days=sorted(dayset & raw.keys());archive_days=sorted(dayset & archive.keys());missing=sorted(dayset-raw.keys()-archive.keys());bad=sorted(dayset & (dupes|invalid));overlap=sorted(dayset & conflicts)
        # For diagnostic totals only: exact automatic wins for the date; archive used only when automatic is absent.
        selected={day:raw[day] if day in raw else archive[day] for day in days if day in raw or day in archive}
        gs,doc,n=gather(selected,days);ag,ad,an=gather(raw,days);hg,hd,hn=gather(archive,days)
        m,sg,sd=snap_totals(snap,month)
        saved_total=total(sg.values()) if m.get('services') is not None else None
        source_total=total(gs.values()) if selected else None
        source_nonretail=source_total-gs['retail'] if source_total is not None else None
        complete=not missing and not bad and not overlap and not (dayset & unverified_overlap)
        exact_auto=len(automatic_days)==len(days) and not bad
        # No claim of archive row-ID uniqueness; only the automatic external IDs are verified.
        view_date=last if last in down or last in data else None
        bill=billed.get(last);down_bill=(down.get(last) or {}).get('billedTotal');manual_bill=(data.get(last) or {}).get('billedTotal')
        management_bill=bill if bill is not None else (down_bill if down_bill is not None else manual_bill)
        sd_match={k:doc.get(k,D(0))-sd.get(k,D(0)) for k in set(doc)|set(sd) if k[0]!='ignore' and not close(doc.get(k,D(0)),sd.get(k,D(0)))}
        same_period=bool(m and (m.get('servicesThrough')==last or (i<12 and m.get('serviceComplete') is True)) and not m.get('serviceMissingDays'))
        paid=[x for x in paid_periods if isinstance(x,dict) and x.get('from')==days[0] and x.get('to')==last]
        paid_one=paid[0] if len(paid)==1 else None
        managed_doctor={};managed_lab=None;md_missing=[]
        for day in days:
            w=md_days.get(day)
            if not w or w.get('complete') is not True:md_missing.append(day);continue
            for group,direction in (('dentists','dent'),('clinicDocs','structure')):
                for name,val in (w.get(group) or {}).items():
                    if val is not None:managed_doctor[(direction,name)]=managed_doctor.get((direction,name),D(0))+money(val)
        lab_values=[lab_days.get(day,{}).get('services') for day in days]
        if all(x is not None for x in lab_values):managed_lab=total(money(x) for x in lab_values)
        emit('MONTH',{'month':month,'through':last,'expected_days':len(days),'automatic_days':len(automatic_days),'archive_days':len(archive_days),'archive_only_days':len(set(archive_days)-set(automatic_days)),'missing_days':missing,'archive_invalid_days':sorted(dayset & archive_errors),'archive_duplicate_days':sorted(dayset & duplicate_archive_days),'overlap_equal_days':len(dayset & matched),'overlap_conflicting_days':overlap,'overlap_unverified_days':sorted(dayset & unverified_overlap),'duplicate_or_invalid_automatic_days':bad,'source_classification':gs if selected else None,'automatic_classification':ag if automatic_days else None,'archive_classification':hg if archive_days else None,'source_total_known':source_total,'source_nonretail_known':source_nonretail,'source_rows':n,'complete_selected_days_and_overlap':complete,'exact_automatic_month':exact_auto,'analytics_classification':sg if m else None,'analytics_nonretail':saved_total,'analytics_same_period':same_period,'analytics_service_complete':m.get('serviceComplete'),'analytics_service_days':m.get('serviceDays'),'analytics_doctor_difference_count':len(sd_match) if complete and same_period else None,'management_date':view_date,'management_billed':management_bill,'management_automatic_billed':bill,'downstream_billed':down_bill,'management_retail_row':retail.get(last),'management_billed_matches_selected_source':close(management_bill,source_total) if complete else None,'management_doctor_daily_coverage':len(days)-len(md_missing),'management_lab_services':managed_lab,'source_minus_analytics':source_nonretail-saved_total if complete and same_period and source_nonretail is not None and saved_total is not None else None})
        all_keys=set(doc)|set(sd)|set(managed_doctor)
        emit('DOCTORS',{'month':month,'through':last,'source_complete':complete,'analytics_same_period':same_period,'rows':[{'direction':k[0],'name':k[1],'source_known':doc.get(k,D(0)) if selected else None,'analytics':sd.get(k,D(0)) if m else None,'management_daily_known':managed_doctor.get(k,D(0)) if len(md_missing)<len(days) and k[0] in ('dent','structure') else None,'source_minus_analytics':doc.get(k,D(0))-sd.get(k,D(0)) if complete and same_period else None} for k in sorted(all_keys)]})
        if paid_one:
            emit('CREDITED_PAID_SEPARATE',{'month':month,'through':last,'dentists':paid_one.get('dentists'),'clinicDocs':paid_one.get('clinicDocs'),'unassignedPaid':paid_one.get('unassignedPaid'),'directionPaid':paid_one.get('directionPaid'),'source':paid_one.get('source'),'patient_only_r5':paid_one.get('_patient_only_r5')})
        else:emit('CREDITED_PAID_SEPARATE',{'month':month,'through':last,'matching_periods':len(paid),'status':'NO_UNIQUE_EXACT_REPORT_INTERVAL'})
        ztl=[z for z in ztl_periods if isinstance(z,dict) and z.get('from')==days[0] and isinstance(z.get('to'),str)]
        exact_ztl=[z for z in ztl if z['to']==last]
        z=exact_ztl[0] if len(exact_ztl)==1 else (ztl[0] if len(ztl)==1 else None)
        emit('ZTL_CREDITED_PAID_SEPARATE',{'month':month,'requested_through':last,'source_through':z['to'] if z else None,'same_period':bool(z and z['to']==last),'paid':z.get('paid') if z else None,'patientPaid':z.get('patientPaid') if z else None,'corporatePaid':z.get('corporatePaid') if z else None})
        outcomes.append({'month':month,'automatic_exact':exact_auto,'selected_complete':complete,'management_billed_match':close(management_bill,source_total) if complete else None,'analytics_doctors_match':not sd_match if complete and same_period else None,'retail_known':gs['retail'] if selected else None})
    emit('AUDIT_SUMMARY',{'months':outcomes,'automatic_duplicate_day_count':len(dupes),'archive_row_id_uniqueness':'NOT_ASSERTED_NO_STABLE_LINE_IDS','retail_row_installed':bool(retail),'all_12_automatic_exact':all(x['automatic_exact'] for x in outcomes),'all_12_selected_complete':all(x['selected_complete'] for x in outcomes),'all_12_management_billed_match':all(x['management_billed_match'] is True for x in outcomes),'all_12_analytics_doctors_match':all(x['analytics_doctors_match'] is True for x in outcomes)})
print('AZ_2026_MONTHLY_RECONCILIATION=COMPLETE; READ_ONLY_DATABASE; NO_DEPLOY; NO_PATIENT_IDENTITIES',flush=True)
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
