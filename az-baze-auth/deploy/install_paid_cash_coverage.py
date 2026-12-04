#!/usr/bin/env python3
"""AZ BAZE: restore missing payer dates, one-file guarded installation."""
import ast
from contextlib import closing
from datetime import date as calendar_date, timedelta
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

ROOT = Path("/opt/az-baze-auth")
DB = Path("/var/lib/az-baze/auth.db")
TARGET = ROOT / "report_storage.py"
UNIT = "az-baze-auth"
OLD = "4b8af6f4cdce1d2fc48a5a3bd74f23c573216859"
NEW = "3d55e7d33391bb2c23cbfe1edf18340a9946f024"
ORIGIN = "https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/210337bdeb49acdee1eafc8c08dd2a0297cd1e37/az-baze-auth/report_storage.py"
METHODS = set("""
_management_doctor_provider_mappings _paid_patient_interval
_cover_paid_patient_range _combine_paid_patient_sets
_combine_paid_patient_intervals _paid_patient_counts
_mis_paid_patient_sets_by_month _cash_paid_patients_by_date
_management_paid_patients_by_date _management_paid_patients_monthly
""".split())


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def read_regular(path):
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, "UNSAFE_SOURCE")
    return path.read_bytes()


def baseline():
    raw = read_regular(TARGET)
    need(blob(raw) == OLD, "LIVE_BASELINE_CHANGED; ACTUAL=" + blob(raw))
    s = TARGET.lstat()
    return raw, (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode))


def verify_scope(old, new):
    # All source outside exactly the one approved calculation is byte-identical.
    def strip_function(raw):
        lines = raw.splitlines(keepends=True)
        nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)
                 and n.name == "_cash_paid_patients_by_date"]
        need(len(nodes) == 1, "FUNCTION_SCOPE")
        n = nodes[0]
        return b"".join(lines[:n.lineno-1] + lines[n.end_lineno:])
    need(strip_function(old) == strip_function(new), "UNRELATED_CODE_CHANGED")


def evaluation(raw, conn, sources, ident_import, cash_payments):
    env = dict(json=json, re=re, sqlite3=sqlite3, calendar_date=calendar_date,
               timedelta=timedelta, DATE_RE=re.compile(r"^\d{4}-\d{2}-\d{2}$"),
               ident_import=ident_import, cash_payments=cash_payments)
    nodes = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef)
             and n.name in METHODS]
    need({n.name for n in nodes} == METHODS, "MODEL_FUNCTIONS")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "payer-readback", "exec"), env)
    maps, ignored = env["_management_doctor_provider_mappings"](conn)
    intervals = {}
    for source in sources:
        part = env["_paid_patient_interval"](source["payload"], source["from"],
                                             source["to"], maps, ignored)
        if part is not None:
            intervals[(part["from"], part["to"])] = part
    intervals = sorted(intervals.values(), key=lambda p: (p["from"], p["to"]))
    by_date = env["_management_paid_patients_by_date"](conn, intervals)
    by_month = {}
    for day, row in by_date.items():
        by_month[day[:7]] = {k:v for k,v in row.items() if k not in ("from", "to")}
    return by_date, by_month


