"""Single-stock monthly supplies ledger. No financial-report integration or seeded items."""
import io
import json
from pathlib import Path
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import abort, g, redirect, render_template, request, send_file, url_for
from openpyxl import Workbook
import medical_supplies_import as stock_import
import medical_supplies_daily as daily
import medical_supplies_documents as inbox

SCHEMA = """
CREATE TABLE IF NOT EXISTS med_supply_items (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL,
 opening_month TEXT NOT NULL, opening_qty INTEGER NOT NULL CHECK(opening_qty>=0),
 pack_qty INTEGER NOT NULL CHECK(pack_qty>0), pack_price INTEGER CHECK(pack_price>=0),
 min_stock INTEGER NOT NULL CHECK(min_stock>=0), excluded INTEGER NOT NULL CHECK(excluded IN (0,1)),
 version INTEGER NOT NULL DEFAULT 1 CHECK(version>0)
);
CREATE TABLE IF NOT EXISTS med_supply_periods (
 item_id INTEGER NOT NULL REFERENCES med_supply_items(id), month TEXT NOT NULL,
 qty_in INTEGER NOT NULL CHECK(qty_in>=0), qty_out INTEGER NOT NULL CHECK(qty_out>=0),
 version INTEGER NOT NULL CHECK(version>0), PRIMARY KEY(item_id,month)
);
CREATE TABLE IF NOT EXISTS med_supply_coverage (
 item_id INTEGER NOT NULL, month TEXT NOT NULL,
 in_known INTEGER NOT NULL CHECK(in_known IN (0,1)),
 out_known INTEGER NOT NULL CHECK(out_known IN (0,1)),
 PRIMARY KEY(item_id,month),
 FOREIGN KEY(item_id,month) REFERENCES med_supply_periods(item_id,month)
);
CREATE TABLE IF NOT EXISTS med_supply_history (
 id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES med_supply_items(id),
 month TEXT, action TEXT NOT NULL, actor_id INTEGER NOT NULL,
 changed_at TEXT NOT NULL, before_json TEXT, after_json TEXT NOT NULL
);
"""


class Conflict(ValueError):
    pass


def init_schema(conn):
    conn.executescript(SCHEMA)
    stock_import.init_schema(conn)
    daily.init_schema(conn)
    inbox.init_schema(conn)
    import medical_supplies_receipts as receipts
    receipts.init_schema(conn)


def month(value):
    value = str(value or '')
    if not re.fullmatch(r'\d{4}-\d{2}', value):
        raise ValueError('Укажите месяц в формате ГГГГ-ММ.')
    y, m = map(int, value.split('-'))
    if not 1900 <= y <= 9998 or not 1 <= m <= 12:
        raise ValueError('Некорректный месяц.')
    return value


def number(value, scale=1000, optional=False):
    if optional and (value is None or value == ''):
        return None
    try:
        if isinstance(value, bool) or value is None or str(value).strip() == '':
            raise ValueError()
        n = Decimal(str(value).strip().replace(',', '.'))
        if not n.is_finite() or n < 0 or n > 1000000000:
            raise ValueError()
        scaled = n * scale
        if scaled != scaled.to_integral_value():
            raise ValueError()
        return int(scaled)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError('Введите неотрицательное число: количество — до 3 знаков после запятой, цена — до 2.') from None


def integer(value):
    if not re.fullmatch(r'\d{1,12}', str(value or '')):
        raise ValueError('Некорректный номер записи или версии.')
    return int(value)


