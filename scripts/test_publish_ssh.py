"""Temporary-site integration tests. No SSH host or real credentials required."""
import copy
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import pwd
import shlex
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import package_delivery as pack
import connect_ssh as setup
import publish_ssh as client
import ssh_release as server
from web_delivery import write_asset, write_web_manifest


class Profiles(unittest.TestCase):
    def test_no_defaults_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d, patch.object(Path, 'home', return_value=Path(d)):
            with self.assertRaises(ValueError):
                client.load_profile('example')
            with self.assertRaises(ValueError):
                client.create_profile('../elsewhere')
            path = client.create_profile('example')
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse(json.loads(path.read_text())['sshHost'])
            with self.assertRaises(FileExistsError):
                client.create_profile('example')
            with self.assertRaises(ValueError):
                client.load_profile('example')
            profile = dict(projectId='example', sshAlias='design', sshHost='example.invalid',
                           sshUser='publisher', sshPort=22, publicUrl='https://example.invalid/example/',
                           siteRoot='/srv/html', releasesRoot='/srv/builds')
            path.write_text(json.dumps(profile))
            self.assertEqual(client.load_profile('example'), profile)
            for bad in [dict(password='x'), dict(sshUser='root'), dict(sshAlias='-oProxyCommand=bad'),
                        dict(siteRoot='/srv/../etc'), dict(releasesRoot='/srv/html/releases'),
                        dict(publicUrl='https://user:pass@example.invalid/example/'),
                        dict(publicUrl='https://example.invalid/wrong/'), dict(sshPort=0)]:
                path.write_text(json.dumps({**profile, **bad}))
                with self.assertRaises(ValueError):
                    client.load_profile('example')

    def test_ssh_pinning(self):
        c = dict(sshHost='example.invalid', sshAlias='demo-test', sshUser='publisher', sshPort=22)
        good = 'user publisher\nhostname example.invalid\nport 22\nstricthostkeychecking true\n'
        with patch.object(subprocess, 'check_output', return_value=good):
            cmd = client.ssh_command(c)
            self.assertIn('StrictHostKeyChecking=yes', cmd)
            self.assertIn('ForwardAgent=no', cmd)
            self.assertIn('BatchMode=yes', cmd)
            self.assertNotIn('example.invalid', cmd[-1])
            self.assertEqual(shlex.split(cmd[-1])[-1], Path(server.__file__).read_text())
        for old, new in [('publisher', 'root'), ('example.invalid', 'other.invalid'), ('22', '23'), ('true', 'no')]:
            with patch.object(subprocess, 'check_output', return_value=good.replace(old, new)):
                with self.assertRaises(ValueError):
                    client.ssh_command(c)


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == self.server.fail_on:
            self.send_error(503)
            return
        super().do_GET()


