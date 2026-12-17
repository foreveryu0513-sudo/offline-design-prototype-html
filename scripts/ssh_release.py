"""Standalone receiver for publish_ssh.py. No shell interpolation of project data.

The local client sends this fixed module to the configured SSH host. Stdin
contains a JSON request followed by a ZIP of data, never executable uploads.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import sys
import tempfile
import zipfile
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.parse import urlsplit

SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,89}')
SHA = re.compile(r'[a-f0-9]{64}')
CHUNK = 1024 * 1024


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checksum(reader):
    state = hashlib.sha256()
    for part in iter(lambda: reader.read(CHUNK), b''):
        state.update(part)
    return state.hexdigest()


def safe_rel(name):
    require(isinstance(name, str) and 0 < len(name) < 1024 and
            all(re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9_.-]*', p) for p in name.split('/')),
            'Unsafe relative file name')
    return name


def regular(root, name):
    path = root
    for piece in safe_rel(name).split('/'):
        path = path / piece
        require(not path.is_symlink(), 'Symbolic link inside package')
    require(path.is_file(), 'Missing file: ' + name)
    return path


def verify_file(root, name, expected):
    path = regular(root, name)
    with path.open('rb') as f:
        require(checksum(f) == expected, 'File digest mismatch: ' + name)
    return path


def validate_target(c):
    slug = c['projectId']
    require(SLUG.fullmatch(slug), 'Invalid project ID')
    require(re.fullmatch(r'[a-z_][a-z0-9_-]{0,62}', c['sshUser']) and c['sshUser'] != 'root',
            'Use a non-root publishing account')
    url = c['publicUrl']
    parts = urlsplit(url)
    require(parts.scheme in ('https', 'http') and parts.hostname and parts.port != 0 and not parts.username and
            '@' not in parts.netloc and not parts.query and not parts.fragment and
            not any(ch.isspace() for ch in url) and parts.path.endswith('/' + slug + '/') and
            parts.path.startswith('/') and url == parts.geturl(), 'Expected the fixed project URL ending in /project-id/')
    safe_rel(parts.path[1:-1])
    for field in ('siteRoot', 'releasesRoot'):
        value = c[field]
        require(value.startswith('/') and str(Path(value)) == value and len(Path(value).parts) >= 3,
                'Use dedicated absolute site and release directories')
        safe_rel(value[1:])
    web, storage = Path(c['siteRoot']), Path(c['releasesRoot'])
    require(web != storage and web not in storage.parents and storage not in web.parents,
            'Keep releases outside the web tree')
    return web / slug, storage / slug


def asset_path(name, h):
    safe_rel(name)
    require('/' in name and name.split('/')[0] not in ('versions', 'snapshots', 'views')
            and SHA.fullmatch(h) and h[:12] in name, 'Unversioned web asset')


def inventory(m, c):
    require(m['schemaVersion'] == 1 and m['projectId'] == c['projectId'] and
            m.get('baseUrl') in (None, '', c['publicUrl']), 'Wrong project or public URL')
    web = m.get('web')
    require(web and web['version'] == m['currentVersion'] and SHA.fullmatch(web['webSha256']),
            'Build with package_delivery.py --online first')
    files, versions = {}, {}

    def add(rel, sha, prefixes):
        safe_rel(rel)
        require(rel.startswith(prefixes) and SHA.fullmatch(sha) and files.get(rel, sha) == sha,
                'Conflicting or invalid path in manifest')
        files[rel] = sha

    for rec in m['versions']:
        vid = rec['id']
        require(SLUG.fullmatch(vid) and vid not in versions, 'Invalid version')
        versions[vid] = rec['sha256']
        add(rec['url'], rec['sha256'], ('versions/', 'snapshots/'))
        if 'presentationUrl' in rec:
            add(rec['presentationUrl'], rec['presentationSha256'], 'views/')
    require(m['currentVersion'] in versions and versions[m['currentVersion']] == web['offlineSha256'] and
            (not web['assets'] or web['webSha256'] != web['offlineSha256']), 'Unexpected snapshot binding')
    for rec in m.get('legacyArchives', {}).values():
        add(rec['url'], rec['sha256'], 'snapshots/')
    for name, h in web['assets'].items():
        asset_path(name, h)
        files[name] = h
    require(set(web['deferred']) <= set(web['assets']), 'Missing deferred asset')
    for name in m.get('legacyLatestAliases', []):
        require(re.fullmatch(r'versions/[a-z0-9-]+/index\.html', name) and name not in files,
                'Invalid compatibility link')
    return files


def delta(m, previous, c):
    files = inventory(m, c)
    if previous is None:
        return files
    old = inventory(previous, c)
    if m == previous:
        return {}
    require(m['currentVersion'] not in {v['id'] for v in previous['versions']}, 'Publish a new version ID')
    for key in ('versions', 'nodes'):
        prior = previous.get(key, [])
        require(m.get(key, [])[:len(prior)] == prior, 'Frozen history changed: ' + key)
    require(set(previous.get('legacyLatestAliases', [])) <= set(m.get('legacyLatestAliases', []))
            and all(m.get('legacyArchives', {}).get(k) == v for k, v in previous.get('legacyArchives', {}).items()),
            'Compatibility history changed')
    for name, sha in old.items():
        require(files.get(name) == sha or (name not in files and name in previous['web']['assets']),
                'Immutable file changed or removed: ' + name)
    return {k: h for k, h in files.items() if k not in old}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def audit(url, expected):
    opener = build_opener(NoRedirect())
    for name, sha in expected.items():
        with opener.open(url + ('' if name == 'index.html' else name), timeout=10) as r:
            require(r.status == 200 and checksum(r) == sha, 'HTTP mismatch: ' + name)


def current(c):
    live, store = validate_target(c)
    require(os.geteuid() != 0 and pwd.getpwuid(os.geteuid()).pw_name == c['sshUser'],
            'Unexpected remote account')
    for d in (live.parent, store.parent):
        require(d.is_dir() and d.resolve() == d and os.access(d, os.W_OK | os.X_OK)
                and not (d.stat().st_mode & 0o002), 'Check dedicated publishing directory: ' + str(d))
    require(not store.is_symlink(), 'Invalid release root')
    if store.exists():
        require(store.is_dir() and store.stat().st_uid == os.geteuid() and not store.stat().st_mode & 0o022,
                'Use a private project release directory')
    if not os.path.lexists(str(live)):
        return live, store, None, None
    require(live.is_symlink() and live.lstat().st_uid == os.geteuid(), 'Entry already exists outside this publisher')
    active = live.resolve(strict=True)
    require(active.parent == store and active.is_dir() and active.name.startswith('build-')
            and os.readlink(str(live)) == str(active), 'Refusing to take over a different site')
    raw = regular(active, 'delivery.json').read_bytes()
    m = json.loads(raw)
    inventory(m, c)
    verify_file(active, 'index.html', m['web']['webSha256'])
    receipt = json.loads(regular(store, active.name + '.json').read_bytes())
    require(receipt['manifest'] == digest(raw), 'Unrecognized or changed release')
    return live, store, active, raw


def describe(c):
    _, _, active, raw = current(c)
    return {'active': active.name if active else None, 'before': digest(raw) if raw else None,
            'manifest': json.loads(raw) if raw else None}


def swap(live, target, old):
    if old is None:
        live.symlink_to(target)
        return
    tmp = live.parent / ('.next-' + secrets.token_hex(12))
    tmp.symlink_to(target)
    try:
        require(live.is_symlink() and os.readlink(str(live)) == str(old), 'Concurrent release')
        os.replace(str(tmp), str(live))
    finally:
        if tmp.is_symlink():
            tmp.unlink()


def receive(c, baseline, archive):
    live, store = validate_target(c)
    current(c)
    store.mkdir(mode=0o755, exist_ok=True)
    lock = store / '.write.lock'
    require(not lock.is_symlink(), 'Invalid lock')
    with lock.open('a') as guard, zipfile.ZipFile(archive) as z:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _, _, previous, old_raw = current(c)
        require((digest(old_raw) if old_raw else None) == baseline, 'Server version changed. Plan again.')
        old = json.loads(old_raw) if old_raw else None
        raw = z.read('delivery.json')
        meta = json.loads(raw)
        require(old != meta, 'Already live')
        added = delta(meta, old, c)
        needed = inventory(meta, c)
        aliases = meta.get('legacyLatestAliases', [])
        members = set(added) | set(aliases) | {'delivery.json', 'index.html'}
        require(len(z.namelist()) == len(members) and set(z.namelist()) == members, 'Unexpected ZIP contents')
        retained = {}
        if previous:
            receipt = json.loads(regular(store, previous.name + '.json').read_bytes())
            for name, sha in {**receipt['retained'], **old['web']['assets']}.items():
                asset_path(name, sha)
                if name not in needed:
                    retained[name] = sha
                else:
                    require(needed[name] == sha, 'Asset URL was reused')
        staged = Path(tempfile.mkdtemp(prefix='build-', dir=str(store)))
        stamp = store / (staged.name + '.json')
        try:
            for name, sha in {**needed, **retained}.items():
                if name in added:
                    continue
                source = verify_file(previous, name, sha)
                dest = staged / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(str(source), str(dest))
                except OSError:
                    shutil.copyfile(str(source), str(dest))
                    verify_file(staged, name, sha)
            expected = {**added, 'index.html': meta['web']['webSha256'], 'delivery.json': digest(raw)}
            for name in members:
                path = staged / safe_rel(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as source, path.open('xb') as out:
                    shutil.copyfileobj(source, out, CHUNK)
                path.chmod(0o644)
                if name in aliases:
                    expected[name] = digest(path.read_bytes())
                verify_file(staged, name, expected[name])
            staged.chmod(0o755)
            with stamp.open('x') as f:
                json.dump(dict(manifest=digest(raw), retained=retained,
                               previous=previous.name if previous else None), f)
            require(current(c)[2:] == (previous, old_raw), 'Concurrent release')
            swap(live, staged, previous)
        except Exception:
            if not live.is_symlink() or live.resolve() != staged:
                shutil.rmtree(str(staged))
                if stamp.exists():
                    stamp.unlink()
            raise
        try:
            audit(c['publicUrl'], expected)
            require(current(c)[2] == staged, 'Newer release detected')
        except Exception as exc:
            require(live.is_symlink() and os.readlink(str(live)) == str(staged),
                    'Site changed. Refusing to undo a newer release.')
            if previous:
                swap(live, previous, staged)
            else:
                live.unlink()
            require(current(c)[2:] == (previous, old_raw), 'Rollback needs inspection')
            if old:
                audit(c['publicUrl'], {'delivery.json': baseline, 'index.html': old['web']['webSha256']})
            raise ValueError('HTTP verification failed. Prior entry restored.') from exc
        return {'state': 'published', 'newFiles': len(added), 'reused': len(needed)-len(added)}


def main():
    os.umask(0o022)
    stream = sys.stdin.buffer
    request = json.loads(stream.readline(32768))
    c = request['target']
    if request['action'] == 'check':
        result = describe(c)
    else:
        require(request['action'] == 'publish', 'Unknown action')
        with tempfile.TemporaryFile() as f:
            shutil.copyfileobj(stream, f, CHUNK)
            f.seek(0)
            require(checksum(f) == request['sha256'], 'Upload digest mismatch')
            f.seek(0)
            result = receive(c, request['before'], f)
    print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        sys.exit('STOP: ' + str(error))
