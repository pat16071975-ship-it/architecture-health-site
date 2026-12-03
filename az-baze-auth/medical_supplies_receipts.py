"""Document-to-stock receipt: immutable provenance in the existing AZ BAZE DB.

A checked OCR draft is not stock. Only an explicit authorized receipt writes
inventory; an original and its reviewed rows remain available in the archive.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, timedelta
from decimal import Decimal
from collections import defaultdict

from flask import abort, g, redirect, render_template, request, url_for

HEADER_SQL = """CREATE TABLE IF NOT EXISTS med_supply_document_receipts (
 document_id INTEGER PRIMARY KEY REFERENCES med_supply_documents(id),
 source_version INTEGER NOT NULL CHECK(source_version>0),
 original_sha256 TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('stock','no_stock')),
 receipt_day TEXT,
 actor_id INTEGER NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL,
 total_minor INTEGER NOT NULL CHECK(total_minor>=0),
 CHECK((kind='stock' AND receipt_day IS NOT NULL) OR
       (kind='no_stock' AND receipt_day IS NULL AND total_minor=0))
)"""
LINES_SQL = """CREATE TABLE IF NOT EXISTS med_supply_document_receipt_lines (
 document_id INTEGER NOT NULL REFERENCES med_supply_document_receipts(document_id),
 page INTEGER NOT NULL CHECK(page>0),
 row_index INTEGER NOT NULL CHECK(row_index>=0),
 item_id INTEGER NOT NULL REFERENCES med_supply_items(id),
 name TEXT NOT NULL, unit TEXT NOT NULL,
 folder_id INTEGER NOT NULL REFERENCES med_supply_folders(id),
 folder_label TEXT NOT NULL,
 qty_milli INTEGER NOT NULL CHECK(qty_milli>0),
 value_minor INTEGER NOT NULL CHECK(value_minor>=0),
 PRIMARY KEY(document_id,page,row_index)
)"""
INDEX_SQL = """CREATE INDEX IF NOT EXISTS ix_med_supply_document_receipt_lines_item
 ON med_supply_document_receipt_lines(item_id,document_id)"""
# The existing imported-stock table retains all original columns, keys and
# values. Only the pair of Excel source columns may also be NULL for an
# item whose first registered movement is a receipt, not a fictional Excel row.
DAILY_SQL = """CREATE TABLE {name} (
 item_id INTEGER PRIMARY KEY REFERENCES med_supply_items(id),
 import_id INTEGER REFERENCES med_supply_stock_imports(id),
 source_row INTEGER, folder_id INTEGER NOT NULL REFERENCES med_supply_folders(id),
 opening_date TEXT NOT NULL, opening_qty TEXT NOT NULL, opening_value TEXT NOT NULL,
 pieces_per_unit TEXT, version INTEGER NOT NULL DEFAULT 1,
 UNIQUE(import_id,source_row),
 CHECK((import_id IS NOT NULL AND source_row IS NOT NULL) OR
       (import_id IS NULL AND source_row IS NULL))
)"""
DAILY_COLS = ("item_id","import_id","source_row","folder_id","opening_date",
              "opening_qty","opening_value","pieces_per_unit","version")


def ready(conn):
    return conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN "
        "('med_supply_document_receipts','med_supply_document_receipt_lines')"
    ).fetchone()[0] == 2


def init_schema(conn):
    """Explicit installation only; no migration in requests or app startup.

    Rebuild the one dependent table only if the legacy exact shape requires it.
    Preserve every row, check all foreign keys before commit; do not seed
    inventory or post any document. Caller takes a database backup.
    """
    if conn.in_transaction:
        raise RuntimeError("RECEIPT_SCHEMA_TRANSACTION_ACTIVE")
    cols=list(conn.execute("PRAGMA table_info(med_supply_daily_items)"))
    if tuple(r[1] for r in cols)!=DAILY_COLS:
        raise RuntimeError("RECEIPT_DAILY_SCHEMA_UNEXPECTED")
    nullable=cols[1][3]==0 and cols[2][3]==0
    if not nullable and (cols[1][3]!=1 or cols[2][3]!=1):
        raise RuntimeError("RECEIPT_DAILY_NULLABILITY_UNEXPECTED")
    # Match the actual legacy CREATE statement before replacing it. Refuse
    # a customized table rather than silently dropping a constraint.
    import medical_supplies_daily as daily
    original_sql=conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='med_supply_daily_items'").fetchone()[0]
    legacy=daily.SCHEMA.split("CREATE TABLE IF NOT EXISTS med_supply_daily_items (",1)[1].split(";",1)[0]
    legacy="CREATE TABLE med_supply_daily_items ("+legacy
    def normalized(sql):
        return re.sub(r'[\s"]+',"",sql.replace("IF NOT EXISTS","")).rstrip(";").casefold()
    expected=DAILY_SQL.format(name="med_supply_daily_items") if nullable else legacy
    if normalized(original_sql)!=normalized(expected):
        raise RuntimeError("RECEIPT_DAILY_DEFINITION_UNEXPECTED")
    foreign=conn.execute("PRAGMA foreign_keys").fetchone()[0]
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not nullable:
            if conn.execute(
                "SELECT 1 FROM sqlite_master WHERE (tbl_name='med_supply_daily_items' "
                "AND (type='trigger' OR (type='index' AND sql IS NOT NULL))) "
                "OR (type='view' AND instr(lower(sql),'med_supply_daily_items')>0)"
            ).fetchone():
                raise RuntimeError("RECEIPT_DAILY_CUSTOM_SCHEMA")
            before=[tuple(r) for r in conn.execute(
                "SELECT "+",".join(DAILY_COLS)+" FROM med_supply_daily_items ORDER BY item_id")]
            conn.execute(DAILY_SQL.format(name="med_supply_daily_items_receipt_upgrade"))
            fields=",".join(DAILY_COLS)
            conn.execute("INSERT INTO med_supply_daily_items_receipt_upgrade("+fields+") SELECT "+fields+" FROM med_supply_daily_items")
            after=[tuple(r) for r in conn.execute(
                "SELECT "+fields+" FROM med_supply_daily_items_receipt_upgrade ORDER BY item_id")]
            if before!=after:
                raise RuntimeError("RECEIPT_DAILY_COPY_MISMATCH")
            conn.execute("DROP TABLE med_supply_daily_items")
            conn.execute("ALTER TABLE med_supply_daily_items_receipt_upgrade RENAME TO med_supply_daily_items")
        for sql in (HEADER_SQL,LINES_SQL,INDEX_SQL):
            conn.execute(sql)
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("RECEIPT_FOREIGN_KEY_CHECK")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys="+("ON" if foreign else "OFF"))


def record(conn,doc_id):
    if not ready(conn):return None
    row=conn.execute("SELECT * FROM med_supply_document_receipts WHERE document_id=?",(doc_id,)).fetchone()
    return dict(row) if row else None


def require_open(conn,doc_id):
    from medical_supplies_documents import Conflict
    if record(conn,doc_id):
        raise Conflict("Документ уже завершён и хранится в архиве. Разбор не изменяется.")


def checked_pages(raw):
    """Only explicit reviewed rows may produce a receipt, never proposals."""
    try:
        fields=json.loads(raw or "{}")
        state=fields.get("ocr_review_v1",{})
        pages=state.get("pages",{})
        count=state.get("page_count")
        if type(count) is not int or not 1<=count<=20 or not isinstance(pages,dict):
            return None
        if set(pages)!=set(str(i) for i in range(1,count+1)):
            return None
        result=[]
        for i in range(1,count+1):
            p=pages[str(i)]
            if not isinstance(p,dict) or p.get("checked") is not True:
                return None
            rows=p.get("rows")
            if not isinstance(rows,list) or len(rows)>200:
                return None
            if (not rows and p.get("no_items") is not True) or (rows and p.get("no_items") is True):
                return None
            if any(not isinstance(r,dict) for r in rows):
                return None
            result.append((i,rows))
        return result
    except (ValueError,TypeError,AttributeError):
        return None


def stages(conn):
    """Read metadata, not original blobs; never write on GET."""
    completed={r[0] for r in conn.execute("SELECT document_id FROM med_supply_document_receipts")} if ready(conn) else set()
    result={}
    for row in conn.execute("SELECT id,status,content_type FROM med_supply_documents"):
        result[row["id"]]="archive" if row["id"] in completed else (
            "ready" if row["status"]=="reviewed" and row["content_type"]!="application/pdf" else "queue")
    # 'reviewed' alone is not proof of PDF page review.
    for row in conn.execute("SELECT id,fields_json FROM med_supply_documents WHERE status='reviewed' AND content_type='application/pdf'"):
        if row["id"] not in completed and checked_pages(row["fields_json"]) is not None:
            result[row["id"]]="ready"
    return result


def normalized_name(value):
    # Do not strip punctuation or dimensions, which distinguish products.
    return " ".join(value.casefold().split())


def folder_name(folder,folders):
    parent=folders.get(folder["parent_id"])
    return (parent["name"]+" / " if parent else "")+folder["name"]


def format_minor(n,scale=100):
    return format(Decimal(n)/scale,"f")


def plan(conn,doc_id):
    """Derive a deterministic receipt preview from reviewed rows and live catalog."""
    import medical_supplies_ocr as ocr
    import medical_supplies_daily as daily
    from medical_supplies_documents import Conflict
    row=conn.execute("SELECT id,version,sha256,content_type,status,fields_json,original_name,counterparty,document_date FROM med_supply_documents WHERE id=?",(doc_id,)).fetchone()
    if not row:raise LookupError("Документ не найден.")
    doc=dict(row);archived=record(conn,doc_id)
    if archived:
        lines=[dict(r) for r in conn.execute(
            "SELECT * FROM med_supply_document_receipt_lines WHERE document_id=? ORDER BY page,row_index",(doc_id,))]
        for r in lines:
            r["quantity"]=format_minor(r["qty_milli"],1000)
            r["value"]=format_minor(r["value_minor"])
            r["unit_cost"]=ocr.unit_cost(r["value"],r["quantity"],r["unit"])
        return dict(doc=doc,archived=archived,lines=lines,errors=[],token="",total=archived["total_minor"],new_count=0,skipped=0)
    if not ready(conn) or not daily.ready(conn):
        raise RuntimeError("Учёт документов пока не подключён.")
    pages=checked_pages(doc["fields_json"]) if doc["content_type"]=="application/pdf" else []
    if doc["status"]!="reviewed" or pages is None:
        raise Conflict("Сначала проверьте все страницы документа и сохраните разбор.")
    folders={r["id"]:dict(r) for r in conn.execute("SELECT * FROM med_supply_folders")}
    catalog={r["id"]:dict(r) for r in conn.execute("""SELECT i.id,i.name,i.unit,i.version AS item_version,
        i.excluded,d.folder_id,d.opening_date,d.version AS daily_version
        FROM med_supply_items i LEFT JOIN med_supply_daily_items d ON d.item_id=i.id""")}
    name_index=defaultdict(list)
    for it in catalog.values():
        name_index[(normalized_name(it["name"]),ocr.norm(it["unit"]))].append(it)
    raw_new=any(r.get("action")=="new" for _,rs in pages for r in rs)
    unassigned=set()
    if raw_new:
        for imp in daily.import_rows(conn):
            if imp["assigned"] is None:
                unassigned.add((normalized_name(imp["name"]),ocr.norm(imp["unit"])))
    lines=[];errors=[];new_folders={};skipped=0
    for p,rows in pages:
        for index,r in enumerate(rows):
            try:
                action=r.get("action")
                if action=="skip":
                    if not ocr.clean(r.get("note"),500):
                        raise ValueError("Укажите причину исключения.")
                    skipped+=1
                    continue
                if action not in ("new","existing"):
                    raise ValueError("Не выбран материал или раздел.")
                name=ocr.clean(r.get("name"),500);unit=ocr.clean(r.get("unit"),30)
                cost=ocr.unit_cost(r.get("value"),r.get("quantity"),unit,value_basis=r.get("value_basis"))
                if not name or cost is None:
                    raise ValueError("Не подтверждены название, единица, количество или полная стоимость.")
                qty=int(Decimal(ocr.number(r["quantity"],1000))*1000)
                value=int(Decimal(ocr.number(r["value"],100))*100)
                if qty<=0:raise ValueError("Количество должно быть больше нуля.")
                fid=r.get("folder_id")
                item=None
                new_key=None
                if action=="existing":
                    iid=r.get("item_id")
                    if type(iid) is not int or iid not in catalog:
                        raise ValueError("Выбранный материал отсутствует в справочнике.")
                    item=catalog[iid]
                else:
                    if r.get("item_id") is not None or len(name)>200 or type(fid) is not int or fid not in folders:
                        raise ValueError("Для новой позиции выберите раздел и уточните название.")
                    key=(normalized_name(name),ocr.norm(unit))
                    matches=name_index.get(key,[])
                    if len(matches)>1:
                        raise ValueError("Есть несколько совпадающих материалов. Выберите нужный в разборе.")
                    if matches:
                        item=matches[0]
                    elif key in unassigned:
                        raise ValueError("Материал уже есть в нераспределённых остатках Excel. Сначала распределите его.")
                    else:
                        new_key=json.dumps(key,ensure_ascii=False,separators=(",",":"))
                        if new_key in new_folders and new_folders[new_key]!=fid:
                            raise ValueError("Одинаковый новый материал отнесён к разным разделам.")
                        new_folders[new_key]=fid
                if item:
                    if ocr.norm(unit)!=ocr.norm(item["unit"]):
                        raise ValueError("Единица учёта не совпадает с выбранным материалом.")
                    if item["opening_date"] is None or item["folder_id"] not in folders:
                        raise ValueError("Материал ещё не распределён в дневной учёт. Выберите распределённый материал.")
                    if fid is not None and fid!=item["folder_id"]:
                        raise ValueError("Раздел не совпадает с разделом выбранного материала. Уточните разбор.")
                    fid=item["folder_id"]
                    # Retain exact document amount; use established inventory unit.
                    name=item["name"];unit=item["unit"]
                lines.append(dict(page=p,row_index=index,name=name,unit=unit,quantity=format_minor(qty,1000),
                    value=format_minor(value),unit_cost=cost,qty_milli=qty,value_minor=value,
                    item_id=item["id"] if item else None,new_key=new_key,folder_id=fid,
                    folder_label=folder_name(folders[fid],folders),
                    opening_date=item["opening_date"] if item else None,
                    item_version=item["item_version"] if item else None,
                    daily_version=item["daily_version"] if item else None))
            except (ValueError,TypeError,KeyError,ArithmeticError) as exc:
                errors.append("Стр. %s, строка %s: %s"%(p,index+1,str(exc) if isinstance(exc,ValueError) else "Проверьте товарную строку."))
    total=sum(r["value_minor"] for r in lines)
    token=hashlib.sha256(json.dumps({"doc_id":doc_id,"version":doc["version"],"sha":doc["sha256"],
                  "lines":lines,"errors":errors,"skipped":skipped},ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return dict(doc=doc,archived=None,lines=lines,errors=errors,token=token,total=total,
                new_count=len(new_folders),skipped=skipped)


def finish(conn,doc_id,version,token,receipt_day,actor,allowed,confirmed,mode):
    """One transaction: exact reviewed rows, material IDs, receipt and archive."""
    import medical_supplies as med
    import medical_supplies_daily as daily
    import medical_supplies_documents as inbox
    if not confirmed or mode not in ("stock","no_stock"):
        raise ValueError("Подтвердите завершение документа.")
    if "manage" not in allowed:
        raise PermissionError
    if mode=="stock" and "in" not in allowed:
        raise PermissionError
    conn.execute("BEGIN IMMEDIATE")
    try:
        prior=record(conn,doc_id)
        if prior:
            conn.rollback()
            return False
        p=plan(conn,doc_id);doc=p["doc"]
        if doc["version"]!=version or p["token"]!=token:
            raise inbox.Conflict("Разбор или справочник изменились. Откройте свежую ведомость.")
        if p["errors"]:
            raise ValueError("Исправьте отмеченные строки до проведения.")
        lines=p["lines"]
        if (mode=="stock")!=bool(lines):
            raise ValueError("Для товарных строк требуется приход; без товаров завершите без прихода.")
        if p["new_count"] and "catalog" not in allowed:
            raise PermissionError("Для создания новых материалов требуется право на справочник.")
        day=None
        if mode=="stock":
            try:
                day=date.fromisoformat(receipt_day)
                if day.isoformat()!=receipt_day or day>daily.today() or day.year<1901:
                    raise ValueError()
            except (ValueError,TypeError):
                raise ValueError("Укажите фактическую дату прихода не позднее сегодняшней.") from None
            for line in lines:
                if line["opening_date"] and receipt_day<=line["opening_date"]:
                    raise ValueError("Стр. %s, строка %s: дата прихода не позже исходного остатка. Не проводите уже учтённое поступление."%(line["page"],line["row_index"]+1))
        now=inbox._now()
        conn.execute("""INSERT INTO med_supply_document_receipts
          (document_id,source_version,original_sha256,kind,receipt_day,actor_id,created_at,total_minor)
          VALUES(?,?,?,?,?,?,?,?)""",
          (doc_id,version,doc["sha256"],mode,receipt_day if day else None,actor,now,p["total"]))
        new_ids={}
        for line in lines:
            iid=line["item_id"]
            if iid is None:
                key=line["new_key"]
                iid=new_ids.get(key)
                if iid is None:
                    # No invented imported opening stock. This item starts
                    # being tracked at its first explicitly confirmed receipt.
                    iid=conn.execute("""INSERT INTO med_supply_items
                       (name,unit,opening_month,opening_qty,pack_qty,pack_price,min_stock,excluded)
                       VALUES(?,?,?,0,1000,NULL,0,0)""",
                       (line["name"],line["unit"],receipt_day[:7])).lastrowid
                    conn.execute("""INSERT INTO med_supply_daily_items
                       (item_id,import_id,source_row,folder_id,opening_date,opening_qty,opening_value,pieces_per_unit)
                       VALUES(?,NULL,NULL,?,?, '0','0',?)""",
                       (iid,line["folder_id"],(day-timedelta(days=1)).isoformat(),
                        "1" if line["unit"]=="шт" else None))
                    med.history(conn,iid,None,"document_item_create",actor,None,
                        {"document_id":doc_id,"folder_id":line["folder_id"],"name":line["name"],
                         "unit":line["unit"],"first_receipt_day":receipt_day})
                    new_ids[key]=iid
            conn.execute("""INSERT INTO med_supply_document_receipt_lines
                (document_id,page,row_index,item_id,name,unit,folder_id,folder_label,qty_milli,value_minor)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (doc_id,line["page"],line["row_index"],iid,line["name"],line["unit"],
                 line["folder_id"],line["folder_label"],line["qty_milli"],line["value_minor"]))
            med.history(conn,iid,receipt_day[:7],"document_receipt",actor,None,
                {"document_id":doc_id,"page":line["page"],"row_index":line["row_index"],
                 "day":receipt_day,"quantity":line["quantity"],"value":line["value"]})
        updated=conn.execute("UPDATE med_supply_documents SET version=version+1,status='reviewed',updated_at=?,updated_by=? WHERE id=? AND version=?",
                             (now,actor,doc_id,version))
        if updated.rowcount!=1:raise inbox.Conflict("Документ уже изменён.")
        inbox._event(conn,doc_id,"document_receipt" if day else "document_archive",actor,
                     {"version":version},{"version":version+1,"stock_posted":bool(day),
                     "receipt_day":receipt_day if day else None,"rows":len(lines),
                     "total_minor":p["total"],"skipped":p["skipped"]},now)
        conn.commit()
        return True
    except BaseException:
        conn.rollback()
        raise


