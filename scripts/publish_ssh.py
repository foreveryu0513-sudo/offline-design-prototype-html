#!/usr/bin/env python3
"""SSH publisher for the standard --online package. No default target."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from urllib.error import HTTPError
from urllib.request import build_opener

if __package__:
    from . import ssh_release as release
else:
    import ssh_release as release

require = release.require
FIELDS = ('projectId', 'sshAlias', 'sshHost', 'sshUser', 'sshPort', 'publicUrl', 'siteRoot', 'releasesRoot')


def profile_path(name):
    require(release.SLUG.fullmatch(name), 'Choose a simple local profile name')
    return Path.home() / '.config' / 'html-delivery' / (name + '.json')


def create_profile(name):
    template = {key: '' for key in FIELDS}
    template.update(projectId=name, sshPort=22)
    return save_new(name, template)


def save_new(name, data):
    """Install a complete local profile without replacing an existing binding."""
    path = profile_path(name)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(not path.parent.is_symlink() and path.parent.stat().st_uid == os.getuid()
            and not path.parent.stat().st_mode & 0o022, 'Unsafe personal configuration directory')
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8') as f:
        f.write(json.dumps(data, indent=2) + '\n')
        f.flush()
        os.link(f.name, path)
    return path


def load_profile(name):
    path = profile_path(name)
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, 'Missing or unsafe personal profile. Run automatic setup.')
    return validate_profile(json.loads(path.read_text(encoding='utf-8')))


def validate_profile(c):
    require(set(c) - {'direct', 'identityName'} == set(FIELDS) and
            all(isinstance(c[k], str) and c[k] for k in FIELDS if k != 'sshPort'),
            'Complete the profile first. Do not store credentials or extra fields here.')
    require('direct' not in c or (c['direct'] is True and c['sshHost'] == c['sshAlias']),
            'Invalid direct SSH destination')
    if 'identityName' in c:
        identity_path(c['identityName'])
    require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', c['sshAlias'])
            and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]*', c['sshHost'])
            and type(c['sshPort']) is int and 1 <= c['sshPort'] <= 65535, 'Invalid SSH target')
    release.validate_target(c)
    return c


def identity_path(name):
    """Only reference a user-selected local identity. OpenSSH owns key access."""
    require(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,150}', name), 'Invalid local identity name')
    path = Path.home() / '.ssh' / name
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077 and Path(str(path) + '.pub').is_file(),
            'Use an approved identity pair in the personal SSH directory')
    return path


def ssh_settings(alias, direct=None):
    require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', alias), 'Invalid SSH alias')
    cmd = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
           '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes', '-o', 'ForwardX11=no',
           '-o', 'ControlPath=none', '-o', 'PreferredAuthentications=publickey',
           '-o', 'ConnectTimeout=7', '-o', 'ConnectionAttempts=1']
    if direct is not None:
        cmd.extend(['-l', direct['sshUser'], '-p', str(direct['sshPort'])])
    result = subprocess.check_output(cmd + ['-G', alias], text=True, timeout=12)
    fields = {row.split(' ', 1)[0]: row.split(' ', 1)[1] for row in result.splitlines() if ' ' in row}
    require(fields.get('stricthostkeychecking') in ('yes', 'true') and
            fields.get('userknownhostsfile') not in ('none', '/dev/null'), 'Require verified SSH host keys')
    return cmd, fields


def ssh_command(c):
    cmd, fields = ssh_settings(c['sshAlias'], c if c.get('direct') else None)
    for attr, key in [('hostname', 'sshHost'), ('user', 'sshUser'), ('port', 'sshPort')]:
        require(fields.get(attr) == str(c[key]), 'SSH alias differs from local profile: ' + attr)
    if 'identityName' in c:
        cmd.extend(['-o', 'IdentitiesOnly=yes', '-i', str(identity_path(c['identityName']))])
    # Only installed receiver code becomes a command. All profile and package data go on stdin.
    source = Path(release.__file__).with_suffix('.py').read_text(encoding='utf-8')
    return cmd + [c['sshAlias'], 'python3 -I -B -c ' + shlex.quote(source)]


def request(c, bundle=None, before=None):
    target = {k: c[k] for k in ('projectId', 'publicUrl', 'siteRoot', 'releasesRoot', 'sshUser')}
    header = dict(action='check', target=target)
    if bundle is not None:
        with bundle.open('rb') as f:
            header.update(action='publish', before=before, sha256=release.checksum(f))
    with tempfile.TemporaryFile() as payload:
        payload.write((json.dumps(header) + '\n').encode())
        if bundle is not None:
            with bundle.open('rb') as f:
                shutil.copyfileobj(f, payload, release.CHUNK)
        payload.seek(0)
        result = subprocess.run(ssh_command(c), stdin=payload, stdout=subprocess.PIPE,
                                timeout=180 if bundle is not None else 20)
        require(not result.returncode, 'SSH failed. Check the message above. Verify the live state before any retry.')
        return json.loads(result.stdout)


def validate_package(root, c):
    require(root.is_dir() and not root.is_symlink(), 'Use the tested --online directory')
    raw = release.regular(root, 'delivery.json').read_bytes()
    m = json.loads(raw)
    hashes = release.inventory(m, c)
    hashes.update({'index.html': m['web']['webSha256'], 'delivery.json': release.digest(raw)})
    for name, sha in hashes.items():
        release.verify_file(root, name, sha)
    for alias in m.get('legacyLatestAliases', []):
        hashes[alias] = release.digest(release.regular(root, alias).read_bytes())
    return m, hashes


def check_vacant(url):
    opener = build_opener(release.NoRedirect())
    for path in ('', 'delivery.json'):
        try:
            with opener.open(url + path, timeout=10):
                raise ValueError('URL already serves content. Do not take over another site.')
        except HTTPError as exc:
            if exc.code != 404:
                raise
            exc.close()


def run(c, action, root=None, first=False):
    require(action in ('check', 'plan', 'verify', 'publish'), 'Invalid action')
    require(not first or action in ('plan', 'publish'), 'Use --first for initial plans or publications only')
    if action != 'check':
        require(root is not None, 'Specify --package')
        meta, hashes = validate_package(root, c)
    server = request(c)
    old = server['manifest']
    report = dict(project=c['projectId'], url=c['publicUrl'], uploadedBytes=0)
    if action == 'check':
        return dict(report, state='ready', currentVersion=old['currentVersion'] if old else None)
    added = release.delta(meta, old, c)
    same = old == meta
    if action == 'verify' or same:
        require(same and server['before'] == hashes['delivery.json'], 'Expected build is not live')
        checks = hashes if action == 'verify' else {k: hashes[k] for k in ('index.html','delivery.json',*meta.get('legacyLatestAliases', []))}
        release.audit(c['publicUrl'], checks)
        return dict(report, state='verified' if action == 'verify' else 'unchanged')
    if action == 'publish' or first:
        require((old is None) == first, 'Use --first only for an empty entry; remove it for updates')
    if old:
        release.audit(c['publicUrl'], {'delivery.json': server['before'], 'index.html': old['web']['webSha256']})
    else:
        check_vacant(c['publicUrl'])
    sent = set(added) | {'delivery.json', 'index.html'} | set(meta.get('legacyLatestAliases', []))
    report.update(version=meta['currentVersion'], newFiles=len(added),
                  plannedBytes=sum((root / name).stat().st_size for name in sent))
    if action == 'plan':
        return dict(report, state='create' if old is None else 'update')
    with tempfile.TemporaryDirectory() as temp:
        bundle = Path(temp) / 'increment.zip'
        with zipfile.ZipFile(bundle, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for name in sorted(sent):
                src = release.verify_file(root, name, hashes[name])
                z.write(src, name)
        result = request(c, bundle, server['before'])
        require(result.get('state') == 'published', 'No publication receipt. Run verify before retrying.')
        report.update(result, uploadedBytes=bundle.stat().st_size)
    release.audit(c['publicUrl'], {k: hashes[k] for k in ('index.html', 'delivery.json')})
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['init', 'check', 'plan', 'publish', 'verify'])
    p.add_argument('--profile', required=True, help='Local profile name under ~/.config/html-delivery/')
    p.add_argument('--package', type=Path, help='Output of package_delivery.py --online')
    p.add_argument('--first', action='store_true', help='Require a vacant path; mandatory to publish a new entry')
    args = p.parse_args()
    if args.action in ('init', 'check') and (args.first or args.package):
        p.error('init and check only need --profile')
    if args.action == 'init':
        print('Created a blank local profile. No connection made:', create_profile(args.profile))
        return
    c = load_profile(args.profile)
    print(json.dumps(run(c, args.action, args.package, args.first), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        # Never print a failed SSH command with the full receiver source.
        detail = 'SSH timeout or configuration failure' if isinstance(exc, subprocess.SubprocessError) else str(exc)
        print('STOP:', detail, file=sys.stderr)
        if 'publish' in sys.argv[1:]:
            print('If transfer started, check the active version before retrying.', file=sys.stderr)
        sys.exit(1)