def prove(old, new):
    # No import of the Flask application; never initialize its database.
    sys.path.insert(0, str(ROOT))
    import cash_payments
    import paid_period_confirmation
    keys = {"DENTISTS", "STRUCTURE_DOCTORS", "LAB_DOCTORS", "KNOWN_STAFF"}
    ns = {}
    nodes = [n for n in ast.parse(read_regular(ROOT / "ident_import.py")).body
             if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
             and n.targets[0].id in keys]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "provider-maps", "exec"), ns)
    ident = SimpleNamespace(**ns)
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True, timeout=15)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        sources = paid_period_confirmation.read_sources(c, paid_period_confirmation.load_config(DB))
        before, monthly_before = evaluation(old, c, sources, ident, cash_payments)
        after, monthly_after = evaluation(new, c, sources, ident, cash_payments)
        need(all(after.get(day) == val for day, val in before.items()),
             "PREVIOUS_DAILY_RESULT_CHANGED")
        need(monthly_after == monthly_before, "MONTHLY_RESULT_CHANGED")
        row = after.get("2026-11-03")
        need(row is not None and row["from"] == "2026-11-01" and row["to"] == "2026-11-03",
             "NOVEMBER_TARGET_NOT_RESTORED")
        need("2026-11-03" not in before, "NOVEMBER_BASELINE_CHANGED")
        for day in ("2026-11-30", "2026-12-03"):
            need(day in before and before[day] == after[day], "CONTROL_DATE_" + day)
        print("READ_ONLY_LIVE_COMPARISON=PASS; EXISTING_DAILY_PRESERVED="+str(len(before))
              +"; MONTHLY_PRESERVED="+str(len(monthly_before))
              +"; NEW_DATES="+str(len(after)-len(before)), flush=True)
        for day in ("2026-11-03", "2026-11-30", "2026-12-03"):
            r = after[day]
            print("PAYERS", day, "medicine="+str(r["medicine"]), "dent="+str(r["dent"]),
                  "structure="+str(r["structure"]), flush=True)
        return row


def run(*args):
    subprocess.run([str(x) for x in args], check=True)


def active():
    return subprocess.run(["systemctl", "is-active", "--quiet", UNIT]).returncode == 0


def status(path):
    c = http.client.HTTPConnection("127.0.0.1", 8001, timeout=5)
    try:
        c.request("GET", path, headers={"Host":"az-baze.ru"})
        return c.getresponse().status
    finally:
        c.close()


def healthy():
    for _ in range(20):
        try:
            if active() and status("/health") == 200:
                return True
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(1)
    return False


def replace(raw, meta):
    uid, gid, mode = meta
    fd, temp = tempfile.mkstemp(prefix=".az-paid-coverage-", dir=TARGET.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchown(f.fileno(), uid, gid)
            os.fchmod(f.fileno(), mode)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, TARGET)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def main():
    need(os.geteuid() == 0, "ROOT_REQUIRED")
    need(ROOT.resolve() == ROOT, "APP_ROOT")
    need(healthy(), "SITE_NOT_HEALTHY")
    old, meta = baseline()
    with tempfile.TemporaryDirectory(prefix="az-paid-coverage-src-") as d:
        src = Path(d)/"report_storage.py"
        run("curl", "-fsSL", "--retry", "3", "--connect-timeout", "15",
            "--max-time", "120", "-o", src, ORIGIN)
        new = read_regular(src)
    need(len(new) == 67173 and blob(new) == NEW, "SOURCE_HASH")
    compile(new, TARGET.name, "exec")
    verify_scope(old, new)
    prove(old, new)
    need(baseline()[0] == old, "LIVE_DRIFT")
    backup = Path(tempfile.mkdtemp(prefix="paid-cash-coverage-", dir="/var/backups/az-baze"))
    saved = backup / TARGET.name
    saved.write_bytes(old)
    os.chmod(saved, 0o600)
    need(saved.read_bytes() == old, "BACKUP_READBACK")
    print("BACKUP="+str(backup), flush=True)
    attempted = False
    try:
        run("systemctl", "stop", UNIT)
        need(not active(), "SERVICE_STOP")
        need(baseline()[0] == old, "STOPPED_BASELINE_DRIFT")
        # Repeat on a single snapshot after writes from AZ BAZE have stopped.
        prove(old, new)
        attempted = True
        replace(new, meta)
        need(read_regular(TARGET) == new, "INSTALL_READBACK")
        run("systemctl", "start", UNIT)
        need(healthy(), "HEALTH_AFTER")
        print("PAID_CASH_COVERAGE=PASS; SERVICE=ACTIVE; REPORT_FILE_ONLY; NO_DB_WRITES", flush=True)
    except BaseException:
        run("systemctl", "stop", UNIT)
        if attempted:
            observed = read_regular(TARGET)
            need(observed in (old, new), "ROLLBACK_DRIFT")
            if observed == new:
                replace(old, meta)
        run("systemctl", "start", UNIT)
        print("ROLLBACK=" + ("PASS" if healthy() else "FAIL"), flush=True)
        raise


if __name__ == "__main__":
    main()
