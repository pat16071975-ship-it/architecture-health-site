"""IDENT-007 AZ v2 receiver, independent of the installed finance v1.

Only the seven fixed PR312 profiles. Explicit private registration and store
initialization; no schema creation on HTTP or report reads. Raw snapshots are
retained. A partial snapshot never becomes the authoritative full projection.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Response, request

DATASET_HASHES = {
    "service_lines_v1": "693693b886d1053b7cd875f4d864b37d547a29e5bd35a98bb1bba52183ef31d7",
    "service_payment_allocations_v1": "734b82bc78bfb08a91a3775623f78be1da4e8309fc8e4d4a38f8af32649aa538",
    "cash_operations_v1": "33d852e53f6cca79396fb0ea89c1137e4449df9f18a4a2a14fafc77426b44b2f",
    "completed_visits_v1": "2301b3fe513e44e60803d681eaef272b03f0265adeed68e458d1f4e3b331a445",
    "providers_v1": "d9547f56e6630a647ad80dba6df524e3a06a16f29e8dd69af425a9c50cfdbf2b",
    "departments_v1": "94d0eb069dec99bdb41016bc7ba20c73c7f377184ef273b90a3a0f3a9b4b1d14",
    "cash_registers_v1": "5add9dd8935e59f300b476c47d9476e16e580903e2385fff5c6aa88ea2b53ade",
}
# Existing registration anchors stay immutable. This exact Q08 candidate
# comes from the source-only IDENT007 PR330 SQL resource. Its historical
# rules are not yet proven complete: accept partial evidence only.
PAID_PERIOD_DATASET = "paid_services_period_v1"
PAID_PERIOD_CANDIDATE_QUERY = "eef360287aec3ff3d25a63cfe8e1197a83f18f9f36a521a871e225d3c890b1f9"
PAID_PERIOD_DIRECTION_QUERY = "312fe50533607bd10bfcfae5ce4fa5a3cff652c7da647233f9ee0efd293d977c"
PAID_PERIOD_ADVANCE_TRANSFER_QUERY = "14599d4da9592ca5af073e2515e94ffb92b54efce7e04eef914d6a8290a02345"
PAID_PERIOD_CORRECTIONS_QUERY = "e15a82e7357494e3968bc9513a675ffe153c0d014f5faa48cd15fe6737e0907a"
PAID_PERIOD_CANDIDATE_QUERIES = frozenset({PAID_PERIOD_CANDIDATE_QUERY, PAID_PERIOD_DIRECTION_QUERY, PAID_PERIOD_ADVANCE_TRANSFER_QUERY, PAID_PERIOD_CORRECTIONS_QUERY})
PAID_PERIOD_QUERY_HASHES = PAID_PERIOD_CANDIDATE_QUERIES
Q08_LEGACY_MEMBERSHIP_MARKER = "q08:zz-membership:v2"
Q08_LEGACY_MEMBERSHIP_STATUS = "Q08_MEMBERSHIP_V2"
Q08_V3_MEMBERSHIP_MARKER = "q08:zz-membership:v3"
Q08_V3_MEMBERSHIP_STATUS = "Q08_MEMBERSHIP_V3"
Q08_MEMBERSHIP_MARKER = "q08:zz-membership:v4"
Q08_MEMBERSHIP_STATUS = "Q08_MEMBERSHIP_V4"
Q08_INVENTORY_MARKERS = {Q08_MEMBERSHIP_STATUS: Q08_MEMBERSHIP_MARKER,
                         Q08_V3_MEMBERSHIP_STATUS: Q08_V3_MEMBERSHIP_MARKER,
                         Q08_LEGACY_MEMBERSHIP_STATUS: Q08_LEGACY_MEMBERSHIP_MARKER}
Q08_POSITIVE_INVENTORIES = (Q08_V3_MEMBERSHIP_STATUS,Q08_MEMBERSHIP_STATUS)
Q08_POSITIVE_MEMBERSHIP = "Q08_POSITIVE_MEMBERSHIP"
Q08_KNOWN_STATUS = "Q08_KNOWN"
Q08_UNKNOWN_STATUS = "Q08_UNKNOWN"
Q08_MONEY_FIELDS = ("opening","billed","paid","closing")
Q08_UNKNOWN_FIELDS = set(Q08_MONEY_FIELDS) | {"evidence_complete"}
# Only the explicitly approved query revisions below are additional;
# do not change the existing DATASET_HASHES or store binding.
SERVICE_QUERY_R2 = "320a56f29b917ab60b491a4c1cead6e0c77ff245c128157f7b24fce00d228ef0"
VISIT_QUERY_R2 = "f550c26bb269d12e91701d234134c2efcffb8388c3ef5c036f2eb8ce3028182a"
VISIT_QUERY_R3 = "f4761a94f515571b294c8ef5e8e570332186e78955769e4995ab79610d0352e2"
CASH_QUERY_R2 = "f4dadb3bcf57e2a6f99906767373c67bff6a40b1ee7852d39ad6b33cc08f38e4"
CASH_QUERY_R3 = "a93a3a7a5a35eae7f022585e8ce00ad74513c72e4b7df624e21e01fff311ecb9"
CASH_CORE_QUERIES = (CASH_QUERY_R2,CASH_QUERY_R3)
CASH_REPORT_LINK_FIELDS = {"cash_bill_match_count","cash_bill_id","cash_bill_provider_id"}
QUERY_REVISIONS = {"service_lines_v1": SERVICE_QUERY_R2, "completed_visits_v1": VISIT_QUERY_R3,
                   "cash_operations_v1": CASH_QUERY_R3}
DATA = {
    "providers_v1": "display_name active specialty department_ids source_role",
    "departments_v1": "name parent_id branch_id active",
    "cash_registers_v1": "registration_number legal_entity_id name branch_id active",
    "cash_operations_v1": "operation_date occurred_at operation_kind source_kind amount due_amount payment_method kkm_id kkm_number legal_entity_id patient_key invoice_id provider_id department_id original_operation_id status",
    "service_lines_v1": "invoice_id report_date service_date patient_key visit_id provider_id department_id service_id service_name group_path quantity unit gross_amount discount_amount billed_amount line_kind status service_item_id group_id group_placement_id",
    "service_payment_allocations_v1": "payment_id invoice_id service_line_id patient_key provider_id group_id group_path payment_date recognition_date service_date allocation_kind amount source_kind status",
    "completed_visits_v1": "visit_date patient_key provider_id department_id visit_kind source_kind status starts_at ends_at actual_seconds appointment_id plan_starts_at plan_ends_at",
    PAID_PERIOD_DATASET: "period_from period_to_exclusive level provider_id patient_key group_id opening billed paid closing evidence_complete",
}
DICTIONARIES = frozenset(("providers_v1", "departments_v1", "cash_registers_v1"))
PARTIAL_ONLY = frozenset(("cash_operations_v1", "service_payment_allocations_v1", "completed_visits_v1"))
MONEY = frozenset(("service_lines_v1", "cash_operations_v1", "service_payment_allocations_v1", PAID_PERIOD_DATASET))
DATE_FIELDS = {"service_lines_v1": "report_date", "cash_operations_v1": "operation_date",
               "service_payment_allocations_v1": "recognition_date", "completed_visits_v1": "visit_date"}
PREFIX = {"providers_v1": "", "departments_v1": "branch:", "cash_registers_v1": "kkm:",
          "service_lines_v1": "osr:", "cash_operations_v1": "pi:",
          "service_payment_allocations_v1": "company:osr:", "completed_visits_v1": ""}
TOTAL_SPECS = {
    "service_lines_v1": {"gross_amount": 10, "discount_amount": 10, "billed_amount": 10},
    "cash_operations_v1": {"amount": 10, "due_amount": 10},
    "service_payment_allocations_v1": {"amount": 10},
    "completed_visits_v1": {"actual_seconds": 7, "completed_count": None},
}
ENVELOPE = set("contract_version dataset source_id stream_id batch_id sequence source_timezone currency date_from date_to_exclusive query_started_at observed_at query_sha256 scope coverage snapshot_id part_index part_count schema rows control".split())
ROW_KEYS = set("external_id operation source_updated_at source_version unavailable_fields data tombstone".split())
CONTROL = set("row_count totals snapshot_row_count snapshot_totals unavailable_fields".split())
MAX_PAYLOAD = 512 * 1024
MAX_SEQUENCE = 9007199254740991
APP_ID = 0x415A5632
VERSION = 1
HEX = re.compile(r"[0-9a-f]{64}\Z")
TS = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,7}))?Z\Z")
DAY = re.compile(r"\d{4}-\d\d-\d\d\Z")
TOKEN = re.compile(r"Bearer ([0-9a-f]{64})\Z")
ROUTE = "/api/ident-bridge/v2"
DEFAULT_CONFIG = Path("/etc/az-ident007-az-v2/config.json")
DEFAULT_STORE = Path("/var/lib/az-ident007-az-v2/state/az-v2.sqlite3")
DEFAULT_POLICY = Path("/etc/az-ident007-az-v2/service-policy.json")
DEFAULT_Q08_CONFIG = Path("/etc/az-ident007-az-v2/q08-config.json")
DEFAULT_Q08_STORE = Path("/var/lib/az-ident007-az-v2/state/q08-v2.sqlite3")
FULL = "full_window"


class Rejected(ValueError):
    def __init__(self, code="INVALID_PACKET", status=422):
        self.code, self.status = code, status
        super().__init__(code)


def need(ok, code="INVALID_PACKET", status=422):
    if not ok:
        raise Rejected(code, status)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_value(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            need(key not in result, "DUPLICATE_JSON_KEY")
            result[key] = value
        return result

    def invalid(_):
        raise Rejected("INVALID_JSON_NUMBER")

    try:
        # UTF-8 only; never allow floating JSON numbers in the fixed wire.
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                           parse_float=invalid, parse_constant=invalid)
        def depth(v, n=0):
            need(n <= 12, "JSON_DEPTH")
            if isinstance(v, dict):
                for x in v.values():
                    depth(x, n+1)
            elif isinstance(v, list):
                for x in v:
                    depth(x, n+1)
        depth(value)
        return value
    except (UnicodeError, ValueError, RecursionError, OverflowError) as exc:
        if isinstance(exc, Rejected):
            raise
        raise Rejected("INVALID_JSON") from None


def fields(obj, required, optional=()):
    required, optional = set(required), set(optional)
    need(type(obj) is dict and required <= set(obj) <= required | optional, "JSON_FIELDS")
    return obj


def text(value, limit=128):
    need(type(value) is str and 0 < len(value) <= limit and value.strip()
         and not any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xD800 <= ord(c) <= 0xDFFF for c in value),
         "JSON_TEXT")
    return value


def uint(value, low=0, high=MAX_SEQUENCE):
    need(type(value) is int and low <= value <= high, "JSON_INTEGER")
    return value


def boolean(value):
    need(type(value) is bool, "JSON_BOOLEAN")


def uid(value):
    need(type(value) is str, "UUID")
    try:
        u = uuid.UUID(value)
        need(str(u) == value and u.int != 0, "UUID")
    except (ValueError, AttributeError):
        raise Rejected("UUID") from None
    return value


def day(value):
    need(type(value) is str and DAY.fullmatch(value), "DATE")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise Rejected("DATE") from None


def ticks(value):
    """Preserve the seventh timestamp digit (100 ns), not float timestamps."""
    need(type(value) is str, "TIME")
    match = TS.fullmatch(value)
    need(match, "TIME")
    try:
        d = datetime.fromisoformat(match.group(1))
    except ValueError:
        raise Rejected("TIME") from None
    return ((d.toordinal()*86400 + d.hour*3600 + d.minute*60 + d.second)*10_000_000
            + int((match.group(2) or "").ljust(7, "0")))


def utc(now):
    return now.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def pk(value, prefix=""):
    s = text(value)
    need(s.startswith(prefix), "PK_PREFIX")
    tail = s[len(prefix):]
    need(re.fullmatch(r"-?(?:0|[1-9][0-9]*)", tail) and len(tail) <= 11, "PK")
    n = int(tail)
    need(-(2**31) <= n < 2**31 and str(n) == tail, "PK")
    return s


def money(value, scale):
    need(type(value) is str and len(value) <= 80 and
         re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value), "DECIMAL")
    whole, _, frac = value.lstrip("-").partition(".")
    need(len(whole.lstrip("0")) <= 38-scale and len(frac) <= scale, "DECIMAL_PRECISION")
    return int(whole+frac.ljust(scale,"0")) * (-1 if value.startswith("-") else 1)


def fmt(value, scale):
    s = str(abs(value)).zfill(scale+1)
    result = ("-" if value < 0 else "") + (s[:-scale]+"."+s[-scale:] if scale else s)
    money(result, scale)
    return result


def code(value, *allowed):
    need(type(value) is str and value in allowed, "ENUM")


def path(value):
    need(type(value) is list and value, "GROUP_PATH")
    for item in value:
        text(item, 32768)


def missing(value, allowed=None):
    need(type(value) is list, "UNAVAILABLE_FIELDS")
    result = set()
    for item in value:
        text(item)
        need(item not in result and (allowed is None or item in allowed), "UNAVAILABLE_FIELDS")
        result.add(item)
    return result


def validate_row(r, ds, start, end, observed, zone, visit_kinds_r2=False, full=False, cash_links_r3=False):
    fields(r, ROW_KEYS)
    key = text(r["external_id"]) if ds == PAID_PERIOD_DATASET else pk(r["external_id"], PREFIX[ds])
    need(r["operation"] == "upsert" and r["tombstone"] is None, "SNAPSHOT_OPERATION")
    if r["source_updated_at"] is not None:
        ticks(r["source_updated_at"])
    if r["source_version"] is not None:
        need(type(r["source_version"]) is str and re.fullmatch(r"[0-9a-f]{16}", r["source_version"]), "ROW_VERSION")
    optional_keys = {"source_status"}
    if ds == "service_payment_allocations_v1":
        optional_keys.add("company_id")
    if ds=="cash_operations_v1" and cash_links_r3:
        optional_keys.update(CASH_REPORT_LINK_FIELDS)
    allowed = set(DATA[ds].split()) | optional_keys | {"source_updated_at", "source_version"}
    unknown = missing(r["unavailable_fields"], allowed)
    d = fields(r["data"], DATA[ds].split(), optional_keys)
    if "source_status" in d:
        text(d["source_status"])
    def optional(k, check):
        if d[k] is not None:
            check(d[k])
    def ref(k, prefix=""):
        optional(k, lambda v: pk(v,prefix))
    def row_day(k):
        x = day(d[k])
        need(start <= x < end, "ROW_WINDOW")
        return x
    if ds == PAID_PERIOD_DATASET:
        # Q08 is a period summary, not an individual cash event or invoice
        # allocation. Never spread its values over dates within the window.
        need(day(d["period_from"]) == start and day(d["period_to_exclusive"]) == end,
             "PAID_PERIOD_WINDOW")
        level = d["level"]
        code(level,"total","provider","patient_provider","group_provider","residual")
        boolean(d["evidence_complete"])
        if full:
            need(d["evidence_complete"] and not (unknown & set(DATA[ds].split())),
                 "PAID_PERIOD_EVIDENCE")
        ref("provider_id")
        ref("group_id","sf:")
        token = d["patient_key"]
        if token is not None:
            need(type(token) is str and re.fullmatch(r"p-[0-9a-f]{64}",token),"PATIENT_KEY")
        if level == "total":
            need(all(d[k] is None for k in ("provider_id","patient_key","group_id")),"PAID_PERIOD_TOTAL")
        if level == "provider":
            need(d["provider_id"] is not None and token is None and d["group_id"] is None,
                 "PAID_PERIOD_PROVIDER")
        if level == "patient_provider":
            need(d["provider_id"] is not None and token is not None and d["group_id"] is None,
                 "PAID_PERIOD_IDENTITY")
        if level == "group_provider":
            need(d["provider_id"] is not None and token is None and d["group_id"] is not None,
                 "PAID_PERIOD_GROUP")
        status=d.get("source_status")
        if status in (*Q08_INVENTORY_MARKERS,Q08_KNOWN_STATUS,Q08_UNKNOWN_STATUS,Q08_POSITIVE_MEMBERSHIP):
            need(not full and d["group_id"] is None,"Q08_SCOPE_EVIDENCE")
            if status==Q08_KNOWN_STATUS:
                need(level=="patient_provider" and d["evidence_complete"] is True
                     and unknown <= {"source_updated_at","source_version"}
                     and key=="q08:"+d["provider_id"]+":"+token,"Q08_KNOWN_EVIDENCE")
            else:
                need(d["evidence_complete"] is False and Q08_UNKNOWN_FIELDS<=unknown
                     and all(d[k] is None for k in Q08_MONEY_FIELDS),"Q08_UNKNOWN_MONEY")
                if status in Q08_INVENTORY_MARKERS:
                    need(key==Q08_INVENTORY_MARKERS[status] and level=="residual"
                         and d["provider_id"] is None and token is None,"Q08_MEMBERSHIP_MARKER")
                elif status==Q08_POSITIVE_MEMBERSHIP:
                    need(level=="patient_provider" and token is not None
                         and key=="q08:member:"+d["provider_id"]+":"+token,"Q08_MEMBER_ID")
                else:
                    need(token is not None and
                         ((level=="patient_provider" and key=="q08:unknown:"+d["provider_id"]+":"+token)
                          or (level=="residual" and d["provider_id"] is None
                              and key=="q08:unknown:all:"+token)),"Q08_UNKNOWN_IDENTITY")
                return key,start.isoformat(),unknown
        opening,billed,paid,closing = (money(d[k],10) for k in Q08_MONEY_FIELDS)
        need(opening+billed-paid==closing,"PAID_PERIOD_BALANCE")
        return key,start.isoformat(),unknown
    if ds == "providers_v1":
        text(d["display_name"], 32768)
        optional("active",boolean)
        for k in ("specialty","source_role"):
            optional(k,lambda v:text(v,32768))
        if d["department_ids"] is not None:
            need(type(d["department_ids"]) is list,"DEPARTMENTS")
            for v in d["department_ids"]:
                pk(v,"branch:")
        return key, None, unknown
    if ds == "departments_v1":
        text(d["name"],32768)
        need(d["branch_id"] == key,"BRANCH")
        ref("parent_id","branch:")
        optional("active",boolean)
        return key,None,unknown
    if ds == "cash_registers_v1":
        text(d["registration_number"])
        optional("legal_entity_id",text)
        optional("name",lambda v:text(v,32768))
        ref("branch_id","branch:")
        optional("active",boolean)
        return key,None,unknown
    if d["patient_key"] is not None:
        need(type(d["patient_key"]) is str and re.fullmatch(r"p-[0-9a-f]{64}",d["patient_key"]),"PATIENT_KEY")
    ref("provider_id")
    if ds != "service_payment_allocations_v1":
        ref("department_id","branch:")
    row_date = row_day(DATE_FIELDS[ds])
    if ds == "service_lines_v1":
        pk(d["invoice_id"],"ord:")
        optional("service_date",day)
        for k,p in (("visit_id",""),("service_id","sic:"),("service_item_id",""),("group_id","sf:"),("group_placement_id","sfc:")):
            ref(k,p)
        text(d["service_name"],32768)
        path(d["group_path"])
        need(money(d["quantity"],0)>0,"QUANTITY")
        optional("unit",text)
        for k in ("gross_amount","discount_amount"):
            optional(k,lambda v:money(v,10))
        billed = money(d["billed_amount"],10)
        if d["gross_amount"] is not None and d["discount_amount"] is not None:
            need(money(d["gross_amount"],10)-money(d["discount_amount"],10)==billed,"BILLED_TOTAL")
        code(d["line_kind"],"clinical","lab","retail","other","unknown")
        code(d["status"],"posted","void","corrected","unknown")
    elif ds == "cash_operations_v1":
        optional("occurred_at",ticks)
        code(d["operation_kind"],"receipt","unknown")
        need(d["source_kind"]=="PaymentsIn" and d["due_amount"] is None,"CASH_SOURCE")
        amount=money(d["amount"],10)
        optional("payment_method",lambda v:code(v,"cash","card","bank","qr","other","unknown"))
        ref("kkm_id","kkm:")
        optional("kkm_number",text)
        optional("legal_entity_id",text)
        ref("invoice_id","ord:")
        optional("original_operation_id",text)
        code(d["status"],"posted","unknown")
        need((d["kkm_id"] is None)==(d["kkm_number"] is None),"REGISTER_LINK")
        if d["kkm_number"] is not None:
            need(d["operation_kind"]=="receipt" and d["status"]=="posted" and amount>0,"FISCAL_RECEIPT")
        if cash_links_r3:
            need(CASH_REPORT_LINK_FIELDS<=set(d),"CASH_LINK_REVISION")
            count=d["cash_bill_match_count"]
            uint(count)
            ref("cash_bill_id","ord:")
            ref("cash_bill_provider_id")
            need((count==1 and d["cash_bill_id"] is not None) or
                 (count!=1 and d["cash_bill_id"] is None and d["cash_bill_provider_id"] is None),
                 "CASH_BILL_MATCH")
            need(d["invoice_id"] is None,"CASH_NOT_ALLOCATION")
    elif ds == "service_payment_allocations_v1":
        optional("payment_id",text)
        ref("invoice_id","ord:")
        ref("service_line_id","osr:")
        ref("group_id","sf:")
        optional("group_path",path)
        for k in ("payment_date","service_date"):
            optional(k,day)
        need(d["service_line_id"] is not None and key=="company:"+d["service_line_id"],"COMPANY_LINE")
        # Backward compatible optional field, no invented company/payment link.
        if d.get("company_id") is not None:
            pk(d["company_id"],"company:")
        code(d["allocation_kind"],"direct","debt_payment")
        money(d["amount"],10)
        need(d["source_kind"]=="OrderServiceRelation" and d["status"]=="posted","ALLOCATION_SOURCE")
    else:
        code(d["visit_kind"], *(("unknown","primary","repeat","consulted") if visit_kinds_r2 else ("unknown",)))
        if visit_kinds_r2 and full:
            need(d["visit_kind"]!="unknown" and "visit_kind" not in unknown, "FULL_VISIT_EVIDENCE")
        need(d["source_kind"]=="Receptions"
             and d["status"]=="completed" and d["appointment_id"]==key,"VISIT_SOURCE")
        a,b=ticks(d["starts_at"]),ticks(d["ends_at"])
        need(b>a and b<=observed and money(d["actual_seconds"],7)==b-a,"VISIT_DURATION")
        # Start date is the source-local visit date, not the UTC date.
        local=datetime.fromisoformat(d["starts_at"][:19]).replace(tzinfo=timezone.utc).astimezone(zone).date()
        need(local==row_date,"VISIT_LOCAL_DATE")
        need((d["plan_starts_at"] is None)==(d["plan_ends_at"] is None),"VISIT_PLAN")
        if d["plan_starts_at"] is not None:
            need(ticks(d["plan_ends_at"])>ticks(d["plan_starts_at"]),"VISIT_PLAN")
        if visit_kinds_r2 and d["visit_kind"]!="unknown":
            def local_day(value):
                return datetime.fromisoformat(value[:19]).replace(tzinfo=timezone.utc).astimezone(zone).date()
            need(d["plan_starts_at"] is not None and
                 local_day(d["plan_starts_at"])==local_day(d["ends_at"])==row_date,
                 "VISIT_KIND_DAY")
    return key,row_date.isoformat(),unknown


def totals(ds, coverage, rows):
    """Scaled integer control totals; never use SQLite REAL or binary floats."""
    if coverage=="unavailable":
        return {}
    if ds == PAID_PERIOD_DATASET:
        # A part can contain no total row. Sum neither patients nor groups
        # into the authoritative total; that would count the same money twice.
        keys=("opening","billed","paid","closing")
        total=None
        for row in rows:
            d=row["data"]
            if d["level"]=="total":
                need(total is None,"PAID_PERIOD_TOTAL")
                total={key:fmt(money(d[key],10),10) for key in keys}
        return dict.fromkeys(keys) if total is None else total
    specs=TOTAL_SPECS.get(ds,{})
    sums={k:0 for k in specs}
    for r in rows:
        d=r["data"]
        for k,scale in specs.items():
            if k=="completed_count":
                sums[k]+=1
            elif sums[k] is not None:
                sums[k]=None if d[k] is None else sums[k]+money(d[k],scale)
    if ds=="service_lines_v1" and coverage!=FULL:
        sums=dict.fromkeys(sums)
    if ds=="cash_operations_v1":
        sums["due_amount"]=None
    return {k:(None if v is None else uint(v) if specs[k] is None else fmt(v,specs[k]))
            for k,v in sums.items()}


def same_totals(got, expected):
    need(type(got) is dict and canonical(got)==canonical(expected),"CONTROL_TOTALS")


def finished_fact_days(c, sid, start):
    """Read only finished multipart windows, never in-flight accepted parts.

    Coverage is deliberately preserved. A finished partial packet is not an
    applied full window and cannot become an authoritative report source.
    """
    for day_key, snapshot_id, coverage, observed_at, applied_at in c.execute("""
        SELECT h.day,s.snapshot_id,s.coverage,s.observed_at,s.applied_at
        FROM day_heads h
        JOIN snapshots s ON s.stream_id=h.stream_id
                        AND s.snapshot_id=h.latest_snapshot_id
        WHERE h.stream_id=? AND h.day>=?
        ORDER BY h.day
        """, (sid, start)):
        rows = [json.loads(row[0]) for row in c.execute(
            "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=? "
            "AND day=? ORDER BY external_id", (sid, snapshot_id, day_key))]
        yield day_key, coverage, observed_at, applied_at, rows


class Registration:
    """One already registered organization/source; independent streams."""
    def __init__(self, obj):
        fields(obj, ("organization_id","source_id","source_timezone","scope","streams",
                     "max_store_bytes","min_free_bytes"))
        self.org=uid(obj["organization_id"])
        self.source=uid(obj["source_id"])
        self.zone_name=text(obj["source_timezone"],100)
        self.zone=ZoneInfo(self.zone_name)
        need(obj["scope"]=="whole_source_database","SCOPE")
        self.maximum=uint(obj["max_store_bytes"],16*1024**2,8*1024**3)
        self.reserve=uint(obj["min_free_bytes"],16*1024**2,8*1024**3)
        need(type(obj["streams"]) is list and 1<=len(obj["streams"])<=len(DATA),"STREAMS")
        self.streams={}
        datasets,verifiers=set(),set()
        for s in obj["streams"]:
            fields(s,("dataset","stream_id","token_sha256","query_sha256"))
            ds=text(s["dataset"])
            sid=uid(s["stream_id"])
            verifier=s["token_sha256"]
            need(ds in DATA and ds not in datasets and sid not in self.streams
                 and type(verifier) is str and HEX.fullmatch(verifier) and verifier not in verifiers
                 and (s["query_sha256"] in PAID_PERIOD_QUERY_HASHES
                      if ds == PAID_PERIOD_DATASET else s["query_sha256"]==DATASET_HASHES[ds]),
                 "STREAM_BINDING")
            self.streams[sid]=dict(s)
            datasets.add(ds)
            verifiers.add(verifier)
        self.binding=sha(canonical([self.org,self.source,self.zone_name,
            sorted((sid,s["dataset"],s["query_sha256"]) for sid,s in self.streams.items())]).encode())

    def authenticate(self, header):
        match=TOKEN.fullmatch(header or "")
        if not match:
            raise Rejected("UNAUTHORIZED",401)
        digest=sha(match.group(1).encode("ascii"))
        found=[sid for sid,s in self.streams.items() if hmac.compare_digest(s["token_sha256"],digest)]
        need(len(found)==1,"UNAUTHORIZED",401)
        return found[0]


def query_allowed(dataset, registered, supplied):
    return supplied == registered or (
        dataset in QUERY_REVISIONS
        and registered == DATASET_HASHES[dataset]
        and (supplied == QUERY_REVISIONS[dataset] or
             (dataset == "completed_visits_v1" and supplied == VISIT_QUERY_R2) or
             (dataset == "cash_operations_v1" and supplied == CASH_QUERY_R2))
    )


def validate(raw, reg, sid, now):
    need(type(raw) is bytes and 0<len(raw)<=MAX_PAYLOAD,"BODY_SIZE",413)
    p=fields(json_value(raw),ENVELOPE)
    ds=reg.streams[sid]["dataset"]
    need(type(p["contract_version"]) is int and p["contract_version"]==2
         and (p["dataset"],p["stream_id"],p["source_id"],p["source_timezone"],p["scope"])
         ==(ds,sid,reg.source,reg.zone_name,"whole_source_database")
         and query_allowed(ds,reg.streams[sid]["query_sha256"],p["query_sha256"]),
         "PACKET_BINDING")
    uid(p["batch_id"]);uid(p["snapshot_id"]);uint(p["sequence"],1)
    observed=ticks(p["observed_at"])
    need(ticks(p["query_started_at"])<=observed<=ticks(utc(now+timedelta(minutes=5))),"OBSERVATION_TIME")
    code(p["coverage"],FULL,"partial_window","unavailable")
    coverage=p["coverage"]
    visit_kinds_r2 = ds=="completed_visits_v1" and p["query_sha256"] in (VISIT_QUERY_R2,VISIT_QUERY_R3)
    cash_core_r2 = ds=="cash_operations_v1" and p["query_sha256"] in CASH_CORE_QUERIES
    cash_links_r3 = ds=="cash_operations_v1" and p["query_sha256"]==CASH_QUERY_R3
    need(ds not in PARTIAL_ONLY or coverage!=FULL or visit_kinds_r2 or cash_core_r2,"UNPROVEN_FULL_REPORT")
    need(p["currency"]==("RUB" if ds in MONEY else None),"CURRENCY")
    schema=fields(p["schema"],("version","money_scale","qty_scale"))
    need(canonical(schema)==canonical({"version":1,"money_scale":10 if ds in MONEY else None,
           "qty_scale":0 if ds=="service_lines_v1" else 7 if ds=="completed_visits_v1" else None}),"SCHEMA")
    start=end=None
    if ds in DICTIONARIES:
        need(p["date_from"] is None and p["date_to_exclusive"] is None,"DICTIONARY_WINDOW")
    else:
        start,end=day(p["date_from"]),day(p["date_to_exclusive"])
        local=datetime.fromisoformat(p["observed_at"][:19]).replace(tzinfo=timezone.utc).astimezone(reg.zone).date()
        need(1<=(end-start).days<=31 and end<=local+timedelta(days=1),"FACT_WINDOW")
        if visit_kinds_r2 and coverage==FULL:
            need(end<=local,"VISIT_CLOSED_WINDOW")
        if cash_core_r2 and coverage==FULL:
            need(end<=local,"CASH_CLOSED_WINDOW")
        if ds==PAID_PERIOD_DATASET:
            need(start.day==1 and (end-timedelta(days=1)).replace(day=1)==start,
                 "PAID_PERIOD_MONTH_WINDOW")
            if p["query_sha256"] in PAID_PERIOD_CANDIDATE_QUERIES:
                need(coverage!=FULL,"PAID_PERIOD_CANDIDATE_PARTIAL_ONLY")
            if coverage==FULL:
                need(end<=local,"PAID_PERIOD_CLOSED_WINDOW")
    count=uint(p["part_count"],1,2**31-1);idx=uint(p["part_index"],1,count)
    c=fields(p["control"],CONTROL,("cash_observed_complete",))
    cash_evidence=False
    if "cash_observed_complete" in c:
        cash_evidence=c["cash_observed_complete"]
        boolean(cash_evidence)
        need(cash_core_r2 and coverage!="unavailable" and (coverage!=FULL or cash_evidence),
             "CASH_OBSERVATION")
        if cash_evidence and coverage!=FULL:
            need(start==local and end==local+timedelta(days=1),"CASH_OBSERVATION_WINDOW")
    need(type(p["rows"]) is list and uint(c["row_count"])==len(p["rows"]),"ROW_COUNT")
    uint(c["snapshot_row_count"],len(p["rows"]))
    unavailable=missing(c["unavailable_fields"])
    need(type(c["snapshot_totals"]) is dict,"SNAPSHOT_TOTALS")
    if coverage=="unavailable":
        need(not p["rows"] and c["snapshot_row_count"]==0 and idx==count==1
             and c["totals"]==c["snapshot_totals"]=={} and unavailable,"UNAVAILABLE_SHAPE")
    seen=set(); parsed=[]
    for r in p["rows"]:
        key, d, unknown=validate_row(r,ds,start,end,observed,reg.zone,visit_kinds_r2,coverage==FULL,cash_links_r3)
        need(key not in seen and unknown<=unavailable,"ROW_CONTROL")
        seen.add(key)
        parsed.append((key,d,canonical(r)))
        if cash_core_r2 and (coverage==FULL or cash_evidence):
            data=r["data"]
            excluded=(cash_evidence and data.get("source_status")=="no_fiscal_check"
                      and data["operation_kind"]=="unknown" and data["status"]=="unknown"
                      and data["kkm_id"] is None and data["kkm_number"] is None)
            if money(data["amount"],10)>0:
                need(data["occurred_at"] is not None and (excluded or
                     (data["operation_kind"]=="receipt" and data["status"]=="posted"
                      and all(data[k] is not None for k in ("kkm_id","kkm_number")))),
                     "FULL_CASH_CORE")
                happened=datetime.fromisoformat(data["occurred_at"][:19]).replace(tzinfo=timezone.utc)
                need(happened.astimezone(reg.zone).date().isoformat()==d,"CASH_LOCAL_DATE")
        if ds=="service_lines_v1" and coverage==FULL:
            data=r["data"]
            # The exact sender marks unsupported corrections partial. A full
            # window must actually include the monetary and linking evidence.
            need(all(data[k] is not None for k in ("provider_id","patient_key","department_id",
                 "service_id","group_id","service_item_id","group_placement_id",
                 "gross_amount","discount_amount")) and data["status"]=="posted"
                 and data["line_kind"] in ("clinical","lab","retail"),"FULL_SERVICE_EVIDENCE")
            gross=money(data["gross_amount"],10)
            discount=money(data["discount_amount"],10)
            need(0<=discount<=gross,"FULL_SERVICE_MONEY")
    same_totals(c["totals"],totals(ds,coverage,p["rows"]))
    shared=canonical({**{k:p[k] for k in ENVELOPE-{"batch_id","sequence","part_index","rows","control"}},
        "snapshot_row_count":c["snapshot_row_count"],"snapshot_totals":c["snapshot_totals"],
        "unavailable_fields":c["unavailable_fields"],
        **({"cash_observed_complete":cash_evidence} if "cash_observed_complete" in c else {})})
    return p,parsed,shared,observed


SCHEMA = """
CREATE TABLE binding(id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL);
CREATE TABLE batches(
 stream_id TEXT NOT NULL, sequence INTEGER NOT NULL, batch_id TEXT NOT NULL,
 snapshot_id TEXT NOT NULL, part_index INTEGER NOT NULL, part_count INTEGER NOT NULL,
 digest TEXT NOT NULL, raw BLOB NOT NULL, shared TEXT NOT NULL, observed INTEGER NOT NULL,
 accepted_at TEXT NOT NULL, PRIMARY KEY(stream_id,sequence), UNIQUE(stream_id,batch_id),
 UNIQUE(stream_id,snapshot_id,part_index));
