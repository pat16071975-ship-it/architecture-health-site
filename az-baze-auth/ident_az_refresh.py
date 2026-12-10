"""AZ manual financial refresh v1.

Only a bounded current-month request. An independent control record in the
existing AZ auth database; no changes to IDENT, report data, registration,
snapshots, ACKs or outbox. The sender polls the existing HTTPS origin using
its existing per-stream bearer and chooses fixed, compiled extraction windows.
"""
from datetime import date, datetime, timedelta, timezone
import json
import sqlite3

from flask import abort, g, jsonify, request
import ident_az_v2 as v2

TTL = timedelta(hours=2)
COALESCE = timedelta(minutes=1)
PRIORITY_START = date(2026, 1, 1)
API = "/api/reports/ident-refresh"
PERMISSION = "reports_ident_refresh"


def register_permission():
    # Native app permission registry, as used by other registered modules.
    # The existing form iterates SECTIONS and persists explicit string keys.
    # No automatic grants or changes to the installed app/clinical source.
    import app as app_core
    if not any(key == PERMISSION for key, _ in app_core.SECTIONS):
        idx = next(i for i, (key, _) in enumerate(app_core.SECTIONS) if key == "reports")
        app_core.SECTIONS.insert(idx+1,(PERMISSION,"Управленческий учёт — принудительное обновление IDENT"))
    app_core.SECTION_KEYS.add(PERMISSION)
    app_core.EXPLICIT_PERMISSION_KEYS.add(PERMISSION)

def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ident_az_refresh_request_v1 (
        source_id TEXT PRIMARY KEY, requested_at TEXT NOT NULL,
        local_day TEXT NOT NULL, requested_by INTEGER NOT NULL
    )""")

def _utc(now):
    return now.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

def _parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def windows(dataset, day):
    """Same bounded windows as AzManualRefresh on the installed sender."""
    start = day.replace(day=1)
    end = day + timedelta(days=1)
    if dataset in v2.DICTIONARIES:
        return [(None, None)]
    if dataset == v2.PAID_PERIOD_DATASET:
        result = [(start, end)]
        yesterday = day - timedelta(days=1)
        if yesterday >= PRIORITY_START:
            result.append((yesterday.replace(day=1), day))
        return result
    if dataset in ("cash_operations_v1", "completed_visits_v1"):
        return ([(start, day)] if start < day else []) + [(day, end)]
    if dataset in v2.DATASET_HASHES:
        return [(start, end)]
    raise ValueError("unexpected refresh dataset")

def _row(conn, source):
    return conn.execute(
        "SELECT requested_at,local_day FROM ident_az_refresh_request_v1 WHERE source_id=?",
        (source,)).fetchone()

def _stores():
    base = v2.configured_store()
    v2.need(base is not None, "V2_NOT_CONFIGURED", 503)
    paid = v2.configured_paid_period_store(base)
    v2.need(paid is not None, "Q08_NOT_CONFIGURED", 503)
    return (base, paid)

def _progress(stores, row, now):
    if row is None:
        return {"state":"idle","received":0,"total":0,"partial":0,"unavailable":0}
    requested, local_day = row
    instant = _parse(requested)
    day = date.fromisoformat(local_day)
    received = total = partial = unavailable = 0
    for store in stores:
        with store.connect() as c:
            c.execute("BEGIN")
            for sid, reg in store.reg.streams.items():
                ds = reg["dataset"]
                active = v2.QUERY_REVISIONS.get(ds, reg["query_sha256"])
                for start,end in windows(ds,day):
                    total += 1
                    latest = c.execute(
                        """SELECT s.observed_at,s.coverage,b.shared
                           FROM snapshots s JOIN batches b
                           ON b.stream_id=s.stream_id AND b.sequence=s.first_seq
                           WHERE s.stream_id=? AND s.dataset=? AND s.start IS ? AND s.end IS ?
                           ORDER BY s.last_seq DESC LIMIT 1""",
                        (sid,ds,start.isoformat() if start else None,end.isoformat() if end else None)).fetchone()
                    if latest is None or _parse(latest[0]) < instant:
                        continue
                    if json.loads(latest[2]).get("query_sha256") != active:
                        continue
                    received += 1
                    if latest[1] == "unavailable":
                        unavailable += 1
                    elif latest[1] != v2.FULL:
                        partial += 1
    state = "received" if total and received == total else ("expired" if now >= instant+TTL else "pending")
    return {"state":state,"requested_at":requested,"local_day":local_day,
            "received":received,"total":total,"partial":partial,"unavailable":unavailable}

def read_status(conn, stores, now):
    return _progress(stores, _row(conn, stores[0].reg.source), now)

def enqueue(conn, stores, actor, now):
    """Serialize repeated clicks. A pending request is returned, not duplicated."""
    source = stores[0].reg.source
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = _row(conn,source)
        if row is not None and now < _parse(row[0])+TTL:
            current = _progress(stores,row,now)
            if current["state"] == "pending" or now < _parse(row[0])+COALESCE:
                conn.commit()
                return current,False
        requested = _utc(now)
        local_day = now.astimezone(stores[0].reg.zone).date().isoformat()
        conn.execute("""INSERT INTO ident_az_refresh_request_v1
            (source_id,requested_at,local_day,requested_by) VALUES(?,?,?,?)
            ON CONFLICT(source_id) DO UPDATE SET requested_at=excluded.requested_at,
            local_day=excluded.local_day,requested_by=excluded.requested_by""",
            (source,requested,local_day,actor))
        result = _progress(stores,(requested,local_day),now)
        conn.commit()
        return result,True
    except BaseException:
        conn.rollback()
        raise

def machine_request(conn, source, now):
    row = _row(conn,source)
    if row is None or now >= _parse(row[0])+TTL:
        return {"requested_at":None,"local_day":None}
    return {"requested_at":row[0],"local_day":row[1]}

def register_user_routes(app, db, allowed, require_csrf, audit, stores=None, clock=None):
    @app.route(API,methods=["GET","POST"],endpoint="az_ident_refresh_request")
    def route():
        user = getattr(g,"user",None)
        if not user:
            abort(401)
        if not allowed():
            abort(403)
        if request.args:
            abort(400)
        if request.method == "POST":
            require_csrf()
            if request.get_data(cache=False):
                abort(400)
        try:
            bound = (stores or _stores)()
            now = (clock or (lambda:datetime.now(timezone.utc)))()
            if request.method == "GET":
                return jsonify(read_status(db(),bound,now))
            result,created = enqueue(db(),bound,user["id"],now)
            if created:
                audit("ident_az_refresh_requested",details=result["requested_at"])
            return jsonify(result)
        except (v2.Rejected, OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            return jsonify(error="IDENT_REFRESH_UNAVAILABLE"),503

def render_button(html):
    anchor = '<div class="toolbar-actions">'
    button = ('<button id="identRefreshBtn" type="button" class="btn" disabled>Обновить данные</button>'
              '<span id="identRefreshStatus" class="muted" role="status" aria-live="polite"></span>')
    if html.count(anchor) != 1:
        return html
    script = """<script>
