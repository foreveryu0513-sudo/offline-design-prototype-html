import io
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from d2c_profile import resolve
from page_packages import build, render, page_zip
from web_delivery import digest, write_web_manifest


class PageDeliveryTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.app = self.root/'project'
        self.app.mkdir()
        self.rule = self.root/'provided.md'
        self.rule.write_text('Use the approved components')
        for name in ['Alpha.vue','Beta.vue','README.md','common.css']:
            (self.app/name).write_text(name)
        self.spec = {name:dict(root=self.app,entry=name+'.vue',
                    files=[name+'.vue','README.md','common.css']) for name in ['Alpha','Beta']}
        self.routes = {'one':'Alpha','one:edit':'Alpha','two':'Beta'}

    def choice(self, **kwargs):
        return resolve(self.app, cache=self.root/'cache', **kwargs)

    def test_remember_rule_and_update(self):
        self.assertTrue(self.choice()['ask'])
        bound = self.choice(rule=self.rule)
        self.assertEqual(bound,self.choice())
        self.rule.write_text('A different rule')
        new = self.choice()
        self.assertNotEqual(bound['sha256'],new['sha256'])
        self.rule.unlink()
        restored = self.choice()
        self.assertFalse(restored['ask'])
        self.assertEqual(Path(restored['rule']).read_text(),'A different rule')

    def test_modules_and_projects_are_independent(self):
        self.choice(module='first',rule=self.rule)
        self.assertTrue(self.choice(module='second')['ask'])
        self.assertTrue(resolve(self.root,module='first',cache=self.root/'cache')['ask'])

    def test_two_businesses_one_checkout_and_module_override(self):
        (self.app/'rule-project.md').write_text('Unrelated default')
        first=self.choice(scope='business-a',rule=self.rule)
        self.assertEqual(first,self.choice(scope='business-a',module='home'))
        self.assertEqual(first,self.choice(scope='business-a',module='new-product'))
        self.assertTrue(self.choice(scope='business-b',module='home')['ask'])
        self.choice(scope='business-b',ordinary=True)
        self.assertEqual(self.choice(scope='business-b',module='home')['mode'],'ordinary')
        other=self.root/'other.md'
        other.write_text('Different UI framework')
        self.choice(scope='business-b',rule=other)
        self.assertEqual(self.choice(scope='business-b',module='home')['rule'],str(other.resolve()))
        self.choice(scope='business-a',module='specific',ordinary=True)
        self.assertEqual(self.choice(scope='business-a',module='specific')['mode'],'ordinary')
        self.assertEqual(self.choice(scope='business-a',module='home'),first)
        self.assertEqual(self.choice(scope='business-b',module='specific')['rule'],str(other.resolve()))

    def test_fallback_once_and_upgrade(self):
        self.choice(ordinary=True)
        self.assertEqual(self.choice(),dict(mode='ordinary',ask=False))
        self.choice(rule=self.rule)
        self.assertEqual(self.choice()['mode'],'d2c')

    def test_local_auto_discovery_and_conflict(self):
        (self.app/'rule-project.md').write_text('Approved')
        self.assertEqual(self.choice()['mode'],'d2c')
        other=self.app/'design-delivery'
        other.mkdir()
        (other/'rule-project.md').write_text('Other')
        self.assertTrue(resolve(self.app,cache=self.root/'second')['ask'])

    def test_two_pages_and_one_shared_state(self):
        p = build(self.spec,self.routes,'r1')
        self.assertEqual(p,build(self.spec,self.routes,'r1'))
        with ZipFile(io.BytesIO(p['Alpha'][1])) as z:
            self.assertEqual(set(z.namelist()),{'Alpha/Alpha.vue','Alpha/README.md','Alpha/common.css'})
            self.assertIsNone(z.testzip())
        (self.app/'Beta.vue').write_text('Changed')
        q = build(self.spec,self.routes,'r1')
        self.assertEqual(p['Alpha'],q['Alpha'])
        self.assertNotEqual(p['Beta'],q['Beta'])

    def test_no_unsafe_exports(self):
        (self.app/'linked.md').symlink_to(self.rule)
        (self.app/'credentials.js').write_text('const password = "test-valued";')
        for bad in ['../provided.md','.env','linked.md','credentials.js','a\\b','a/../b',
                    'rule-project.md','node_modules/x.js','README.md','/abs/path.ts']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                page_zip(self.app,'Alpha','Alpha.vue',['Alpha.vue','README.md',bad])

    def test_missing_or_wrong_mapping(self):
        for routes in [{'one':'Alpha'}, {'one':'bad','two':'Beta'}]:
            with self.assertRaises(ValueError):
                build(self.spec,routes,'r1')
        with self.assertRaises(ValueError):
            build(self.spec,self.routes,'../bad')

    def test_offline_and_web_identical_and_deferred(self):
        p = build(self.spec,self.routes,'r1')
        html, files = render(p,self.routes)
        self.assertEqual(files,[])
        offline = self.root/'offline.html'
        offline.write_text(html)
        web = self.root/'web'
        source, assets = render(p,self.routes,web_root=web)
        self.assertNotIn('"inline":',source)
        self.assertEqual(len(assets),2)
        (web/'index.html').write_text(source)
        write_web_manifest(web,'r1',offline,assets,deferred=assets)
        for filename,data in p.values():
            self.assertEqual((web/'media'/(digest(data)+'.zip')).read_bytes(),data)

    def test_route_names_do_not_inject_markup(self):
        routes = {'</script>':'Alpha', '__proto__':'Beta'}
        markup,_ = render(build(self.spec,routes,'r1'),routes)
        self.assertEqual(markup.count('</script>'),1)

    def test_asked_only_once_without_implicit_opt_in(self):
        self.assertTrue(self.choice()['ask'])
        self.choice(asked=True)
        self.assertEqual(self.choice(),dict(mode='ordinary',ask=False,provisional=True))
        (self.app/'rule-project.md').write_text('Newly provided')
        self.assertEqual(self.choice()['mode'],'d2c')

    @unittest.skipUnless(__import__('os').getenv('DELIVERY_BROWSER'), 'Needs Chromium')
    def test_download_is_bound_to_the_current_page(self):
        import os
        from playwright.sync_api import sync_playwright
        packs = build(self.spec,self.routes,'v1')
        script,_ = render(packs,self.routes)
        f = self.root/'sample.html'
        f.write_text('<button hidden>Download</button><output></output>'+script+"""
          <script>
            let key=null;
            const refresh=bindPageDownload(document.querySelector('button'),
              document.querySelector('output'),()=>key);
            window.show = id=>{key=id;refresh()};
          </script>""")
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['DELIVERY_BROWSER'])
            page=browser.new_page(accept_downloads=True)
            page.set_default_timeout(5000)
            page.goto(f.as_uri())
            btn=page.locator('button')
            self.assertTrue(btn.is_hidden())
            for key in ('one','two','missing','one:edit',None):
                page.evaluate('k=>window.show(k)',key)
                if key not in self.routes:
                    self.assertTrue(btn.is_hidden())
                    continue
                with page.expect_download() as event:
                    btn.click()
                expected,data=packs[self.routes[key]]
                self.assertEqual(event.value.suggested_filename,expected)
                self.assertEqual(event.value.path().read_bytes(),data)
            browser.close()
