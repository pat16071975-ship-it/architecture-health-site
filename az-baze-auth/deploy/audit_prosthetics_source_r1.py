"""Read-only inventory of historical order-level production costs in AZ BAZE ZTL."""
import json, os, sqlite3, sys
from pathlib import Path
from collections import Counter, defaultdict
from datetime import date

def emit(key,obj):
    print(key+'='+json.dumps(obj,ensure_ascii=False,sort_keys=True),flush=True)

def valid_date(v):
    try:
        return bool(v) and date.fromisoformat(v).isoformat()==v
    except (ValueError,TypeError):
        return False

def audit(c):
    c.execute('PRAGMA query_only=ON')
    c.execute('BEGIN')
    try:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'ztl_orders','ztl_names','ztl_production','ztl_moves','ztl_cards','ztl_labor_splits'}
        if not required<=tables:
            emit('ZTL_SCHEMA_INCOMPLETE',sorted(required-tables))
            return False
        emit('ZTL_TABLE_COUNTS',{t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in sorted(required)})
        movements=defaultdict(dict)
        for r in c.execute("SELECT ref_id,item_id,SUM(qty),SUM(value) FROM ztl_moves WHERE kind IN ('order','order_reverse') GROUP BY ref_id,item_id"):
            movements[r[0]][r[1]]=(r[2],r[3])
        monthly=defaultdict(Counter)
        completion=defaultdict(Counter)
        doctors=defaultdict(set)
        issues=Counter()
        orders=0
        for o in c.execute("""SELECT o.id,o.invoice_date,o.scope,o.doctor_id,n.id valid_doctor,
                    p.order_id,p.pieces,p.recipe,p.card_version,p.technician_fee,p.completed_on,
                    l.total labor_total
                    FROM ztl_orders o
                    LEFT JOIN ztl_names n ON n.id=o.doctor_id AND n.kind='doctor'
                    LEFT JOIN ztl_production p ON p.order_id=o.id
                    LEFT JOIN ztl_labor_splits l ON l.order_id=o.id
                    WHERE o.invoice_date LIKE '2026-%' OR p.completed_on LIKE '2026-%'"""):
            if not valid_date(o['invoice_date']):
                issues['invalid_invoice_date']+=1; continue
            orders+=1
            q=monthly[o['invoice_date'][:7]]
            q[o['scope']+'_orders']+=1
            if o['scope']!='internal':continue
            if o['valid_doctor'] is None:
                issues['no_doctor']+=1;continue
            q['doctor_linked']+=1
            if o['order_id'] is None:
                issues['no_production_record']+=1;continue
            q['production_record']+=1
            if not o['card_version'] or not o['pieces'] or o['technician_fee'] is None or o['technician_fee']<0:
                issues['legacy_or_missing_cost_snapshot']+=1;continue
            q['cost_snapshot']+=1
            if not valid_date(o['completed_on']) or o['completed_on']<o['invoice_date']:
                issues['missing_or_invalid_completion_date']+=1;continue
            q['completed_with_snapshot']+=1
            try:
                recipe=json.loads(o['recipe'])
                if not isinstance(recipe,list):raise ValueError()
                expected=defaultdict(int)
                for part in recipe:
                    i,n=part['item_id'],part['qty']
                    if type(i)!=int or type(n)!=int or n<=0:raise ValueError()
                    expected[i]+=n*o['pieces']
            except (TypeError,KeyError,ValueError):
                issues['invalid_recipe']+=1;continue
            moves=movements[o['id']]
            actual={i:-v[0] for i,v in moves.items() if v[0]}
            if actual!=dict(expected) or any(v[0]>0 or v[1]>0 or (v[0]==0 and v[1]!=0) for v in moves.values()):
                issues['materials_not_reconciled']+=1;continue
            material_cost=-sum(v[1] for v in moves.values())
            labor_cost=o['technician_fee']*o['pieces']
            if o['labor_total'] is not None and o['labor_total']!=labor_cost:
                issues['labor_total_conflict']+=1;continue
            q['source_supported_order_cost']+=1
            m=o['completed_on'][:7]
            if m.startswith('2026-'):
                completion[m]['orders']+=1
                completion[m]['materials_kopecks']+=material_cost
                completion[m]['technician_fee_kopecks']+=labor_cost
                completion[m]['order_cost_kopecks']+=material_cost+labor_cost
                doctors[m].add(o['valid_doctor'])
        for m,r in sorted(monthly.items()):emit('ZTL_ORDER_INVOICE_MONTH',dict(month=m,**r))
        for m,r in sorted(completion.items()):emit('ZTL_COMPLETION_MONTH_PREVIEW',dict(month=m,doctors=len(doctors[m]),**r))
        emit('ZTL_REMAINING_SOURCE_ISSUES',dict(issues))
        emit('AZ_ZTL_PROSTHETICS_SOURCE_AUDIT_R1',dict(status='PASS',orders=orders,
            candidate_cost_orders=sum(x['orders'] for x in completion.values()),no_allocations_written=True,
            patient_data_not_printed=True,financial_algorithms_unchanged=True,read_only=True))
        return True
    finally:
        c.rollback()

if __name__=='__main__':
    if os.uname().nodename.split('.')[0]!='vdska' or os.geteuid()==0:
        raise SystemExit('STOP=WRONG_RUNTIME')
    path=Path(os.environ.get('AZBAZE_DB','/var/lib/az-baze/auth.db')).resolve(strict=True)
    if Path(str(path)+'-wal').exists() and not Path(str(path)+'-shm').exists():
        raise SystemExit('STOP=SQLITE_SHM_MISSING')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=5) as conn:
        conn.row_factory=sqlite3.Row
        if not audit(conn):sys.exit(1)