def merge_daily_moves(conn,manual,end):
    """Keep immutable document receipts separate from editable manual totals.

    A receipt proves an incoming quantity, not complete coverage of the day.
    Never silently turn unknown manual receipt cost into zero.
    """
    if not ready(conn):return manual
    by_key={(r["item_id"],r["day"]):r for r in manual}
    docs=conn.execute("""SELECT l.item_id,h.receipt_day,SUM(l.qty_milli) AS qty,
            SUM(l.value_minor) AS value FROM med_supply_document_receipt_lines l
            JOIN med_supply_document_receipts h USING(document_id)
            WHERE h.kind='stock' AND h.receipt_day<=?
            GROUP BY l.item_id,h.receipt_day""",(end,))
    for r in docs:
        key=(r["item_id"],r["receipt_day"])
        old=by_key.get(key)
        move=dict(old) if old else dict(item_id=key[0],day=key[1],qty_in="0",value_in=None,
                                   qty_out="0",in_known=0,out_known=0,version=0)
        q=Decimal(move["qty_in"])
        dq=Decimal(r["qty"])/1000;dv=Decimal(r["value"])/100
        value=Decimal(move["value_in"]) if move["value_in"] is not None else (None if q else Decimal(0))
        move.update(manual_qty_in=move["qty_in"],manual_value_in=move["value_in"],
                    manual_in_known=move["in_known"],document_qty_in=str(dq),document_value_in=str(dv),
                    qty_in=str(q+dq),value_in=str(value+dv) if value is not None else None,in_known=1)
        by_key[key]=move
    return sorted(by_key.values(),key=lambda m:(m["item_id"],m["day"]))


