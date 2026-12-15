"""Online and offline builds must remain independently verifiable."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package_delivery as pack
from check_web_delivery import package_state
from web_delivery import digest, write_asset, write_web_manifest


class WebTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stage = self.root / 'stage'
        self.out = self.root / 'publish'
        self.config = self.root / 'config.json'
        self.cfg = {'projectId': 'demo', 'title': 'Example', 'figma': {},
                    'versions': [], 'webManifest': 'stage/web.json'}
        self.version('v1')

    def version(self, vid):
        self.cfg['currentVersion'] = vid
        self.cfg['versions'].append({'id': vid, 'source': vid+'.html'})
        self.single = self.root / (vid+'.html')
        self.single.write_text('<p>self contained '+vid+'</p>')
        self.path = write_asset(self.stage, vid.encode(), 'txt')
        self.entry = f'<button data-url="{self.path}">{vid}</button>'.encode()
        (self.stage/'index.html').write_bytes(self.entry)
        self.spec = write_web_manifest(self.stage, vid, self.single, [self.path], [self.path])

    def build(self, online=False):
        self.config.write_text(json.dumps(self.cfg))
        return pack.package(self.config, self.out, online=online)

    def edit_spec(self, **changes):
        self.spec.write_text(json.dumps(json.loads(self.spec.read_text()) | changes))

    def files(self):
        return {p.relative_to(self.out): p.read_bytes() for p in self.out.rglob('*') if p.is_file()}

    def test_pair_allowlist_and_repeat(self):
        (self.stage/'private-notes.txt').write_text('not for publication')
        m = self.build(online=True)
        self.assertEqual((self.out/'index.html').read_bytes(), self.entry)
        self.assertEqual((self.out/m['versions'][0]['url']).read_bytes(), self.single.read_bytes())
        self.assertEqual(m['web']['offlineSha256'], m['versions'][0]['sha256'])
        self.assertEqual(m['web']['webSha256'], digest(self.entry))
        self.assertEqual(package_state(self.out), m['web'])
        self.assertEqual((self.out/self.path).read_bytes(), b'v1')
        self.assertNotIn(str(self.root), json.dumps(m))
        self.assertFalse((self.out/'private-notes.txt').exists())
        files = self.files()
        self.build()
        self.assertEqual(files, self.files())

    def test_previously_offline_package_can_gain_web_entry_and_alias(self):
        del self.cfg['webManifest']
        m = self.build()
        old = m['versions'][0]
        self.cfg.update(webManifest='stage/web.json', legacyLatestAliases=[old['url']])
        new = self.build()
        self.assertEqual((self.out/'index.html').read_bytes(), self.entry)
        self.assertIn('location.hash', (self.out/old['url']).read_text())
        self.assertEqual((self.out/new['versions'][0]['url']).read_bytes(), self.single.read_bytes())
        self.assertEqual(self.build(), new)

    def test_no_silent_fallback(self):
        del self.cfg['webManifest']
        with self.assertRaisesRegex(ValueError, 'webManifest'):
            self.build(online=True)
        self.assertFalse(self.out.exists())
        self.cfg['webManifest'] = 'stage/web.json'
        self.build()
        files = self.files()
        del self.cfg['webManifest']
        with self.assertRaisesRegex(ValueError, 'webManifest'):
            self.build()
        self.assertEqual(self.files(), files)

    def test_empty_asset_list_cannot_downgrade_an_optimized_entry(self):
        self.build()
        before = self.files()
        (self.stage/'index.html').write_bytes(self.single.read_bytes())
        write_web_manifest(self.stage, 'v1', self.single, [])
        with self.assertRaisesRegex(ValueError, 'replace a split web build'):
            self.build()
        self.assertEqual(self.files(), before)

    def test_version_switch_preserves_old_snapshot_and_asset(self):
        old_asset = self.path
        old = self.build()['versions'][0]
        self.version('v2')
        self.cfg['versions'].pop(0)
        new = self.build()
        self.assertEqual(new['versions'][0], old)
        self.assertEqual(package_state(self.out)['version'], 'v2')
        self.assertEqual((self.out/old_asset).read_bytes(), b'v1')
        self.assertEqual(digest((self.out/old['url']).read_bytes()), old['sha256'])

    def test_version_or_hash_mismatch_fails_before_any_write(self):
        self.build()
        before = self.files()
        self.version('v2')
        original = self.spec.read_bytes()
        for change in [dict(version='v1'), dict(offlineSha256='0'*64),
                       dict(webSha256='0'*64), dict(deferred=['missing']),
                       dict(assets={self.path:'0'*64}), dict(extra='private')]:
            with self.subTest(change=change):
                self.spec.write_bytes(original)
                self.edit_spec(**change)
                with self.assertRaises(ValueError):
                    self.build()
                self.assertEqual(before, self.files())

    def test_missing_and_corrupt_input(self):
        for rel in ('index.html', self.path):
            path = self.stage/rel
            original = path.read_bytes()
            for data in (None, b'wrong'):
                if data is None:
                    path.unlink()
                else:
                    path.write_bytes(data)
                with self.assertRaises(ValueError):
                    self.build()
                self.assertFalse(self.out.exists())
            path.write_bytes(original)

    def test_corrupt_current_bundle_is_detected(self):
        self.build()
        for rel in ('index.html', self.path):
            path = self.out/rel
            old = path.read_bytes()
            path.write_bytes(b'broken')
            with self.assertRaises(ValueError):
                package_state(self.out)
            with self.assertRaises(ValueError):
                self.build()
            path.write_bytes(old)

    def test_traversal_reserved_names_and_symlinks_are_rejected(self):
        for rel in ('../x', '/tmp/x', 'media/../x', 'media/%2e%2e/x', 'media/x?a',
                    'index.html', 'versions/x', 'snapshots/x', 'views/x', 'media//x'):
            self.edit_spec(assets={rel:digest(b'v1')}, deferred=[])
            with self.assertRaisesRegex(ValueError, 'Unsafe'):
                self.build()
        self.edit_spec(assets={self.path:digest(b'v1')})
        target = self.stage/self.path
        target.unlink()
        target.symlink_to(self.single)
        with self.assertRaisesRegex(ValueError, 'Symlink'):
            self.build()
        self.assertFalse(self.out.exists())

    def test_missing_deferred_binding_and_unhashed_paths_fail(self):
        with self.assertRaisesRegex(ValueError, 'Deferred'):
            write_web_manifest(self.stage, 'v1', self.single, [], [self.path])
        (self.stage/'media/static.txt').write_text('a')
        with self.assertRaisesRegex(ValueError, 'hashed URL'):
            write_web_manifest(self.stage, 'v1', self.single, ['media/static.txt'])

    def test_empty_offline_and_using_web_entry_as_source_are_rejected(self):
        for data in (b'', b'   ', self.entry):
            self.single.write_bytes(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                write_web_manifest(self.stage, 'v1', self.single, [self.path])
            self.edit_spec(offlineSha256=digest(data))
            with self.assertRaises(ValueError):
                self.build()
            self.assertFalse(self.out.exists())
        entry = self.stage / 'index.html'
        with self.assertRaisesRegex(ValueError, 'separate offline'):
            write_web_manifest(self.stage, 'v1', entry, [])
        self.cfg['versions'][0]['source'] = 'stage/index.html'
        self.edit_spec(assets={}, deferred=[])
        with self.assertRaisesRegex(ValueError, 'separate offline'):
            self.build()

    def test_stage_cannot_contain_or_be_inside_output(self):
        for directory in (self.stage, self.stage / 'public', self.root):
            self.out = directory
            with self.subTest(out=directory), self.assertRaisesRegex(ValueError, 'staging separate'):
                self.build()
            self.assertFalse((self.out / 'delivery.json').exists())

    def test_missing_or_changed_older_files_are_detected_before_timing(self):
        (self.root / 'display.html').write_text('<p>view</p>')
        self.cfg['versions'][0]['presentationSource'] = 'display.html'
        first = self.build()['versions'][0]
        self.cfg['legacyLatestAliases'] = [first['url']]
        self.version('v2')
        prior = self.build()['versions'][0]
        self.assertEqual(package_state(self.out)['version'], 'v2')
        for rel in (prior['url'], prior['presentationUrl']):
            file = self.out / rel
            original = file.read_bytes()
            file.write_bytes(b'wrong')
            with self.subTest(file=rel), self.assertRaisesRegex(ValueError, 'Snapshot hash'):
                package_state(self.out)
            file.unlink()
            with self.assertRaisesRegex(ValueError, 'Missing'):
                package_state(self.out)
            file.write_bytes(original)

    def test_failed_switch_restores_complete_previous_bundle(self):
        old = self.build()
        self.version('v2')
        replace = pack.os.replace
        def fail(source, dest):
            if dest.name == 'delivery.json':
                raise OSError('switch failed')
            return replace(source, dest)
        with patch.object(pack.os, 'replace', side_effect=fail), self.assertRaises(OSError):
            self.build()
        self.assertEqual(package_state(self.out), old['web'])
        self.assertEqual(json.loads((self.out/'delivery.json').read_text()), old)


if __name__ == '__main__':
    unittest.main()
