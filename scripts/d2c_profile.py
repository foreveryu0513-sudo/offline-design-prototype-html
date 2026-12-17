"""Remember a project's UI rules locally. Nothing from this cache goes into a demo."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _read(path):
    data = path.read_bytes()
    if not data.strip() or len(data) > 2_000_000 or b'\0' in data:
        raise ValueError('Expected a nonempty UTF-8 project rule file (up to 2 MB)')
    data.decode('utf-8-sig')
    return data


def resolve(project, module='default', *, scope='default', rule=None, ordinary=False, asked=False, cache=None):
    """Explicit decisions win. Never discover rules outside the given project."""
    root = Path(project).resolve(strict=True)
    if not root.is_dir() or not module.strip() or not scope.strip() or sum([ordinary, asked, rule is not None]) > 1:
        raise ValueError('Provide a project directory, one stable module and one choice')
    base = Path(cache) if cache else Path.home()/'.config'/'offline-design-prototype-html'/'d2c'
    def location(key):
        return base / _hash(json.dumps([str(root), scope, key]).encode())
    folder = location(module)
    state = folder/'choice.json'

    def store(path, data):
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
            f.write(data)
        os.replace(f.name, path)

    def bind(path):
        data = _read(path)
        saved = folder/(_hash(data)+'.md')
        if not saved.exists() or saved.read_bytes() != data:
            store(saved, data)
        choice = {'mode':'d2c', 'source':str(path), 'sha256':_hash(data)}
        if not state.exists() or json.loads(state.read_text()) != choice:
            store(state, json.dumps(choice).encode())
        return dict(choice, rule=str(path), ask=False)

    if ordinary:
        store(state, b'{"mode":"ordinary"}')
        return {'mode':'ordinary', 'ask':False}
    if rule is not None:
        return bind((root/Path(rule)).resolve(strict=True))
    old = json.loads(state.read_text()) if state.is_file() else {}
    if asked and not old:
        store(state, b'{"mode":"pending"}')
        old = {'mode':'pending'}
    if old.get('mode') == 'd2c':
        path = Path(old['source'])
        if path.is_file():
            return bind(path)
        cached = folder/(old['sha256']+'.md')
        if cached.is_file() and _hash(_read(cached)) == old['sha256']:
            return dict(old, rule=str(cached), cached=True, ask=False)
        raise ValueError('The source and verified local rule copy are unavailable')
    if old.get('mode') == 'ordinary':
        return {'mode':'ordinary', 'ask':False}
    if module != 'default':
        # An override is optional. Inherit only from this business, never a sibling.
        return resolve(root, scope=scope, cache=base)
    if scope == 'default':
        paths = [root/'design-delivery'/'rule-project.md', root/'rule-project.md']
        paths = [p for p in paths if p.is_file() and p.resolve().is_relative_to(root)]
        if paths and len({_hash(_read(p)) for p in paths}) == 1:
            return bind(paths[0].resolve())
    if old.get('mode') == 'pending':
        return {'mode':'ordinary', 'ask':False, 'provisional':True}
    return {'mode':'unconfigured', 'ask':True}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--project', required=True)
    cli.add_argument('--scope', default='default')
    cli.add_argument('--module', default='default')
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--rule')
    group.add_argument('--ordinary', action='store_true')
    group.add_argument('--asked', action='store_true', help='Remember that this project was already asked')
    print(json.dumps(resolve(**vars(cli.parse_args())), ensure_ascii=False))
