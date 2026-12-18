"""Web-only, scoped offline exports. The project owns the actual route graph."""
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re

from delivery_toolbar import asset
from web_delivery import require, write_asset


def render(tabs, *, recipients=None, versions_only=False):
    """Return one header button and one dialog to insert at the end of body."""
    ids = set()
    rows = []
    for key, label in tabs:
        require(re.fullmatch(r'[a-zA-Z0-9_-]+', key) and key not in ids and label.strip(),
                'Use unique stable tab IDs and nonempty labels')
        ids.add(key)
        rows.append(f'<label><input type="checkbox" value="{key}" checked>'
                    f'<span>{escape(label)}</span></label>')
    require(rows, 'The current release has no exportable tabs')
    recipient_group = version = heading = ''
    hint = '选择要保留的内容，交互演示和设计总览会同步更新。'
    if recipients is not None:
        require(recipients, 'Missing export recipients')
        radios = []
        seen = set()
        for key, label in recipients:
            require(re.fullmatch(r'[a-zA-Z0-9_-]+', key) and key not in seen and label.strip(),
                    'Expected a unique recipient ID and display name')
            seen.add(key)
            checked = ' checked' if len(recipients) == 1 else ''
            radios.append(f'<label><input type="radio" name="recipient" value="{key}"{checked}>'
                          f'<span>{escape(label)}</span></label>')
        recipient_group = ('<section class="localGroup"><h3 id="localRecipientTitle">接收保司</h3>'
                           '<div id="localRecipients" role="radiogroup" aria-labelledby="localRecipientTitle">'
                           + ''.join(radios) + '</div></section>')
    if recipients is not None or versions_only:
        hint = '交互演示和设计总览将只保留所选内容。'
        heading = '<h3 id="localContentTitle">展示内容</h3>'
        version = ('<div class="localGroup"><h3 id="localVersionTitle">展示版本</h3><label id="localVersion">'
                   '<input id="localCurrent" type="checkbox" checked><span>仅展示最新版</span>'
                   '</label><p id="localHistory" hidden></p></div>')
    trigger = ('<button type="button" id="localHtml" aria-haspopup="dialog" '
               'aria-controls="localDialog">'+asset('download.svg')+'下载本地 HTML</button>')
    dialog = f"""<style>{asset('local-html.css')}</style>
<dialog id="localDialog" aria-labelledby="localTitle" aria-describedby="localHint">
<form><h2 id="localTitle">下载本地 HTML</h2>
<p id="localHint">{hint}</p>
{recipient_group}<div class="localGroup">{heading}
<div role="group" aria-label="保留的内容" id="localChoices">{''.join(rows)}</div></div>{version}
<p id="localStatus" role="status" aria-live="polite"></p>
<footer><button type="button" id="localCancel">取消</button>
<button type="submit" id="localSave">下载 HTML</button></footer></form></dialog>
<script>{asset('local-html.js')}</script>"""
    return trigger, dialog


def static_editions(root, tabs, editions):
    """Small static sets only. editions[ordered ID tuple] = reviewed HTML str.
    Share identical inline media. Every asset fetched for a selection is used.
    """
    keys = [k for k, _ in tabs]
    require(keys and len(set(keys)) == len(keys) and len(editions) == 2**len(keys)-1,
            'Provide every nonempty selection or use a composable renderer')
    blocks, consumers, records = {}, defaultdict(set), {}
    for selection, html in editions.items():
        require(selection and tuple(k for k in keys if k in selection) == selection,
                'Edition does not match the tab order')
        require(html.lstrip().lower().startswith('<!doctype html') and
                html.strip().lower().endswith('</html>'), 'Expected a standalone HTML file')
        require(not re.search(r'bindPageDownload|下载当前页代码包|id=["\x27]localHtml|'
                              r'data:application/(?:x-)?zip|UEsDB[A-Za-z0-9+/]{100}', html),
                'Remove developer packages, bindings and export controls from the edition')
        key = ','.join(selection)
        pieces = re.split(r'([A-Za-z0-9+/]{4096,}={0,2})', html)
        for i in range(1, len(pieces), 2):
            block = blocks.setdefault(pieces[i], len(blocks))
            consumers[block].add(key)
            pieces[i] = block
        records[key] = {'parts': pieces, 'bytes': len(html.encode()), 'media': []}
    pools = defaultdict(dict)
    for content, index in blocks.items():
        pools[tuple(sorted(consumers[index]))][index] = content
    urls = []
    def write(obj):
        blob = json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode()
        url = write_asset(Path(root), blob, 'json')
        urls.append(url)
        return url
    for targets, pool in pools.items():
        url = write(pool)
        for key in targets:
            records[key]['media'].append(url)
    table = {key: write(value) for key, value in records.items()}
    script = '<script>bindLocalHtml(staticLocalHtml('+json.dumps(table)+'))</script>'
    return script, sorted(set(urls))
