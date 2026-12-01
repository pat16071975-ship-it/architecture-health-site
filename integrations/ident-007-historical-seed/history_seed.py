"""IDENT-007-02: pure, SOURCE-ONLY pilot first-payment and historical seed contract.

NO SQL or HTTPS connection; NO filesystem writes; NO Windows service.
The future trusted, pinned/TLS, READ-ONLY Windows caller must execute the
immutable query after the existing IDENT-006C permissions/schema checks and
provide typed observations from that same approved PZ database. Synthetic
observations are not proof that the real IDENT history has been read.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Sequence
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FIRST_SQL_SHA256 = "7e018289a329cb19f877a9d58378c055992d1fe41b2667896fff8228eefbec37"
PAYMENTS_SQL_SHA256 = "277cc67cb4c0369f7f3461ae5d8c50ac0443c3342cb44a81625cf701c52e443f"
FIRST_SQL_FILE = Path(__file__).with_name("first_payment_day.sql")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
UTC_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z\Z")
MONEY_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
ROW_KEYS = frozenset(("date","records_count","paying_patients",
                      "positive_amount","negative_amount","net_amount"))
MAX_PAYLOAD = 512 * 1024
MAX_RECORDS = 2 ** 63 - 1
MAX_SAFE_JS_INTEGER = 2 ** 53 - 1
MAX_HISTORY_DAYS = 50000


class Stop(ValueError):
    """Only non-sensitive failure codes leave this layer."""


def must(value: bool, code: str) -> None:
    if not value:
        raise Stop(code)


def canonical_date(value: object) -> date:
    must(type(value) is str and DATE_RE.fullmatch(value) is not None, "DATE_INVALID")
    try:
        result = date.fromisoformat(value)
    except ValueError as exc:
        raise Stop("DATE_INVALID") from exc
    must(result.isoformat() == value, "DATE_INVALID")
    return result


def utc_timestamp(value: object) -> datetime:
    must(type(value) is str and UTC_RE.fullmatch(value) is not None, "UTC_INVALID")
    try:
        result = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise Stop("UTC_INVALID") from exc
    must(result.utcoffset() == timedelta(0), "UTC_INVALID")
    return result


def canonical_uuid(value: object) -> str:
    must(type(value) is str, "UUID_INVALID")
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError) as exc:
        raise Stop("UUID_INVALID") from exc
    must(parsed.int != 0 and str(parsed) == value, "UUID_INVALID")
    return value


def int64(value: object, minimum: int = 0, maximum: int = MAX_RECORDS) -> int:
    must(type(value) is int and minimum <= value <= maximum, "INTEGER_INVALID")
    return value


def money_units(value: object, precision: int, scale: int) -> int:
    must(type(value) is str and len(value) <= 80 and MONEY_RE.fullmatch(value) is not None,
         "MONEY_INVALID")
    major, _, frac = value.lstrip("-").partition(".")
    # SQL Server SUM(decimal(p,s)) returns decimal(38,s). The source column
    # retains precision p in the packet schema, but aggregates may exceed p.
    must(len(frac) <= scale and len(major.lstrip("0")) <= 38 - scale,
         "MONEY_PRECISION")
    try:
        with localcontext() as ctx:
            ctx.prec = 100
            scaled = Decimal(value) * 10 ** scale
            must(scaled == scaled.to_integral_value(), "MONEY_SCALE")
            return int(scaled)
    except (InvalidOperation, OverflowError) as exc:
        raise Stop("MONEY_INVALID") from exc


def first_date_sql() -> bytes:
    """Static SELECT only; code refuses a modified on-disk resource."""
    raw = FIRST_SQL_FILE.read_bytes()
    must(sha256(raw).hexdigest() == FIRST_SQL_SHA256, "FIRST_SQL_FINGERPRINT")
    must(raw.startswith(b"-- IDENT-007 first-payment preflight;") and
         raw.rstrip().endswith(b"FROM dbo.PaymentsIn;"), "FIRST_SQL_TEMPLATE_INVALID")
    return raw


@dataclass(frozen=True)
class Source:
    organization_id: str
    source_id: str
    stream_id: str
    source_timezone: str = "Asia/Novosibirsk"
    sql_database: str = "PZ"

    def check(self) -> ZoneInfo:
        for value in (self.organization_id, self.source_id, self.stream_id):
            canonical_uuid(value)
        must(self.sql_database == "PZ", "PILOT_DATABASE_NOT_PZ")
        must(type(self.source_timezone) is str and self.source_timezone == "Asia/Novosibirsk",
             "PILOT_SOURCE_ZONE")
        must(self.source_id != self.stream_id, "SOURCE_STREAM_COLLISION")
        try:
            return ZoneInfo(self.source_timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise Stop("SOURCE_ZONE_UNAVAILABLE") from exc


@dataclass(frozen=True)
class FirstDateEvidence:
    sql_database: str
    first_payment_day: str
    payment_records_count: int
    observed_at: str
    query_sha256: str

    def check(self, source: Source, now: datetime) -> date:
        source.check()
        first_date_sql()
        must(self.query_sha256 == FIRST_SQL_SHA256 and
             self.sql_database == source.sql_database, "FIRST_SQL_PROVENANCE_MISMATCH")
        first = canonical_date(self.first_payment_day)
        int64(self.payment_records_count, 1)
        observed = utc_timestamp(self.observed_at)
        must(observed <= now + timedelta(minutes=5), "FIRST_SQL_FUTURE_OBSERVATION")
        must(first <= observed.astimezone(source.check()).date(),
             "FIRST_SQL_DATE_AFTER_OBSERVATION")
        return first


def evidence_from_typed_sql_row(
    source: Source,
    query_result_rows: Sequence[tuple[object, object]],
    *,
    observed_at: str,
    query_sha256: str
) -> FirstDateEvidence:
    """Contract for the *future* verified SQL executor's first result set.

    The caller must enforce: pinned certificate, SQL READ-ONLY guard, expected
    database/schema, command timeout, exactly one result set, and no extra rows.
    Those transport properties are NOT proven by this pure function.
    """
    source.check()
    first_date_sql()
    must(query_sha256 == FIRST_SQL_SHA256, "FIRST_SQL_FINGERPRINT")
    must(type(query_result_rows) in (tuple, list) and len(query_result_rows) == 1,
         "FIRST_SQL_RESULT_SHAPE")
    row = query_result_rows[0]
    must(type(row) in (tuple, list) and len(row) == 2, "FIRST_SQL_RESULT_SHAPE")
    first, count = row
    int64(count)
    # An empty database must not be interpreted as a complete zero-amount history.
    must(first is not None and count > 0, "NO_HISTORICAL_PAYMENTS")
    canonical_date(first)
    return FirstDateEvidence(source.sql_database, first, count, observed_at, query_sha256)


@dataclass(frozen=True)
class PaymentResult:
    payment_precision: int
    payment_scale: int
    query_started_at: str
    observed_at: str
    # Already validated results from the SAME audited payments_daily_v1 query.
    rows: tuple[dict, ...]

    def validate(self, window_start: date, window_end: date) -> dict[str, dict]:
        precision = int64(self.payment_precision, 1, 38)
        scale = int64(self.payment_scale, 0, precision)
        started = utc_timestamp(self.query_started_at)
        ended = utc_timestamp(self.observed_at)
        must(started <= ended, "PAYMENT_QUERY_TIME_ORDER")
        must(type(self.rows) is tuple and len(self.rows) <= 31, "PAYMENT_ROWS_SHAPE")
        normalized: dict[str, dict] = {}
        for row in self.rows:
            must(type(row) is dict and set(row) == ROW_KEYS, "PAYMENT_ROW_FIELDS")
            d = canonical_date(row["date"])
            must(window_start <= d < window_end and row["date"] not in normalized,
                 "PAYMENT_DATE_DUPLICATE_OR_OUTSIDE")
            records = int64(row["records_count"], 0, MAX_SAFE_JS_INTEGER)
            patients = int64(row["paying_patients"], 0, records)
            positive = money_units(row["positive_amount"], precision, scale)
            negative = money_units(row["negative_amount"], precision, scale)
            net = money_units(row["net_amount"], precision, scale)
            must(positive >= 0 and negative <= 0 and positive + negative == net,
                 "PAYMENT_BALANCE")
            must((patients > 0) == (positive > 0) and
                 (records > 0 or (patients == 0 and positive == negative == net == 0)),
                 "PAYMENT_COUNTS")
            normalized[row["date"]] = dict(row)
        return normalized


def historical_first_window(source: Source, evidence: FirstDateEvidence,
                            now: datetime) -> tuple[date, date]:
    must(type(now) is datetime and now.tzinfo is not None and
         now.utcoffset() == timedelta(0), "NOW_NOT_UTC")
    start = evidence.check(source, now)
    today = now.astimezone(source.check()).date()
    must(start <= today, "EARLIEST_IN_FUTURE")
    # Same 31-day upper bound and date-to-exclusive semantics as IDENT-006C.
    stop = min(start + timedelta(days=31), today + timedelta(days=1))
    must(start < stop and (stop-start).days <= 31, "INVALID_FIRST_WINDOW")
    return (start, stop)


def create_historical_seed(
    source: Source,
    before: FirstDateEvidence,
    payments: PaymentResult,
    after: FirstDateEvidence,
    *,
    batch_id: str,
    now: datetime
) -> bytes:
    """Produce C# IDENT-006C compatible unencrypted batch-1 bytes IN MEMORY ONLY.

    Before/after typed observations must come from the same authorized
    pinned READ-ONLY SQL source and query, before/after payment aggregation.
    Matching observations are consistency checks, NOT a SQL snapshot, digital
    signature, proof of freshness, or license to overwrite an existing stream.
    """
    source.check()
    canonical_uuid(batch_id)
    start, stop = historical_first_window(source, before, now)
    after_start = after.check(source, now)
    must(after_start == start and
         after.payment_records_count == before.payment_records_count,
         "FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE")
    queried = payments.validate(start, stop)
    before_time = utc_timestamp(before.observed_at)
    started = utc_timestamp(payments.query_started_at)
    finished = utc_timestamp(payments.observed_at)
    after_time = utc_timestamp(after.observed_at)
    must(before_time <= started <= finished <= after_time <= now + timedelta(minutes=5),
         "PREPARE_OBSERVATION_ORDER")
    must(stop <= finished.astimezone(source.check()).date() + timedelta(days=1),
         "SEED_FUTURE_WINDOW")
    must(start.isoformat() in queried and
         queried[start.isoformat()]["records_count"] > 0,
         "FIRST_PAYMENT_DAY_NOT_IN_QUERY")
    rows = []
    current = start
    while current < stop:
        value = queried.get(current.isoformat())
        rows.append(value if value is not None else {
            "date": current.isoformat(), "records_count": 0, "paying_patients": 0,
            "positive_amount": "0", "negative_amount": "0", "net_amount": "0"
        })
        current += timedelta(days=1)
    packet = {
        "contract_version": 1,
        "dataset": "payments_daily_v1",
        "scope": "whole_source_database",
        "source_id": source.source_id,
        "stream_id": source.stream_id,
        "batch_id": batch_id,
        "sequence": 1,
        "source_timezone": source.source_timezone,
        "date_from": start.isoformat(),
        "date_to_exclusive": stop.isoformat(),
        "query_started_at": payments.query_started_at,
        "observed_at": payments.observed_at,
        "coverage": "full_query_window_as_observed",
        "query_sha256": PAYMENTS_SQL_SHA256,
        "schema": {
            "payment_precision": payments.payment_precision,
            "payment_scale": payments.payment_scale,
        },
        "rows": rows,
    }
    raw = json.dumps(packet, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    must(0 < len(raw) <= MAX_PAYLOAD, "SEED_PAYLOAD_TOO_LARGE")
    return raw


def receipt_metadata(source: Source, raw: bytes) -> dict:
    """No sums, patient identifiers, credentials, or raw packet logged."""
    source.check()
    must(type(raw) is bytes and 0 < len(raw) <= MAX_PAYLOAD, "SEED_PAYLOAD_TOO_LARGE")
    try:
        batch = json.loads(raw)
    except ValueError as exc:
        raise Stop("SEED_INVALID") from exc
    must(type(batch) is dict and batch.get("sequence") == 1 and
         batch.get("source_id") == source.source_id and
         batch.get("stream_id") == source.stream_id and
         batch.get("query_sha256") == PAYMENTS_SQL_SHA256, "SEED_IDENTITY_MISMATCH")
    return {
        "kind": "source_only_historical_seed_candidate",
        "source_id": source.source_id,
        "stream_id": source.stream_id,
        "date_from": batch["date_from"],
        "date_to_exclusive": batch["date_to_exclusive"],
        "seed_sha256": sha256(raw).hexdigest(),
        "query_sha256": PAYMENTS_SQL_SHA256,
        "first_date_query_sha256": FIRST_SQL_SHA256,
        "live_ident_queried": False,
        "independent_source_verified": False,
        "provisioned": False,
        "published": False,
    }
