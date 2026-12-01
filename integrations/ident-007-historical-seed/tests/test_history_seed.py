"""Synthetic-only IDENT-007-02 tests; never connect to real IDENT or AZ BAZE."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "integrations/ident-007-historical-seed"))
sys.path.insert(0, str(ROOT / "integrations/ident-006-receiver"))
sys.path.insert(0, str(ROOT / "integrations/ident-007-autonomous-finance"))
import history_seed as s
import shadow_finance as finance
from core import receiver as audited_006a_reference

ORG = "11111111-1111-4111-8111-111111111111"
SRC = "22222222-2222-4222-8222-222222222222"
STREAM = "33333333-3333-4333-8333-333333333333"
BATCH = "44444444-4444-4444-8444-444444444444"
QUERY = s.FIRST_SQL_SHA256
UTC = timezone.utc
NOW = datetime(2026, 11, 3, 8, 5, 0, tzinfo=UTC)
BEFORE_TIME = "2026-11-03T08:00:00.000000Z"
QUERY_START = "2026-11-03T08:01:00.000000Z"
QUERY_END = "2026-11-03T08:01:02.000000Z"
AFTER_TIME = "2026-11-03T08:02:00.000000Z"


def record(day="2026-10-01", amount="100.00", *, count=1, patients=1):
    return {"date":day,"records_count":count,"paying_patients":patients,
            "positive_amount":amount,"negative_amount":"0","net_amount":amount}


class Case(unittest.TestCase):
    def setUp(self):
        self.src = s.Source(ORG,SRC,STREAM)
        self.before = s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",500)],observed_at=BEFORE_TIME,query_sha256=QUERY)
        self.after = s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",500)],observed_at=AFTER_TIME,query_sha256=QUERY)
        self.payment = s.PaymentResult(18,2,QUERY_START,QUERY_END,(
            record(), record("2026-10-12","150.00"),
        ))

    def seed(self, source=None, before=None, after=None, payment=None, *, now=NOW, batch_id=BATCH):
        return s.create_historical_seed(
            self.src if source is None else source,
            self.before if before is None else before,
            self.payment if payment is None else payment,
            self.after if after is None else after,
            batch_id=batch_id,now=now)

    def rejected(self, label, action):
        with self.assertRaisesRegex(s.Stop, "^" + label + "$"):
            action()

    def test_exact_hashes_and_query_is_static_select(self):
        self.assertEqual(sha256(s.first_date_sql()).hexdigest(),QUERY)
        sql=s.first_date_sql().decode()
        self.assertIn("MIN(DatePayment)",sql)
        self.assertIn("COUNT_BIG(*)",sql)
        self.assertIn("dbo.PaymentsIn",sql)
        self.assertEqual(sql.count("SELECT"),1)
        self.assertNotIn("NOLOCK",sql)
        self.assertNotIn("UPDATE ",sql)
        self.assertNotIn("INSERT ",sql)
        self.assertNotIn("EXEC ",sql)
        self.assertEqual(s.PAYMENTS_SQL_SHA256,audited_006a_reference.query_sha256())

    def test_sql_resource_change_stops(self):
        with tempfile.TemporaryDirectory() as d:
            foreign=Path(d)/"first_payment_day.sql"
            foreign.write_bytes(s.first_date_sql().replace(b"MIN(DatePayment)",b"MAX(DatePayment)"))
            with patch.object(s,"FIRST_SQL_FILE",foreign):
                self.rejected("FIRST_SQL_FINGERPRINT",s.first_date_sql)

    def test_first_payment_extraction_requires_one_typed_row(self):
        self.rejected("NO_HISTORICAL_PAYMENTS",lambda:s.evidence_from_typed_sql_row(
            self.src,[(None,0)],observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("NO_HISTORICAL_PAYMENTS",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",0)],observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("FIRST_SQL_RESULT_SHAPE",lambda:s.evidence_from_typed_sql_row(
            self.src,[],observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("FIRST_SQL_RESULT_SHAPE",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",12),("2026-10-02",1)],
            observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("INTEGER_INVALID",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",True)],observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("INTEGER_INVALID",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",3.0)],observed_at=BEFORE_TIME,query_sha256=QUERY))
        self.rejected("DATE_INVALID",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-02-30",1)],observed_at=BEFORE_TIME,query_sha256=QUERY))

    def test_immutable_seed_verifies_with_existing_006a_and_007_contracts(self):
        raw=self.seed()
        self.assertLess(len(raw),s.MAX_PAYLOAD)
        result=audited_006a_reference.validate(raw,audited_006a_reference.Identity(SRC,STREAM,"Asia/Novosibirsk"))
        self.assertEqual(result["sequence"],1)
        self.assertEqual(result["date_from"],"2026-10-01")
        self.assertEqual(result["date_to_exclusive"],"2026-11-01")
        self.assertEqual(len(result["rows"]),31)
        self.assertEqual(result["rows"][0],record())
        self.assertEqual(result["rows"][11],record("2026-10-12","150.00"))
        self.assertEqual(result["rows"][1]["records_count"],0)
        self.assertEqual(result["rows"][1]["net_amount"],"0")
        decoded=finance._decode_packet(raw,finance.Scope(ORG,SRC,STREAM,"Asia/Novosibirsk"))
        self.assertEqual(decoded,result)
        receipt=s.receipt_metadata(self.src,raw)
        self.assertEqual(receipt["seed_sha256"],sha256(raw).hexdigest())
        self.assertFalse(receipt["live_ident_queried"])
        self.assertFalse(receipt["independent_source_verified"])
        self.assertFalse(receipt["provisioned"])
        self.assertNotIn("net_amount",json.dumps(receipt))
        self.assertNotIn("patients",json.dumps(receipt).lower())

    def test_seed_is_deterministic_for_same_explicit_batch_id(self):
        self.assertEqual(self.seed(),self.seed())
        self.assertNotEqual(self.seed(),self.seed(batch_id="55555555-5555-4555-8555-555555555555"))

    def test_historical_seed_matches_007_catchup_windows(self):
        windows=finance.plan_history("2026-10-01","2026-11-03")
        seed=json.loads(self.seed())
        self.assertEqual(windows[0],(seed["date_from"],seed["date_to_exclusive"]))
        self.assertEqual(windows[-1][1],"2026-11-04")
        self.assertEqual(windows[1][0],"2026-10-31")

    def test_first_payment_day_must_occur_in_collected_sql_rows(self):
        p=replace(self.payment,rows=(record("2026-10-12"),))
        self.rejected("FIRST_PAYMENT_DAY_NOT_IN_QUERY",lambda:self.seed(payment=p))
        p=replace(self.payment,rows=(record(count=0,patients=0,amount="0"),))
        self.rejected("FIRST_PAYMENT_DAY_NOT_IN_QUERY",lambda:self.seed(payment=p))

    def test_changed_earliest_date_or_record_count_blocks(self):
        changed=replace(self.after,first_payment_day="2026-09-30")
        self.rejected("FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE",lambda:self.seed(after=changed))
        changed=replace(self.after,payment_records_count=501)
        self.rejected("FIRST_DAY_DRIFT_OR_CONCURRENT_CHANGE",lambda:self.seed(after=changed))

    def test_query_time_must_be_bracketed_by_both_first_date_reads(self):
        early=replace(self.payment,query_started_at="2026-11-03T07:59:59.000000Z")
        self.rejected("PREPARE_OBSERVATION_ORDER",lambda:self.seed(payment=early))
        late=replace(self.payment,observed_at="2026-11-03T08:02:01.000000Z")
        self.rejected("PREPARE_OBSERVATION_ORDER",lambda:self.seed(payment=late))

    def test_wrong_sql_hash_database_timezone_and_uuid(self):
        self.rejected("FIRST_SQL_FINGERPRINT",lambda:s.evidence_from_typed_sql_row(
            self.src,[("2026-10-01",500)],observed_at=BEFORE_TIME,query_sha256="0"*64))
        self.rejected("FIRST_SQL_PROVENANCE_MISMATCH",
                      lambda:self.seed(before=replace(self.before,sql_database="OTHER")))
        self.rejected("PILOT_DATABASE_NOT_PZ",
                      lambda:self.seed(source=replace(self.src,sql_database="OTHER")))
        self.rejected("PILOT_SOURCE_ZONE",
                      lambda:self.seed(source=replace(self.src,source_timezone="UTC")))
        self.rejected("UUID_INVALID",
                      lambda:self.seed(source=replace(self.src,organization_id="not-a-uuid")))

    def test_invalid_futures_do_not_look_like_empty_history(self):
        future=replace(self.before,first_payment_day="2026-11-04")
        self.rejected("FIRST_SQL_DATE_AFTER_OBSERVATION",lambda:self.seed(before=future))
        future=replace(self.before,observed_at="2026-12-03T10:00:00.000000Z")
        self.rejected("FIRST_SQL_FUTURE_OBSERVATION",lambda:self.seed(before=future))
        self.rejected("UTC_INVALID",lambda:self.seed(payment=replace(
            self.payment,observed_at="2026-11-03T08:01:02+00:00")))
        self.rejected("UUID_INVALID",lambda:self.seed(batch_id="not-a-batch-id"))

    def test_duplicate_or_out_of_window_source_day_stop(self):
        duplicate=replace(self.payment,rows=(record(),record()))
        self.rejected("PAYMENT_DATE_DUPLICATE_OR_OUTSIDE",lambda:self.seed(payment=duplicate))
        out=replace(self.payment,rows=(record(),record("2026-11-02")))
        self.rejected("PAYMENT_DATE_DUPLICATE_OR_OUTSIDE",lambda:self.seed(payment=out))

    def test_money_balances_and_types_do_not_allow_silent_modification(self):
        bad=dict(record());bad["positive_amount"]="150.00"
        self.rejected("PAYMENT_BALANCE",lambda:self.seed(payment=replace(self.payment,rows=(bad,))))
        bad=dict(record());bad["records_count"]=True
        self.rejected("INTEGER_INVALID",lambda:self.seed(payment=replace(self.payment,rows=(bad,))))
        bad=dict(record());bad["positive_amount"]=100.0
        self.rejected("MONEY_INVALID",lambda:self.seed(payment=replace(self.payment,rows=(bad,))))
        bad=dict(record());bad["net_amount"]="99999999999999999999999999999999999999999999"
        self.rejected("MONEY_PRECISION",lambda:self.seed(payment=replace(self.payment,rows=(bad,))))

    def test_sum_decimal_38_scale_accepts_value_larger_than_source_precision(self):
        # SQL Server SUM(decimal(6,2)) returns decimal(38,2), while the
        # packet keeps payment_precision=6 to describe the actual column.
        for total in ("1234567.89", "9" * 36 + ".99"):
            with self.subTest(total=total):
                payment=replace(self.payment,payment_precision=6,payment_scale=2,
                                rows=(record(amount=total),))
                raw=self.seed(payment=payment)
                original=audited_006a_reference.validate(
                    raw,audited_006a_reference.Identity(SRC,STREAM,"Asia/Novosibirsk"))
                self.assertEqual(original["schema"],
                                 {"payment_precision":6,"payment_scale":2})
                self.assertEqual(original["rows"][0]["net_amount"],total)
                self.assertEqual(finance._decode_packet(
                    raw,finance.Scope(ORG,SRC,STREAM,"Asia/Novosibirsk"))["rows"][0]["net_amount"],total)

    def test_sum_decimal_38_scale_rejects_real_aggregate_overflow(self):
        # 37 integer digits and scale 2 would require decimal(39,2).
        total="9" * 37 + ".00"
        payment=replace(self.payment,payment_precision=6,payment_scale=2,
                        rows=(record(amount=total),))
        self.rejected("MONEY_PRECISION",lambda:self.seed(payment=payment))

    def test_new_source_and_stream_cannot_collide(self):
        other=replace(self.src,stream_id=SRC)
        self.rejected("SOURCE_STREAM_COLLISION",lambda:self.seed(source=other))

    def test_source_has_no_network_or_disk_write_call_sites(self):
        import inspect
        source=inspect.getsource(s)
        self.assertNotIn("SqlConnection(",source)
        self.assertNotIn("requests.post(",source)
        self.assertNotIn("urllib.request",source)
        self.assertNotIn("open( filename",source)
        self.assertNotIn("write_bytes(",source)
        self.assertNotIn("INSERT INTO",source)
        self.assertNotIn("UPDATE dbo",source)


if __name__=="__main__":
    unittest.main()
