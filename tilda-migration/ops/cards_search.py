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

ROOT = Path('/var/www/azmednsk-preview')
TARGET = '/uslugi/preventivnaya-medicina/'
REF = '/uslugi/functional_dentistry/'
CARD = re.compile(r'<article\b[^>]*\bclass="[^"]*\baz-service-doctor\b[^"]*"[^>]*>.*?</article>', re.S)
PROFILE = re.compile(r'href=["\'](/team/[\w-]+/?)["\']')
BOOT = re.compile(r'<script id="az-portrait-bootstrap-v3">.*?</script>', re.S)
SUMMARY = re.compile(r'<div class="az-doctor-summary">.*?</div>', re.S)
PHOTO = re.compile(r'<template data-az-portrait-template>\s*<img\b[^>]+>\s*</template>\s*<script>window.azRenderPortraitV3\(document.currentScript\);</script>\s*<noscript>\s*<img\b[^>]+>\s*</noscript>', re.S)

def page(route):
    base = ROOT / unquote(route).strip('/')
    candidates = (base / 'index.html', base, Path(str(base)+'.html'))
    for path in candidates:
        if path.is_file() and ROOT in path.resolve().parents and path.resolve() == path:
            return path
    return None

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

SEARCH_JS = "(() => {\n  const box = document.getElementById('az-site-search');\n  if (!box) return;\n  const input = box.querySelector('input'), list = box.querySelector('ul'), status = box.querySelector('[role=status]');\n  let data, pending;\n  const normalize = s => s.toLowerCase().replace(/ё/g, 'е').trim();\n  function draw() {\n    list.replaceChildren();\n    const words = normalize(input.value).split(/\\s+/);\n    status.textContent = '';\n    if (!words[0] || !data) return;\n    const matches = data.map(([url, name, body]) => {\n      const title = normalize(name), text = normalize(body);\n      const score = words.reduce((n,w) => n + (title.includes(w) ? 5 : 1),0);\n      return words.every(w => title.includes(w) || text.includes(w)) ? {url,name,score} : null;\n    }).filter(Boolean).sort((a,b) => b.score-a.score);\n    status.textContent = matches.length ? 'Найдено: '+matches.length : 'Ничего не найдено';\n    for (const {url,name} of matches.slice(0,12)) {\n      const li=document.createElement('li'), a=document.createElement('a');\n      a.href=url; a.textContent=name; li.append(a); list.append(li);\n    }\n  }\n  async function load() {\n    if (data) return;\n    try {\n      pending ||= fetch('/assets/az-search-index-dec2.json').then(r=>{\n        if (!r.ok) throw Error(); return r.json();\n      });\n      data=await pending; draw();\n    } catch { pending=null; status.textContent='Не удалось загрузить поиск. Попробуйте ещё раз.'; }\n  }\n  box.addEventListener('toggle',()=>{if(box.open){input.focus();load();}});\n  input.addEventListener('input',()=>{draw();if(!data)load();});\n  box.querySelector('form').addEventListener('submit',e=>{e.preventDefault();list.querySelector('a')?.focus();});\n  box.addEventListener('keydown',e=>{if(e.key==='Escape'){box.open=false;box.querySelector('summary').focus();}});\n  document.addEventListener('click',e=>{if(box.open && !box.contains(e.target))box.open=false;});\n})();\n"
SEARCH_CSS = '.az-search-wrap{max-width:1160px;margin:0 auto;padding:3px 16px;box-sizing:border-box;display:flex;justify-content:flex-end}\n#az-site-search{position:relative;font:inherit;color:#173c54}\n#az-site-search summary{cursor:pointer;list-style:none;padding:6px 10px;color:#196da4;font-size:15px;display:flex;gap:7px;align-items:center}\n#az-site-search summary::-webkit-details-marker{display:none}\n#az-site-search summary svg{width:17px;height:17px}\n#az-site-search form{position:absolute;z-index:1000;right:0;top:100%;margin:0;padding:14px;width:min(380px,calc(100vw - 32px));box-sizing:border-box;background:white;border:1px solid #bdd3e2;border-radius:8px;box-shadow:0 6px 22px #143b531a}\n#az-site-search input{box-sizing:border-box;width:100%;padding:10px;font:inherit;color:#173c54;background:#fff;border:1px solid #89acbf;border-radius:4px}\n#az-site-search ul{padding:0;margin:0;list-style:none;overflow:auto;max-height:min(45vh,340px)}\n#az-site-search li a{display:block;padding:8px 0;color:#166998}\n#az-site-search [role=status]{font-size:13px;margin-top:5px}\n'
SEARCH_HTML = '<div class="az-search-wrap"><details id="az-site-search"><summary><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/></svg>Поиск</summary><form role="search"><input type="search" aria-label="Поиск по сайту" placeholder="Услуга, врач или заболевание" autocomplete="off"><div role="status"></div><ul></ul></form></details></div>'
def plain(s):
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', s)).split())

