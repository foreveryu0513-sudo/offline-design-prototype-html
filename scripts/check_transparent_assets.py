"""Fail delivery builds when declared transparent raster assets contain opaque outer corners.

Requires Pillow. Only inspect assets explicitly declared to require transparency.
Manifest: {"assets": [{"id": "card", "path": "assets/card.png",
  "expectedSize": [686, 292], "clearRegions": [[0, 0, 3, 3]], "maxAlpha": 0}]}.
Paths are relative to the manifest; dataUri may replace path for packaged assets.
Omitting clearRegions checks all four 3x3 outer corners. Specify measured regions
when a source shadow or irregular shape makes those corners intentionally visible.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path

from PIL import Image


def inspect_asset(spec, base):
    if 'dataUri' in spec:
        header, encoded = spec['dataUri'].split(',', 1)
        if not header.startswith('data:image/') or ';base64' not in header:
            raise ValueError('dataUri must contain a base64 raster image')
        raw = base64.b64decode(encoded, validate=True)
    else:
        raw = (base / spec['path']).read_bytes()
    image = Image.open(io.BytesIO(raw)).convert('RGBA')
    width, height = image.size
    alpha = image.getchannel('A')
    alpha_min, alpha_max = alpha.getextrema()
    failures = []
    if spec.get('expectedSize') and list(image.size) != spec['expectedSize']:
        failures.append('export dimensions differ from the declared source bounds')
    if alpha_min != 0:
        failures.append('no fully transparent pixels; a matte may have been baked in')
    if alpha_max == 0:
        failures.append('asset is entirely transparent; visible content is missing')
    patch = min(3, width, height)
    regions = spec.get('clearRegions', [
        [0, 0, patch, patch], [width-patch, 0, width, patch],
        [0, height-patch, patch, height], [width-patch, height-patch, width, height],
    ])
    if not regions:
        raise ValueError('at least one source-backed clear region is required')
    allowed = spec.get('maxAlpha', 0)
    if not 0 <= allowed < 255:
        raise ValueError('maxAlpha must be between 0 and 254')
    samples = []
    for box in regions:
        if len(box) != 4 or not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
            raise ValueError(f'clear region outside image bounds: {box}')
        low, high = alpha.crop(tuple(box)).getextrema()
        samples.append({'box': box, 'minAlpha': low, 'maxAlpha': high})
        if high > allowed:
            failures.append(f'opaque pixels in expected-clear region {box}: alpha {high} > {allowed}')
    return {'id': spec.get('id', spec.get('path', 'embedded')), 'size': [width, height],
            'sha256': hashlib.sha256(raw).hexdigest(), 'alphaRange': [alpha_min, alpha_max],
            'samples': samples, 'passed': not failures, 'failures': failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    specs = json.loads(args.manifest.read_text())['assets']
    if not specs:
        parser.error('manifest has no declared transparent assets')
    results = []
    for spec in specs:
        try:
            results.append(inspect_asset(spec, args.manifest.parent))
        except Exception as error:
            results.append({'id': spec.get('id', spec.get('path', 'unknown')),
                            'passed': False, 'failures': [str(error)]})
    report = {'passed': all(r['passed'] for r in results), 'assets': results}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'passed': report['passed'], 'checked': len(results),
                      'failed': [r for r in results if not r['passed']]}, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
