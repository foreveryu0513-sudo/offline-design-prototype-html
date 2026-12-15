"""Measure the default web entry in cold Chromium contexts. Requires Playwright.

Run against a preview or an authorized deployment. Hash verification runs
outside the timed navigation. No server, upload, or credentials are configured.
"""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.parse import urljoin, urlsplit, unquote

if __package__:
    from .web_delivery import checked_assets, digest, read_entry, require
else:
    from web_delivery import checked_assets, digest, read_entry, require


def frozen_files(manifest):
    for record in manifest['versions']:
        yield record['url'], record['sha256']
        if record.get('presentationUrl'):
            yield record['presentationUrl'], record['presentationSha256']
    for archive in manifest.get('legacyArchives', {}).values():
        yield archive['url'], archive['sha256']


def stream_digest(stream):
    h = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(block)
    return h.hexdigest()


def package_state(root):
    manifest = json.loads((root / 'delivery.json').read_text(encoding='utf-8'))
    web = manifest.get('web')
    require(web, 'No online build in delivery.json')
    current = manifest['currentVersion']
    records = {r['id']:r for r in manifest['versions']}
    require(len(records) == len(manifest['versions']) and current in records, 'Invalid version inventory')
    for rel, expected in frozen_files(manifest):
        path = root / rel
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts and
                path.resolve().is_relative_to(root.resolve()), 'Unsafe snapshot path')
        require(path.is_file() and path.stat().st_size, 'Missing or empty snapshot: ' + rel)
        with path.open('rb') as stream:
            require(stream_digest(stream) == expected, 'Snapshot hash mismatch: ' + rel)
    read_entry(root, web, current, records[current]['sha256'])
    for _ in checked_assets(root, web['assets'], web['deferred']):
        pass
    return web


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def verify_files(root, url, web):
    """Optional, outside timing: stream every immutable URL and reject redirects."""
    manifest = json.loads((root / 'delivery.json').read_text(encoding='utf-8'))
    files = dict(frozen_files(manifest))
    for alias in manifest.get('legacyLatestAliases', []):
        require(alias.startswith('versions/') and '..' not in Path(alias).parts and
                (root / alias).resolve().is_relative_to(root.resolve()), 'Unsafe alias path')
        files[alias] = digest((root / alias).read_bytes())
    files.update(web['assets'])
    opener = build_opener(NoRedirect())
    with opener.open(urljoin(url, 'delivery.json'), timeout=60) as response:
        remote = json.load(response)
        keys = ('projectId', 'currentVersion', 'versions', 'nodes', 'legacyArchives',
                'legacyLatestAliases', 'web')
        require(response.status == 200 and all(remote.get(k) == manifest.get(k) for k in keys),
                'Served delivery manifest differs from the tested package')
    for rel, expected in files.items():
        target = urljoin(url, rel)
        require(target.startswith(url) and '%' not in rel and '?' not in rel and '#' not in rel
                and '\\' not in rel, 'Unsafe verification URL')
        with opener.open(target, timeout=60) as response:
            require(response.status == 200 and stream_digest(response) == expected,
                    'Served file hash mismatch: ' + rel)
    return len(files) + 1


def resource_key(url):
    parts = urlsplit(url)
    return parts.scheme, parts.netloc, unquote(parts.path)


