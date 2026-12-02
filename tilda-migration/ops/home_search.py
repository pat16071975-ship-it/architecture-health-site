from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import fcntl

ROOT = Path('/var/www/azmednsk-preview')
SCRIPT = '/assets/az-search-dec2.js'
MARK = 'id="az-home-search-position"'
STYLE = '''<style id="az-home-search-position">
.brand-audience>.az-search-wrap{position:absolute;inset:100% 0 auto;display:flex;justify-content:center;max-width:none;padding:0;margin:0;color:inherit;z-index:20}
.brand-audience #az-site-search,.brand-audience #az-site-search summary{color:inherit;font:inherit}
.brand-audience #az-site-search summary{padding:3px 6px;justify-content:center}
.brand-audience #az-site-search form{color:#173c54;text-align:left;font-weight:400}
@media(max-width:700px){.brand-audience>.az-search-wrap{position:relative;inset:auto}.brand-audience #az-site-search form{position:fixed;left:12px;right:12px;top:auto;width:auto}}
</style>'''
def transform(src, js):
    pattern=r'<div class="az-search-wrap">\s*<details id="az-site-search">.*?</details>\s*</div>'
    blocks=re.findall(pattern,src,re.S)
    label=r'(<div class="brand-audience">\s*Для взрослых и детей\s*)(</div>)'
    if len(blocks)!=1 or len(re.findall(label,src))!=1 or src.count('src="'+SCRIPT+'"')!=1:
        raise RuntimeError('Разметка главной изменилась')
    src=src.replace(blocks[0],'',1)
    src=re.sub(label,lambda m:m[1]+blocks[0]+m[2],src,count=1)
    src=src.replace('</head>',STYLE+'</head>',1).replace('src="'+SCRIPT+'"','src="'+SCRIPT+'?v=home-audience-1"')
    anchor='function place() {'
    guard="if (box.closest('.brand-audience')) return true;"
    if js.count(anchor)!=1 or MARK not in src: raise RuntimeError('Не найден шаблон поиска')
    if guard not in js: js=js.replace(anchor,anchor+'\n    '+guard)
    return src,js

def fetch(url):
    return subprocess.check_output(['curl','-fsS','--noproxy','*','--max-time','20','--resolve','azmednsk.ru:443:127.0.0.1','https://azmednsk.ru'+url])

def write(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        try:
            f.write(data); f.flush()
            info=path.stat()
            os.fchown(f.fileno(),info.st_uid,info.st_gid)
            shutil.copystat(path,temp)
            os.replace(temp,path)
        finally:
            temp.unlink(missing_ok=True)

def main():
    urls=[SCRIPT,'/']
    paths=[ROOT/SCRIPT.lstrip('/'),ROOT/'index.html']
    old=[path.read_bytes() for path in paths]
    if [fetch(url) for url in urls]!=old: raise RuntimeError('Исходные файлы и HTTPS расходятся')
    if MARK in old[1].decode():
        print('HOME_SEARCH=PASS; ALREADY_APPLIED');return
    html,js=transform(old[1].decode(),old[0].decode())
    new=[js.encode(),html.encode()]
    backup=Path(tempfile.mkdtemp(prefix='home-search-',dir='/var/backups/azmednsk'))
    print('BACKUP='+str(backup),flush=True)
    applied=[]
    try:
        for i,path in enumerate(paths):
            shutil.copy2(path,backup/path.name)
            if (backup/path.name).read_bytes()!=old[i] or path.read_bytes()!=old[i]: raise RuntimeError('Исходный файл изменился')
            write(path,new[i]);applied.append(i)
            if fetch(urls[i])!=new[i]:raise RuntimeError('Ошибка проверки HTTPS')
    except BaseException:
        for i in reversed(applied):
            if paths[i].read_bytes()==new[i]:write(paths[i],old[i])
        raise
    print('HOME_SEARCH=PASS; POSITION=BELOW_AUDIENCE')
if __name__=='__main__':
    with open('/var/lock/azmednsk-doctor-cards.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);main()
