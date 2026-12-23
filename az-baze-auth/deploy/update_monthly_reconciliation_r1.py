#!/usr/bin/env python3
"""Reconcile twelve months, using one source per amount. Read-only preflight and atomic rollback."""
import ast,copy,fcntl,grp,hashlib,http.client,json,os,pwd,stat,subprocess as sp,tempfile,time
from pathlib import Path
R=Path('/opt/az-baze-auth'); SITE=Path('/var/www/az-baze.ru/reports'); U='az-baze-auth.service'; V=R/'venv/bin/python'
EXPECTED={R/'ident_az_reports.py':'cbf00efb46b347fc581ae60d6e5665bf94fd3ef7b741c9745bcee906243e01a3',SITE/'management-ident-daily.js':'9f05ce4bf8157ceaecc8b2fe8416407d5b5394381269f234ea92a176736c44fe',SITE/'period-view.js':'132a599ba3a4dd7e668d23f14067a91415f34ee76a6a526d6c539ccf6612d18e',SITE/'index.html':'819d6890f207932921e01fcb6e2f40b48f0916602bde4478a8c662a07edb3aea'}
EXPECTED[R/'report_storage.py']='5d499acbf6315e2f29e848f4eaf402b28b1c1e85cc68c48af6a23f856c984dc7'
PROTECTED={R/'report_view_cache.py':'8ad9c2f48035ca8cf6f051720e39d94a2eb803164176bb82b5abdd0f72c4f778'}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def once(s,a,b):
    need(s.count(a)==1,'ANCHOR_CHANGED '+a[:120]);return s.replace(a,b,1)
def function(s,n):
    nodes=[x for x in ast.parse(s).body if isinstance(x,ast.FunctionDef) and x.name==n];need(len(nodes)==1,'FUNCTION '+n);return nodes[0]
def patch_daily(s):
    a='  const cashFields='
    s=once(s,a,'  let retailDays=new Map();\n'+a)
    a='    if(Array.isArray(integration?.billed_core_days)){' 
    s=once(s,a,'''    retailDays=new Map();
    if(Array.isArray(integration?.retail_core_days)){
      const seen=new Set(),dupes=new Set();
      for(const row of integration.retail_core_days){
        if(!validDate(row?.date))continue;
        if(seen.has(row.date)){dupes.add(row.date);continue;}
        seen.add(row.date);
        const cents=retailCents(row.retailBilled);
        if(cents!==null)retailDays.set(row.date,Object.freeze({date:row.date,retailBilled:cents/100}));
      }
      for(const date of dupes)retailDays.delete(date);
    }
'''+a)
    a='  const api={configure,day,'
    s=once(s,a,'''  function retailCents(v){
    if(typeof v!=='number'||!Number.isFinite(v))return null;
    const cents=Math.round(v*100);
    return Number.isSafeInteger(cents)&&Math.abs(v*100-cents)<0.0001?cents:null;
  }
  function retail(date){return retailDays.get(date)||null}
  function retailToday(){
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Novosibirsk',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    const get=k=>parts.find(p=>p.type===k)?.value||'';return get('year')+'-'+get('month')+'-'+get('day');
  }
  function periodRetail(from,to,today=retailToday()){
    if(!validDate(from)||!validDate(to)||!validDate(today)||from.slice(8)!=='01'||from>to)return null;
    const limit=to<today?to:today;if(from>limit)return null;
    let cursor=new Date(from+'T12:00:00Z'),total=0;const dates=[];
    while(cursor.toISOString().slice(0,10)<=limit){
      const month=cursor.toISOString().slice(0,7);cursor.setUTCMonth(cursor.getUTCMonth()+1);
      const stop=new Date(cursor.getTime()-86400000).toISOString().slice(0,10),cut=stop<limit?stop:limit;
      let row=retail(cut);
      if(!row&&cut===today){const newest=[...retailDays.keys()].filter(d=>d.slice(0,7)===month&&d<=cut).sort().pop();row=newest?retail(newest):null;}
      if(!row)return null;
      const cents=retailCents(row.retailBilled);if(cents===null||!Number.isSafeInteger(total+cents))return null;
      total+=cents;dates.push(row.date);
    }
    return dates.length?{value:total/100,dates}:null;
  }
  const api={retail,periodRetail,configure,day,''')
    return s

def patch_period(s):
    a='  function addLaboratoryRows(tbody,bounds,cols){'
    helper='''  function addRetailRow(tbody,columns,period){
    const model=window.azManagementIdentDaily;
    const selected=columns.map(x=>period?model?.periodRetail?.(x.bounds.from,x.bounds.to):model?.retail?.(x.billed?.date??x.target));
    const row=addMetric(tbody,'Сопутствующие товары','row-general',columns.map((x,i)=>({...x,retailSelected:selected[i]})),(_a,_rows,x)=>period?x.retailSelected?.value??null:x.retailSelected?.retailBilled??null,fmtMoney,false,'retailBilled',true);
    row.dataset.managementRetail='billed';
    const caption=document.createElement('span');caption.className='az-lab-comparison-label';caption.textContent='Начислено';row.cells[0].appendChild(caption);
    selected.forEach((v,i)=>{row.cells[i+1].title=v==null?'Нет подтверждённых начислений по выбранному периоду':'Начисления за сопутствующие товары, на '+(period?v.dates.join(', '):v.date);});
    return row;
  }
'''
    s=once(s,a,helper+a)
    p='    if(window.azManagementLab?.available())addLaboratoryRows(tbody,pds.map(pd=>({...pd.bounds,calendar:true})),cols);else{'
    q="    if(window.azManagementLab?.available())addLaboratoryRows(tbody,months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target,calendar:m.monthly===true})),cols);else{"
    s=once(s,p,'    addRetailRow(tbody,pds,true);\n'+p);s=once(s,q,'    addRetailRow(tbody,months,false);\n'+q);return s