def measure(browser, url, web, ready, frame=None):
    context = browser.new_context(service_workers='block', reduced_motion='reduce',
                                  viewport={'width': 1366, 'height': 900})
    try:
        page = context.new_page()
        page.set_default_timeout(30000)
        errors, requested, completed = [], {}, {}
        deferred = {resource_key(urljoin(url, rel)): rel for rel in web['deferred']}
        origin = resource_key(url)
        archived = tuple(origin[2] + directory for directory in ('versions/', 'snapshots/', 'views/'))
        cdp = context.new_cdp_session(page)
        cdp.send('Network.enable')
        cdp.send('Network.setCacheDisabled', {'cacheDisabled': True})

        def request(event):
            target = event['request']['url']
            if target.startswith(('http://', 'https://')):
                key = resource_key(target)
                requested[event['requestId']] = key
                if key in deferred:
                    errors.append('Deferred resource requested at startup: ' + deferred[key])
                elif key[:2] == origin[:2] and key[2].startswith(archived):
                    errors.append('Archived file requested at startup: ' + key[2][:160])

        def finish(event):
            rid = event['requestId']
            if rid in requested:
                completed[rid] = event['encodedDataLength']

        cdp.on('Network.requestWillBeSent', request)
        cdp.on('Network.loadingFinished', finish)
        page.on('pageerror', lambda e: errors.append(str(e)[:250]))
        page.on('requestfailed', lambda r: errors.append('Request failed: ' + urlsplit(r.url).path[:160]))
        page.on('response', lambda r: errors.append(f'HTTP {r.status} {urlsplit(r.url).path[:160]}')
                if r.status >= 400 else None)
        response = page.goto(url, wait_until='load')
        require(response and response.ok and resource_key(response.url) == resource_key(url),
                'Open the stable project URL directly')
        scope = page.frame_locator(frame) if frame else page
        scope.locator(ready).wait_for(state='visible')
        # Include visible same-origin srcdoc frames and the first screen's images.
        ms = page.evaluate("""async () => {
          function visible(e) {
            const b=e.getBoundingClientRect(), w=e.ownerDocument.defaultView;
            return b.width && b.height && b.top<w.innerHeight && b.bottom>0 &&
                   b.left<w.innerWidth && b.right>0 && w.getComputedStyle(e).visibility!=='hidden';
          }
          async function loaded(doc) {
            const images=Array.from(doc.images).filter(i=>(i.currentSrc || i.src) && visible(i));
            const frames=Array.from(doc.querySelectorAll('iframe')).filter(visible);
            await Promise.all([doc.fonts.ready,...images.map(i=>i.decode()),
              ...frames.map(f=>{if(!f.contentDocument)throw Error('Cross-origin frame requires separate checks');
                                return loaded(f.contentDocument)})]);
          }
          await Promise.race([loaded(document),new Promise((_,fail)=>
            setTimeout(()=>fail(Error('Visible resources timed out')),30000))]);
          await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
          return Math.round(performance.now());
        }""")
        require(not errors, ' | '.join(errors))
        require(completed and not (requested.keys() - completed.keys()),
                'Incomplete network measurement: check pending requests and startup dependencies')
        require(digest(response.body()) == web['webSha256'], 'Served entry differs from the tested web build')
        return {'readyMs': ms, 'httpBytes': sum(completed.values()), 'httpRequests': len(requested)}
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True, type=Path)
    parser.add_argument('--url', required=True, help='HTTP(S) project root including the final slash')
    parser.add_argument('--ready', required=True, help='Unique CSS selector for the usable default view')
    parser.add_argument('--frame', help='CSS selector for the frame containing --ready')
    parser.add_argument('--browser', help='Optional local Chromium executable')
    parser.add_argument('--verify-files', action='store_true',
                        help='After timing, verify the served manifest, aliases, archived versions and web assets')
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--max-bytes', type=int)
    parser.add_argument('--max-ms', type=int)
    args = parser.parse_args()
    parts = urlsplit(args.url)
    require(parts.scheme in ('http', 'https') and parts.hostname and parts.path.endswith('/')
            and not (parts.username or parts.password or parts.query or parts.fragment),
            'Use the canonical HTTP(S) directory URL without credentials, query or fragment')
    require(args.runs > 0, 'Use at least one cold run')
    web = package_state(args.package)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=args.browser)
        try:
            runs = [measure(browser, args.url, web, args.ready, args.frame) for _ in range(args.runs)]
        finally:
            browser.close()
    ms = statistics.median(r['readyMs'] for r in runs)
    size = max(r['httpBytes'] for r in runs)
    verified = verify_files(args.package, args.url, web) if args.verify_files else None
    print(json.dumps({'version': web['version'], 'webSha256': web['webSha256'], 'verifiedFiles': verified,
                      'runs': runs, 'medianReadyMs': ms, 'maxHttpBytes': size}))
    require(args.max_bytes is None or size <= args.max_bytes, 'Transfer budget exceeded')
    require(args.max_ms is None or ms <= args.max_ms, 'Startup time budget exceeded')


if __name__ == '__main__':
    main()
