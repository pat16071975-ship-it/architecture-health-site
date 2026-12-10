import json
import math
import re
import secrets
import sqlite3
from datetime import date as calendar_date, timedelta
from decimal import Decimal, InvalidOperation
from flask import Response, abort, g, has_app_context, jsonify, request, session

from app import DB_PATH, SITE_ROOT, admin_required, audit, csrf_token, db, iso_now, is_owner, permission_required, user_permissions
import cash_payments
import ident_import
import paid_services
import upload_reconcile
import advertising_report
import completed_visit_totals
import doctor_service_totals
import paid_period_confirmation
import management_lab
import management_lab_recovery
import ident_az_v2
import ident_az_reports
import ident_az_refresh

MANAGEMENT_KEY = "az-management-report-v1"
MANAGEMENT_STAFF_LAYOUT_KEY = "az-management-staff-layout-v1"
# Read projection for Dashboard only. Preserve values and absent/null distinctions;
# do not replace the full management/export response or change its calculations.
DASHBOARD_FIELDS = frozenset("""
    date plan cashTotal factMedicine factLab cashUnallocated
    primary repeat dentPrimary dentRepeat clinicPrimary clinicRepeat
    dentists clinicDocs labRevenue labOrders
    paidPatientEvidenceComplete paidPatients paidDentPatients paidClinicPatients
    leadsDent leadsClinic leadsReserve marketingSources marketingSourcesAsOf
""".split())


def dashboard_projection(data):
    return {day: {key: value for key, value in record.items() if key in DASHBOARD_FIELDS}
            for day, record in data.items()}


REPORT_BLOB_KEYS = {
    "az-service-analytics-v1",
    "az-patient-transitions-v1",
    "az-clinic-primary-cost-v1",
    "az-service-extra-payments-v1",
    "az-service-salary-v1",
    "az-management-monthly-plan-v1",
    "az-advertising-costs-v1",
}
WRITABLE_BLOB_KEYS = set(REPORT_BLOB_KEYS)

REPORT_SCHEMA = """
CREATE TABLE IF NOT EXISTS report_data (
    date TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_by INTEGER,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS report_blobs (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    updated_by INTEGER,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);
"""

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _ensure_schema():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(REPORT_SCHEMA)
        ident_az_refresh.init_schema(conn)
        conn.commit()
    finally:
        conn.close()


def _require_api_csrf():
    sent = request.headers.get("X-CSRF-Token", "")
    expected = session.get("csrf", "")
    if not expected or not sent or not secrets.compare_digest(sent, expected):
        abort(400)


def _normalize_record(date, record):
    if not DATE_RE.fullmatch(date or ""):
        abort(400)
    if not isinstance(record, dict):
        abort(400)
    normalized = dict(record)
    normalized["date"] = date
    return normalized


CASH_PRESERVED_KEYS = (
    "billedMedicine", "billedLab", "billedDentists", "billedClinicDocs",
    "billedLabRevenue", "billedTotal", "cashOOO", "cashIP", "cashTotal",
    "cashUnallocated", "factMedicine", "factLab", "labRevenue", "dentists",
    "clinicDocs", "dentistsLegal", "clinicDocsLegal", "labLegal",
    "dentCashOOO", "dentCashIP", "clinicCashOOO", "clinicCashIP",
    "labCashOOO", "labCashIP", "_cash_source", "_cash_rule",
)

PAID_PRESERVED_KEYS = (
    "paidDataComplete", "paidAsOf", "paidDentists", "paidClinicDocs",
    "paidLabDocs", "paidDentistry", "paidStructure", "paidLab",
    "paidServicesTotal", "paidClassifiedTotal", "paidUnclassified",
    "serviceDebtOpening", "serviceBilled", "serviceDebtClosing",
    "paidVisitAttribution", "paidVisitMatched", "paidVisitUnmatched",
)


def _has_cash_state(record):
    return isinstance(record, dict) and (
        record.get("_cash_rule") == "positive-receipts-only-v1"
        or record.get("cashTotal") not in (None, "")
    )


def _preserve_cash_state(existing, incoming):
    result = dict(incoming)
    if _has_cash_state(existing):
        for key in CASH_PRESERVED_KEYS:
            if key in existing:
                result[key] = existing[key]
    if isinstance(existing, dict) and existing.get("paidDataComplete") is True:
        for key in PAID_PRESERVED_KEYS:
            if key in existing:
                result[key] = existing[key]
    return result


def _canonical_completed_months(conn):
    """Completed-day facts plus the latest earlier, stored MTD baseline.

    The baseline is considered only if it predates the month's first
    completed-source day. Same-day stale report_data cannot replace a
    completed-source count. No financial figures are derived here.
    """
    try:
        months = [
            str(row[0])
            for row in conn.execute(
                "SELECT DISTINCT substr(data_date,1,7) FROM daily_uploads "
                "ORDER BY data_date"
            ).fetchall()
            if row[0]
        ]
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc).lower():
            raise
        return {}
    result = {}
    for month in months:
        # Includes a confirmed prior report_data baseline only when it
        # predates the first completed-source date in this month.
        result.update(
            completed_visit_totals.management_month_to_date(conn, month)
        )
    return result


def _preserved_completed_records(conn, confirmed):
    """Keep existing live records on authoritative dates across old restores.

    Values are copied from actual stored records; no patient PII, cash or
    services are reconstructed from guessed completed-visit values.
    """
    if not confirmed:
        return {}
    preserved = {}
    for row in conn.execute(
        "SELECT date,payload FROM report_data ORDER BY date"
    ).fetchall():
        day = str(row["date"])
        if day not in confirmed:
            continue
        try:
            record = json.loads(row["payload"])
        except (TypeError, ValueError):
            continue
        if isinstance(record, dict):
            preserved[day] = record
    return preserved


def _reapply_completed_after_restore(
    conn, updated_by, updated_at, *,
    confirmed_before=None, preserved_records=None
):
    """Restore every confirmed completed MTD date, not just backup dates.

    The source-backed series includes historical pre-source MTD baselines.
    Before destructive backup replacement, the caller captures that series
    and any later live report records. An outdated backup must not remove
    today's verified completed visits.

    Existing backup rows: update only completed counters.
    Missing backup rows with live evidence: preserve exact live nonclinical
    fields and overlay completed counters.
    Missing backup AND live rows: add completed-only counters, with NO
    invented cash, paid, service, plan or doctor amounts.
    """
    confirmed = _canonical_completed_months(conn)
    if confirmed_before:
        # Live verified evidence precedes and survives the replacement.
        confirmed.update(confirmed_before)
    if not confirmed:
        return 0

    existing = {}
    for row in conn.execute(
        "SELECT date,payload FROM report_data ORDER BY date"
    ).fetchall():
        try:
            record = json.loads(row["payload"])
        except (TypeError, ValueError):
            continue
        if isinstance(record, dict):
            existing[str(row["date"])] = record

    previous = preserved_records or {}
    changed = 0
    for day in sorted(confirmed):
        original = existing.get(day)
        if original is not None:
            corrected = completed_visit_totals.overlay_counts(
                original, day, confirmed
            )
            if corrected == original:
                continue
            conn.execute(
                "UPDATE report_data SET payload=?,updated_by=?,updated_at=? "
                "WHERE date=?",
                (
                    json.dumps(corrected, ensure_ascii=False,
                               separators=(",", ":")),
                    updated_by, updated_at, day,
                ),
            )
        else:
            if day in previous:
                record = dict(previous[day])
            else:
                # This record has only a documented completed-visit layer.
                # Financial projections must not infer any cash from it.
                record = {
                    "date": day,
                    "_source": "verified_completed_visits_restore",
                    "_aggregation": "month_to_date",
                    "_completed_only": True,
                }
            corrected = completed_visit_totals.overlay_counts(
                record, day, confirmed
            )
            conn.execute(
                "INSERT INTO report_data(date,payload,updated_by,updated_at) "
                "VALUES(?,?,?,?)",
                (
                    day,
                    json.dumps(corrected, ensure_ascii=False,
                               separators=(",", ":")),
                    updated_by, updated_at,
                ),
            )
        changed += 1
    return changed


