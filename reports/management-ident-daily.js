/* Applied IDENT service days in existing management UI, without new metrics.
   The server already prefers an automatic *service* day over an archived manual
   service upload. Never write into paid/cash fields or archived report_data. */
(() => {
  'use strict';
  const OLD='Назыров Уктам Алиевич';
  const CORRECT='Назыров Уктамжон Жумавоевич';
  let verified=new Map(), serviceDays=new Map(), comparisons=new Map(), visitDays=new Map(), cashDays=new Map(), billedDays=new Map();
  const cashFields=['cashTotal','cashOOO','cashIP'];
  function moneyCents(v){
    if(v===null||v===undefined||v===''||typeof v==='boolean')return null;
    const n=Number(v), cents=Math.round(n*100);
    return Number.isFinite(n)&&n>=0&&Number.isSafeInteger(cents)&&Math.abs(n*100-cents)<0.0001?cents:null;
  }
  const visitFields=['primary','repeat','dentPrimary','dentRepeat','clinicPrimary','clinicRepeat'];
  const visitRates={ppDay:'primary',dentPPDay:'dentPrimary',clinicPPDay:'clinicPrimary'};
  const visitConversions={totalConv:['primary','totalLeads'],convDent:['dentPrimary','leadsDent'],convClinic:['clinicPrimary','leadsClinic']};
  const validCount=v=>Number.isSafeInteger(v)&&v>=0;
  function storedCount(v){
    if(v===null||v===undefined||v===''||typeof v==='boolean')return null;
    return validCount(Number(v))?Number(v):null;
  }
  const stableName=name=>name===CORRECT?OLD:name;
  const displayName=name=>name===OLD?CORRECT:name;
  function validDate(value){
    return typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
      !Number.isNaN(Date.parse(value+'T12:00:00Z')) &&
      new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;
  }
  function configure(days,integration){
    verified=new Map();serviceDays=new Map();comparisons=new Map();visitDays=new Map();cashDays=new Map();billedDays=new Map();
    if(Array.isArray(integration?.billed_core_days)){
      const seen=new Set(),dupes=new Set();
      for(const row of integration.billed_core_days){
        if(!validDate(row?.date))continue;
        if(seen.has(row.date)){dupes.add(row.date);continue;}
        seen.add(row.date);
        const cents=moneyCents(row.billedTotal);
        if(cents===null)continue;
        billedDays.set(row.date,Object.freeze({date:row.date,billedTotal:cents/100}));
      }
      for(const d of dupes)billedDays.delete(d);
    }
    if(Array.isArray(integration?.cash_core_days)){
      const seen=new Set(),dupes=new Set();
      for(const row of integration.cash_core_days){
        if(!validDate(row?.date))continue;
        if(seen.has(row.date)){dupes.add(row.date);continue;}
        seen.add(row.date);
        const cents=cashFields.map(k=>moneyCents(row[k]));
        if(cents.some(n=>n===null)||cents[1]+cents[2]!==cents[0])continue;
        cashDays.set(row.date,Object.freeze({date:row.date,...Object.fromEntries(cashFields.map((k,i)=>[k,cents[i]/100]))}));
      }
      for(const d of dupes)cashDays.delete(d);
    }
    if(Array.isArray(integration?.completed_visit_days)){
      const seen=new Set(),dupes=new Set();
      for(const row of integration.completed_visit_days){
        if(!validDate(row?.date))continue;
        if(seen.has(row.date)){dupes.add(row.date);continue;}
        seen.add(row.date);
        if(!validCount(row.primary)||!validCount(row.repeat)||
           !visitFields.slice(2).every(k=>row[k]===null||validCount(row[k])))continue;
        visitDays.set(row.date,Object.freeze({date:row.date,...Object.fromEntries(visitFields.map(k=>[k,row[k]]))}));
      }
      for(const date of dupes)visitDays.delete(date);
    }
    if(integration?.service_state!=='automatic_ready' || !Array.isArray(integration.automatic_days))return;
    if(Array.isArray(integration.comparison_days))
      for(const row of integration.comparison_days)
        if(validDate(row?.date)&&!comparisons.has(row.date))comparisons.set(row.date,row);
    const seen=new Set(),dupes=new Set();
    for(const proof of integration.automatic_days){
      if(!validDate(proof?.date)||typeof proof?.observed_at!=='string')continue;
      if(seen.has(proof.date)){dupes.add(proof.date);continue;}
      seen.add(proof.date);verified.set(proof.date,proof);
    }
    for(const date of dupes)verified.delete(date);
    if(!Array.isArray(days))return;
    for(const row of days){
      if(!validDate(row?.date)||row.complete!==true||serviceDays.has(row.date))continue;
      serviceDays.set(row.date,row);
    }
  }
  function day(date){
    if(!verified.has(date))return null;
    return serviceDays.get(date)||null;
  }
  function visit(date){return visitDays.get(date)||null}
  function latestVisit(month){
    const date=[...visitDays.keys()].filter(d=>d.slice(0,7)===month).sort().pop();
    return date?visit(date):null;
  }
  function visitMetric(date,key,record=null){
    const row=visit(date);
    if(!row)return undefined;
    if(visitFields.includes(key))return row[key];
    if(Object.hasOwn(visitRates,key)){
      const n=row[visitRates[key]];
      return n===null?null:n/Number(date.slice(8));
    }
    if(Object.hasOwn(visitConversions,key)){
      const [numerator,denominator]=visitConversions[key];
      const n=row[numerator];
      if(!record||record.date!==date||n===null)return null;
      const raw=denominator==='totalLeads'?
        ['leadsDent','leadsClinic','leadsReserve'].reduce((sum,k)=>sum+(storedCount(record[k])??0),0):
        storedCount(record[denominator]);
      return raw>0?n/raw:null;
    }
    return undefined;
  }
  function periodVisits(rows,from,to){
    const selected=new Map((rows||[]).filter(r=>validDate(r?.date)&&r.date>=from&&r.date<=to).map(r=>[r.date.slice(0,7),r]));
    const months=new Set(selected.keys());
    for(const d of visitDays.keys())if(d>=from&&d<=to)months.add(d.slice(0,7));
    const values=Object.fromEntries(visitFields.map(k=>[k,0])),dates=[];
    let used=false,aligned=true;
    for(const month of [...months].sort()){
      const manual=selected.get(month),automatic=latestVisit(month);
      const auto=automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;
      if(!source)continue;
      if(auto){used=true;if(!manual||manual.date!==source.date)aligned=false}
      dates.push(source.date);
      for(const key of visitFields){
        const n=storedCount(source[key]);
        values[key]=values[key]===null||n===null?null:values[key]+n;
      }
    }
    return used?{values,dates,aligned}:null;
  }
  function cash(date){return cashDays.get(date)||null}
  function latestCash(month){
    const date=[...cashDays.keys()].filter(d=>d.slice(0,7)===month).sort().pop();
    return date?cash(date):null;
  }
  function cashMetric(date,key,record=null){
    const row=cash(date);
    if(!row)return undefined;
    if(key==='factTotal')return row.cashTotal;
    if(cashFields.includes(key))return row[key];
    if(key==='execution'){
      const plan=record?.date===date?moneyCents(record.plan):null;
      return plan>0?row.cashTotal/(plan/100):null;
    }
    return undefined;
  }
  function periodCash(rows,from,to){
    const selected=new Map((rows||[]).filter(r=>validDate(r?.date)&&r.date>=from&&r.date<=to).map(r=>[r.date.slice(0,7),r]));
    const months=new Set(selected.keys());
    for(const d of cashDays.keys())if(d>=from&&d<=to)months.add(d.slice(0,7));
    const sums=Object.fromEntries(cashFields.map(k=>[k,0])),dates=[];
    let used=false,aligned=true;
    for(const month of [...months].sort()){
      const manual=selected.get(month),automatic=latestCash(month);
      const auto=automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;
      if(!source)continue;
      if(auto){used=true;if(!manual||manual.date!==source.date)aligned=false}
      dates.push(source.date);
      for(const key of cashFields){
        let n=moneyCents(source[key]);
        if(!auto&&key==='cashTotal'&&n===null){
          const med=moneyCents(source.factMedicine),lab=moneyCents(source.factLab);
          if(med!==null&&lab!==null)n=med+lab;
        }
        const total=sums[key]===null||n===null?null:sums[key]+n;
        sums[key]=Number.isSafeInteger(total)?total:null;
      }
    }
    if(!used)return null;
    const values=Object.fromEntries(cashFields.map(k=>[k,sums[k]===null?null:sums[k]/100]));
    values.factTotal=values.cashTotal;
    return {values,dates,aligned};
  }
  function billed(date){return billedDays.get(date)||null}
  function latestBilled(month){
    const d=[...billedDays.keys()].filter(x=>x.slice(0,7)===month).sort().pop();
    return d?billed(d):null;
  }
  function billedMetric(date,key){
    if(key!=='billedTotal')return undefined;
    return billed(date)?.billedTotal;
  }
  function periodBilled(rows,from,to){
    const selected=new Map((rows||[]).filter(r=>validDate(r?.date)&&r.date>=from&&r.date<=to)
      .map(r=>[r.date.slice(0,7),r]));
    const months=new Set(selected.keys());
    for(const d of billedDays.keys())if(d>=from&&d<=to)months.add(d.slice(0,7));
    let total=0,used=false;
    const dates=[];
    for(const month of [...months].sort()){
      const manual=selected.get(month),automatic=latestBilled(month);
      const auto=automatic&&automatic.date>=from&&automatic.date<=to&&(!manual||automatic.date>=manual.date);
      const source=auto?automatic:manual;
      if(!source)continue;
      if(auto)used=true;
      dates.push(source.date);
      const n=moneyCents(source.billedTotal);
      total=total===null||n===null?null:total+n;
      if(total!==null&&!Number.isSafeInteger(total))total=null;
    }
    return used?{value:total===null?null:total/100,dates}:null;
  }
  function latestDate(store){
    const dates=Object.keys(store||{}).filter(validDate);
    for(const date of verified.keys())if(day(date))dates.push(date);
    for(const date of visitDays.keys())dates.push(date);
    for(const date of cashDays.keys())dates.push(date);
    for(const date of billedDays.keys())dates.push(date);
    for(const [date,row] of comparisons)if(row?.status==='different'||row?.reason)dates.push(date);
    return dates.sort().pop()||null;
  }
  function initialDate(store,now=new Date()){
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Novosibirsk',
      year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',hourCycle:'h23'}).formatToParts(now);
    const get=k=>parts.find(p=>p.type===k)?.value||'';
    const today=get('year')+'-'+get('month')+'-'+get('day');
    if(!validDate(today))return latestDate(store);
    const previous=new Date(today+'T12:00:00Z');
    previous.setUTCDate(previous.getUTCDate()-1);
    const cutoff=Number(get('hour'))<15?previous.toISOString().slice(0,10):today;
    const dates=Object.keys(store||{}).filter(validDate);
    for(const d of verified.keys())if(day(d))dates.push(d);
    for(const d of visitDays.keys())dates.push(d);
    for(const d of cashDays.keys())dates.push(d);
    for(const d of billedDays.keys())dates.push(d);
    return dates.filter(d=>d<=cutoff).sort().pop()||cutoff;
  }
  function clinicToday(){
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Novosibirsk',
      year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    const pick=key=>parts.find(p=>p.type===key)?.value||'';
    return pick('year')+'-'+pick('month')+'-'+pick('day');
  }
  function observed(date){
    const iso=verified.get(date)?.observed_at;
    if(!iso||Number.isNaN(Date.parse(iso)))return '';
    return new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Novosibirsk',
      day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(iso));
  }
  function serviceDateStatus(date,manual){
    const comparison=comparisons.get(date);
    if(comparison&&(comparison.status==='different'||comparison.reason)){
      const details=comparison.line_discrepancies||{};
      const count=details.manual_only_bills!=null||details.ident_only_bills!=null?
        ' Несовпадающих счетов: ручных '+(details.manual_only_bills??0)+
        ', IDENT '+(details.ident_only_bills??0)+'.':'';
      const examples=(label,rows)=>Array.isArray(rows)&&rows.length?
        ' '+label+': '+rows.slice(0,2).map(r=>
          String(r.provider||'?')+' / '+String(r.service||'?')+
          ' / '+String(r.quantity||'?')+' × '+String(r.amount||'?')+' ₽'
        ).join('; ')+(rows.length>2?' (и другие)':'')+'.':'';
      return 'ТРЕБУЕТ ВНИМАНИЯ: услуги IDENT за '+date.split('-').reverse().join('.')+
        ' не заменили ручной источник. Контроль: '+String(comparison.manual_control||comparison.reason||'неполный')+'.'+count+
        examples('Только в ручной выгрузке',details.manual_only_lines)+
        examples('Только в IDENT',details.ident_only_lines);
    }
    if(!day(date))return null;
    const state=date===clinicToday()?'предварительные услуги':'услуги';
    const when=observed(date);
    return (manual?'Ручная запись сохранена. ':'Ручная запись отсутствует. ')+
      'IDENT: '+state+' за '+date.split('-').reverse().join('.')+
      (when?' · снимок '+when+' (Новосибирск)':'')+
      '. Услуги автоматически заменяют ручной источник услуг в расчёте; данные оплат отдельно.';
  }
  function dateStatus(date,manual){
    const status=serviceDateStatus(date,manual);
    if(!visit(date)&&!cash(date)&&!billed(date))return status;
    const prefix=status||(manual?'Ручная запись сохранена.':'Ручная запись отсутствует.');
    const asOf=date.split('-').reverse().join('.');
    return prefix+(visit(date)?' IDENT: завершённые приёмы по '+asOf+' (с начала месяца).':'')+
      (cash(date)?' IDENT: кассовый Факт и ООО/ИП по '+asOf+
      ' (с начала месяца). Оплаты по счетам отдельно.':'')+
      (billed(date)?' IDENT: выставлено счетов по '+asOf+' (с начала месяца).':'');
  }
  const api={configure,day,visit,latestVisit,visitMetric,periodVisits,cash,latestCash,cashMetric,periodCash,billed,latestBilled,billedMetric,periodBilled,latestDate,initialDate,displayName,stableName,dateStatus};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  if(typeof window!=='undefined')window.azManagementIdentDaily=api;
})();
