"""Render the shared toolbar into the delivery shell, independent of the product UI."""
from html import escape
from pathlib import Path
import re

ASSETS = Path(__file__).resolve().parents[1]/'assets'/'toolbar'


def asset(filename):
    return (ASSETS/filename).read_text(encoding='utf-8').strip()


def render(title, groups, current, *, prefix='delivery', download=True):
    """groups: [(group label, [(stable page id, display name), ...]), ...]."""
    if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]*', prefix):
        raise ValueError('Use a unique, safe toolbar ID')

    def text(value):
        if not isinstance(value, str) or not value.strip() or '\x00' in value:
            raise ValueError('Page IDs and labels must be nonempty text')
        return escape(value)

    seen = {}
    sections = []
    check = asset('check.svg')
    for group, items in groups:
        options = []
        for key, label in items:
            if key in seen:
                raise ValueError('Duplicate page ID')
            seen[key] = text(label)
            options.append(f'<button class="dt-option" type="button" value="{text(key)}">'
                           f'<span>{seen[key]}</span>{check}</button>')
        if options:
            sections.append(f'<section class="dt-group" aria-label="{text(group)}">'
                            f'<div class="dt-label">{text(group)}</div>{"".join(options)}</section>')
    if current not in seen:
        raise ValueError('Select a known initial page ID')
    action = (f'<button class="dt-download" type="button" hidden>{asset("download.svg")}'
              '<span>下载当前页代码包</span></button>') if download else ''
    return f"""<style>{asset('toolbar.css')}</style>
<aside class="delivery-toolbar" id="{prefix}" aria-label="演示工具栏">
<h1 class="dt-title">{text(title)}</h1>
<div class="dt-anchor">
<button class="dt-picker" type="button" aria-haspopup="dialog" aria-controls="{prefix}-pages"
 aria-expanded="false" value="{text(current)}"><span>{seen[current]}</span>{asset('chevron-down.svg')}</button>
<div class="dt-menu" id="{prefix}-pages" role="dialog" aria-modal="false" aria-label="选择演示页面" hidden>
<div class="dt-filter"><input type="search" aria-label="搜索页面" placeholder="搜索页面" autocomplete="off">
<button type="button" class="dt-close" aria-label="关闭">{asset('close.svg')}</button></div>
<div class="dt-results">{''.join(sections)}<p class="dt-empty" role="status" hidden>没有匹配的页面</p></div>
</div>
</div>
{action}
<div class="dt-status" role="status"></div>
</aside><script>{asset('picker.js')}</script>"""
