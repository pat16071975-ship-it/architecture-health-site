/* Applied IDENT service days in existing management UI, without new metrics.
   The server already prefers an automatic *service* day over an archived manual
   service upload. Never write into paid/cash fields or archived report_data. */
(() => {
  'use strict';
  const OLD='Назыров Уктам Алиевич';
  const CORRECT='Назыров Уктамжон Жумавоевич';
  let verified=new Map(), serviceDays=new Map();
  const stableName=name=>name===CORRECT?OLD:name;
  const displayName=name=>name===OLD?CORRECT:name;
  function validDate(value){
    return typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
      !Number.isNaN(Date.parse(value+'T12:00:00Z')) &&
      new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;
  }
  function configure(days,integration){
    verified=new Map();serviceDays=new Map();
    if(integration?.service_state!=='automatic_ready' || !Array.isArray(integration.automatic_days))return;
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
  function latestDate(store){
    const dates=Object.keys(store||{}).filter(validDate);
    for(const date of verified.keys())if(day(date))dates.push(date);
    return dates.sort().pop()||null;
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
  function dateStatus(date,manual){
    if(!day(date))return null;
    const state=date===clinicToday()?'предварительные услуги':'услуги';
    const when=observed(date);
    return (manual?'Ручная запись сохранена. ':'Ручная запись отсутствует. ')+
      'IDENT: '+state+' за '+date.split('-').reverse().join('.')+
      (when?' · снимок '+when+' (Новосибирск)':'')+
      '. Услуги автоматически заменяют ручной источник услуг в расчёте; данные оплат отдельно.';
  }
  const api={configure,day,latestDate,displayName,stableName,dateStatus};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  if(typeof window!=='undefined')window.azManagementIdentDaily=api;
})();
