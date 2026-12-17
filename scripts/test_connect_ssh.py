"""No remote login, secret material or home-directory changes in these tests."""
import json
import os
from pathlib import Path
import pwd
import tempfile
import unittest
from unittest.mock import patch

import connect_ssh as setup
import publish_ssh as client


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / 'developer'
        self.ssh = self.home / '.ssh'
        self.ssh.mkdir(parents=True)
        self.project = self.root / 'workspace'
        self.project.mkdir()
        use_home = patch.object(Path, 'home', return_value=self.home)
        use_home.start()
        self.addCleanup(use_home.stop)
        self.url = 'https://preview.example.invalid/demo/'
        self.args = ['--project-root', str(self.project), '--project-id', 'demo']
        self.site = ['--public-url', self.url, '--site-root', '/srv/site', '--releases-root', '/srv/versions']
        self.direct = ['--ssh-host', 'preview.example.invalid', '--ssh-user', 'publisher']
        self.settings = 'hostname preview.example.invalid\nuser publisher\nport 2222\nstricthostkeychecking true\n'
        self.path = client.profile_path(setup.binding_name(self.project, 'demo'))

    def call(self, action, *extra):
        return setup.connect(setup.parser().parse_args([action, *self.args, *extra]))

    def test_only_url_matches_without_network_or_file_writes(self):
        (self.ssh / 'config').write_text(
            'Host unrelated\n HostName another.invalid\n'
            'Host demo-a demo-b\n HostName preview.example.invalid\n'
            'Host *\n HostName preview.example.invalid\n')
        output = self.project / 'final'
        output.mkdir()
        (output / 'delivery.json').write_text(json.dumps(
            dict(schemaVersion=1, projectId='demo', baseUrl=self.url)))
        self.args = ['--project-root', str(self.project), '--package', str(output)]
        with patch.object(client.subprocess, 'check_output') as probe, patch.object(client, 'request') as ssh:
            found = self.call('discover')
            self.assertEqual(found['matchingAliases'], ['demo-a', 'demo-b'])
            self.assertEqual(found['state'], 'unbound')
            self.assertIn('authorized_ssh_target', self.call('connect')['missing'])
            self.assertIn('public_url', self.call('connect')['missing'])
            with self.assertRaisesRegex(ValueError, 'differs from package'):
                self.call('connect', '--public-url', 'https://other.invalid/demo/')
            probe.assert_not_called()
            ssh.assert_not_called()
        self.assertFalse(self.path.parent.exists())

    def test_alias_resolved_checked_and_saved_only_once(self):
        with patch.object(client.subprocess, 'check_output', return_value=self.settings), \
                patch.object(client, 'request', return_value={'manifest':None}) as ssh, \
                patch.object(client, 'check_vacant') as url:
            status = self.call('connect', *self.site, '--ssh-alias', 'design')
            self.assertTrue(status['first'])
            ssh.assert_called_once()
            url.assert_called_once_with(self.url)
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
            c = client.load_profile(status['profile'])
            self.assertEqual((c['sshUser'], c['sshPort']), ('publisher', 2222))
            self.assertEqual(self.call('discover')['profile'], status['profile'])
            self.assertEqual(self.call('discover')['state'], 'bound')
            ssh.assert_called_once()
            with self.assertRaisesRegex(ValueError, 'Conflicting'):
                self.call('connect', '--ssh-user', 'someoneelse')
            self.assertEqual(client.load_profile(status['profile']), c)
            with self.assertRaises(FileExistsError):
                client.save_new(status['profile'], {})
        other = self.root / 'anotherproject'
        other.mkdir()
        self.args[1] = str(other)
        self.assertEqual(self.call('discover')['state'], 'unbound')

    def test_no_binding_on_host_identity_or_access_failure(self):
        with patch.object(client.subprocess, 'check_output', return_value=self.settings), \
                patch.object(client, 'request') as remote:
            with self.assertRaisesRegex(ValueError, 'Conflicting'):
                self.call('connect', *self.site, '--ssh-alias', 'design', '--ssh-host', 'other.invalid')
            remote.assert_not_called()
            remote.side_effect = ValueError('not authorized')
            with self.assertRaisesRegex(ValueError, 'not authorized'):
                self.call('connect', *self.site, *self.direct)
            self.assertFalse(self.path.exists())
        with patch.object(client, 'request', return_value={'manifest':None}), \
                patch.object(client, 'check_vacant', side_effect=ValueError('occupied')):
            with self.assertRaisesRegex(ValueError, 'occupied'):
                self.call('connect', *self.site, *self.direct)
            self.assertFalse(self.path.exists())

    def test_preapproved_direct_host_without_global_ssh_changes(self):
        with patch.object(client, 'request', return_value={'manifest':None}), patch.object(client, 'check_vacant'):
            self.assertEqual(self.call('connect', *self.site, '--ssh-host', 'preview.example.invalid')['missing'],
                             ['ssh_user'])
            status = self.call('connect', *self.site, *self.direct, '--ssh-port', '2222')
        c = client.load_profile(status['profile'])
        with patch.object(client.subprocess, 'check_output', return_value=self.settings):
            command = client.ssh_command(c)
        self.assertEqual(command[command.index('-l')+1], 'publisher')
        self.assertEqual(command[command.index('-p')+1], '2222')
        self.assertFalse((self.ssh / 'config').exists())

    def test_identity_is_only_selected_locally(self):
        key = self.ssh / 'profile-key'
        key.touch(mode=0o600)
        (self.ssh / 'profile-key.pub').touch()
        with patch.object(client, 'request', return_value={'manifest': None}), patch.object(client, 'check_vacant'):
            with self.assertRaisesRegex(ValueError, 'identity name'):
                self.call('connect', *self.site, *self.direct, '--identity-name', '../other')
            status = self.call('connect', *self.site, *self.direct, '--identity-name', key.name)
        c = client.load_profile(status['profile'])
        with patch.object(client.subprocess, 'check_output', return_value=self.settings.replace('2222','22')):
            command = client.ssh_command(c)
        self.assertIn('IdentitiesOnly=yes', command)
        self.assertEqual(command[command.index('-i')+1], str(key))
        self.assertNotIn(key.name, command[-1])

    def test_malformed_stored_binding_cannot_fall_back(self):
        client.save_new(setup.binding_name(self.project, 'demo'), {'projectId':'demo'})
        with patch.object(client, 'request') as remote:
            with self.assertRaises(ValueError):
                self.call('connect', *self.site, *self.direct)
            remote.assert_not_called()

    @unittest.skipIf(os.geteuid() == 0, 'Use an ordinary account')
    def test_explicit_profile_never_retargets_a_different_project(self):
        user = pwd.getpwuid(os.geteuid()).pw_name
        client.save_new('approved', dict(sshHost='example.invalid', sshAlias='sender',
                        sshUser=user, sshPort=22, publicUrl=self.url,
                        siteRoot='/srv/site', releasesRoot='/srv/store', projectId='demo'))
        self.args[-1] = 'other'
        with patch.object(client, 'request') as ssh:
            with self.assertRaisesRegex(ValueError, 'Different project'):
                self.call('connect', '--profile', 'approved')
            ssh.assert_not_called()


if __name__ == '__main__':
    unittest.main()
