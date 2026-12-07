"""Cash-dated paid-patient timeline regressions; synthetic identities only."""
import json
import unittest
from unittest.mock import patch

import cash_payments
import report_storage
from test_paid_history_reporting import HistoricalPaidReportingTests


class CashPaidTimelineTests(unittest.TestCase):
    def setUp(self):
        self.f = HistoricalPaidReportingTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        cash_payments.init_schema(self.f.conn)

    def _payload(self, tokens_by_direction, start="2026-01-01", end="2026-01-31"):
        payload = cash_payments._blank_day()
        all_tokens = set()
        direct = {"dent": set(), "structure": set(), "lab": set(), "unallocated": set()}
        for direction, tokens in tokens_by_direction.items():
            direct[direction].update(tokens)
            all_tokens.update(tokens)
        payload["cashTotal"] = 100.0
        payload["cashUnallocated"] = 100.0
        payload["payerEvidenceComplete"] = True
        payload["payerEvidenceCoverageFrom"] = start
        payload["payerEvidenceCoverageTo"] = end
        payload["payerTokens"] = all_tokens
        payload["payerDirectionTokens"] = direct
        return cash_payments._round_payload(payload)

    def _put(self, day, payload):
        self.f.conn.execute(
            """INSERT INTO cash_receipts_daily(
               data_date,payload_json,source_filename,source_sha256,imported_by,imported_at
               ) VALUES(?,?,?,?,?,?)""",
            (day, json.dumps(payload, ensure_ascii=False), "year.xlsx", "sha", 1, "now"),
        )
        self.f.conn.commit()

    def test_automatic_exact_period_uses_existing_report_fields_without_xlsx(self):
        day="2026-12-06"
        original=self.f.add_record(day)
        a,b="p-"+"a"*64,"p-"+"b"*64
        sources=[{"from":"2026-12-01","to":day,
                  "payload":{"paid_patient_evidence_complete":True,
                             "paid_patients":{"Dent A.":[a],"Clinic B.":[a,b]}}},
                 {"from":"2026-12-01","to":"2026-12-07",
                  "payload":{"paid_patient_evidence_complete":True,
                             "paid_patients":{"Dent A.":[a],"Clinic B.":[a,b]}}}]
        def projection(conn, doctors, lab, mappings, ignored, records=None, paid_periods=None):
            paid_periods.extend(sources)
            return doctors,lab,{"paid_patient_inputs":{"state":"inputs_connected",
                "membership":"unavailable","reason":"PAID_PATIENT_PROVIDER_SUMMARY_UNAVAILABLE"}}
        before="\n".join(self.f.conn.iterdump())
        self.f.conn.execute("PRAGMA query_only=ON")
        with patch.object(report_storage.ident_az_reports,"project",side_effect=projection):
            response=self.f.client().get("/api/reports/data")
        self.assertEqual(response.status_code,200)
        body=response.get_json()
        self.assertEqual(body["paidPatientsByDate"][day]["medicine"],2)
        self.assertEqual(body["paidPatientsByDate"][day]["dent"],1)
        self.assertEqual(body["paidPatientsByDate"][day]["structure"],2)
        self.assertEqual(body["paidPatientsByDate"][day]["dentists"],{"Dent Doctor":1})
        self.assertNotIn("2026-12-05",body["paidPatientsByDate"])
        self.assertIn("2026-12-07",body["paidPatientsByDate"])
        self.assertNotIn("2026-12-07",body["data"])
        self.assertEqual(body["paidPatientsMonthly"]["2026-12"]["asOf"],"2026-12-07")
        self.assertEqual(body["data"][day]["paidPatients"],2)
        for key,value in original.items():
            self.assertEqual(body["data"][day][key],value)
        self.assertNotIn(a,json.dumps(body))
        self.assertNotIn(b,json.dumps(body))
        self.assertEqual(before,"\n".join(self.f.conn.iterdump()))

    def test_arbitrary_days_come_from_cash_dates_after_month_end_reconciliation(self):
        shared, other = self.f.store("2026-01-05", "2026-01-31", confirmed=True)
        self._put("2026-01-05", self._payload({"dent": {shared}}))
        self._put("2026-01-10", self._payload({"structure": {shared}}))
        self._put("2026-01-15", self._payload({"structure": {other}}))

        intervals = report_storage._paid_patient_intervals(self.f.conn)
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)

        self.assertEqual(rows["2026-01-09"]["medicine"], 1)
        self.assertEqual(rows["2026-01-09"]["dent"], 1)
        self.assertEqual(rows["2026-01-09"]["structure"], 0)
        self.assertEqual(rows["2026-01-15"]["medicine"], 2)
        self.assertEqual(rows["2026-01-15"]["dent"], 1)
        self.assertEqual(rows["2026-01-15"]["structure"], 2)
        self.assertEqual(rows["2026-01-17"]["medicine"], 2)
        self.assertEqual(rows["2026-01-31"]["medicine"], 2)

    def test_unallocated_receipt_is_resolved_only_for_single_medical_direction(self):
        shared, other = self.f.store("2026-01-05", "2026-01-31", confirmed=True)
        self._put("2026-01-05", self._payload({"dent": {shared}}))
        self._put("2026-01-10", self._payload({"structure": {shared}}))
        self._put("2026-01-15", self._payload({"unallocated": {other}}))

        rows = report_storage._management_paid_patients_by_date(
            self.f.conn, report_storage._paid_patient_intervals(self.f.conn)
        )
        self.assertEqual(rows["2026-01-15"]["structure"], 2)

    def test_unallocated_cash_uses_confirmed_mis_direction_membership(self):
        shared, other = self.f.store("2026-01-05", "2026-01-31", confirmed=True)
        self._put("2026-01-05", self._payload({"unallocated": {shared}}))
        self._put("2026-01-15", self._payload({"structure": {other}}))

        rows = report_storage._management_paid_patients_by_date(
            self.f.conn, report_storage._paid_patient_intervals(self.f.conn)
        )
        self.assertEqual(rows["2026-01-05"]["medicine"], 1)
        self.assertEqual(rows["2026-01-05"]["dent"], 1)
        self.assertEqual(rows["2026-01-05"]["structure"], 1)
        self.assertEqual(rows["2026-01-15"]["medicine"], 2)
        self.assertEqual(rows["2026-01-15"]["structure"], 2)

    def test_positive_cash_day_without_patient_evidence_blocks_daily_timeline(self):
        shared, other = self.f.store("2026-01-05", "2026-01-31", confirmed=True)
        self._put("2026-01-05", self._payload({"dent": {shared}}))
        bad = self._payload({"structure": {shared, other}})
        bad["payerEvidenceComplete"] = False
        self._put("2026-01-15", bad)

        rows = report_storage._management_paid_patients_by_date(
            self.f.conn, report_storage._paid_patient_intervals(self.f.conn)
        )
        self.assertNotIn("2026-01-15", rows)

    def test_api_populates_arbitrary_saved_date_without_exposing_tokens(self):
        shared, other = self.f.store("2026-01-05", "2026-01-31", confirmed=True)
        self._put("2026-01-05", self._payload({"dent": {shared}}))
        self._put("2026-01-10", self._payload({"structure": {shared}}))
        self._put("2026-01-15", self._payload({"structure": {other}}))
        self.f.add_record("2026-01-15")

        response = self.f.client().get("/api/reports/data")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        row = payload["data"]["2026-01-15"]
        self.assertEqual(row["paidPatients"], 2)
        self.assertEqual(row["paidDentPatients"], 1)
        self.assertEqual(row["paidClinicPatients"], 2)
        raw = response.get_data(as_text=True)
        self.assertNotIn(shared, raw)
        self.assertNotIn(other, raw)


    def _interval(self, dent, structure, visit_dent=None, visit_structure=None):
        return [{
            "from": "2026-01-01",
            "to": "2026-01-31",
            "sets": {
                "medicine": set(dent) | set(structure),
                "dent": set(dent),
                "structure": set(structure),
                "lab": set(),
                "dentists": {"Dent Doctor": set(dent)},
                "clinicDocs": {"Clinic Doctor": set(structure)},
            },
            "visitDates": {
                "dent": {k: set(v) for k, v in (visit_dent or {}).items()},
                "structure": {k: set(v) for k, v in (visit_structure or {}).items()},
            },
        }]

    def test_prepayment_before_service_is_not_counted_before_service_day(self):
        token = "token-dent"
        intervals = self._interval(
            {token}, set(), visit_dent={token: {"2026-01-10"}}
        )
        self._put("2026-01-05", self._payload({"dent": {token}}))
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual(rows["2026-01-09"]["medicine"], 0)
        self.assertEqual(rows["2026-01-10"]["medicine"], 1)
        self.assertEqual(rows["2026-01-10"]["dent"], 1)

    def test_payment_after_service_is_not_counted_before_payment_day(self):
        token = "token-dent"
        intervals = self._interval(
            {token}, set(), visit_dent={token: {"2026-01-05"}}
        )
        self._put("2026-01-12", self._payload({"dent": {token}}))
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual(rows["2026-01-11"]["medicine"], 0)
        self.assertEqual(rows["2026-01-12"]["medicine"], 1)

    def test_mis_payer_without_current_month_cash_uses_linked_service_day(self):
        dent = "token-dent"
        structure = "token-structure"
        intervals = self._interval(
            {dent}, {structure},
            visit_dent={dent: {"2026-01-10"}},
            visit_structure={structure: {"2026-01-15"}},
        )
        # One complete YTD evidence row is enough to prove coverage; the
        # structure patient intentionally has no current-month cash movement.
        self._put("2026-01-05", self._payload({"dent": {dent}}))
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual(rows["2026-01-14"]["medicine"], 1)
        self.assertEqual(rows["2026-01-15"]["medicine"], 2)
        self.assertEqual(rows["2026-01-15"]["structure"], 1)

    def test_unresolved_mis_payer_no_longer_blanks_whole_month(self):
        known = "known"
        unresolved = "unresolved"
        intervals = self._interval({known}, {unresolved})
        self._put("2026-01-05", self._payload({"dent": {known}}))
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual(rows["2026-01-15"]["medicine"], 1)
        self.assertEqual(rows["2026-01-15"]["dent"], 1)
        self.assertEqual(rows["2026-01-15"]["structure"], 0)
        self.assertEqual(rows["2026-01-30"]["medicine"], 1)
        self.assertEqual(rows["2026-01-31"]["medicine"], 2)
        self.assertEqual(rows["2026-01-31"]["structure"], 1)


    def test_multiple_unresolved_tokens_are_delayed_only_to_confirmed_endpoint(self):
        dent_known = "dent-known"
        dent_unresolved = "dent-unresolved"
        structure_known = "structure-known"
        structure_unresolved = "structure-unresolved"
        intervals = self._interval(
            {dent_known, dent_unresolved},
            {structure_known, structure_unresolved},
        )
        self._put("2026-01-05", self._payload({"dent": {dent_known}}))
        self._put("2026-01-10", self._payload({"structure": {structure_known}}))

        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual(rows["2026-01-15"]["medicine"], 2)
        self.assertEqual(rows["2026-01-15"]["dent"], 1)
        self.assertEqual(rows["2026-01-15"]["structure"], 1)
        self.assertEqual(rows["2026-01-31"]["medicine"], 4)
        self.assertEqual(rows["2026-01-31"]["dent"], 2)
        self.assertEqual(rows["2026-01-31"]["structure"], 2)


    def test_fragmented_november_coverage_fills_only_missing_dates(self):
        shared, other = self.f.store("2026-11-01", "2026-11-11")
        self.f.store("2026-11-12", "2026-11-30")
        self.f.store("2026-12-01", "2026-12-03")
        self._put("2026-12-01", self._payload({"dent": {shared}},
                                             "2026-12-01", "2026-12-03"))
        intervals = report_storage._paid_patient_intervals(self.f.conn)
        old = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertNotIn("2026-11-03", old)
        # Multiple saved imports, including overlapping declared dates, form
        # one continuous calendar range. A shared patient counts once overall.
        self._put("2026-11-01", self._payload({"dent": {shared}}, "2026-11-01", "2026-11-11"))
        self._put("2026-11-02", self._payload({"structure": {shared}}, "2026-11-01", "2026-11-11"))
        self._put("2026-11-03", self._payload({"structure": {other}}, "2026-11-01", "2026-11-11"))
        self._put("2026-11-12", self._payload({"dent": {shared}}, "2026-11-12", "2026-11-15"))
        self._put("2026-11-15", self._payload({"structure": {other}}, "2026-11-14", "2026-11-30"))
        original = self.f.add_record("2026-11-03")
        self.f.add_record("2026-11-30")
        before = "\n".join(self.f.conn.iterdump())
        self.f.conn.execute("PRAGMA query_only=ON")
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertEqual((rows["2026-11-03"]["medicine"], rows["2026-11-03"]["dent"],
                          rows["2026-11-03"]["structure"]), (2, 1, 2))
        for day, value in old.items():
            self.assertEqual(rows[day], value, day)
        self.assertNotIn("2026-12-04", rows)
        response = self.f.client().get("/api/reports/data")
        self.assertEqual(response.status_code, 200)
        row = response.get_json()["data"]["2026-11-03"]
        self.assertEqual((row["paidPatients"], row["paidDentPatients"], row["paidClinicPatients"]), (2, 1, 2))
        for key, value in original.items():
            self.assertEqual(row[key], value, key)
        self.assertNotIn(shared, response.get_data(as_text=True))
        self.assertNotIn(other, response.get_data(as_text=True))
        self.assertEqual(before, "\n".join(self.f.conn.iterdump()))

    def test_fragmented_coverage_rejects_calendar_gap(self):
        token = "test-dent"
        intervals = self._interval({token}, set())
        self._put("2026-01-03", self._payload({"dent": {token}}, "2026-01-01", "2026-01-11"))
        self._put("2026-01-13", self._payload({"dent": {token}}, "2026-01-13", "2026-01-31"))
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertNotIn("2026-01-03", rows)
        self.assertEqual(rows["2026-01-31"]["medicine"], 1)

    def test_fragmented_coverage_rejects_incomplete_positive_day(self):
        token = "test-dent"
        intervals = self._interval({token}, set())
        self._put("2026-01-03", self._payload({"dent": {token}}, "2026-01-01", "2026-01-11"))
        self._put("2026-01-12", self._payload({"dent": {token}}, "2026-01-12", "2026-01-31"))
        bad = self._payload({"dent": {token}}, "2026-01-12", "2026-01-31")
        bad["payerEvidenceComplete"] = False
        self._put("2026-01-15", bad)
        rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
        self.assertNotIn("2026-01-03", rows)
        self.assertEqual(rows["2026-01-31"]["medicine"], 1)

    def test_fragmented_coverage_rejects_invalid_or_foreign_observation_bounds(self):
        token = "test-dent"
        intervals = self._interval({token}, set())
        self._put("2026-01-03", self._payload({"dent": {token}}, "2026-01-01", "2026-01-11"))
        for start, end in (("2026-01-12", "2026-01-32"), ("2026-01-15", "2026-01-31"),
                           ("2026-01-20", "2026-01-12")):
            with self.subTest(start=start, end=end):
                self.f.conn.execute("DELETE FROM cash_receipts_daily WHERE data_date='2026-01-12'")
                self._put("2026-01-12", self._payload({"dent": {token}}, start, end))
                rows = report_storage._management_paid_patients_by_date(self.f.conn, intervals)
                self.assertNotIn("2026-01-03", rows)
                self.assertEqual(rows["2026-01-31"]["medicine"], 1)


    def test_later_incomplete_window_does_not_erase_proven_historical_prefix(self):
        for month in ("2026-01", "2026-02", "2026-03", "2026-12"):
            with self.subTest(month=month):
                start, early, later = month+"-01", month+"-06", month+"-10"
                shared, other = self.f.store(start, early)
                self._put(month+"-02", self._payload({"dent": {shared}}, start, early))
                self._put(month+"-03", self._payload({"structure": {shared, other}}, start, early))
                record = self.f.add_record(month+"-04")
                before = report_storage._management_paid_patients_by_date(self.f.conn)
                self.assertEqual((before[month+"-04"]["medicine"], before[month+"-04"]["dent"],
                                  before[month+"-04"]["structure"]), (2,1,2))
                self.f.store(start, later)
                bad = self._payload({"structure": {other}}, month+"-07", later)
                bad["payerEvidenceComplete"] = False
                self._put(month+"-08", bad)
                rows = report_storage._management_paid_patients_by_date(self.f.conn)
                self.assertEqual(rows[month+"-04"], before[month+"-04"])
                self.assertNotIn(month+"-07", rows)
                self.assertNotIn(month+"-08", rows)
                self.assertEqual(rows[later]["medicine"], 2)
                response = self.f.client().get("/api/reports/data")
                self.assertEqual(response.status_code, 200)
                row = response.get_json()["data"][month+"-04"]
                self.assertEqual((row["paidPatients"], row["paidDentPatients"], row["paidClinicPatients"]), (2,1,2))
                for key, value in record.items():
                    self.assertEqual(row[key], value)
                self.assertNotIn(shared, response.get_data(as_text=True))
                self.assertNotIn(other, response.get_data(as_text=True))

    def test_latest_valid_timeline_still_wins_over_earlier_endpoint(self):
        shared, other = self.f.store("2026-12-01", "2026-12-06")
        self._put("2026-12-02", self._payload({"dent": {shared}}, "2026-12-01", "2026-12-06"))
        self._put("2026-12-03", self._payload({"structure": {shared, other}}, "2026-12-01", "2026-12-06"))
        self.f.store("2026-12-01", "2026-12-10")
        self._put("2026-12-07", self._payload({"dent": {shared}}, "2026-12-07", "2026-12-10"))
        rows = report_storage._management_paid_patients_by_date(self.f.conn)
        self.assertEqual((rows["2026-12-09"]["medicine"], rows["2026-12-09"]["dent"],
                          rows["2026-12-09"]["structure"]), (2,1,2))
        self.assertNotIn("2026-12-11", rows)


    def test_confirmed_historical_cash_numerators_without_report_record(self):
        for month in ("2026-01","2026-02","2026-03","2026-12"):
            start, end = month+"-01", month+"-10"
            shared, other = self.f.store(start, end)
            for day, dent, clinic, tokens in (
                (month+"-02", 120, 0, {"dent": {shared}}),
                (month+"-03", 0, 180, {"structure": {shared, other}}),
            ):
                payload = self._payload(tokens, start, end)
                payload.update(cashTotal=dent+clinic, cashOOO=dent+clinic, cashIP=0,
                               cashUnallocated=0, factMedicine=dent+clinic,
                               dentists={"Dent Doctor":dent}, clinicDocs={"Clinic Doctor":clinic})
                self._put(day,payload)
            day = month+"-06"
            rows = report_storage._management_paid_patients_by_date(self.f.conn)
            self.assertEqual((rows[day]["medicine"],rows[day]["dent"],rows[day]["structure"]),(2,1,2))
            amounts = report_storage._historical_paid_cash_by_date(self.f.conn,rows)
            self.assertEqual(amounts[day],{"from":start,"to":day,"asOf":day,"medicine":300,"dent":120,"structure":180})
            before = "\n".join(self.f.conn.iterdump())
            response = self.f.client().get("/api/reports/data")
            self.assertEqual(response.status_code,200)
            result=response.get_json()
            self.assertNotIn(day,result["data"])
            self.assertEqual(result["paidCashByDate"][day],amounts[day])
            self.assertNotIn(shared,response.get_data(as_text=True))
            self.assertNotIn(other,response.get_data(as_text=True))
            self.assertEqual(before,"\n".join(self.f.conn.iterdump()))
            self.assertNotIn(day,report_storage._historical_paid_cash_by_date(self.f.conn,rows,{
                "cash_core_days":[{"date":day,"cashTotal":301,"cashOOO":301,"cashIP":0}]
            }))

    def test_missing_direction_or_cash_coverage_cannot_be_a_zero_numerator(self):
        day = "2026-12-06"
        self.f.store("2026-12-01",day)
        payload = self._payload({"dent":{"synthetic"}},"2026-12-01",day)
        payload.update(cashTotal=100,cashOOO=100,cashIP=0,factMedicine=100)
        payload.pop("dentists")
        self._put("2026-12-02",payload)
        rows = report_storage._management_paid_patients_by_date(self.f.conn)
        self.assertIn(day,rows)
        self.assertNotIn(day,report_storage._historical_paid_cash_by_date(self.f.conn,rows))


    def test_confirmed_historical_first_transaction_boundary_recovers_day_six(self):
        for month, first, last in (("2026-01","05","31"),("2026-02","02","28"),
                                   ("2026-03","02","31")):
            with self.subTest(month=month):
                start, end = month+"-"+first, month+"-"+last
                target=month+"-06"
                shared, other = self.f.store(start,end,confirmed=True)
                payload = self._payload({"dent":{shared}},start,end)
                payload.update(cashTotal=120,cashOOO=120,cashIP=0,factMedicine=120,
                               dentists={"Dent Doctor":120},clinicDocs={})
                self._put(start,payload)
                payload = self._payload({"structure":{shared,other}},start,end)
                payload.update(cashTotal=180,cashOOO=180,cashIP=0,factMedicine=180,
                               dentists={},clinicDocs={"Clinic Doctor":180})
                self._put(target,payload)
                intervals=report_storage._paid_patient_intervals(self.f.conn)
                rows=report_storage._management_paid_patients_by_date(self.f.conn,intervals)
                self.assertEqual((rows[target]["medicine"],rows[target]["dent"],rows[target]["structure"]),(2,1,2))
                self.assertNotIn(month+"-01",rows)
                amounts=report_storage._historical_paid_cash_by_date(self.f.conn,rows,intervals=intervals)
                self.assertEqual((amounts[target]["medicine"],amounts[target]["dent"],amounts[target]["structure"]),(300,120,180))
                self.assertNotIn(month+"-01",amounts)
                response=self.f.client().get("/api/reports/data")
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.get_json()["paidCashByDate"][target],amounts[target])
                self.assertEqual(response.get_json()["paidPatientsByDate"][target],rows[target])

    def test_unconfirmed_late_start_never_becomes_calendar_coverage(self):
        shared, other=self.f.store("2026-01-05","2026-01-31")
        self._put("2026-01-05",self._payload({"dent":{shared}},"2026-01-05","2026-01-31"))
        self._put("2026-01-06",self._payload({"structure":{shared,other}},"2026-01-05","2026-01-31"))
        rows=report_storage._management_paid_patients_by_date(self.f.conn)
        self.assertNotIn("2026-01-06",rows)
        self.assertNotIn("2026-01-06",report_storage._historical_paid_cash_by_date(self.f.conn,rows))

    def test_confirmed_start_does_not_allow_later_gap_or_missing_december_six(self):
        shared,other=self.f.store("2026-01-05","2026-01-31",confirmed=True)
        self._put("2026-01-06",self._payload({"dent":{shared},"structure":{shared,other}},"2026-01-06","2026-01-31"))
        rows=report_storage._management_paid_patients_by_date(self.f.conn)
        self.assertNotIn("2026-01-06",rows)
        self.f.store("2026-12-01","2026-12-05")
        self._put("2026-12-01",self._payload({"dent":{shared}},"2026-12-01","2026-12-05"))
        rows=report_storage._management_paid_patients_by_date(self.f.conn)
        self.assertIn("2026-12-05",rows)
        self.assertNotIn("2026-12-06",rows)


if __name__ == "__main__":
    unittest.main()
