import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from local_html import render, static_editions


class ExportTests(unittest.TestCase):
    tabs = [('a','First'), ('b','Second')]

    def test_scope(self):
        action, dialog = render([('a','<unsafe>'), ('b','Second')])
        self.assertIn('下载本地 HTML', action)
        self.assertIn('aria-controls="localDialog"', action)
        self.assertIn('&lt;unsafe&gt;', dialog)
        self.assertEqual(dialog.count('type="checkbox"'), 2)
        for tabs in [[], [('x','a'),('x','b')], [('x,','a')]]:
            with self.assertRaises(ValueError):
                render(tabs)

    def test_round_trip_and_media_sharing(self):
        common = 'a'*8192
        def make(text):
            return '<!doctype html><html>'+common+' '+text+'</html>'
        source = {('a',):make('甲'), ('b',):make('b'*8192), ('a','b'):make('甲 '+'b'*8192)}
        with TemporaryDirectory() as tmp:
            def load(url):
                return json.loads((Path(tmp)/url).read_text())
            script, files = static_editions(tmp, self.tabs, source)
            self.assertEqual(len(files),5)
            self.assertNotIn(common,script)
            table = json.JSONDecoder().raw_decode(script[script.index('{'):])[0]
            for ids, original in source.items():
                spec = load(table[','.join(ids)])
                media = {k:v for url in spec['media'] for k,v in load(url).items()}
                result = ''.join(media[str(p)] if isinstance(p,int) else p for p in spec['parts'])
                self.assertEqual(result, original)
                self.assertEqual(len(result.encode()),spec['bytes'])

    def test_invalid_editions(self):
        with TemporaryDirectory() as tmp:
            for value in ['invalid', '<!doctype html><html>bindPageDownload</html>',
                          '<!doctype html><html>下载当前页代码包</html>']:
                with self.assertRaises(ValueError):
                    static_editions(tmp, self.tabs[:1], {('a',):value})
            with self.assertRaises(ValueError):
                static_editions(tmp, self.tabs, {})
