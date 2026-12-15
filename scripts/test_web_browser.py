"""Optional local integration checks. Set DELIVERY_BROWSER to a Chromium executable."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from check_web_delivery import measure, package_state, verify_files
from package_delivery import package
from web_delivery import write_asset, write_web_manifest


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(os.getenv('DELIVERY_BROWSER'), 'Set DELIVERY_BROWSER for browser checks')
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(executable_path=os.environ['DELIVERY_BROWSER'])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.site = self.root / 'site'
        self.out = self.site / 'example'
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(self.site)))
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f'http://127.0.0.1:{server.server_port}/example/'

    def build(self, preload=False, archive=False):
        stage = self.root / 'stage'
        history = b'<p>Earlier version</p>'
        self.asset = write_asset(stage, history, 'html')
        template = """<!doctype html><link rel="icon" href="data:,">
          <button id="go">Open</button><button id="back" hidden>Back</button>
          <iframe hidden></iframe><script>
          const view=document.querySelector('iframe');
          const go=document.querySelector('#go'), back=document.querySelector('#back');
          go.onclick=()=>{OPEN_HISTORY; view.hidden=back.hidden=false; go.hidden=true};
          back.onclick=()=>{view.hidden=back.hidden=true; go.hidden=false};
          </script>"""
        offline = self.root / 'offline.html'
        offline.write_text(template.replace('OPEN_HISTORY', 'view.srcdoc='+json.dumps(history.decode())))
        online = template.replace('OPEN_HISTORY', 'view.src='+json.dumps(self.asset))
        if preload:
            online += f'<script>fetch("{self.asset}?prefetch")</script>'
        if archive:
            online += """<script>fetch('delivery.json').then(r=>r.json()).then(m=>
                        fetch(m.versions[0].url)).then(()=>document.body.id='done')</script>"""
        (stage / 'index.html').write_text(online)
        write_web_manifest(stage, 'v1', offline, [self.asset], [self.asset])
        config = self.root / 'input.json'
        config.write_text(json.dumps({'projectId': 'example', 'title': 'Example', 'figma': {},
                                     'versions': [{'id': 'v1', 'source': 'offline.html'}],
                                     'currentVersion': 'v1', 'webManifest': 'stage/web.json'}))
        manifest = package(config, self.out, online=True)
        self.snapshot = self.out / manifest['versions'][0]['url']
        self.web = package_state(self.out)

    def test_history_loads_only_on_demand_and_works_offline(self):
        self.build()
        result = measure(self.browser, self.url, self.web, '#go')
        self.assertGreater(result['httpBytes'], 0)
        self.assertEqual(result['httpRequests'], 1)
        isolated = self.root / 'isolated' / 'copy.html'
        isolated.parent.mkdir()
        isolated.write_bytes(self.snapshot.read_bytes())
        for offline in (True, False):
            with self.subTest(offline=offline):
                context = self.browser.new_context(offline=offline)
                self.addCleanup(context.close)
                page = context.new_page()
                page.set_default_timeout(5000)
                requests = []
                page.on('request', lambda r: requests.append(r.url))
                page.goto(isolated.as_uri() if offline else self.url)
                self.assertEqual(len(requests), 1)
                page.locator('#go').click()
                page.frame_locator('iframe').get_by_text('Earlier version').wait_for()
                self.assertEqual(requests[1:], [] if offline else [self.url + self.asset])
                page.locator('#back').click()
                self.assertTrue(page.locator('#go').is_visible())
                self.assertFalse(page.locator('iframe').is_visible())

    def test_unwanted_history_fetch_is_detected_even_with_query(self):
        self.build(preload=True)
        with self.assertRaisesRegex(ValueError, 'Deferred resource requested'):
            measure(self.browser, self.url, self.web, '#go')

    def test_direct_snapshot_request_cannot_bypass_deferred_list(self):
        self.build(archive=True)
        with self.assertRaisesRegex(ValueError, 'Archived file requested'):
            measure(self.browser, self.url, self.web, '#done')

    def test_remote_files_and_manifest_are_checked_outside_timing(self):
        self.build()
        self.assertEqual(verify_files(self.out, self.url, self.web), 3)
        for rel, message in [(self.asset, 'file hash'), ('delivery.json', 'manifest differs')]:
            target = self.out / rel
            original = target.read_bytes()
            local = self.root / 'local'
            local.mkdir(exist_ok=True)
            (local / 'delivery.json').write_bytes((self.out / 'delivery.json').read_bytes())
            target.write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, message):
                verify_files(local, self.url, self.web)
            target.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
