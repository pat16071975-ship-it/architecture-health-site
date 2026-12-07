"""Synthetic exact schedule receiver health; never touches real SQL/IDENT."""
from contextlib import contextmanager, closing
from datetime import datetime, date, timedelta
import sqlite3
import unittest
from zoneinfo import ZoneInfo
import ident_service_compare as compare

Z=ZoneInfo("Asia/Novosibirsk")
SID="11111111-1111-4111-8111-111111111111"


class Store:
    def __init__(self):
        self.db=sqlite3.connect(":memory:")
        self.reg=type("Registration",(),{"streams":{SID:{"dataset":"service_lines_v1"}}})()
        self.db.executescript("""
        CREATE TABLE snapshots(
          stream_id TEXT, coverage TEXT, applied_at TEXT, observed_at TEXT,
          start TEXT, end TEXT, snapshot_id TEXT, accepted_at TEXT,last_seq INTEGER);
        CREATE TABLE batches(stream_id TEXT,accepted_at TEXT);
        CREATE TABLE day_heads(stream_id TEXT,day TEXT,full_snapshot_id TEXT,
            latest_snapshot_id TEXT,invalidated INTEGER,PRIMARY KEY(stream_id,day));
        """)
        self.sequence=0

    @contextmanager
    def connect(self):
        yield self.db

    def append(self,local,accepted=None,start="2026-11-05",end="2026-12-07",coverage="full_window"):
        self.sequence+=1
        obs=datetime.fromisoformat(local).astimezone(Z).astimezone(
            __import__("datetime").timezone.utc).isoformat().replace("+00:00","Z")
        ack=(datetime.fromisoformat(accepted) if accepted else datetime.fromisoformat(local)).astimezone(
            __import__("datetime").timezone.utc).isoformat().replace("+00:00","Z")
        self.db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?)",
            (SID,coverage,ack if coverage=="full_window" else None,obs,start,end,str(self.sequence),ack,self.sequence))
        self.db.execute("INSERT INTO batches VALUES(?,?)",(SID,ack))
        cursor=date.fromisoformat(start)
        while cursor<date.fromisoformat(end):
            snap=str(self.sequence)
            full=snap if coverage=="full_window" else None
            self.db.execute("INSERT INTO day_heads VALUES(?,?,?,?,0) ON CONFLICT(stream_id,day) "
                "DO UPDATE SET latest_snapshot_id=excluded.latest_snapshot_id,"
                "full_snapshot_id=coalesce(excluded.full_snapshot_id,day_heads.full_snapshot_id)",
                (SID,cursor.isoformat(),full,snap))
            cursor+=timedelta(days=1)
        self.db.commit()