def _cash_months(conn):
    try:
        rows = conn.execute(
            "SELECT DISTINCT substr(data_date,1,7) AS month "
            "FROM cash_receipts_daily ORDER BY month"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    result = []
    for row in rows:
        try:
            value = row["month"]
        except (TypeError, IndexError):
            value = row[0]
        if value:
            result.append(str(value))
    return result


def _reapply_cash_after_restore(conn, updated_by, updated_at):
    changed = 0
    for month in _cash_months(conn):
        changed += cash_payments.overlay_stored_month(conn, month, updated_by, updated_at)
    return changed


def _reapply_paid_after_restore(conn, updated_by, updated_at):
    maps = upload_reconcile.provider_maps(conn)
    changed = 0
    for month in paid_services.snapshot_months(conn):
        changed += paid_services.overlay_stored_month(
            conn,
            month,
            updated_by,
            updated_at,
            maps["dent"],
            maps["structure"],
            maps["lab"],
            ignored=maps["ignore"],
        )
    return changed



def _management_doctor_provider_mappings(conn):
    """Use the same confirmed provider decisions for every paid period."""
    mappings = {
        "dent": dict(ident_import.DENTISTS),
        "structure": dict(ident_import.STRUCTURE_DOCTORS),
        "lab": dict(ident_import.LAB_DOCTORS),
    }
    ignored = set(ident_import.KNOWN_STAFF)
    for providers in mappings.values():
        ignored.difference_update(providers)

    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' "
        "AND name='provider_registry'"
    ).fetchone():
        for row in conn.execute(
            "SELECT source_name,display_name,direction "
            "FROM provider_registry WHERE direction<>'pending' "
            "ORDER BY source_name"
        ):
            source = str(row["source_name"])
            for providers in mappings.values():
                providers.pop(source, None)
            ignored.discard(source)
            direction = str(row["direction"])
            if direction in mappings:
                mappings[direction][source] = str(row["display_name"])
            elif direction == "ignore":
                ignored.add(source)

    # Owner-confirmed single provider (IDENT Staffs.ID_Persons 9138).
    # Raw historical XLSX may spell the SAME doctor with the old full name.
    # This is an input alias only; it creates no second staff record and keeps
    # the canonical report/display name from the existing provider_registry.
    canonical="Назыров Уктамжон Жумавоевич"
    legacy="Назыров Уктам Алиевич"
    if mappings["dent"].get("Назыров У. Ж.")==canonical:
        if legacy not in mappings["dent"] and all(
            legacy not in mappings[k] for k in ("structure","lab")
        ):
            mappings["dent"][legacy]=canonical
            ignored.discard(legacy)

    return mappings, ignored


def _paid_patient_interval(snapshot, start, end, mappings, ignored, *, membership_subset=False):
    if (
        not isinstance(snapshot, dict)
        or (snapshot.get("paid_patient_evidence_complete") is not True
            and not (membership_subset and snapshot.get("paid_patient_evidence_complete") is False))
        or not isinstance(snapshot.get("paid_patients"), dict)
    ):
        return None

    sets = {
        "medicine": set(),
        "dent": set(),
        "structure": set(),
        "lab": set(),
        "dentists": {},
        "clinicDocs": {},
    }
    unknown = set()
    for source_name, raw_tokens in snapshot.get("paid_patients", {}).items():
        source = str(source_name or "")
        tokens = {
            str(token)
            for token in (raw_tokens or [])
            if str(token or "").strip()
        }
        if not tokens:
            continue
        if source in mappings["dent"]:
            display = mappings["dent"][source]
            sets["dent"].update(tokens)
            sets["medicine"].update(tokens)
            sets["dentists"].setdefault(display, set()).update(tokens)
        elif source in mappings["structure"]:
            display = mappings["structure"][source]
            sets["structure"].update(tokens)
            sets["medicine"].update(tokens)
            sets["clinicDocs"].setdefault(display, set()).update(tokens)
        elif source in mappings["lab"]:
            sets["lab"].update(tokens)
        elif source in ignored:
            continue
        else:
            unknown.add(source)

    if unknown:
        return None

    visit_dates = {"dent": {}, "structure": {}}
    for raw_key, raw_providers in (snapshot.get("visit_links") or {}).items():
        key = str(raw_key or "")
        if "|" not in key:
            continue
        data_date, token = key.split("|", 1)
        if not data_date or not token or not start <= data_date <= end:
            continue
        providers = {str(value or "") for value in (raw_providers or [])}
        if token in sets["dent"] and any(provider in mappings["dent"] for provider in providers):
            visit_dates["dent"].setdefault(token, set()).add(data_date)
        if token in sets["structure"] and any(provider in mappings["structure"] for provider in providers):
            visit_dates["structure"].setdefault(token, set()).add(data_date)

    return {"from": start, "to": end, "sets": sets, "visitDates": visit_dates}


def _paid_report_sources(conn):
    return paid_period_confirmation.read_sources(
        conn, paid_period_confirmation.load_config(DB_PATH)
    )


def _paid_patient_intervals(conn):
    mappings, ignored = _management_doctor_provider_mappings(conn)
    unique = {}
    # Snapshot sources first, explicit period sources second. An exact period
    # takes precedence over a legacy snapshot; never add overlapping copies.
    for source in _paid_report_sources(conn):
        interval = _paid_patient_interval(
            source["payload"], source["from"], source["to"], mappings, ignored
        )
        if interval is not None:
            # Preserve the physical source start only for an exact, previously
            # approved calendar-month binding. Do not infer it from row dates.
            if source.get("confirmedMonth") == interval["from"][:7]:
                interval["confirmed_cash_start"] = source["sourceFrom"]
            unique[(interval["from"], interval["to"])] = interval
    return sorted(unique.values(), key=lambda item: (item["from"], item["to"]))


def _cover_paid_patient_range(intervals, start, end):
    exact = next(
        (item for item in intervals if item["from"] == start and item["to"] == end),
        None,
    )
    if exact:
        return [exact]

    by_start = {}
    for item in intervals:
        if item["from"] < start or item["to"] > end:
            continue
        by_start.setdefault(item["from"], []).append(item)
    for items in by_start.values():
        items.sort(key=lambda item: item["to"], reverse=True)

    memo = {}
    def cover(cursor):
        if cursor > end:
            return []
        if cursor in memo:
            return memo[cursor]
        result = None
        for item in by_start.get(cursor, []):
            next_day = (calendar_date.fromisoformat(item["to"]) + timedelta(days=1)).isoformat()
            tail = cover(next_day)
            if tail is not None:
                result = [item, *tail]
                break
        memo[cursor] = result
        return result

    return cover(start)


def _combine_paid_patient_sets(parts):
    if not parts:
        return None
    combined = {
        "medicine": set(),
        "dent": set(),
        "structure": set(),
        "lab": set(),
        "dentists": {},
        "clinicDocs": {},
        "visitDates": {"dent": {}, "structure": {}},
    }
    for part in parts:
        sets = part["sets"]
        for key in ("medicine", "dent", "structure", "lab"):
            combined[key].update(sets.get(key) or ())
        for key in ("dentists", "clinicDocs"):
            for name, tokens in sets[key].items():
                combined[key].setdefault(name, set()).update(tokens)
        for direction in ("dent", "structure"):
            for token, dates in (part.get("visitDates", {}).get(direction, {}) or {}).items():
                combined["visitDates"][direction].setdefault(token, set()).update(dates or ())
    return combined


def _combine_paid_patient_intervals(parts):
    combined = _combine_paid_patient_sets(parts)
    if combined is None:
        return None
    return {
        "medicine": len(combined["medicine"]),
        "dent": len(combined["dent"]),
        "structure": len(combined["structure"]),
        "dentists": {name: len(tokens) for name, tokens in sorted(combined["dentists"].items())},
        "clinicDocs": {name: len(tokens) for name, tokens in sorted(combined["clinicDocs"].items())},
    }


def _paid_patient_counts(conn, start, end, intervals=None):
    if not DATE_RE.fullmatch(str(start or "")) or not DATE_RE.fullmatch(str(end or "")) or start > end:
        return None
    intervals = _paid_patient_intervals(conn) if intervals is None else intervals
    parts = _cover_paid_patient_range(intervals, start, end)
    return _combine_paid_patient_intervals(parts)


def _mis_paid_patient_sets_by_month(intervals):
    """All provable MTD MIS endpoints per month; tokens never leave backend.

    A later paid report must not erase a previously provable cash timeline
    merely because a subsequent cash window has not arrived or is incomplete.
    """
    result = {}
    for end in sorted({part["to"] for part in intervals}):
        start = end[:7] + "-01"
        parts = _cover_paid_patient_range(intervals, start, end)
        combined = _combine_paid_patient_sets(parts)
        if combined is not None:
            item = {"asOf": end, "sets": combined}
            if len(parts) == 1 and parts[0].get("confirmed_cash_start"):
                item["confirmed_cash_start"] = parts[0]["confirmed_cash_start"]
            result.setdefault(end[:7], []).append(item)
    return result


