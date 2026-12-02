"""Populate service doctor cards from their linked profiles, preserving the original page bytes elsewhere."""
from html import unescape
import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

ROOT=Path('/var/www/azmednsk-preview')
def https(route):
    return subprocess.check_output(['curl','-fsSL','--max-redirs','3','--noproxy','*','--max-time','15',
        '--resolve','azmednsk.ru:443:127.0.0.1','https://azmednsk.ru'+route])

def replace(path,data):
    if path.is_symlink() or path.parent.resolve()!=path.parent:
        raise RuntimeError('Неверный путь '+str(path))
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp=Path(out.name)
        try:
            out.write(data)
            out.flush()
            if path.exists():
                st=path.stat()
                os.fchown(out.fileno(),st.st_uid,st.st_gid)
                shutil.copystat(path,tmp)
            else:
                os.fchmod(out.fileno(),0o644)
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)

JS_PATCH="  const trigger = document.createElement('button');\n  trigger.type = 'button';\n  trigger.className = 'az-nav-search-trigger';\n  trigger.innerHTML = box.querySelector('summary').innerHTML;\n  trigger.setAttribute('aria-controls', box.id);\n  trigger.setAttribute('aria-expanded', 'false');\n  trigger.setAttribute('aria-label', 'Поиск по сайту');\n  const wrapper = box.closest('.az-search-wrap');\n  const panel = box.querySelector('form');\n  function positionPanel() {\n    const rect = trigger.getBoundingClientRect();\n    const width = Math.min(380, document.documentElement.clientWidth - 24);\n    panel.style.width = width + 'px';\n    panel.style.left = Math.max(12, Math.min(rect.right - width, document.documentElement.clientWidth - width - 12)) + 'px';\n    panel.style.top = Math.max(4, rect.bottom + 3) + 'px';\n  }\n  function place() {\n    const parents = Array.from(document.querySelectorAll('nav a[href]')).find(a =>\n      a.textContent.trim() === 'Родителям' && a.getBoundingClientRect().width > 0);\n    if (!parents) return false;\n    const item = parents.closest('li') || parents;\n    if (item.tagName === 'LI') {\n      const slot = document.createElement('li');\n      slot.append(trigger); item.after(slot);\n    } else item.after(trigger);\n    document.body.append(wrapper);\n    wrapper.classList.add('az-search-floating');\n    // Keep the panel outside the horizontally scrollable navigation.\n    const summary = box.querySelector('summary');\n    summary.hidden = true;\n    summary.style.display = 'none';\n    trigger.addEventListener('click', () => {\n      box.open = !box.open;\n      if (box.open) positionPanel();\n    });\n    box.addEventListener('toggle', () => {\n      trigger.setAttribute('aria-expanded', String(box.open));\n      if (box.open) positionPanel();\n    });\n    box.addEventListener('keydown', e => {\n      if (e.key === 'Escape') { box.open = false; trigger.focus(); }\n    });\n    window.addEventListener('resize', () => { if (box.open) positionPanel(); });\n    window.addEventListener('scroll', () => { if (box.open) positionPanel(); }, true);\n    return true;\n  }\n  if (!place()) {\n    const observer = new MutationObserver(() => { if (place()) observer.disconnect(); });\n    observer.observe(document.body, {subtree:true, childList:true});\n    window.addEventListener('load', () => { if (!trigger.isConnected && place()) observer.disconnect(); }, {once:true});\n  }\n"
CSS_PATCH='.az-search-wrap.az-search-floating{position:fixed;inset:0 auto auto 0;width:0;height:0;margin:0;padding:0;display:block;z-index:2147483000}\n.az-search-floating #az-site-search form{position:fixed;right:auto;max-height:65vh;overflow:auto}\nnav button.az-nav-search-trigger{display:inline-flex;flex:0 0 auto;align-self:center;align-items:center;justify-content:center;gap:5px;width:auto;min-width:0;margin:0;padding:5px 8px;background:transparent;color:inherit;font:inherit;line-height:1.3;white-space:nowrap;cursor:pointer;border:0;border-radius:4px}\nnav button.az-nav-search-trigger svg{display:block;width:17px;height:17px;flex:none}\nnav button.az-nav-search-trigger:hover,nav button.az-nav-search-trigger:focus-visible{color:#196da4;background:#edf6fb}\n@media(max-width:700px){nav button.az-nav-search-trigger{font-size:0;gap:0;min-width:32px;min-height:32px;padding:6px}}\n'

def run():
    from hashlib import sha256
    planned=[]
    for ext,base,patch in [
        ('css','a8d179f78e23b9960f932b9d1b421e2949db181463b19eb98e17e764d0b73493',CSS_PATCH),
        ('js','254dfc3b284b4f2e0f079422a24f177c86ce9312cc1185c82f2b8950f2f9ed00',JS_PATCH)]:
        url='/assets/az-search-dec2.'+ext
        path=ROOT/url.lstrip('/')
        old=path.read_bytes()
        if https(url)!=old: raise RuntimeError('HTTPS '+url)
        text=old.decode()
        if patch in text: continue
        if sha256(old).hexdigest()!=base: raise RuntimeError('Изменился исходный файл '+url)
        if ext=='css':
            new=text+'\n'+patch
        else:
            new=text.replace('  const input =',patch+'  const input =')
            new=new.replace('box.open && !box.contains(e.target)','box.open && !trigger.contains(e.target) && !box.contains(e.target)')
            new=new.replace("box.querySelector('summary').focus();","(trigger.isConnected ? trigger : box.querySelector('summary')).focus();")
        planned.append((url,path,old,new.encode()))
    if planned:
        dest=Path(tempfile.mkdtemp(prefix='nav-search-',dir='/var/backups/azmednsk'))
        print('BACKUP='+str(dest),flush=True)
        applied=[]
        try:
            for url,path,old,new in planned:
                backup=dest/path.name
                shutil.copy2(path,backup)
                if old!=backup.read_bytes() or old!=path.read_bytes(): raise RuntimeError('Изменился '+url)
                replace(path,new)
                applied.append((path,old,new))
                if https(url)!=new: raise RuntimeError('HTTPS '+url)
        except BaseException:
            for path,old,new in reversed(applied):
                if path.read_bytes()==new: replace(path,old)
            raise
    print('NAV_SEARCH=PASS; POSITION=AFTER_PARENTS; UPDATED='+str(len(planned)))
if __name__=='__main__':
    with open('/var/lock/azmednsk-doctor-cards.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        run()
