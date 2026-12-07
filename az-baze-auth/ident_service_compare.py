"""Read-only, per-day comparison of a manual services upload with IDENT.

Never alter archived XLSX/raw rows, accepted IDENT batches, staff registry or
financial data. Never assume legacy invoice numbers equal IDENT SQL order IDs.
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, time, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
import base64
import io
import json
import re
import sqlite3

import ident_az_v2 as v2

ZONE = ZoneInfo("Asia/Novosibirsk")
SLOTS = (time(3,0), time(15,0), time(21,30))
GRACE_MINUTES = 45
MAX_DETAILS = 100


def _normal(value):
    return " ".join(str(value or "").casefold().replace("ё", "е").split())


def _amount(value):
    if value is None or isinstance(value, bool):
        raise ValueError("UNSUPPORTED_AMOUNT")
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("UNSUPPORTED_AMOUNT") from None
    if not n.is_finite():
        raise ValueError("UNSUPPORTED_AMOUNT")
    return n


def _optional_amount(value):
    # Missing optional export detail is not evidence of a zero discount.
    try:
        return _amount(value)
    except ValueError:
        return None


def _staff(value, approved):
    name = str(value or "").strip()
    matches = approved.get(name)
    if matches and len(matches) == 1:
        direction, display = next(iter(matches))
        return direction + ":" + _normal(display)
    return "unmapped:" + _normal(name)


def _records_manual(day, approved):
    payload = day["normalized"]
    records = []
    for layer in ("items", "retail_items"):
        for item in payload.get(layer) or []:
            records.append({
                "bill": str(item["invoice"]),
                "staff": _staff(item.get("staff"), approved),
                "staff_label": str(item.get("staff") or ""),
                "group": _normal(item.get("group")),
                "group_label": str(item.get("group") or ""),
                "gross": _optional_amount(item.get("gross_amount")),
                "discount": _optional_amount(item.get("discount_amount")),
                "service": _normal(item.get("service")),
                "service_label": str(item.get("service") or ""),
                "qty": _amount(item.get("qty")),
                "amount": _amount(item.get("amount")),
                "layer": layer,
            })
    return records


def _records_ident(rows, names, approved):
    records = []
    for raw in rows:
        d = json.loads(raw)["data"]
        if d["status"] != "posted":
            raise ValueError("SERVICE_NOT_POSTED")
        provider = names.get(str(d["provider_id"]))
        if not provider:
            raise ValueError("PROVIDER_NOT_IN_DICTIONARY")
        group = "/".join(str(x) for x in d["group_path"])
        layer = "retail_items" if "сопутствующие товары" in _normal(
            group + " " + d["service_name"]
        ) else "items"
        records.append({
            "bill": str(d["invoice_id"]),
            "staff": _staff(provider, approved),
            "staff_label": provider,
            "group": _normal(group),
            "group_label": group,
            "gross": _optional_amount(d.get("gross_amount")),
            "discount": _optional_amount(d.get("discount_amount")),
            "service": _normal(d["service_name"]),
            "service_label": str(d["service_name"]),
            "qty": _amount(d["quantity"]),
            "amount": _amount(d["billed_amount"]),
            "layer": layer,
        })
    return records


def _bill_multiset(rows):
    bills = defaultdict(list)
    source_ids = defaultdict(list)
    for r in rows:
        key = (r["staff"], r["group"], r["service"], r["qty"], r["amount"], r["layer"])
        bills[r["bill"]].append(key)
    counts = Counter()
    for bill, lines in bills.items():
        signature = tuple(sorted(lines))
        counts[signature] += 1
        source_ids[signature].append(bill)
    return counts, source_ids


def _strip_signature(counts, field):
    result = Counter()
    for signature, n in counts.items():
        result[tuple(sorted(tuple(x for j, x in enumerate(line) if j != field)
                                 for line in signature))] += n
    return result


def _kind(manual, automatic):
    if _strip_signature(manual, 0) == _strip_signature(automatic, 0):
        return "provider_only"
    if _strip_signature(manual, 2) == _strip_signature(automatic, 2):
        return "service_name_only"
    if _strip_signature(manual, 4) == _strip_signature(automatic, 4):
        return "amount_only"
    return "multiple_fields"


def _details(counts, ids):
    output = []
    for signature, amount in sorted(counts.items(), key=lambda x: repr(x[0])):
        if len(output) >= MAX_DETAILS:
            break
        output.append({
            "occurrences": amount,
            "source_bill_ids": sorted(ids[signature])[:10],
            "lines": [
                {"staff": line[0], "group": line[1], "service": line[2],
                 "quantity": str(line[3]), "billed_amount": str(line[4]),
                 "layer": line[5]}
                for line in signature
            ],
        })
    return output


def compare_rows(manual_rows, automatic_rows, day, snapshot_id):
    manual, manual_ids = _bill_multiset(manual_rows)
    automatic, auto_ids = _bill_multiset(automatic_rows)
    missing = manual - automatic
    extra = automatic - manual
    manual_total = sum((r["amount"] for r in manual_rows), Decimal(0))
    automatic_total = sum((r["amount"] for r in automatic_rows), Decimal(0))
    exact = not missing and not extra
    details = {
        "date": day, "snapshot_id": snapshot_id,
        "manual_bills": sum(manual.values()), "ident_bills": sum(automatic.values()),
        "matched_bills": sum((manual & automatic).values()),
        "manual_amount": str(manual_total),
        "ident_amount": str(automatic_total),
        "delta": str(automatic_total - manual_total),
        "classification": "exact" if exact else _kind(manual, automatic),
        "manual_only": _details(missing, manual_ids),
        "ident_only": _details(extra, auto_ids),
        "truncated": len(missing) > MAX_DETAILS or len(extra) > MAX_DETAILS,
    }
    return "identical" if exact else "different", details


def comparison_xlsx(filename, days):
    """Export all available discrepancy groups, without changing matching.

    Legacy invoice IDs and IDENT IDs need not identify the same bill. If
    several identical signatures exist, their IDs are candidates, not a
    fabricated one-to-one pairing. Group multiplicity and daily delta are
    the exact controls. Neither patient keys nor raw payloads are exported.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    wb = Workbook()
    summary = wb.active
    summary.title = "Итоги по дням"
    detail_headers = ("Дата", "Источник", "Группа расхождения", "Лишних счетов в группе",
        "Кандидат — счёт", "Врач", "Направление / группа", "Услуга", "Количество",
        "Сумма до скидки", "Скидка", "Ручные данные", "IDENT", "Тип позиции",
        "Снимок IDENT", "Ручной файл")
    detail_widths = (14,20,20,20,23,34,42,46,15,20,18,20,20,18,40,40)
    def add(ws, values, header=False):
        converted = []
        for value in values:
            if isinstance(value, Decimal):
                # Excel retains about 15 significant decimal digits; use
                # literal exact text beyond that limit rather than rounding.
                if len(value.normalize().as_tuple().digits) <= 15:
                    value = float(value)
                else:
                    value = format(value, "f")
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("\ufffd", value)
            converted.append(value)
        ws.append(converted)
        for cell, value in zip(ws[ws.max_row], converted):
            if isinstance(value,str):
                cell.data_type = "s"  # Never evaluate an exported formula.
            elif isinstance(value,(int,float)):
                cell.number_format = "#,##0.##########"
            if header:
                cell.font=Font(bold=True,color="FFFFFF")
                cell.fill=PatternFill("solid",fgColor="44634F")
                cell.alignment=Alignment(wrap_text=True,vertical="center")
    def finish(ws, widths):
        ws.freeze_panes="A2"
        ws.auto_filter.ref=ws.dimensions
        ws.row_dimensions[1].height=30
        for i,width in enumerate(widths,1):
            ws.column_dimensions[get_column_letter(i)].width=width
    add(summary,("Дата","Ручной файл","Снимок IDENT","Ручных счетов","Счетов IDENT",
        "Совпало счетов","Ручная сумма","IDENT сумма","Разница IDENT − ручная","Вид расхождения"),True)
    kinds={"exact":"Совпадение","provider_only":"Врач","service_name_only":"Название услуги",
           "amount_only":"Сумма","multiple_fields":"Несколько полей"}
    index=1
    detail=wb.create_sheet("Расхождения")
    add(detail,detail_headers,True)
    for result, manual, automatic in days:
        add(summary,(result["date"],filename,result["snapshot_id"],result["manual_bills"],
            result["ident_bills"],result["matched_bills"],Decimal(result["manual_amount"]),
            Decimal(result["ident_amount"]),Decimal(result["delta"]),
            kinds.get(result["classification"],"Неизвестно")))
        m,mi=_bill_multiset(manual)
        a,ai=_bill_multiset(automatic)
        for label, rows, counts, ids in (
                ("Ручная выгрузка",manual,m-a,mi),("IDENT",automatic,a-m,ai)):
            by_bill=defaultdict(list)
            for row in rows:
                by_bill[row["bill"]].append(row)
            for group_no,(signature,extra) in enumerate(sorted(counts.items(),key=lambda x:repr(x[0])),1):
                group=result["date"]+"-"+("Р" if label=="Ручная выгрузка" else "И")+"-"+str(group_no)
                for bill in sorted(ids[signature]):
                    for row in by_bill[bill]:
                        if detail.max_row>=1048576:
                            finish(detail,detail_widths)
                            index+=1
                            detail=wb.create_sheet("Расхождения "+str(index))
                            add(detail,detail_headers,True)
                        add(detail,(result["date"],label,group,extra,bill,
                            row["staff_label"],row["group_label"],row["service_label"],row["qty"],
                            row["gross"],row["discount"],row["amount"] if label=="Ручная выгрузка" else None,
                            row["amount"] if label=="IDENT" else None,
                            "Товар" if row["layer"]=="retail_items" else "Услуга",
                            result["snapshot_id"],filename))
    finish(summary,(14,40,40,18,18,18,22,22,23,26))
    finish(detail,detail_widths)
    help_sheet=wb.create_sheet("Как читать")
    for line in (
        "Разница = сумма IDENT минус ручная сумма за тот же день.",
        "Группы — точные признаки несовпавших счетов. Номер счёта указан как кандидат.",
        "Если несколько счетов имеют одинаковые признаки, нельзя установить, какой из них лишний.",
        "Число лишних счетов относится ко всей группе, его нельзя суммировать по строкам.",
        "Противоположная сторона оставлена пустой, если нет доказанной пары счетов.",
        "Пустая скидка или сумма до скидки означает отсутствие исходного поля, а не ноль.",
        "Журнал содержит все доступные расхождения; исходные данные не изменяются.",
    ):
        add(help_sheet,(line,))
    help_sheet.column_dimensions["A"].width=115
    buf=io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def compare_prepared(prepared, conn=None, store=None):
    """Compare exact manual source contents, not persisted report_data.

    Never require a manual upload to match before saving or receiving IDENT.
    """
    dates = sorted(prepared["dates"])
    result = {"status": "identical", "dates": dates, "days": [],
              "title": "Данные совпадают", "reason": None,
              "log": {"format": "az-ident-service-comparison-v1",
                      "manual_filename": prepared.get("filename", ""),
                      "days": []}}
    export_days=[]
    if not dates:
        return _unavailable(result, "В файле нет дат оказанных услуг.")
    try:
        store = store or v2.configured_store()
        if store is None:
            return _unavailable(result, "Автоматическая выгрузка IDENT ещё не подключена.")
        service_sid = next((sid for sid, reg in store.reg.streams.items()
                            if reg["dataset"] == "service_lines_v1"), None)
        provider_sid = next((sid for sid, reg in store.reg.streams.items()
                             if reg["dataset"] == "providers_v1"), None)
        if not service_sid or not provider_sid:
            return _unavailable(result, "Поток услуг или справочник IDENT не зарегистрирован.")
        # Reuse the already confirmed AZ registry (no new directions or aliases).
        import report_storage
        import ident_az_reports
        mappings, ignored = report_storage._management_doctor_provider_mappings(conn)
        approved = ident_az_reports.approved_names(mappings, ignored)
        with store.connect() as c:
            c.execute("BEGIN")
            row = c.execute(
                "SELECT snapshot_id FROM dictionary_heads WHERE stream_id=?",
                (provider_sid,)
            ).fetchone()
            if row is None:
                return _unavailable(result, "Справочник специалистов IDENT не получен.")
            providers = {
                str(r[0]): json.loads(r[1])["data"]["display_name"]
                for r in c.execute(
                    "SELECT external_id,row_json FROM snapshot_rows "
                    "WHERE stream_id=? AND snapshot_id=?",
                    (provider_sid, row[0])
                )
            }
            for day in dates:
                h = c.execute(
                    "SELECT h.full_snapshot_id,h.invalidated,s.coverage,s.applied_at,"
                    "s.start,s.end FROM day_heads h "
                    "JOIN snapshots s ON s.stream_id=h.stream_id "
                    "AND s.snapshot_id=h.full_snapshot_id "
                    "WHERE h.stream_id=? AND h.day=?",
                    (service_sid, day)
                ).fetchone()
                if h is None:
                    return _unavailable(result, "Нет автоматической выгрузки за " + day)
                if h[1] or h[2] != v2.FULL or h[3] is None:
                    return _unavailable(result, "Автоматические данные за " + day + " неполные.")
                if not h[4] <= day < h[5]:
                    return _unavailable(result, "Периоды ручной и автоматической выгрузки не совпадают: " + day)
                raw = [r[0] for r in c.execute(
                    "SELECT row_json FROM snapshot_rows "
                    "WHERE stream_id=? AND snapshot_id=? AND day=? "
                    "ORDER BY external_id", (service_sid, h[0], day)
                )]
                manual_rows = _records_manual(prepared["days"][day], approved)
                auto_rows = _records_ident(raw, providers, approved)
                state, details = compare_rows(manual_rows, auto_rows, day, h[0])
                result["days"].append({"date": day, "status": state,
                                       "snapshot_id": h[0]})
                result["log"]["days"].append(details)
                export_days.append((details,manual_rows,auto_rows))
                if state == "different":
                    result["status"] = "different"
    except ValueError as exc:
        # Only display curated diagnostic codes, never raw SQL or secrets.
        reasons={
            "UNSUPPORTED_AMOUNT": "Не удаётся сопоставить сумму услуги с точностью исходных данных.",
            "PROVIDER_NOT_IN_DICTIONARY": "В справочнике IDENT отсутствует специалист, указанный в услугах.",
            "SERVICE_NOT_POSTED": "В автоматическом снимке есть неподтверждённая услуга.",
        }
        return _unavailable(result, reasons.get(str(exc),
                            "Не удаётся разобрать одну из позиций сравниваемых услуг."))
    except (OSError, sqlite3.Error, TypeError, KeyError):
        return _unavailable(result, "Не удалось прочитать подтверждённые данные IDENT.")
    result["title"] = ("Данные совпадают" if result["status"] == "identical"
                       else "Обнаружены расхождения")
    if result["status"]=="different":
        try:
            content=comparison_xlsx(prepared.get("filename",""),export_days)
            result["download_xlsx"]={
                "filename":"AZ-IDENT-расхождения-"+dates[0]+".xlsx",
                "base64":base64.b64encode(content).decode("ascii"),
            }
        except (ValueError,TypeError,KeyError,ArithmeticError,OSError):
            # A journal export must not alter or fail an already saved upload.
            result["download_error"]="Не удалось сформировать Excel-журнал. Данные и сравнение сохранены."
    return result


