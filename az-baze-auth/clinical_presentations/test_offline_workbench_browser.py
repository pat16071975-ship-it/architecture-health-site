"""Synthetic browser integration tests for standalone SOURCE-ONLY clinical workbench.

Chromium and Playwright installed only in CI. No clinical media or production data.
"""
from __future__ import annotations

from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile

from PIL import Image

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@contextmanager
def server_for(folder: Path):
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(folder)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}/clinical_workbench.html'
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


class OfflineWorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest('Playwright unavailable; CI must install it')
        cls.root = Path(__file__).parent
        cls.bundle = cls.root / '_workbench_dist'
        cls.file = cls.bundle / 'clinical_workbench.html'
        if not cls.file.exists():
            raise RuntimeError('STOP: call package() with official logo before tests')

    def test_case_dates_upload_revisions_30_jpeg_and_history(self):
        with server_for(self.bundle) as url, sync_playwright() as pw:
            executable = os.getenv('CHROMIUM_PATH')
            launch_options = dict(headless=True, args=['--no-sandbox'])
            if executable:
                launch_options['executable_path'] = executable
            browser = pw.chromium.launch(**launch_options)
            try:
                page = browser.new_page(accept_downloads=True, viewport={'width': 1440, 'height': 960})
                errors = []
                network_leaks = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('request', lambda req: network_leaks.append(req.url) if not req.url.startswith('http://127.0.0.1:') else None)
                page.goto(url, wait_until='domcontentloaded')
                page.wait_for_function("document.getElementById('slideNav').children.length===30")
                self.assertEqual(page.locator('#slideNav button').count(), 30)
                self.assertEqual(page.locator('#slideInfo').inner_text().split(' · ')[0], '3 фото')
                page.locator('#demoButton').click()
                page.wait_for_function("document.getElementById('assetCounter').textContent!=='0 загрузок'")
                self.assertEqual(page.locator('#beforeDate').input_value(), '2026-01-15')
                self.assertEqual(page.locator('#afterDate').input_value(), '2026-11-15')
                initial_uploads = page.locator('#timeline tr').count()
                self.assertGreater(initial_uploads, 25)
                page.locator('#slideNav button:nth-child(6)').click()
                self.assertIn('6 фото', page.locator('#slideInfo').inner_text())
                page.screenshot(path=str(self.bundle / 'workbench-screen.png'), full_page=True)
                page.locator('#slideCanvas').screenshot(path=str(self.bundle / 'slide-06.png'))

                # Real JPEG/PNG upload UI exercised using synthetic bytes only.
                sample = Image.new('RGB', (160, 200), '#dfe9f3')
                mem = io.BytesIO(); sample.save(mem, 'PNG')
                page.locator('#uploadDate').select_option('2026-11-15')
                page.locator('#uploadSlide').select_option('6')
                page.locator('#uploadShape').select_option('1')
                page.locator('#mediaInput').set_input_files({'name':'synthetic.png','mimeType':'image/png','buffer':mem.getvalue()})
                page.locator('#uploadButton').click()
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Сохранено 1 новых материалов')")
                self.assertGreater(page.locator('#timeline tr').count(), initial_uploads)
                self.assertIn('№ 2', page.locator('#timeline').inner_text())

                # Auto alignment is a suggestion, not an asserted clinical match.
                page.locator('#autoAlign').click()
                page.wait_for_timeout(200)
                page.locator('#approveAlign').click()

                with page.expect_download(timeout=120_000) as event:
                    page.locator('#buildAll').click()
                saved = self.bundle / 'v1.zip'; event.value.save_as(str(saved))
                with zipfile.ZipFile(saved) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(len(z.namelist()), 31)
                    self.assertEqual(len([s for s in z.namelist() if s.endswith('.jpg')]), 30)
                    manifest = json.loads(z.read('manifest.json'))
                    self.assertEqual(manifest['count'], 30)
                    self.assertEqual(manifest['dates'], ['2026-01-15','2026-11-15'])
                    with Image.open(io.BytesIO(z.read('06-comparison.jpg'))) as slide:
                        self.assertEqual(slide.size, (1920,1080))

                page.locator('#newDate').fill('2026-12-01')
                page.locator('#addDate').click()
                page.wait_for_function("document.getElementById('dateChips').textContent.includes('2026-12-01')")
                page.locator('#afterDate').select_option('2026-12-01')
                with page.expect_download(timeout=120_000) as event:
                    page.locator('#buildAll').click()
                event.value.save_as(str(self.bundle / 'v2.zip'))
                self.assertEqual(page.locator('#versions .rowbox').count(), 2)
                with page.expect_download(timeout=30_000) as event:
                    page.locator('#saveProject').click()
                saved_project = self.bundle / 'case.json'
                event.value.save_as(str(saved_project))
                obj = json.loads(saved_project.read_text())
                self.assertEqual(obj['format'], 'AZ-CP-WORKBENCH-1')
                self.assertEqual(len(obj['data']['versions']), 2)
                self.assertGreater(len(obj['data']['assets']), initial_uploads)
                page.reload()
                page.wait_for_function("document.getElementById('versions').textContent.includes('Версия 2')")
                self.assertEqual(page.locator('#versions .rowbox').count(),2)
                self.assertFalse(errors, errors)
                self.assertFalse(network_leaks, network_leaks)
                print('OFFLINE_WORKBENCH_BROWSER=PASS; SLIDES=30; CASE_PERSISTENCE=PASS; ZIP_V1_V2=PASS')
            finally:
                browser.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