def _cash_paid_patients_by_date(conn, intervals):
    """Historical MTD payer timeline from confirmed MIS membership + temporal evidence.

    MIS remains authoritative for who is an «Оплативший пациент». Cash supplies
    the payment day when the patient has a positive receipt in the month. If the
    confirmed MIS payer has no current-month cash receipt, the first linked
    service date in that direction supplies the in-month day (prepayment/deposit
    cases). If neither date is provable, only that confirmed payer is delayed to
    the confirmed endpoint; the rest of the month remains available.
    """
    months = _mis_paid_patient_sets_by_month(intervals)
    if not months:
        return {}

    try:
        rows = conn.execute(
            "SELECT data_date,payload_json FROM cash_receipts_daily ORDER BY data_date"
        ).fetchall()
    except sqlite3.OperationalError:
        return {}

    by_month = {}
    for row in rows:
        day = str(row["data_date"])
        month = day[:7]
        if month not in months:
            continue
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, ValueError):
            return {}
        by_month.setdefault(month, []).append((day, payload))

    result = {}
    # Prefer the same latest endpoint as before. If its cash evidence is
    # incomplete, try earlier independently proven endpoints for that month.
    # Never overwrite a date already reconstructed from a later valid endpoint.
    for month, membership in (
        (month, endpoint)
        for month, endpoints in months.items()
        for endpoint in reversed(endpoints)
    ):
        as_of = membership["asOf"]
        month_start = month + "-01"
        month_rows = [
            (day, payload)
            for day, payload in by_month.get(month, [])
            if month_start <= day <= as_of
        ]
        if not month_rows:
            continue

        # The owner-approved export may physically start on the first
        # transaction date, e.g. Jan 5. Only accept that same observed cash
        # boundary for the exact approved source, never an arbitrary gap.
        cash_start = month_start
        approved_start = membership.get("confirmed_cash_start")
        if (approved_start and month_start < approved_start <= as_of
                and min(day for day, _ in month_rows) == approved_start):
            cash_start = approved_start

        evidence = []
        coverage_ok = False
        incomplete_positive_day = False
        for day, payload in month_rows:
            ev = cash_payments.payer_evidence(payload)
            cash_total = float((payload or {}).get("cashTotal") or 0)
            if cash_total > 0 and ev is None:
                incomplete_positive_day = True
            if ev is not None:
                evidence.append((day, ev))
                if ev["coverageFrom"] <= cash_start and ev["coverageTo"] >= as_of:
                    coverage_ok = True
        if incomplete_positive_day:
            continue

        # Preserve the already supported single-window path. Only previously
        # uncovered months may use the union of complete imported intervals.
        combined_coverage = not coverage_ok
        if combined_coverage:
            ranges = []
            for day, ev in evidence:
                start, end = ev["coverageFrom"], ev["coverageTo"]
                try:
                    if not DATE_RE.fullmatch(start) or not DATE_RE.fullmatch(end):
                        raise ValueError("Invalid coverage dates")
                    first_day = calendar_date.fromisoformat(start)
                    last_day = calendar_date.fromisoformat(end)
                    observed_day = calendar_date.fromisoformat(day)
                    if not first_day <= observed_day <= last_day:
                        raise ValueError("Observation outside coverage")
                    ranges.append((first_day, last_day))
                except (TypeError, ValueError):
                    ranges = []
                    break
            cursor = calendar_date.fromisoformat(cash_start)
            target = calendar_date.fromisoformat(as_of)
            for first_day, last_day in sorted(ranges):
                if last_day < cursor:
                    continue
                if first_day > cursor:
                    break
                if last_day >= target:
                    coverage_ok = True
                    break
                cursor = last_day + timedelta(days=1)
        if not coverage_ok:
            continue

        mis = membership["sets"]
        visit_dates = mis.get("visitDates") or {"dent": {}, "structure": {}}

        cash_dates = {"all": {}, "dent": {}, "structure": {}, "unallocated": {}}
        for day, ev in evidence:
            for token in ev["all"]:
                if token in mis["medicine"]:
                    cash_dates["all"].setdefault(token, set()).add(day)
            for direction in ("dent", "structure", "unallocated"):
                for token in ev[direction]:
                    if token in mis["medicine"]:
                        cash_dates[direction].setdefault(token, set()).add(day)

        placed = {"dent": {}, "structure": {}}
        for direction in ("dent", "structure"):
            for token in mis[direction]:
                day = ident_az_reports.paid_patient_day(token, direction, cash_dates, visit_dates)
                # A confirmed MIS payer with no provable intra-month event must
                # not erase the whole month. Delay only that token to the exact
                # confirmed endpoint. This preserves a conservative MTD timeline
                # before the endpoint and the exact confirmed month-end set.
                if day is None or not month_start <= day <= as_of:
                    day = as_of
                placed[direction][token] = day

        events = {}
        for direction in ("dent", "structure"):
            for token, day in placed[direction].items():
                events.setdefault(day, {"dent": set(), "structure": set()})[direction].add(token)

        cumulative = {"medicine": set(), "dent": set(), "structure": set()}
        snapshots = {}
        current = calendar_date.fromisoformat(cash_start)
        end_date = calendar_date.fromisoformat(as_of)
        while current <= end_date:
            day = current.isoformat()
            event = events.get(day)
            if event:
                cumulative["dent"].update(event["dent"])
                cumulative["structure"].update(event["structure"])
                cumulative["medicine"].update(event["dent"] | event["structure"])

            snapshots[day] = {
                "from": month_start,
                "to": day,
                "asOf": day,
                "medicine": len(cumulative["medicine"]),
                "dent": len(cumulative["dent"]),
                "structure": len(cumulative["structure"]),
            }
            current += timedelta(days=1)

        final = snapshots.get(as_of)
        if not final:
            continue
        if (
            cumulative["medicine"] != mis["medicine"]
            or cumulative["dent"] != mis["dent"]
            or cumulative["structure"] != mis["structure"]
        ):
            continue

        if combined_coverage or as_of != months[month][-1]["asOf"]:
            # Fragmented coverage and earlier-endpoint fallback only fill gaps.
            # Retain exact MIS endpoints, including existing doctor counts.
            snapshots = {
                day: row for day, row in snapshots.items()
                if not _cover_paid_patient_range(intervals, month_start, day)
            }
        for day, snapshot in snapshots.items():
            result.setdefault(day, snapshot)
    return result

def _management_paid_patients_by_date(conn, intervals=None):
    """Every provable MTD endpoint; cash timeline adds arbitrary dates only after reconciliation."""
    intervals = _paid_patient_intervals(conn) if intervals is None else intervals
    result = {}
    for end in sorted({part["to"] for part in intervals}):
        start = end[:7] + "-01"
        counts = _paid_patient_counts(conn, start, end, intervals)
        if counts is not None:
            result[end] = {"from": start, "to": end, "asOf": end, **counts}
    # Reconciled cash dates are stronger temporal evidence than a month-end MIS
    # snapshot, while the MIS still defines the paid-patient membership.
    result.update(_cash_paid_patients_by_date(conn, intervals))
    return dict(sorted(result.items()))


def _historical_paid_cash_by_date(conn, payer_dates, integration=None, intervals=None):
    """Exact archived cash numerators for confirmed MTD payer dates.

    Read-only fallback: sparse transaction dates may be covered by an explicitly
    declared export period. Missing/invalid coverage or directional money is
    unknown, never zero. No patient tokens or provider names leave this view.
    Existing exact report_data money remains authoritative in the renderer.
    """
    if not payer_dates:
        return {}
    try:
        rows = conn.execute(
            "SELECT data_date,payload_json FROM cash_receipts_daily ORDER BY data_date"
        ).fetchall()
    except sqlite3.OperationalError:
        rows=[]

    def cents(value):
        if value is None or isinstance(value, bool) or value == "":
            raise ValueError("Missing amount")
        number = Decimal(str(value)) * 100
        if not number.is_finite() or number != number.to_integral_value() or not 0 <= number <= 9007199254740991:
            raise ValueError("Invalid amount")
        return int(number)

    def direction(payload, key):
        values = payload.get(key)
        if not isinstance(values, dict):
            raise ValueError("Missing direction")
        return sum(cents(value) for value in values.values())

    by_month = {}
    for day, raw in rows:
        day = str(day)
        if not DATE_RE.fullmatch(day):
            continue
        entry = None
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("Invalid cash source")
            ev = cash_payments.payer_evidence(payload)
            if ev is None:
                raise ValueError("Missing export coverage")
            first = calendar_date.fromisoformat(ev["coverageFrom"])
            last = calendar_date.fromisoformat(ev["coverageTo"])
            observed = calendar_date.fromisoformat(day)
            if not first <= observed <= last:
                raise ValueError("Invalid coverage")
            cash = tuple(cents(payload[key]) for key in ("cashTotal", "cashOOO", "cashIP"))
            if cash[0] != cash[1] + cash[2]:
                raise ValueError("Invalid legal split")
            money = (cents(payload["factMedicine"]), direction(payload, "dentists"),
                     direction(payload, "clinicDocs"))
            if any(value > cash[0] for value in money):
                raise ValueError("Invalid medical amount")
            entry = (first, last, cash, money)
        except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation, OverflowError):
            pass
        by_month.setdefault(day[:7], []).append((day, entry))

    approved_starts = {}
    for part in (_paid_patient_intervals(conn) if intervals is None else intervals):
        if part.get("confirmed_cash_start"):
            approved_starts[part["from"][:7]] = part["confirmed_cash_start"]

    automatic = {
        row["date"]: row for row in (integration or {}).get("cash_core_days", [])
        if isinstance(row, dict) and isinstance(row.get("date"), str)
    }
    result = {}
    for day in sorted(payer_dates):
        month = day[:7]
        try:
            start = calendar_date.fromisoformat(month + "-01")
            target = calendar_date.fromisoformat(day)
        except (ValueError, TypeError):
            continue
        # Complete automatic cash directions are independent of any XLSX
        # and take precedence over archive money for this exact endpoint.
        auto=automatic.get(day,{})
        if isinstance(auto.get("cash_report"),dict):
            try:
                payload=auto["cash_report"]
                med=cents(payload["factMedicine"])
                dent=direction(payload,"dentists")
                structure=direction(payload,"clinicDocs")
                total=cents(auto["cashTotal"])
                if med!=dent+structure or med>total:
                    raise ValueError("Invalid automatic cash direction")
                result[day]={"from":month+"-01","to":day,"asOf":day,
                             "medicine":med/100,"dent":dent/100,"structure":structure/100}
                continue
            except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError):
                continue
        selected = [(observed, entry) for observed, entry in by_month.get(month, []) if observed <= day]
        entries = [entry for _, entry in selected]
        if not entries or any(entry is None for entry in entries):
            continue
        cursor = start
        approved_start = approved_starts.get(month)
        if (approved_start and month+"-01" < approved_start <= day
                and min(observed for observed, _ in selected) == approved_start):
            cursor = calendar_date.fromisoformat(approved_start)
        for first, last in sorted((entry[0], entry[1]) for entry in entries):
            if last < cursor:
                continue
            if first > cursor:
                break
            cursor = last + timedelta(days=1)
            if cursor > target:
                break
        if cursor <= target:
            continue
        cash = tuple(sum(entry[2][i] for entry in entries) for i in range(3))
        money = tuple(sum(entry[3][i] for entry in entries) for i in range(3))
        if max(cash + money) > 9007199254740991:
            continue
        # A newer confirmed automatic fiscal total which disagrees with the
        # archived total cannot supply a matching historical directional ratio.
        if day in automatic:
            try:
                current = tuple(cents(automatic[day][key]) for key in ("cashTotal", "cashOOO", "cashIP"))
            except (ValueError, TypeError, KeyError, InvalidOperation):
                continue
            if current != cash:
                continue
        result[day] = {"from": month + "-01", "to": day, "asOf": day,
                       **dict(zip(("medicine", "dent", "structure"), (n / 100 for n in money)))}
    return result


