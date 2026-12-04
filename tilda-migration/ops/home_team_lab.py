import os
import fcntl
import re
import shutil
import tempfile
from pathlib import Path

STYLE = """<style id="az-home-team-fit">
.az-team-demo .az-mini .az-person img {
  display:block; width:100%; height:auto !important; min-height:0;
  aspect-ratio:3/4 !important; object-fit:contain !important; object-position:center; flex:none;
  background:#f3f7fa;
}
.azh-home .more a[href="/lab/"] {white-space:normal; overflow-wrap:anywhere;}
</style>"""

def update(html):
    if STYLE in html:
        return html
    if 'az-team-demo' not in html or 'az-person' not in html or html.count('</head>') != 1:
        raise ValueError('Unexpected homepage')
    def rename(match):
        tag = re.sub(r'aria-label="[^"]*"', 'aria-label="Зуботехническая лаборатория (ЗТЛ)"', match[1])
        return tag + 'ЗТЛ · Лаборатория</a>'
    html, count = re.subn(r'(<a\b[^>]*href="/lab/"[^>]*>)\s*Лаборатория\s*</a>', rename, html)
    if count != 1:
        raise ValueError('Unexpected lab link')
    html = re.sub(r'(<h3\b[^>]*>)\s*Своя лаборатория\s*</h3>',
                  r'\1<a href="/lab/">Своя лаборатория (ЗТЛ) ↗</a></h3>', html, count=1)
    return html.replace('</head>', STYLE + '\n</head>')

def install(root, backups):
    page = root / 'index.html'
    if page.resolve() != page:
        raise ValueError('Unexpected path')
    old = page.read_bytes()
    new = update(old.decode()).encode()
    if new == old:
        print('HOME_TEAM_LAB=ALREADY_APPLIED')
        return
    backup = Path(tempfile.mkdtemp(prefix='home-team-lab-', dir=backups)) / page.name
    shutil.copy2(page, backup)
    print('BACKUP=' + str(backup), flush=True)
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        stage = Path(tmp.name)
    try:
        stage.write_bytes(new)
        st = page.stat()
        os.chown(stage, st.st_uid, st.st_gid)
        shutil.copymode(page, stage)
        if stage.read_bytes() != new or backup.read_bytes() != old or page.read_bytes() != old:
            raise RuntimeError('File verification failed')
        os.replace(stage, page)
    finally:
        stage.unlink(missing_ok=True)
    print('HOME_TEAM_LAB=APPLIED')

if __name__ == '__main__':
    root = Path('/var/www/azmednsk-preview')
    lock = os.open(root, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    install(root, '/var/backups/azmednsk')
