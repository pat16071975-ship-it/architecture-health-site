"""Synthetic exact schedule receiver health; never touches real SQL/IDENT."""
from contextlib import contextmanager, closing
from datetime import datetime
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
        """)
        self.sequence=0

    @contextmanager
    def connect(self):
        yield self.db

    def append(self,local,accepted=None,start="2026-11-05",end="2026-12-07"):
        self.sequence+=1
        obs=datetime.fromisoformat(local).astimezone(Z).astimezone(
            __import__("datetime").timezone.utc).isoformat().replace("+00:00","Z")
        ack=(datetime.fromisoformat(accepted) if accepted else datetime.fromisoformat(local)).astimezone(
            __import__("datetime").timezone.utc).isoformat().replace("+00:00","Z")
        self.db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?,?,?)",
            (SID,"full_window",ack,obs,start,end,str(self.sequence),ack,self.sequence))
        self.db.execute("INSERT INTO batches VALUES(?,?)",(SID,ack))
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

    def test_new_ack_on_old_snapshot_must_not_satisfy_slot(self):
        self.store.db.execute("INSERT INTO batches VALUES(?,?)",
                              (SID,"2026-12-05T14:31:00Z"))
        self.store.db.commit()
        self.assertEqual(self.status("2026-12-05T22:16:00+07:00")["state"],"attention")


if __name__ == "__main__":
    unittest.main()
