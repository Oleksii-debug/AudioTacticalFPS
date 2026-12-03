"""Compare only the two pinned RES-09 actual inference archives; no inference."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

PINS = (
    ('ea96d3c0febc1fa9c2b3482512f31f2861ed02e88355aba2a41ef97fb832d815', 'd809b88a0fb10ad445434c73e93b191e86458d98'),
    ('9993f176f76bb62a49c01e1748582444dffc0a9eba5d441e11ec1e20616c1043', 'c8eab40a9af5f656c82fb89a4e8d0fec39389756'),
)
DIRECTIONS = ('en-uk', 'uk-en')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_review(archive, direction):
    review = json.loads(archive.read(f'probe/quality-review-{direction}.json'))
    require(review['schema'] == 'res09-quality-review/1' and review['direction'] == direction, 'review identity')
    cases = review['cases']
    require([c['id'] for c in cases] == [f'Q{i:03}' for i in range(1, 33)], 'case inventory')
    for case in cases:
        for field in ('source', 'derivative'):
            require(digest(case[field]) == case[field + '_sha256'], f'{case["id"]}: {field} hash')
    return cases


def compare_direction(old, new, direction):
    prefix = f'probe/{direction}/'
    original = old.read(prefix + 'original.txt')
    require(original == new.read(prefix + 'original.txt'), 'original changed')
    a, b = read_review(old, direction), read_review(new, direction)
    changed = []
    for x, y in zip(a, b):
        fields = {k for k in x.keys() | y.keys() if x.get(k) != y.get(k) or (k in x) != (k in y)}
        if not fields:
            continue
        allowed = {'derivative', 'derivative_sha256', 'exact_tokens'} if direction == 'en-uk' else {'derivative', 'derivative_sha256'}
        require(x['id'] == 'Q023' and fields == allowed, 'unexpected case drift')
        require('QX-17' in y['derivative'] and y['derivative'].count('QX-17') == 1, 'identifier not preserved')
        changed.append({'id': x['id'], 'old': x['derivative'], 'new': y['derivative'], 'old_sha256': x['derivative_sha256'], 'new_sha256': y['derivative_sha256']})
    require(len(changed) == 1, 'missing expected case change')
    before = old.read(prefix + 'translated.txt').decode('utf-8')
    after = new.read(prefix + 'translated.txt').decode('utf-8')
    delta = changed[0]
    require(before.count(delta['old']) == 1, 'ambiguous changed export text')
    require(before.replace(delta['old'], delta['new'], 1) == after, 'unexpected full-export drift')
    return {'unchanged_cases': 31, 'changed_cases': changed, 'original_sha256': hashlib.sha256(original).hexdigest(), 'original_bytes': len(original), 'full_export_only_q023_changed': True}


def audit(old_path, new_path):
    for path, (sha, product) in zip((old_path, new_path), PINS):
        require(hashlib.sha256(Path(path).read_bytes()).hexdigest() == sha, 'archive pin mismatch')
        with zipfile.ZipFile(path) as archive:
            require(archive.testzip() is None, 'archive CRC')
            require(archive.read('product-commit.txt').decode().strip() == product, 'product SHA mismatch')
    with zipfile.ZipFile(old_path) as old, zipfile.ZipFile(new_path) as new:
        return {'pins': PINS, 'directions': {d: compare_direction(old, new, d) for d in DIRECTIONS}, 'linguistic_quality': 'NOT_CERTIFIED'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old', type=Path)
    parser.add_argument('new', type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.old, args.new), ensure_ascii=False, indent=2))
