import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path('/var/www/azmednsk-preview')
ROUTE = '/uslugi/hygiene_prevention/otbelivanie_zoom4/'
PAGE = ROOT / ROUTE.strip('/') / 'index.html'
URL = 'https://azmednsk.ru' + ROUTE
PROFILE = '/team/besedina-maria/'
OLD = re.compile(r'<img\b[^>]*\bsrc=["\']/assets/4b93bcbbe2b11ce7a646\.png["\'][^>]*>', re.I)
MARKER = 'id="az-zoom4-besedina"'

def updated_page(source, profile):
    def one(pattern, text):
        matches = re.findall(pattern, text, re.S)
        if len(matches) != 1:
            raise SystemExit('STOP: разметка портрета изменилась')
        return matches[0]
    bootstrap = one(r'<script id="az-portrait-bootstrap-v3">.*?</script>', profile)
    portrait = one(r'<template data-az-portrait-template>\s*<img[^>]*data-az-person="besedina"[^>]*>\s*</template>\s*<script>window\.azRenderPortraitV3\(document\.currentScript\);</script>\s*<noscript>.*?</noscript>', profile)
    if not OLD.search(source) and MARKER in source:
        return source
    if len(OLD.findall(source)) != 1 or MARKER in source:
        raise SystemExit('STOP: исходное фото не найдено однозначно')
    if 'id="az-portrait-bootstrap-v3"' not in source:
        if source.count('</head>') != 1:
            raise SystemExit('STOP: head')
        source = source.replace('</head>', bootstrap + '</head>')
    caption = ('<figcaption style="margin-top:.5em"><a href="'+PROFILE+'">'
               'Беседина Мария Юрьевна</a><br>Стоматолог-терапевт, эндодонтист</figcaption>')
    return OLD.sub(lambda m: portrait + caption.replace('<figcaption ', '<figcaption '+MARKER+' '), source)

def read_https():
    return subprocess.check_output(['curl', '-fsS', '--max-time', '20', '--noproxy', '*',
        '--resolve', 'azmednsk.ru:443:127.0.0.1', URL]).decode()

def install(data):
    with tempfile.NamedTemporaryFile(dir=PAGE.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            st = PAGE.stat()
            os.fchown(out.fileno(), st.st_uid, st.st_gid)
            os.fchmod(out.fileno(), st.st_mode & 0o7777)
            os.replace(temp, PAGE)
        finally:
            temp.unlink(missing_ok=True)

def main(backups=Path('/var/backups/azmednsk')):
    before = PAGE.read_bytes()
    source = before.decode()
    if read_https() != source:
        raise SystemExit('STOP: содержимое страницы по HTTPS отличается от файла')
    profile = (ROOT / PROFILE.strip('/') / 'index.html').read_text()
    after = updated_page(source, profile)
    for name in ('besedina-1.webp', 'besedina-2.webp'):
        asset = '/assets/portraits-20261114-v1/' + name
        if asset not in profile or not (ROOT / asset.lstrip('/')).is_file():
            raise SystemExit('STOP: отсутствует портрет ' + name)
    if after == source:
        print('ZOOM_PORTRAIT=PASS; ALREADY_APPLIED')
        return
    backups.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix='zoom4-portrait-', dir=backups)) / 'index.html'
    shutil.copy2(PAGE, backup)
    if PAGE.read_bytes() != before or backup.read_bytes() != before:
        raise SystemExit('STOP: файл изменился во время подготовки')
    print('BACKUP=' + str(backup), flush=True)
    install(after.encode())
    try:
        if read_https() != after:
            raise RuntimeError('HTTPS verification failed')
    except BaseException:
        if PAGE.read_bytes() == after.encode():
            install(before)
            print('ROLLBACK=RESTORED')
        raise
    print('ZOOM_PORTRAIT=PASS; DOCTOR=BESEDINA; HTTPS_PAGES=1')

if __name__ == '__main__':
    main()
