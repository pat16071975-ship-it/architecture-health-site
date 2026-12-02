import hashlib
import json
from flask import abort, g, jsonify, request

import advertising_mis_bridge
import cash_payments
import daily_upload
import daily_upload_core as core
import upload_reconcile
import mis_source_archive
from app import audit, db, iso_now, permission_required, require_csrf

user_permissions = core.user_permissions

# Bounded multipart allowance for this importer only; the application-wide
# 2 MiB limit remains unchanged for all unrelated endpoints.
MAX_COMPLETED_HTTP_BYTES = 28 * 1024 * 1024


def _file_from_request():
    file_storage = request.files.get("completed")
    if not file_storage or not file_storage.filename:
        raise ValueError("Выберите файл «Завершённые приёмы».")
    raw = file_storage.read()
    if not raw:
        raise ValueError("Выбран пустой файл «Завершённые приёмы».")
    if len(raw) > 25 * 1024 * 1024:
        raise ValueError("Размер файла «Завершённые приёмы» превышает 25 МБ.")
    return file_storage.filename, raw


def _parse(raw, filename):
    parsed, sheet = daily_upload._parse_fixed_raw(raw, filename, "completed")
    overall, visits = parsed
    dates = sorted(str(value) for value in overall)
    if not dates:
        raise ValueError("Файл «Завершённые приёмы» не содержит дат.")
    # A single MIS file may cover any number of months or calendar years.
    # Its actual source dates (not the filename) define the import scope.
    months = sorted({value[:7] for value in dates})

    by_date = {}
    for data_date in dates:
        day_overall = {data_date: core._plain(overall.get(data_date, {}))}
        day_visits = [
            core._plain(row)
            for row in visits
            if str(row.get("date") or "") == data_date
        ]
        completed_hash = daily_upload._payload_hash(
            {
                "data_date": data_date,
                "overall": day_overall,
                "visits": day_visits,
            }
        )
        by_date[data_date] = {
            "data_date": data_date,
            "overall": day_overall,
            "visits": day_visits,
            "completed_hash": completed_hash,
        }
    return {
        "filename": filename,
        "sheet": sheet,
        "months": months,
        "dates": dates,
        "days": by_date,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
    }


def _existing_completed_dates(conn, months):
    # Include only calendar months that really occur in the uploaded source.
    # Do NOT infer that months absent from a partial file should be deleted.
    if isinstance(months, str):
        months = (months,)
    months = tuple(sorted(set(months)))
    if not months:
        return {}
    placeholders = ",".join("?" for _ in months)
    result = {}
    rows = conn.execute(
        f"""
        SELECT data_date,completed_sha256 AS completed_hash,normalized_json
        FROM daily_uploads
        WHERE substr(data_date,1,7) IN ({placeholders})
        ORDER BY data_date
        """,
        months,
    ).fetchall()
    for row in rows:
        data_date = str(row["data_date"])
        try:
            normalized = json.loads(row["normalized_json"])
        except (TypeError, ValueError):
            normalized = {}
        overall = normalized.get("overall") if isinstance(normalized, dict) else {}
        visits = normalized.get("visits") if isinstance(normalized, dict) else []
        has_completed = bool(
            any((value or {}) for value in (overall or {}).values())
            or visits
        )
        canonical_hash = daily_upload._payload_hash(
            {
                "data_date": data_date,
                "overall": overall or {},
                "visits": visits or [],
            }
        )
        result[data_date] = {
            "completed_hash": canonical_hash,
            "has_completed": has_completed,
        }
    return result


def compare_completed(existing, prepared):
    incoming = prepared["days"]
    result = {"new": [], "identical": [], "conflict": [], "removed": []}
    for data_date, day in incoming.items():
        old = existing.get(data_date)
        # A services-only stored day does not contain completed-visit evidence.
        # Adding completed visits must not demand replacement of independent services.
        if not old or not old.get("has_completed"):
            result["new"].append(data_date)
        elif str(old.get("completed_hash") or "") == str(day["completed_hash"]):
            result["identical"].append(data_date)
        else:
            result["conflict"].append(data_date)

    incoming_dates = sorted(incoming)
    incoming_set = set(incoming_dates)
    if incoming_dates:
        start_date, end_date = incoming_dates[0], incoming_dates[-1]
        for data_date, old in existing.items():
            if (
                start_date <= data_date <= end_date
                and old.get("has_completed")
                and data_date not in incoming_set
            ):
                result["removed"].append(data_date)

    for key in result:
        result[key] = sorted(result[key])
    return result


def _comparison(conn, prepared):
    return compare_completed(
        _existing_completed_dates(conn, prepared["months"]),
        prepared,
    )


def _counts(comparison):
    return {
        "new": len(comparison["new"]),
        "identical": len(comparison["identical"]),
        "conflict": len(comparison["conflict"]),
        "historical": 0,
        "removed": len(comparison["removed"]),
    }