(function(){
const btn=document.getElementById('identRefreshBtn'), status=document.getElementById('identRefreshStatus');
if(!btn||!status)return;
let pending=false,busy=false,timer=null;
function enabled(){btn.disabled=busy||pending||!REPORT_CSRF;}
function later(){clearTimeout(timer);timer=setTimeout(poll,10000);}
async function apply(s,refresh){
  pending=s.state==='pending';
  if(pending){
    status.textContent='Обновление запрошено: '+s.received+' / '+s.total;
    later();
  }else if(s.state==='received'){
    clearTimeout(timer);
    status.textContent=(s.partial||s.unavailable)?'Данные получены, часть показателей неполная':'Данные получены';
    if(refresh){
      await loadServerStore();
      document.getElementById('reportDate').dispatchEvent(new Event('change'));
    }
  }else if(s.state==='expired'){
    clearTimeout(timer);
    status.textContent='Не все данные получены. Можно повторить запрос.';
  }else{clearTimeout(timer);status.textContent='';}
  enabled();
}
async function poll(){
  try{const wasPending=pending;await apply(await reportApi('/api/reports/ident-refresh'),wasPending);}
  catch(e){status.textContent='Не удалось получить статус обновления';if(pending)later();}
}
btn.addEventListener('click',async()=>{
  if(busy||pending||!REPORT_CSRF)return;
  busy=true;enabled();
  try{await apply(await reportApi('/api/reports/ident-refresh',{method:'POST'}),true);}
  catch(e){status.textContent='Не удалось запросить обновление';}
  finally{busy=false;enabled();}
});
window.addEventListener('az-management-staff-layout-loaded',enabled);
enabled();poll();
})();
</script>"""
    return html.replace(anchor,anchor+button,1).replace("</body>",script+"</body>",1)
