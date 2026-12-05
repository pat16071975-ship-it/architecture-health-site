#!/usr/bin/env python3
"""AZ BAZE: read-only classification of blocked service projection days."""
import os
import pwd
import subprocess
from pathlib import Path

store_path=Path('/var/lib/az-ident007-az-v2/state/az-v2.sqlite3')
owner=store_path.stat()
account=pwd.getpwuid(owner.st_uid).pw_name
child=r'''
import ast,collections,json,sqlite3
from pathlib import Path
from contextlib import closing
import ident_az_reports as az
import ident_az_v2 as v2

tree=ast.parse(Path('/opt/az-baze-auth/ident_import.py').read_text(encoding='utf-8'))
names={}
for node in tree.body:
    if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
        key=node.targets[0].id
        if key in ('DENTISTS','STRUCTURE_DOCTORS','LAB_DOCTORS'):
            names[key]=ast.literal_eval(node.value)
if len(names)!=3: raise RuntimeError('PROVIDER_MAPPING_SOURCE')
mappings={'dent':dict(names['DENTISTS']),'structure':dict(names['STRUCTURE_DOCTORS']),'lab':dict(names['LAB_DOCTORS'])}
with closing(sqlite3.connect('file:/var/lib/az-baze/auth.db?mode=ro',uri=True)) as manual:
    manual.execute('PRAGMA query_only=ON')
    registry=manual.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provider_registry'").fetchone()
    if registry:
        for source,display,direction in manual.execute("SELECT source_name,display_name,direction FROM provider_registry WHERE direction<>'pending'"):
            for providers in mappings.values(): providers.pop(source,None)
            if direction in mappings: mappings[direction][source]=display
    store=v2.configured_store()
    if store is None: raise RuntimeError('V2_NOT_CONFIGURED')
    policy=v2.private_config(str(v2.DEFAULT_POLICY))
    with store.connect() as c:
        _,_,meta=az.merge_services(manual,c,store,policy,[],[],mappings,set())
        blocked=[r for r in meta['comparison_days'] if r['status']=='blocked']
        print('AUTOMATIC_DAYS='+str(len(meta['automatic_days'])))
        print('BLOCKED_DAYS='+str(len(blocked)))
        print('BLOCK_REASONS='+json.dumps(dict(collections.Counter(x.get('reason','UNKNOWN') for x in blocked)),ensure_ascii=False,sort_keys=True))
        missing=collections.Counter()
        examples={}
        sid=az.registered_stream(store,'service_lines_v1')
        for r in blocked:
            for x in az.snapshot_rows(c,sid,r['snapshot_id'],r['date']):
                provider=str(x['data'].get('provider_id',''))
                if provider and provider not in policy['provider_links']:
                    missing[provider]+=1
                    examples.setdefault(provider,r['date'])
        print('UNMAPPED_PROVIDER_IDS='+str(len(missing)))
        # Exact present-day provider names from the already applied, private
        # providers_v1 dictionary; no patient rows or guessed assignments.
        provider_sid=az.registered_stream(store,'providers_v1')
        dictionary=c.execute('SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?',
                             (provider_sid,)).fetchone()
        if dictionary is None: raise RuntimeError('PROVIDER_DICTIONARY_MISSING')
        current={}
        for external,raw in c.execute(
            'SELECT external_id,row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?',
            (provider_sid,dictionary[0])
        ):
            if external in missing:
                item=json.loads(raw)
                current[external]=item.get('data',{}).get('display_name')
        approved=az.approved_names(mappings,set())
        for provider,count in missing.most_common(20):
            current_name=current.get(provider)
            matches=approved.get(current_name,set()) if isinstance(current_name,str) else set()
            matches_display=sorted([direction+':'+display for direction,display in matches])
            print('UNMAPPED_PROVIDER_ID='+provider+'; LINES='+str(count)+
                  '; IDENT_NAME='+json.dumps(current_name,ensure_ascii=False)+
                  '; EXISTING_AZ_EXACT_MATCHES='+json.dumps(matches_display,ensure_ascii=False)+
                  '; EXAMPLE_DAY='+examples[provider])
        print('BLOCKED_DAY_REASONS='+','.join(r['date']+':'+r.get('reason','UNKNOWN') for r in blocked[:32]))
'''
p=subprocess.run(['/opt/az-baze-auth/venv/bin/python','-B','-c',child],
    cwd='/opt/az-baze-auth',user=owner.st_uid,group=owner.st_gid,
    extra_groups=os.getgrouplist(account,owner.st_gid),
    text=True,capture_output=True,timeout=60)
print(p.stdout,end='')
if p.returncode:
    code=p.stderr.splitlines()[-1].split(':')[0][:60] if p.stderr.strip() else 'CHILD_FAILURE'
    print('STOP=READONLY_STATUS; TYPE='+code)
else:
    print('READ_ONLY=YES; WRITES=NONE')
