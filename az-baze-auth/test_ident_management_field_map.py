"""Fail-closed inventory tests for every existing management-report input."""
import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "docs" / "az33-ident-field-mapping-v1.json"
STORAGE = ROOT / "az-baze-auth" / "report_storage.py"
INDEX = ROOT / "reports" / "index.html"
PERIOD = ROOT / "reports" / "period-view.js"


def record_keys(source):
    raw = re.search(r"function blankRecord\(date\)\{return \{", source)
    if not raw:
        raise AssertionError("MISSING_BLANK_RECORD")
    s = source[raw.end():]
    # Enumerate first-level object entries only; nested payment/provider
    # maps must not masquerade as top-level report_data fields.
    keys = set()
    depth = 1
    token = ""
    for char in s:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                break
        if depth == 1:
            token += char
        elif depth == 2 and token:
            pass
    for part in token.split(","):
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", part)
        if m:
            keys.add(m.group(1))
    return keys


def stored_field_names(source, name):
    tree = ast.parse(source)
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in statement.targets
        ):
            return set(ast.literal_eval(statement.value))
    raise AssertionError("MISSING_" + name)


class ExactManagementMapping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mapping = json.loads(RULES.read_text(encoding="utf-8"))
        cls.names = cls.mapping["fields"]
        cls.storage = STORAGE.read_text(encoding="utf-8")
        cls.index = INDEX.read_text(encoding="utf-8")
        cls.period = PERIOD.read_text(encoding="utf-8")

    def test_every_manual_and_preserved_money_key_is_mapped(self):
        actual = record_keys(self.index)
        actual |= stored_field_names(self.storage,"CASH_PRESERVED_KEYS")
        actual |= stored_field_names(self.storage,"PAID_PRESERVED_KEYS")
        missing = actual - set(self.names)
        self.assertFalse(missing, f"UNMAPPED_MANUAL_FIELDS={sorted(missing)}")

    def test_full_four_manual_source_families(self):
        sources = {spec["manual_source"].split("/")[0].strip()
                   for spec in self.names.values()}
        for name in (
            "Счета и оплаты",
            "Выручка по направлениям",
            "Выручка по направлениям (новый оплаты)",
            "Завершённые приёмы",
        ):
            self.assertTrue(any(x.startswith(name) for x in sources),name)
        keys = ("doctorServiceDays.dentists","doctorServiceDays.clinicDocs",
                "laboratoryServiceDays.services","laboratoryServiceDays.orders")
        self.assertEqual(
            {name for name,spec in self.names.items()
             if spec["state"] == "auto_read_view"},set(keys))
        self.assertEqual(set(self.mapping["integration_status"]["active_az_v2"]),
                         {"service_lines_v1","providers_v1"})

    def test_unavailable_money_is_not_forged_from_services_or_v1_aggregate(self):
        source_only = {"service_lines_v1","providers_v1"}
        for name in ("cashTotal","cashOOO","cashIP","billedTotal",
                     "dentists","clinicDocs","paidDentists","paidServicesTotal",
                     "primary","repeat","paidPatients"):
            spec = self.names[name]
            self.assertEqual(spec["state"],"not_activated",name)
            self.assertTrue(spec["auto_source"])
            self.assertFalse(spec["auto_source"] in source_only,name)
        for key in ("plan","pp25","avg25","leadsDent"):
            self.assertEqual(self.names[key]["state"],"independent")

    def test_comparison_gate_and_nonmutation(self):
        source=(ROOT/"az-baze-auth"/"ident_az_reports.py").read_text(encoding="utf-8")
        self.assertIn("MANUAL_CONTROL_MISMATCH",source)
        self.assertIn('comparison["manual_control"]=control',source)
        self.assertIn('if control not in ("matched","no_manual_control"):',source)
        self.assertIn("stage=sqlite3.connect(\":memory:\")",source)
        self.assertNotIn('UPDATE daily_uploads',source)
        self.assertNotIn('UPDATE report_data',source)

    def test_familiar_ui_and_unknown_not_zero(self):
        ui=(ROOT/"reports"/"management-ident-daily.js").read_text(encoding="utf-8")
        self.assertNotIn('doctorColumn(',ui)
        self.assertNotIn('totalFor(',ui)
        self.assertIn("autoWithoutManual&&inp.readOnly",self.index)
        self.assertIn("autoWithoutManual&&v===null?'—'",self.index)
        self.assertNotIn("Начислено стоматология (IDENT)",self.period)


if __name__ == "__main__":
    unittest.main()