def patch_index(s):
    s=once(s,'management-ident-daily.js?v=20261219-cash-known-r5','management-ident-daily.js?v=20261223-retail-r2')
    s=once(s,'period-view.js?v=20261221-company-transfer-r4','period-view.js?v=20261223-retail-r2')
    a='    <div class="section lab"><h2>Лаборатория</h2><div id="labGrid" class="grid"></div></div>'
    s=once(s,a,'''    <div class="section general" style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:8px 12px"><strong>Сопутствующие товары <small style="font-weight:400">· начислено</small></strong><strong id="managementRetailBilled" style="white-space:nowrap">—</strong></div>
'''+a)
    a="if(typeof LAB_PAID_PERIODS!=='undefined'){\n  const from=r.date.slice"
    s=once(s,a,'''{
  const retail=document.getElementById('managementRetailBilled'),value=window.azManagementIdentDaily?.retail?.(r.date)?.retailBilled;
  if(retail){retail.textContent=value==null?'—':money(value);retail.title=value==null?'Нет подтверждённых начислений':'Начисления за сопутствующие товары, включены в выставленные счета';}
}
'''+a)
    return s


BACKEND='def _reconciled_history_inputs(conn,mappings,ignored,status,doctor_days,paid_periods):\n    """Read view only. One complete month of services OR daily source, never both.\n    Historical service amounts use the same independently reconciled inventory\n    as physician analytics; retail and ignored services never enter doctor sums.\n    """\n    import os\n    from collections import defaultdict\n    from datetime import date,datetime,timedelta,timezone\n    from decimal import Decimal as D\n    import doctor_economics as d,ident_az_reports as r,ident_az_v2 as v,provider_resolution as pr\n    import doctor_service_totals as dst\n    store=v.configured_store()\n    if store is None:return doctor_days\n    policy=pr.effective_policy(conn,r.policy_value(v.private_config(os.environ.get("AZ_IDENT_V2_SERVICE_POLICY") or v.DEFAULT_POLICY)))\n    start=date(2026,1,1);today=datetime.now(store.reg.zone).date()\n    if today<start:return doctor_days\n    history=d.read_json(d.STATE/\'confirmed-history-2026.json\',None)\n    if history is not None and (history.get(\'version\')!=1 or history.get(\'scope\')!=\'branch:2\'):\n        raise ValueError(\'HISTORY_CONTRACT\')\n    hist=(history or {}).get(\'months\',{})\n    known=r.approved_names(mappings,ignored)\n    aliases=defaultdict(set)\n    for name,targets in known.items():aliases[dst._name(name)].update(targets)\n    def m(x):\n        if x is None or isinstance(x,bool):raise ValueError(\'RECONCILED_AMOUNT\')\n        n=D(str(x))\n        if not n.is_finite() or n!=n.quantize(D(\'0.01\')):raise ValueError(\'RECONCILED_CENTS\')\n        return n\n    def empty():return {\'dent\':{},\'structure\':{},\'lab\':{},\'unmapped\':{},\'ignore\':{},\'retail\':{}}\n    def add(a,kind,n,val):\n        a[kind][n]=a[kind].get(n,D(0))+val\n    def merge(a,b):\n        for kind,names in b.items():\n            for n,val in names.items():add(a,kind,n,val)\n    def total(a,kind):return sum(a[kind].values(),D(0))\n    def sums(a):return sum((total(a,k) for k in a),D(0))\n    def med(a):\n        return {\'dentists\':{k:float(v) for k,v in a[\'dent\'].items()},\n                \'clinicDocs\':{k:float(v) for k,v in a[\'structure\'].items()}}\n    def numbers(a):\n        return {\'dent\':float(total(a,\'dent\')),\'structure\':float(total(a,\'structure\')),\n                \'lab\':float(total(a,\'lab\')),\'unmapped\':float(total(a,\'unmapped\')),\n                \'other\':float(total(a,\'ignore\')),\'retail\':float(total(a,\'retail\'))}\n    def target(p):\n        return (p[\'direction\'],p[\'name\']) if p else (\'unmapped\',\'Исполнитель IDENT не сопоставлен\')\n    archive={}\n    columns={z[1] for z in conn.execute(\'PRAGMA table_info(daily_uploads)\')}\n    if {\'data_date\',\'normalized_json\',\'services_sha256\'}<=columns:\n        for day,raw,sha in conn.execute("SELECT data_date,normalized_json,services_sha256 FROM daily_uploads WHERE data_date>=? AND data_date<? ORDER BY data_date",(start.isoformat(),today.isoformat())):\n            if not sha:continue\n            if day in archive:raise ValueError(\'DUPLICATE_ARCHIVE_DAY\')\n            try:\n                payload=json.loads(raw)\n                if payload[\'data_date\']!=day or not all(isinstance(payload.get(k),list) for k in (\'items\',\'retail_items\')):continue\n                a=empty()\n                for field in (\'items\',\'retail_items\'):\n                    for z in payload[field]:\n                        if z[\'date\']!=day:raise ValueError(\'ARCHIVE_DATE\')\n                        ts=aliases.get(dst._name(z.get(\'staff\')),set())\n                        kind,name=next(iter(ts)) if len(ts)==1 else (\'unmapped\',str(z.get(\'staff\') or \'Без исполнителя\'))\n                        add(a,\'retail\' if field==\'retail_items\' else kind,name,m(z[\'amount\']))\n                archive[day]=a\n            except (TypeError,KeyError,ValueError,ArithmeticError):continue\n    daily={};all_ids=set();history_rows=[];retail_rows={};billed_rows={x[\'date\']:dict(x) for x in status.get(\'billed_core_days\',[])}\n    service_rows={x[\'date\']:x for x in doctor_days}\n    with store.connect() as c:\n        c.execute(\'BEGIN\')\n        catalog=d.provider_catalog(c,store,policy,mappings,ignored)\n        for pid,p in (history or {}).get(\'providers\',{}).items():\n            if pid not in catalog:\n                approved=known.get(policy[\'provider_links\'].get(pid),set())\n                direction,name=next(iter(approved)) if len(approved)==1 else (\'unmapped\',p[\'name\'])\n                catalog[pid]={\'direction\':direction,\'name\':name}\n        sid=r.registered_stream(store,\'service_lines_v1\')\n        if not sid:raise ValueError(\'SERVICE_STREAM\')\n        exact=d.exact_days(c,sid,start,today)\n        # Match the existing billed projection for same-day observations.\n        for day,snap,observed in c.execute("SELECT h.day,h.full_snapshot_id,s.observed_at FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id WHERE h.stream_id=? AND h.invalidated=0 AND h.day=? AND s.coverage=\'full_window\' AND s.applied_at IS NOT NULL",(sid,today.isoformat())):\n            if day in billed_rows:exact[day]=snap\n        for day,snap in sorted(exact.items()):\n            a=empty()\n            for row in d.rows_for(c,sid,snap,day):\n                z=row[\'data\'];rid=row[\'external_id\']\n                if row.get(\'operation\')!=\'upsert\' or z[\'status\']!=\'posted\' or z[\'report_date\']!=day or rid in all_ids:raise ValueError(\'DUPLICATE_OR_INVALID_SERVICE_LINE\')\n                all_ids.add(rid)\n                kind,name=target(catalog.get(z.get(\'provider_id\')))\n                add(a,\'retail\' if z[\'line_kind\']==\'retail\' else kind,name,m(z[\'billed_amount\']))\n            daily[day]=a\n            # Only replace an archived day with actual exact daily facts.\n            service_rows[day]={\'date\':day,\'complete\':not bool(a[\'unmapped\']),**med(a)}\n        # Exactly one source per day, with archive explicitly distinguished.\n        selected={**archive,**daily};month=start\n        while month<=today:\n            end=(month.replace(day=28)+timedelta(days=4)).replace(day=1)\n            limit=min(end,today+timedelta(days=1))\n            days=[(month+timedelta(days=i)).isoformat() for i in range((limit-month).days)]\n            if not days:break\n            key=month.strftime(\'%Y-%m\');last=days[-1];closed=end<=today\n            aggregate=empty();missing=[];contiguous=True\n            for day in days:\n                if day not in selected:missing.append(day);contiguous=False\n                else:merge(aggregate,selected[day])\n                if contiguous:\n                    retail_rows[day]={\'date\':day,\'retailBilled\':float(total(aggregate,\'retail\')),\'partial\':False}\n                    if day not in billed_rows:\n                        billed_rows[day]={\'date\':day,\'billedTotal\':float(sums(aggregate)),\'observed_at\':None,\'billedPartial\':False,\'reconciledSource\':\'archive_and_exact_days\'}\n                    elif day in daily and all(x in daily for x in days if x<=day):\n                        if m(billed_rows[day][\'billedTotal\'])!=sums(aggregate):raise ValueError(\'BILLED_EXACT_MISMATCH\')\n            # Full closed windows supersede all history. Otherwise the verified\n            # whole-month service inventory wins, not a splice with the archive.\n            raw=hist.get(key)\n            chosen=None;source=None;retail_partial=False;other_partial=False\n            if closed and all(day in daily for day in days):\n                chosen=aggregate;source=\'IDENT exact days\'\n            elif closed and raw:\n                proof=raw[\'proof\']\n                if proof[\'renderedExact\'] is not True or proof[\'paymentControlExact\'] is not True:raise ValueError(\'HISTORY_PROOF\')\n                h=empty();seen=set()\n                for pid,group,service,kind,qty,value in raw[\'services\']:\n                    rowkey=(pid,group,service,kind)\n                    if rowkey in seen:raise ValueError(\'DUPLICATE_HISTORY_GROUP\')\n                    seen.add(rowkey)\n                    if pid not in catalog:raise ValueError(\'HISTORY_PROVIDER\')\n                    scope,name=target(catalog[pid])\n                    add(h,\'retail\' if kind==\'retail\' else scope,name,m(value))\n                # Each category takes exactly one source. A history without\n                # retail/ignored lines cannot certify those categories as zero.\n                for k in (\'retail\',\'ignore\'):\n                    observed=total(aggregate,k);verified=total(h,k)\n                    if not h[k]:\n                        h[k]=dict(aggregate[k])\n                        if k==\'retail\':retail_partial=bool(missing)\n                        else:other_partial=bool(missing)\n                    elif verified<observed and missing:\n                        raise ValueError(\'HISTORY_CATEGORY_CONTRADICTS_KNOWN_LINES \'+key+\' \'+k)\n                chosen=h;source=\'IDENT verified monthly history\'\n            if chosen is not None:\n                # A monthly amount is only a month-end amount, never a fake\n                # daily record or a replacement for an earlier calendar day.\n                out={\'from\':days[0],\'to\':last,\'source\':source,\'amounts\':numbers(chosen),\n                     **med(chosen),\'billedTotal\':float(sums(chosen)),\n                     \'retailBilled\':float(total(chosen,\'retail\')),\n                     \'retailPartial\':retail_partial,\'otherPartial\':other_partial,\n                     \'missingDailyEvidence\':missing,\n                     \'retailVsSelectedDaily\':float(total(chosen,\'retail\')-total(aggregate,\'retail\')),\n                     \'servicesVsSelectedDaily\':float(sum(total(chosen,k)-total(aggregate,k) for k in (\'dent\',\'structure\',\'lab\',\'unmapped\'))),\n                     \'retailSource\':(\'IDENT history or full days\' if not retail_partial else \'known archive / exact days\')}\n                history_rows.append(out)\n                billed_rows[last]={\'date\':last,\'billedTotal\':out[\'billedTotal\'],\'observed_at\':None,\'billedPartial\':retail_partial or other_partial,\'reconciledSource\':source}\n                retail_rows[last]={\'date\':last,\'retailBilled\':out[\'retailBilled\'],\'partial\':retail_partial}\n            # For current month the normal billed date is retained; retail\n            # may be shown only for the same selected day (no latest fallback).\n            month=end\n        # The existing physician analytics validator retains exact known\n        # patient/provider amounts even while another ID is unclassified.\n        # Use that validator for CLOSED months in the management report too.\n        q=store if r.registered_stream(store,\'paid_services_period_v1\') else v.configured_paid_period_store(store)\n        if q:\n            from contextlib import nullcontext\n            with (q.connect() if q is not store else nullcontext(c)) as qc:\n                if qc is not c:qc.execute(\'BEGIN\')\n                for row in history_rows:\n                    month=row[\'from\'][:7];recon={}\n                    money=d.exact_r5_paid(qc,q,month,policy,mappings,ignored,reconciliation=recon)\n                    if not recon:continue\n                    by={\'dentists\':{},\'clinicDocs\':{}};unclassified=D(0)\n                    for pid,z in money.items():\n                        amount=m(z[\'paid\']);kind,name=target(catalog.get(pid))\n                        if kind in (\'dent\',\'structure\'):\n                            field=\'dentists\' if kind==\'dent\' else \'clinicDocs\'\n                            if name in by[field]:raise ValueError(\'DUPLICATE_PAID_PROVIDER_DISPLAY\')\n                            by[field][name]=float(amount)\n                        elif kind==\'unmapped\':unclassified+=amount\n                    # Original paid inventory stays immutable; corporate overlay\n                    # below uses existing Q07 allocation exactly once.\n                    match=(row[\'from\'],row[\'to\'])\n                    paid_periods[:]=[p for p in paid_periods if (p[\'from\'],p[\'to\'])!=match]\n                    paid_periods.append({\'from\':match[0],\'to\':match[1],**by,\'_patient_only_r5\':True})\n                    row[\'knownUnclassifiedPatientPaid\']=float(unclassified)\n    status[\'reconciled_service_months\']=history_rows\n    status[\'retail_core_days\']=[retail_rows[k] for k in sorted(retail_rows)]\n    status[\'billed_core_days\']=[billed_rows[k] for k in sorted(billed_rows)]\n    return [service_rows[k] for k in sorted(service_rows)]\n'
def patch_policy(s):
    n=function(s,'effective_policy');lines=s.splitlines(True);t=''.join(lines[n.lineno-1:n.end_lineno])
    t=once(t,"    return {**policy,'provider_links':links}",'''    # Confirmed historical identities. Existing explicit decisions always win.
    # No persistent registry change; use only the already registered unique alias.
    import report_storage,ident_az_reports
    maps,ignored=report_storage._management_doctor_provider_mappings(c)
    known=ident_az_reports.approved_names(maps,ignored)
    for pid,alias,scope in (("16704","Морозова А. П.","dent"),("16708","Савин Т. Н.","structure"),("17185","Леонова О. В.","structure")):
        if pid not in links and alias not in claimed and known.get(alias)=={(scope,alias)}:
            links[pid]=alias;claimed[alias]=pid
    return {**policy,'provider_links':links}''')
    return ''.join(lines[:n.lineno-1])+t+''.join(lines[n.end_lineno:])

