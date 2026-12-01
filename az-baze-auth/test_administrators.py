"""AZ administrators independent worktime/pay tests. No production data."""
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

BOOT = tempfile.TemporaryDirectory()
os.environ.setdefault("AZBAZE_SECRET_KEY", "administrators-local-tests-only")
os.environ["AZBAZE_DB"] = str(Path(BOOT.name) / "seed.db")
os.environ["AZBAZE_CREDENTIALS_KEY"] = str(Path(BOOT.name) / "credentials.key")
os.environ["AZBAZE_SITE_ROOT"] = str(Path(__file__).parents[1])
import app as core
core.init_db_file()
import server
import administrators as adm


class AdministratorsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        shutil.copyfile(Path(BOOT.name) / "seed.db", root / "auth.db")
        (root / "index.html").write_bytes((Path(__file__).parents[1] / "az-baze/index.html").read_bytes())
        for obj, field, value in (
            (core, "DB_PATH", root / "auth.db"),
            (core, "SITE_ROOT", root),
            (core, "OWNER_EMAIL", "owner@example.test"),
        ):
            patcher = patch.object(obj, field, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.conn = sqlite3.connect(core.DB_PATH)
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        adm.init_schema(self.conn)
        self.conn.commit()
        for uid, email, is_admin in (
            (1, "owner@example.test", 1),
            (2, "systemadmin@example.test", 1),
            (3, "viewer@example.test", 0),
            (4, "hours@example.test", 0),
            (5, "supervisor@example.test", 0),
        ):
            self.conn.execute(
                "INSERT INTO users(id,email,full_name,password_hash,is_admin,active,"
                "must_change_password,created_at,updated_at)"
                " VALUES(?,?,?,'x',?,1,0,'t','t')",
                (uid, email, "Тест " + str(uid), is_admin),
            )
        self.conn.executemany(
            "INSERT INTO permissions(user_id,section) VALUES(?,?)",
            [(3, "admins_view"), (4, "admins_hours"),
             (5, "admins_payroll"), (5, "admins_close")],
        )
        self.conn.commit()
        # Real cp_cases/cp_access schema slice in a SEPARATE synthetic private
        # database. Never reuse the AZ BAZE auth connection for clinical ACLs.
        self.clinical_db_path = root / "private-case-acl.db"
        with sqlite3.connect(self.clinical_db_path) as clinical:
            clinical.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE cp_cases (
                    id TEXT PRIMARY KEY,
                    scope_key TEXT NOT NULL,
                    case_code TEXT NOT NULL,
                    doctor_label TEXT NOT NULL,
                    exam_type TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_by INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(scope_key, case_code),
                    CHECK(exam_type IN ('functional','before_after','timeline'))
                );
                CREATE TABLE cp_access (
                    case_id TEXT NOT NULL REFERENCES cp_cases(id),
                    actor_id INTEGER NOT NULL,
                    capability TEXT NOT NULL
                    CHECK(capability IN ('view','edit','export','manage')),
                    PRIMARY KEY (case_id,actor_id,capability)
                );
                INSERT INTO cp_cases (id,scope_key,case_code,doctor_label,exam_type,created_by,created_at) VALUES ('SYNTH-CASE-1','az-baze','TEST_CASE','Synthetic doctor','before_after',1,'2026-01-01');
            """)
        source_patcher = patch.dict(
            os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(self.clinical_db_path)})
        source_patcher.start()
        self.addCleanup(source_patcher.stop)
        self.web = server.app
        self.web.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)

    def client(self, uid=None):
        client = self.web.test_client()
        if uid:
            with client.session_transaction() as s:
                s["user_id"] = uid
                s["csrf"] = "admin-test-csrf"
        return client

    def post(self, uid, endpoint, **fields):
        month = fields.pop("month", "2026-11")
        version = fields.pop("version", adm.month_state(self.conn, month)["version"])
        view_revision = fields.pop("view_revision", adm.month_view_revision(self.conn, month))
        data = dict(csrf="admin-test-csrf", month=month, version=str(version),
                    view_revision=str(view_revision))
        data.update(fields)
        return self.client(uid).post("/administrators/" + endpoint, data=data)

    def staff(self, rate="200,00", name="Иванова Анна"):
        response = self.post(1, "settings", full_name=name, rate=rate, active="1")
        self.assertEqual(response.status_code, 303)
        return self.conn.execute("SELECT id FROM az_admin_staff ORDER BY id DESC LIMIT 1").fetchone()["id"]

    def batch_data(self, month="2026-11", changes=None):
        """Full visible matrix with current optimistic tokens; override only chosen cells."""
        state, rows, revision = adm.month_page_snapshot(self.conn, month)
        count = __import__("calendar").monthrange(*map(int, month.split("-")))[1]
        data = dict(csrf="admin-test-csrf", month=month,
                    version=str(state["version"]), view_revision=revision)
        for row in rows:
            for day in range(1, count + 1):
                data[f"hours_{row['id']}_{day:02d}"] = (
                    "" if day in row.get("legacy_days", {})
                    else row["days"].get(day, "")
                )
        for (sid, day), value in (changes or {}).items():
            data[f"hours_{sid}_{day:02d}"] = value
        return data

    def save_batch(self, uid=4, month="2026-11", changes=None, data=None):
        return self.client(uid).post("/administrators/hours/batch",
                                     data=data if data is not None
                                     else self.batch_data(month, changes))

    def snapshot(self):
        return "\n".join(self.conn.iterdump())

    def independent_http_rate_update(self, staff_id):
        """Separate thread => separate Flask request context and DB connection."""
        month = "2026-11"
        post_data = {
            "csrf": "admin-test-csrf",
            "month": month,
            "version": str(adm.month_state(self.conn, month)["version"]),
            "view_revision": adm.month_view_revision(self.conn, month),
            "staff_id": str(staff_id),
            "full_name": "Иванова Анна",
            "rate": "210",
            "active": "1",
        }

        def write_http():
            return self.client(1).post("/administrators/settings", data=post_data).status_code

        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(write_http).result(timeout=10)

    def _grant_synthetic_case(self, uid=3, capability="view", case_id="SYNTH-CASE-1"):
        with sqlite3.connect(self.clinical_db_path) as clinical:
            clinical.execute(
                "INSERT INTO cp_access(case_id,actor_id,capability) VALUES(?,?,?)",
                (case_id, uid, capability),
            )

    def _revoke_synthetic_case(self, uid=3, capability=None):
        with sqlite3.connect(self.clinical_db_path) as clinical:
            if capability is None:
                clinical.execute("DELETE FROM cp_access WHERE actor_id=?", (uid,))
            else:
                clinical.execute(
                    "DELETE FROM cp_access WHERE actor_id=? AND capability=?",
                    (uid, capability),
                )

    def _clinical_right_exists(self, uid=3):
        return self.conn.execute(
            "SELECT 1 FROM permissions WHERE user_id=? "
            "AND section='clinical_presentations_create'", (uid,)
        ).fetchone() is not None

    def _update_user_clinical(self, actor_id, target_id=3, *, checked=False, csrf=True):
        row = self.conn.execute(
            "SELECT email,full_name,is_admin,active FROM users WHERE id=?",
            (target_id,)
        ).fetchone()
        data = {"full_name": row["full_name"], "email": row["email"],
                "active": str(row["active"])}
        if row["is_admin"]:
            data["is_admin"] = "1"
        if checked:
            data["perm_clinical_presentations_create"] = "1"
        if csrf:
            data["csrf"] = "admin-test-csrf"
        return self.client(actor_id).post(f"/admin/users/{target_id}/edit", data=data)

    def test_clinical_right_checkbox_visible_only_to_owner(self):
        owner_form = self.client(1).get("/admin/users/3/edit")
        self.assertEqual(owner_form.status_code, 200)
        self.assertIn("Клинические презентации", owner_form.text)
        self.assertIn('name="perm_clinical_presentations_create"', owner_form.text)
        self.assertIn("Создавать клинические кейсы", owner_form.text)
        system_admin = self.client(2).get("/admin/users/3/edit")
        self.assertEqual(system_admin.status_code, 200)
        self.assertNotIn('name="perm_clinical_presentations_create"', system_admin.text)

    def test_clinical_right_owner_grant_admin_cannot_forge_or_erase(self):
        self.assertFalse(self._clinical_right_exists())
        admin_attempt = self._update_user_clinical(2, checked=True)
        self.assertEqual(admin_attempt.status_code, 302)
        self.assertFalse(self._clinical_right_exists())
        owner_grant = self._update_user_clinical(1, checked=True)
        self.assertEqual(owner_grant.status_code, 302)
        self.assertTrue(self._clinical_right_exists())
        owner_form = self.client(1).get("/admin/users/3/edit").text
        self.assertIn('name="perm_clinical_presentations_create" value="1" checked', owner_form)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM audit_log "
            "WHERE target_user_id=3 AND action='clinical_create_granted'"
        ).fetchone()[0], 1)
        # Ordinary admin submits the existing form without that hidden checkbox.
        admin_edit = self._update_user_clinical(2, checked=False)
        self.assertEqual(admin_edit.status_code, 403)
        self.assertTrue(self._clinical_right_exists())
        # Even a forged checkbox cannot bypass the protected account guard.
        self.assertEqual(self._update_user_clinical(2, checked=True).status_code, 403)
        self.assertTrue(self._clinical_right_exists())
        owner_revoke = self._update_user_clinical(1, checked=False)
        self.assertEqual(owner_revoke.status_code, 302)
        self.assertFalse(self._clinical_right_exists())
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM audit_log "
            "WHERE target_user_id=3 AND action='clinical_create_revoked'"
        ).fetchone()[0], 1)

    def test_az_cp_281_01_acl_high_case_only_right_blocks_takeover(self):
        # The target has NO global create permission, only a real case ACL.
        self.assertFalse(self._clinical_right_exists(3))
        self._grant_synthetic_case(uid=3, capability="view")
        snapshot = self.snapshot()
        nonowner = self.client(2)
        url = "/admin/users/3"
        self.assertEqual(nonowner.get(url + "/edit").status_code, 403)
        for payload in (
            {"csrf": "admin-test-csrf", "full_name": "Угон",
             "email": "hijacked@example.test", "active": "1", "is_admin": "1"},
            {"csrf": "admin-test-csrf", "full_name": "Тест 3",
             "email": "viewer@example.test", "active": "1"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(nonowner.post(url + "/edit", data=payload).status_code, 403)
        reset = nonowner.post(url + "/reset-password",
                              data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 403)
        self.assertNotIn("Временный пароль", reset.get_data(as_text=True))
        self.assertEqual(self.snapshot(), snapshot)
        self.assertFalse(self._clinical_right_exists(3))

    def test_az_cp_281_01_acl_high_all_case_grants_protect_account(self):
        for capability in ("view", "edit", "export", "manage"):
            with self.subTest(capability=capability):
                self._grant_synthetic_case(capability=capability)
                self.assertEqual(self.client(2).get(
                    "/admin/users/3/edit").status_code, 403)
                self.assertEqual(self.client(2).post(
                    "/admin/users/3/reset-password",
                    data={"csrf": "admin-test-csrf"}).status_code, 403)
                self._revoke_synthetic_case(capability=capability)
        self.assertEqual(self.client(2).get("/admin/users/3/edit").status_code, 200)

    def test_az_cp_281_01_acl_high_owner_can_manage_case_only_identity(self):
        self._grant_synthetic_case(uid=3, capability="export")
        self.assertFalse(self._clinical_right_exists(3))
        owner = self.client(1)
        self.assertEqual(owner.get("/admin/users/3/edit").status_code, 200)
        edited = owner.post("/admin/users/3/edit", data={
            "csrf": "admin-test-csrf", "full_name": "Врач с кейсом",
            "email": "caseholder@example.test", "active": "1",
        })
        self.assertEqual(edited.status_code, 302)
        row = self.conn.execute("SELECT full_name,email FROM users WHERE id=3").fetchone()
        self.assertEqual(tuple(row), ("Врач с кейсом", "caseholder@example.test"))
        reset = owner.post("/admin/users/3/reset-password",
                           data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 200)
        self.assertIn("Временный пароль", reset.get_data(as_text=True))
        self.assertFalse(self._clinical_right_exists(3))

    def test_az_cp_281_01_acl_high_revocation_of_last_case_access_restores_edit(self):
        self._grant_synthetic_case(uid=3, capability="view")
        self._grant_synthetic_case(uid=3, capability="edit")
        self.assertEqual(self.client(2).get("/admin/users/3/edit").status_code, 403)
        self._revoke_synthetic_case(uid=3, capability="view")
        self.assertEqual(self.client(2).get("/admin/users/3/edit").status_code, 403)
        self._revoke_synthetic_case(uid=3, capability="edit")
        self.assertFalse(self._clinical_right_exists(3))
        self.assertEqual(self.client(2).get("/admin/users/3/edit").status_code, 200)
        change = self.client(2).post("/admin/users/3/edit", data={
            "csrf": "admin-test-csrf", "full_name": "Обычное изменение",
            "email": "viewer@example.test", "active": "1",
        })
        self.assertEqual(change.status_code, 302)
        self.assertEqual(self.client(2).post(
            "/admin/users/3/reset-password",
            data={"csrf": "admin-test-csrf"}).status_code, 200)
        self.assertEqual(self.conn.execute(
            "SELECT full_name FROM users WHERE id=3").fetchone()[0],
            "Обычное изменение")

    def test_az_cp_281_01_acl_high_missing_backend_fails_closed(self):
        snapshot = self.snapshot()
        # Missing configuration, missing file and pointing back at auth.db
        # must all deny edits/resets before touching users/audit rows.
        for value in (None, str(self.clinical_db_path.parent / "missing.db"),
                      str(core.DB_PATH)):
            with self.subTest(source=value):
                changed = {"AZBAZE_CLINICAL_CASE_DB": value} if value is not None else {}
                with patch.dict(os.environ, changed, clear=False):
                    if value is None:
                        os.environ.pop("AZBAZE_CLINICAL_CASE_DB", None)
                    self.assertEqual(self.client(2).get(
                        "/admin/users/3/edit").status_code, 403)
                    self.assertEqual(self._update_user_clinical(2).status_code, 403)
                    self.assertEqual(self.client(2).post(
                        "/admin/users/3/reset-password",
                        data={"csrf": "admin-test-csrf"}).status_code, 403)
                    self.assertEqual(self.snapshot(), snapshot)
        self.assertFalse((self.clinical_db_path.parent / "missing.db").exists())

    def test_az_cp_281_01_acl_high_untrusted_or_invalid_schema_fails_closed(self):
        snapshot = self.snapshot()
        corrupt = self.clinical_db_path.parent / "corrupt.db"
        corrupt.write_bytes(b"not-sqlite-contents")
        schema_missing = self.clinical_db_path.parent / "empty.db"
        with sqlite3.connect(schema_missing):
            pass
        for path in (corrupt, schema_missing):
            with self.subTest(path=path):
                with patch.dict(os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(path)}):
                    self.assertEqual(self.client(2).get(
                        "/admin/users/3/edit").status_code, 403)
                    self.assertEqual(self.client(2).post(
                        "/admin/users/3/reset-password",
                        data={"csrf": "admin-test-csrf"}).status_code, 403)
                    self.assertEqual(self.snapshot(), snapshot)

    def test_az_cp_281_acl_03_medium_fake_check_comment_or_string_fails_closed(self):
        # Both tables have ALL canonical columns, FK and UNIQUE/PK indexes.
        # Prior string-search check is fooled by a comment/quoted literal:
        # only enforced SQLite CHECK semantics can distinguish these.
        snapshot = self.snapshot()
        exam_check = "CHECK(exam_type IN ('functional','before_after','timeline'))"
        access_check = "CHECK(capability IN ('view','edit','export','manage'))"
        alternatives = (
            ("comment-case", "/* " + exam_check + " */",
             ", " + access_check, "case"),
            ("comment-access", ", " + exam_check,
             "/* " + access_check + " */", "access"),
            ("quoted-case", ', CHECK("' + exam_check + '" <> \'\')',
             ", " + access_check, "case"),
            ("quoted-access", ", " + exam_check,
             ', CHECK("' + access_check + '" <> \'\')', "access"),
            # These genuinely enforce a CHECK, but reject only the old
            # sentinel. One behavioral probe alone would be insufficient.
            ("tailored-case",
             ", CHECK(exam_type <> '__invalid_exam_type__') /* " + exam_check + " */",
             ", " + access_check, "case"),
            ("tailored-access", ", " + exam_check,
             ", CHECK(capability <> '__invalid_capability__') /* " + access_check + " */",
             "access"),
        )
        with sqlite3.connect(self.clinical_db_path) as canonical:
            expected_columns = {
                table: canonical.execute(
                    f'PRAGMA table_info("{table}")'
                ).fetchall()
                for table in ("cp_cases", "cp_access")
            }
            expected_fk = canonical.execute(
                'PRAGMA foreign_key_list("cp_access")'
            ).fetchall()

        for label, case_constraint, acl_constraint, weakened in alternatives:
            with self.subTest(schema=label):
                path = self.clinical_db_path.parent / (label + ".sqlite")
                cases_ddl = f"""
                    CREATE TABLE cp_cases (
                        id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
                        case_code TEXT NOT NULL, doctor_label TEXT NOT NULL,
                        exam_type TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        created_by INTEGER NOT NULL, created_at TEXT NOT NULL,
                        UNIQUE(scope_key,case_code)
                        {case_constraint}
                    );
                """
                access_ddl = f"""
                    CREATE TABLE cp_access (
                        case_id TEXT NOT NULL REFERENCES cp_cases(id),
                        actor_id INTEGER NOT NULL,
                        capability TEXT NOT NULL,
                        PRIMARY KEY(case_id,actor_id,capability)
                        {acl_constraint}
                    );
                """
                # Both fake definitions contain the previously trusted CHECK
                # text, but one is inert (comment or string literal).
                self.assertIn(exam_check, cases_ddl)
                self.assertIn(access_check, access_ddl)
                with sqlite3.connect(path) as private:
                    private.executescript(cases_ddl + access_ddl)
                    for table in ("cp_cases", "cp_access"):
                        self.assertEqual(
                            private.execute(
                                f'PRAGMA table_info("{table}")'
                            ).fetchall(), expected_columns[table],
                        )
                        unique = private.execute(
                            f'PRAGMA index_list("{table}")'
                        ).fetchall()
                        self.assertTrue(any(row[2] == 1 for row in unique))
                    self.assertEqual(private.execute(
                        'PRAGMA foreign_key_list("cp_access")'
                    ).fetchall(), expected_fk)
                    self.assertIsNone(private.execute(
                        "SELECT 1 FROM cp_access a JOIN cp_cases c "
                        "ON c.id=a.case_id WHERE a.actor_id=? LIMIT 1",
                        (3,),
                    ).fetchone())

                    # Demonstrate the supposed constraint is truly absent.
                    private.execute(
                        "INSERT INTO cp_cases("
                        "id,scope_key,case_code,doctor_label,exam_type,"
                        "created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                        ("FAKE-CASE", "az-baze", "FAKE-CASE",
                         "Synthetic clinician", "before_after", 1, "2026-01-01"),
                    )
                    if weakened == "case":
                        private.execute(
                            "INSERT INTO cp_cases("
                            "id,scope_key,case_code,doctor_label,exam_type,"
                            "created_by,created_at) VALUES(?,?,?,?,?,?,?)",
                            ("INVALID-CASE", "az-baze", "INVALID-CASE",
                             "Synthetic clinician", "__illegal_exam__", 1, "2026-01-01"),
                        )
                    else:
                        private.execute(
                            "INSERT INTO cp_access(case_id,actor_id,capability)"
                            " VALUES(?,?,?)",
                            ("FAKE-CASE", 888, "__illegal_capability__"),
                        )
                    private.commit()
                with patch.dict(
                    os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(path)}
                ):
                    admin = self.client(2)
                    url = "/admin/users/3"
                    self.assertEqual(admin.get(url + "/edit").status_code, 403)
                    self.assertEqual(admin.post(url + "/edit", data={
                        "csrf": "admin-test-csrf",
                        "full_name": "Взлом через ложный CHECK",
                        "email": "intruder@example.test",
                        "active": "1", "is_admin": "1",
                    }).status_code, 403)
                    reset = admin.post(
                        url + "/reset-password",
                        data={"csrf": "admin-test-csrf"},
                    )
                    self.assertEqual(reset.status_code, 403)
                    self.assertNotIn("Временный пароль",
                                     reset.get_data(as_text=True))
                    self.assertEqual(self.snapshot(), snapshot)

        # A true, complete case ACL source with zero grants still allows the
        # preexisting non-clinical admin user-edit workflow.
        self.assertEqual(
            self.client(2).get("/admin/users/3/edit").status_code, 200
        )
        self.assertEqual(self.snapshot(), snapshot)

    def test_az_cp_281_acl_02_medium_readable_incomplete_schema_fails_closed(self):
        # Both DBs are readable, and the old JOIN query succeeds with no rows;
        # that must NOT be interpreted as authoritative absence of case access.
        snapshot = self.snapshot()
        cases = (
            (
                "partial-case-structure.db",
                """
                CREATE TABLE cp_cases(id TEXT PRIMARY KEY,scope_key TEXT NOT NULL);
                CREATE TABLE cp_access(
                    case_id TEXT NOT NULL REFERENCES cp_cases(id),
                    actor_id INTEGER NOT NULL,
                    capability TEXT NOT NULL CHECK(
                        capability IN ('view','edit','export','manage')),
                    PRIMARY KEY(case_id,actor_id,capability)
                );
                """,
            ),
            (
                "acl-without-integrity-constraints.db",
                """
                CREATE TABLE cp_cases(
                    id TEXT PRIMARY KEY, scope_key TEXT NOT NULL,
                    case_code TEXT NOT NULL, doctor_label TEXT NOT NULL,
                    exam_type TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_by INTEGER NOT NULL, created_at TEXT NOT NULL,
                    UNIQUE(scope_key,case_code),
                    CHECK(exam_type IN ('functional','before_after','timeline'))
                );
                CREATE TABLE cp_access(
                    case_id TEXT,actor_id INTEGER,capability TEXT
                );
                """,
            ),
            (
                "case-without-unique-or-exam-check.db",
                """
                CREATE TABLE cp_cases(
                    id TEXT PRIMARY KEY,scope_key TEXT NOT NULL,
                    case_code TEXT NOT NULL,doctor_label TEXT NOT NULL,
                    exam_type TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    created_by INTEGER NOT NULL,created_at TEXT NOT NULL
                );
                CREATE TABLE cp_access(
                    case_id TEXT NOT NULL REFERENCES cp_cases(id),
                    actor_id INTEGER NOT NULL,
                    capability TEXT NOT NULL CHECK(
                        capability IN ('view','edit','export','manage')),
                    PRIMARY KEY(case_id,actor_id,capability)
                );
                """,
            ),
        )
        for filename, ddl in cases:
            with self.subTest(filename=filename):
                test_source = self.clinical_db_path.parent / filename
                with sqlite3.connect(test_source) as private:
                    private.executescript(ddl)
                    self.assertIsNone(private.execute(
                        "SELECT 1 FROM cp_access a JOIN cp_cases c "
                        "ON c.id=a.case_id WHERE a.actor_id=? LIMIT 1",
                        (3,),
                    ).fetchone())
                with patch.dict(
                    os.environ, {"AZBAZE_CLINICAL_CASE_DB": str(test_source)}
                ):
                    admin = self.client(2)
                    self.assertEqual(admin.get(
                        "/admin/users/3/edit").status_code, 403)
                    self.assertEqual(admin.post(
                        "/admin/users/3/edit", data={
                            "csrf": "admin-test-csrf",
                            "full_name": "Захват", "email": "hijacked@example.test",
                            "is_admin": "1", "active": "1",
                        }).status_code, 403)
                    reset = admin.post(
                        "/admin/users/3/reset-password",
                        data={"csrf": "admin-test-csrf"},
                    )
                    self.assertEqual(reset.status_code, 403)
                    self.assertNotIn("Временный пароль",
                                     reset.get_data(as_text=True))
                    self.assertEqual(self.snapshot(), snapshot)
        # A complete, independently created source with no grants still
        # allows ordinary nonclinical account editing.
        self.assertEqual(self.client(2).get(
            "/admin/users/3/edit").status_code, 200)
        self.assertEqual(self.snapshot(), snapshot)

    def test_az_cp_281_01_high_nonowner_cannot_take_over_clinical_account(self):
        # The owner grants a non-admin clinician clinical access.
        self.assertEqual(self._update_user_clinical(1, checked=True).status_code, 302)
        self.assertTrue(self._clinical_right_exists(3))
        previous = self.snapshot()
        url = "/admin/users/3"
        ordinary_admin = self.client(2)
        self.assertEqual(ordinary_admin.get(url + "/edit").status_code, 403)
        for payload in (
            {"csrf": "admin-test-csrf", "full_name": "Взлом",
             "email": "attacker@example.test", "active": "1", "is_admin": "1"},
            {"csrf": "admin-test-csrf", "full_name": "Тест 3",
             "email": "viewer@example.test", "active": "1"},
            {"csrf": "admin-test-csrf", "full_name": "Новая фамилия",
             "email": "viewer@example.test", "active": "1",
             "perm_clinical_presentations_create": "1"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(ordinary_admin.post(
                    url + "/edit", data=payload).status_code, 403)
        reset = ordinary_admin.post(
            url + "/reset-password", data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 403)
        self.assertNotIn("Временный пароль", reset.get_data(as_text=True))
        self.assertEqual(self.snapshot(), previous)
        self.assertEqual(self.client(1).get(url + "/edit").status_code, 200)

    def test_az_cp_281_01_high_protects_admin_with_clinical_right(self):
        self.assertEqual(self._update_user_clinical(
            1, target_id=2, checked=True).status_code, 302)
        self.assertTrue(self._clinical_right_exists(2))
        snapshot = self.snapshot()
        # A non-owner admin cannot edit even their own protected identity.
        for endpoint, data in (
            ("/edit", {"csrf": "admin-test-csrf", "full_name": "Подмена",
                       "email": "hijack@example.test", "active": "1",
                       "is_admin": "1"}),
            ("/reset-password", {"csrf": "admin-test-csrf"}),
        ):
            self.assertEqual(self.client(2).post(
                "/admin/users/2" + endpoint, data=data).status_code, 403)
        self.assertEqual(self.snapshot(), snapshot)

    def test_az_cp_281_01_high_owner_still_can_manage_clinical_identity(self):
        self.assertEqual(self._update_user_clinical(1, checked=True).status_code, 302)
        edited = self.client(1).post("/admin/users/3/edit", data={
            "csrf": "admin-test-csrf", "full_name": "Врач обновлён",
            "email": "renamed@example.test", "active": "1",
            "perm_clinical_presentations_create": "1",
        })
        self.assertEqual(edited.status_code, 302)
        self.assertTrue(self._clinical_right_exists())
        row = self.conn.execute(
            "SELECT email,full_name FROM users WHERE id=3").fetchone()
        self.assertEqual(tuple(row), ("renamed@example.test", "Врач обновлён"))
        reset = self.client(1).post(
            "/admin/users/3/reset-password", data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 200)
        self.assertIn("Временный пароль", reset.get_data(as_text=True))
        self.assertTrue(self._clinical_right_exists())
        self.assertEqual(self.conn.execute(
            "SELECT must_change_password FROM users WHERE id=3").fetchone()[0], 1)

    def test_az_cp_281_01_high_nonprivileged_user_edit_reset_survive(self):
        # Ordinary staff without clinical rights keep established admin workflow.
        url = "/admin/users/4"
        before_hash = self.conn.execute(
            "SELECT password_hash FROM users WHERE id=4").fetchone()[0]
        self.assertEqual(self.client(2).get(url + "/edit").status_code, 200)
        edited = self.client(2).post(url + "/edit", data={
            "csrf": "admin-test-csrf", "full_name": "Обычный сотрудник",
            "email": "ordinary@example.test", "active": "1",
        })
        self.assertEqual(edited.status_code, 302)
        row = self.conn.execute(
            "SELECT full_name,email FROM users WHERE id=4").fetchone()
        self.assertEqual(tuple(row), ("Обычный сотрудник", "ordinary@example.test"))
        reset = self.client(2).post(
            url + "/reset-password", data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 200)
        self.assertIn("Временный пароль", reset.get_data(as_text=True))
        new_hash = self.conn.execute(
            "SELECT password_hash FROM users WHERE id=4").fetchone()[0]
        self.assertNotEqual(before_hash, new_hash)

    def test_az_cp_281_01_high_revoke_restores_ordinary_edit(self):
        self.assertEqual(self._update_user_clinical(1, checked=True).status_code, 302)
        self.assertEqual(self._update_user_clinical(2).status_code, 403)
        self.assertEqual(self._update_user_clinical(1, checked=False).status_code, 302)
        self.assertFalse(self._clinical_right_exists())
        self.assertEqual(self.client(2).get("/admin/users/3/edit").status_code, 200)
        changed = self.client(2).post("/admin/users/3/edit", data={
            "csrf": "admin-test-csrf", "full_name": "После снятия права",
            "email": "viewer@example.test", "active": "1",
        })
        self.assertEqual(changed.status_code, 302)
        self.assertFalse(self._clinical_right_exists())
        self.assertEqual(self.conn.execute(
            "SELECT full_name FROM users WHERE id=3").fetchone()[0],
            "После снятия права")

    def test_clinical_right_csrf_and_inactive_grant_denied(self):
        self.assertEqual(self._update_user_clinical(
            1, checked=True, csrf=False).status_code, 400)
        self.assertFalse(self._clinical_right_exists())
        self.conn.execute("UPDATE users SET active=0 WHERE id=3")
        self.conn.commit()
        self.assertEqual(self._update_user_clinical(1, checked=True).status_code, 403)
        self.assertFalse(self._clinical_right_exists())
        self.assertEqual(self.conn.execute(
            "SELECT active FROM users WHERE id=3").fetchone()[0], 0)

    def test_clinical_right_not_automatically_granted_to_admin(self):
        row = self.conn.execute("SELECT * FROM users WHERE id=2").fetchone()
        self.assertTrue(row["is_admin"])
        with self.web.app_context():
            self.assertNotIn("clinical_presentations_create", core.user_permissions(row))
        self.assertFalse(self._clinical_right_exists(2))
        self.assertEqual(self._update_user_clinical(
            1, target_id=2, checked=True).status_code, 302)
        self.assertTrue(self._clinical_right_exists(2))
        self.assertEqual(self._update_user_clinical(
            1, target_id=2, checked=False).status_code, 302)
        self.assertFalse(self._clinical_right_exists(2))

    def test_access_and_permissions_explicit_for_system_admin(self):
        for uid, code in ((None, 302), (1, 200), (2, 403), (3, 200), (4, 200), (5, 200)):
            self.assertEqual(self.client(uid).get("/administrators/").status_code, code)
        self.assertIn('id="administrators"', self.client(1).get("/").text)
        self.assertIn('id="administrators"', self.client(3).get("/").text)
        self.assertNotIn('id="administrators"', self.client(2).get("/").text)
        self.assertEqual(self.post(3, "settings", full_name="Чужой", rate="100", active="1").status_code, 403)
        self.assertEqual(self.post(3, "hours", staff_id="1", work_date="2026-11-01", value="10").status_code, 403)
        self.assertEqual(self.post(4, "payroll", staff_id="1", standards="0", conversion="0", category="0", plan="0", extras="0").status_code, 403)
        self.assertEqual(self.post(5, "month", action="reopen").status_code, 403)

    def test_get_and_empty_default_do_not_write_database(self):
        before = self.snapshot()
        for tab in ("table", "payroll", "settings"):
            res = self.client(1).get(f"/administrators/?tab={tab}&month=2026-11")
            self.assertEqual(res.status_code, 200)
            self.assertIn("Администраторы", res.text)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.client(1).get("/administrators/?month=bad").status_code, 400)

    def test_default_off_hours_next_to_name_and_holiday_colors(self):
        sid = self.staff()
        res = self.client(4).get("/administrators/?month=2026-11")
        self.assertIn('class="az-total"', res.text)
        self.assertIn("Иванова А.", res.text)
        self.assertIn('name="hours_' + str(sid) + '_04"', res.text)
        self.assertNotIn('<option value="off"', res.text)
        self.assertNotIn('class="az-admin-grid select"', res.text)
        self.assertIn('id="az-hours-batch"', res.text)
        self.assertIn('action="/administrators/hours/batch"', res.text)
        self.assertIn("az-weekend", res.text)
        self.assertIn("az-holiday", res.text)
        self.assertEqual(self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="12").status_code, 303)
        row = adm.read_rows(self.conn, "2026-11")[0]
        self.assertEqual(row["minutes"], 720)
        self.assertEqual(row["days"][4], "12")
        self.assertEqual(row["hours"], "12")
        self.assertEqual(self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="off").status_code, 303)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["minutes"], 0)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM az_admin_days").fetchone()[0], 0)

    def test_az_admin_grid_all_31_days_and_short_display_preserve_full_name(self):
        sid = self.staff(name="Иванова Анна Петровна")
        page = self.client(4).get("/administrators/?month=2026-12")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Иванова А. П.", page.text)
        self.assertIn('title="Иванова Анна Петровна"', page.text)
        self.assertEqual(len(re.findall(
            r'class="az-hour-input"[^>]*name="hours_' + str(sid) + r'_\d\d"',
            page.text
        )), 31)
        self.assertIn('name="hours_' + str(sid) + '_31"', page.text)
        self.assertNotIn("<select name=\"value\"", page.text)
        self.assertNotIn("min-width:max-content", page.text)
        self.assertNotIn('горизонтальной прокруткой"', page.text)
        self.assertEqual(adm.short_staff_name("Иванов"), "Иванов")
        self.assertEqual(adm.short_staff_name("Петров-Сидоров Иван Александрович"),
                         "Петров-Сидоров И. А.")
        self.assertEqual(self.conn.execute(
            "SELECT full_name FROM az_admin_staff WHERE id=?", (sid,)
        ).fetchone()[0], "Иванова Анна Петровна")
        settings = self.client(1).get("/administrators/?tab=settings&month=2026-12")
        self.assertIn('value="Иванова Анна Петровна"', settings.text)

    def test_az_admin_batch_saved_only_on_explicit_submit_and_success_proof(self):
        first = self.staff(name="Иванова Анна Петровна")
        second = self.staff(name="Петрова Мария")
        data = self.batch_data(changes={(first, 4): "8", (first, 5): "7",
                                        (second, 24): "9"})
        before = self.snapshot()
        self.assertIn('value=""', self.client(4).get(
            "/administrators/?month=2026-11").text)
        self.assertEqual(before, self.snapshot())
        self.assertNotIn("ТАБЕЛЬ СОХРАНЁН", self.client(4).get(
            "/administrators/?month=2026-11&saved=1").text)
        result = self.save_batch(data=data)
        self.assertEqual(result.status_code, 303)
        self.assertEqual(self.snapshot().count("INSERT INTO \"az_admin_days\""), 3)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["minutes"], 900)
        self.assertEqual(sum(r["minutes"] for r in adm.read_rows(self.conn, "2026-11")),
                         1440)
        self.assertEqual(self.conn.execute(
            "SELECT version FROM az_admin_months WHERE month='2026-11'"
        ).fetchone()[0], 3)  # two staff settings + one batch save
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM az_admin_events WHERE action='hours'"
        ).fetchone()[0], 3)
        client = self.client(4)
        # Proof is tied to the same session that saved, not another login.
        response = client.post("/administrators/hours/batch",
                               data=self.batch_data())
        self.assertEqual(response.status_code, 303)
        shown = client.get(response.location)
        self.assertIn("ТАБЕЛЬ СОХРАНЁН", shown.text)
        self.assertIn("ноябрь 2026 года", shown.text)
        self.assertNotIn("ТАБЕЛЬ СОХРАНЁН", client.get(response.location).text)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM az_admin_events WHERE action='hours'"
        ).fetchone()[0], 3)  # no-op save leaves history unchanged

    def test_az_admin_batch_blank_zero_and_whole_hours(self):
        sid = self.staff()
        self.assertEqual(self.save_batch(changes={
            (sid, 1): "8", (sid, 2): "7", (sid, 3): "0", (sid, 4): ""
        }).status_code, 303)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["hours"], "15")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM az_admin_days")
                         .fetchone()[0], 2)
        self.assertEqual(self.save_batch(changes={(sid, 1): "", (sid, 2): "0"})
                         .status_code, 303)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM az_admin_days")
                         .fetchone()[0], 0)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["hours"], "0")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM az_admin_events WHERE action='hours'"
        ).fetchone()[0], 4)

    def test_az_258_01_owner_requires_only_integer_hours(self):
        """Whole hours 0..24 only; reject every fractional/minute representation."""
        self.assertIsNone(adm.parse_hours_entry(""))
        self.assertIsNone(adm.parse_hours_entry("0"))
        for hour in range(1, 25):
            with self.subTest(hour=hour):
                self.assertEqual(adm.parse_hours_entry(str(hour)), hour * 60)
        sid = self.staff()
        for invalid in ("7,5", "7.5", "1,01", "0:07", "1:01",
                        "8:20", "1.0", "0.0", "25", "99", "-1",
                        "NaN", "off", "вых", "7e0", "8,333", "1:60"):
            with self.subTest(value=invalid):
                before = self.snapshot()
                self.assertEqual(self.save_batch(changes={
                    (sid, 1): "8", (sid, 2): invalid, (sid, 3): "10"
                }).status_code, 400)
                self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM az_admin_days"
        ).fetchone()[0], 0)

    def test_az_258_01_existing_legacy_minutes_stay_unchanged_on_save(self):
        """Old hour fractions are historical DB evidence, not new input options."""
        sid = self.staff(rate="360,00")
        with self.conn:
            self.conn.executemany(
                "INSERT INTO az_admin_days(staff_id,work_date,minutes)"
                " VALUES(?,?,?)",
                [(sid, "2026-11-01", 7),
                 (sid, "2026-11-02", 61),
                 (sid, "2026-11-03", 500),
                 (sid, "2026-11-04", 30)]
            )
        rows = adm.read_rows(self.conn, "2026-11")
        self.assertEqual(rows[0]["legacy_days"], {1: 7, 2: 61, 3: 500, 4: 30})
        self.assertEqual(rows[0]["minutes"], 598)
        self.assertEqual(rows[0]["calculated"]["base"], 358800)
        page = self.client(4).get("/administrators/?month=2026-11")
        self.assertEqual(page.status_code, 200)
        self.assertIn('data-legacy-minutes="7"', page.text)
        self.assertIn('data-legacy-minutes="61"', page.text)
        self.assertIn('data-legacy-minutes="500"', page.text)
        self.assertIn('type="number" inputmode="numeric"', page.text)
        for day in range(1, 5):
            # A historical fractional cell has no fractional value that the
            # user would need to type into the new integer-only form.
            name = f'hours_{sid}_{day:02d}'
            self.assertRegex(page.text, rf'name="{name}"[^>]+value=""')
        old_state = adm.month_state(self.conn, "2026-11")
        before = self.snapshot()
        self.assertEqual(self.save_batch(data=self.batch_data()).status_code, 303)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(adm.month_state(self.conn, "2026-11"), old_state)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["calculated"]["base"],
                         358800)
        # New whole-hour input on a different day must not rewrite old rows.
        self.assertEqual(self.save_batch(changes={(sid, 5): "8"}).status_code, 303)
        data = list(self.conn.execute(
            "SELECT work_date, minutes FROM az_admin_days "
            "WHERE staff_id=? ORDER BY work_date", (sid,)
        ))
        self.assertEqual([r["minutes"] for r in data],
                         [7, 61, 500, 30, 480])
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["calculated"]["base"],
                         646800)

    def test_az_258_01_legacy_fractions_only_replaced_by_explicit_integer(self):
        sid = self.staff(rate="300,00")
        with self.conn:
            self.conn.executemany(
                "INSERT INTO az_admin_days(staff_id,work_date,minutes)"
                " VALUES(?,?,?)",
                [(sid, "2026-11-01", 7),
                 (sid, "2026-11-02", 61)]
            )
        self.assertEqual(self.save_batch(changes={(sid, 1): "8"}).status_code, 303)
        self.assertEqual([r[0] for r in self.conn.execute(
            "SELECT minutes FROM az_admin_days ORDER BY work_date"
        )], [480, 61])
        self.assertEqual(self.save_batch(changes={(sid, 2): "0"}).status_code, 303)
        self.assertEqual([r[0] for r in self.conn.execute(
            "SELECT minutes FROM az_admin_days ORDER BY work_date"
        )], [480])
        for r in self.conn.execute("SELECT minutes FROM az_admin_days"):
            self.assertEqual(r[0] % 60, 0)

    def test_az_258_02_single_day_rejects_fractional_and_invalid_values_without_writes(self):
        """Real legacy Flask POST must enforce the same new-hour invariant as batch."""
        sid = self.staff(rate="360,00")
        with self.conn:
            self.conn.executemany(
                "INSERT INTO az_admin_days(staff_id,work_date,minutes) VALUES(?,?,?)",
                [(sid, "2026-11-01", 7), (sid, "2026-11-02", 61),
                 (sid, "2026-11-03", 500), (sid, "2026-11-04", 30)]
            )
        before = self.snapshot()
        original_model = adm.model(self.conn, "2026-11")
        # Try to replace historical evidence AND create an entirely new row.
        for day in (1, 5):
            for invalid in ("7,5", "8,25", "0,5", "7.5", "8.25", "0.5",
                            "8:20", "0:07", "8.0", "0.0", "7e0", "25", "-1",
                            "NaN", "Infinity", "вых", "", " "):
                with self.subTest(day=day, value=invalid):
                    self.assertEqual(self.post(
                        4, "hours", staff_id=str(sid),
                        work_date=f"2026-11-{day:02d}", value=invalid
                    ).status_code, 400)
                    self.assertEqual(self.snapshot(), before)
                    self.assertEqual(adm.model(self.conn, "2026-11"), original_model)
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-01"
        ).status_code, 400)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(original_model[1][0]["calculated"]["base"], 358800)

    def test_az_258_02_single_day_integer_and_off_compatibility_preserve_history(self):
        sid = self.staff(rate="360,00")
        with self.conn:
            self.conn.executemany(
                "INSERT INTO az_admin_days(staff_id,work_date,minutes) VALUES(?,?,?)",
                [(sid, "2026-11-01", 7), (sid, "2026-11-02", 61),
                 (sid, "2026-11-03", 500), (sid, "2026-11-04", 30)]
            )
        def saved():
            return [(row["work_date"], row["minutes"]) for row in self.conn.execute(
                "SELECT work_date,minutes FROM az_admin_days WHERE staff_id=? ORDER BY work_date",
                (sid,)
            )]
        def events():
            return [tuple(row) for row in self.conn.execute(
                "SELECT * FROM az_admin_events ORDER BY id"
            )]
        old_days = saved()
        old_events = events()
        old_version = adm.month_state(self.conn, "2026-11")["version"]
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-05", value="8"
        ).status_code, 303)
        self.assertEqual(saved(), old_days + [("2026-11-05", 480)])
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["calculated"]["base"],
                         646800)
        self.assertEqual(events()[:-1], old_events)
        self.assertEqual(adm.month_state(self.conn, "2026-11")["version"], old_version + 1)
        after = self.snapshot()
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-05", value="8"
        ).status_code, 303)
        self.assertEqual(self.snapshot(), after)
        # Both explicit deletion forms remain safe; neither can affect other days.
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-05", value="off"
        ).status_code, 303)
        self.assertEqual(saved(), old_days)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["calculated"]["base"],
                         358800)
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-01", value="24"
        ).status_code, 303)
        self.assertEqual(saved(), [("2026-11-01", 1440)] + old_days[1:])
        self.assertEqual(self.post(
            4, "hours", staff_id=str(sid), work_date="2026-11-01", value="0"
        ).status_code, 303)
        self.assertEqual(saved(), old_days[1:])
        self.assertEqual(events()[:-4], old_events)
        self.assertEqual(adm.month_state(self.conn, "2026-11")["version"], old_version + 4)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["calculated"]["base"],
                         354600)
        # No-op batch after legacy writes must not erase the historical remainder.
        after = self.snapshot()
        self.assertEqual(self.save_batch().status_code, 303)
        self.assertEqual(self.snapshot(), after)

    def test_az_admin_batch_atomic_rejects_invalid_extra_missing_or_duplicate(self):
        sid = self.staff()
        for value in ("-1", "25", "8.333", "NaN", "off", "вых", "foo"):
            with self.subTest(value=value):
                saved = self.snapshot()
                result = self.save_batch(changes={(sid, 5): value})
                self.assertEqual(result.status_code, 400)
                self.assertEqual(self.snapshot(), saved)
        base = self.batch_data(changes={(sid, 2): "8", (sid, 3): "9"})
        for mutation in ("missing", "extra", "duplicate", "csrf"):
            with self.subTest(mutation=mutation):
                supplied = dict(base)
                if mutation == "missing":
                    del supplied[f"hours_{sid}_30"]
                if mutation == "extra":
                    supplied["hours_999_04"] = "8"
                if mutation == "duplicate":
                    supplied[f"hours_{sid}_02"] = ["8", "11"]
                if mutation == "csrf":
                    supplied["csrf"] = "wrong-token"
                saved = self.snapshot()
                self.assertEqual(self.save_batch(data=supplied).status_code, 400)
                self.assertEqual(self.snapshot(), saved)

    def test_az_admin_batch_version_and_inherited_rate_guard(self):
        sid = self.staff()
        old = self.batch_data(changes={(sid, 2): "11"})
        self.assertEqual(self.post(1, "settings", staff_id=str(sid),
                                   full_name="Иванова Анна", rate="210,00",
                                   active="1").status_code, 303)
        before = self.snapshot()
        self.assertEqual(self.save_batch(data=old).status_code, 409)
        self.assertEqual(self.snapshot(), before)
        current = self.batch_data(changes={(sid, 2): "11"})
        self.assertEqual(self.save_batch(data=current).status_code, 303)
        self.assertEqual(self.conn.execute(
            "SELECT minutes FROM az_admin_days WHERE staff_id=? "
            "AND work_date='2026-11-02'", (sid,)
        ).fetchone()[0], 660)
        self.assertEqual(self.save_batch(data=current).status_code, 409)
        self.assertEqual(self.client(3).post(
            "/administrators/hours/batch", data=self.batch_data()).status_code,403)

    def test_az_admin_batch_closed_month_and_next_month_bounds(self):
        sid = self.staff()
        dec = self.batch_data(month="2026-12", changes={(sid, 31): "12"})
        self.assertEqual(self.save_batch(month="2026-12", data=dec).status_code,303)
        self.assertIn('name="hours_' + str(sid) + '_31"',
                      self.client(4).get("/administrators/?month=2026-12").text)
        self.assertEqual(self.post(5, "month", month="2026-12",
                                   action="close").status_code, 303)
        before = self.snapshot()
        blocked = self.batch_data(month="2026-12")
        blocked["version"] = str(adm.month_state(self.conn, "2026-12")["version"])
        self.assertEqual(self.save_batch(month="2026-12", data=blocked).status_code, 409)
        self.assertEqual(self.snapshot(), before)
        closed = self.client(4).get("/administrators/?month=2026-12").text
        self.assertNotIn('id="az-hours-batch"', closed)
        self.assertNotIn('class="az-hour-input"', closed)
        self.assertIn("12", closed)

    def test_az_admin_settings_history_readonly_all_actions_and_pagination(self):
        sid = self.staff()
        self.save_batch(changes={(sid, 4): "8", (sid, 5): "9"})
        self.post(5, "payroll", staff_id=str(sid),
                  standards="1800", conversion="900", category="200",
                  plan="300", extras="100")
        self.post(1, "settings", staff_id=str(sid),
                  full_name="Иванова Анна", rate="220", active="1")
        self.post(5, "month", action="close")
        self.post(1, "month", action="reopen")
        before = self.snapshot()
        view = self.client(3).get("/administrators/?tab=settings&month=2026-11")
        self.assertEqual(view.status_code, 200)
        for value in ("Журнал изменений", '<td class="az-history-month">2026-11</td>', "Иванова А.",
                      "Ставка:", "Стандарты:", "Месяц закрыт",
                      "Месяц повторно открыт", "04 число:"):
            self.assertIn(value, view.text)
        self.assertEqual(self.snapshot(), before)
        # Read-only paginated history, no hidden mutations.
        with self.conn:
            self.conn.executemany(
                "INSERT INTO az_admin_events(actor_id,month,staff_id,action,"
                "before_json,after_json,created_at) VALUES(1,?,?,'hours',?,?,?)",
                [("2026-10", sid, '{"date":"2026-10-01","minutes":null}',
                  '{"date":"2026-10-01","minutes":60}', "2026-11-24T10:00:00+07:00")]
                * 104,
            )
        first = self.client(3).get("/administrators/?tab=settings&history_page=1")
        nextpage = self.client(3).get("/administrators/?tab=settings&history_page=2")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(nextpage.status_code, 200)
        self.assertIn("Страница 1 из 2", first.text)
        self.assertIn("Страница 2 из 2", nextpage.text)
        self.assertEqual(self.client(3).get("/administrators/?tab=settings&history_page=abc").status_code,400)

    def test_payroll_formula_and_individual_months(self):
        sid = self.staff()
        self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="12")
        self.assertEqual(self.post(5, "payroll", staff_id=str(sid), standards="1800,00",
                                   conversion="900", category="200", plan="300", extras="100").status_code, 303)
        row = adm.read_rows(self.conn, "2026-11")[0]
        self.assertEqual(row["calculated"],
                         dict(base=240000, standards=12000, conversion=6000,
                              category=20000, plan=30000, extras=10000))
        self.assertEqual(row["total"], 318000)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["bonus"]["standards"], 0)
        html = self.client(1).get("/administrators/?tab=payroll&month=2026-11").text
        self.assertIn("3 180,00", html)
        self.assertIn("Фонд оплаты труда административного штата", html)

    def test_close_reopen_and_preserve_historical_snapshot(self):
        sid = self.staff()
        self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="12")
        self.post(5, "payroll", staff_id=str(sid), standards="1800", conversion="900",
                  category="200", plan="300", extras="100")
        self.assertEqual(self.post(5, "month", action="close").status_code, 303)
        closed_state, closed_rows = adm.model(self.conn, "2026-11")
        self.assertEqual(closed_state["closed"], 1)
        self.assertEqual(closed_rows[0]["total"], 318000)
        before = self.snapshot()
        self.assertEqual(self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="8").status_code, 409)
        self.assertEqual(self.post(5, "payroll", staff_id=str(sid), standards="0", conversion="0",
                                   category="0", plan="0", extras="0").status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.client(1).post("/administrators/settings", data=dict(
            csrf="admin-test-csrf", month="2026-12",
            version=str(adm.month_state(self.conn, "2026-12")["version"]),
            view_revision=adm.month_view_revision(self.conn, "2026-12"),
            staff_id=str(sid), full_name="Иванова Анна",
            rate="250,00", active="1",
        )).status_code, 303)
        self.assertEqual(adm.model(self.conn, "2026-11")[1][0]["total"], 318000)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["rate"], 25000)
        self.assertEqual(self.post(1, "month", action="reopen").status_code, 303)
        self.assertEqual(adm.month_state(self.conn, "2026-11")["closed"], 0)
        self.assertEqual(self.post(4, "hours", staff_id=str(sid), work_date="2026-11-04", value="8").status_code, 303)
        events = [r[0] for r in self.conn.execute("SELECT action FROM az_admin_events ORDER BY id")]
        self.assertIn("month_closed", events)
        self.assertIn("month_reopened", events)

    def test_csrf_invalid_hours_and_tamper_do_not_write(self):
        sid = self.staff()
        before = self.snapshot()
        self.assertEqual(self.client(1).post("/administrators/hours", data=dict(
            csrf="wrong", month="2026-11", staff_id=sid, work_date="2026-11-04", value="8",
        )).status_code, 400)
        for value in ("", "-1", "25", "foo", "8.333"):
            self.assertEqual(self.post(4, "hours", staff_id=str(sid),
                                       work_date="2026-11-04", value=value).status_code, 400)
        self.assertEqual(self.post(4, "hours", staff_id=str(sid),
                                   work_date="2026-12-04", value="8").status_code, 400)
        self.assertEqual(self.snapshot(), before)

    def test_inactive_retains_history_and_settings_can_reactivate(self):
        sid = self.staff()
        self.post(4, "hours", staff_id=str(sid), work_date="2026-11-03", value="10")
        response = self.post(1, "settings", staff_id=str(sid),
                             full_name="Иванова Анна", rate="200", active="0")
        self.assertEqual(response.status_code, 303)
        self.assertIn("Неактивен", self.client(1).get("/administrators/?month=2026-11").text)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["minutes"], 600)
        self.assertEqual(self.post(1, "settings", staff_id=str(sid),
                                   full_name="Иванова Анна", rate="200", active="1").status_code, 303)
        self.assertTrue(adm.read_rows(self.conn, "2026-11")[0]["active"])

    def test_schema_is_isolated_and_idempotent(self):
        self.staff()
        before=self.snapshot()
        adm.init_schema(self.conn)
        self.assertEqual(before,self.snapshot())
        tables={r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(set(adm.TABLES).issubset(tables))
        self.assertEqual(adm.month_shift("2026-12", 1), "2027-01")
        self.assertEqual(adm.month_shift("2027-01", -1), "2026-12")



    def test_az_252_01_stale_month_form_cannot_erase_premiums_or_close(self):
        sid = self.staff()
        stale = adm.month_state(self.conn, "2026-11")["version"]
        self.assertEqual(
            self.post(5, "payroll", staff_id=str(sid), version=stale,
                      standards="1800", conversion="0", category="0", plan="0", extras="0").status_code,
            303,
        )
        self.assertEqual(adm.month_state(self.conn, "2026-11")["version"], stale + 1)
        after_first = self.snapshot()
        self.assertEqual(
            self.post(5, "payroll", staff_id=str(sid), version=stale,
                      standards="0", conversion="0", category="500", plan="0", extras="0").status_code,
            409,
        )
        self.assertEqual(self.snapshot(), after_first)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["bonus"]["standards"], 180000)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["bonus"]["category"], 0)
        self.assertEqual(self.post(5, "month", action="close", version=stale).status_code, 409)
        self.assertEqual(self.snapshot(), after_first)
        refreshed = adm.month_state(self.conn, "2026-11")["version"]
        self.assertEqual(self.post(5, "month", action="close", version=refreshed).status_code, 303)
        closed_version = adm.month_state(self.conn, "2026-11")["version"]
        self.assertEqual(closed_version, refreshed + 1)
        self.assertEqual(self.post(1, "month", action="reopen", version=refreshed).status_code, 409)
        self.assertTrue(adm.month_state(self.conn, "2026-11")["closed"])
        self.assertEqual(self.post(1, "month", action="reopen", version=closed_version).status_code, 303)

    def test_az_252_01_old_hours_and_settings_forms_are_rejected(self):
        sid = self.staff()
        stale = adm.month_state(self.conn, "2026-11")["version"]
        self.assertEqual(
            self.post(4, "hours", staff_id=str(sid), work_date="2026-11-03",
                      value="12", version=stale).status_code, 303
        )
        saved = self.snapshot()
        self.assertEqual(
            self.post(4, "hours", staff_id=str(sid), work_date="2026-11-03",
                      value="8", version=stale).status_code, 409
        )
        self.assertEqual(
            self.post(1, "settings", staff_id=str(sid), full_name="Другое ФИО",
                      rate="250", active="1", version=stale).status_code, 409
        )
        self.assertEqual(self.snapshot(), saved)
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["minutes"], 720)

    def test_az_252_02_reopen_grant_protects_account_edit_and_password_reset(self):
        self.conn.execute("INSERT INTO permissions(user_id,section) VALUES(?,?)",
                          (5, "admins_reopen"))
        self.conn.commit()
        before = self.snapshot()
        url = "/admin/users/5"
        non_owner = self.client(2)
        self.assertEqual(non_owner.get(url + "/edit").status_code, 403)
        self.assertEqual(non_owner.post(url + "/edit", data={
            "csrf": "admin-test-csrf", "full_name": "Взлом",
            "email": "attacker@example.test", "active": "1", "is_admin": "1"
        }).status_code, 403)
        reset = non_owner.post(url + "/reset-password", data={"csrf": "admin-test-csrf"})
        self.assertEqual(reset.status_code, 403)
        self.assertNotIn("Временный пароль", reset.get_data(as_text=True))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.client(1).get(url + "/edit").status_code, 200)
        owner_reset = self.client(1).post(url + "/reset-password",
                                          data={"csrf": "admin-test-csrf"})
        self.assertEqual(owner_reset.status_code, 200)
        self.assertIn("Временный пароль", owner_reset.get_data(as_text=True))

    def test_az_252_03_past_rate_change_preserves_future_inactive_month(self):
        sid = self.staff(rate="200")
        self.assertEqual(self.post(1, "settings", month="2026-12", staff_id=str(sid),
                                   full_name="Иванова Анна", rate="200", active="0").status_code, 303)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["active"], False)
        self.assertEqual(self.post(1, "settings", month="2026-11", staff_id=str(sid),
                                   full_name="Иванова Анна", rate="210", active="1").status_code, 303)
        self.assertEqual(self.conn.execute(
            "SELECT inactive_month FROM az_admin_staff WHERE id=?", (sid,)).fetchone()[0],
            "2026-12")
        self.assertTrue(adm.read_rows(self.conn, "2026-11")[0]["active"])
        self.assertFalse(adm.read_rows(self.conn, "2026-12")[0]["active"])
        self.assertEqual(adm.read_rows(self.conn, "2026-11")[0]["rate"], 21000)

    def test_az_252_01_missing_or_invalid_version_fails_closed(self):
        sid = self.staff()
        before = self.snapshot()
        for version in ("", "-1", "abc", "9999999999999999999999"):
            self.assertEqual(self.post(5, "payroll", staff_id=str(sid),
                standards="1800", conversion="0", category="0", plan="0",
                extras="0", version=version).status_code, 400)
        raw = self.client(5).post("/administrators/month", data={
            "csrf": "admin-test-csrf", "month": "2026-11", "action": "close"})
        self.assertEqual(raw.status_code, 400)
        self.assertEqual(self.snapshot(), before)



    def test_az_252_01_cross_month_old_december_settings_cannot_restore_november_rate(self):
        """Review reproduction: December 200 RUB form, November 200→210, stale December POST."""
        sid = self.staff(rate="200")
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
        ).status_code, 303)
        dec_state = adm.month_state(self.conn, "2026-12")
        dec_version = dec_state["version"]
        stale_revision = adm.month_view_revision(self.conn, "2026-12")
        old_form = self.client(1).get("/administrators/?tab=settings&month=2026-12")
        self.assertEqual(old_form.status_code, 200)
        self.assertIn('name="view_revision" value="' + stale_revision + '"', old_form.text)
        self.assertIn('name="rate"', old_form.text)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["rate"], 20000)

        self.assertEqual(self.post(
            1, "settings", month="2026-11", staff_id=str(sid),
            full_name="Иванова Анна", rate="210", active="1",
        ).status_code, 303)
        self.assertEqual(adm.month_state(self.conn, "2026-12")["version"], dec_version)
        self.assertNotEqual(adm.month_view_revision(self.conn, "2026-12"), stale_revision)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["rate"], 21000)
        before = self.snapshot()

        stale = self.post(
            1, "settings", month="2026-12", staff_id=str(sid),
            full_name="Иванова Анна", rate="200", active="1",
            version=dec_version, view_revision=stale_revision,
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["rate"], 21000)
        self.assertEqual(adm.month_state(self.conn, "2026-12")["version"], dec_version)
        refreshed = self.client(1).get("/administrators/?tab=settings&month=2026-12")
        self.assertIn('value="210,00"', refreshed.text)
        self.assertEqual(self.post(
            1, "settings", month="2026-12", staff_id=str(sid),
            full_name="Иванова Анна", rate="210", active="1",
        ).status_code, 303)

    def test_az_252_01_cross_month_stale_december_close_must_not_approve_2100_after_seeing_2000(self):
        """Review reproduction: old 2,000 RUB close form must reject after inherited rate becomes 2,100."""
        sid = self.staff(rate="200")
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
        ).status_code, 303)
        old_version = adm.month_state(self.conn, "2026-12")["version"]
        old_revision = adm.month_view_revision(self.conn, "2026-12")
        old_form = self.client(5).get("/administrators/?tab=payroll&month=2026-12")
        self.assertIn("2 000,00", old_form.text)
        self.assertIn('name="view_revision" value="' + old_revision + '"', old_form.text)

        self.assertEqual(self.post(
            1, "settings", month="2026-11", staff_id=str(sid),
            full_name="Иванова Анна", rate="210", active="1",
        ).status_code, 303)
        self.assertEqual(adm.month_state(self.conn, "2026-12")["version"], old_version)
        self.assertNotEqual(adm.month_view_revision(self.conn, "2026-12"), old_revision)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["total"], 210000)
        before = self.snapshot()

        stale_close = self.post(
            5, "month", month="2026-12", action="close",
            version=old_version, view_revision=old_revision,
        )
        self.assertEqual(stale_close.status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(adm.month_state(self.conn, "2026-12")["closed"])

        fresh = self.client(5).get("/administrators/?tab=payroll&month=2026-12")
        self.assertIn("2 100,00", fresh.text)
        self.assertEqual(self.post(
            5, "month", month="2026-12", action="close",
        ).status_code, 303)
        state, rows = adm.model(self.conn, "2026-12")
        self.assertEqual(state["closed"], 1)
        self.assertEqual(rows[0]["total"], 210000)

    def test_az_252_01_cross_month_revision_guards_hours_and_payroll_too(self):
        sid = self.staff(rate="200")
        dec_version = adm.month_state(self.conn, "2026-12")["version"]
        dec_revision = adm.month_view_revision(self.conn, "2026-12")
        self.assertEqual(self.post(
            1, "settings", month="2026-11", staff_id=str(sid),
            full_name="Иванова Анна", rate="210", active="1",
        ).status_code, 303)
        before = self.snapshot()
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
            version=dec_version, view_revision=dec_revision,
        ).status_code, 409)
        self.assertEqual(self.post(
            5, "payroll", month="2026-12", staff_id=str(sid),
            standards="1800", conversion="0", category="0", plan="0", extras="0",
            version=dec_version, view_revision=dec_revision,
        ).status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
        ).status_code, 303)



    def test_az_252_01_consistent_html_and_token_when_rate_changes_at_token_boundary(self):
        """HTTP concurrency: page still says 2000; POST may not close refreshed 2100."""
        sid = self.staff(rate="200")
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
        ).status_code, 303)
        self.assertEqual(self.conn.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        old_version = adm.month_state(self.conn, "2026-12")["version"]
        old_revision = adm.month_view_revision(self.conn, "2026-12")
        original = adm.month_view_revision_from_model
        switched = []

        def concurrent_update_between_model_and_token(month, state, rows):
            if month == "2026-12" and not switched:
                self.assertEqual(rows[0]["total"], 200000)
                switched.append(True)
                # Separate authenticated HTTP request during the reader's GET.
                self.assertEqual(self.independent_http_rate_update(sid), 303)
            return original(month, state, rows)

        with patch.object(adm, "month_view_revision_from_model",
                          side_effect=concurrent_update_between_model_and_token):
            page = self.client(5).get("/administrators/?tab=payroll&month=2026-12")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(switched), 1)
        self.assertIn("2 000,00", page.text)
        match = re.search(r'name="view_revision" value="([0-9a-f]{64})"', page.text)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), old_revision)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["total"], 210000)
        self.assertNotEqual(adm.month_view_revision(self.conn, "2026-12"), old_revision)
        before = self.snapshot()
        result = self.post(
            5, "month", month="2026-12", action="close",
            version=old_version, view_revision=match.group(1),
        )
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(adm.month_state(self.conn, "2026-12")["closed"])
        refreshed = self.client(5).get("/administrators/?tab=payroll&month=2026-12")
        self.assertIn("2 100,00", refreshed.text)

    def test_az_252_01_reads_page_model_on_one_sqlite_snapshot(self):
        """WAL writer commits after the first GET SELECT, before read_rows SELECTs."""
        sid = self.staff(rate="200")
        self.assertEqual(self.post(
            4, "hours", month="2026-12", staff_id=str(sid),
            work_date="2026-12-03", value="10",
        ).status_code, 303)
        self.assertEqual(self.conn.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        old_revision = adm.month_view_revision(self.conn, "2026-12")
        old_version = adm.month_state(self.conn, "2026-12")["version"]
        original_rows = adm.read_rows
        switched = []

        def update_after_first_select(conn, month):
            if month == "2026-12" and not switched:
                switched.append(True)
                self.assertEqual(self.independent_http_rate_update(sid), 303)
            return original_rows(conn, month)

        with patch.object(adm, "read_rows", side_effect=update_after_first_select):
            page = self.client(5).get("/administrators/?tab=payroll&month=2026-12")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(switched), 1)
        self.assertIn("2 000,00", page.text)
        match = re.search(r'name="view_revision" value="([0-9a-f]{64})"', page.text)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), old_revision)
        self.assertEqual(adm.read_rows(self.conn, "2026-12")[0]["total"], 210000)
        before = self.snapshot()
        self.assertEqual(self.post(
            5, "month", month="2026-12", action="close",
            version=old_version, view_revision=old_revision,
        ).status_code, 409)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(adm.month_state(self.conn, "2026-12")["closed"])


if __name__ == "__main__":
    unittest.main()
