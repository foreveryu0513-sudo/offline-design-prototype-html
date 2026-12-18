"""Regression checks for external editions. All identities and assets are fictitious."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from partner_html import partner_exports, read_profiles, version_exports

SHELL = ('<!doctype html><html><meta charset="utf-8"><body><!--PARTNER_DATA-->'
         '<svg xmlns="http://www.w3.org/2000/svg"></svg></body></html>')


class PartnerTests(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.tabs = [('card','Coverage'),('extra','Optional'),('secret','Excluded')]
        self.profiles = []
        for key,name,prefix,color in [('a','Company Alpha','AX-','green'),('b','Company Beta','BY-','blue')]:
            logo = key+'.svg'
            (self.root/logo).write_text('<svg xmlns="http://www.w3.org/2000/svg">'
                                       f'<circle r="4" fill="{color}"/></svg>')
            self.profiles.append(dict(id=key, name=name, logo=logo, policyPrefix=prefix,
                                      fields=dict(unused='private-field', company=name),
                                      current=dict(id='now',label='Active',blocks={'card':['main']})))
        self.profiles[0]['current']['blocks']['extra']=['form']
        self.profiles[0]['history']=[dict(id='past',label='Previous',blocks={'card':['main']})]
        self.path = self.root/'profiles.json'
        self.path.write_text(json.dumps(self.profiles))
        self.profiles = read_profiles(self.path)
        row = dict(policy={'$policy':'0007'}, name={'$insurer':'name'},
                   logo={'$insurer':'logo'}, text={'$insurer':'company'})
        self.pages = {'now':{'card':{'main':row,'future':{'detail':'unreleased'}},
                             'extra':{'form':{'text':'optional-copy'}},
                             'secret':{'main':{'text':'staff-only'}}},
                      'past':{'card':{'main':dict(row, detail='past-copy')}},
                      'older':{'card':{'main':{'text':'hidden-history'}}}}

    def build(self, **kw):
        return partner_exports(self.root,self.tabs,self.profiles,kw.pop('shell',SHELL),self.pages,**kw)

    def test_grants(self):
        button, dialog, files = self.build()
        self.assertEqual(len(files), 5)  # Reader, two current blocks, one history, one other recipient.
        self.assertNotIn('Excluded',dialog)
        for f in files:
            text = (self.root/f).read_text()
            for secret in ('unreleased','staff-only','private-field','hidden-history'):
                self.assertNotIn(secret,text)
            data = json.loads(text)
            if isinstance(data,dict) and data['block']['id']=='card':
                who = data['recipient']
                own = self.profiles[who=='b']
                self.assertNotIn(self.profiles[who=='a']['name'],text)
                item = data['block']['items'][0]['data']
                self.assertEqual(item['logo'],own['logo'])
                self.assertEqual(item['policy'],own['policyPrefix']+'0007')
                self.assertEqual(item['text'],own['name'])
                self.assertEqual(data['revision']=='past','past-copy' in text)

    def test_closed_by_default(self):
        for bad in ['unknown','secret']:
            with self.subTest(block=bad), self.assertRaises(ValueError):
                self.profiles[0]['current']['blocks']={bad:['missing']}
                self.build()
        with self.assertRaises(ValueError):
            self.build(shell=SHELL.replace('<!--PARTNER_DATA-->',''))

    def test_upgrade_cannot_expose_retired_block(self):
        del self.profiles[0]['current']['blocks']['card']
        with self.assertRaises(ValueError):
            self.build()

    def test_cross_scope_leaks(self):
        for leak in ['Company Beta','BY-000013','<a href="/original">go</a>','bindPageDownload()',
                     'https://internal.invalid','<meta http-equiv="refresh" content="2">']:
            with self.subTest(leak=leak), self.assertRaises(ValueError):
                self.build(shell=SHELL.replace('<body>','<body>'+leak))
        with self.assertRaises(ValueError):
            self.build(forbidden=['past'])
        for leak in [{'url':'/internal'}, {'$insurer':'missing'}, {'$policy':'AX-123'}, 'Company Beta']:
            with self.subTest(leak=leak), self.assertRaises(ValueError):
                self.pages['now']['card']['main']['extra']=leak
                self.build()

    def test_logo_must_be_local(self):
        for path in ['/unrelated','../a.svg','https://invalid/brand.svg']:
            self.path.write_text(json.dumps([dict(logo=path)]))
            with self.assertRaises(ValueError):
                read_profiles(self.path)

    def test_unbranded_export(self):
        self.pages['now']['card']['main']={'text':'Current'}
        _,dialog,files=version_exports(self.root,self.tabs,self.profiles[1]['current'],SHELL,self.pages)
        self.assertNotIn('name="recipient"',dialog)
        self.assertEqual(len(files),2)

    @unittest.skipUnless(os.getenv('DELIVERY_BROWSER'),'Set DELIVERY_BROWSER to Chromium')
    def test_download_payload(self):
        from playwright.sync_api import sync_playwright
        button, dialog, files = self.build()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ['DELIVERY_BROWSER'])
            p = browser.new_page(accept_downloads=True,viewport={'width':320,'height':540})
            p.set_default_timeout(4000)
            def serve(route):
                rel=route.request.url.split('https://example.invalid/',1)[-1]
                if rel in files:
                    return route.fulfill(path=self.root/rel)
                if not rel:
                    return route.fulfill(content_type='text/html; charset=utf-8',
                                         body='<title>internal-title</title><body>'+button+dialog+'</body>')
                route.abort()
            p.route('**/*',serve)
            p.goto('https://example.invalid/')
            p.click('#localHtml')
            self.assertTrue(p.is_disabled('#localSave'))
            p.check('input[value=a]')
            self.assertTrue(p.is_checked('#localCurrent'))
            p.uncheck('#localCurrent')
            self.assertIn('Previous', p.inner_text('#localHistory'))
            p.check('input[value=b]')
            self.assertTrue(p.is_checked('#localCurrent') and p.is_disabled('#localCurrent'))
            self.assertFalse(p.is_visible('input[value=extra]'))
            p.uncheck('input[value=card]')
            self.assertTrue(p.is_disabled('#localSave'))
            p.check('input[value=card]')
            with p.expect_download() as download:
                p.click('#localSave')
            file = download.value
            self.assertNotIn('internal-title', file.suggested_filename)
            actual = file.path().read_text()
            self.assertIn('BY-0007',actual)
            for banned in ('Company Alpha','past-copy','optional-copy','internal-title','bindLocalHtml','private-field'):
                self.assertNotIn(banned,actual)
            browser.close()