def _management_ident_projection(status, owner):
    """Owner sees operational diagnostics; staff receive only report inputs."""
    if status is None or owner:
        return status
    return {
        "service_state": "automatic_ready" if status.get("service_state") == "automatic_ready" else "unavailable",
        "automatic_days": [
            {"date": row["date"], "observed_at": row["observed_at"]}
            for row in status.get("automatic_days", [])
            if isinstance(row, dict) and "date" in row and "observed_at" in row
        ],
        **{key: status.get(key, []) for key in (
            "cash_core_days", "billed_core_days", "completed_visit_days"
        )},
    }


def _overlay_paid_patient_counts(record, record_date, payer_counts):
    # These are derived read-view fields, never a fallback stored count.
    for key in ("paidPatientEvidenceComplete", "paidPatients", "paidDentPatients",
                "paidClinicPatients", "paidDentPatientsByDoctor",
                "paidClinicPatientsByDoctor", "paidPatientPeriodFrom", "paidPatientPeriodTo"):
        record.pop(key, None)
    if payer_counts is not None:
        record["paidPatientPeriodFrom"] = record_date[:7] + "-01"
        record["paidPatientPeriodTo"] = record_date
        record["paidPatientEvidenceComplete"] = all(
            type(payer_counts.get(key)) is int for key in ("medicine","dent","structure"))
        record["paidPatients"] = payer_counts["medicine"]
        record["paidDentPatients"] = payer_counts["dent"]
        record["paidClinicPatients"] = payer_counts["structure"]
        if "dentists" in payer_counts:
            record["paidDentPatientsByDoctor"] = payer_counts["dentists"]
        if "clinicDocs" in payer_counts:
            record["paidClinicPatientsByDoctor"] = payer_counts["clinicDocs"]


def _scoped_automatic_paid_counts(source, mappings, ignored):
    """Publish an exact count only when all possible members are confirmed.

    Keep the existing provider mapping and distinct-patient union rules.
    Unknown membership is a non-numeric state, not a lower or upper bound.
    Incomplete amounts in other scopes do not suppress independent exact
    membership. Never expose private keys or numerical approximations.
    """
    first,end=source["from"],source["to"]
    certain=_paid_patient_interval(source["payload"],first,end,mappings,ignored,membership_subset=True)
    uncertain=_paid_patient_interval(source["uncertain"],first,end,mappings,ignored,membership_subset=True)
    if certain is None or uncertain is None:
        return None
    known=_combine_paid_patient_sets([certain])
    possible=_combine_paid_patient_sets([certain,uncertain])
    wild=set(source["unmapped"])
    counts={};unknown_scopes=[]
    for key in ("medicine","dent","structure"):
        counts[key]=len(known[key]) if known[key]==(possible[key]|wild) else None
        if counts[key] is None:
            unknown_scopes.append(key)
    for key,direction in (("dentists","dent"),("clinicDocs","structure")):
        counts[key]={}
        for name in set(known[key])|set(possible[key])|set(mappings[direction].values()):
            members=known[key].get(name,set())
            candidates=possible[key].get(name,set())|wild
            if members==candidates:
                counts[key][name]=len(members)
    if unknown_scopes:
        counts["payerUnknownScopes"]=unknown_scopes
    return counts


def _apply_automatic_paid_periods(data, payer_by_date, periods, mappings, ignored):
    """Use the original membership/direction/union calculator on exact Q08 input.

    Do not combine old name-hash tokens with IDENT patient keys, expand a
    period into daily guesses, or change any cash numerator. No stored record
    is created for a date which exists only in the automatic paid read view.
    """
    applied = []
    for source in periods:
        first, end = source["from"], source["to"]
        if first != end[:7] + "-01":
            continue
        if source.get("scope_inventory"):
            counts=_scoped_automatic_paid_counts(source,mappings,ignored)
            if counts is None:
                continue
            # A confirmed automatic count wins independently in each scope.
            # An incomplete automatic subset must not erase a previously
            # exact archived count. Never merge patient identities or
            # substitute an approximate denominator for an exact one.
            prior=payer_by_date.get(end,{})
            unknown_scopes=counts.get("payerUnknownScopes",[])
            for key in ("medicine","dent","structure"):
                if counts[key] is None and type(prior.get(key)) is int:
                    counts[key]=prior[key]
                    if key in unknown_scopes:
                        unknown_scopes.remove(key)
            for key in ("dentists","clinicDocs"):
                counts[key]={**(prior.get(key) or {}),**counts[key]}
            if not unknown_scopes:
                counts.pop("payerUnknownScopes",None)
        else:
            interval = _paid_patient_interval(source["payload"], first, end, mappings, ignored)
            if interval is None:
                continue
            counts = _combine_paid_patient_intervals([interval])
            if counts is None:
                continue
        payer_by_date[end] = {"from": first, "to": end, "asOf": end, **counts}
        if end in data:
            _overlay_paid_patient_counts(data[end], end, counts)
        applied.append(end)
    return applied


def _management_paid_patients_monthly(conn, intervals=None, payer_by_date=None):
    # A late incremental slice can extend an earlier MTD source. It need not
    # itself begin on day 1; the complete covering is proven above.
    result = {}
    rows = (_management_paid_patients_by_date(conn, intervals)
            if payer_by_date is None else payer_by_date)
    for end, row in sorted(rows.items()):
        result[end[:7]] = {key: value for key, value in row.items()
                          if key not in ("from", "to")}
    return result


def _management_paid_doctor_keys(summary, mappings):
    """Align the paid source with the existing UI's stable doctor key.

    Both spellings refer to the owner-confirmed provider 9138. Preserve
    source storage and the service projection; normalize only the paid
    report output. Never sum two ambiguous display keys.
    """
    dentists = dict(summary["dentists"])
    legacy = "Назыров Уктам Алиевич"
    canonical = "Назыров Уктамжон Жумавоевич"
    if (mappings["dent"].get("Назыров У. Ж.") == canonical
            and mappings["dent"].get(legacy) == canonical
            and canonical in dentists and legacy not in dentists):
        dentists[legacy] = dentists.pop(canonical)
    return dentists


def _management_doctor_paid_snapshots(conn):
    """Read the original amounts using the same reporting period as payers."""
    mappings, ignored = _management_doctor_provider_mappings(conn)
    result = {}
    for source in _paid_report_sources(conn):
        if source["kind"] != "snapshot":
            continue
        snapshot = source["payload"]
        try:
            summary = paid_services.direction_summary(
                snapshot, mappings["dent"], mappings["structure"], mappings["lab"],
                ignored=ignored,
            )
        except (TypeError, ValueError, AttributeError):
            continue
        if summary["unknownProviders"] or any(
            not math.isfinite(value)
            for key in ("dentists", "clinicDocs", "labDocs")
            for value in summary[key].values()
        ):
            continue
        result.setdefault(source["from"][:7], []).append({
            "asOf": source["to"],
            "dentists": _management_paid_doctor_keys(summary, mappings), "clinicDocs": summary["clinicDocs"],
        })
    for rows in result.values():
        rows.sort(key=lambda row: row["asOf"])
    return result


