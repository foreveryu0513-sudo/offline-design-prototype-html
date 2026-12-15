"""Helpers for project renderers producing static, on-demand web bundles.

The renderer owns navigation and decides when to attach URLs. Only explicitly
listed resources enter a release. No project names or HTML rewriting here.
"""
import hashlib
import json
from pathlib import Path
import re


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_path(root, rel):
    """Allow unambiguous, relative asset URLs only. Never follow symlinks."""
    require(isinstance(rel, str) and
            re.fullmatch(r'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)+', rel)
            and rel.split('/')[0].lower() not in {'versions', 'views', 'snapshots'},
            f'Unsafe web asset path: {rel}')
    path = Path(root)
    for piece in rel.split('/'):
        path = path / piece
        require(not path.is_symlink(), f'Symlink in web asset path: {rel}')
    return path


def write_asset(root, data, extension):
    """Return the URL to use when the renderer needs this resource."""
    require(re.fullmatch(r'[a-z0-9]+', extension), 'Invalid extension')
    rel = 'media/' + digest(data) + '.' + extension
    path = checked_path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == data, f'Existing asset differs: {rel}')
    else:
        with path.open('xb') as stream:
            stream.write(data)
    return rel


def checked_assets(root, assets, deferred):
    require(isinstance(assets, dict), 'Expected a web asset hash map')
    require(isinstance(deferred, list) and all(isinstance(v, str) and v in assets for v in deferred),
            'Deferred resources must be in the asset list')
    for rel, expected in assets.items():
        path = checked_path(root, rel)
        require(path.is_file(), f'Missing web asset: {rel}')
        data = path.read_bytes()
        actual = digest(data)
        require(actual == expected, f'Web asset hash mismatch: {rel}')
        require(actual[:12] in rel, f'Use a content-hashed URL for {rel}')
        yield rel, data


def write_web_manifest(root, version, offline, files, deferred=()):
    """Bind a renderer's index.html and allowlisted files to a frozen export."""
    root = Path(root)
    entry = root / 'index.html'
    require(not entry.is_symlink() and entry.is_file(), 'Missing or symlinked web entry')
    require(not entry.samefile(offline), 'Use separate offline and web entry files')
    offline_data = Path(offline).read_bytes()
    require(offline_data.strip(), 'Empty offline snapshot')
    assets = {rel: digest(checked_path(root, rel).read_bytes()) for rel in sorted(set(files))}
    web = {'version': version, 'offlineSha256': digest(offline_data),
           'webSha256': digest(entry.read_bytes()), 'assets': assets,
           'deferred': sorted(set(deferred))}
    read_entry(root, web, version, web['offlineSha256'])
    for _ in checked_assets(root, assets, web['deferred']):
        pass
    target = root / 'web.json'
    require(not target.is_symlink(), 'Symlinked web manifest')
    if target.exists():
        require(not (target.samefile(offline) or target.samefile(entry)),
                'Web manifest would overwrite an input')
    target.write_text(json.dumps(web, indent=2) + '\n', encoding='utf-8')
    return target


def read_entry(root, web, version, offline_sha):
    require(isinstance(web, dict) and set(web) == {
        'version', 'offlineSha256', 'webSha256', 'assets', 'deferred'
    }, 'Invalid web manifest fields')
    require(web['version'] == version, 'Web entry targets a different version')
    require(web['offlineSha256'] == offline_sha, 'Web build does not match the offline snapshot')
    index = Path(root) / 'index.html'
    require(not index.is_symlink() and index.is_file(), 'Missing or symlinked web entry')
    entry = index.read_bytes()
    require(entry.strip() and digest(entry) == web['webSha256'], 'Web entry hash mismatch')
    require(not web['assets'] or web['webSha256'] != offline_sha,
            'The web entry uses separate assets. Supply a self-contained offline snapshot')
    return entry