def _merge_normalized(existing_normalized, day=None, removed=False):
    value = dict(existing_normalized or {})
    value.setdefault("items", [])
    value.setdefault("retail_items", [])
    value.setdefault("lab_invoices", [])
    if removed:
        value["doctors"] = {}
        value["manual_direction_counts"] = {
            "dent": {},
            "structure": {},
        }
        value["manual_visit_directions"] = []
        data_date = str(value.get("data_date") or "")
        value["overall"] = {data_date: {}} if data_date else {}
        value["visits"] = []
        return value

    value["data_date"] = day["data_date"]
    value["overall"] = day["overall"]
    value["visits"] = day["visits"]
    value["doctors"] = core._plain(
        daily_upload._doctor_attribution(
            value.get("visits") or [],
            value.get("items") or [],
        )
    )
    return value


def _preview():
    perms = user_permissions(g.user)
    if "upload_completed" not in perms:
        abort(403)

    filename, raw = _file_from_request()
    prepared = _parse(raw, filename)
    conn = db()
    cash_payments.init_schema(conn)
    upload_reconcile.init_schema(conn)
    comparison = _comparison(conn, prepared)
    conflicts = sorted(set(comparison["conflict"]) | set(comparison["removed"]))
    return {
        "status": "preview",
        "period": {"from": prepared["dates"][0], "to": prepared["dates"][-1]},
        "counts": _counts(comparison),
        "conflict_dates": conflicts,
        "requires_choice": bool(conflicts),
        "requires_provider_mapping": False,
        "can_replace": "upload_replace" in perms,
    }


def _read_normalized(row):
    if not row:
        return {}
    try:
        value = json.loads(row["normalized_json"])
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _insert_or_update_day(conn, prepared, data_date, actor_id, now):
    day = prepared["days"][data_date]
    existing = conn.execute(
        "SELECT * FROM daily_uploads WHERE data_date=?",
        (data_date,),
    ).fetchone()

    if existing:
        upload_reconcile.archive_daily_row(
            conn,
            existing,
            actor_id,
            "completed_source_update",
        )
        normalized = _merge_normalized(_read_normalized(existing), day=day)
        period = [{"data_date": data_date, "normalized": normalized}]
        visit_rows = daily_upload._visit_direction_rows(period, conn)
        daily_upload._apply_visit_direction_rows(period, visit_rows, {})
        normalized = period[0]["normalized"]
        revision = int(existing["revision"] or 1) + 1
        conn.execute(
            """
            UPDATE daily_uploads
            SET completed_filename=?,completed_sha256=?,normalized_json=?,
                revision=?,uploaded_by=?,uploaded_at=?
            WHERE data_date=?
            """,
            (
                prepared["filename"],
                day["completed_hash"],
                json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
                revision,
                actor_id,
                now,
                data_date,
            ),
        )
        return "replaced"

    normalized = _merge_normalized(
        {
            "data_date": data_date,
            "items": [],
            "retail_items": [],
            "lab_invoices": [],
            "doctors": {},
        },
        day=day,
    )
    period = [{"data_date": data_date, "normalized": normalized}]
    visit_rows = daily_upload._visit_direction_rows(period, conn)
    daily_upload._apply_visit_direction_rows(period, visit_rows, {})
    normalized = period[0]["normalized"]
    conn.execute(
        """
        INSERT INTO daily_uploads(
            data_date,completed_filename,services_filename,
            completed_sha256,services_sha256,normalized_json,
            revision,uploaded_by,uploaded_at
        ) VALUES(?,?,?,?,?,?,1,?,?)
        """,
        (
            data_date,
            prepared["filename"],
            "",
            day["completed_hash"],
            "",
            json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
            actor_id,
            now,
        ),
    )
    return "imported"


def _clear_removed_day(conn, prepared, data_date, actor_id, now):
    existing = conn.execute(
        "SELECT * FROM daily_uploads WHERE data_date=?",
        (data_date,),
    ).fetchone()
    if not existing:
        return
    upload_reconcile.archive_daily_row(
        conn,
        existing,
        actor_id,
        "completed_source_removed",
    )
    normalized = _merge_normalized(_read_normalized(existing), removed=True)
    empty_hash = daily_upload._payload_hash(
        {
            "data_date": data_date,
            "overall": normalized.get("overall") or {},
            "visits": [],
        }
    )
    conn.execute(
        """
        UPDATE daily_uploads
        SET completed_filename=?,completed_sha256=?,normalized_json=?,
            revision=?,uploaded_by=?,uploaded_at=?
        WHERE data_date=?
        """,
        (
            prepared["filename"],
            empty_hash,
            json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
            int(existing["revision"] or 1) + 1,
            actor_id,
            now,
            data_date,
        ),
    )


