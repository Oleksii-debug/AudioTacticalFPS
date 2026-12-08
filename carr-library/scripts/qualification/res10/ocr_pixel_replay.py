"""RES-10: bind retained pixels to exact observations and replay a pinned model.

A replay or a diagnostic on a development corpus never qualifies a model for release.
The archive is read without extracting arbitrary paths. Exact replay requires a
matching engine version and model SHA-256, not just a matching language name.
"""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_json(z, name):
    return json.loads(z.read(name))


def verify_images(z, directory, rows, fonts, indices, models, page=False):
    """Return exact observation paths, rejecting swaps even with a valid hash multiset."""
    fonts = tuple(fonts)
    indices = tuple(indices)
    require(len(fonts) == len(set(fonts)) and len(models) == 2 and len(set(models)) == 2,
            'invalid model/font inventory')
    keys = ('font', 'page', 'condition', 'psm') if page else ('font', 'line', 'degraded')
    factors = [('clean', 'blur', 'half'), (3, 6)] if page else [(False, True)]
    expected = set(itertools.product(fonts, indices, *factors))
    pairs, paths, observations = {}, {}, []
    for row in rows:
        k = tuple(row[f] for f in keys)
        require(k in expected and row['model'] in models, 'unexpected observation')
        if page:
            name = f'{directory}/Скан ž - {k[0]} {k[1]} {k[2]}.png'
        else:
            name = f'{directory}/line-images/{fonts.index(k[0])}-{k[1]}-{int(k[2])}.png'
        if name not in paths:
            paths[name] = sha(z.read(name))
        require(paths[name] == row['image_sha256'], f'wrong pixel identity: {name}')
        p = pairs.setdefault(k, {})
        require(row['model'] not in p, 'duplicate observation')
        p[row['model']] = (row['expected'], row['image_sha256'])
        observations.append((name, row))
    require(set(pairs) == expected, 'incomplete observation matrix')
    require(all(set(p) == set(models) and len(set(p.values())) == 1 for p in pairs.values()),
            'unpaired observation')
    prefix = directory + ('/' if page else '/line-images/')
    actual = {n for n in z.namelist() if n.startswith(prefix) and n.endswith('.png')}
    require(actual == set(paths), 'extra or missing PNG evidence')
    return observations


def archive_observations(z, source):
    names = z.namelist()
    require(len(names) == len(set(names)) and z.testzip() is None, 'invalid ZIP inventory')
    require(z.read('pilot-receipts/source.txt').decode().strip() == source, 'source mismatch')
    t = read_json(z, 'pilot-result/report.json')
    d = read_json(z, 'dawg-result/dawg-report.json')
    f = read_json(z, 'fresh-result/lines/report.json')
    lang = t['lang']
    require(lang in ('ukr', 'slk') and d['lang'] == f['lang'] == lang, 'language mismatch')
    derived = {'baseline': t['base_sha256'], 'candidate': d['derived_candidate_sha256']}
    parent = {'baseline': t['base_sha256'], 'candidate': t['candidate_sha256']}
    require(d['baseline_sha256'] == parent['baseline'] and d['parent_candidate_sha256'] == parent['candidate'], 'parent mismatch')
    require(f['models'] == derived, 'fresh line model mismatch')
    line_models = (lang, lang + '_res10')
    groups = []
    for root, fonts, indices, bindings in (
        ('pilot-result', t['holdout_fonts'], range(len(t['holdout_lines'])), parent),
        ('dawg-result/line-result', t['holdout_fonts'], range(len(t['holdout_lines'])), derived),
        ('fresh-result/lines', f['fonts'], range(8), derived),
    ):
        report = read_json(z, root + '/report.json')
        observations = verify_images(z, root, report['rows'], fonts, indices, line_models)
        groups.append((root, bindings, observations))
    for root, bindings in (('page-result', parent), ('dawg-result/page-result', derived), ('fresh-result/pages', derived)):
        report = read_json(z, root + '/page-report.json')
        require(report['lang'] == lang and report['models'] == bindings, 'page model mismatch')
        observations = verify_images(z, root, report['rows'], report['fonts'], range(2), ('baseline', 'candidate'), page=True)
        groups.append((root, bindings, observations))
    return lang, t['engine'], groups


