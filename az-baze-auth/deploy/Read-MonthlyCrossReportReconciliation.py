#!/usr/bin/env python3
"""Read-only audit of 2026 report consumers and current source. No patient data."""
import os,pwd,grp,subprocess as sp
from pathlib import Path
R=Path('/opt/az-baze-auth');U='az-baze-auth.service'
def prop(k):return sp.check_output(['systemctl','show',U,'-p',k,'--value'],text=True,timeout=10).strip()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
BODY=r'''
import contextlib,json,sqlite3
from collections import Counter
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
import report_storage as s,doctor_economics as d,ident_ztl as z

def emit(k,x):print(k+'='+json.dumps(x,ensure_ascii=False,default=str,separators=(',',':')),flush=True)
def eq(a,b):
    if a is None or b is None:return False
    try:return abs(D(str(a))-D(str(b)))<=D('.01')
    except (ValueError,TypeError,ArithmeticError):return False
def total(it):return sum((D(str(x)) for x in it),D(0))
counts=Counter()
def compare(report,metric,expected,actual,day,required=True):
    status='MATCH' if eq(expected,actual) else ('DIFFERENT' if expected is not None and actual is not None else 'NOT_AVAILABLE')
    counts[report,metric,status]+=1
    return {'date':day,'expected':expected,'actual':actual,'status':status}
def optional(label,fn,default):
    try:return fn()
    except Exception as e:
        emit('CONSUMER_ERROR',{'consumer':label,'error_type':type(e).__name__})
        counts[label,'runtime','ERROR']+=1
        return default

today=datetime.now(ZoneInfo('Asia/Novosibirsk')).date()
emit('NOVOSIBIRSK_NOW',today.isoformat())
months=['2026-%02d'%i for i in range(1,13)]
with contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:
    c.row_factory=sqlite3.Row;c.execute('BEGIN')
    fresh=s._build_management_view(c);view=s.read_management_view(c)
    status=view.get('ident_status') or {}
    rows=s.downstream_report_rows(c)
    billed={x['date']:x for x in status.get('billed_core_days',[])}
    retail={x['date']:x for x in status.get('retail_core_days',[])}
    hist={x['from'][:7]:x for x in status.get('reconciled_service_months',[])}
    periods={(x['from'],x['to']):x for x in view['doctor_paid_periods']}
    cash={x['date']:x for x in status.get('cash_core_days',[])}
    visits={x['date']:x for x in status.get('completed_visit_days',[])}
    pub=s._management_ident_projection(status,False)
    emit('MANAGEMENT_CACHE',{'downstream_equal':rows==fresh.get('downstream_rows'),'billed_equal':billed=={x['date']:x for x in fresh['ident_status'].get('billed_core_days',[])},'public_retail_equal':pub.get('retail_core_days')==status.get('retail_core_days'),'public_month_equal':pub.get('reconciled_service_months')==status.get('reconciled_service_months'),'paid_equal':view['doctor_paid_periods']==fresh['doctor_paid_periods']})
    cached=d.read_json(d.STATE/'snapshot.json',None)
    assert cached and cached.get('months'),'ANALYTICS_SNAPSHOT_MISSING'
    snap=d.build_snapshot(c,None)
    report=d.report_data(source=d.payroll_sources(),manual=d.load_manual(),snapshot=cached)
    latest_report=d.report_data(source=d.payroll_sources(),manual=d.load_manual(),snapshot=snap)
    def finrez(flag):
        import finrez as f
        f.db=lambda:c
        return f._management_months(forecast=flag)
    fin=optional('FINREZ',lambda:finrez(False),{})
    forecast=optional('FORECAST',lambda:finrez(True),{})
    dash=optional('DASHBOARD',lambda:s.dashboard_projection(rows),{})
    import advertising_report as ad
    # The actual ZTL API uses this projection; compare raw received rows separately.
    zsrc=optional('ZTL_SOURCE',z.read_latest,{}) or {}
    original_read=z.read_latest
    try:
        # Use one source revision for the two independently implemented paths.
        z.read_latest=lambda:zsrc
        zreport=optional('ZTL_REPORT',lambda:s._automatic_ztl_paid_periods(view['lab_paid']),[])
    finally:
        z.read_latest=original_read
    zrows={x['period_from'][:7]:x for x in zsrc.get('months',[])}
    zpub={x['from'][:7]:x for x in zreport if x.get('source')=='ztl_paid_period_v1'}
    emit('ZTL_META',{'sequence':zsrc.get('sequence'),'coverage':zsrc.get('coverage'),'source_months':len(zrows),'projected_months':len(zpub),'duplicate_source_periods':len(zsrc.get('months',[]))-len(zrows),'duplicate_report_periods':sum(x.get('source')=='ztl_paid_period_v1' for x in zreport)-len(zpub)})
    def consumer(label,record,m,billday,paidday):
        if not record:
            counts[label,'coverage','NO_MONTH']+=1
            return {'status':'NO_MONTH'}
        day=record.get('date')
        if not day:return {'status':'DATE_MISSING'}
        ref=rows.get(day,{})
        result={'date':day,'closed_accrual_date':billday,'paid_date':paidday,'metrics':{}}
        for field in ('billedTotal','retailBilled','cashTotal','cashOOO','cashIP','factMedicine','factLab','cashUnallocated','grossRevenue','primary','repeat','dentPrimary','dentRepeat','clinicPrimary','clinicRepeat'):
            if field in record or field=='billedTotal' and label in ('FINREZ','FORECAST'):
                result['metrics'][field]=compare(label,field,ref.get(field),record.get(field),day)
        for group,name in [('dentistry','dentists'),('structure','clinicDocs'),('lab','lab')]:
            if isinstance(record.get('paidDirection'),dict):
                result['metrics']['paid_'+group]=compare(label,'paid_'+group,(ref.get('paidDirection') or {}).get(group),record['paidDirection'].get(group),record.get('paidThrough'))
        # A same-day match can still be stale for the full latest closed period.
        if day<billday:
            result['coverage']='EARLIER_THAN_LATEST_CLOSED'
            counts[label,'coverage','EARLIER_THAN_LATEST_CLOSED']+=1
        elif day==billday and not eq(record.get('billedTotal'),billed.get(billday,{}).get('billedTotal')) and label in ('FINREZ','FORECAST'):
            result['latest_billed_comparison']=compare(label,'latest_closed_billed',billed.get(billday,{}).get('billedTotal'),record.get('billedTotal'),day)
        return result
    def provider_amounts(snapshot,month):
        return {pid:total(x['amount'] for x in rr) for pid,rr in snapshot['months'][month].get('services',{}).items()}
    for month in months:
        a,b=d.bounds(month)
        last=(min(b,today)-timedelta(days=1)).isoformat()
        sm=cached['months'].get(month,{})
        fm=snap['months'].get(month,{})
        if not sm or not fm:
            emit('MONTH_MISSING',month);continue
        cd=provider_amounts(cached,month);fd=provider_amounts(snap,month)
        diff=[pid for pid in set(cd)|set(fd) if cd.get(pid,D(0))!=fd.get(pid,D(0))]
        cf=report['months'][month]['finance'];ff=latest_report['months'][month]['finance']
        mismatched_paid=[pid for pid in set(cf)|set(ff) if cf.get(pid,{}).get('paid')!=ff.get(pid,{}).get('paid')]
        actual_billed=billed.get(last,{}).get('billedTotal');actual_retail=retail.get(last,{}).get('retailBilled')
        historical=hist.get(month,{})
        other=historical.get('amounts',{}).get('other',0)
        direction_services={kind:total(val for pid,val in fd.items() if snap['providers'][pid]['direction']==kind) for kind in ('dent','structure','lab','unmapped')}
        accounted=total(direction_services.values())+D(str(other))+D(str(actual_retail)) if actual_retail is not None else None
        through=sm.get('paidThrough') or (b-timedelta(days=1)).isoformat()
        p=periods.get((a.isoformat(),through),{})
        doccredit={}
        for kind,g in [('dent','dentists'),('structure','clinicDocs')]:
            docsum=total(f['paid'] for pid,f in cf.items() if cached['providers'][pid]['direction']==kind and f.get('paid') is not None)
            unassigned=(p.get('unassignedPaid') or {}).get(g)
            actual=(p.get('directionPaid') or {}).get(g)
            reconciled=docsum+D(str(unassigned)) if unassigned is not None else None
            original=(p.get('originalPatientPaid') or {}).get(g)
            corporate=(p.get('originalCorporateDirectionPaid') or {}).get(g)
            orig=total(original.values())+D(str(corporate)) if isinstance(original,dict) and corporate is not None else None
            doccredit[kind]={'assigned':docsum,'unassigned':unassigned,'direction_total':actual,'sum_check':compare('DOCTOR_ANALYTICS','paid_'+kind,actual,reconciled,through),'dedup_check':compare('MANAGEMENT','paid_'+kind,orig,actual,through)}
        dr=rows.get(last,{})
        dpaid=rows.get(through,{})
        paid_checks={}
        for key,g in [('dentistry','dentists'),('structure','clinicDocs')]:
            paid_checks[key]=compare('DOWNSTREAM','paid_'+key,(p.get('directionPaid') or {}).get(g),(dpaid.get('paidDirection') or {}).get(key),dpaid.get('paidThrough'))
            if dpaid.get('paidThrough')!=through:
                paid_checks[key]['period_mismatch']=True
                counts['DOWNSTREAM','paid_date_'+key,'PERIOD_MISMATCH']+=1
        zrow=zrows.get(month,{});zp=zpub.get(month,{})
        zdate=(date.fromisoformat(zrow['period_to_exclusive'])-timedelta(days=1)).isoformat() if zrow.get('period_to_exclusive') else None
        zcheck={k:compare('ZTL',k,zrow.get(j),zp.get(k),zp.get('to')) for k,j in [('patientPaid','patient_paid'),('corporatePaid','corporate_paid'),('paid','combined_paid')]}
        zcheck['same_period']=bool(zdate and zp.get('to')==zdate and zp.get('from')==zrow.get('period_from'))
        date_candidates=[day for day in dash if day[:7]==month and day<=today.isoformat()]
        dashboard_day=max(date_candidates,default=None)
        dashboard=consumer('DASHBOARD',dict(dash[dashboard_day],date=dashboard_day) if dashboard_day else {},month,last,through)
        def ad_month():
            # Read the actual advertising report, not a reconstruction of its source.
            value=ad._revenue_summary(c,a,date.fromisoformat(last))
            e=cash.get(last,{}).get('cashTotal')
            return {'cash':compare('ADVERTISING','cashTotal',e,value.get('cash_total'),last),'provider_direction':value.get('direction_paid'),'date':last,'basis':'Provider allocations may use a different financial basis from Q08; not treated as identical.'}
        advert=optional('ADVERTISING',ad_month,{})
        emit('MONTH_CROSS_REPORT',{'month':month,'accrual_through':last,'paid_through':through,'management':{'billed':actual_billed,'retail':actual_retail,'other':other,'direction_accruals':direction_services,'total_check':compare('MANAGEMENT','accrual_partition',actual_billed,accounted,last),'partial':historical.get('retailPartial') or historical.get('otherPartial') or billed.get(last,{}).get('billedPartial',False)},'analytics':{'same_source_month':sm==fm,'provider_accrual_mismatches':len(diff),'provider_payment_mismatches':len(mismatched_paid),'services_through':sm.get('servicesThrough'),'credits':doccredit},'downstream_billed':compare('DOWNSTREAM','billed',actual_billed,dr.get('billedTotal'),last),'downstream_paid':paid_checks,'finrez':consumer('FINREZ',fin.get(month,{}),month,last,through),'forecast':consumer('FORECAST',forecast.get(month,{}),month,last,through),'dashboard':dashboard,'advertising':advert,'ztl':zcheck})
    # Attention is a current-period report, not twelve historical monthly reports.
    def attention():
        import attention as at
        info=at.build_summary(c)
        # Only report aggregate metrics, with the displayed rounding.
        day=info.get('snapshot_date');ref=rows.get(day,{})
        def rounded(v):return round(float(v)) if v is not None else None
        check={'cashTotal':compare('ATTENTION','cashTotal',rounded(ref.get('cashTotal')),(info.get('plan') or {}).get('fact'),day),
               'primary':compare('ATTENTION','primary',rounded(ref.get('primary')),(info.get('primary') or {}).get('total'),day)}
        direction={}
        for item in info.get('revenue',[]):
            key=item.get('key')
            if key in ('dentistry','structure','lab'):
                direction[key]={'actual':item.get('amount'),'same_date_credited':(ref.get('paidDirection') or {}).get(key),'paid_through':ref.get('paidThrough')}
        return {'snapshot_date':day,'cash_stale':info.get('cash_stale'),'metrics':check,'direction_display':direction}
    emit('ATTENTION',optional('ATTENTION',attention,{}))
    assert c.execute('PRAGMA query_only').fetchone()[0]==1
emit('CROSS_REPORT_COUNTS',[{'report':k[0],'metric':k[1],'status':k[2],'count':v} for k,v in sorted(counts.items())])
print('AZ_MONTHLY_CROSS_REPORT_AUDIT=COMPLETE; READ_ONLY_DATABASE; NO_DEPLOY; NO_PATIENT_IDENTITIES',flush=True)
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
