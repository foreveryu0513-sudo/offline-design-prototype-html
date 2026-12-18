"""Build on-demand partner exports from reviewed, independent page records."""
import base64
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from delivery_toolbar import asset
from local_html import render
from web_delivery import require, write_asset


def _dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')


def _text(value):
    require(isinstance(value, str) and value.strip() and value == value.strip() and
            not re.search(r'[\x00-\x1f]', value), 'Missing or invalid external field')
    return value


def _id(value):
    require(re.fullmatch(r'[a-zA-Z0-9_-][a-zA-Z0-9._:-]*', _text(value)), 'Bad export ID')
    return value


def read_profiles(path):
    """Resolve approved local logos beside the project config; never fetch URLs."""
    path = Path(path)
    profiles = json.loads(path.read_text(encoding='utf8'))
    require(isinstance(profiles, list) and profiles, 'No approved recipients')
    for profile in profiles:
        rel = Path(_text(profile.get('logo')))
        file = path.parent / rel
        require(not rel.is_absolute() and '..' not in rel.parts and
                path.parent.resolve() in file.resolve().parents and file.is_file(), 'Missing or unsafe logo')
        mime = {'.png': 'png', '.jpg': 'jpeg', '.jpeg': 'jpeg', '.webp': 'webp',
                '.svg': 'svg+xml'}.get(file.suffix.lower())
        require(mime, 'Use a local PNG, JPEG, WebP or SVG logo')
        profile['logo'] = 'data:image/' + mime + ';base64,' + base64.b64encode(file.read_bytes()).decode()
    return profiles


def _check_logo(uri):
    require(re.fullmatch(r'data:image/(png|jpeg|webp|svg\+xml);base64,[a-zA-Z0-9+/]+=*', _text(uri)),
            'Embed the approved logo as a data URI')
    raw = base64.b64decode(uri.split(',', 1)[1], validate=True)
    if uri.startswith('data:image/svg+xml;'):
        import xml.etree.ElementTree as ET
        require(not re.search(br'<!DOCTYPE|<!ENTITY|<\?xml-stylesheet', raw, re.I), 'External SVG content')
        root = ET.fromstring(raw)
        require(root.tag.split('}')[-1]=='svg', 'Expected SVG')
        for el in root.iter():
            require(el.tag.split('}')[-1].lower() not in ('script','foreignobject','image','style') and
                    all(not k.lower().startswith('on') and not (k.endswith('href') and not v.startswith('#'))
                        and not re.search(r'url\(\s*[^#]', v, re.I) for k,v in el.attrib.items()),
                    'Logo must be a self-contained static image')
    else:
        require((uri.startswith('data:image/png;') and raw.startswith(b'\x89PNG\r\n\x1a\n')) or
                (uri.startswith('data:image/jpeg;') and raw.startswith(b'\xff\xd8\xff')) or
                (uri.startswith('data:image/webp;') and raw.startswith(b'RIFF') and raw[8:12]==b'WEBP'),
                'Logo does not match its declared format')


def _bind(value, profile):
    """Resolve only declared slots. Never serialize a complete profile or the master data."""
    if isinstance(value, list):
        return [_bind(v, profile) for v in value]
    if isinstance(value, dict):
        if set(value) == {'$insurer'}:
            key = _text(value['$insurer'])
            return _text(profile.get(key) if key in ('name','logo','policyPrefix')
                         else profile.get('fields', {}).get(key))
        if set(value) == {'$policy'}:
            prefix = _text(profile.get('policyPrefix'))
            number = _text(value['$policy'])
            require(not number.startswith(prefix), 'Use a policy number without a repeated prefix')
            return prefix + number
        require(all(isinstance(k,str) and not k.startswith('$') for k in value), 'Invalid external slot')
        for key,entry in value.items():
            if key.lower() in ('url','src','href','link','poster','srcset') and isinstance(entry,str):
                require(entry.startswith(('#','data:image/','data:audio/','data:video/')), 'Unscoped URL')
        return {k:_bind(v, profile) for k,v in value.items()}
    return value


class _Links(HTMLParser):
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ('href','src','action','formaction','poster','srcset','xlink:href','data','srcdoc'):
                require(value and value.startswith(('#','data:image/','data:font/','data:audio/','data:video/')),
                        'Reader references an outside resource')
            if key == 'http-equiv':
                require((value or '').lower() != 'refresh', 'Reader redirects are not allowed')


def _guard(text, denied):
    plain = unescape(text)
    plain = re.sub(r"""\bxmlns(?::xlink)?=["']http://www\.w3\.org/(?:2000/svg|1999/xlink)["']""", "", plain)
    if '<' in plain:
        parser = _Links()
        parser.feed(plain)
        parser.close()
    require(not re.search(r'bindPageDownload|bindLocalHtml|下载当前页代码包|id=["\x27]localHtml|'
                          r'data:application/(?:x-)?zip|UEsDB[A-Za-z0-9+/]{100}|'
                          r'(?:https?://|file:/{2})[^\s"<>]+|\.zip\b|sourceMappingURL=', plain, re.I),
            'Remove source packages, external links and internal controls')
    require(not any(token in plain for token in denied), 'Unapproved content in export')


