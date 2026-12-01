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
SPACE = r'(?:\s|&nbsp;|&#160;|&#8239;)+'
OLD = re.compile('Стоимость' + SPACE + '32' + SPACE + '990' + SPACE + r'рублей\.')
NEW = ('<span style="display:inline-flex;flex-wrap:wrap;gap:.35em 1em;align-items:baseline">'
       '<span>Обычная цена — 41&nbsp;990&nbsp;₽</span> '
       '<span style="color:#126a96">Акция в декабре 2026 года — 35&nbsp;000&nbsp;₽</span></span>')

NEW += ("<script>(function(){var now=Date.now();"
        "if(now<Date.parse('2026-12-01T00:00:00+07:00')||now>=Date.parse('2027-01-01T00:00:00+07:00'))"
        "document.currentScript.previousElementSibling.lastElementChild.hidden=true;})();</script>")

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
    if NEW in source and not OLD.search(source):
        print('ZOOM_PRICE=PASS; ALREADY_APPLIED')
        return
    if len(OLD.findall(source)) != 1 or NEW in source:
        raise SystemExit('STOP: исходная строка стоимости изменилась')
    after = OLD.sub(lambda m: NEW, source)
    backups.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix='zoom4-price-', dir=backups)) / 'index.html'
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
    print('ZOOM_PRICE=PASS; REGULAR=41990; DECEMBER_2026=35000; HTTPS_PAGES=1')

if __name__ == '__main__':
    main()
