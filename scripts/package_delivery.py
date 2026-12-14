"""Package frozen HTML versions and a stable entry. Stdlib; one writer per output.

Preflight before writes; immutable assets first, mutable entries last. Caught
write failures restore mutable files. This is not a crash-safe multi-file commit.
"""
import argparse
import copy
import hashlib
import html
import json
import os
from pathlib import Path
import re
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stage_bytes(path, data, purpose):
    """Allocate and write on the destination filesystem before replacing files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '-' + purpose + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        return Path(name)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def atomic(path, data):
    temporary = stage_bytes(path, data, 'new')
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def commit_mutable(files):
    # Prepare both directions before switching even the first live entry.
    # Rollback uses rename/unlink only; it never allocates another data file.
    staged, backups, written, retain = {}, {}, [], set()
    try:
        for path, data in files.items():
            staged[path] = stage_bytes(path, data, 'new')
            backups[path] = stage_bytes(path, path.read_bytes(), 'rollback') if path.exists() else None
        for path, temporary in staged.items():
            os.replace(temporary, path)
            written.append(path)
    except BaseException as original_error:
        failures = []
        for path in reversed(written):
            backup = backups[path]
            try:
                if backup is None:
                    path.unlink(missing_ok=True)
                else:
                    os.replace(backup, path)
            except OSError as rollback_error:
                if backup is not None:
                    retain.add(backup)
                failures.append(f'{path}: {rollback_error}; recovery file: {backup}')
        if failures:
            raise RuntimeError('Rollback incomplete; preserve recovery files: ' + '; '.join(failures)) from original_error
        raise
    finally:
        for temporary in list(staged.values()) + [p for p in backups.values() if p is not None]:
            if temporary not in retain:
                temporary.unlink(missing_ok=True)


def package(config, out):
    config, out = Path(config), Path(out)
    cfg = json.loads(config.read_text(encoding='utf-8'))
    previous_path = out / 'delivery.json'
    previous = json.loads(previous_path.read_text(encoding='utf-8')) if previous_path.exists() else {}
    require(re.fullmatch(r'[a-z0-9-]+', cfg['projectId']), 'Invalid project ID')
    require(not previous or previous['projectId'] == cfg['projectId'], 'Output belongs to another project')
    aliases = list(dict.fromkeys(previous.get('legacyLatestAliases', []) + cfg.get('legacyLatestAliases', [])))
    for rel in aliases:
        require(isinstance(rel, str) and re.fullmatch(r'versions/[a-z0-9-]+/index\.html', rel), 'Unsafe legacy alias')

    def output_path(rel):
        path = Path(rel)
        require(not path.is_absolute() and '..' not in path.parts, 'Unsafe output path')
        target = out / path
        require(target.resolve().is_relative_to(out.resolve()), 'Output path escapes directory')
        return target

    def source_bytes(value):
        path = Path(value)
        return (path if path.is_absolute() else config.parent / path).read_bytes()

    immutable = {}

    def reserve(rel, data):
        path = output_path(rel)
        require(path not in immutable or immutable[path] == data, 'Conflicting immutable output')
        require(not path.exists() or path.read_bytes() == data, 'Immutable file differs: ' + rel)
        immutable[path] = data

    records = {v['id']: copy.deepcopy(v) for v in previous.get('versions', [])}
    require(len(records) == len(previous.get('versions', [])), 'Duplicate saved version ID')
    bodies = {}
    for vid, record in records.items():
        data = output_path(record['url']).read_bytes()
        require(digest(data) == record['sha256'], 'Historical hash mismatch: ' + vid)
        bodies[vid] = data
        if record.get('presentationUrl'):
            display = output_path(record['presentationUrl']).read_bytes()
            expected = record.get('presentationSha256')
            if expected:
                require(digest(display) == expected, 'Historical presentation hash mismatch: ' + vid)
            else:
                # Older packages recorded the first 12 digest characters in the filename.
                require(Path(record['presentationUrl']).stem.endswith('-' + digest(display)[:12]),
                        'Historical presentation hash mismatch: ' + vid)
                record['presentationSha256'] = digest(display)

    declared = set()
    for version in cfg['versions']:
        vid = version['id']
        require(re.fullmatch(r'[a-z0-9-]+', vid) and vid not in declared, 'Invalid or duplicate version ID')
        declared.add(vid)
        data = source_bytes(version['source'])
        sha = digest(data)
        metadata = {k: v for k, v in version.items()
                    if k not in {'source', 'presentationSource', 'url', 'sha256', 'presentationUrl', 'presentationSha256'}}
        if vid in records:
            record = records[vid]
            require(record['sha256'] == sha, 'Version content is frozen; use a new version ID: ' + vid)
            for key, value in metadata.items():
                require(record.get(key) == value, 'Version metadata is frozen: ' + vid + '/' + key)
        else:
            record = metadata | {'url': f'versions/{vid}-{sha[:12]}/index.html', 'sha256': sha}
            record.setdefault('figma', copy.deepcopy(cfg['figma']))
            records[vid] = record
        if version.get('presentationSource'):
            display = source_bytes(version['presentationSource'])
            if vid in bodies:
                require(record.get('presentationSha256') == digest(display),
                        'Historical presentation is frozen; use a new version ID: ' + vid)
            else:
                view = f'views/{vid}-{digest(display)[:12]}.html'
                reserve(view, display)
                record.update(presentationUrl=view, presentationSha256=digest(display))
        bodies[vid] = data

    require(cfg['currentVersion'] in records, 'Current version is missing')
    archives = copy.deepcopy(previous.get('legacyArchives', {}))
    for rel, archive in archives.items():
        require(digest(output_path(archive['url']).read_bytes()) == archive['sha256'],
                'Legacy archive hash mismatch: ' + rel)
    for vid, record in records.items():
        rel = record['url']
        if rel in aliases:
            archive = 'snapshots/' + rel
            reserve(archive, bodies[vid])
            archives[rel] = {'url': archive, 'sha256': digest(bodies[vid])}
            record['url'] = archive
        else:
            reserve(rel, bodies[vid])
    # Preserve old shared links even if they were not in the version manifest.
    for rel in aliases:
        path = output_path(rel)
        if rel not in archives and path.exists():
            data = path.read_bytes()
            archive = 'snapshots/' + rel
            reserve(archive, data)
            archives[rel] = {'url': archive, 'sha256': digest(data)}

    # Node bindings of already recorded versions are historical metadata too.
    nodes = copy.deepcopy(previous.get('nodes', []))
    node_map = {(n.get('version'), n.get('view'), n['id']): n for n in nodes}
    for node in cfg.get('nodes', []):
        key = (node.get('version'), node.get('view'), node['id'])
        if key in node_map:
            require(node_map[key] == node, 'Recorded node binding is frozen; use a new version/node ID')
        else:
            nodes.append(copy.deepcopy(node))
            node_map[key] = node
    manifest = {'schemaVersion': 1, 'projectId': cfg['projectId'], 'title': cfg['title'],
                'currentVersion': cfg['currentVersion'], 'figma': cfg['figma'],
                'versions': list(records.values()), 'nodes': nodes, 'baseUrl': cfg.get('baseUrl'),
                'legacyLatestAliases': aliases, 'legacyArchives': archives, 'publicationStatus': 'prepared'}
    landing = ('<!doctype html><meta charset="utf-8"><title>' + html.escape(cfg['title']) +
               '</title><script>location.replace("../../"+location.search+location.hash)</script>'
               '<a href="../../">打开最新项目</a>').encode('utf-8')
    mutable = {output_path(rel): landing for rel in aliases}
    # Read the verified original bytes, never a URL which may now be an alias.
    mutable[out / 'index.html'] = bodies[cfg['currentVersion']]
    mutable[previous_path] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    for path, data in immutable.items():
        if not path.exists():
            atomic(path, data)
    commit_mutable(mutable)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    result = package(args.manifest, args.out)
    print(json.dumps({'project': result['projectId'], 'versions': len(result['versions']),
                      'out': str(args.out), 'publicationStatus': 'prepared'}, ensure_ascii=False))