def patch_service(s):
    return once(s,'for item in payload["items"] + payload.get("retail_items", []):','for item in payload["items"]:')

def patch_storage(s):
    n=function(s,'_build_management_view');lines=s.splitlines(True);t=''.join(lines[n.lineno-1:n.end_lineno])
    a='    result = {"data":data,'
    t=once(t,a,'''    # Independent read-only reconciliation. Failure cannot block cash or other reports.
    if isinstance(ident_status,dict):
        try:
            candidate_status=dict(ident_status)
            candidate_periods=list(automatic_paid_money_periods)
            candidate_days=_reconciled_history_inputs(conn,mappings,ignored,candidate_status,doctor_days,candidate_periods)
            ident_status=candidate_status;doctor_days=candidate_days;automatic_paid_money_periods=candidate_periods
        except Exception:
            ident_status["history_reconciliation_status"]="unavailable"
'''+a)
    s=''.join(lines[:n.lineno-1])+t+''.join(lines[n.end_lineno:])
    # Report viewers receive aggregate data only.
    s=once(s,'"cash_core_days", "billed_core_days", "completed_visit_days"','"cash_core_days", "billed_core_days", "completed_visit_days", "retail_core_days", "reconciled_service_months"')
    # Preserve the same-date downstream selection; carry partial status explicitly.
    s=once(s,'            rows[entry["date"]]["billedTotal"]=entry["billedTotal"]','''            rows[entry["date"]]["billedTotal"]=entry["billedTotal"]
            if entry.get("billedPartial"):rows[entry["date"]]["_billedPartial"]=True''')
    return s.rstrip()+"\n\n"+BACKEND+"\n"

