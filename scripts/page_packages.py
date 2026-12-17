"""Package one reviewed source tree per page and provide a route-driven download control."""
import base64
import io
import json
from pathlib import Path
import re
import zipfile

from web_delivery import digest, require, write_asset

TEXT = set('vue svelte ts tsx js jsx cjs mjs css less scss sass styl stylus html json md txt svg xml yaml yml lock'.split())
MEDIA = set('png webp avif jpeg jpg gif woff woff2 ttf otf'.split())
BLOCKED = {'node_modules','__pycache__','design-delivery','coverage','rule-project.md',
           'agents.md','skill.md','id_rsa','id_ed25519','credentials.json','secrets.json'}
PRIVATE = re.compile(r'-----BEGIN [\w ]*PRIVATE KEY-----|(?:/Users/|/home/)[^/\s]+/|'
                     r'(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{24,}|'
                     r'(?i:(?:api[_-]?key|access[_-]?token|password|client[_-]?secret)["\x27]?\s*[:=]\s*["\x27][^"\x27\s]{6,}["\x27])')
SLUG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}')


def _source(root, rel):
    require(isinstance(rel, str) and 0 < len(rel) <= 500, 'Invalid file path')
    path = root
    for part in rel.split('/'):
        require(part and not part.startswith('.') and part == part.strip() and
                not part.endswith('.') and not re.search(r'[\\:\x00-\x1f<>|?*"]', part)
                and part.casefold() not in BLOCKED, 'Unsafe source path: '+rel)
        path = path / part
        require(not path.is_symlink(), 'Symlinks are not sources: '+rel)
    ext = path.suffix[1:].lower()
    require(ext in TEXT | MEDIA and path.is_file(), 'Missing or unsupported file: '+rel)
    data = path.read_bytes()
    if ext in TEXT:
        text = data.decode('utf-8-sig')
        require('\0' not in text and not PRIVATE.search(text), 'Review private data: '+rel)
    return data


def page_zip(root, slug, entry, files):
    """Use an explicit list, including any shared modules this page imports."""
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'Expected a page source folder')
    require(isinstance(slug, str) and SLUG.fullmatch(slug), 'Use a safe page slug')
    require(isinstance(files, list) and all(isinstance(s,str) for s in files)
            and len({s.casefold() for s in files}) == len(files), 'Invalid or duplicate paths')
    require(entry in files and Path(entry).suffix.lower() in
            {'.vue','.svelte','.tsx','.ts','.jsx','.js','.html','.mjs'}, 'Missing page source')
    require('README.md' in files, 'Include a README.md for integration')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for rel in sorted(files):
            data = _source(root, rel)
            if rel in (entry,'README.md'):
                require(data.strip(), 'Empty required file: '+rel)
            info = zipfile.ZipInfo(slug+'/'+rel, (2000,1,1,0,0,0))
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def build(pages, routes, version):
    """pages maps slug -> {root,entry,files}. routes maps stable state IDs to slugs."""
    require(isinstance(version,str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}', version),
            'Invalid release version')
    require(isinstance(pages,dict) and pages and isinstance(routes,dict)
            and all(isinstance(k,str) and k.strip() for k in routes)
            and set(routes.values()) == set(pages), 'Missing or unreferenced page')
    require(len({k.casefold() for k in pages}) == len(pages), 'Duplicate package name')
    return {slug: (slug+'-'+version+'.zip', page_zip(slug=slug, **spec))
            for slug, spec in pages.items()}


def render(packages, routes, *, web_root=None):
    """Return a self-contained script and the list of deferred web assets."""
    require(packages and set(routes.values()) == set(packages), 'Invalid page mapping')
    index, deferred = {}, []
    for slug, (filename, data) in packages.items():
        item = {'name':filename, 'sha':digest(data), 'bytes':len(data)}
        if web_root is None:
            item['inline'] = base64.b64encode(data).decode('ascii')
        else:
            item['url'] = write_asset(web_root,data,'zip')
            deferred.append(item['url'])
        index[slug] = item
    config = json.dumps([list(routes.items()),list(index.items())],separators=(',',':')).replace('<','\\u003c')
    js = Path(__file__).with_name('page_download.js').read_text(encoding='utf-8')
    return '<script>'+js.replace('/*__PACKAGES__*/[[],[]]',config)+'</script>', sorted(set(deferred))