def _management_doctor_paid_periods(conn):
    """Whole source amounts; an approved month does not invent payment days."""
    mappings, ignored = _management_doctor_provider_mappings(conn)
    result = []
    for source in _paid_report_sources(conn):
        if source["kind"] != "period":
            continue
        try:
            summary = paid_services.direction_summary(
                source["payload"], mappings["dent"], mappings["structure"], mappings["lab"],
                ignored=ignored,
            )
        except (TypeError, ValueError, AttributeError):
            continue
        if summary["unknownProviders"] or any(
            not math.isfinite(value)
            for key in ("dentists", "clinicDocs", "labDocs")
            for value in summary[key].values()
        ):
            continue
        result.append({
            "from": source["from"], "to": source["to"],
            "dentists": _management_paid_doctor_keys(summary, mappings), "clinicDocs": summary["clinicDocs"],
        })
    return result


def _read_report_file(name):
    path = SITE_ROOT / "reports" / name
    if not path.exists():
        abort(404)
    return path.read_text(encoding="utf-8")


def _render_reports_menu():
    return _read_report_file("menu.html")


def _storage_map():
    rows = db().execute(
        "SELECT key, payload FROM report_blobs WHERE key IN ({}) ORDER BY key".format(
            ",".join("?" for _ in REPORT_BLOB_KEYS)
        ),
        tuple(sorted(REPORT_BLOB_KEYS)),
    ).fetchall()
    return {row["key"]: row["payload"] for row in rows}


def management_monthly_plans():
    row = db().execute(
        "SELECT payload FROM report_blobs WHERE key=?",
        ("az-management-monthly-plan-v1",),
    ).fetchone()
    if not row:
        return {}
    try:
        parsed = json.loads(row["payload"])
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict) or parsed.get("version") != 1:
        return {}
    months = parsed.get("months")
    if not isinstance(months, dict):
        return {}
    result = {}
    for month, raw in months.items():
        month = str(month)
        if not MONTH_RE.fullmatch(month) or isinstance(raw, bool):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value) or value < 0:
            continue
        result[month] = int(value) if value.is_integer() else value
    return result


def _validate_blob_payload(key, payload):
    if key not in REPORT_BLOB_KEYS or not isinstance(payload, str):
        abort(400)
    if len(payload.encode("utf-8")) > 1_500_000:
        abort(400)
    try:
        parsed = json.loads(payload)
    except (TypeError, ValueError):
        abort(400)
    if not isinstance(parsed, dict):
        abort(400)

    if key == "az-service-analytics-v1":
        if not isinstance(parsed.get("directions"), dict) or not isinstance(parsed.get("months"), list):
            abort(400)
    elif key == "az-patient-transitions-v1":
        if not isinstance(parsed.get("levels"), dict) or not parsed.get("dataEnd"):
            abort(400)
    elif key == "az-clinic-primary-cost-v1":
        if not isinstance(parsed.get("months"), list) or not isinstance(parsed.get("primaryPatients"), list):
            abort(400)
    elif key == "az-management-monthly-plan-v1":
        if parsed.get("version") != 1 or not isinstance(parsed.get("months"), dict):
            abort(400)
        months = {}
        for month, raw in parsed["months"].items():
            month = str(month)
            if not MONTH_RE.fullmatch(month) or isinstance(raw, bool):
                abort(400)
            try:
                value = float(raw)
            except (TypeError, ValueError):
                abort(400)
            if not math.isfinite(value) or value < 0 or value > 1_000_000_000_000:
                abort(400)
            months[month] = int(value) if value.is_integer() else value
        parsed = {"version": 1, "months": months}
    elif key == "az-advertising-costs-v1":
        try:
            parsed = advertising_report._normalize_hierarchical_cost_store(parsed)
        except ValueError:
            abort(400)
    elif key in {"az-service-extra-payments-v1", "az-service-salary-v1"}:
        if not any(name in parsed for name in ("Стоматология", "Клиника", "Лаборатория")):
            abort(400)

    return json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))


def _management_staff_source_names(conn):
    result = {"dentists": [], "clinicDocs": []}
    seen = {"dentists": set(), "clinicDocs": set()}

    def append(kind, name):
        name = str(name or "").strip()
        if not name or name in seen[kind]:
            return
        seen[kind].add(name)
        result[kind].append(name)

    mappings, _ignored = _management_doctor_provider_mappings(conn)
    for name in mappings.get("dent", {}).values():
        append("dentists", name)
    for name in mappings.get("structure", {}).values():
        append("clinicDocs", name)

    rows = conn.execute(
        "SELECT payload FROM report_data ORDER BY date"
    ).fetchall()
    for row in rows:
        try:
            record = json.loads(row["payload"])
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        for kind in ("dentists", "clinicDocs"):
            values = record.get(kind)
            if isinstance(values, dict):
                for name in values:
                    append(kind, name)

    return result


def _normalize_management_staff_layout(payload, conn, strict=True):
    if not isinstance(payload, dict) or payload.get("version") != 1:
        abort(400)
    raw_directions = payload.get("directions")
    if not isinstance(raw_directions, dict):
        abort(400)
    if set(raw_directions) - {"dentists", "clinicDocs"}:
        if strict:
            abort(400)

    source = _management_staff_source_names(conn)
    normalized = {}

    for kind in ("dentists", "clinicDocs"):
        source_names = source[kind]
        allowed = set(source_names)
        config = raw_directions.get(kind) or {}
        if not isinstance(config, dict):
            abort(400)

        raw_order = config.get("order") or []
        raw_hidden = config.get("hidden") or []
        if not isinstance(raw_order, list) or not isinstance(raw_hidden, list):
            abort(400)
        if len(raw_order) > 1000 or len(raw_hidden) > 1000:
            abort(400)

        def clean(values):
            out = []
            seen_names = set()
            for raw in values:
                if not isinstance(raw, str):
                    abort(400)
                name = raw.strip()
                if not name or len(name) > 240:
                    if strict:
                        abort(400)
                    continue
                if name not in allowed:
                    if strict:
                        abort(400)
                    continue
                if name in seen_names:
                    continue
                seen_names.add(name)
                out.append(name)
            return out

        order = clean(raw_order)
        hidden = clean(raw_hidden)
        hidden_set = set(hidden)

        visible_order = [name for name in order if name not in hidden_set]
        hidden_order = [name for name in order if name in hidden_set]

        for name in source_names:
            if name not in visible_order and name not in hidden_order:
                visible_order.append(name)

        order = visible_order + hidden_order
        normalized[kind] = {
            "order": order,
            "hidden": hidden_order,
        }

    return {"version": 1, "directions": normalized}


def _load_management_staff_layout(conn):
    source = _management_staff_source_names(conn)
    default = {
        "version": 1,
        "directions": {
            "dentists": {"order": [], "hidden": []},
            "clinicDocs": {"order": [], "hidden": []},
        },
    }
    row = conn.execute(
        "SELECT payload,updated_at FROM report_blobs WHERE key=?",
        (MANAGEMENT_STAFF_LAYOUT_KEY,),
    ).fetchone()
    if not row:
        return default, None

    try:
        parsed = json.loads(row["payload"])
        normalized = _normalize_management_staff_layout(
            parsed,
            conn,
            strict=False,
        )
    except Exception:
        return default, row["updated_at"]
    return normalized, row["updated_at"]


def _current_user_is_admin():
    try:
        return bool(g.user["is_admin"])
    except (KeyError, IndexError, TypeError):
        return False


def _script_json(value):
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def _server_bootstrap_script():
    storage_json = _script_json(_storage_map())
    sync_keys_json = _script_json(sorted(WRITABLE_BLOB_KEYS))
    csrf_json = _script_json(csrf_token())
    return f"""<script>
(() => {{
  const serverStorage={storage_json};
  const syncKeys=new Set({sync_keys_json});
  const csrf={csrf_json};
  const nativeSet=Storage.prototype.setItem;
  const nativeRemove=Storage.prototype.removeItem;

  Object.entries(serverStorage).forEach(([key,value]) => {{
    try {{ nativeSet.call(localStorage,key,String(value)); }} catch (error) {{ console.error(error); }}
  }});
  try {{ sessionStorage.setItem('az-management-auth-v1','1'); }} catch (error) {{}}

  Storage.prototype.setItem=function(key,value) {{
    nativeSet.call(this,key,value);
    let isLocal=false;
    try {{ isLocal=this===window.localStorage; }} catch (error) {{}}
    if(!isLocal || !syncKeys.has(String(key))) return;
    fetch('/api/reports/storage/'+encodeURIComponent(String(key)), {{
      method:'PUT',
      credentials:'same-origin',
      headers:{{'Content-Type':'application/json','X-CSRF-Token':csrf}},
      body:JSON.stringify({{payload:String(value)}})
    }}).catch(error => console.error('AZ report server sync failed',error));
  }};

  Storage.prototype.removeItem=function(key) {{
    nativeRemove.call(this,key);
    let isLocal=false;
    try {{ isLocal=this===window.localStorage; }} catch (error) {{}}
    if(!isLocal || !syncKeys.has(String(key))) return;
    fetch('/api/reports/storage/'+encodeURIComponent(String(key)), {{
      method:'DELETE',
      credentials:'same-origin',
      headers:{{'X-CSRF-Token':csrf}}
    }}).catch(error => console.error('AZ report server sync failed',error));
  }};
}})();
</script>"""


