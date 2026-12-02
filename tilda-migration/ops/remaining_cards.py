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

PAGES = """craniodontic hygiene_prevention khirurgiya khirurgiya/implantaciya lechenie-zubov lechenie-zubov/esteticheskaya_restavraciya lechenie-zubov/karies lechenie-zubov/kista lechenie-zubov/periodontit lechenie-zubov/pulpit lechenie-zubov/udalenie_zubnogo_kamnya lechenie-zubov/zuby-mudrosti miofascialnyy-massazh neyropsihologia ortopedicheskie-stelki prosthetics prosthetics/koronki prosthetics/koronki/keramicheskie prosthetics/koronki/kompozitnye prosthetics/mostovidnyy-protez prosthetics/viniry terapia""".split()
FAQ='/otvety-na-voprosy/'
MASSAGE='/uslugi/miofascialnaya-terapia/'
MARK='id="az-related-portraits-dec2"'
CSS='<style '+MARK+'''>
.az-related-person{display:inline-grid!important;grid-template-columns:clamp(84px,11vw,136px) minmax(0,1fr);align-items:center;gap:16px;max-width:100%;vertical-align:middle}
.az-related-photo{display:block;width:100%;aspect-ratio:3/4;overflow:hidden;border-radius:8px}
.az-related-photo img{display:block;width:100%;height:100%;object-fit:cover;object-position:center 25%}
</style>'''
def run():
    pictures={}
    for route in [REF,'/osteopaty/',TARGET]:
        for card in CARD.findall(page(route).read_text()):
            link=PROFILE.search(card)
            pic=re.search(r'<div class="az-fd-photo">(.*?)</div>',card,re.S)
            if link and pic:
                pictures[link[1].strip('/')]=pic[1].replace('window.azRenderPortraitV3','window.azCardsPortraitDec2')
    mam='team/mamontova-lubava'
    tags=re.findall(r'<img\b[^>]*>',page('/'+mam+'/').read_text())
    match=[tag for tag in tags if '4ab8539d240e65119fbc.jpg' in tag and 'Мамонтова' in tag]
    if len(match)<1: raise RuntimeError('Не найден портрет Мамонтовой в её профиле')
    pictures[mam]=match[0].replace('loading="eager"','loading="lazy"')
    bootstrap=re.search(r'<script id="az-cards-portrait-dec2">.*?</script>',page(TARGET).read_text(),re.S)[0]
    pools=json.loads(re.search(r'const pools = (\{[^\n]+?\});',bootstrap)[1])
    changes=[]
    assets=set()
    def photo(link):
        pic=pictures[link.strip('/')]
        key=re.search(r'data-az-person="([^"]+)"',pic)
        if key and '<template' in pic: assets.update(pools[key[1]])
        assets.update(re.findall(r'(?:src|data-az-src)=["\'](/assets/[^"\']+)["\']',pic))
        for value in re.findall(r'srcset="([^"]+)"',pic):
            assets.update(entry.strip().split()[0] for entry in value.split(','))
        return '<span class="az-related-photo">'+pic+'</span>'
    for route in ['/uslugi/'+part+'/' for part in PAGES]+[FAQ,MASSAGE]:
        path=page(route)
        old=path.read_bytes()
        src=old.decode()
        if 'id="az-site-search"' not in src or https(route)!=old:
            raise RuntimeError('Страница изменилась: '+route)
        if MARK in src: continue
        if route==MASSAGE:
            def patch_card(m):
                card=m[0]
                if mam not in card or '<img' in card: return card
                return SUMMARY.sub(lambda part:'<div class="az-related-person">'+photo(mam)+part[0]+'</div>',card,count=1)
            new=CARD.sub(patch_card,src)
        elif route==FAQ:
            pattern=r'(<div class="faq-next">\s*)(<p>Приём ведёт Назыров[^<]*</p>)'
            new=re.sub(pattern,lambda m:m[1]+'<div class="az-related-person">'+photo('team/nazirov-uktamjon')+m[2]+'</div>',src)
        else:
            def patch_section(m):
                def patch_link(a):
                    return '<li><a class="az-related-person" href="'+a[1]+'">'+photo(a[1])+'<span>'+a[2]+'</span></a></li>'
                return re.sub(r'<li>\s*<a href="(/team/[\w-]+/?)">([^<>]+)</a>\s*</li>',patch_link,m[0])
            new=re.sub(r'<section\b[^>]*class="[^"]*az-direction-links[^"]*"[^>]*>.*?</section>',patch_section,src,flags=re.S)
        count=new.count('<span class="az-related-photo">')-src.count('<span class="az-related-photo">')
        expected=2 if route.startswith('/uslugi/lechenie-zubov/') else 1
        if count!=expected: raise RuntimeError('Проверка количества карточек: '+route+' '+str(count))
        includes=CSS
        if 'window.azCardsPortraitDec2(document.currentScript)' in new and 'id="az-cards-portrait-dec2"' not in src: includes+=bootstrap
        new=new.replace('</head>',includes+'</head>',1)
        if MARK not in new: raise RuntimeError('Нет head: '+route)
        changes.append((path,route,old,new.encode(),count))
    for url in sorted(assets):
        if not url.startswith('/assets/') or https(url)!=(ROOT/url.lstrip('/')).read_bytes(): raise RuntimeError('Фото '+url)
    if changes:
        dest=Path(tempfile.mkdtemp(prefix='related-portraits-',dir='/var/backups/azmednsk'))
        print('BACKUP='+str(dest),flush=True)
        applied=[]
        try:
            for path,route,old,new,count in changes:
                copy=dest/path.relative_to(ROOT)
                copy.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(path,copy)
                if old!=copy.read_bytes() or old!=path.read_bytes(): raise RuntimeError('Изменился файл: '+route)
                replace(path,new)
                applied.append((path,old,new))
                if https(route)!=new: raise RuntimeError('HTTPS '+route)
                print('UPDATED='+route+' CARDS='+str(count),flush=True)
        except BaseException:
            for path,old,new in reversed(applied):
                if path.read_bytes()==new: replace(path,old)
            raise
    print('RELATED_PORTRAITS=PASS; PAGES='+str(len(changes))+'; CARDS='+str(sum(x[-1] for x in changes)))
if __name__=='__main__':
    with open('/var/lock/azmednsk-doctor-cards.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        run()
