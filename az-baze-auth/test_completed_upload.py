import json
import sqlite3
import unittest
import inspect
from contextlib import ExitStack
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import Workbook
from flask import Flask, request

import completed_upload


class CompletedUploadTests(unittest.TestCase):
    def test_compare_completed(self):
        existing = {
            "2026-09-01": {"completed_hash": "same", "has_completed": True},
            "2026-09-02": {"completed_hash": "old", "has_completed": True},
            "2026-09-03": {"completed_hash": "", "has_completed": False},
        }
        prepared = {
            "days": {
                "2026-09-01": {"completed_hash": "same"},
                "2026-09-02": {"completed_hash": "new"},
                "2026-09-04": {"completed_hash": "fresh"},
            }
        }
        compared = completed_upload.compare_completed(existing, prepared)
        self.assertEqual(compared["identical"], ["2026-09-01"])
        self.assertEqual(compared["conflict"], ["2026-09-02"])
        self.assertEqual(compared["new"], ["2026-09-04"])
        self.assertEqual(compared["removed"], [])

    def test_completed_file_adds_missing_layer_over_services_only_day(self):
        existing = {
            "2026-11-30": {"completed_hash": "services-only", "has_completed": False},
            "2026-12-01": {"completed_hash": "true-original", "has_completed": True},
        }
        prepared = {"days": {
            "2026-11-30": {"completed_hash": "new-visit-source"},
            "2026-12-01": {"completed_hash": "true-original"},
        }}
        comparison = completed_upload.compare_completed(existing, prepared)
        self.assertEqual(comparison["new"], ["2026-11-30"])
        self.assertEqual(comparison["identical"], ["2026-12-01"])
        self.assertEqual(comparison["conflict"], [])
        self.assertEqual(comparison["removed"], [])

    def test_removed_completed_date_is_scoped_to_uploaded_range(self):
        existing = {
            "2026-09-01": {"completed_hash": "a", "has_completed": True},
            "2026-09-02": {"completed_hash": "b", "has_completed": True},
            "2026-09-03": {"completed_hash": "", "has_completed": False},
            "2026-09-20": {"completed_hash": "z", "has_completed": True},
        }
        prepared = {
            "days": {
                "2026-09-01": {"completed_hash": "a"},
                "2026-09-03": {"completed_hash": "c"},
            }
        }
        compared = completed_upload.compare_completed(existing, prepared)
        self.assertEqual(compared["removed"], ["2026-09-02"])
        self.assertNotIn("2026-09-20", compared["removed"])

    def test_merge_preserves_service_payload_and_rebuilds_doctor_attribution(self):
        existing = {
            "data_date": "2026-09-16",
            "items": [{
                "staff": "Чирков М. С.",
                "patient": "New A",
                "date": "2026-09-16",
                "group": "Терапия",
                "service": "Service A",
                "amount": 100,
            }],
            "retail_items": [{"service": "Retail"}],
            "lab_invoices": [["700", "2026-09-16"]],
            "doctors": {"2026-09-16": {"Первичные": {"Old Doctor": 1}}},
            "overall": {"2026-09-16": {"Первичные": 1}},
            "visits": [{"date": "2026-09-16", "patient": "Old A", "kind": "Первичные"}],
        }
        day = {
            "data_date": "2026-09-16",
            "overall": {"2026-09-16": {"Первичные": 1}},
            "visits": [{"date": "2026-09-16", "patient": "New A", "kind": "Первичные"}],
        }
        merged = completed_upload._merge_normalized(existing, day=day)
        self.assertEqual(merged["items"], existing["items"])
        self.assertEqual(merged["retail_items"], existing["retail_items"])
        self.assertEqual(merged["lab_invoices"], existing["lab_invoices"])
        self.assertEqual(
            merged["doctors"]["2026-09-16"]["Первичные"]["Чирков М. С."],
            1,
        )
        self.assertEqual(merged["overall"], day["overall"])
        self.assertEqual(merged["visits"], day["visits"])

    def test_removed_layer_preserves_service_payload(self):
        existing = {
            "data_date": "2026-09-16",
            "items": [{"service": "Service A"}],
            "retail_items": [],
            "lab_invoices": [],
            "doctors": {"2026-09-16": {"Primary": {"Doctor": 1}}},
            "overall": {"2026-09-16": {"Primary": 1}},
            "visits": [{"date": "2026-09-16", "patient": "A", "kind": "Primary"}],
        }
        merged = completed_upload._merge_normalized(existing, removed=True)
        self.assertEqual(merged["items"], existing["items"])
        self.assertEqual(merged["doctors"], {})
        self.assertEqual(merged["visits"], [])
        self.assertEqual(merged["overall"], {"2026-09-16": {}})


    def test_existing_completed_dates_reads_real_schema_column(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE daily_uploads(
                data_date TEXT PRIMARY KEY,
                completed_sha256 TEXT NOT NULL,
                normalized_json TEXT NOT NULL
            )
            """
        )
        normalized = {
            "data_date": "2026-09-16",
            "overall": {"2026-09-16": {"Первичные": 1}},
            "visits": [
                {"date": "2026-09-16", "patient": "A", "kind": "Первичные"}
            ],
        }
        conn.execute(
            "INSERT INTO daily_uploads(data_date,completed_sha256,normalized_json) VALUES(?,?,?)",
            ("2026-09-16", "stored", json.dumps(normalized, ensure_ascii=False)),
        )
        rows = completed_upload._existing_completed_dates(conn, "2026-09")
        self.assertIn("2026-09-16", rows)
        self.assertTrue(rows["2026-09-16"]["has_completed"])
        self.assertNotEqual(rows["2026-09-16"]["completed_hash"], "stored")


    def test_completed_route_allows_bounded_large_period_xlsx_without_global_relaxation(self):
        app = Flask(__name__)
        app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
        with app.test_request_context(
                "/api/uploads/completed/preview", method="POST",
                data={"completed": (BytesIO(b"X" * (3 * 1024 * 1024)), "synthetic.xlsx")},
                content_type="multipart/form-data"):
            self.assertEqual(request.max_content_length, 2 * 1024 * 1024)
            request.max_content_length = completed_upload.MAX_COMPLETED_HTTP_BYTES
            self.assertEqual(len(request.files["completed"].read()), 3 * 1024 * 1024)
        self.assertEqual(app.config["MAX_CONTENT_LENGTH"], 2 * 1024 * 1024)
        source = inspect.getsource(completed_upload.register_completed_upload)
        self.assertEqual(
            source.count("request.max_content_length = MAX_COMPLETED_HTTP_BYTES"), 2
        )

    def test_parser_accepts_real_xlsx_with_cross_month_and_cross_year_dates(self):
        # The source contains two synthetic dates with no prescribed month.
        workbook = Workbook()
        sheet = workbook.active
        for _ in range(4):
            sheet.append(["SYNTHETIC HEADER"])
        for day in ("30.11.2026", "02.12.2026", "31.12.2026", "02.01.2027"):
            sheet.append([day, "", "1 (1)"])
            sheet.append(["Первичные", "", "1 (1)"])
            sheet.append([day, "SYNTHETIC PATIENT", ""])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        prepared = completed_upload._parse(output.getvalue(), "synthetic-period.xlsx")
        self.assertEqual(prepared["months"], ["2026-11", "2026-12", "2027-01"])
        self.assertEqual(prepared["dates"],
                         ["2026-11-30", "2026-12-02", "2026-12-31", "2027-01-02"])
        self.assertEqual(sum(len(d["visits"]) for d in prepared["days"].values()), 4)
        self.assertEqual(len(prepared["source_sha256"]), 64)

    def test_existing_source_only_loads_selected_months_not_gap_months(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.execute("""CREATE TABLE daily_uploads(
            data_date TEXT PRIMARY KEY, completed_sha256 TEXT,
            normalized_json TEXT NOT NULL)""")
        for day in ("2026-01-11", "2026-02-11", "2026-06-11"):
            normalized = {"overall": {day: {"Первичные": 2}}, "visits": []}
            conn.execute("INSERT INTO daily_uploads VALUES(?,?,?)",
                         (day, "synthetic", json.dumps(normalized, ensure_ascii=False)))
        # Gaps between observed months are not evidence of deletion.
        existing = completed_upload._existing_completed_dates(
            conn, ("2026-01", "2026-06"))
        self.assertEqual(sorted(existing), ["2026-01-11", "2026-06-11"])
        prepared = {"days": {
            "2026-01-11": {"completed_hash": existing["2026-01-11"]["completed_hash"]},
            "2026-06-11": {"completed_hash": existing["2026-06-11"]["completed_hash"]},
        }}
        comparison = completed_upload.compare_completed(existing, prepared)
        self.assertEqual(comparison["removed"], [])
        self.assertEqual(comparison["identical"], ["2026-01-11", "2026-06-11"])
        # Legacy single-month API stays valid.
        self.assertEqual(list(completed_upload._existing_completed_dates(
            conn, "2026-02")), ["2026-02-11"])

    def _probe_multimonth_commit(self, fail_second_month):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.executescript("""
          CREATE TABLE report_data(
            date TEXT PRIMARY KEY, payload TEXT NOT NULL,
            updated_by INTEGER, updated_at TEXT);
          CREATE TABLE source_writes(day TEXT PRIMARY KEY);
        """)
        conn.commit()
        dates = ["2026-11-30", "2026-12-02"]
        prepared = {
            "filename": "synthetic.xlsx", "sheet": "SYNTHETIC",
            "months": ["2026-11", "2026-12"], "dates": dates,
            "days": {day: {"data_date": day, "overall": {day: {"Первичные": 1}},
                           "visits": [], "completed_hash": "synthetic"} for day in dates},
        }
        comparison = {"new": dates, "identical": [], "conflict": [], "removed": []}
        def add_day(connection, source, day, actor, now):
            connection.execute("INSERT INTO source_writes(day) VALUES(?)", (day,))
        def rebuild(month, source):
            if fail_second_month and month == "2026-12":
                raise RuntimeError("synthetic second-month failure")
            day = {"2026-11": dates[0], "2026-12": dates[1]}[month]
            return {day: {"date": day, "primary": 1}}
        with ExitStack() as stack:
            stack.enter_context(patch.object(completed_upload, "g",
                                             SimpleNamespace(user={"id": 7})))
            stack.enter_context(patch.object(completed_upload, "user_permissions",
                                             return_value={"upload_completed"}))
            stack.enter_context(patch.object(completed_upload, "_file_from_request",
                                             return_value=("synthetic.xlsx", b"raw")))
            stack.enter_context(patch.object(completed_upload, "_parse",
                                             return_value=prepared))
            stack.enter_context(patch.object(completed_upload, "db", return_value=conn))
            stack.enter_context(patch.object(completed_upload.cash_payments,
                                             "init_schema", return_value=None))
            stack.enter_context(patch.object(completed_upload.upload_reconcile,
                                             "init_schema", return_value=None))
            stack.enter_context(patch.object(completed_upload, "_comparison",
                                             return_value=comparison))
            record = stack.enter_context(patch.object(
                completed_upload.mis_source_archive, "record", return_value=None))
            stack.enter_context(patch.object(completed_upload,
                                             "_insert_or_update_day", side_effect=add_day))
            rebuild_mock = stack.enter_context(patch.object(
                completed_upload.core, "_rebuild_management", side_effect=rebuild))
            overlay = stack.enter_context(patch.object(
                completed_upload.cash_payments, "overlay_record_map"))
            stored = stack.enter_context(patch.object(
                completed_upload.cash_payments, "overlay_stored_month"))
            audit_mock = stack.enter_context(patch.object(completed_upload, "audit"))
            stack.enter_context(patch.object(completed_upload, "iso_now",
                                             return_value="2026-12-02T09:00:00Z"))
            if fail_second_month:
                with self.assertRaisesRegex(RuntimeError, "second-month failure"):
                    completed_upload._commit()
            else:
                result = completed_upload._commit()
                self.assertEqual(result["status"], "imported")
                self.assertEqual([x.args[0] for x in rebuild_mock.call_args_list],
                                 ["2026-11", "2026-12"])
                self.assertEqual([x.args[1] for x in overlay.call_args_list],
                                 ["2026-11", "2026-12"])
                self.assertEqual([x.args[1] for x in stored.call_args_list],
                                 ["2026-11", "2026-12"])
                self.assertEqual(record.call_count, 1)
                self.assertIn("range=2026-11-30..2026-12-02",
                              audit_mock.call_args.kwargs["details"])
        self.assertEqual(conn.in_transaction, False)
        return (conn.execute("SELECT day FROM source_writes ORDER BY day").fetchall(),
                conn.execute("SELECT date FROM report_data ORDER BY date").fetchall())

    def test_two_month_commit_rebuilds_each_touched_month_atomically(self):
        writes, reports = self._probe_multimonth_commit(False)
        self.assertEqual([r[0] for r in writes], ["2026-11-30", "2026-12-02"])
        self.assertEqual([r[0] for r in reports], ["2026-11-30", "2026-12-02"])

    def test_second_month_failure_rolls_back_first_month_business_writes(self):
        writes, reports = self._probe_multimonth_commit(True)
        self.assertEqual(writes, [])
        self.assertEqual(reports, [])



if __name__ == "__main__":
    unittest.main()