def _inject_bootstrap(html):
    return html.replace("<head>", "<head>\n" + _server_bootstrap_script(), 1)


def _render_services():
    return _inject_bootstrap(_read_report_file("services.html"))


def _render_services_base():
    html = _inject_bootstrap(_read_report_file("services-base.html"))
    html = html.replace(
        '<button id="logoutBtn" class="btn">Выйти</button>',
        '<a class="btn" href="/reports/">К отчётам</a>'
        '<a class="btn" href="/">На главную</a>'
        '<button id="logoutBtn" class="btn hidden" style="display:none">Выйти</button>',
    )
    return html


def _render_transitions():
    html = _inject_bootstrap(_read_report_file("transitions.html"))
    html = html.replace('<div id="loginView" class="login">', '<div id="loginView" class="login hidden">')
    html = html.replace('<div id="appView" class="app hidden">', '<div id="appView" class="app">')
    html = html.replace(
        '<a class="btn" href="./">Управленческий отчёт</a>\n      <button id="logoutBtn" class="btn">Выйти</button>',
        '<a class="btn" href="/reports/">К отчётам</a>\n'
        '      <a class="btn" href="/">На главную</a>\n'
        '      <button id="logoutBtn" class="btn hidden" style="display:none">Выйти</button>',
    )
    html = html.replace(
        '<script src="./transitions-page.js?v=20260904-1"></script>',
        '<script>sessionStorage.setItem("az-management-auth-v1","1");</script>\n'
        '<script src="./transitions-page.js?v=20260904-1"></script>',
    )
    return html


def _render_server_reports():
    html = _read_report_file("index.html")
    html = html.replace("<head>", '<head>\n<base href="/reports/">', 1)

    html = html.replace('<div id="loginView" class="login">', '<div id="loginView" class="login hidden">')
    html = html.replace('<div id="appView" class="app hidden">', '<div id="appView" class="app">')
    html = html.replace(
        '<div><div class="title">Управленческий отчёт</div><div class="muted">Ручной режим ввода данных</div></div>',
        '<div><div class="title">Управленческий отчёт</div><div class="muted">Данные хранятся на сервере AZ-BAZE</div></div>'
    )
    html = html.replace(
        '<button id="logoutBtn" class="btn">Выйти</button>',
        '<button id="logoutBtn" class="btn hidden" style="display:none">Выйти</button>',
    )
    html = html.replace(
        '<button id="deleteBtn" class="btn warn">Удалить запись</button>',
        '<button id="deleteBtn" class="btn warn hidden" style="display:none">Удалить запись</button>',
    )
    html = html.replace(
        '<button class="btn" disabled title="Добавим на следующем этапе">Импорт из МИС</button>',
        '',
    )
    html = html.replace(
        '<div class="notice">Временный режим: данные сохраняются только в этом браузере на этом устройстве. Для реальной многопользовательской работы следующим этапом нужен закрытый серверный контур.</div>',
        '<div class="notice">Данные отчёта хранятся централизованно на сервере AZ-BAZE и доступны после авторизации.</div>'
    )
    html = html.replace(
        '<div class="danger-note">Логин на этой временной статической странице защищает интерфейс только от случайного доступа. Перед хранением реальных управленческих данных в интернете авторизацию и данные нужно перенести на сервер.</div>',
        '<div class="danger-note">Резервную копию можно скачать в любой момент. Восстановление копии полностью заменяет серверные данные управленческого отчёта.</div>'
    )

    old_store = """function loadStore(){try{return JSON.parse(localStorage.getItem(STORAGE_KEY)||'{}')}catch{return {}}}
function saveStore(v){localStorage.setItem(STORAGE_KEY,JSON.stringify(v))}"""
    new_store = """let SERVER_STORE={},REPORT_CSRF='',DOCTOR_PAID_SNAPSHOTS={},DOCTOR_PAID_PERIODS=[],DOCTOR_SERVICE_DAYS=[],LAB_PAID_PERIODS=[],LAB_SERVICE_DAYS=[],PAID_PATIENTS_MONTHLY={},PAID_PATIENTS_BY_DATE={},PAID_CASH_BY_DATE={},MANAGEMENT_STAFF_LAYOUT={version:1,directions:{}},CAN_EDIT_MANAGEMENT_STAFF_LAYOUT=false,IDENT_INTEGRATION=null;
function loadStore(){return SERVER_STORE}
function saveStore(v){SERVER_STORE=v}
async function reportApi(url,options={}){
  const opts={credentials:'same-origin',...options};
  const method=(opts.method||'GET').toUpperCase();
  opts.headers={...(opts.headers||{})};
  if(opts.body&&!opts.headers['Content-Type'])opts.headers['Content-Type']='application/json';
  if(method!=='GET'&&method!=='HEAD')opts.headers['X-CSRF-Token']=REPORT_CSRF;
  const response=await fetch(url,opts);
  if(response.status===401){location.href='/login?next='+encodeURIComponent(location.pathname);throw new Error('auth required')}
  if(!response.ok){const text=await response.text();throw new Error(text||('HTTP '+response.status))}
  return response.status===204?null:response.json();
}
async function loadServerStore(){
  const payload=await reportApi('/api/reports/data');
  SERVER_STORE=payload.data||{};
  DOCTOR_PAID_SNAPSHOTS=payload.doctorPaidSnapshots||{};
  DOCTOR_PAID_PERIODS=Array.isArray(payload.doctorPaidPeriods)?payload.doctorPaidPeriods:[];
  DOCTOR_SERVICE_DAYS=Array.isArray(payload.doctorServiceDays)?payload.doctorServiceDays:[];
  LAB_PAID_PERIODS=Array.isArray(payload.laboratoryPaidPeriods)?payload.laboratoryPaidPeriods:[];
  LAB_SERVICE_DAYS=Array.isArray(payload.laboratoryServiceDays)?payload.laboratoryServiceDays:[];
  PAID_PATIENTS_MONTHLY=payload.paidPatientsMonthly||{};
  PAID_PATIENTS_BY_DATE=payload.paidPatientsByDate||{};
  PAID_CASH_BY_DATE=payload.paidCashByDate||{};
  MANAGEMENT_STAFF_LAYOUT=payload.managementStaffLayout||{version:1,directions:{}};
  CAN_EDIT_MANAGEMENT_STAFF_LAYOUT=!!payload.canEditManagementStaffLayout;
  REPORT_CSRF=payload.csrf||'';
  IDENT_INTEGRATION=payload.identIntegration||null;
  // Read-only projection. Never turn billed service amounts into paid fields.
  window.azManagementIdentDaily?.configure(DOCTOR_SERVICE_DAYS,IDENT_INTEGRATION,LAB_SERVICE_DAYS);
  if(typeof syncProviderNames==='function'){
    syncProviderNames(SERVER_STORE);
    Object.values(DOCTOR_PAID_SNAPSHOTS).forEach(rows=>
      rows.forEach(r=>syncProviderNames({[r.asOf]:{dentists:r.dentists,clinicDocs:r.clinicDocs}})));
    DOCTOR_SERVICE_DAYS.forEach(r=>syncProviderNames({[r.date]:{dentists:r.dentists,clinicDocs:r.clinicDocs}}));
    DOCTOR_PAID_PERIODS.forEach(r=>
      syncProviderNames({[r.to]:{dentists:r.dentists,clinicDocs:r.clinicDocs}}));
  }
  if(typeof renderStructure==='function')renderStructure();
  window.dispatchEvent(new CustomEvent('az-management-staff-layout-loaded'));
}"""
    html = html.replace(old_store, new_store)

    old_save = """function saveDate(){const r=collectRecord();if(!r.date)return;const store=loadStore();store[r.date]=r;saveStore(store);fillRecord(r);$('#status').textContent='Сохранено в этом браузере: '+new Date(r.date+'T12:00:00').toLocaleString('ru-RU');}"""
    new_save = """async function saveDate(){const r=collectRecord();if(!r.date)return;try{const result=await reportApi('/api/reports/data/'+encodeURIComponent(r.date),{method:'PUT',body:JSON.stringify(r)});const saved=result?.record||r;SERVER_STORE[r.date]=saved;fillRecord(saved);$('#status').textContent='Сохранено на сервере: '+new Date(r.date+'T12:00:00').toLocaleString('ru-RU')}catch(error){console.error(error);$('#status').textContent='Не удалось сохранить данные на сервере';alert('Не удалось сохранить данные.')}}"""
    html = html.replace(old_save, new_save)

    old_delete = """function deleteDate(){const date=getSelectedDate();if(!date||!confirm('Удалить сохранённую запись за выбранную дату?'))return;const s=loadStore();delete s[date];saveStore(s);loadDate();}"""
    new_delete = """async function deleteDate(){const date=getSelectedDate();if(!date||!confirm('Удалить сохранённую запись за выбранную дату?'))return;try{await reportApi('/api/reports/data/'+encodeURIComponent(date),{method:'DELETE'});delete SERVER_STORE[date];loadDate()}catch(error){console.error(error);alert('Не удалось удалить запись.')}}"""
    html = html.replace(old_delete, new_delete)

    old_import = """function importBackup(file){const fr=new FileReader();fr.onload=()=>{try{const j=JSON.parse(fr.result);if(!j.data||typeof j.data!=='object')throw 0;if(!confirm('Заменить локальные данные данными из резервной копии?'))return;saveStore(j.data);loadDate();alert('Резервная копия восстановлена')}catch{alert('Не удалось прочитать резервную копию')}};fr.readAsText(file)}"""
    new_import = """async function importBackup(file){try{const j=JSON.parse(await file.text());if(!j.data||typeof j.data!=='object'||Array.isArray(j.data))throw new Error('invalid backup');const entries=Object.entries(j.data).filter(([date,record])=>/^\\d{4}-\\d{2}-\\d{2}$/.test(date)&&record&&typeof record==='object'&&!Array.isArray(record));if(!entries.length)throw new Error('empty backup');if(!confirm(`Заменить серверные данные резервной копией? Будет загружено записей: ${entries.length}.`))return;const result=await reportApi('/api/reports/import',{method:'POST',body:JSON.stringify(j)});await loadServerStore();const dates=Object.keys(SERVER_STORE).sort();const latest=dates[dates.length-1];$('#reportDate').value=latest;loadDate();$('#status').textContent=`На сервер импортировано записей: ${result.imported}. Открыта дата ${new Date(latest+'T12:00:00').toLocaleDateString('ru-RU')}.`;alert(`Резервная копия перенесена на сервер. Записей: ${result.imported}.`)}catch(error){console.error(error);alert('Не удалось перенести резервную копию на сервер.')}}"""
    html = html.replace(old_import, new_import)

    html = re.sub(r'<script src="\./seed-data\.js[^"]*"></script>', "", html)
    html = re.sub(r'<script src="\./secure-import\.js[^"]*"></script>', "", html)

    init_pattern = re.compile(r"function init\(\)\{.*?\}\ninit\(\);", re.S)
    new_init = """async function init(){renderStructure();const ys=$('#year');const cy=new Date().getFullYear();for(let y=2025;y<=cy+3;y++){const o=document.createElement('option');o.value=y;o.textContent=y;if(y===cy)o.selected=true;ys.appendChild(o)}const today=new Date();$('#reportDate').value=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-');document.addEventListener('input',e=>{if(e.target.matches('[data-key]:not([readonly]),[data-doctor]'))refreshAutos()});$('#reportDate').addEventListener('change',loadDate);$('#mode').addEventListener('change',switchMode);$('#quarter').addEventListener('change',renderPeriod);$('#half').addEventListener('change',renderPeriod);$('#year').addEventListener('change',()=>$('#mode').value==='date'?null:renderPeriod());$('#saveBtn').addEventListener('click',saveDate);$('#deleteBtn').addEventListener('click',deleteDate);$('#backupBtn').addEventListener('click',exportBackup);$('#restoreInput').addEventListener('change',e=>e.target.files[0]&&importBackup(e.target.files[0]));$('#logoutBtn').addEventListener('click',()=>location.href='/reports/');try{await loadServerStore();const latest=window.azManagementIdentDaily?.initialDate?.(SERVER_STORE)||window.azManagementIdentDaily?.latestDate(SERVER_STORE)||Object.keys(SERVER_STORE).sort().pop();if(latest)$('#reportDate').value=latest;$('#reportDate').dispatchEvent(new Event('change'))}catch(error){console.error(error);$('#status').textContent='Не удалось загрузить серверные данные. Обновите страницу.'}}
init();"""
    html, count = init_pattern.subn(new_init, html, count=1)
    if count != 1:
        raise RuntimeError("report init patch failed")

    if _can_request_ident_refresh():
        html = ident_az_refresh.render_button(html)
    return html


