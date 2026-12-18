(() => {
  'use strict';
  let busy=false;
  const fmt=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:2});
  const fmtDate=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)?s.slice(8,10)+'.'+s.slice(5,7)+'.'+s.slice(0,4):'—';
  function el(tag,text){const x=document.createElement(tag);if(text)x.textContent=text;return x;}
  function clear(){document.getElementById('az-provider-resolution-notice')?.remove();}
  function render(x){
    clear();if(!x||(!x.pending&&!x.unavailable))return;
    const notice=el('aside');notice.id='az-provider-resolution-notice';notice.setAttribute('role','status');
    notice.style.cssText='box-sizing:border-box;margin:6px 12px;padding:6px 10px;border:1px solid #e0cba3;border-left:3px solid #a87a31;border-radius:6px;background:#fff8e9;color:#644b25;font:500 12px/1.35 Arial,sans-serif;overflow-wrap:anywhere;';
    const first=el('div',x.unavailable?'Проверка справочника IDENT временно недоступна. ':`Сотрудники без назначенного направления: ${x.pending}. `);
    if(x.cash_direction_unavailable)first.append(el('strong','Распределение кассовых поступлений пока не подтверждено. '));
    if(x.financial_pending)first.append(el('strong','Распределение оплат неполное. '));
    if(x.can_manage){const a=el('a','Назначить направление');a.href='/reports/provider-links/';a.style.color='#644b25';a.style.fontWeight='700';first.append(a);}
    notice.append(first);
    if(x.financial_pending&&x.partial){const p=x.partial,k=p.known_payers||{},names={medicine:'всего медицина',dent:'стоматология',structure:'отдельная структура'};
      const parts=Object.keys(names).filter(key=>Number.isSafeInteger(k[key])).map(key=>`${names[key]} — ${fmt.format(k[key])}`);
      if(parts.length){const incomplete=Object.keys(names).some(key=>!Number.isSafeInteger((p.exact_payers||{})[key]));notice.append(el('div',incomplete?`На ${fmtDate(p.to)} подтверждено не менее: ${parts.join('; ')} пациентов. Это не итоговые значения.`:`На ${fmtDate(p.to)} подтверждено: ${parts.join('; ')} пациентов.`));}
      if(p.known_credited&&Number.isFinite(p.unclassified_credited)){notice.append(el('div',`Зачтённые оплаты на ${fmtDate(p.to)}: стоматология (сопоставленные) ${fmt.format(p.known_credited.dent)} ₽; отдельная структура (сопоставленные) ${fmt.format(p.known_credited.structure)} ₽; без направления ${fmt.format(p.unclassified_credited)} ₽.`));}
      if(p.known_doctors){const d=el('details');d.append(el('summary',`Подтверждённые зачтённые оплаты по исполнителям на ${fmtDate(p.to)}`));for(const key of ['dent','structure']){const rows=Object.entries(p.known_doctors[key]||{});if(!rows.length)continue;d.append(el('strong',key==='dent'?'Стоматология':'Отдельная структура'));for(const [name,value] of rows){if(Number.isFinite(value))d.append(el('div',`${name}: ${fmt.format(value)} ₽`));}}notice.append(d);}
    }
    if(x.known_cash){const z=x.known_cash;notice.append(el('div',`На ${fmtDate(z.date)} кассовые поступления всего ${fmt.format(z.total)} ₽; по сопоставленным исполнителям: стоматология ${fmt.format(z.dent)} ₽, отдельная структура ${fmt.format(z.structure)} ₽. Это неполное распределение.`));}
    if((x.financial_pending||x.cash_direction_unavailable)&&x.last_exact){const y=x.last_exact;notice.append(el('div',`Последний подтверждённый итог на ${fmtDate(y.date)}: ${fmt.format(y.payers.medicine)} пациентов; медицинские оплаты ${fmt.format(y.cash.medicine)} ₽. Средние чеки за неполный период не подменяются этими цифрами.`));}
    document.body.prepend(notice);
  }
  async function check(){if(busy||document.hidden)return;busy=true;try{const r=await fetch('/api/reports/provider-resolution-status',{credentials:'same-origin',cache:'no-store'});if(r.ok||r.status===503)render(await r.json());else clear();}catch{}finally{busy=false;}}
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',check,{once:true});else check();
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)check();});setInterval(check,120000);
})();