def run_native(image, model, psm, *, timeout=30):
    p = subprocess.run(['tesseract', str(image), 'stdout', '-l', model.stem,
                        '--tessdata-dir', str(model.parent), '--oem', '1', '--psm', str(psm)],
                       capture_output=True, timeout=timeout, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    require(p.returncode == 0, 'native OCR failed: ' + p.stderr.decode('utf-8', 'replace'))
    return p.stdout.decode('utf-8')


def replay(z, lang, engine, groups, model, *, diagnostic=False):
    model = model.resolve(strict=True)
    actual_engine = subprocess.check_output(['tesseract', '--version'], text=True).splitlines()[0]
    actual_sha = sha(model.read_bytes())
    require(model.suffix == '.traineddata', 'invalid model file')
    if diagnostic:
        require(model.stem == lang, 'diagnostic must use the language baseline')
    else:
        require(actual_engine == engine, 'engine mismatch')
        require(any(actual_sha in bindings.values() for _, bindings, _ in groups), 'model SHA mismatch')
        names = {lang if k == 'baseline' else lang + '_res10'
                 for _, bindings, _ in groups for k, v in bindings.items() if v == actual_sha}
        require(names == {model.stem}, 'model language name mismatch')
    records = []
    # Diagnostic compares the local baseline only, not the differently trained model.
    with tempfile.TemporaryDirectory(prefix='res10-pixels-') as td:
        inp = Path(td) / 'Скан ž.png'
        cache = {}
        for root, bindings, observations in groups:
            for name, row in observations:
                kind = 'baseline' if row['model'] in (lang, 'baseline') else 'candidate'
                if (diagnostic and kind != 'baseline') or (not diagnostic and bindings[kind] != actual_sha):
                    continue
                raw = z.read(name)
                key = (row['image_sha256'], row.get('psm', 7))
                if key not in cache:
                    inp.write_bytes(raw)
                    cache[key] = run_native(inp, model, key[1])
                    require(sha(inp.read_bytes()) == key[0], 'native input mutated')
                records.append({'group': root, 'image': name, 'psm': key[1], 'kind': kind,
                                'expected': row['expected'], 'archived': row['raw'], 'actual': cache[key],
                                'raw_equal': cache[key] == row['raw']})
    require(records and sha(model.read_bytes()) == actual_sha, 'no replay or model mutated')
    return {'status': 'DIAGNOSTIC_ONLY' if diagnostic else ('PASS' if all(r['raw_equal'] for r in records) else 'FAIL'),
            'engine': actual_engine, 'model_sha256': actual_sha, 'native_calls': len(cache),
            'observations': len(records), 'raw_equal': sum(r['raw_equal'] for r in records), 'records': records}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('archive', type=Path)
    p.add_argument('--sha256', required=True)
    p.add_argument('--source', required=True)
    p.add_argument('--model', type=Path)
    p.add_argument('--diagnostic', action='store_true')
    a = p.parse_args()
    require(not a.diagnostic or a.model is not None, 'diagnostic requires a model')
    require(sha(a.archive.read_bytes()) == a.sha256, 'archive digest mismatch')
    with ZipFile(a.archive) as z:
        lang, engine, groups = archive_observations(z, a.source)
        result = {'source': a.source, 'archive_sha256': a.sha256, 'lang': lang, 'engine': engine,
                  'pixel_status': 'PASS', 'groups': {root: {'observations': len(obs), 'images': len({n for n, _ in obs})} for root, _, obs in groups},
                  'replay': replay(z, lang, engine, groups, a.model, diagnostic=a.diagnostic) if a.model else {'status': 'NOT_RUN'}}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['replay']['status'] == 'FAIL')


if __name__ == '__main__':
    raise SystemExit(main())