def main():
    ref = page(REF).read_text()
    bootstrap = BOOT.search(ref)[0]
    pools = json.loads(re.search(r'const pools = (\{[^\n]+?\});',bootstrap)[1])
    style = next(x for x in re.findall(r'<style[^>]*>.*?</style>',ref,re.S) if '.az-fd-photo' in x)
    routes = {TARGET}
    for loc in ElementTree.parse(ROOT/'sitemap.xml').iterfind('.//{*}loc'):
        url = urlsplit(loc.text)
        if url.hostname in ('azmednsk.ru','www.azmednsk.ru'):
            routes.add(url.path)
    # Include public HTML outside the sitemap when it identifies its own canonical route.
    for path in ROOT.rglob('*.html'):
        if path.is_symlink() or path.resolve()!=path or path.stat().st_size>8_000_000: continue
        head=path.read_bytes()[:50000].decode(errors='ignore')
        for tag in re.findall(r'<link\b[^>]+>',head,re.I):
            if not re.search(r"""rel=["']canonical["']""",tag,re.I): continue
            href=re.search(r"""href=["']([^"']+)""",tag,re.I)
            if href:
                url=urlsplit(href[1])
                if url.hostname in ('azmednsk.ru','www.azmednsk.ru') and url.path.startswith('/') and not url.path.startswith('//') and page(url.path)==path: routes.add(url.path)
    photos = {}
    for card in CARD.findall(ref):
        photo = re.search(r'<div class="az-fd-photo">(.*?)</div>',card,re.S)
        if photo and PROFILE.search(card):
            photos[PROFILE.search(card)[1].rstrip('/')] = photo[1]
    surnames = set()
    for profile in (ROOT/'team').glob('*/index.html'):
        heading = re.search(r'<h1\b[^>]*>(.*?)</h1>',profile.read_text(),re.S|re.I)
        if heading:
            name = unescape(re.sub(r'<[^>]+>',' ',heading[1])).split()
            if len(name)==3:
                surnames.add(name[0].casefold().replace('ё','е'))
    for profile in (ROOT/'team').glob('*/index.html'):
        script=BOOT.search(profile.read_text())
        if script:
            local=json.loads(re.search(r'const pools = (\{[^\n]+?\});',script[0])[1])
            for key,urls in local.items():
                pools.setdefault(key,urls)
    bootstrap=re.sub(r'const pools = \{[^\n]+?\};',lambda _: 'const pools = '+json.dumps(pools)+';',bootstrap)
    bootstrap=bootstrap.replace('az-portrait-bootstrap-v3','az-cards-portrait-dec2').replace('azRenderPortraitV3','azCardsPortraitDec2')
    index=[]
    assets = set()
    changes = {}
    visited = set()
    checked = 0
    counts = {}
    for route in sorted(routes):
        path = page(route)
        if path is None:
            print('CHECK_ROUTE='+route)
            continue
        if path in visited:
            continue
        visited.add(path)
        old = path.read_bytes()
        source = old.decode()
        def add(match):
            card = match[0]
            if re.search(r'<(?:img|picture)\b',card):
                return card
            links = {x.rstrip('/') for x in PROFILE.findall(card)}
            if len(links)!=1:
                print('CHECK_CARD='+route)
                return card
            link = links.pop()
            pic = portrait(link)
            if not pic or len(SUMMARY.findall(card))!=1:
                print('CHECK_CARD='+route+' '+link)
                return card
            counts[route]=counts.get(route,0)+1
            return SUMMARY.sub(lambda m:'<div class="az-fd-person"><div class="az-fd-photo">'+pic+'</div>'+m[0]+'</div>',card,count=1)
        def portrait(link):
            pic = photos.get(link)
            if not pic and page(link):
                pics = PHOTO.findall(page(link).read_text())
                if len(pics)==1:
                    pic = pics[0]
            if not pic:
                print('CHECK_PROFILE='+route+' '+link)
                return None
            files = set(re.findall(r'(?:src|data-az-src)="(/assets/[^"]+)"',pic))
            person = re.search(r'data-az-person="([^"]+)"',pic)
            if person:
                if person[1] in pools:
                    files.update(pools[person[1]])
                else:
                    fallback=re.search(r'<noscript>(<img[^>]+>)</noscript>',pic)
                    if not fallback: raise RuntimeError('Нет портрета в профиле '+link)
                    pic=fallback[1]
            if not files:
                raise RuntimeError('No image: '+link)
            assets.update(files)
            return pic.replace('azRenderPortraitV3','azCardsPortraitDec2')
        result = CARD.sub(add,source)
        if route.startswith('/marshruty/'):
            def route_card(m):
                pic=portrait(m[2].rstrip('/'))
                if not pic: return m[0]
                counts[route]=counts.get(route,0)+1
                return m[1]+'<span class="az-fd-person"><span class="az-fd-photo">'+pic+'</span><span>'+m[3]+'</span></span></a>'
            result=re.sub(r'(<a href="(/team/[\w-]+/?)">)([^<>]+)</a>',route_card,result)
        if route == TARGET and sum('az-fd-photo' in c for c in CARD.findall(result)) < 2:
            raise RuntimeError('Не найдены обе карточки на странице превентивной медицины')
        checked += 1
        outside = CARD.sub('', source)
        if not route.startswith('/team/'):
            outside=CARD.sub('',result)
            names=set(re.findall(r'[а-я-]+',plain(re.sub(r'<(script|style)\b[^>]*>.*?</\1>','',outside,flags=re.S|re.I)).casefold().replace('ё','е'))) & surnames
            alts=' '.join(re.findall(r'<img\b[^>]*\balt="([^"]*)"',outside,re.I)).casefold().replace('ё','е')
            missing=sorted(n for n in names if n not in alts)
            if missing: print('REVIEW_NAMES='+route+' '+','.join(missing))
        if counts.get(route):
            css=style.replace('#az-direction-doctors .az-fd-', '.az-fd-')
            result=result.replace('</head>',bootstrap+css+'</head>',1)
        title=re.search(r'<h1\b[^>]*>(.*?)</h1>',source,re.S|re.I) or re.search(r'<title>(.*?)</title>',source,re.S|re.I)
        main=re.search(r'<main\b[^>]*>(.*?)</main>',source,re.S|re.I)
        if title and not re.search(r'<meta[^>]+(?:noindex|content="none")',source,re.I):
            body=re.sub(r'<(script|style|nav|footer)\b[^>]*>.*?</\1>',' ', main[1] if main else '',flags=re.I|re.S)
            index.append([route,plain(title[1]),plain(body)[:15000]])
        if 'id="az-site-search"' not in result:
            top=re.search(r'<main\b',result,re.I) or re.search(r'</header>',result,re.I)
            if top: pos=top.start() if top[0].lower().startswith('<main') else top.end()
            else:
                body=re.search(r'<body\b[^>]*>',result,re.I)
                if not body: raise RuntimeError('Нет body: '+route)
                pos=body.end()
            result=result[:pos]+SEARCH_HTML+result[pos:]
            result=result.replace('</head>','<link rel="stylesheet" href="/assets/az-search-dec2.css"><script defer src="/assets/az-search-dec2.js"></script></head>',1)
        if result != source:
            if '</head>' not in source or https(route)!=old:
                raise RuntimeError('Страница отличается: '+route)
            changes[path]=(route,old,result.encode())
    for asset in sorted(assets):
        if not asset.startswith('/assets/') or https(asset)!=(ROOT/asset.lstrip('/')).read_bytes():
            raise RuntimeError('Недоступен портрет '+asset)
    resources={}
    for name,payload in [('az-search-dec2.js',SEARCH_JS),('az-search-dec2.css',SEARCH_CSS),('az-search-index-dec2.json',json.dumps(index,ensure_ascii=False,separators=(',',':')))]:
        path=ROOT/'assets'/name
        old=path.read_bytes() if path.exists() else None
        new=payload.encode()
        if old!=new:
            resources[path]=('/assets/'+name,old,new)
    changes={**resources,**changes}
    applied = []
    if changes:
        parent = Path('/var/backups/azmednsk')
        parent.mkdir(parents=True,exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix='site-doctor-cards-',dir=parent))
        print('BACKUP='+str(backup),flush=True)
        try:
            for path,(route,old,new) in changes.items():
                dest = backup/path.relative_to(ROOT)
                dest.parent.mkdir(parents=True,exist_ok=True)
                if old is not None: shutil.copy2(path,dest)
                if (path.read_bytes() if path.exists() else None)!=old or (old is not None and dest.read_bytes()!=old):
                    raise RuntimeError('Страница изменилась: '+route)
                replace(path,new)
                applied.append(path)
                if https(route)!=new:
                    raise RuntimeError('HTTPS: '+route)
                print('UPDATED='+route+' CARDS='+str(counts.get(route,0)),flush=True)
        except BaseException:
            for path in reversed(applied):
                _,old,new = changes[path]
                if path.read_bytes()==new:
                    if old is None: path.unlink()
                    else: replace(path,old)
            raise
    print(f'SEARCH_AND_CARDS=PASS; PAGES_SCANNED={checked}; UPDATED={len(changes)}; PORTRAITS_ADDED={sum(counts.values())}')

if __name__=='__main__':
    with open('/var/lock/azmednsk-doctor-cards.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        main()
