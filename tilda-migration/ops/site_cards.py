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
    return subprocess.check_output(['curl','-fsS','--noproxy','*','--max-time','15',
        '--resolve','azmednsk.ru:443:127.0.0.1','https://azmednsk.ru'+route])

def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            info = path.stat()
            os.fchown(out.fileno(),info.st_uid,info.st_gid)
            shutil.copystat(path,tmp)
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)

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
            if len(links)!=1 or len(SUMMARY.findall(card))!=1:
                print('CHECK_CARD='+route+' '+re.sub('<[^>]+>',' ',card)[:110])
                return card
            link = links.pop()
            pic = photos.get(link)
            if not pic and page(link):
                pics = PHOTO.findall(page(link).read_text())
                if len(pics)==1:
                    pic = pics[0]
            if not pic:
                print('CHECK_PROFILE='+route+' '+link)
                return card
            files = set(re.findall(r'(?:src|data-az-src)="(/assets/[^"]+)"',pic))
            person = re.search(r'data-az-person="([^"]+)"',pic)
            if person:
                files.update(pools[person[1]])
            if not files:
                raise RuntimeError('No image: '+link)
            assets.update(files)
            counts[route] = counts.get(route,0)+1
            return SUMMARY.sub(lambda m:'<div class="az-fd-person"><div class="az-fd-photo">'+pic+'</div>'+m[0]+'</div>',card,count=1)
        result = CARD.sub(add,source)
        if route == TARGET and sum('az-fd-photo' in c for c in CARD.findall(result)) < 2:
            raise RuntimeError('Не найдены обе карточки на странице превентивной медицины')
        checked += 1
        outside = CARD.sub('', source)
        if not route.startswith('/team/') and PROFILE.search(outside):
            print('OTHER_PROFILE_LINKS='+route+' '+','.join(sorted(set(PROFILE.findall(outside)))))
        if not route.startswith('/team/'):
            visible = re.sub(r'<(script|style|figure)\b[^>]*>.*?</\1>', '',outside,flags=re.I|re.S)
            words = set(re.findall(r'[а-я-]+',unescape(re.sub(r'<[^>]+>', ' ',visible)).casefold().replace('ё','е')))
            names = sorted(words & surnames)
            if names and not PROFILE.search(outside):
                print('OTHER_NAMES='+route+' '+','.join(names))
        if result == source:
            continue
        if result.count('</head>') != 1:
            raise RuntimeError('head '+route)
        css = style.replace('#az-direction-doctors .az-fd-', '.az-service-doctor .az-fd-')
        head = ('' if BOOT.search(result) else bootstrap) + css
        result = result.replace('</head>',head+'</head>')
        if https(route)!=old:
            raise RuntimeError('Исходная HTTPS-страница отличается: '+route)
        changes[path] = (route,old,result.encode())
    for asset in sorted(assets):
        if not asset.startswith('/assets/') or https(asset)!=(ROOT/asset.lstrip('/')).read_bytes():
            raise RuntimeError('Недоступен портрет '+asset)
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
                shutil.copy2(path,dest)
                if dest.read_bytes()!=old or path.read_bytes()!=old:
                    raise RuntimeError('Страница изменилась: '+route)
                replace(path,new)
                applied.append(path)
                if https(route)!=new:
                    raise RuntimeError('HTTPS: '+route)
                print('UPDATED='+route+' CARDS='+str(counts[route]),flush=True)
        except BaseException:
            for path in reversed(applied):
                _,old,new = changes[path]
                if path.read_bytes()==new:
                    replace(path,old)
            raise
    print(f'DOCTOR_CARDS=PASS; PAGES_SCANNED={checked}; UPDATED={len(changes)}; PORTRAITS_ADDED={sum(counts.values())}')

if __name__=='__main__':
    with open('/var/lock/azmednsk-doctor-cards.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        main()