def patch_daily_new(s):
    s=patch_daily(s)
    s=once(s,'  let retailDays=new Map();','  let retailDays=new Map(),historyMonths=new Map();')
    s=once(s,'    retailDays=new Map();','''    retailDays=new Map();historyMonths=new Map();
    for(const row of integration?.reconciled_service_months||[]){
      if(validDate(row?.from)&&validDate(row?.to)&&row.from.slice(8)==='01'&&row.from.slice(0,7)===row.to.slice(0,7))
        historyMonths.set(row.from.slice(0,7),row);
    }''')
    s=once(s,'{date:row.date,retailBilled:cents/100}','{date:row.date,retailBilled:cents/100,partial:row.partial===true}')
    s=once(s,'{date:row.date,billedTotal:cents/100}','{date:row.date,billedTotal:cents/100,partial:row.billedPartial===true}')
    s=once(s,'let cursor=new Date(from+\'T12:00:00Z\'),total=0;const dates=[];','let cursor=new Date(from+\'T12:00:00Z\'),total=0,partial=false;const dates=[];')
    s=once(s,'total+=cents;dates.push(row.date);','total+=cents;dates.push(row.date);partial=partial||row.partial;')
    s=once(s,'{value:total/100,dates}:null','{value:total/100,dates,partial}:null')
    s=once(s,'const api={retail,periodRetail,','const api={serviceMonths:()=>[...historyMonths.values()],retail,periodRetail,')
    # Carry partial flags for period totals through the existing helper.
    n=s.index('  function periodBilled(');end=s.index('  function ',n+3);t=s[n:end]
    t=once(t,'let total=0,used=false;','let total=0,used=false,partial=false;')
    t=once(t,'if(auto)used=true;','if(auto){used=true;partial=partial||automatic.partial;}')
    t=once(t,'{value:total===null?null:total/100,dates}','{value:total===null?null:total/100,dates,partial}')
    return s[:n]+t+s[end:]