def version_exports(root, tabs, current, shell, pages, *, history=(), forbidden=()):
    """Same approved scopes for deliveries without recipient-specific branding."""
    audience = dict(id='shared', name='', current=current, history=history)
    return _exports(root, tabs, [audience], shell, pages, forbidden, branded=False)


def partner_exports(root, tabs, profiles, shell, pages, *, forbidden=()):
    return _exports(root, tabs, profiles, shell, pages, forbidden, branded=True)


def _exports(root, tabs, profiles, shell, pages, forbidden, *, branded):
    """Return trigger, dialog with binding, and deferred assets. See references/local-html.md.

    pages[version][block][unit] is a reviewed JSON record, never a full project snapshot.
    The shell reads the scoped JSON from #partnerData. Cost scales with approved blocks,
    not the power set of possible downloads.
    """
    tabs = list(tabs)
    require(profiles and tabs, 'No external scope')
    names = [_text(p.get('name')) for p in profiles] if branded else []
    require(len(set(names))==len(names), 'Ambiguous recipient names')
    allowed = set()
    known = {key for key,_ in tabs}
    catalog, files = [], set()
    require(shell.lstrip().lower().startswith('<!doctype html') and shell.strip().lower().endswith('</html>')
            and shell.count('<!--PARTNER_DATA-->')==1 and 'id="partnerData"' not in shell,
            'Provide a clean offline reader with one PARTNER_DATA slot')
    forbidden = tuple(_text(t) for t in forbidden)
    for p in profiles:
        _id(p.get('id'))
        if branded:
            _check_logo(p.get('logo'))
            _text(p.get('policyPrefix'))
        require(isinstance(p.get('fields',{}),dict), 'Expected named project fields')
    branding = [{p['name'],p['logo']} if branded else set() for p in profiles]
    # A prefix may be just one letter. Match it as part of a number, not inside ordinary words.
    def check_numbers(text, own=None):
        for p in profiles if branded else []:
            prefix = p['policyPrefix']
            if prefix != own and re.search(r'(?<![a-zA-Z0-9])'+re.escape(prefix)+r'(?=[0-9])', text):
                raise ValueError('Unapproved policy number')
    check_numbers(shell)
    _guard(shell, set().union(*branding, forbidden))
    def put(obj):
        blob = _dump(obj).encode()
        url = write_asset(Path(root), blob, 'json')
        files.add(url)
        return dict(url=url, size=len(blob))
    reader = put(shell.split('<!--PARTNER_DATA-->'))
    for idx,p in enumerate(profiles):
        denied = set(forbidden)
        for j,values in enumerate(branding):
            if j!=idx:
                denied.update(values-branding[idx])
        _guard(p['name'],set(forbidden))
        seen = set()
        def release(v, current=None):
            vid = _id(v.get('id'))
            require(vid not in seen and vid in pages, 'Unknown or repeated design revision')
            _guard(vid,denied)
            seen.add(vid)
            grants = v.get('blocks')
            require(isinstance(grants,dict) and grants and set(grants)<=known, 'Unknown or empty block grant')
            if current is not None:
                require(set(grants)<=set(current), 'Earlier editions cannot reintroduce a removed block')
            blocks = []
            for bid,title in tabs:
                if bid not in grants:
                    continue
                units = grants[bid]
                require(isinstance(units,list) and units and len(set(units))==len(units),
                        'List each approved page or section explicitly')
                records = []
                for uid in units:
                    item = pages[vid].get(bid,{}).get(_id(uid))
                    require(isinstance(item,dict) and item, 'Approved unit is missing')
                    records.append(dict(id=uid, data=_bind(item,p)))
                block = dict(id=bid, label=title, items=records)
                body = json.dumps(block,ensure_ascii=False)
                _guard(body,denied)
                check_numbers(body,p.get('policyPrefix'))
                blocks.append(dict(id=bid, asset=put(dict(recipient=p['id'],revision=vid,block=block))))
                allowed.add(bid)
            label = _text(v.get('label'))
            _guard(label,denied)
            return dict(id=vid,label=label,blocks=blocks)
        require(isinstance(p.get('current'),dict), 'Missing current release')
        current = release(p['current'])
        history = [release(v,p['current']['blocks']) for v in p.get('history',[])]
        catalog.append(dict(id=p['id'],name=p['name'],current=current,history=history))
    button, dialog = render([(k,t) for k,t in tabs if k in allowed],
                            recipients=[(p['id'],p['name']) for p in profiles] if branded else None,
                            versions_only=not branded)
    binding = '<script>' + asset('partner-html.js') + '\nbindPartnerHtml(' + _dump(catalog) + ',' + _dump(reader) + ')</script>'
    return button, dialog+binding, sorted(files)
