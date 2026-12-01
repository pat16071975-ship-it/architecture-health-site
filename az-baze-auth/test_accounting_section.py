import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('AZBAZE_SECRET_KEY', 'local-test-only')
import app as m
import section_navigation as nav


class AccountingSectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for key, value in [('DB_PATH', root/'auth.db'), ('SITE_ROOT', root)]:
            patcher = patch.object(m, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        (root/'index.html').write_text((Path(__file__).parents[1]/'az-baze/index.html').read_text())
        m.init_db_file(m.DB_PATH)
        # Shared isolated source for dependent credentials/accounting suites.
        # This is the real cp_cases/cp_access identity shape, with NO grants.
        clinical_path = root / 'clinical-case-acl.db'
        with sqlite3.connect(clinical_path) as clinical:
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
                CREATE TABLE cp_access(
                    case_id TEXT NOT NULL REFERENCES cp_cases(id),
                    actor_id INTEGER NOT NULL,
                    capability TEXT NOT NULL CHECK(
                        capability IN ('view','edit','export','manage')),
                    PRIMARY KEY(case_id,actor_id,capability)
                );
            """)
        source_patcher = patch.dict(
            os.environ, {'AZBAZE_CLINICAL_CASE_DB': str(clinical_path)})
        source_patcher.start()
        self.addCleanup(source_patcher.stop)
        with sqlite3.connect(m.DB_PATH) as c:
            for uid, admin in [(1,1),(2,0),(3,0)]:
                c.execute('INSERT INTO users(id,email,full_name,password_hash,is_admin,active,must_change_password,created_at,updated_at) VALUES(?,?,?,?,?,1,0,?,?)', (uid,f'{uid}@example.test','User','x',admin,'t','t'))
            c.executemany('INSERT INTO permissions(user_id,section) VALUES(?,?)',[(2,'accounting'),(3,'reports')])
        self.web = m.create_app()
        self.web.config['TESTING'] = True

    def client(self, uid=None):
        client = self.web.test_client()
        if uid:
            with client.session_transaction() as session: session['user_id']=uid
        return client

    def test_menu_and_routes_require_accounting_access(self):
        paths = ['/accounting/', '/accounting/ztl/', '/accounting/medical-supplies/', '/accounting/bookkeeping/']
        for uid in (1,2):
            client=self.client(uid)
            self.assertIn('id="accounting"', client.get('/').get_data(as_text=True))
            for path in paths: self.assertEqual(client.get(path).status_code,200)
        denied=self.client(3)
        self.assertNotIn('id="accounting"',denied.get('/').get_data(as_text=True))
        for path in paths:
            self.assertEqual(denied.get(path).status_code,403)
            self.assertEqual(self.client().get(path).status_code,302)
        self.assertEqual(self.client(2).get('/accounting/unknown/').status_code,404)

    def test_three_sections_empty_states_and_no_writes(self):
        client=self.client(2)
        before=m.DB_PATH.read_bytes()
        hub=client.get('/accounting/').get_data(as_text=True)
        rendered_hub = nav.inject_navigation(hub, '/accounting/')
        self.assertIn('aria-current="page">УЧЕТ</span>', rendered_hub)
        self.assertEqual(rendered_hub.count('href="/">На главную</a>'), 1)
        self.assertNotIn('accounting-nav', rendered_hub)
        self.assertEqual(nav.render_navigation('/reports/').replace('Отчёты', 'УЧЕТ'), nav.render_navigation('/accounting/'))
        self.assertEqual(nav.render_navigation('/reports/dashboard.html').replace('Отчёты', 'УЧЕТ').replace('/reports/', '/accounting/'), nav.render_navigation('/accounting/ztl/'))
        for slug,label in m.ACCOUNTING_SECTIONS.items():
            self.assertIn(f'/accounting/{slug}/',hub)
            self.assertIn(label,hub)
            page=client.get(f'/accounting/{slug}/').get_data(as_text=True)
            if slug=='ztl':
                self.assertIn('aria-label="Разделы ЗТЛ"',page)
                self.assertNotIn('<table',page)
            else:
                self.assertIn('Данные пока не добавлены.',page)
            rendered = nav.inject_navigation(page, f'/accounting/{slug}/')
            self.assertIn('href="/accounting/">УЧЕТ</a>', rendered)
            self.assertEqual(rendered.count('aria-label="Навигация по разделу"'), 1)
            self.assertEqual(rendered.count('href="/">На главную</a>'), 1)
            self.assertNotIn('accounting-nav', rendered)
            self.assertEqual(nav.inject_navigation(rendered, f'/accounting/{slug}/'), rendered)
        self.assertEqual(m.DB_PATH.read_bytes(),before)
        self.assertIn(('accounting','УЧЕТ'),m.SECTIONS)
        self.assertEqual(client.get('/reports/').status_code,403)
