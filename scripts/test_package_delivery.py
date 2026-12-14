"""Behavioral regressions for immutable history, aliases, and failed commits."""
import copy
import errno
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import package_delivery as pack


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / 'out'
        self.config = self.root / 'manifest.json'
        (self.root / 'v1.html').write_text('<p>original design</p>')
        self.cfg = {'projectId': 'demo', 'title': 'Demo', 'currentVersion': 'v1', 'figma': {},
                    'versions': [{'id': 'v1', 'label': 'Original', 'source': 'v1.html',
                                  'capabilities': ['overview'], 'snapshotDate': '2026-12-14'}]}

    def build(self, out=None):
        self.config.write_text(json.dumps(self.cfg))
        return pack.package(self.config, out or self.out)

    def files(self):
        return {str(p.relative_to(self.out)): p.read_bytes() for p in self.out.rglob('*') if p.is_file()}

    def new_version(self):
        (self.root / 'v2.html').write_text('<p>new design</p>')
        self.cfg['currentVersion'] = 'v2'
        self.cfg['versions'].append({'id': 'v2', 'source': 'v2.html'})

    def test_repeat_is_identical(self):
        self.build()
        before = self.files()
        self.build()
        self.assertEqual(before, self.files())

    def test_alias_conversion_and_repeated_build_keep_real_entry(self):
        initial = self.build()
        rel = initial['versions'][0]['url']
        self.cfg['legacyLatestAliases'] = [rel]
        self.build()
        before = self.files()
        for _ in range(2):
            result = self.build()
            self.assertEqual((self.out / 'index.html').read_bytes(), (self.root / 'v1.html').read_bytes())
            self.assertEqual((self.out / result['versions'][0]['url']).read_bytes(), (self.root / 'v1.html').read_bytes())
        self.assertEqual(before, self.files())

    def test_alias_clean_build_succeeds(self):
        initial = self.build()
        self.cfg['legacyLatestAliases'] = [initial['versions'][0]['url']]
        clean = self.root / 'clean'
        result = self.build(clean)
        self.assertEqual((clean / 'index.html').read_bytes(), (self.root / 'v1.html').read_bytes())
        self.assertTrue((clean / result['versions'][0]['url']).exists())

    def test_invalid_alias_does_not_change_any_file(self):
        self.build()
        before = self.files()
        self.new_version()
        self.cfg['legacyLatestAliases'] = ['invalid']
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_failed_mutable_write_rolls_back_alias_entry_and_manifest(self):
        result = self.build()
        self.cfg['legacyLatestAliases'] = [result['versions'][0]['url']]
        self.build()
        before = self.files()
        self.new_version()
        original = pack.os.replace
        failed = False

        def fail_once(source, path):
            nonlocal failed
            if path.name == 'delivery.json' and not failed:
                failed = True
                raise OSError('simulated storage failure')
            original(source, path)

        with patch.object(pack.os, 'replace', side_effect=fail_once):
            with self.assertRaises(OSError):
                self.build()
        for rel, data in before.items():
            self.assertEqual((self.out / rel).read_bytes(), data, rel)

    def test_persistent_no_space_during_preparation_preserves_all_old_entries(self):
        first = self.build()
        self.cfg['legacyLatestAliases'] = [first['versions'][0]['url']]
        self.build()
        before = self.files()
        self.new_version()
        original = pack.tempfile.mkstemp
        full = False

        def no_space(*args, **kwargs):
            nonlocal full
            if str(kwargs.get('prefix', '')).startswith('.delivery.json-'):
                full = True
            if full:
                raise OSError(errno.ENOSPC, 'simulated full disk')
            return original(*args, **kwargs)

        with patch.object(pack.tempfile, 'mkstemp', side_effect=no_space):
            with self.assertRaises(OSError):
                self.build()
        for rel, data in before.items():
            self.assertEqual((self.out / rel).read_bytes(), data, rel)
        self.assertFalse(list(self.out.glob('.*-new-*')))
        self.assertFalse(list(self.out.glob('.*-rollback-*')))

    def test_rollback_after_switch_does_not_allocate_files(self):
        self.build()
        before = self.files()
        self.new_version()
        replace, mkstemp = pack.os.replace, pack.tempfile.mkstemp
        failed = False
        allocations_after_failure = []

        def fail_switch(source, target):
            nonlocal failed
            if target.name == 'delivery.json' and not failed:
                failed = True
                raise OSError(errno.ENOSPC, 'simulated switch failure')
            return replace(source, target)

        def no_new_files(*args, **kwargs):
            if failed:
                allocations_after_failure.append(kwargs)
                raise OSError(errno.ENOSPC, 'disk remains full')
            return mkstemp(*args, **kwargs)

        with patch.object(pack.os, 'replace', side_effect=fail_switch), patch.object(pack.tempfile, 'mkstemp', side_effect=no_new_files):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(allocations_after_failure, [])
        for rel, data in before.items():
            self.assertEqual((self.out / rel).read_bytes(), data, rel)

    def test_failed_rollback_preserves_recovery_bytes(self):
        self.build()
        old = (self.out / 'index.html').read_bytes()
        self.new_version()
        replace = pack.os.replace
        failed = False

        def fail_switch_and_rollback(source, target):
            nonlocal failed
            if target.name == 'delivery.json':
                failed = True
                raise OSError('simulated rename failure')
            if failed and target.name == 'index.html':
                raise OSError('simulated rollback rename failure')
            return replace(source, target)

        with patch.object(pack.os, 'replace', side_effect=fail_switch_and_rollback):
            with self.assertRaisesRegex(RuntimeError, 'recovery files'):
                self.build()
        backups = list(self.out.glob('.index.html-rollback-*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), old)

    def test_history_omitted_from_new_manifest_is_retained(self):
        initial = self.build()
        original = copy.deepcopy(initial['versions'][0])
        self.new_version()
        self.cfg['versions'] = self.cfg['versions'][1:]
        result = self.build()
        self.assertEqual(result['versions'][0], original)
        self.assertEqual((self.out / original['url']).read_bytes(), (self.root / 'v1.html').read_bytes())
        self.assertEqual(len(result['versions']), 2)

    def test_cannot_rewrite_version_bytes(self):
        self.build()
        before = self.files()
        (self.root / 'v1.html').write_text('<p>rewritten history</p>')
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_cannot_rewrite_version_metadata(self):
        self.build()
        before = self.files()
        self.cfg['versions'][0]['snapshotDate'] = '2027-01-01'
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_corrupt_history_blocks_update(self):
        initial = self.build()
        (self.out / initial['versions'][0]['url']).write_text('corrupt')
        before = self.files()
        self.new_version()
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_presentation_remains_frozen(self):
        (self.root / 'view.html').write_text('<p>historical shell</p>')
        self.cfg['versions'][0]['presentationSource'] = 'view.html'
        self.build()
        before = self.files()
        (self.root / 'view.html').write_text('<p>changed shell</p>')
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_unregistered_alias_is_archived_before_conversion(self):
        self.build()
        legacy = self.out / 'versions/old-shared/index.html'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('<p>old shared design</p>')
        self.cfg['legacyLatestAliases'] = ['versions/old-shared/index.html']
        result = self.build()
        archive = result['legacyArchives']['versions/old-shared/index.html']
        self.assertEqual((self.out / archive['url']).read_text(), '<p>old shared design</p>')
        self.build()
        self.assertEqual((self.out / archive['url']).read_text(), '<p>old shared design</p>')

    def test_missing_current_and_duplicate_ids_fail_before_writes(self):
        self.build()
        before = self.files()
        self.cfg['currentVersion'] = 'missing'
        with self.assertRaises(ValueError):
            self.build()
        self.cfg['currentVersion'] = 'v1'
        self.cfg['versions'] *= 2
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual(before, self.files())

    def test_historical_nodes_are_retained_and_cannot_be_rewritten(self):
        self.cfg['nodes'] = [{'id': 'page', 'version': 'v1', 'view': 'overview', 'label': 'Original'}]
        original = self.build()['nodes']
        self.new_version()
        self.cfg['nodes'] = [{'id': 'page', 'version': 'v2', 'view': 'overview', 'label': 'New'}]
        result = self.build()
        self.assertEqual(result['nodes'][0], original[0])
        self.cfg['nodes'] = [dict(original[0], label='Changed')]
        with self.assertRaises(ValueError):
            self.build()


if __name__ == '__main__':
    unittest.main()