def _unavailable(result, reason):
    result["status"] = "impossible"
    result["title"] = "Сравнение невозможно"
    result["reason"] = reason
    result["log"]["reason"] = reason
    return result


def _utc_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(ZONE)
    except (ValueError, TypeError):
        return None


def service_health(now=None, store=None):
    """Current freshness signal; this does not schedule or modify IDENT."""
    now = now or datetime.now(ZONE)
    if now.tzinfo is None:
        now = now.replace(tzinfo=ZONE)
    now = now.astimezone(ZONE)
    slot_day = now.date()
    clock = time(now.hour,now.minute,now.second,now.microsecond)
    reached = [t for t in SLOTS if t <= clock]
    if reached:
        slot_time = reached[-1]
    else:
        slot_day -= timedelta(days=1)
        slot_time = SLOTS[-1]
    slot = datetime.combine(slot_day, slot_time, tzinfo=ZONE)
    due = slot + timedelta(minutes=GRACE_MINUTES)
    require_day = (slot_day - timedelta(days=1) if slot_time==SLOTS[0]
                   else slot_day).isoformat()
    result = {"state": "attention", "label": "ТРЕБУЕТ ВНИМАНИЯ",
              "dataset": "service_lines_v1",
              "slot": slot.isoformat(), "expected_date": require_day,
              "last_success": None, "last_confirmed_date": None, "last_attempt": None,
              "incomplete_days": 0, "incomplete_from": None, "incomplete_to": None,
              "reason": "Нет подтверждённой автоматической выгрузки услуг.",
              "action": "Ручная загрузка не требуется. При нарушении передачи нужна техническая проверка службы."}
    try:
        store = store or v2.configured_store()
        if store is None:
            result["reason"] = "Приёмник IDENT не подключён."
            return result
        sid = next((s for s, reg in store.reg.streams.items()
                    if reg["dataset"] == "service_lines_v1"), None)
        if sid is None:
            result["reason"] = "Поток услуг IDENT не зарегистрирован."
            return result
        with store.connect() as c:
            # The latest history packet may be unrelated to the expected
            # date. Evaluate the exact day head, not the global latest packet.
            row = c.execute(
                "SELECT s.coverage,s.applied_at,s.observed_at,s.start,s.end,"
                "s.snapshot_id,s.accepted_at,h.invalidated "
                "FROM day_heads h JOIN snapshots s ON s.stream_id=h.stream_id "
                "AND s.snapshot_id=h.latest_snapshot_id WHERE h.stream_id=? AND h.day=?",
                (sid, require_day)
            ).fetchone()
            good = c.execute(
                "SELECT h.day,s.observed_at FROM day_heads h JOIN snapshots s "
                "ON s.stream_id=h.stream_id AND s.snapshot_id=h.full_snapshot_id "
                "WHERE h.stream_id=? AND h.invalidated=0 AND h.day<=? "
                "AND s.coverage='full_window' AND s.applied_at IS NOT NULL "
                "ORDER BY h.day DESC LIMIT 1", (sid, require_day)
            ).fetchone()
            if good:
                result["last_confirmed_date"], result["last_success"] = good
            incomplete = c.execute(
                "SELECT count(*),min(h.day),max(h.day) FROM day_heads h "
                "JOIN snapshots s ON s.stream_id=h.stream_id AND s.snapshot_id=h.latest_snapshot_id "
                "WHERE h.stream_id=? AND h.day<=? AND "
                "(h.invalidated<>0 OR s.coverage<>'full_window' OR s.applied_at IS NULL)",
                (sid, require_day)
            ).fetchone()
            result["incomplete_days"],result["incomplete_from"],result["incomplete_to"]=incomplete
            result["last_attempt"]=row[2] if row else None
            expected_ok=bool(row and row[0]==v2.FULL and row[1] is not None
                and not row[7] and _utc_datetime(row[2]) and _utc_datetime(row[2])>=slot
                and _utc_datetime(row[6]) and _utc_datetime(row[6])>=slot
                and row[3]<=require_day<row[4])
            if expected_ok:
                if not result["incomplete_days"]:
                    result.update(state="ok",label="Данные IDENT получены",reason=None,action=None)
                else:
                    result.update(state="updating",label="Восстановление истории IDENT",
                        reason="Услуги за "+require_day+" получены. Неполные исторические дни: "+
                        str(result["incomplete_days"])+" ("+result["incomplete_from"]+" — "+
                        result["incomplete_to"]+").",
                        action="Ручная загрузка не требуется. Повторные попытки выполняются по действующему расписанию; подтверждённые снимки сохранены.")
                return result
            if row and (row[0]!=v2.FULL or row[1] is None or row[7]):
                result["reason"]="Выгрузка услуг за "+require_day+" неполная или требует обновления."
                result["action"]="Ручная загрузка не требуется. Неполный пакет не заменяет подтверждённый снимок. Повторные попытки выполняются автоматически по расписанию."
                if now<due:
                    result.update(state="updating",label="Обновление данных IDENT")
            elif now<due:
                result.update(state="updating",label="Обновление данных IDENT",
                              reason="Ожидается завершение выгрузки за "+require_day,
                              action="Никаких действий не требуется.")
            else:
                result["reason"]=("Не получена полная выгрузка услуг IDENT после "+
                    slot.strftime("%d.%m %H:%M")+" (Новосибирск) за "+require_day)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, v2.Rejected):
        result["reason"] = "Невозможно получить состояние автоматической выгрузки IDENT."
    return result
