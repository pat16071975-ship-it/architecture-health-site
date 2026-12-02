from pathlib import Path
import os
import shutil
import tempfile

page = Path("/var/www/azmednsk-preview/index.html")
source = page.read_bytes()
anchor = b'<style id="az-home-search-position">'
rule = b'\n.azh-home .brand:has(#az-site-search[open]){z-index:30}\n'
if source.count(anchor) != 1:
    raise SystemExit("STOP: unexpected homepage markup")
if anchor + rule in source:
    raise SystemExit("HOME_SEARCH_LAYER=ALREADY_APPLIED")
backup = Path(tempfile.mkdtemp(prefix="home-search-layer-", dir="/var/backups/azmednsk")) / page.name
shutil.copy2(page, backup)
updated = source.replace(anchor, anchor + rule)
with tempfile.NamedTemporaryFile(dir=page.parent, delete=False) as tmp:
    stage = Path(tmp.name)
try:
    stage.write_bytes(updated)
    shutil.copystat(page, stage)
    st = page.stat()
    os.chown(stage, st.st_uid, st.st_gid)
    if page.read_bytes() != source or backup.read_bytes() != source:
        raise SystemExit("STOP: homepage changed during preparation")
    os.replace(stage, page)
finally:
    stage.unlink(missing_ok=True)
print("BACKUP=" + str(backup))
print("HOME_SEARCH_LAYER=APPLIED")
