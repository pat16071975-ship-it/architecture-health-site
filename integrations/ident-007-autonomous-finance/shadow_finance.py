"""Read-only financial shadow view for audited IDENT-006A payments_daily_v1.

Not an HTTP endpoint. The AZ BAZE caller must enforce its own authenticated
finance-view permission and organization scope before using this adapter.
Never connects to IDENT or changes a database, deployment, or financial report.
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

APP_ID = 0x49423641  # existing IDENT-006A shadow receiver, NOT AZ BAZE auth.db
STORE_VERSION = 1
DATASET = "payments_daily_v1"
QUERY_SHA256 = "277cc67cb4c0369f7f3461ae5d8c50ac0443c3342cb44a81625cf701c52e443f"
MONEY_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
MAX_DAYS = 50000
MAX_PACKETS = 50000
MAX_PAYLOAD = 512 * 1024
MAX_INT = 2 ** 53 - 1
UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z\Z")
PACKET_KEYS = set("contract_version dataset scope source_id stream_id batch_id sequence source_timezone date_from date_to_exclusive query_started_at observed_at coverage query_sha256 schema rows".split())
ROW_KEYS = set("date records_count paying_patients positive_amount negative_amount net_amount".split())


class Stop(ValueError):
    """Fail closed with a non-sensitive diagnostic code."""


def require(ok: bool, code: str) -> None:
    if not ok:
        raise Stop(code)


def day(value: str) -> date:
    require(isinstance(value, str) and ISO_RE.fullmatch(value) is not None, "DATE_FORMAT")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise Stop("DATE_INVALID") from exc
    require(parsed.isoformat() == value, "DATE_CANONICAL")
    return parsed


def uuid(value: str) -> str:
    require(isinstance(value, str), "IDENTITY_INVALID")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError) as exc:
        raise Stop("IDENTITY_INVALID") from exc
    require(parsed.int != 0 and str(parsed) == value, "IDENTITY_INVALID")
    return value


def units(value: object, scale: int) -> int:
    require(isinstance(value, str) and len(value) <= 80 and MONEY_RE.fullmatch(value) is not None,
            "MONEY_FORMAT")
    require(isinstance(scale, int) and 0 <= scale <= 38, "SCALE_INVALID")
    left, _, fraction = value.lstrip("-").partition(".")
    require(len(fraction) <= scale and len(left) <= 38 - scale, "MONEY_PRECISION")
    try:
        with localcontext() as ctx:
            ctx.prec = 100
            number = Decimal(value) * (10 ** scale)
            require(number == number.to_integral_value(), "MONEY_SCALE")
            return int(number)
    except (InvalidOperation, OverflowError) as exc:
        raise Stop("MONEY_FORMAT") from exc


def amount(value: int, scale: int) -> str:
    with localcontext() as ctx:
        ctx.prec = 100
        return format(Decimal(value).scaleb(-scale), f".{scale}f")


def plan_history(earliest_confirmed_day: str, today_in_source_zone: str) -> tuple[tuple[str, str], ...]:
    """First batch and subsequent windows for a *new* immutable source stream.

    The caller must independently verify MIN(DatePayment) via authorized, pinned
    READ-ONLY SQL; an argument is NOT proof that history is complete. This planner
    does not generate a seed, change an existing stream, or connect to a DB.
    The existing 006C sender can catch up from a historical first batch; overlap
    each later window by exactly one day and never repeat earlier periods.
    """
    first = day(earliest_confirmed_day)
    current = day(today_in_source_zone)
    require(first <= current, "FUTURE_HISTORY_ANCHOR")
    target = current + timedelta(days=1)
    first_end = min(first + timedelta(days=31), target)
    windows = [(first, first_end)]
    covered = first_end
    while covered < target:
        start = max(first, covered - timedelta(days=1))
        stop = min(start + timedelta(days=31), target)
        require(stop > covered, "BACKFILL_NO_PROGRESS")
        windows.append((start, stop))
        covered = stop
        require(len(windows) <= MAX_PACKETS, "BACKFILL_TOO_LARGE")
    return tuple((start.isoformat(), stop.isoformat()) for start, stop in windows)


@dataclass(frozen=True)
class Scope:
    organization_id: str
    source_id: str
    stream_id: str
    source_timezone: str

    def validate(self) -> None:
        for value in (self.organization_id, self.source_id, self.stream_id):
            uuid(value)
        require(isinstance(self.source_timezone, str) and
                0 < len(self.source_timezone) <= 100, "SOURCE_TIMEZONE_INVALID")


def _safe_database(path: Path) -> Path:
    require(isinstance(path, Path) and path.is_absolute(), "SHADOW_PATH_INVALID")
    require(path.name == "ident-shadow.sqlite3", "SHADOW_PATH_INVALID")
    try:
        require(path.resolve(strict=True) == path, "SHADOW_UNSAFE_PATH")
        st = path.lstat()
        parent = path.parent.lstat()
    except OSError as exc:
        raise Stop("SHADOW_UNAVAILABLE") from exc
    require(stat.S_ISREG(st.st_mode) and not path.is_symlink() and
            st.st_nlink == 1 and st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) == 0o600,
            "SHADOW_FILE_UNSAFE")
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid == os.geteuid() and
            stat.S_IMODE(parent.st_mode) == 0o700, "SHADOW_DIRECTORY_UNSAFE")
    for ancestor in path.parents:
        item = ancestor.lstat()
        require(stat.S_ISDIR(item.st_mode) and item.st_uid in (0, os.geteuid()),
                "SHADOW_ANCESTOR_UNSAFE")
        world_writable = bool(stat.S_IMODE(item.st_mode) & 0o022)
        safe_sticky = item.st_uid == 0 and bool(item.st_mode & stat.S_ISVTX)
        require(not world_writable or safe_sticky, "SHADOW_ANCESTOR_UNSAFE")
    for suffix in ("-wal", "-shm"):
        require(not Path(str(path) + suffix).exists() and
                not Path(str(path) + suffix).is_symlink(), "SHADOW_SIDECAR_UNEXPECTED")
    return path


def _open_ro(path: Path):
    # No DDL, implicit recovery, WAL, or read-write connection path.
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None, timeout=3)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("PRAGMA query_only").fetchone()[0] == 1, "NOT_QUERY_ONLY")
        db.execute("BEGIN")
        return db
    except BaseException:
        db.close()
        raise


def _pairs_without_duplicates(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, "PACKET_DUPLICATE_KEY")
        obj[key] = value
    return obj


def _reject_json_constant(_):
    raise Stop("PACKET_INVALID_CONSTANT")


def _timestamp(value: object) -> datetime:
    require(isinstance(value, str) and UTC_RE.fullmatch(value) is not None, "PACKET_TIMESTAMP")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise Stop("PACKET_TIMESTAMP") from exc


def _integer(value: object, minimum: int = 0, maximum: int = MAX_INT) -> int:
    require(type(value) is int and minimum <= value <= maximum, "PACKET_INTEGER")
    return value


def _decode_packet(raw: bytes, scope: Scope) -> dict:
    require(type(raw) is bytes and 0 < len(raw) <= MAX_PAYLOAD, "PACKET_SIZE")
    try:
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs_without_duplicates,
                            parse_constant=_reject_json_constant)
    except Stop:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Stop("PACKET_INVALID_JSON") from exc
    require(type(packet) is dict and set(packet) == PACKET_KEYS, "PACKET_FIELDS")
    require(_integer(packet["contract_version"], 1, 1) == 1 and
            packet["dataset"] == DATASET and packet["scope"] == "whole_source_database" and
            packet["coverage"] == "full_query_window_as_observed" and
            packet["query_sha256"] == QUERY_SHA256, "PACKET_CONTRACT")
    require(uuid(packet["source_id"]) == scope.source_id and
            uuid(packet["stream_id"]) == scope.stream_id and
            packet["source_timezone"] == scope.source_timezone, "PACKET_SCOPE_MISMATCH")
    uuid(packet["batch_id"])
    _integer(packet["sequence"], 1)
    first, end = day(packet["date_from"]), day(packet["date_to_exclusive"])
    days = (end - first).days
    require(1 <= days <= 31, "PACKET_WINDOW")
    started, observed = _timestamp(packet["query_started_at"]), _timestamp(packet["observed_at"])
    require(started <= observed, "PACKET_TIME_ORDER")
    try:
        zone = ZoneInfo(scope.source_timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise Stop("SOURCE_TIMEZONE_INVALID") from exc
    require(end <= observed.astimezone(zone).date() + timedelta(days=1), "PACKET_FUTURE_WINDOW")
    schema = packet["schema"]
    require(type(schema) is dict and set(schema) == {"payment_precision", "payment_scale"},
            "PACKET_SCHEMA")
    precision = _integer(schema["payment_precision"], 1, 38)
    scale = _integer(schema["payment_scale"], 0, precision)
    rows = packet["rows"]
    require(type(rows) is list and len(rows) == days, "PACKET_INCOMPLETE_DAYS")
    for offset, row in enumerate(rows):
        require(type(row) is dict and set(row) == ROW_KEYS, "PACKET_ROW_FIELDS")
        require(day(row["date"]) == first + timedelta(days=offset), "PACKET_DAY_SEQUENCE")
        n = _integer(row["records_count"])
        patients = _integer(row["paying_patients"], 0, n)
        positive = units(row["positive_amount"], scale)
        negative = units(row["negative_amount"], scale)
        net = units(row["net_amount"], scale)
        require(positive >= 0 and negative <= 0 and positive + negative == net and
                (patients > 0) == (positive > 0) and
                (n > 0 or (patients == 0 and positive == negative == net == 0)),
                "PACKET_MONEY_OR_COUNTS")
    return packet


def _metadata(db, scope: Scope) -> tuple[int, int, str, str, dict]:
    """Verify all immutable packet bytes and reconstruct receiver's latest-per-day view.

    SHA-256 is an unkeyed integrity check, NOT a signature or proof against a
    privileged actor rewriting packets, digests and projections together.
    """
    require(db.execute("PRAGMA application_id").fetchone()[0] == APP_ID and
            db.execute("PRAGMA user_version").fetchone()[0] == STORE_VERSION,
            "NOT_IDENT006A_SHADOW_STORE")
    binding = db.execute(
        "SELECT organization_id,source_id,stream_id,source_timezone "
        "FROM source_identity WHERE singleton=1"
    ).fetchone()
    require(binding == (scope.organization_id, scope.source_id, scope.stream_id,
                        scope.source_timezone), "SOURCE_SCOPE_MISMATCH")
    count, minimum, maximum = db.execute(
        "SELECT count(*),min(sequence),max(sequence) FROM batches"
    ).fetchone()
    require(0 < count <= MAX_PACKETS and minimum == 1 and maximum == count,
            "BATCH_SEQUENCE_INCOMPLETE")

    projection = {}
    scale = precision = 0
    covered = anchor = previous_observed = None
    ids = set()
    seen = 0
    for (seq, batch_id, digest, payload, start_text, end_text, observed_text,
         accepted_text, payment_precision, payment_scale) in db.execute(
        "SELECT sequence,batch_id,payload_sha256,payload,date_from,date_to_exclusive,"
        "observed_at,accepted_at,payment_precision,payment_scale "
        "FROM batches ORDER BY sequence"
    ):
        seen += 1
        require(type(seq) is int and seq == seen, "BATCH_SEQUENCE_INCOMPLETE")
        require(type(payload) is bytes and type(digest) is str and
                sha256(payload).hexdigest() == digest,
                "SEED_TAMPERED" if seq == 1 else "PACKET_HASH_MISMATCH")
        packet = _decode_packet(payload, scope)
        require(packet["sequence"] == seq and packet["batch_id"] == batch_id and
                batch_id not in ids, "PACKET_METADATA_MISMATCH")
        ids.add(batch_id)
        require(packet["date_from"] == start_text and
                packet["date_to_exclusive"] == end_text and
                packet["observed_at"] == observed_text,
                "PACKET_METADATA_MISMATCH")
        _timestamp(accepted_text)
        schema = packet["schema"]
        require(type(payment_precision) is int and type(payment_scale) is int and
                schema["payment_precision"] == payment_precision and
                schema["payment_scale"] == payment_scale, "PACKET_SCHEMA_MISMATCH")
        first, end = day(start_text), day(end_text)
        observed = _timestamp(observed_text)
        if seq == 1:
            anchor, covered, precision, scale = first, end, payment_precision, payment_scale
        else:
            require(first >= anchor and first <= covered and end >= covered and
                    previous_observed <= observed, "PACKET_CHAIN_CONFLICT")
            require((precision, scale) == (payment_precision, payment_scale),
                    "PACKET_SCHEMA_DRIFT")
            covered = end
        previous_observed = observed
        for row in packet["rows"]:
            projection[row["date"]] = (
                seq, row["records_count"], row["paying_patients"],
                row["positive_amount"], row["negative_amount"], row["net_amount"]
            )
        require(len(projection) <= MAX_DAYS, "HISTORY_TOO_LARGE")
    require(seen == count and anchor is not None and covered is not None,
            "BATCH_SEQUENCE_INCOMPLETE")
    require(len(projection) == (covered - anchor).days, "PACKET_CHAIN_GAP")
    return count, scale, anchor.isoformat(), covered.isoformat(), projection


def _verify_projection(db, expected: dict) -> None:
    """Match EVERY daily row, including its originating packet sequence."""
    actual_rows = db.execute(
        "SELECT date,sequence,records_count,paying_patients,positive_amount,"
        "negative_amount,net_amount FROM daily ORDER BY date"
    ).fetchall()
    require(len(actual_rows) == len(expected), "HISTORY_HAS_GAPS")
    for row, (source_date, fields) in zip(actual_rows, sorted(expected.items())):
        require(row[0] == source_date and tuple(row[1:]) == fields,
                "DAILY_PROJECTION_MISMATCH")

def read_period(path: Path, scope: Scope, date_from: str, date_to_exclusive: str,
                *, source_earliest_payment_day: str | None = None) -> dict:
    """Return exact, immutable-looking *shadow* aggregates; never an official cash total.

    source_earliest_payment_day is independent, separately verified source proof
    for the same scope. The equality check is NOT itself independent verification.
    No internet transport, permission bypass, source SQL or patient rows.
    """
    scope.validate()
    first, end = day(date_from), day(date_to_exclusive)
    require(first < end and (end - first).days <= MAX_DAYS, "INVALID_PERIOD")
    anchor = None if source_earliest_payment_day is None else day(source_earliest_payment_day)
    _safe_database(path)
    with closing(_open_ro(path)) as db:
        try:
            count, scale, seed_start, maximum_end, expected = _metadata(db, scope)
            _verify_projection(db, expected)
            seed_first = day(seed_start)
            source_end = day(maximum_end)
            first_day, last_day, day_count = db.execute(
                "SELECT min(date),max(date),count(*) FROM daily"
            ).fetchone()
            require(first_day is not None and last_day is not None and
                    0 < day_count <= MAX_DAYS, "NO_DAILY_PROJECTION")
            low, high = day(first_day), day(last_day)
            require(low == seed_first and high + timedelta(days=1) == source_end and
                    day_count == (source_end - seed_first).days,
                    "HISTORY_HAS_GAPS")
            require(first >= low and end <= source_end, "PERIOD_NOT_COVERED")
            if anchor is not None:
                require(anchor == seed_first, "EARLIEST_SOURCE_DATE_MISMATCH")
            rows = db.execute(
                "SELECT date,records_count,paying_patients,positive_amount,"
                "negative_amount,net_amount FROM daily "
                "WHERE date>=? AND date<? ORDER BY date",
                (date_from, date_to_exclusive)
            ).fetchall()
            require(len(rows) == (end - first).days, "PERIOD_HAS_GAPS")
            records = 0
            positive = negative = net = 0
            for index, row in enumerate(rows):
                d, n, patients, pos, neg, amount_text = row
                require(day(d) == first + timedelta(days=index), "PERIOD_DATE_GAP")
                require(type(n) is int and n >= 0 and type(patients) is int and
                        0 <= patients <= n, "INVALID_PAYMENT_COUNTS")
                p, m, value = units(pos, scale), units(neg, scale), units(amount_text, scale)
                require(p >= 0 and m <= 0 and p + m == value and
                        (patients > 0) == (p > 0) and
                        (n > 0 or (p == 0 and m == 0 and value == 0 and patients == 0)),
                        "INVALID_DAILY_MONEY")
                records += n
                positive += p
                negative += m
                net += value
            last = db.execute(
                "SELECT observed_at,accepted_at,payment_scale FROM batches "
                "ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            require(last is not None and last[2] == scale, "SCHEMA_DRIFT")
            db.commit()
        except BaseException:
            db.rollback()
            raise
    return {
        "dataset": DATASET,
        "mode": "shadow_only",
        "financial_semantics": "IDENT.PaymentsIn daily source sums; not cash, earned revenue, paid services or profit",
        "organization_id": scope.organization_id,
        "date_from": date_from, "date_to_exclusive": date_to_exclusive,
        "source_first_day": seed_start, "source_covered_to_exclusive": maximum_end,
        "earliest_source_day_matches_supplied_anchor": anchor is not None,
        "coverage": "complete_for_requested_period_in_shadow",
        "independent_source_reconciliation": "not_performed",
        "batch_count": count,
        "payment_records_count": records,
        "positive_amount": amount(positive, scale),
        "negative_amount": amount(negative, scale),
        "net_amount": amount(net, scale),
        "scale": scale,
        "query_sha256": QUERY_SHA256,
        "latest_observed_at": last[0],
        "latest_accepted_at": last[1],
        "note": "Unique paying patients for multi-day periods are NOT derived by summing daily distinct values.",
    }


def reconcile(report: dict, expected_net: str, *, expected_records: int | None = None) -> dict:
    """Compare to independently obtained IDENT PaymentsIn proof; never write figures."""
    require(isinstance(report, dict) and report.get("dataset") == DATASET and
            report.get("coverage") == "complete_for_requested_period_in_shadow" and
            report.get("mode") == "shadow_only", "REPORT_NOT_SHADOW_COMPLETE")
    scale = report.get("scale")
    require(type(scale) is int, "SCALE_INVALID")
    source = units(expected_net, scale)
    local = units(report["net_amount"], scale)
    require(expected_records is None or
            (type(expected_records) is int and expected_records >= 0), "EXPECTED_COUNT_INVALID")
    count_match = expected_records is None or expected_records == report["payment_records_count"]
    return {
        "dataset": DATASET,
        "date_from": report["date_from"], "date_to_exclusive": report["date_to_exclusive"],
        "result": "MATCH" if source == local and count_match else "MISMATCH",
        "net_match": source == local,
        "records_match": count_match if expected_records is not None else "not_compared",
        "effective": False,
        "note": "Evidence only. No automatic AZ BAZE financial report replacement.",
    }
