import os
import tempfile
import unittest
from pathlib import Path

from delivery_toolbar import render


class ToolbarTests(unittest.TestCase):
    def test_ids_and_text(self):
        groups = [('a', [('one', 'same')]), ('b', [('two', 'same')])]
        self.assertNotIn('<img src=x>', render('<img src=x>',groups,'one'))
        with self.assertRaises(ValueError):
            render('Example',groups,'other')
        with self.assertRaises(ValueError):
            render('Example',groups + groups,'one')

    @unittest.skipUnless(os.getenv('DELIVERY_BROWSER'), 'Set DELIVERY_BROWSER to Chromium')
    def test_picker_and_geometry(self):
        from playwright.sync_api import sync_playwright
        script = Path(__file__).with_name('check_page_select.js').read_text()
        groups = [('Start',[('a','First page')]),('Details',[('b','Long page name '*10),('c','Another page')])]
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
            page = Path(tmp)/'demo.html'
            page.write_text('<!doctype html><meta charset=utf-8><main class="delivery-demo-layout">'+
                            render('Demo',groups,'a')+
                            """<div>Product</div></main><script>
                            delivery.addEventListener('delivery:select',e=>delivery.setPage(e.detail));
                            </script>""",encoding='utf8')
            browser = pw.chromium.launch(executable_path=os.environ['DELIVERY_BROWSER'])
            p = browser.new_page()
            p.set_default_timeout(4000)
            p.goto(page.as_uri())
            button = p.locator('.dt-picker')
            self.assertTrue(p.locator('.dt-download').is_hidden())
            for w in [320,375,760,761,1280]:
                p.set_viewport_size({'width':w,'height':670})
                for key in ['a','b','c']:
                    p.evaluate('k=>delivery.setPage(k)',key)
                    self.assertEqual(p.evaluate(script)[0]['issues'],[])
                    self.assertTrue(button.evaluate('b=>b.scrollWidth<=b.clientWidth+1'))
            button.click()
            p.locator('input').fill('no matches')
            self.assertTrue(p.locator('.dt-empty').is_visible())
            self.assertEqual(p.locator('.dt-option:visible').count(),0)
            p.locator('input').fill('Details')
            self.assertEqual(p.locator('.dt-option:visible').count(),2)
            p.keyboard.press('ArrowDown')
            p.keyboard.press('Enter')
            self.assertEqual(button.get_attribute('value'),'b')
            button.click()
            self.assertEqual(p.locator('input').input_value(),'')
            p.locator('input').fill('none matching')
            p.keyboard.press('Escape')
            p.locator('.dt-picker:focus').wait_for()
            p.eval_on_selector('.dt-picker path', "el=>el.setAttribute('d','M0 0L3 4')")
            self.assertIn('arrow shape',p.evaluate(script)[0]['issues'])
            p.eval_on_selector('.dt-picker svg', "el=>el.style.insetInlineEnd='1px'")
            self.assertIn('arrow inset or alignment',p.evaluate(script)[0]['issues'])
            browser.close()