def _commit(decision=None):
    perms = user_permissions(g.user)
    if "upload_completed" not in perms:
        abort(403)

    filename, raw = _file_from_request()
    prepared = _parse(raw, filename)
    conn = db()
    cash_payments.init_schema(conn)
    upload_reconcile.init_schema(conn)
    comparison = _comparison(conn, prepared)
    has_conflict = bool(comparison["conflict"] or comparison["removed"])

    if has_conflict and decision not in {"keep_old", "use_new"}:
        raise ValueError(
            "В «Завершённых приёмах» есть отличия. Выберите "
            "«Сохранить старые» или «Загрузить новые»."
        )
    if decision == "use_new" and "upload_replace" not in perms:
        abort(403)

    if has_conflict and decision == "keep_old":
        apply_dates = set(comparison["new"])
        removed_dates = set()
    else:
        apply_dates = set(comparison["new"])
        if decision == "use_new":
            apply_dates.update(comparison["conflict"])
        removed_dates = set(comparison["removed"]) if decision == "use_new" else set()

    archive_source = mis_source_archive.specs(
        "completed", raw, filename, prepared["dates"], applied=apply_dates,
        removed=removed_dates, decision=decision, actor_id=g.user["id"],
    )
    if not apply_dates and not removed_dates:
        mis_source_archive.record_noop(conn, [archive_source])
        return {
            "status": "duplicate",
            "message": "«Завершённые приёмы» совпадают; ничего не изменено.",
        }

    backup = None
    if decision == "use_new" and has_conflict:
        backup = upload_reconcile.create_db_backup("completed-reimport")

    now = iso_now()
    conn.execute("BEGIN")
    try:
        for data_date in sorted(apply_dates):
            _insert_or_update_day(conn, prepared, data_date, g.user["id"], now)
        for data_date in sorted(removed_dates):
            _clear_removed_day(conn, prepared, data_date, g.user["id"], now)

        source = f"AZ-BAZE completed visits: {prepared['filename']}"
        changed_months = sorted({day[:7] for day in apply_dates | removed_dates})
        # Process all touched months in the SAME transaction. If a later
        # month's report or cash overlay fails, earlier writes must roll back.
        for month in changed_months:
            management = core._rebuild_management(month, source)
            cash_payments.overlay_record_map(conn, month, management)

            for data_date, record in management.items():
                conn.execute(
                    """
                    INSERT INTO report_data(date,payload,updated_by,updated_at)
                    VALUES(?,?,?,?)
                    ON CONFLICT(date) DO UPDATE SET
                        payload=excluded.payload,
                        updated_by=excluded.updated_by,
                        updated_at=excluded.updated_at
                    """,
                    (
                        data_date,
                        json.dumps(record, ensure_ascii=False, separators=(",", ":")),
                        g.user["id"],
                        now,
                    ),
                )

            cash_payments.overlay_stored_month(
                conn,
                month,
                g.user["id"],
                now,
            )
        mis_source_archive.record(conn, *archive_source[0], **archive_source[1])
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    audit(
        "completed_reports_reconciled",
        target_user_id=g.user["id"],
        details=(
            f"file={prepared['filename']}; sheet={prepared['sheet']}; "
            f"range={prepared['dates'][0]}..{prepared['dates'][-1]}; "
            f"months={','.join(prepared['months'])}; decision={decision or 'append'}; "
            f"new={len(comparison['new'])}; identical={len(comparison['identical'])}; "
            f"conflict={len(comparison['conflict'])}; removed={len(comparison['removed'])}; "
            f"backup={backup or ''}; split_completed=1"
        ),
    )

    return {
        "status": "replaced" if decision == "use_new" and has_conflict else "imported",
        "message": (
            "«Завершённые приёмы» загружены отдельно. "
            "Если «Выручка по направлениям» за эти даты уже загружена, "
            "привязка врачей пересчитана автоматически. Денежные данные сохранены независимо."
        ),
        "backup": backup,
    }


def _refresh_advertising_mis():
    conn = db()
    now = iso_now()
    try:
        conn.execute("BEGIN IMMEDIATE")
        result = advertising_mis_bridge.rebuild(conn, now)
        conn.commit()
        return {"status": "ok", "sync": result}
    except Exception as exc:
        conn.rollback()
        audit(
            "advertising_mis_sync_failed",
            target_user_id=g.user["id"],
            details=f"source=completed; error={type(exc).__name__}",
        )
        return {"status": "error", "error": type(exc).__name__}


def register_completed_upload(app):
    @app.post("/api/uploads/completed/preview")
    @permission_required("section5")
    def completed_upload_preview():
        request.max_content_length = MAX_COMPLETED_HTTP_BYTES
        require_csrf()
        try:
            return jsonify(_preview())
        except ValueError as exc:
            return jsonify({"status": "error", "message": str(exc)}), 400

    @app.post("/api/uploads/completed/commit")
    @permission_required("section5")
    def completed_upload_commit():
        request.max_content_length = MAX_COMPLETED_HTTP_BYTES
        require_csrf()
        try:
            result = _commit(request.form.get("decision") or None)
            result["advertising_sync"] = _refresh_advertising_mis()
            return jsonify(result)
        except ValueError as exc:
            return jsonify({"status": "error", "message": str(exc)}), 409