def patch_period_new(s):
    s=patch_period(s)
    s=once(s,"selected.forEach((v,i)=>{row.cells[i+1].title=v==null?'Нет подтверждённых начислений по выбранному периоду':'Начисления за сопутствующие товары, на '+(period?v.dates.join(', '):v.date);});","""selected.forEach((v,i)=>{const cell=row.cells[i+1];cell.title=v==null?'Нет подтверждённых начислений по выбранному периоду':'Начисления за сопутствующие товары, на '+(period?v.dates.join(', '):v.date);
      if(v?.partial){const note=document.createElement('span');note.className='az-lab-comparison-label';note.textContent='неполные данные';cell.appendChild(note);}
    });""")
    # Monthly comparison selects a verified full closed-month paid interval,
    # even if the latest other/manual metric ended before month-end.
    s=once(s,"    const exact=completeDoctorPaidParts(key+'-01',target,doctorPaidIntervals(key+'-01',target));","""    const fullEnd=paidMonthEnd(key+'-01'),fullPart=doctorPaidIntervals(key+'-01',fullEnd).find(p=>p.from===key+'-01'&&p.to===fullEnd&&p._patient_only_r5);
    const exact=fullPart?[fullPart]:completeDoctorPaidParts(key+'-01',target,doctorPaidIntervals(key+'-01',target));""")
    # Do not divide a full-month amount by a different-period patient list.
    for group,direction in (('dentists','dent'),('clinicDocs','structure')):
        a=f"comparisonPayer(m,'{direction}')&&m.paidParts.length?"
        # R4 used patient-only amount in the quotient. Protect the date pairing.
        s=once(s,a,f"comparisonPayer(m,'{direction}')&&m.paidParts.length&&(m.paidParts.at(-1)?.to??m.target)===m.target?")
    # Show actual paid/service interval for closed-month calculator, not a fake day.
    a="columns:months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.target}))"
    s=once(s,a,"columns:months.map(m=>({from:m.target.slice(0,7)+'-01',to:m.monthly?(m.paidParts.at(-1)?.to??m.target):m.target}))")
    # Visible inline warning when an historical total is known only partially.
    a="if(pd.billedPeriod&&key==='billedTotal')tr.cells[i+1].title="
    s=once(s,a,"if(pd.billedPeriod?.partial&&key==='billedTotal'){const n=document.createElement('span');n.className='az-lab-comparison-label';n.textContent='неполные данные';tr.cells[i+1].appendChild(n);}\n      "+a)
    # Date comparison function uses the same source; mark its partial field.
    a="    const row=addRetailRow" # not needed; use addRetailRow partial above.
    return s

def patch_balance(s):
    a='      const months=new Set(services.map(day=>day.date.slice(0,7)));'
    s=once(s,a,'''      // Whole-month reconciled service evidence replaces, never adds to,
      // daily archive/IDENT entries. Partial-month views remain daily.
      for(const row of (options.monthlyServices||[])){
        if(row.from>=from&&row.to<=to&&row.from.slice(8)==='01'){
          services=services.filter(day=>day.date<row.from||day.date>row.to);
          services.push({date:row.to,complete:true,dentists:row.dentists,clinicDocs:row.clinicDocs});
        }
      }
'''+a)
    # Only the actual live render needs the new monthly input.
    a='    const calculate=calculator(snapshots,periods,days,{loadedPeriods:true});'
    s=once(s,a,'    const calculate=calculator(snapshots,periods,days,{loadedPeriods:true,monthlyServices:window.azManagementIdentDaily?.serviceMonths?.()||[]});')
    return s

def patch_index_new(s):
    s=patch_index(s)
    # Cache bust all modified scripts, including doctor balance (exact source
    # query string may differ on the VPS; the filename must occur exactly once).
    import re
    s,n=re.subn(r'(doctor-balance\.js\?v=)[^"\s]+',r'\g<1>20261223-reconcile-r1',s)
    need(n==1,'DOCTOR_BALANCE_SCRIPT')
    return s.replace('20261223-retail-r2','20261223-reconcile-r1')

