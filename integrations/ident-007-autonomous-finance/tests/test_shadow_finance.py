"""Synthetic-only tests for IDENT-007 shadow read model. No real IDENT or AZ BAZE."""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shadow_finance as f

ORG = "11111111-1111-4111-8111-111111111111"
SRC = "22222222-2222-4222-8222-222222222222"
STREAM = "33333333-3333-4333-8333-333333333333"
OTHER = "44444444-4444-4444-8444-444444444444"
ZONE = "Asia/Novosibirsk"


class TestShadow(unittest.TestCase):
    def setUp(self):
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        self.tmp = tempfile.TemporaryDirectory(prefix="ident-007-source-only-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.state = self.root / "private-state"
        self.state.mkdir(mode=0o700)
        self.db = self.state / "ident-shadow.sqlite3"
        self.scope = f.Scope(ORG, SRC, STREAM, ZONE)
        self.initialize()

    def initialize(self):
        with sqlite3.connect(self.db) as c:
            c.execute(f"PRAGMA application_id={f.APP_ID}")
            c.execute(f"PRAGMA user_version={f.STORE_VERSION}")
            c.executescript("""CREATE TABLE source_identity(
                singleton INTEGER PRIMARY KEY,organization_id TEXT,
                source_id TEXT,stream_id TEXT,source_timezone TEXT);
                CREATE TABLE batches(
                sequence INTEGER PRIMARY KEY,batch_id TEXT,payload_sha256 TEXT,payload BLOB,
                date_from TEXT,date_to_exclusive TEXT,observed_at TEXT,accepted_at TEXT,
                payment_precision INTEGER,payment_scale INTEGER);
                CREATE TABLE daily(
                date TEXT PRIMARY KEY,sequence INTEGER,records_count INTEGER,
                paying_patients INTEGER,positive_amount TEXT,negative_amount TEXT,net_amount TEXT);""")
            c.execute("INSERT INTO source_identity VALUES(1,?,?,?,?)", (ORG, SRC, STREAM, ZONE))
            first = date(2026, 10, 1)
            terminal = date(2026, 11, 3)
            for seq, lo, hi in (
                (1, first, date(2026, 10, 31)),
                (2, date(2026, 10, 30), terminal),
            ):
                rows = []
                d = lo
                while d < hi:
                    rows.append({
                        "date": d.isoformat(), "records_count": 2, "paying_patients": 1,
                        "positive_amount": "1.25", "negative_amount": "-0.25",
                        "net_amount": "1.00"
                    })
                    d += timedelta(days=1)
                p = json.dumps({
                    "contract_version": 1, "dataset": f.DATASET,
                    "scope": "whole_source_database",
                    "source_id": SRC, "stream_id": STREAM,
                    "batch_id": f"{seq:08d}-1111-4111-8111-111111111111",
                    "sequence": seq, "source_timezone": ZONE,
                    "date_from": lo.isoformat(), "date_to_exclusive": hi.isoformat(),
                    "query_started_at": "2026-11-03T10:00:00.000000Z",
                    "observed_at": "2026-11-03T10:01:00.000000Z",
                    "coverage": "full_query_window_as_observed",
                    "query_sha256": f.QUERY_SHA256,
                    "schema": {"payment_precision": 18, "payment_scale": 2},
                    "rows": rows,
                }, separators=(",", ":")).encode()
                c.execute("INSERT INTO batches VALUES(?,?,?,?,?,?,?,?,?,?)", (
                    seq, f"{seq:08d}-1111-4111-8111-111111111111", sha256(p).hexdigest(),
                    p, lo.isoformat(), hi.isoformat(),
                    "2026-11-03T10:00:00.000000Z", "2026-11-03T10:01:00.000000Z",
                    18, 2
                ))
                d = lo
                while d < hi:
                    c.execute("""INSERT INTO daily VALUES(?,?,?,?,?,?,?)
                        ON CONFLICT(date) DO UPDATE SET
                        sequence=excluded.sequence,records_count=excluded.records_count,
                        paying_patients=excluded.paying_patients,positive_amount=excluded.positive_amount,
                        negative_amount=excluded.negative_amount,net_amount=excluded.net_amount""",
                        (d.isoformat(),seq,2,1,"1.25","-0.25","1.00"))
                    d += timedelta(days=1)
        self.db.chmod(0o600)

    def report(self, start="2026-10-01", end="2026-11-03", **kwargs):
        return f.read_period(self.db,self.scope,start,end,**kwargs)

    def reject(self, code, call):
        with self.assertRaisesRegex(f.Stop, "^" + code + "$"):
            call()

    def test_exact_period_and_semantics(self):
        before = sha256(self.db.read_bytes()).hexdigest()
        r = self.report(source_earliest_payment_day="2026-10-01")
        self.assertEqual(r["net_amount"], "33.00")
        self.assertEqual(r["positive_amount"], "41.25")
        self.assertEqual(r["negative_amount"], "-8.25")
        self.assertEqual(r["payment_records_count"], 66)
        self.assertEqual(r["batch_count"], 2)
        self.assertEqual(r["source_first_day"], "2026-10-01")
        self.assertEqual(r["source_covered_to_exclusive"], "2026-11-03")
        self.assertTrue(r["earliest_source_day_matches_supplied_anchor"])
        self.assertEqual(r["mode"], "shadow_only")
        self.assertEqual(r["independent_source_reconciliation"], "not_performed")
        self.assertNotIn("unique_patients",r)
        self.assertNotIn("cash_total",r)
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(), before)

    def test_subset_and_all_history_absence_flag(self):
        subset = self.report("2026-10-31","2026-11-02")
        self.assertEqual(subset["net_amount"], "2.00")
        self.assertFalse(subset["earliest_source_day_matches_supplied_anchor"])
        self.assertEqual(subset["coverage"], "complete_for_requested_period_in_shadow")

    def test_independent_reconciliation_never_edits(self):
        before = sha256(self.db.read_bytes()).hexdigest()
        r = self.report()
        self.assertEqual(f.reconcile(r,"33",expected_records=66)["result"], "MATCH")
        self.assertEqual(f.reconcile(r,"32.99",expected_records=66)["result"], "MISMATCH")
        self.assertEqual(f.reconcile(r,"33.00",expected_records=65)["result"], "MISMATCH")
        self.assertEqual(f.reconcile(r,"33.00")["records_match"], "not_compared")
        self.reject("MONEY_FORMAT",lambda:f.reconcile(r,"33.00 RUB"))
        self.reject("EXPECTED_COUNT_INVALID",lambda:f.reconcile(r,"33.00",expected_records=True))
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(), before)

    def test_period_outside_retention_fails_no_zero(self):
        for start,end in (
            ("2026-09-30","2026-11-03"),("2026-10-01","2026-11-04"),
            ("2026-11-03","2026-11-04"),("2026-11-04","2026-11-03"),
        ):
            self.reject("PERIOD_NOT_COVERED" if start<end else "INVALID_PERIOD",
                        lambda a=start,b=end:self.report(a,b))

    def test_earliest_source_date_is_not_guessed(self):
        self.reject("EARLIEST_SOURCE_DATE_MISMATCH",
                    lambda:self.report(source_earliest_payment_day="2026-09-15"))

    def test_foreign_organization_and_stream_never_read(self):
        for scope in (f.Scope(OTHER,SRC,STREAM,ZONE),f.Scope(ORG,OTHER,STREAM,ZONE),
                      f.Scope(ORG,SRC,OTHER,ZONE),f.Scope(ORG,SRC,STREAM,"UTC")):
            self.reject("SOURCE_SCOPE_MISMATCH",
                        lambda selected=scope:f.read_period(self.db,selected,"2026-10-01","2026-10-02"))

    def test_missing_day_returns_gap_not_zero(self):
        with sqlite3.connect(self.db) as c:
            c.execute("DELETE FROM daily WHERE date='2026-10-10'")
        self.reject("HISTORY_HAS_GAPS",self.report)

    def test_tampered_money_and_count_rejected(self):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily SET net_amount='9.00' WHERE date='2026-10-10'")
        self.reject("INVALID_DAILY_MONEY",self.report)
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily SET net_amount='1.00',paying_patients=3 WHERE date='2026-10-10'")
        self.reject("INVALID_PAYMENT_COUNTS",self.report)

    def test_wrong_store_and_invalid_permissions(self):
        with sqlite3.connect(self.db) as c:
            c.execute("PRAGMA application_id=0")
        self.reject("NOT_IDENT006A_SHADOW_STORE",self.report)
        with sqlite3.connect(self.db) as c:
            c.execute(f"PRAGMA application_id={f.APP_ID}")
        self.db.chmod(0o644)
        self.reject("SHADOW_FILE_UNSAFE",self.report)
        self.db.chmod(0o600)
        self.state.chmod(0o755)
        self.reject("SHADOW_DIRECTORY_UNSAFE",self.report)

    def test_symlink_and_sidecar_rejected_without_write(self):
        alias = self.state / "ident-shadow-alias.sqlite3"
        alias.symlink_to(self.db)
        self.reject("SHADOW_PATH_INVALID",
                    lambda:f.read_period(alias,self.scope,"2026-10-01","2026-10-02"))
        wal = Path(str(self.db) + "-wal")
        wal.write_text("foreign",encoding="utf-8")
        before = wal.read_bytes()
        self.reject("SHADOW_SIDECAR_UNEXPECTED",self.report)
        self.assertEqual(wal.read_bytes(),before)

    def test_seed_and_sequence_forgery_stop(self):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE batches SET payload_sha256=? WHERE sequence=1", ("0"*64,))
        self.reject("SEED_TAMPERED",self.report)
        with sqlite3.connect(self.db) as c:
            p = c.execute("SELECT payload FROM batches WHERE sequence=1").fetchone()[0]
            c.execute("UPDATE batches SET payload_sha256=? WHERE sequence=1", (sha256(p).hexdigest(),))
            c.execute("UPDATE batches SET sequence=3 WHERE sequence=2")
        self.reject("BATCH_SEQUENCE_INCOMPLETE",self.report)

    def test_corrupted_second_packet_rejected_even_for_first_day_query(self):
        before = sha256(self.db.read_bytes()).hexdigest()
        with sqlite3.connect(self.db) as c:
            p = c.execute("SELECT payload FROM batches WHERE sequence=2").fetchone()[0]
            c.execute("UPDATE batches SET payload=? WHERE sequence=2", (p + b" ",))
        changed = sha256(self.db.read_bytes()).hexdigest()
        self.assertNotEqual(before, changed)
        self.reject("PACKET_HASH_MISMATCH",
                    lambda:self.report("2026-10-01", "2026-10-02"))
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(),changed)

    def test_balanced_daily_money_tamper_detected_against_packet(self):
        with sqlite3.connect(self.db) as c:
            c.execute("""UPDATE daily
                SET positive_amount='2.25',negative_amount='-0.25',net_amount='2.00'
                WHERE date='2026-10-10'""")
        before = sha256(self.db.read_bytes()).hexdigest()
        self.reject("DAILY_PROJECTION_MISMATCH",
                    lambda:self.report("2026-10-10", "2026-10-11"))
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(),before)

    def test_projection_sequence_tamper_detected_even_if_sums_unchanged(self):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE daily SET sequence=1 WHERE date='2026-10-31'")
        before = sha256(self.db.read_bytes()).hexdigest()
        self.reject("DAILY_PROJECTION_MISMATCH",self.report)
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(),before)

    def test_valid_but_changed_second_packet_and_updated_digest_rejected(self):
        with sqlite3.connect(self.db) as c:
            raw = c.execute("SELECT payload FROM batches WHERE sequence=2").fetchone()[0]
            packet = json.loads(raw)
            row = packet["rows"][0]
            row["positive_amount"], row["negative_amount"], row["net_amount"] = (
                "2.25", "-0.25", "2.00"
            )
            changed = json.dumps(packet,separators=(",",":")).encode()
            c.execute("UPDATE batches SET payload=?,payload_sha256=? WHERE sequence=2",
                      (changed,sha256(changed).hexdigest()))
        before = sha256(self.db.read_bytes()).hexdigest()
        self.reject("DAILY_PROJECTION_MISMATCH",
                    lambda:self.report("2026-10-01","2026-10-02"))
        self.assertEqual(sha256(self.db.read_bytes()).hexdigest(),before)

    def test_second_packet_metadata_mismatch_stops(self):
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE batches SET date_from='2026-10-29' WHERE sequence=2")
        self.reject("PACKET_METADATA_MISMATCH",self.report)

    def test_duplicate_json_keys_in_second_packet_fail_even_if_hash_updated(self):
        with sqlite3.connect(self.db) as c:
            raw = c.execute("SELECT payload FROM batches WHERE sequence=2").fetchone()[0]
            changed = b'{"sequence":2,' + raw[1:]
            c.execute("UPDATE batches SET payload=?,payload_sha256=? WHERE sequence=2",
                      (changed,sha256(changed).hexdigest()))
        self.reject("PACKET_DUPLICATE_KEY",self.report)

    def test_wrong_batch_payload_sequence_rejected_even_if_digest_recomputed(self):
        with sqlite3.connect(self.db) as c:
            raw = c.execute("SELECT payload FROM batches WHERE sequence=2").fetchone()[0]
            packet = json.loads(raw)
            packet["sequence"] = 3
            changed = json.dumps(packet,separators=(",",":")).encode()
            c.execute("UPDATE batches SET payload=?,payload_sha256=? WHERE sequence=2",
                      (changed,sha256(changed).hexdigest()))
        self.reject("PACKET_METADATA_MISMATCH",self.report)

    def test_history_planner_no_gaps_or_infinite_loop(self):
        windows = f.plan_history("2024-02-29","2026-11-03")
        self.assertTrue(len(windows) > 25)
        self.assertEqual(windows[0][0],"2024-02-29")
        self.assertEqual(windows[-1][1],"2026-11-04")
        self.assertEqual((date.fromisoformat(windows[0][1])-
                         date.fromisoformat(windows[0][0])).days,31)
        covered = windows[0][1]
        for lo,hi in windows[1:]:
            self.assertEqual(date.fromisoformat(lo)+timedelta(days=1),
                             date.fromisoformat(covered))
            self.assertLessEqual((date.fromisoformat(hi)-date.fromisoformat(lo)).days,31)
            self.assertGreater(date.fromisoformat(hi),date.fromisoformat(covered))
            covered=hi
        self.assertEqual(f.plan_history("2026-11-03","2026-11-03"),
                         (("2026-11-03","2026-11-04"),))
        self.reject("FUTURE_HISTORY_ANCHOR",
                    lambda:f.plan_history("2026-12-01","2026-11-03"))

    def test_no_exec_sql_or_network_on_import(self):
        import inspect
        source = inspect.getsource(f)
        self.assertNotIn("SqlConnection", source)
        self.assertNotIn("httpx", source)
        self.assertNotIn("requests.", source)
        self.assertNotIn("CREATE TABLE", source)
        self.assertNotIn("INSERT INTO", source)
        self.assertNotIn("UPDATE daily", source)


if __name__ == "__main__":
    unittest.main()