@unittest.skipIf(os.geteuid() == 0, 'The publisher explicitly refuses root')
class TemporarySite(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.www = self.base / 'site'
        self.store = self.base / 'releases'
        self.out = self.base / 'package'
        self.live = self.www / 'example'
        for p in (self.www, self.store):
            p.mkdir(mode=0o755)
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=str(self.www)))
        self.http.fail_on = None
        thread = threading.Thread(target=self.http.serve_forever, kwargs={'poll_interval':0.02}, daemon=True)
        thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.http.shutdown)
        self.c = dict(sshAlias='demo-test', sshHost='example.invalid', sshPort=22,
                      sshUser=pwd.getpwuid(os.geteuid()).pw_name, projectId='example',
                      siteRoot=str(self.www), releasesRoot=str(self.store),
                      publicUrl='http://127.0.0.1:%d/example/' % self.http.server_port)
        self.config = dict(projectId='example', title='Example', figma={}, baseUrl=self.c['publicUrl'],
                           webManifest='stage/web.json', versions=[])
        # Use the actual transport payload and receiver in an isolated local subprocess.
        # The SSH executable is never contacted.
        self.local = patch.object(client, 'ssh_command', side_effect=lambda c:
                                  [sys.executable, '-I', '-B', '-c', Path(server.__file__).read_text()])
        self.local.start()
        self.addCleanup(self.local.stop)
        self.make('v1')

    def make(self, vid):
        stage = self.base / 'stage'
        self.asset = write_asset(stage, vid.encode(), 'txt')
        single = self.base / (vid + '.html')
        single.write_text('<p>Offline ' + vid + '</p>')
        (stage / 'index.html').write_text('<p>Web ' + vid + '</p>')
        write_web_manifest(stage, vid, single, [self.asset])
        self.config['versions'].append(dict(id=vid, source=single.name))
        self.config['currentVersion'] = vid
        manifest = self.base / 'manifest.json'
        manifest.write_text(json.dumps(self.config))
        self.m = pack.package(manifest, self.out, online=True)

    def go(self, action, first=False):
        return client.run(self.c, action, self.out, first)

    def test_automatic_setup_then_first_release_and_new_chat_reuse(self):
        home = self.base / 'personal'
        home.mkdir()
        workspace = self.base / 'workspace'
        workspace.mkdir()
        args = ['--project-root', str(workspace), '--package', str(self.out)]
        with patch.object(Path, 'home', return_value=home):
            self.assertEqual(setup.connect(setup.parser().parse_args(['discover', *args]))['state'], 'unbound')
            status = setup.connect(setup.parser().parse_args([
                'connect', *args, '--ssh-host', self.c['sshHost'], '--ssh-user', self.c['sshUser'],
                '--site-root', str(self.www), '--releases-root', str(self.store),
                '--public-url', self.c['publicUrl']]))
            self.assertTrue(status['first'])
            self.assertFalse(self.live.exists())
            c = client.load_profile(status['profile'])
            self.assertEqual(client.run(c, 'plan', self.out)['state'], 'create')
            self.assertEqual(client.run(c, 'publish', self.out, first=True)['state'], 'published')
            found = setup.connect(setup.parser().parse_args(['discover', *args]))
            self.assertEqual(found['profile'], status['profile'])
            self.assertEqual(client.run(client.load_profile(found['profile']), 'plan', self.out)['state'], 'unchanged')
            self.assertEqual(list(workspace.iterdir()), [])
            self.assertEqual(len(list(home.rglob('*.json'))), 1)

    def test_real_package_and_incremental_switch(self):
        (self.out / 'private-notes.txt').write_text('local only')
        self.assertEqual(self.go('check')['state'], 'ready')
        self.assertEqual(self.go('plan', True)['state'], 'create')
        self.assertEqual(list(self.store.iterdir()), [])
        self.assertFalse(self.live.exists())
        with self.assertRaises(ValueError):
            self.go('publish')
        self.assertEqual(self.go('publish', True)['state'], 'published')
        v1, asset = self.live.resolve(), self.asset
        self.assertFalse((v1 / 'private-notes.txt').exists())
        self.assertNotIn(b'example.invalid', (v1 / 'delivery.json').read_bytes())
        self.assertEqual(self.go('publish')['uploadedBytes'], 0)
        self.make('v2')
        with self.assertRaises(ValueError):
            self.go('publish', True)
        self.assertEqual(self.go('plan')['state'], 'update')
        report = self.go('publish')
        self.assertEqual(report['newFiles'], 2)
        self.assertEqual(report['reused'], 1)
        self.assertNotEqual(v1, self.live.resolve())
        self.assertEqual((self.live / asset).read_bytes(), b'v1')
        self.assertEqual((v1 / 'index.html').read_text(), '<p>Web v1</p>')
        self.assertEqual(self.go('verify')['state'], 'verified')

    def test_bad_input_never_connects(self):
        with patch.object(client, 'request') as request:
            with self.assertRaises(ValueError):
                client.run({**self.c, 'projectId': 'different'}, 'publish', self.out, True)
            secret = self.base / 'different'
            secret.write_bytes((self.out / self.asset).read_bytes())
            (self.out / self.asset).unlink()
            (self.out / self.asset).symlink_to(secret)
            with self.assertRaises(ValueError):
                self.go('publish', True)
            request.assert_not_called()

    def test_existing_public_url_cannot_be_taken_over(self):
        self.live.mkdir()
        (self.live / 'index.html').write_text('owned by a different project')
        with self.assertRaisesRegex(ValueError, 'already serves'):
            client.check_vacant(self.c['publicUrl'])

    def test_changed_after_publish_is_not_reused(self):
        self.go('publish', True)
        (self.live / 'index.html').write_text('unexpected')
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            server.current(self.c)

    def test_failure_rolls_back_without_changing_other_entry(self):
        self.go('publish', True)
        saved = self.live.resolve()
        self.make('v2')
        self.http.fail_on = '/example/' + self.asset
        with self.assertRaisesRegex(ValueError, 'SSH failed'):
            self.go('publish')
        self.assertEqual(self.live.resolve(), saved)
        self.assertEqual((self.live / 'index.html').read_text(), '<p>Web v1</p>')

    def test_unmanaged_path_and_wrong_account(self):
        self.live.mkdir()
        (self.live / 'index.html').write_text('existing site')
        with self.assertRaisesRegex(ValueError, 'outside this publisher'):
            server.current(self.c)
        with self.assertRaisesRegex(ValueError, 'Unexpected remote account'):
            server.current({**self.c, 'sshUser': 'anotherpublisher'})
        self.assertEqual((self.live / 'index.html').read_text(), 'existing site')

    def test_history_rollback_and_path_traversal_rejected(self):
        first = self.m
        self.make('v2')
        self.assertEqual(len(server.delta(self.m, first, self.c)), 2)
        for name in ['../../outside', 'a/hidden', '/etc/example', 'versions/../example']:
            changed = copy.deepcopy(self.m)
            changed['versions'][0]['url'] = name
            with self.assertRaises(ValueError):
                server.inventory(changed, self.c)
        changed = copy.deepcopy(self.m)
        changed['versions'][0]['title'] = 'modified'
        with self.assertRaisesRegex(ValueError, 'history'):
            server.delta(changed, first, self.c)
        with self.assertRaisesRegex(ValueError, 'version ID'):
            server.delta(first, self.m, self.c)

    def test_stale_plan_cannot_overwrite_a_newer_release(self):
        self.go('publish', True)
        saved = self.live.resolve()
        self.make('v2')
        send = client.request

        def stale(c, bundle=None, before=None):
            return send(c) if bundle is None else send(c, bundle, '0'*64)

        with patch.object(client, 'request', side_effect=stale):
            with self.assertRaisesRegex(ValueError, 'SSH failed'):
                self.go('publish')
        self.assertEqual(self.live.resolve(), saved)


if __name__ == '__main__':
    unittest.main()