WORKER="import ast,contextlib,copy,json,sqlite3,sys,os\nfrom pathlib import Path\nfrom decimal import Decimal as D\nfrom datetime import date,datetime,timedelta\nfrom collections import defaultdict\nroot=Path(sys.argv[1]);mode=sys.argv[2]\nreal=sqlite3.connect\ndef ro(database,*args,**kw):\n    if database==':memory:':return real(database,*args,**kw)\n    if not isinstance(database,str) or not database.startswith('file:') or not kw.get('uri') or '?mode=ro' not in database:raise RuntimeError('SQL_READ_ONLY_REQUIRED')\n    c=real(database,*args,**kw);c.execute('PRAGMA query_only=ON');return c\nsqlite3.connect=ro\nimport report_storage as s,ident_az_reports as r,ident_az_v2 as v,doctor_economics as d,provider_resolution as pr,doctor_service_totals as ds\nparts=[(s,'report_storage.py',{'_build_management_view','_derive_downstream_report_rows','_management_ident_projection'},{'_reconciled_history_inputs'}),(pr,'provider_resolution.py',{'effective_policy'},set()),(ds,'doctor_service_totals.py',{'service_days'},set())]\ndef load(tag):\n    for module,file,base,extra in parts:\n        names=base|(extra if tag=='new' else set())\n        nodes=[n for n in ast.parse((root/tag/file).read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names]\n        assert {n.name for n in nodes}==names,('FUNCTION_SET',file)\n        exec(compile(ast.Module(body=nodes,type_ignores=[]),file,'exec'),module.__dict__)\ndef emit(key,val):print(key+'='+json.dumps(val,ensure_ascii=False,default=str,separators=(',',':')),flush=True)\ndef dec(x):return D(str(x))\ndef sumd(items):return sum(items,D(0))\ndef amountmap(snap,month):\n    return {pid:sumd(dec(z['amount']) for z in lines) for pid,lines in snap['months'][month]['services'].items()}\ndef byname(snap,month,kind):\n    return {p['name']:amountmap(snap,month)[pid] for pid,p in snap['providers'].items() if p['direction']==kind and pid in amountmap(snap,month)}\ndef trim(m):return {k:dec(v) for k,v in m.items() if v}\ndef canon(m,maps):return trim(s._management_paid_doctor_keys({'dentists':m},maps))\ncashkeys=('cashTotal','cashOOO','cashIP','factMedicine','factLab','cashUnallocated','dentCashOOO','dentCashIP','clinicCashOOO','clinicCashIP','labCashOOO','labCashIP','primary','repeat','dentPrimary','dentRepeat','clinicPrimary','clinicRepeat','plan')\ndef protected(view):\n    return {k:view.get(k) for k in ('plans','lab_paid','lab_days','paid_cash','staff_layout','daily_facts')}, {k:{field:z.get(field) for field in cashkeys} for k,z in view['downstream_rows'].items()}, {k:(view.get('ident_status') or {}).get(k) for k in ('cash_core_days','cash_mtd_guard','completed_visit_days')}\nwith contextlib.closing(ro(Path(s.DB_PATH).resolve().as_uri()+'?mode=ro',uri=True)) as c:\n    c.row_factory=sqlite3.Row;c.execute('BEGIN')\n    if mode=='post':\n        actual=s._build_management_view(c)\n        actual_snapshot=d.build_snapshot(c,None)\n    load('old');before=s._build_management_view(c);old=d.build_snapshot(c,None)\n    load('new');after=s._build_management_view(c);fresh=d.build_snapshot(c,None)\n    assert protected(before)==protected(after),'CASH_VISITS_ZTL_OR_PLANS_CHANGED'\n    status=after['ident_status'];assert status.get('reconciled_service_months'),'RECONCILIATION_UNAVAILABLE'\n    assert status.get('history_reconciliation_status')!='unavailable'\n    assert s._management_ident_projection(status,False)['reconciled_service_months']==status['reconciled_service_months'],'VIEW_ACCESS'\n    maps,ignored=s._management_doctor_provider_mappings(c)\n    for pid,scope,name in [('16704','dent','Морозова А. П.'),('16708','structure','Савин Т. Н.'),('17185','structure','Леонова О. В.')]:\n        p=fresh['providers'][pid];assert (p['direction'],p['name'])==(scope,name),('IDENTITY_NOT_RESOLVED',pid)\n    assert fresh['providers']['13871']['direction']=='dent'\n    assert len({p['id'] for p in fresh['providers'].values()})==len(fresh['providers'])\n    months={x['from'][:7]:x for x in status['reconciled_service_months']};assert len(months)==len(status['reconciled_service_months'])\n    billed={x['date']:x for x in status['billed_core_days']};retail={x['date']:x for x in status['retail_core_days']}\n    assert len(billed)==len(status['billed_core_days']) and len(retail)==len(status['retail_core_days'])\n    periods={(x['from'],x['to']):x for x in after['doctor_paid_periods']}\n    assert len(periods)==len(after['doctor_paid_periods']),'DUPLICATE_PAID_INTERVAL'\n    for x in (before['ident_status'] or {}).get('billed_core_days',[]):\n        assert dec(x['billedTotal'])==dec(billed[x['date']]['billedTotal']),'EXISTING_AUTO_BILLED_CHANGED'\n    payroll=d.payroll_sources();manual=d.load_manual()\n    f=d.report_data(source=payroll,manual=manual,snapshot=fresh)\n    previous=d.report_data(source=payroll,manual=manual,snapshot=old)\n    store=v.configured_store();sid=r.registered_stream(store,'service_lines_v1')\n    start=date(2026,1,1);today=datetime.now(store.reg.zone).date();closed_count=0;partial_count=0\n    assert set(fresh['months'])==set(old['months'])\n    with store.connect() as sc:\n        sc.execute('BEGIN');seen=set()\n        for month in sorted(fresh['months']):\n            if month[:4]!='2026':continue\n            a,b=d.bounds(month);end=min(b,today);last=(end-timedelta(days=1)).isoformat()\n            sm=fresh['months'][month];oldm=old['months'][month]\n            assert amountmap(fresh,month)==amountmap(old,month),('ACCRUAL_MONEY_BY_ID_CHANGED',month)\n            assert sm['visits']==oldm['visits'],('VISITS_CHANGED',month)\n            for pid,z in oldm['paid'].items():\n                assert pid in sm['paid'] and all(z.get(k)==sm['paid'][pid].get(k) for k in ('paid','opening','billed','closing','payers')),('PATIENT_MONEY_CHANGED',month,pid)\n            for pid,z in previous['months'][month]['finance'].items():\n                n=f['months'][month]['finance'].get(pid)\n                assert n and n['prosthetics']==z['prosthetics'],('PROSTHETICS_CHANGED',month,pid)\n                if old['providers'][pid]['direction']==fresh['providers'][pid]['direction']:\n                    assert n['salary']==z['salary'],('SALARY_CHANGED',month,pid)\n            ex=d.exact_days(sc,sid,a,end);total=D(0);goods=D(0);raw_by_pid=defaultdict(D)\n            for day,snap in ex.items():\n                for raw in d.rows_for(sc,sid,snap,day):\n                    x=raw['data'];rid=raw['external_id']\n                    assert rid not in seen and x['status']=='posted' and x['report_date']==day,'DUPLICATE_OR_INVALID_SOURCE';seen.add(rid)\n                    value=dec(x['billed_amount']);total+=value\n                    if x['line_kind']=='retail':goods+=value\n                    elif fresh['providers'].get(x.get('provider_id'),{}).get('direction')!='ignore' and x.get('provider_id') in fresh['providers']:raw_by_pid[x['provider_id']]+=value\n            if b<=today:\n                row=months[month];assert row['to']==last and row['from']==a.isoformat()\n                assert dec(row['billedTotal'])==sumd(dec(z) for z in row['amounts'].values()),('CATEGORY_CONSERVATION',month)\n                assert row['billedTotal']==billed[last]['billedTotal'] and row['retailBilled']==retail[last]['retailBilled']\n                assert trim(row['dentists'])==trim(byname(fresh,month,'dent')) and trim(row['clinicDocs'])==trim(byname(fresh,month,'structure')),('DOCTOR_ACCRUAL_MISMATCH',month)\n                assert sumd(amountmap(fresh,month).values())==sumd(dec(row['amounts'][k]) for k in ('dent','structure','lab','unmapped')),('HISTORY_SERVICE_MISMATCH',month)\n                if len(ex)==(b-a).days:\n                    assert total==dec(row['billedTotal']) and goods==dec(row['retailBilled']),('FULL_SOURCE_MISMATCH',month)\n                    assert trim(raw_by_pid)==trim(amountmap(fresh,month)),('FULL_SOURCE_DOCTOR_MISMATCH',month)\n                closed_count+=1;partial_count+=bool(row['retailPartial'] or row['otherPartial'])\n                through=last\n            else:\n                row={'source':'IDENT current exact days','amounts':{},'retailPartial':len(ex)!=(end-a).days,'otherPartial':False}\n                assert len(ex)==(end-a).days and dec(billed[last]['billedTotal'])==total and dec(retail[last]['retailBilled'])==goods,('CURRENT_ACCRUAL_MISMATCH',month)\n                assert trim(raw_by_pid)==trim(amountmap(fresh,month)),('CURRENT_SOURCE_DOCTOR_MISMATCH',month)\n                through=sm.get('paidThrough')\n                if not through:raise AssertionError('CURRENT_PAID_MISSING')\n            p=periods.get((a.isoformat(),through));assert p and p.get('_patient_only_r5'),('MISSING_R5_MONTH',month,through)\n            assert sm.get('paidR5Reconciliation'),('NO_ANALYTICS_R5',month)\n            finance=f['months'][month]['finance'];checked=0\n            for kind,group in [('dent','dentists'),('structure','clinicDocs')]:\n                expected={}\n                for pid,z in finance.items():\n                    prov=fresh['providers'][pid]\n                    if prov['direction']==kind and z['paid'] is not None:expected[prov['name']]=z['paid']\n                actualmap=p[group]\n                assert (canon(actualmap,maps)==canon(expected,maps) if kind=='dent' else trim(actualmap)==trim(expected)),('DOCTOR_PAID_MISMATCH',month,kind)\n                assert dec(p['directionPaid'][group])==dec(sm['directionPaid'][kind])==sumd(dec(z) for z in actualmap.values())+dec(p['unassignedPaid'][group]),('DIRECTION_PAID_MISMATCH',month,kind)\n                assert dec(p['directionPaid'][group])==sumd(dec(z) for z in p['originalPatientPaid'][group].values())+dec(p['originalCorporateDirectionPaid'][group]),('PAID_DUPLICATE_OR_LOSS',month,kind)\n                checked+=len(expected)\n            emit('MONTH_RECONCILED',{'month':month,'accrual_through':last,'paid_through':through,'source':row['source'],'accruals':row['amounts'] or {'all':str(total),'retail':str(goods)},'billed':billed[last]['billedTotal'],'retail':retail[last]['retailBilled'],'retail_partial':row['retailPartial'],'other_partial':row['otherPartial'],'retail_source':row.get('retailSource'),'retail_vs_selected_daily':row.get('retailVsSelectedDaily'),'services_vs_selected_daily':row.get('servicesVsSelectedDaily'),'missing_daily_evidence':row.get('missingDailyEvidence',[]),'direction_paid':p['directionPaid'],'unassigned_paid':p['unassignedPaid'],'unclassified_patient_paid':row.get('knownUnclassifiedPatientPaid'),'doctor_checks':checked,'patient_paid_by_scope':{scope:str(sumd(dec(z['paid']) for pid,z in sm['paid'].items() if fresh['providers'][pid]['direction']==scope)) for scope in ('dent','structure','lab','unmapped')}})\n            emit('DOCTORS',{'month':month,'providers':[{'id':pid,'name':prov['name'],'direction':prov['direction'],'services':amountmap(fresh,month).get(pid,D(0)),'paid':finance[pid]['paid']} for pid,prov in sorted(fresh['providers'].items()) if pid in amountmap(fresh,month) or finance[pid]['paid'] not in (0,None)]})\n    assert closed_count==11 and '2026-12' in fresh['months'],'MONTHS'\n    assert c.execute('PRAGMA query_only').fetchone()[0]==1\n    if mode=='post':\n        assert actual==after and actual_snapshot['months']==fresh['months'] and actual_snapshot['providers']==fresh['providers'],'RUNTIME_RESULT_MISMATCH'\n        cached=d.read_json(d.STATE/'snapshot.json',None)\n        assert cached['signature']==fresh['signature'] and cached['months']==fresh['months'],'SCHEDULED_SNAPSHOT_NOT_CURRENT'\n        # Actual report cache uses the modified storage module; normal publication only.\n        c.rollback();assert str(Path(s.__file__).resolve()) in s._view_cache_inputs(),'CACHE_INPUT_MISSING'\n        cached_view=s.read_management_view(c)\n        assert cached_view['doctor_paid_periods']==after['doctor_paid_periods'] and cached_view['ident_status']['reconciled_service_months']==status['reconciled_service_months'] and cached_view['ident_status']['retail_core_days']==status['retail_core_days'],'CACHE_MISMATCH'\n    emit('RECONCILIATION_'+mode.upper(),{'closed_months':closed_count,'current_month':True,'exact_source_unique_lines':len(seen),'retail_or_other_incomplete_months':partial_count,'cash_visits_ztl_preserved':True,'database_read_only':True})\n"
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    z=p.lstat();need(p.resolve()==p and stat.S_ISREG(z.st_mode) and z.st_nlink==1,'UNSAFE_FILE '+p.name);return p.read_bytes()
def prop(n):return sp.check_output(['systemctl','show',U,'-p',n,'--value'],text=True,timeout=10).strip()
def svc(action):sp.run(['systemctl',action,U],check=True,timeout=90)
def status(path):
    c=http.client.HTTPConnection('127.0.0.1',8001,timeout=3)
    try:c.request('GET',path,headers={'Host':'az-baze.ru'});return c.getresponse().status
    finally:c.close()
