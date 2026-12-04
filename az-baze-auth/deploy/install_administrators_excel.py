#!/usr/bin/env python3
"""Guarded install: only the two existing administrators runtime files."""
import ast
import calendar
import hashlib
import http.client
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time

from jinja2 import Environment
from openpyxl import load_workbook

ROOT = Path("/opt/az-baze-auth")
UNIT = "az-baze-auth"
ORIGIN = "https://raw.githubusercontent.com/pat16071975-ship-it/architecture-health-site/aae08f104eb2fe16a4108955033dbb27e6b4256d/az-baze-auth/"
FILES = (
    ("administrators.py", "00fcf878c682c431ac64c303232f939b2173e3fb", "bf11f0c160687762e3c2537aecba0d873cfcb66c", 45942),
    ("templates/administrators.html", "8ded2a68012759e999704e46325a2f9aefaeb803", "f08569b7574f8aed1872e6a32e5d41f7de5bb65e", 26621),
)
ROUTES = (
    "/administrators/export/table.xlsx?month=2026-11",
    "/administrators/export/payroll.xlsx?month=2026-11",
)


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def read_regular(path):
    s = path.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1, "FILE_TYPE_" + path.name)
    return path.read_bytes()


def baseline():
    old, meta = {}, {}
    for name, wanted, _, _ in FILES:
        path = ROOT / name
        need(path.parent.resolve() == path.parent, "PARENT_SYMLINK_" + name)
        raw = read_regular(path)
        need(blob(raw) == wanted, "BASELINE_CHANGED_" + name + "; ACTUAL=" + blob(raw))
        s = path.lstat()
        old[name] = raw
        meta[name] = (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode))
    return old, meta


def run(*args):
    subprocess.run([str(x) for x in args], check=True)


def active():
    return subprocess.run(["systemctl", "is-active", "--quiet", UNIT]).returncode == 0


def status(path):
    c = http.client.HTTPConnection("127.0.0.1", 8001, timeout=4)
    try:
        c.request("GET", path, headers={"Host": "az-baze.ru"})
        return c.getresponse().status
    finally:
        c.close()


def healthy(exports=False):
    for _ in range(20):
        try:
            if active() and status("/health") == 200 and (
                not exports or all(status(p) in (302, 303, 401, 403) for p in ROUTES)
            ):
                return True
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(1)
    return False


def replace(path, raw, metadata):
    uid, gid, mode = metadata
    fd, temp = tempfile.mkstemp(prefix=".az-admin-excel-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchown(f.fileno(), uid, gid)
            os.fchmod(f.fileno(), mode)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def smoke(raw):
    # Execute only pure workbook functions and literal constants, without
    # importing the running application or opening its database.
    selected = {"export_day_minutes", "administrators_workbook", "month_title"}
    constants = {"BONUS_FIELDS", "HOLIDAYS", "MONTH_NAMES"}
    nodes = []
    for node in ast.parse(raw).body:
        if isinstance(node, ast.FunctionDef) and node.name in selected:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and (
            isinstance(node.targets[0], ast.Name) and node.targets[0].id in constants
        ):
            nodes.append(node)
    need(len(nodes) == 6, "SMOKE_SOURCE")
    env = dict(calendar=calendar, Decimal=Decimal, ROUND_HALF_UP=ROUND_HALF_UP,
               timedelta=timedelta, BytesIO=BytesIO)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "synthetic-export", "exec"), env)
    row = dict(name="=1+1", active=True, minutes=787, days={4:"12", 5:"1:07"},
               rate=20000, bonus=dict(standards=180000, conversion=360000,
                   category=5000, plan=2500, extras=1000),
               calculated=dict(base=262333, standards=13117, conversion=26233,
                   category=5000, plan=2500, extras=1000), total=310183)
    need(env["export_day_minutes"]("0.1166666666666666666666666667") == 7, "LEGACY_DURATION")
    for tab in ("table", "payroll"):
        with env["administrators_workbook"]("2026-11", {"closed": 1}, [row], tab) as data:
            wb = load_workbook(data)
            try:
                ws = wb.active
                need(wb.sheetnames == (["Табель"] if tab == "table" else ["ФОТ"]), "SHEET_NAME")
                need(ws["A6"].value == "=1+1" and ws["A6"].data_type == "s", "TEXT_LITERAL")
                need("Месяц закрыт" in ws["A2"].value, "CLOSED_STATE")
                if tab == "table":
                    need(ws.max_column == 32 and ws["B6"].value == timedelta(minutes=787)
                         and ws["F6"].value == timedelta(hours=12)
                         and ws["G6"].value == timedelta(minutes=67), "TIMESHEET_CONTENT")
                else:
                    need(ws["H6"].value == timedelta(minutes=787)
                         and Decimal(str(ws["L6"].value)) == Decimal("3101.83")
                         and ws["L7"].value == ws["L6"].value, "PAYROLL_CONTENT")
            finally:
                wb.close()
    print("XLSX_SMOKE=PASS; TABLE=PASS; PAYROLL=PASS; SYNTHETIC_ONLY=YES", flush=True)