def register(app,db,permission_required,require_csrf,csrf_token,user_permissions,can_manage):
    import medical_supplies_daily as daily
    import medical_supplies_documents as inbox
    base="/accounting/medical-supplies/incoming/<int:doc_id>/receipt"

    def rights():
        p=user_permissions(g.user)
        result={"manage"} if can_manage() else set()
        for key in ("in","catalog"):
            if "medical_supplies_edit" in p or "medical_supplies_"+key in p:result.add(key)
        return result

    def show(doc_id,error=None,status=200,posted=False):
        try:
            p=plan(db(),doc_id)
        except LookupError:abort(404)
        except inbox.Conflict as exc:
            return render_template("medical_supplies_error.html",title="Медрасходка",error=str(exc),
                back=url_for("medical_supplies_inbox",id=doc_id)),409
        except RuntimeError as exc:
            return render_template("medical_supplies_error.html",title="Медрасходка",error=str(exc),
                back=url_for("medical_supplies_inbox",id=doc_id)),503
        groups=defaultdict(list)
        for row in p["lines"]:groups[row["folder_label"]].append(row)
        allowed=rights()
        can_finish=not p["archived"] and not p["errors"] and "manage" in allowed and (
            not p["lines"] or ("in" in allowed and (not p["new_count"] or "catalog" in allowed)))
        return render_template("medical_supplies_receipt.html",title="Ведомость документа — Медрасходка",
            plan=p,groups=sorted(groups.items()),csrf=csrf_token(),can_finish=can_finish,
            today=daily.today().isoformat(),selected_day=request.form.get("receipt_day","") if request.method=="POST" else p["doc"]["document_date"] or "",
            money=lambda n:format_minor(n),error=error,posted=posted),status

    @app.get(base)
    @permission_required("accounting")
    def medical_supplies_receipt(doc_id):
        return show(doc_id,posted=request.args.get("posted")=="1")

    @app.post(base)
    @permission_required("accounting")
    def medical_supplies_finish_document(doc_id):
        allowed=rights()
        if "manage" not in allowed:abort(403)
        require_csrf()
        try:
            version=inbox._str(request.form.get("version"),12,"Версия")
            if not version.isdigit():raise ValueError("Некорректная версия.")
            finish(db(),doc_id,int(version),request.form.get("plan_token",""),
                   request.form.get("receipt_day",""),g.user["id"],allowed,
                   request.form.get("confirmed")=="1",request.form.get("mode",""))
        except PermissionError:abort(403)
        except LookupError:abort(404)
        except inbox.Conflict as exc:return show(doc_id,str(exc),409)
        except (ValueError,sqlite3.Error,RuntimeError) as exc:
            message=str(exc) if isinstance(exc,ValueError) else "Не удалось провести документ. Движение не записано."
            return show(doc_id,message,400)
        return redirect(url_for("medical_supplies_receipt",doc_id=doc_id,posted="1"),code=303)
