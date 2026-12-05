/* Read-only IDENT service amounts in the management daily report.
   No finance/paid input is derived from these billed services.
   Existing historical staff/payment keys remain unchanged. */
(() => {
  'use strict';
  const OLD='Назыров Уктам Алиевич';
  const CORRECT='Назыров Уктамжон Жумавоевич';
  const SOURCE='IDENT';
  let verified=new Map(), serviceDays=new Map(), laboratoryDays=new Map();

  const stableName=name=>name===CORRECT?OLD:name;
  const displayName=name=>name===OLD?CORRECT:name;
  function validDate(value){
    return typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
      !Number.isNaN(Date.parse(value+'T12:00:00Z')) &&
      new Date(value+'T12:00:00Z').toISOString().slice(0,10)===value;
  }
  function cents(value){
    if(typeof value!=='number'||!Number.isFinite(value))return null;
    const c=Math.round(value*100);
    return Number.isSafeInteger(c)&&Math.abs(value*100-c)<0.001?c:null;
  }
  function normalizedValues(values){
    if(!values||typeof values!=='object'||Array.isArray(values))return null;
    const result=new Map();
    for(const [name,value] of Object.entries(values)){
      const stable=stableName(name),amount=cents(value);
      if(!stable||amount===null||result.has(stable))return null;
      result.set(stable,amount);
    }
    return result;
  }
  function configure(days,integration,labDays){
    verified=new Map();serviceDays=new Map();laboratoryDays=new Map();
    if(integration?.service_state!=='automatic_ready'||!Array.isArray(integration.automatic_days))return;
    for(const proof of integration.automatic_days){
      if(!validDate(proof?.date)||typeof proof?.observed_at!=='string')continue;
      if(verified.has(proof.date)){verified.delete(proof.date);continue;}
      verified.set(proof.date,proof);
    }
    if(Array.isArray(days)){
      for(const row of days){
        if(!validDate(row?.date)||row.complete!==true||serviceDays.has(row.date))continue;
        serviceDays.set(row.date,row);
      }
    }
    if(Array.isArray(labDays)){
      for(const row of labDays){
        if(!validDate(row?.date)||laboratoryDays.has(row.date))continue;
        laboratoryDays.set(row.date,row);
      }
    }
  }
  function day(date){
    if(!verified.has(date))return null;
    return serviceDays.get(date)||null;
  }
  function amountFor(date,type,name){
    if(type!=='dentists'&&type!=='clinicDocs')return null;
    const row=day(date),amounts=row&&normalizedValues(row[type]);
    if(!amounts)return null;
    return (amounts.get(stableName(name))??0)/100;
  }
  function totalFor(date,type){
    if(type!=='dentists'&&type!=='clinicDocs')return null;
    const row=day(date),amounts=row&&normalizedValues(row[type]);
    if(!amounts)return null;
    let sum=0;
    for(const amount of amounts.values()){
      sum+=amount;
      if(!Number.isSafeInteger(sum))return null;
    }
    return sum/100;
  }
  function totalDoctors(date){
    const dent=totalFor(date,'dentists'),clinic=totalFor(date,'clinicDocs');
    return dent===null||clinic===null?null:dent+clinic;
  }
  function laboratoryFor(date){
    if(!day(date))return null;
    const row=laboratoryDays.get(date);
    return row?cents(row.services)===null?null:cents(row.services)/100:null;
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
    const state=date===clinicToday()?'предварительные начисления':'начисления';
    const when=observed(date);
    return (manual?'Ручная запись сохранена. ':'Ручная запись отсутствует. ')+
      'IDENT: '+state+' за '+date.split('-').reverse().join('.')+
      (when?' · снимок '+when+' (Новосибирск)':'')+
      '. Оплаты не заменяются начислениями.';
  }
  function formatMoney(value){
    return value===null?'—':new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2}).format(value)+' ₽';
  }
  function installStyle(doc){
    if(doc.getElementById('azIdentManagementDailyStyle'))return;
    const css=doc.createElement('style');css.id='azIdentManagementDailyStyle';
    css.textContent='.az-ident-daily-value{display:block;text-align:right;font:600 12px Montserrat,Arial,sans-serif;color:#314e42;padding:4px 3px}.az-ident-daily-metric{border-color:#b9cfbf!important;background:#f7faf6!important}.az-ident-daily-metric input{color:#314e42!important;font-weight:700!important}.az-ident-daily-muted{color:#7a8279;font-size:10px;font-weight:500;display:block;margin-top:3px}';
    doc.head.appendChild(css);
  }
  function metric(doc,containerId,key,label,value){
    const container=doc.getElementById(containerId);
    if(!container)return;
    let box=container.querySelector('[data-ident-metric="'+key+'"]');
    if(!box){
      box=doc.createElement('div');box.className='metric auto az-ident-daily-metric';
      box.dataset.identMetric=key;
      const title=doc.createElement('label');title.textContent=label;
      const input=doc.createElement('input');input.readOnly=true;
      input.setAttribute('aria-label',label);
      const note=doc.createElement('span');note.className='az-ident-daily-muted';
      note.textContent='Услуги, не оплаты';
      box.append(title,input,note);container.appendChild(box);
    }
    box.querySelector('input').value=formatMoney(value);
  }
  function doctorColumn(doc,tableId,type,date){
    const table=doc.getElementById(tableId)?.closest('table');
    if(!table)return;
    const head=table.querySelector('thead tr');
    if(head&&!head.querySelector('[data-ident-header]')){
      const th=doc.createElement('th');th.dataset.identHeader='1';
      th.textContent='Начислено (IDENT)';
      th.title='Выставленные услуги за выбранный день, отдельно от подтверждённых оплат';
      head.appendChild(th);
    }
    table.querySelectorAll('tbody tr').forEach(tr=>{
      const input=tr.querySelector('input[data-doctor]');
      if(!input)return;
      let cell=tr.querySelector('[data-ident-cell]');
      if(!cell){
        cell=doc.createElement('td');cell.dataset.identCell='1';
        const value=doc.createElement('span');value.className='az-ident-daily-value';
        cell.appendChild(value);tr.appendChild(cell);
      }
      cell.querySelector('span').textContent=formatMoney(amountFor(date,type,input.dataset.doctor));
    });
  }
  function render(date){
    if(typeof document==='undefined')return;
    const doc=document;
    installStyle(doc);
    metric(doc,'generalGrid','identDoctors','Начислено врачами (IDENT)',totalDoctors(date));
    metric(doc,'dentSummary','identDent','Начислено стоматология (IDENT)',totalFor(date,'dentists'));
    metric(doc,'clinicSummary','identClinic','Начислено клиника (IDENT)',totalFor(date,'clinicDocs'));
    metric(doc,'labGrid','identLab','Услуги ЗТЛ за день (IDENT)',laboratoryFor(date));
    doctorColumn(doc,'dentDoctors','dentists',date);
    doctorColumn(doc,'clinicDoctors','clinicDocs',date);
  }
  const api={configure,day,amountFor,totalFor,totalDoctors,laboratoryFor,latestDate,
    displayName,stableName,dateStatus,formatMoney,render};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  if(typeof window!=='undefined')window.azManagementIdentDaily=api;
})(); 
