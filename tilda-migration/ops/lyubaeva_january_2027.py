from pathlib import Path
import re
import fcntl
import os
import shutil
import tempfile

ROOT = Path('/var/www/azmednsk-preview')
BACKUPS = Path('/var/backups/azmednsk')
PROFILE = 'team/lubaeva-alena/index.html'
OLD_TAG = '<script defer src="/assets/az-lyubaeva-offer-v1.js"></script>'
ASSET = 'assets/az-lyubaeva-offer-jan2027.js'
TAG = f'<script defer src="/{ASSET}"></script>'
JS = r"""(() => {
  const until = Date.parse("2027-02-01T00:00:00+07:00");
  const profile = document.getElementById("az-lyubaeva-offer-20261115");
  const restore = [];
  function expire() {
    if (Date.now() < until) return;
    if (profile && profile.textContent.includes("До 31 января 2027 года включительно")) {
      profile.textContent = "Первичный приём — 4 500 ₽";
    }
    restore.splice(0).forEach(reset => reset());
  }
  if (Date.now() >= until) return expire();

  const seen = new Set();
  for (const link of document.querySelectorAll('a[href*="/team/lubaeva-alena"]')) {
    if (!/^\/team\/lubaeva-alena\/?$/.test(link.pathname)) continue;
    const card = link.closest("article") || link;
    if (seen.has(card)) continue;
    seen.add(card);
    const price = card.querySelector(".az-doctor-price, .price");
    const offer = document.createElement("span");
    offer.style.cssText = "display:block;margin:6px 0;color:#12669e;font-size:14px;line-height:1.45;font-weight:500;white-space:normal";
    if (price) {
      const amount = price.querySelector("strong");
      if (!amount || !/^4\s*500\s*₽$/.test(amount.textContent.trim()) ||
          !/первичн/i.test(price.textContent)) continue;
      const regular = amount.textContent;
      amount.textContent = "2 000 ₽";
      restore.push(() => { amount.textContent = regular; });
      offer.innerHTML = '<s style="white-space:nowrap">4 500 ₽</s> · Акция до 31 января 2027 года включительно';
      price.after(offer);
    } else {
      offer.innerHTML = 'Первичный приём · <b style="white-space:nowrap">2 000 ₽</b><br>Акция до 31 января 2027 года включительно';
      const role = card.querySelector(".az-mini-role, .copy small");
      const name = link.querySelector(".az-fd-person > span:last-child, .az-related-photo + span");
      if (role) role.after(offer);
      else if (name) name.append(offer);
      else if (card.querySelector("h3") && /Любаева/.test(card.querySelector("h3").textContent)) link.before(offer);
      else continue;
    }
    restore.push(() => offer.remove());
  }
  function schedule() {
    const remaining = until - Date.now();
    if (remaining <= 0) expire();
    else setTimeout(schedule, Math.min(remaining, 86400000));
  }
  schedule();
  window.addEventListener("pageshow", expire);
})();
"""

def install(root, backups):
    profile = (root / PROFILE).read_text()
    if not all(token in profile for token in ('az-lyubaeva-offer-20261115', '2 000 ₽')):
        raise SystemExit('STOP: check profile offer')
    changes = {}
    asset = root / ASSET
    if asset.exists():
        if asset.read_bytes() != JS.encode():
            raise SystemExit('STOP: conflicting asset')
    else:
        changes[asset] = (None, JS.encode())
    pages = []
    for page in sorted(root.rglob('index.html')):
        path = page.relative_to(root).as_posix()
        if path not in ('index.html', 'team/index.html', PROFILE) and not path.startswith(('uslugi/', 'marshruty/', 'chto-my-lechim/', 'kompleks-uslugi/')):
            continue
        raw = page.read_bytes()
        html = raw.decode()
        if path != PROFILE and '/team/lubaeva-alena' not in html:
            continue
        pages.append(path)
        if path == PROFILE:
            offer = re.compile(r'(id=["\']az-lyubaeva-offer-20261115["\'][^<]*(?:(?!</section>).){0,1500}?До )(?:1 января 2027 года|31 января 2027 года включительно)(?=<)', re.S)
            html, count = offer.subn(r'\g<1>31 января 2027 года включительно', html, count=1)
            if count != 1:
                raise SystemExit('STOP: unexpected profile offer')
        html = html.replace(OLD_TAG, '')
        if TAG in html:
            if html.encode() != raw:
                changes[page] = (raw, html.encode())
            continue
        end = html.lower().rfind('</head>')
        if end < 0:
            raise SystemExit('STOP: ' + path)
        changes[page] = (raw, (html[:end] + TAG + html[end:]).encode())
    if 'uslugi/preventivnaya-medicina/index.html' not in pages:
        raise SystemExit('STOP: missing target card')
    if not changes:
        print('LYUBAEVA_JANUARY=ALREADY_APPLIED')
        return
    backup = Path(tempfile.mkdtemp(prefix='lyubaeva-offer-', dir=backups))
    print('BACKUP=' + str(backup), flush=True)
    applied = []
    def replace(path, data):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            stage = Path(tmp.name)
        try:
            stage.write_bytes(data)
            if path.exists():
                stat = path.stat()
                os.chown(stage, stat.st_uid, stat.st_gid)
                shutil.copymode(path, stage)
            else:
                stage.chmod(0o644)
            os.replace(stage, path)
        finally:
            stage.unlink(missing_ok=True)
    try:
        for path, (old, new) in changes.items():
            if path.resolve() != path or (path.read_bytes() if path.exists() else None) != old:
                raise RuntimeError(str(path))
            if old is not None:
                dest = backup / path.relative_to(root)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest)
            replace(path, new)
            applied.append(path)
            if path.read_bytes() != new:
                raise RuntimeError(str(path))
    except BaseException:
        for path in reversed(applied):
            old, new = changes[path]
            if path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    replace(path, old)
        raise
    print('LYUBAEVA_JANUARY=APPLIED; PAGES=' + str(len(pages)))

if __name__ == '__main__':
    lock = os.open(ROOT, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    install(ROOT, BACKUPS)