def main():
    need(os.geteuid() == 0, "ROOT_REQUIRED")
    need(ROOT.resolve() == ROOT, "APP_ROOT")
    need(healthy(), "SITE_NOT_HEALTHY")
    old, meta = baseline()
    new = {}
    with tempfile.TemporaryDirectory(prefix="az-admin-excel-src-") as directory:
        for i, (name, _, wanted, size) in enumerate(FILES):
            target = Path(directory) / str(i)
            run("curl", "-fsSL", "--retry", "3", "--connect-timeout", "15",
                "--max-time", "120", ORIGIN + name, "-o", target)
            raw = target.read_bytes()
            need(len(raw) == size and blob(raw) == wanted, "SOURCE_HASH_" + name)
            if name.endswith(".py"):
                compile(raw, name, "exec")
                smoke(raw)
            else:
                Environment().parse(raw.decode("utf-8"))
                need(raw.count(b"data-admin-excel") == 1, "TEMPLATE_LINK")
            new[name] = raw
    print("SOURCE_CHECK=PASS; TEMPLATE=PASS", flush=True)
    need(baseline()[0] == old, "LIVE_DRIFT")
    backup = Path(tempfile.mkdtemp(prefix="administrators-excel-", dir="/var/backups/az-baze"))
    for name, raw in old.items():
        dest = backup / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        os.chmod(dest, 0o600)
        need(dest.read_bytes() == raw, "BACKUP_READBACK")
    print("BACKUP=" + str(backup), flush=True)
    attempted = []
    try:
        run("systemctl", "stop", UNIT)
        need(not active(), "SERVICE_STOP")
        need(baseline()[0] == old, "STOPPED_BASELINE_DRIFT")
        for name, raw in new.items():
            attempted.append(name)
            replace(ROOT / name, raw, meta[name])
        for name, raw in new.items():
            need(read_regular(ROOT / name) == raw, "READBACK_" + name)
        run("systemctl", "start", UNIT)
        need(healthy(True), "RESTART_OR_AUTH_CHECK")
        print("ADMIN_EXCEL=PASS; SERVICE=ACTIVE; ANONYMOUS_EXPORTS_DENIED; NO_SCHEMA_CHANGE", flush=True)
        print("AUTHENTICATED_DOWNLOAD=NOT_YET_OBSERVED", flush=True)
    except BaseException:
        run("systemctl", "stop", UNIT)
        for name in reversed(attempted):
            path = ROOT / name
            observed = read_regular(path)
            need(observed in (old[name], new[name]), "ROLLBACK_DRIFT_" + name)
            if observed == new[name]:
                replace(path, old[name], meta[name])
        run("systemctl", "start", UNIT)
        print("ROLLBACK=" + ("PASS" if healthy() else "FAIL"), flush=True)
        raise


if __name__ == "__main__":
    main()