def _management_rows_from_backup(raw_value):
    if not isinstance(raw_value, str):
        abort(400)
    try:
        incoming = json.loads(raw_value)
    except (TypeError, ValueError):
        abort(400)
    if not isinstance(incoming, dict) or not incoming:
        abort(400)

    rows = []
    now = iso_now()
    for date, record in incoming.items():
        if not DATE_RE.fullmatch(str(date)) or not isinstance(record, dict):
            abort(400)
        normalized = dict(record)
        normalized["date"] = date
        rows.append(
            (
                date,
                json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
                g.user["id"],
                now,
            )
        )
    if len(rows) > 4000:
        abort(400)
    return rows


def _can_request_ident_refresh():
    if not has_app_context():
        return False
    user = getattr(g, "user", None)
    if not user:
        return False
    rights = user_permissions(user)
    return "reports" in rights and (is_owner(user) or ident_az_refresh.PERMISSION in rights)


def register_report_storage(app):
    ident_az_refresh.register_permission()
    _ensure_schema()
    advertising_report.register_advertising_report(app)
    ident_az_v2.register(app, refresh_lookup=lambda store, now: ident_az_refresh.machine_request(db(), store.reg.source, now))
    ident_az_refresh.register_user_routes(app, db, _can_request_ident_refresh, _require_api_csrf, audit)

    @app.before_request
    def serve_report_pages():
        if request.method != "GET":
            return None
        paths = {
            "/reports/",
            "/reports/management/",
            "/reports/services.html",
            "/reports/services-base.html",
            "/reports/transitions.html",
        }
        if request.path not in paths:
            return None
        if not getattr(g, "user", None):
            return None
        if "reports" not in user_permissions(g.user):
            return None
        if request.path == "/reports/":
            return Response(_render_reports_menu(), mimetype="text/html")
        if request.path == "/reports/management/":
            return Response(_render_server_reports(), mimetype="text/html")
        if request.path == "/reports/services.html":
            return Response(_render_services(), mimetype="text/html")
        if request.path == "/reports/services-base.html":
            return Response(_render_services_base(), mimetype="text/html")
        return Response(_render_transitions(), mimetype="text/html")

    @app.get("/reports/import-all/")
    @admin_required
    def report_import_all_page():
        return Response(_read_report_file("import-all.html"), mimetype="text/html")

    @app.get("/api/reports/data")
    @permission_required("reports")
    def report_data_all():
        rows = db().execute("SELECT date, payload FROM report_data ORDER BY date").fetchall()
        monthly_plans = management_monthly_plans()
        data = {}
        payer_intervals = _paid_patient_intervals(db())
        payer_by_date = _management_paid_patients_by_date(db(), payer_intervals)
        for row in rows:
            try:
                record = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            if not isinstance(record, dict):
                continue
            month = str(row["date"] or "")[:7]
            if month in monthly_plans:
                record["plan"] = monthly_plans[month]
            record_date = str(row["date"])
            payer_counts = payer_by_date.get(record_date)
            _overlay_paid_patient_counts(record, record_date, payer_counts)
            data[row["date"]] = record
        # The exact completed-source month-to-date counts always win over
        # stale daily snapshots from manual saves, legacy uploads or backups.
        # This is READ-ONLY: no repair write on a GET request.
        confirmed = _canonical_completed_months(db())
        for day in sorted(set(data).intersection(confirmed)):
            # Do not add virtual report_data records: management's monthly
            # financial comparison must keep its actual stored snapshot date.
            data[day] = completed_visit_totals.overlay_counts(
                data[day], day, confirmed
            )
        if request.args.get("view") == "dashboard":
            response = jsonify(data=dashboard_projection(data))
            response.headers["Cache-Control"] = "no-store"
            return response
        lab_paid, lab_days = management_lab_recovery.project(db(), _paid_report_sources(db()))
        mappings, ignored = _management_doctor_provider_mappings(db())
        doctor_days = doctor_service_totals.service_days(db(), mappings, ignored)
        automatic_paid_periods = []
        doctor_days, lab_days, ident_status = ident_az_reports.project(
            db(), doctor_days, lab_days, mappings, ignored, records=data,
            paid_periods=automatic_paid_periods
        )
        applied_paid_periods = _apply_automatic_paid_periods(
            data, payer_by_date, automatic_paid_periods, mappings, ignored)
        if applied_paid_periods and isinstance(ident_status, dict):
            payer_status = ident_status.get("paid_patient_inputs")
            if isinstance(payer_status, dict):
                incomplete=any(payer_by_date[d].get("payerUnknownScopes") for d in applied_paid_periods)
                payer_status["membership"]="scoped_membership" if incomplete else "confirmed_exact_periods"
                if incomplete:
                    payer_status["reason"]="PAID_PATIENT_PROVIDER_SUMMARY_INCOMPLETE"
                elif payer_status.get("reason") in ("PAID_PATIENT_PROVIDER_SUMMARY_UNAVAILABLE",
                                                    "PAID_PATIENT_PROVIDER_SUMMARY_INCOMPLETE"):
                    payer_status.pop("reason")
        payer_by_date = dict(sorted(payer_by_date.items()))
        paid_cash = _historical_paid_cash_by_date(db(), payer_by_date, ident_status, payer_intervals)
        owner = is_owner(getattr(g, "user", None))
        visible_ident = _management_ident_projection(ident_status, owner)
        return jsonify(
            data=data,
            doctorPaidSnapshots=_management_doctor_paid_snapshots(db()),
            doctorPaidPeriods=_management_doctor_paid_periods(db()),
            doctorServiceDays=doctor_days,
            laboratoryPaidPeriods=lab_paid,
            laboratoryServiceDays=lab_days,
            paidPatientsMonthly=_management_paid_patients_monthly(db(), payer_intervals, payer_by_date),
            paidPatientsByDate=payer_by_date,
            paidCashByDate=paid_cash,
            canViewIdentStatus=owner,
            managementStaffLayout=_load_management_staff_layout(db())[0],
            canEditManagementStaffLayout=_current_user_is_admin(),
            csrf=csrf_token(),
            **({"identIntegration": visible_ident} if visible_ident is not None else {}),
        )

    @app.put("/api/reports/management-staff-layout")
    @admin_required
    def management_staff_layout_put():
        _require_api_csrf()
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            abort(400)
        layout = _normalize_management_staff_layout(
            body.get("layout"),
            db(),
        )
        now = iso_now()
        payload = json.dumps(
            layout,
            ensure_ascii=False,
            separators=(",", ":"),
        )
        db().execute(
            """
            INSERT INTO report_blobs(key,payload,updated_by,updated_at)
            VALUES(?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
              payload=excluded.payload,
              updated_by=excluded.updated_by,
              updated_at=excluded.updated_at
            """,
            (
                MANAGEMENT_STAFF_LAYOUT_KEY,
                payload,
                g.user["id"],
                now,
            ),
        )
        db().commit()
        audit(
            "management_staff_layout_saved",
            target_user_id=g.user["id"],
            details=(
                "dent_hidden="
                + str(len(layout["directions"]["dentists"]["hidden"]))
                + "; clinic_hidden="
                + str(len(layout["directions"]["clinicDocs"]["hidden"]))
            ),
        )
        return jsonify(ok=True, layout=layout, updated_at=now)

    @app.put("/api/reports/data/<date>")
    @permission_required("reports")
    def report_data_put(date):
        _require_api_csrf()
        record = _normalize_record(date, request.get_json(silent=True))
        existing_row = db().execute(
            "SELECT payload FROM report_data WHERE date=?",
            (date,),
        ).fetchone()
        if existing_row:
            try:
                existing = json.loads(existing_row["payload"])
            except (TypeError, ValueError):
                existing = {}
            record = _preserve_cash_state(existing, record)
        record = completed_visit_totals.overlay_counts(
            record, date, _canonical_completed_months(db())
        )
        db().execute(
            """
            INSERT INTO report_data(date, payload, updated_by, updated_at)
            VALUES(?,?,?,?)
            ON CONFLICT(date) DO UPDATE SET
              payload=excluded.payload,
              updated_by=excluded.updated_by,
              updated_at=excluded.updated_at
            """,
            (date, json.dumps(record, ensure_ascii=False, separators=(",", ":")), g.user["id"], iso_now()),
        )
        db().commit()
        audit("report_saved", target_user_id=g.user["id"], details=f"date={date}; cash_preserved={_has_cash_state(record)}")
        return jsonify(ok=True, record=record)

    @app.delete("/api/reports/data/<date>")
    @permission_required("reports")
    def report_data_delete(date):
        _require_api_csrf()
        if not DATE_RE.fullmatch(date or ""):
            abort(400)
        if date in _canonical_completed_months(db()):
            # Deleting an independent report snapshot cannot erase a verified
            # completed visit. Removing the completed source has its own
            # guarded replacement workflow.
            abort(409)
        existing_row = db().execute(
            "SELECT payload FROM report_data WHERE date=?",
            (date,),
        ).fetchone()
        if existing_row:
            try:
                existing = json.loads(existing_row["payload"])
            except (TypeError, ValueError):
                existing = {}
            if _has_cash_state(existing):
                abort(409)
        db().execute("DELETE FROM report_data WHERE date=?", (date,))
        db().commit()
        audit("report_deleted", target_user_id=g.user["id"], details=f"date={date}")
        return jsonify(ok=True)

    @app.get("/api/reports/storage")
    @permission_required("reports")
    def report_storage_all():
        return jsonify(storage=_storage_map(), csrf=csrf_token())

    @app.put("/api/reports/storage/<path:key>")
    @permission_required("reports")
    def report_storage_put(key):
        _require_api_csrf()
        if key not in WRITABLE_BLOB_KEYS:
            abort(404)
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            abort(400)
        payload = _validate_blob_payload(key, body.get("payload"))
        db().execute(
            """
            INSERT INTO report_blobs(key, payload, updated_by, updated_at)
            VALUES(?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
              payload=excluded.payload,
              updated_by=excluded.updated_by,
              updated_at=excluded.updated_at
            """,
            (key, payload, g.user["id"], iso_now()),
        )
        db().commit()
        audit("report_blob_saved", target_user_id=g.user["id"], details=f"key={key}")
        return jsonify(ok=True)

    @app.delete("/api/reports/storage/<path:key>")
    @permission_required("reports")
    def report_storage_delete(key):
        _require_api_csrf()
        if key not in WRITABLE_BLOB_KEYS:
            abort(404)
        db().execute("DELETE FROM report_blobs WHERE key=?", (key,))
        db().commit()
        audit("report_blob_deleted", target_user_id=g.user["id"], details=f"key={key}")
        return jsonify(ok=True)

    @app.post("/api/reports/import")
    @admin_required
    def report_data_import():
        _require_api_csrf()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            abort(400)
        incoming = payload["data"]
        rows = []
        for date, record in incoming.items():
            if not DATE_RE.fullmatch(str(date)) or not isinstance(record, dict):
                abort(400)
            normalized = _normalize_record(date, record)
            rows.append(
                (
                    date,
                    json.dumps(normalized, ensure_ascii=False, separators=(",", ":")),
                    g.user["id"],
                    iso_now(),
                )
            )
        if not rows or len(rows) > 4000:
            abort(400)
        conn = db()
        cash_payments.init_schema(conn)
        conn.execute("BEGIN")
        try:
            # Capture source-confirmed counters and their existing live
            # records BEFORE the destructive backup replace.
            completed_before = _canonical_completed_months(conn)
            completed_records = _preserved_completed_records(
                conn, completed_before
            )
            conn.execute("DELETE FROM report_data")
            conn.executemany(
                "INSERT INTO report_data(date, payload, updated_by, updated_at) VALUES(?,?,?,?)",
                rows,
            )
            restored_at = iso_now()
            _reapply_completed_after_restore(
                conn, g.user["id"], restored_at,
                confirmed_before=completed_before,
                preserved_records=completed_records,
            )
            # Source-backed cash and paid overlays follow the recreation of
            # missing clinical-only dates, so they can attach if available.
            _reapply_cash_after_restore(conn, g.user["id"], restored_at)
            _reapply_paid_after_restore(conn, g.user["id"], restored_at)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        audit("reports_backup_imported", target_user_id=g.user["id"], details=f"records={len(rows)}")
        return jsonify(ok=True, imported=len(rows))

    @app.post("/api/reports/import-all")
    @admin_required
    def report_import_all():
        _require_api_csrf()
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or payload.get("version") != 1:
            abort(400)
        storage = payload.get("storage")
        if not isinstance(storage, dict) or MANAGEMENT_KEY not in storage:
            abort(400)

        management_rows = _management_rows_from_backup(storage[MANAGEMENT_KEY])
        blob_rows = []
        now = iso_now()
        for key in sorted(REPORT_BLOB_KEYS):
            if key not in storage:
                continue
            normalized = _validate_blob_payload(key, storage[key])
            blob_rows.append((key, normalized, g.user["id"], now))

        if not blob_rows:
            abort(400)

        conn = db()
        cash_payments.init_schema(conn)
        conn.execute("BEGIN")
        try:
            # Capture source-confirmed counters and their existing live
            # records BEFORE the destructive backup replace.
            completed_before = _canonical_completed_months(conn)
            completed_records = _preserved_completed_records(
                conn, completed_before
            )
            conn.execute("DELETE FROM report_data")
            conn.executemany(
                "INSERT INTO report_data(date, payload, updated_by, updated_at) VALUES(?,?,?,?)",
                management_rows,
            )
            for key, value, uid, updated_at in blob_rows:
                conn.execute(
                    """
                    INSERT INTO report_blobs(key, payload, updated_by, updated_at)
                    VALUES(?,?,?,?)
                    ON CONFLICT(key) DO UPDATE SET
                      payload=excluded.payload,
                      updated_by=excluded.updated_by,
                      updated_at=excluded.updated_at
                    """,
                    (key, value, uid, updated_at),
                )
            _reapply_completed_after_restore(
                conn, g.user["id"], now,
                confirmed_before=completed_before,
                preserved_records=completed_records,
            )
            _reapply_cash_after_restore(conn, g.user["id"], now)
            _reapply_paid_after_restore(conn, g.user["id"], now)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

        audit(
            "reports_full_backup_imported",
            target_user_id=g.user["id"],
            details=f"records={len(management_rows)}; blobs={','.join(key for key, *_ in blob_rows)}",
        )
        return jsonify(
            ok=True,
            managementRecords=len(management_rows),
            datasets=[key for key, *_ in blob_rows],
        )