CREATE TABLE snapshots(
 stream_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, dataset TEXT NOT NULL,
 first_seq INTEGER NOT NULL, last_seq INTEGER NOT NULL, start TEXT, end TEXT,
 observed_at TEXT NOT NULL, accepted_at TEXT NOT NULL, coverage TEXT NOT NULL,
 row_count INTEGER NOT NULL, totals TEXT NOT NULL, applied_at TEXT,
 PRIMARY KEY(stream_id,snapshot_id));
CREATE TABLE snapshot_rows(
 stream_id TEXT NOT NULL, snapshot_id TEXT NOT NULL, external_id TEXT NOT NULL,
 day TEXT, row_json TEXT NOT NULL, PRIMARY KEY(stream_id,snapshot_id,external_id));
CREATE INDEX snapshot_day ON snapshot_rows(stream_id,snapshot_id,day);
CREATE INDEX snapshot_external ON snapshot_rows(stream_id,external_id,day);
CREATE TABLE day_heads(
 stream_id TEXT NOT NULL, day TEXT NOT NULL, full_snapshot_id TEXT,
 latest_snapshot_id TEXT NOT NULL, invalidated INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(stream_id,day));
CREATE TABLE dictionary_heads(stream_id TEXT PRIMARY KEY, snapshot_id TEXT NOT NULL);
"""


def safe_private(path, directory=False):
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path,"PRIVATE_PATH",503)
    s=path.lstat()
    need((stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode))
         and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)&0o077==0
         and (directory or s.st_nlink==1),"PRIVATE_MODE",503)


def private_config(path):
    path=Path(path)
    need(path.is_absolute() and path.resolve(strict=True)==path,"CONFIG_PATH",503)
    for parent in path.parents:
        s=parent.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,"CONFIG_PARENT",503)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==0
             and stat.S_IMODE(s.st_mode) in (0o600,0o640),"CONFIG_MODE",503)
        raw=f.read(256*1024+1)
    need(len(raw)<=256*1024,"CONFIG_SIZE",503)
    return json_value(raw)


class Store:
    def __init__(self, path, registration):
        self.path=Path(path)
        self.reg=registration

    @contextmanager
    def connect(self, readonly=True):
        safe_private(self.path.parent,True)
        safe_private(self.path)
        c=sqlite3.connect(self.path.as_uri()+("?mode=ro" if readonly else "?mode=rw"),
                          uri=True,isolation_level=None,timeout=10)
        c.row_factory=sqlite3.Row
        try:
            c.execute("PRAGMA trusted_schema=OFF")
            need(c.execute("PRAGMA application_id").fetchone()[0]==APP_ID
                 and c.execute("PRAGMA user_version").fetchone()[0]==VERSION
                 and c.execute("PRAGMA journal_mode").fetchone()[0]=="delete","STORE_FORMAT",503)
            need(c.execute("SELECT digest FROM binding WHERE id=1").fetchone()[0]==self.reg.binding,"STORE_BINDING",503)
            if readonly:
                c.execute("PRAGMA query_only=ON")
            else:
                c.execute("PRAGMA synchronous=FULL")
            yield c
        finally:
            c.close()

    def initialize(self):
        # Only an explicit operator CLI calls this; never replace an old store.
        safe_private(self.path.parent,True)
        need(not os.path.lexists(self.path),"STORE_EXISTS",409)
        fd,name=tempfile.mkstemp(prefix=".az-v2-init-",dir=self.path.parent)
        os.close(fd)
        temp=Path(name)
        try:
            with closing(sqlite3.connect(temp)) as c:
                c.execute("PRAGMA synchronous=FULL")
                c.executescript(SCHEMA)
                c.execute("PRAGMA application_id="+str(APP_ID))
                c.execute("PRAGMA user_version="+str(VERSION))
                c.execute("INSERT INTO binding VALUES(1,?)",(self.reg.binding,))
                c.commit()
            with temp.open("rb") as f:
                os.fsync(f.fileno())
            os.link(temp,self.path)
            temp.unlink()
            d=os.open(self.path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(d)
            finally: os.close(d)
        finally:
            temp.unlink(missing_ok=True)

    def ack(self,p,digest,accepted,status):
        return {"contract_version":2,"dataset":p["dataset"],"source_id":self.reg.source,
                "stream_id":p["stream_id"],"batch_id":p["batch_id"],"sequence":p["sequence"],
                "payload_sha256":digest,"accepted_at":accepted,"status":status}

    def ingest(self,sid,raw,now=None):
        now=now or datetime.now(timezone.utc)
        p,rows,shared,observed=validate(raw,self.reg,sid,now)
        digest=sha(raw);seq=p["sequence"];snap=p["snapshot_id"];idx=p["part_index"];count=p["part_count"]
        with self.connect(False) as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                old=c.execute("SELECT * FROM batches WHERE stream_id=? AND sequence=?",(sid,seq)).fetchone()
                if old is not None:
                    need(old["digest"]==digest and old["raw"]==raw and old["batch_id"]==p["batch_id"],
                         "SEQUENCE_CONFLICT",409)
                    result=self.ack(p,digest,old["accepted_at"],"already_accepted")
                    c.commit()
                    return result
                last=c.execute("SELECT * FROM batches WHERE stream_id=? ORDER BY sequence DESC LIMIT 1",(sid,)).fetchone()
                need(seq==(last["sequence"]+1 if last else 1),"SEQUENCE_GAP",409)
                need(last is None or observed>=last["observed"],"OBSERVATION_REGRESSION",409)
                if idx==1:
                    need(last is None or last["part_index"]==last["part_count"],"PENDING_SNAPSHOT",409)
                    if last is not None and p["dataset"] in QUERY_REVISIONS:
                        # Check at a new snapshot boundary, inside the same
                        # write transaction as the sequence and durable ACK.
                        # Exact old retries already returned above. Pending
                        # parts must match all shared metadata, including hash.
                        previous_query = json.loads(last["shared"])["query_sha256"]
                        need(query_allowed(p["dataset"],
                             self.reg.streams[sid]["query_sha256"],previous_query),
                             "STORED_QUERY_BINDING",503)
                        need(previous_query != QUERY_REVISIONS.get(p["dataset"])
                             or p["query_sha256"] == previous_query,
                             "QUERY_REVISION_DOWNGRADE",409)
                        if p["dataset"] == "completed_visits_v1" and previous_query == VISIT_QUERY_R2:
                            need(p["query_sha256"] in (VISIT_QUERY_R2,VISIT_QUERY_R3),
                                 "QUERY_REVISION_DOWNGRADE",409)
                        if p["dataset"]=="cash_operations_v1" and previous_query==CASH_QUERY_R2:
                            need(p["query_sha256"] in CASH_CORE_QUERIES,"QUERY_REVISION_DOWNGRADE",409)
                    need(c.execute("SELECT 1 FROM batches WHERE stream_id=? AND snapshot_id=?",(sid,snap)).fetchone() is None,
                         "SNAPSHOT_REUSE",409)
                else:
                    need(last is not None and last["snapshot_id"]==snap and last["part_index"]==idx-1
                         and last["shared"]==shared,"SNAPSHOT_CONFLICT",409)
                pages=c.execute("PRAGMA page_count").fetchone()[0]
                size=c.execute("PRAGMA page_size").fetchone()[0]
                maximum=self.reg.maximum//size
                need(pages<maximum and shutil.disk_usage(self.path.parent).free >= self.reg.reserve+4*MAX_PAYLOAD,
                     "STORE_CAPACITY",503)
                need(c.execute("PRAGMA max_page_count="+str(maximum)).fetchone()[0]==maximum,"STORE_CAPACITY",503)
                accepted=utc(now)
                c.execute("INSERT INTO batches VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (sid,seq,p["batch_id"],snap,idx,count,digest,raw,shared,observed,accepted))
                c.executemany("INSERT INTO snapshot_rows VALUES(?,?,?,?,?)",
                              ((sid,snap,key,d,row) for key,d,row in rows))
                if idx==count:
                    self.finish(c,sid,p,accepted)
                c.commit()  # No ACK before durable commit.
                return self.ack(p,digest,accepted,"accepted")
            except sqlite3.IntegrityError:
                c.rollback()
                raise Rejected("DUPLICATE_ID_OR_BATCH",409) from None
            except BaseException:
                c.rollback()
                raise

    def finish(self,c,sid,p,accepted):
        snap=p["snapshot_id"];ds=p["dataset"];coverage=p["coverage"]
        total_rows=c.execute("SELECT count(*) FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,snap)).fetchone()[0]
        need(total_rows==p["control"]["snapshot_row_count"],"SNAPSHOT_ROW_COUNT")
        it=(json.loads(r[0]) for r in c.execute("SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,snap)))
        same_totals(p["control"]["snapshot_totals"],totals(ds,coverage,it))
        if ds==PAID_PERIOD_DATASET and coverage!= "unavailable":
            identities=set()
            has_total=False
            has_membership=False
            scoped_statuses=[]
            for raw, in c.execute(
                    "SELECT row_json FROM snapshot_rows WHERE stream_id=? AND snapshot_id=?",(sid,snap)):
                d=json.loads(raw)["data"]
                identity=(d["level"],d["provider_id"],d["patient_key"],d["group_id"])
                need(identity not in identities,"PAID_PERIOD_DUPLICATE")
                identities.add(identity)
                has_total=has_total or d["level"]=="total"
                has_membership=has_membership or d["level"]=="patient_provider"
                scoped_statuses.append(d.get("source_status"))
            scoped_kinds=(*Q08_INVENTORY_MARKERS,Q08_KNOWN_STATUS,Q08_UNKNOWN_STATUS,Q08_POSITIVE_MEMBERSHIP)
            if any(s in scoped_kinds for s in scoped_statuses):
                need(coverage=="partial_window" and p["query_sha256"]==PAID_PERIOD_CORRECTIONS_QUERY
                     and sum(s in Q08_INVENTORY_MARKERS for s in scoped_statuses)==1
                     and all(s in scoped_kinds for s in scoped_statuses)
                     and (Q08_POSITIVE_MEMBERSHIP not in scoped_statuses
                          or any(s in Q08_POSITIVE_INVENTORIES for s in scoped_statuses)),"Q08_MEMBERSHIP_INVENTORY")
            if coverage==FULL:
                need(has_total and has_membership,"PAID_PERIOD_MEMBERSHIP_UNAVAILABLE")
        seq=p["sequence"]
        c.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (sid,snap,ds,seq-p["part_count"]+1,seq,p["date_from"],p["date_to_exclusive"],
                   p["observed_at"],accepted,coverage,total_rows,canonical(p["control"]["snapshot_totals"]),
                   accepted if coverage==FULL else None))
        if ds in DICTIONARIES:
            if coverage==FULL:
                c.execute("INSERT INTO dictionary_heads VALUES(?,?) ON CONFLICT(stream_id) DO UPDATE SET snapshot_id=excluded.snapshot_id",(sid,snap))
            return
        if ds==PAID_PERIOD_DATASET:
            # Period aggregates use exact snapshot bounds; overlapping MTD
            # periods are independent, not day-head replacements. The existing
            # Q08 report adapter selects the latest exact period.
            return
        a,b=day(p["date_from"]),day(p["date_to_exclusive"])
        if coverage==FULL:
            # A stable source ID moving outside its previous date window
            # invalidates that old day's full projection until refreshed.
            c.execute("""
                UPDATE day_heads SET invalidated=1
                WHERE stream_id=? AND (day<? OR day>=?) AND EXISTS(
                 SELECT 1 FROM snapshot_rows old JOIN snapshot_rows new
                  ON old.stream_id=new.stream_id AND old.external_id=new.external_id
                 WHERE old.stream_id=day_heads.stream_id AND old.snapshot_id=day_heads.full_snapshot_id
                   AND old.day=day_heads.day AND new.snapshot_id=?)
                """,(sid,a.isoformat(),b.isoformat(),snap))
        while a<b:
            d=a.isoformat()
            if coverage==FULL:
                c.execute("""INSERT INTO day_heads VALUES(?,?,?,?,0) ON CONFLICT(stream_id,day)
                           DO UPDATE SET full_snapshot_id=excluded.full_snapshot_id,
                           latest_snapshot_id=excluded.latest_snapshot_id,invalidated=0""",(sid,d,snap,snap))
            else:
                c.execute("""INSERT INTO day_heads VALUES(?,?,NULL,?,0) ON CONFLICT(stream_id,day)
                           DO UPDATE SET latest_snapshot_id=excluded.latest_snapshot_id""",(sid,d,snap))
            a+=timedelta(days=1)

    def status(self,sid):
        with self.connect() as c:
            c.execute("BEGIN")
            count,seq,last=c.execute("SELECT count(*),max(sequence),max(accepted_at) FROM batches WHERE stream_id=?",(sid,)).fetchone()
            applied=c.execute("SELECT snapshot_id,applied_at,coverage FROM snapshots WHERE stream_id=? AND applied_at IS NOT NULL ORDER BY last_seq DESC LIMIT 1",(sid,)).fetchone()
            return {"status":"ready","dataset":self.reg.streams[sid]["dataset"],"source_id":self.reg.source,
                    "stream_id":sid,"accepted_batches":count,"max_sequence":seq,"last_accepted_at":last,
                    "mode":"ingest_v2","last_applied_snapshot_id":applied[0] if applied else None,
                    "last_applied_at":applied[1] if applied else None,
                    "last_applied_coverage":applied[2] if applied else None,"last_error_code":None}


def configured_store():
    config=os.environ.get("AZ_IDENT_V2_CONFIG")
    store=os.environ.get("AZ_IDENT_V2_STORE")
    if config or store:
        need(bool(config and store),"V2_NOT_CONFIGURED",503)
        return Store(Path(store),Registration(private_config(config)))
    # Registration is published last, atomically, after the private store is
    # initialized. No systemd environment edit or restart is needed to enable it.
    if not os.path.lexists(DEFAULT_CONFIG):
        return None
    return Store(DEFAULT_STORE,Registration(private_config(DEFAULT_CONFIG)))


def validate_paid_period_registration(base, q08):
    """Only add a single independently bound Q08 stream for the same source.

    Separate protected storage preserves the seven existing immutable query
    anchors, registration digest, sequences, ACKs and all accepted history.
    """
    need(base is not None and q08 is not None, "Q08_NOT_CONFIGURED", 503)
    old, new = base.reg, q08.reg
    need((old.org, old.source, old.zone_name) == (new.org, new.source, new.zone_name)
         and len(new.streams) == 1
         and all(s["dataset"] == PAID_PERIOD_DATASET for s in new.streams.values())
         and all(s["dataset"] != PAID_PERIOD_DATASET for s in old.streams.values())
         and not (set(old.streams) & set(new.streams))
         and not ({s["token_sha256"] for s in old.streams.values()}
                  & {s["token_sha256"] for s in new.streams.values()})
         and base.path.resolve() != q08.path.resolve(),
         "Q08_REGISTRATION_BINDING", 503)
    return q08


def configured_paid_period_store(base):
    config = os.environ.get("AZ_IDENT_Q08_CONFIG")
    path = os.environ.get("AZ_IDENT_Q08_STORE")
    if config or path:
        need(bool(config and path), "Q08_NOT_CONFIGURED", 503)
    else:
        # A non-default receiver configuration never implicitly inherits a
        # default production sidecar. Both explicit paths must be supplied.
        if os.environ.get("AZ_IDENT_V2_CONFIG") or os.environ.get("AZ_IDENT_V2_STORE"):
            return None
        if not os.path.lexists(DEFAULT_Q08_CONFIG):
            return None
        config, path = DEFAULT_Q08_CONFIG, DEFAULT_Q08_STORE
    return validate_paid_period_registration(
        base, Store(Path(path), Registration(private_config(config))))


def register(app, receiver=None, clock=None, paid_receiver=None, refresh_lookup=None):
    """Machine-only endpoints. The existing v1 routes are not registered here."""
    def respond(value,status=200):
        return Response(canonical(value),status=status,mimetype="application/json",
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    def handle(is_status):
        try:
            # HTTPS must be provided by the trusted local reverse proxy/WSGI
            # configuration, not an arbitrary client-supplied forwarding header.
            need(request.is_secure,"HTTPS_REQUIRED",400)
            header=request.headers.get("Authorization")
            need(TOKEN.fullmatch(header or ""),"UNAUTHORIZED",401)
            store=receiver or configured_store()
            need(store is not None,"V2_NOT_CONFIGURED",503)
            try:
                sid=store.reg.authenticate(header)
            except Rejected as exc:
                if exc.status != 401:
                    raise
                # Legacy callers never depend on the optional Q08 sidecar.
                # Only a bearer not belonging to the existing streams can
                # select it; source/stream/token collision is rejected.
                q08=(paid_receiver if receiver is not None
                     else configured_paid_period_store(store))
                need(q08 is not None,"UNAUTHORIZED",401)
                store=validate_paid_period_registration(store,q08)
                sid=store.reg.authenticate(header)
            need(not request.headers.get("Content-Encoding") and not request.headers.get("Transfer-Encoding"),"TRANSPORT",400)
            if is_status and request.args.getlist("refresh")==["1"]:
                need(set(request.args)=={"stream_id","refresh"} and request.args.getlist("stream_id")==[sid],
                     "STATUS_BINDING",401)
                need(refresh_lookup is not None,"REFRESH_UNAVAILABLE",404)
                value=refresh_lookup(store, clock() if clock else datetime.now(timezone.utc))
                return respond({"source_id":store.reg.source,"stream_id":sid,
                                "dataset":store.reg.streams[sid]["dataset"],**value})
            if is_status:
                need(set(request.args)=={"stream_id"} and request.args.getlist("stream_id")==[sid],
                     "STATUS_BINDING",401)
                return respond(store.status(sid))
            need(not request.query_string,"TRANSPORT",400)
            need(request.mimetype=="application/json","CONTENT_TYPE",415)
            need(request.content_length is not None, "LENGTH_REQUIRED",411)
            need(0<request.content_length<=MAX_PAYLOAD,"BODY_SIZE",413)
            raw=request.stream.read(MAX_PAYLOAD+1)
            need(len(raw)==request.content_length,"BODY_LENGTH",400)
            return respond(store.ingest(sid,raw,clock() if clock else None))
        except Rejected as exc:
            return respond({"error":exc.code},exc.status)
        except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,OverflowError,RecursionError):
            return respond({"error":"RECEIVER_UNAVAILABLE"},503)

    @app.get(ROUTE+"/status",endpoint="ident_az_v2_status")
    def status_route():
        return handle(True)

    @app.post(ROUTE+"/batches",endpoint="ident_az_v2_batches")
    def batches_route():
        return handle(False)


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--init",action="store_true")
    mode.add_argument("--init-q08",action="store_true")
    args=parser.parse_args()
    base=configured_store()
    need(base is not None,"V2_NOT_CONFIGURED",503)
    if args.init_q08:
        # Explicit operator operation. Check the original binding without
        # changing the existing database; initialize only the new sidecar.
        with base.connect():
            pass
        store=configured_paid_period_store(base)
        need(store is not None,"Q08_NOT_CONFIGURED",503)
        store.initialize()
        print("AZ_IDENT_Q08_STORE=READY; EXISTING_STREAMS=UNCHANGED")
    else:
        base.initialize()
        print("AZ_IDENT_V2_STORE=READY; FINANCE_V1=UNCHANGED")


if __name__=="__main__":
    main()
