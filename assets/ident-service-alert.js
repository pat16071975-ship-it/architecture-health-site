/* AZ BAZE: read-only IDENT freshness alert on existing pages.
 * Same authenticated endpoint and status semantics as service uploads.
 * No comparison button, mutation, or background server action.
 */
(() => {
  'use strict';
  if (!document.body || document.getElementById('azIdentAttention')) return;

  const box = document.createElement('div');
  box.id = 'azIdentAttention';
  box.hidden = true;
  box.setAttribute('role', 'status');
  box.setAttribute('aria-live', 'polite');
  box.style.cssText = 'position:sticky;top:0;z-index:1400;margin:0 auto 12px;width:min(1040px,96%);padding:12px 16px;border:2px solid #a34a41;border-radius:10px;background:#fff0ec;color:#6b2420;font:600 13px/1.5 Montserrat,Arial,sans-serif;box-shadow:0 10px 24px rgba(0,0,0,.12)';

  const heading = document.createElement('strong');
  heading.id = 'azIdentAttentionTitle';
  heading.textContent = 'ТРЕБУЕТ ВНИМАНИЯ';
  const detail = document.createElement('span');
  detail.id = 'azIdentAttentionText';
  detail.style.cssText = 'display:block;font-weight:400';
  box.append(heading, detail);
  document.body.prepend(box);

  const localTime=value=>{
    if(!value||Number.isNaN(Date.parse(value)))return '';
    return new Intl.DateTimeFormat('ru-RU',{timeZone:'Asia/Novosibirsk',day:'2-digit',
      month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(value))+' (Новосибирск)';
  };
  const day=value=>typeof value==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(value)?value.split('-').reverse().join('.'):'';
  async function refresh() {
    try {
      const response = await fetch('/api/uploads/ident-services-status', {
        credentials: 'same-origin',
        cache: 'no-store'
      });
      if (!response.ok) throw new Error('status');
      const info = await response.json();
      if (info.state === 'ok') {
        box.hidden = true;
        return;
      }
      const updating = info.state === 'updating';
      heading.textContent = updating ? 'АВТОМАТИЧЕСКОЕ ОБНОВЛЕНИЕ IDENT' : 'СБОЙ ОБНОВЛЕНИЯ IDENT';
      const confirmed=day(info.last_confirmed_date),received=localTime(info.last_success);
      detail.textContent = String(info.reason || 'Не удалось подтвердить полноту выгрузки услуг IDENT.') +
        (confirmed?' Последний подтверждённый день: '+confirmed+(received?' · получено '+received:'')+'.':'') +
        ' '+String(info.action||'Ручная загрузка не требуется. Необходима техническая проверка службы.');
      box.style.borderColor = updating ? '#b59662' : '#a34a41';
      box.style.background = updating ? '#fff8e8' : '#fff0ec';
      box.hidden = false;
    } catch (error) {
      heading.textContent = 'СБОЙ ПРОВЕРКИ IDENT';
      detail.textContent = 'Статус автоматической выгрузки IDENT недоступен. Ручная загрузка не требуется; необходима техническая проверка.';
      box.style.borderColor = '#a34a41';
      box.style.background = '#fff0ec';
      box.hidden = false;
    }
  }

  refresh();
  window.setInterval(refresh, 60000);
})();