class Freshness(unittest.TestCase):
    def setUp(self):
        self.store=Store()
        self.store.append("2026-12-05T15:00:07+07:00",accepted="2026-12-05T15:00:32+07:00",end="2026-12-06")

    def tearDown(self):
        self.store.db.close()

    def status(self,local):
        return compare.service_health(datetime.fromisoformat(local).astimezone(Z),self.store)

    def test_exact_2130_slot_and_previous_15(self):
        at1529=self.status("2026-12-05T21:29:59+07:00")
        self.assertEqual(at1529["state"],"ok")
        self.assertEqual(at1529["slot"],"2026-12-05T15:00:00+07:00")
        at2130=self.status("2026-12-05T21:30:00+07:00")
        self.assertEqual(at2130["state"],"updating")
        self.assertEqual(at2130["expected_date"],"2026-12-05")
        self.assertEqual(self.status("2026-12-05T22:16:00+07:00")["state"],"attention")
        self.store.append("2026-12-05T21:30:07+07:00",accepted="2026-12-05T21:30:31+07:00",end="2026-12-06")
        self.assertEqual(self.status("2026-12-05T22:16:00+07:00")["state"],"ok")

    def test_date_rollover_0300_uses_previous_local_day(self):
        self.store.append("2026-12-05T21:30:07+07:00",
                          accepted="2026-12-05T21:30:31+07:00",end="2026-12-06")
        before=self.status("2026-12-06T00:01:00+07:00")
        self.assertEqual(before["slot"],"2026-12-05T21:30:00+07:00")
        self.assertEqual(before["expected_date"],"2026-12-05")
        after=self.status("2026-12-06T03:01:00+07:00")
        self.assertEqual(after["slot"],"2026-12-06T03:00:00+07:00")
        self.assertEqual(after["expected_date"],"2026-12-05")
        self.assertEqual(after["state"],"updating")
        self.store.append("2026-12-06T03:00:07+07:00",
                          accepted="2026-12-06T03:00:31+07:00",end="2026-12-07")
        self.assertEqual(self.status("2026-12-06T03:05:00+07:00")["state"],"ok")

    def test_partial_history_does_not_masquerade_as_missing_expected_day(self):
        self.store.append("2026-12-07T03:00:11+07:00",start="2026-11-06",end="2026-12-07")
        self.store.append("2026-12-07T03:01:00+07:00",start="2026-11-04",end="2026-11-06",coverage="partial_window")
        result=self.status("2026-12-07T08:55:00+07:00")
        self.assertEqual(result["state"],"updating")
        self.assertEqual(result["expected_date"],"2026-12-06")
        self.assertEqual(result["last_confirmed_date"],"2026-12-06")
        self.assertEqual(result["incomplete_days"],2)
        self.assertIn("Ручная загрузка не требуется",result["action"])
        self.assertIn("2026-11-04",result["reason"])
        self.store.append("2026-12-07T09:00:00+07:00",start="2026-11-04",end="2026-11-06")
        self.assertEqual(self.status("2026-12-07T09:05:00+07:00")["state"],"ok")

    def test_partial_expected_day_preserves_confirmed_snapshot(self):
        self.store.append("2026-12-06T21:30:10+07:00",start="2026-11-06",end="2026-12-07")
        self.store.append("2026-12-07T03:00:11+07:00",start="2026-12-06",end="2026-12-07",coverage="partial_window")
        result=self.status("2026-12-07T08:55:00+07:00")
        self.assertEqual(result["state"],"attention")
        self.assertEqual(result["last_confirmed_date"],"2026-12-06")
        self.assertEqual(result["incomplete_days"],1)
        self.assertIn("2026-12-06",result["reason"])
        self.assertIn("Ручная загрузка не требуется",result["action"])

    def test_new_ack_on_old_snapshot_must_not_satisfy_slot(self):
        self.store.db.execute("INSERT INTO batches VALUES(?,?)",
                              (SID,"2026-12-05T14:31:00Z"))
        self.store.db.commit()
        self.assertEqual(self.status("2026-12-05T22:16:00+07:00")["state"],"attention")


class OwnerStatusAccess(unittest.TestCase):
    def test_only_exact_owner_can_read_technical_status(self):
        from flask import Flask, g
        from unittest.mock import patch
        import app as app_core
        import services_upload
        application = Flask(__name__)
        actor = {"value": None}
        @application.before_request
        def current_user():
            g.user = actor["value"]
        services_upload.register_services_upload(application)
        client = application.test_client()
        with patch.object(app_core, "OWNER_EMAIL", "owner@example.invalid"), \
             patch.object(compare, "service_health", return_value={"state":"attention","reason":"synthetic-private-status"}) as health:
            for user in (None, {"email":"admin@example.invalid","is_admin":True},
                         {"email":"employee@example.invalid","is_admin":False}):
                actor["value"] = user
                response = client.get("/api/uploads/ident-services-status")
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("synthetic-private-status", response.get_data(as_text=True))
            health.assert_not_called()
            actor["value"] = {"email":"OWNER@example.invalid","is_admin":False}
            response = client.get("/api/uploads/ident-services-status")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["reason"], "synthetic-private-status")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            health.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