def health(expected=None):
    for _ in range(25):
        try:
            den=tuple(status(p) for p in ('/reports/management/','/api/reports/data','/reports/doctor-economics/','/api/reports/doctor-economics'))
            if status('/health')==200 and all(x in (301,302,303,307,308,401,403) for x in den) and (expected is None or expected==den):return den
        except (OSError,http.client.HTTPException):pass
        time.sleep(1)
    raise RuntimeError('HEALTH_OR_ACCESS')
def context():
    pid=int(prop('MainPID'));need(pid>0,'SERVICE_PID')
    env=dict(os.fsdecode(x).split('=',1) for x in Path('/proc/'+str(pid)+'/environ').read_bytes().split(b'\0') if b'=' in x)
    user=prop('User');pw=pwd.getpwnam(user);group=prop('Group');gid=grp.getgrnam(group).gr_gid if group else pw.pw_gid
    need(pw.pw_uid!=0,'SERVICE_USER_ROOT')
    return env,dict(user=pw.pw_uid,group=gid,extra_groups=os.getgrouplist(user,gid))
def meta(p):return p.lstat(),{k:os.getxattr(p,k) for k in os.listxattr(p)}
def put(p,b,m):
    st,attrs=m;fd,tmp=tempfile.mkstemp(prefix='.az-retail-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(b);f.flush();os.fsync(f.fileno())
        for k,a in attrs.items():os.setxattr(tmp,k,a)
        os.replace(tmp,p);df=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(df)
        finally:os.close(df)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

JOB='az-baze-doctor-economics.service'
TIMER='az-baze-doctor-economics.timer'
SNAP=Path('/var/lib/az-baze/doctor-economics-v1/snapshot.json')
EXPECTED.update({R/'provider_resolution.py':'22c6b459d5fdd9f7966a30dafdabd789061658a3812196f75d232f107710da72',R/'doctor_service_totals.py':'c64a77cbe6208513e01aaf3b2f0b54e7a2d52874c1f09730d3044511474021f0'})
PROTECTED.update({R/'doctor_economics.py':'d532e0fc96cbe29e8cd96b718aab5b70500c37b75c6e6c624e21093f01b06660'})
def jobprop(unit,key):
    return sp.check_output(['systemctl','show',unit,'-p',key,'--value'],text=True,timeout=10).strip()
def main():
    need(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='vdska','WRONG_HOST')
    need(prop('WorkingDirectory')==str(R) and prop('ActiveState')=='active','SERVICE_CONTEXT')
    need(jobprop(TIMER,'ActiveState')=='active' and jobprop(JOB,'ActiveState') in ('inactive','failed'),'ANALYTICS_JOB_CONTEXT')
    den=health();env,identity=context()
    # ident_az_reports is read only; it's not modified by the unified patch.
    protected={p:read(p) for p in PROTECTED}
    protected[R/'ident_az_reports.py']=read(R/'ident_az_reports.py')
    for p,b in protected.items():need(sha(b)==(EXPECTED|PROTECTED)[p],'EXACT_SOURCE_CHANGED '+p.name+' '+sha(b))
    patches={R/'report_storage.py':patch_storage,R/'provider_resolution.py':patch_policy,R/'doctor_service_totals.py':patch_service,SITE/'management-ident-daily.js':patch_daily_new,SITE/'period-view.js':patch_period_new,SITE/'doctor-balance.js':patch_balance,SITE/'index.html':patch_index_new}
    old={p:read(p) for p in patches}
    for p,b in old.items():
        if p in EXPECTED:need(sha(b)==EXPECTED[p],'EXACT_SOURCE_CHANGED '+p.name+' '+sha(b))
    new={p:f(old[p].decode()).encode() for p,f in patches.items()}
    for p,b in new.items():
        if p.suffix=='.py':compile(b,str(p),'exec')
    with tempfile.TemporaryDirectory(prefix='az-unified-check-') as name:
        stage=Path(name);os.chown(stage,0,identity['group']);os.chmod(stage,0o750)
        for tag,files in [('old',old),('new',new)]:
            folder=stage/tag;folder.mkdir(mode=0o755);os.chmod(folder,0o755)
            for p,b in files.items():q=folder/p.name;q.write_bytes(b);os.chmod(q,0o644)
        node=__import__('shutil').which('node') or __import__('shutil').which('nodejs')
        if node:
            for p in new:
                if p.suffix=='.js':sp.run([node,'--check',str(stage/'new'/p.name)],check=True,timeout=30)
        else:print('JS_HOST_NODE_NOT_INSTALLED; EXACT_ANCHORS; NO_PACKAGE_INSTALL',flush=True)
        def run(mode):sp.run([str(V),'-B','-c',WORKER,str(stage),mode],cwd=R,env=env,check=True,timeout=900,**identity)
        run('verify')
        print('AZ_UNIFIED_RECONCILIATION_PREFLIGHT=PASS; 12_MONTHS; NO_PRODUCTION_WRITES; CHECK_PARTIAL_FLAGS_ABOVE',flush=True)
        if input('Установить сверенное распределение и строку товаров (неполные архивы помечены)? (ДА/нет): ').strip().casefold()!='да':print('INSTALL_CANCELLED');return
        for p,b in {**old,**protected}.items():need(read(p)==b,'LIVE_CHANGED '+p.name)
        need(jobprop(JOB,'ActiveState') in ('inactive','failed'),'ANALYTICS_JOB_BUSY')
        snap=read(SNAP);snapmeta=meta(SNAP)
        backup=Path(tempfile.mkdtemp(prefix='monthly-reconciliation-r1-',dir='/var/backups/az-baze'));os.chmod(backup,0o700)
        met={p:meta(p) for p in old}
        for p,b in old.items():(backup/p.name).write_bytes(b)
        (backup/'snapshot.json').write_bytes(snap)
        print('BACKUP='+str(backup),flush=True)
        changed=[]
        try:
            for p,b in new.items():changed.append(p);put(p,b,met[p])
            svc('restart');health(den)
            sp.run(['systemctl','start',JOB],check=True,timeout=960)
            need(jobprop(JOB,'Result')=='success' and jobprop(JOB,'ExecMainStatus')=='0','ANALYTICS_JOB_FAILED')
            run('post')
            need(jobprop(TIMER,'ActiveState')=='active','TIMER_CHANGED')
            for p,b in protected.items():need(read(p)==b,'PROTECTED_FILE_CHANGED '+p.name)
        except BaseException:
            if jobprop(JOB,'ActiveState') not in ('inactive','failed'):
                print('STOP=ANALYTICS_JOB_STILL_RUNNING; BACKUP_RETAINED',flush=True);raise
            for p in reversed(changed):put(p,old[p],met[p])
            put(SNAP,snap,snapmeta)
            svc('restart');health(den);print('ROLLBACK=PASS',flush=True);raise
        for p,b in new.items():print('RUNTIME_SHA256 '+p.name+'='+sha(b),flush=True)
        print('AZ_MONTHLY_RECONCILIATION_R1=PASS; 12_MONTHS; SOURCE_PARTITION; NO_DUPLICATES; CASH_VISITS_ZTL_PAYROLL_RIGHTS_SQL_IDENT_UNCHANGED; ANALYTICS_JOB_PASS; TIMER_ACTIVE; SERVICE_ACTIVE; ANONYMOUS_DENIED',flush=True)
if __name__=='__main__':
    os.umask(0o077)
    with open('/run/lock/az-doctor-company-paid.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);main()