def display(value, scale=1000):
    if value is None:
        return ''
    return format(Decimal(value) / scale, 'f').rstrip('0').rstrip('.') if value % scale else str(value // scale)


def text(value, limit):
    s = str(value or '').strip()
    if not s or len(s) > limit:
        raise ValueError(f'Заполните текстовое поле (до {limit} символов).')
    return s


def history(conn, iid, period, action, actor, before, after):
    conn.execute('INSERT INTO med_supply_history(item_id,month,action,actor_id,changed_at,before_json,after_json) VALUES(?,?,?,?,?,?,?)',
                 (iid, period, action, actor, datetime.now(ZoneInfo('UTC')).isoformat(),
                  json.dumps(before, ensure_ascii=False) if before is not None else None,
                  json.dumps(after, ensure_ascii=False)))


def save_item(conn, data, actor, allowed=None):
    if allowed is not None:
        data = dict(data)
        old = conn.execute('SELECT * FROM med_supply_items WHERE id=?', (integer(data['id']),)).fetchone() if data.get('id') else None
        if old is None and 'catalog' not in allowed:
            raise PermissionError('Нет права создавать материалы.')
        if old:
            if 'catalog' not in allowed:
                data.update(name=old['name'], unit=old['unit'])
            if 'purchase' not in allowed:
                data.update(pack_qty=display(old['pack_qty']), pack_price=display(old['pack_price'],100),
                            min_stock=display(old['min_stock']), excluded=str(old['excluded']))
        elif 'purchase' not in allowed:
            data.update(pack_qty='1', pack_price='', min_stock='0', excluded='0')

    values = dict(name=text(data.get('name'), 200), unit=text(data.get('unit'), 30),
                  pack_qty=number(data.get('pack_qty')), pack_price=number(data.get('pack_price'), 100, True),
                  min_stock=number(data.get('min_stock')), excluded=int(data.get('excluded') == '1'))
    if values['pack_qty'] == 0:
        raise ValueError('Количество в упаковке должно быть больше нуля.')
    iid = integer(data['id']) if data.get('id') else None
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        before = None
        if iid:
            row = conn.execute('SELECT * FROM med_supply_items WHERE id=?', (iid,)).fetchone()
            if row is None:
                raise ValueError('Позиция не найдена.')
            before = dict(row)
            if integer(data.get('version')) != row['version']:
                raise Conflict('Карточку уже изменили. Обновите страницу и повторите ввод.')
            if values['unit'] != row['unit']:
                raise ValueError('Единица учёта сохраняется на всю историю. Для другой единицы создайте новую позицию.')
            conn.execute('UPDATE med_supply_items SET name=:name,pack_qty=:pack_qty,pack_price=:pack_price,min_stock=:min_stock,excluded=:excluded,version=version+1 WHERE id=:id', {**values, 'id': iid})
        else:
            values.update(opening_month=month(data.get('opening_month')), opening_qty=number(data.get('opening_qty')))
            iid = conn.execute('INSERT INTO med_supply_items(name,unit,pack_qty,pack_price,min_stock,excluded,opening_month,opening_qty) VALUES(:name,:unit,:pack_qty,:pack_price,:min_stock,:excluded,:opening_month,:opening_qty)', values).lastrowid
        after = dict(conn.execute('SELECT * FROM med_supply_items WHERE id=?', (iid,)).fetchone())
        history(conn, iid, None, 'item_update' if before else 'item_create', actor, before, after)
    return iid


def save_period(conn, data, actor, allowed=None):
    iid, period = integer(data.get('item_id')), month(data.get('month'))
    allowed = {'in', 'out'} if allowed is None else allowed
    version = integer(data.get('version'))
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        item = conn.execute('SELECT * FROM med_supply_items WHERE id=?', (iid,)).fetchone()
        if item is None or period < item['opening_month']:
            raise ValueError('Период раньше начала учёта или позиция не найдена.')
        if daily.ready(conn) and conn.execute('SELECT 1 FROM med_supply_daily_items WHERE item_id=?', (iid,)).fetchone():
            raise ValueError('Эта позиция ведётся по дням. Месячный итог нельзя добавить повторно.')
        old = conn.execute('SELECT * FROM med_supply_periods WHERE item_id=? AND month=?', (iid, period)).fetchone()
        if version != (old['version'] if old else 0):
            raise Conflict('Этот месяц уже изменили. Обновите страницу и повторите ввод.')
        cover = conn.execute('SELECT * FROM med_supply_coverage WHERE item_id=? AND month=?', (iid,period)).fetchone()
        known = {k: bool(cover[k+'_known']) if cover else bool(old) for k in ('in','out')}
        before_history = {**dict(old), **known} if old else None
        values = {k: old['qty_'+k] if old else 0 for k in ('in','out')}
        for k in ('in','out'):
            if k in allowed:
                values[k] = number(data.get('qty_'+k))
                known[k] = True
        qty_in, qty_out = values['in'], values['out']
        conn.execute('INSERT INTO med_supply_periods VALUES(?,?,?,?,?) ON CONFLICT(item_id,month) DO UPDATE SET qty_in=excluded.qty_in,qty_out=excluded.qty_out,version=excluded.version',
                     (iid, period, qty_in, qty_out, version + 1))
        conn.execute('INSERT INTO med_supply_coverage VALUES(?,?,?,?) ON CONFLICT(item_id,month) DO UPDATE SET in_known=excluded.in_known,out_known=excluded.out_known',
                     (iid,period,int(known['in']),int(known['out'])))
        history(conn, iid, period, 'month_total', actor, before_history,
                dict(qty_in=qty_in, qty_out=qty_out, version=version + 1, **known))


def month_index(value):
    y, m = map(int, value.split('-'))
    return y * 12 + m


def snapshot(conn, period):
    period = month(period)
    # Read one coherent snapshot even if another user saves between SELECTs.
    own_transaction = not conn.in_transaction
    if own_transaction:
        conn.execute('BEGIN')
    try:
        items = [dict(r) for r in conn.execute('SELECT * FROM med_supply_items ORDER BY name COLLATE NOCASE,id')]
        if daily.ready(conn):
            dated = {r[0] for r in conn.execute('SELECT item_id FROM med_supply_daily_items')}
            items = [r for r in items if r['id'] not in dated]
        moves = [dict(r) for r in conn.execute('SELECT p.*,COALESCE(c.in_known,1) AS in_known,COALESCE(c.out_known,1) AS out_known FROM med_supply_periods p LEFT JOIN med_supply_coverage c USING(item_id,month) WHERE p.month<=? ORDER BY p.month', (period,))]
    finally:
        if own_transaction:
            conn.rollback()
    grouped = {}
    for move in moves:
        grouped.setdefault(move['item_id'], []).append(move)
    result = []
    for item in items:
        if item['opening_month'] > period:
            continue
        rows = grouped.get(item['id'], [])
        current = next((r for r in rows if r['month'] == period), None)
        before = [r for r in rows if r['month'] < period]
        start = item['opening_qty'] + sum(r['qty_in'] - r['qty_out'] for r in before)
        end = start + ((current['qty_in'] - current['qty_out']) if current else 0)
        expected = month_index(period) - month_index(item['opening_month']) + 1
        complete_count = sum(bool(r['in_known'] and r['out_known']) for r in rows)
        complete = complete_count == expected
        need = max(item['min_stock'] - end, 0)
        packs = (need + item['pack_qty'] - 1) // item['pack_qty'] if complete and not item['excluded'] else None
        result.append({**item, 'start': start, 'end': end, 'complete': complete,
                       'start_complete': sum(bool(r['in_known'] and r['out_known']) for r in before) == expected - 1,
                       'missing_months': expected - complete_count, 'current': current,
                       'packs': packs, 'order_cost': None if packs is None or item['pack_price'] is None else packs * item['pack_price']})
    return result


def workbook(rows, period):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Движение'
    sheet.append(['Месяц', 'Материал', 'Единица', 'Начало (известно)', 'Приход', 'Расход', 'Конец (известно)', 'Покрытие'])
    for r in rows:
        current = r['current']
        sheet.append([period, r['name'], r['unit'], r['start']/1000,
                      current['qty_in']/1000 if current and current['in_known'] else None, current['qty_out']/1000 if current and current['out_known'] else None,
                      r['end']/1000, 'Полные данные' if r['complete'] else 'Неполные данные'])
    order = book.create_sheet('К заказу')
    order.append(['Материал', 'Единица', 'Упаковок', 'Ориентировочная сумма, ₽', 'Статус'])
    for r in rows:
        if r['excluded']:
            continue
        if not r['complete'] or r['packs']:
            order.append([r['name'], r['unit'], r['packs'], None if r['order_cost'] is None else r['order_cost']/100,
                          'Неполные остатки' if not r['complete'] else ('Цена не задана' if r['pack_price'] is None else 'Рассчитано')])
    for ws in book:
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        for row in ws:
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = 's'  # Names starting with '=' remain text, never Excel formulas.
        for column in ws.columns:
            ws.column_dimensions[column[0].column_letter].width = 24
    out = io.BytesIO()
    book.save(out)
    out.seek(0)
    return out


def register(app, db, permission_required, require_csrf, csrf_token, user_permissions):
    # Module-owned granular capability, following the established extension
    # registration model; do not change unrelated global app/admin code.
    import app as app_core
    capability = "medical_supplies_documents_manage"
    if capability not in app_core.SECTION_KEYS:
        app_core.SECTION_KEYS.add(capability)
        app_core.SECTIONS.append((
            capability, "Медрасходка — входящие документы: загрузка и разбор",
        ))

    def rights():
        perms = user_permissions(g.user)
        return {k for k in ('catalog','in','out','purchase') if 'medical_supplies_edit' in perms or 'medical_supplies_'+k in perms}

    def editable():
        return bool(rights())

    def page(error=None, status=200):
        try:
            period = month(request.values.get('month') or datetime.now(ZoneInfo('Asia/Novosibirsk')).strftime('%Y-%m'))
            tab = request.values.get('tab') or 'movement'
            if tab in ('movement', 'stock') and daily.ready(db()) and (
                    stock_import.has_import(db()) or (tab=='movement' and db().execute(
                        'SELECT 1 FROM med_supply_daily_items LIMIT 1').fetchone())):
                if request.args.get('import_id') and not db().execute('SELECT 1 FROM med_supply_stock_imports WHERE id=?', (integer(request.args['import_id']),)).fetchone():
                    abort(404)
                return daily.render(db(), rights(), csrf_token(), period, error, status)
            if tab == 'stock':
                return stock_import.render_stock(db(), rights(), csrf_token())
            if tab == 'monthly':
                tab = 'movement'
            if tab not in ('movement', 'order', 'catalog', 'history'):
                abort(400)
            conn = db()
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='med_supply_items'").fetchone():
                return render_template('medical_supplies.html', title='Медрасходка — УЧЕТ', setup_pending=True), 503
            rows = snapshot(conn, period)
            catalog = [dict(r) for r in conn.execute('SELECT * FROM med_supply_items ORDER BY name COLLATE NOCASE,id')]
            dated_items = {r['item_id']:dict(r) for r in db().execute('SELECT * FROM med_supply_daily_items')} if daily.ready(db()) else {}
            events = [dict(r) for r in conn.execute('SELECT h.*,i.name,u.full_name AS actor_name FROM med_supply_history h JOIN med_supply_items i ON i.id=h.item_id LEFT JOIN users u ON u.id=h.actor_id ORDER BY h.id DESC LIMIT 100')] if tab == 'history' else []
            for event in events:
                before = json.loads(event['before_json']) if event['before_json'] else None
                after = json.loads(event['after_json'])
                if event['action'] == 'month_total':
                    def movement_label(v):
                        return ', '.join(label+' '+(display(v['qty_'+k]) if v.get(k,True) else 'не внесён') for k,label in [('in','приход'),('out','расход')])
                    old = movement_label(before) if before else 'не внесены'
                    event['summary'] = f"{event['month']}: {old} → {movement_label(after)}"
                else:
                    labels = {'classify':'Распределение по папкам', 'pieces':'Количество штук в единице',
                              'day_in':'Приход за день', 'day_out':'Расход за день',
                              'document_receipt':'Приход из документа', 'document_item_create':'Материал из документа'}
                    event['summary'] = labels.get(event['action'], 'Создание материала' if before is None else 'Изменение карточки материала')
                    if event['action'] in labels:
                        if event['action'] == 'classify':
                            f = conn.execute('SELECT name FROM med_supply_folders WHERE id=?',(after['folder_id'],)).fetchone()
                            event['summary'] += ': ' + (f['name'] if f else 'Папка')
                        elif event['action'] == 'pieces':
                            event['summary'] += ': ' + str(after.get('pieces_per_unit') or 'не указано')
                        elif event['action'] == 'document_receipt':
                            event['summary'] += ': документ № ' + str(after['document_id']) + ', ' + after['day'] + ', количество ' + after['quantity']
                        elif event['action'] == 'document_item_create':
                            event['summary'] += ': документ № ' + str(after['document_id'])
                        else:
                            event['summary'] += ': ' + after['day'] + ', количество ' + after['qty_'+event['action'][4:]]

            edit = None
            if request.args.get('edit'):
                if not rights() & {'catalog','purchase'}:
                    abort(403)
                edit = next((r for r in catalog if r['id'] == integer(request.args['edit'])), None)
                if edit is None:
                    abort(404)
            return render_template('medical_supplies.html', title='Медрасходка — УЧЕТ', setup_pending=False,
                                   rows=rows, catalog=catalog, events=events, edit=edit, month=period, tab=tab, dated_items=dated_items,
                                   editable=editable(), rights=rights(), csrf=csrf_token(), fmt=display, error=error,
                                   can_import=stock_import.ready(conn) and {'catalog','purchase','in','out'} <= rights(),
                                   today=datetime.now(ZoneInfo('Asia/Novosibirsk')).date().isoformat(),
                                   saved=request.args.get('saved') == '1', daily_order=daily.orders(conn,period) if tab=='order' and daily.ready(conn) else [], daily_money=stock_import.money, daily_qty=stock_import.quantity), status
        except ValueError as exc:
            return str(exc), 400

    app.add_url_rule('/accounting/medical-supplies/', 'medical_supplies', permission_required('accounting')(page))

    @app.get('/accounting/medical-supplies/instruction')
    @permission_required('accounting')
    def medical_supplies_guide():
        guide = Path(__file__).resolve().parent / 'medical_supplies_guide.docx'
        if not guide.is_file() or guide.is_symlink():
            abort(404)
        response = send_file(
            guide, as_attachment=True,
            download_name='Инструкция_Медрасходка_AZ_BAZE.docx',
            mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            max_age=0)
        response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response


    stock_import.register(app, db, permission_required, require_csrf, csrf_token, rights)
    daily.register(app, db, permission_required, require_csrf, csrf_token, rights)
    inbox.register(app, db, permission_required, require_csrf, csrf_token, user_permissions)

    @app.post('/accounting/medical-supplies/save/<action>')
    @permission_required('accounting')
    def medical_supplies_save(action):
        needed = {'catalog','purchase'} if action == 'item' else {'in','out'}
        if not rights() & needed:
            abort(403)
        require_csrf()
        if action not in ('item', 'period'):
            abort(404)
        try:
            period = month(request.form.get('month'))
            (save_item if action == 'item' else save_period)(db(), request.form, g.user['id'], allowed=rights())
        except PermissionError:
            abort(403)
        except Conflict as exc:
            return page(str(exc), 409)
        except ValueError as exc:
            return page(str(exc), 400)
        return redirect(url_for('medical_supplies', month=period, tab='catalog' if action == 'item' else 'movement', saved='1'), code=303)

    @app.get('/accounting/medical-supplies/export')
    @permission_required('accounting')
    def medical_supplies_export():
        try:
            period = month(request.args.get('month'))
        except ValueError as exc:
            return str(exc), 400
        book = daily.export(db(),period) if daily.ready(db()) and db().execute('SELECT 1 FROM med_supply_daily_items LIMIT 1').fetchone() else workbook(snapshot(db(), period), period)
        return send_file(book, as_attachment=True,
                         download_name=f'medical-supplies-{period}.xlsx',
                         mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
