import io
import os
import json
from pathlib import Path
import zipfile

import pytest
from verify_delta import audit, compare_direction, digest, read_review

ROOT = Path(os.environ.get("RES09_DELTA_ARCHIVE_DIR", Path(__file__).resolve().parent.parent))
OLD = ROOT / 'res09-current-success.zip'
NEW = ROOT / 'res09-madlad-retest-20261203.zip'


def mutated(path, member, transform):
    out = io.BytesIO()
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(out, 'w') as dst:
        for name in src.namelist():
            value = src.read(name)
            dst.writestr(name, transform(value) if name == member else value)
    out.seek(0)
    return zipfile.ZipFile(out)


def review_change(data, index, field, value, rehash):
    r = json.loads(data)
    c = r['cases'][index]
    c[field] = value
    if rehash:
        c[field + '_sha256'] = digest(value)
    return json.dumps(r).encode()


def test_pinned_actual_archives():
    result = audit(OLD, NEW)
    assert sum(v['unchanged_cases'] for v in result['directions'].values()) == 62
    assert result['linguistic_quality'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('member', ['original.txt', 'translated.txt'])
def test_export_drift(direction, member):
    with zipfile.ZipFile(OLD) as old, mutated(NEW, f'probe/{direction}/{member}', lambda b: b + b'X') as new:
        with pytest.raises(ValueError, match='original changed|unexpected full-export drift'):
            compare_direction(old, new, direction)


@pytest.mark.parametrize('direction', ['en-uk', 'uk-en'])
@pytest.mark.parametrize('field,rehash,match', [('source', False, 'source hash'), ('derivative', False, 'derivative hash'), ('source', True, 'unexpected case drift'), ('derivative', True, 'unexpected case drift')])
def test_case_drift(direction, field, rehash, match):
    with zipfile.ZipFile(OLD) as old, mutated(NEW, f'probe/quality-review-{direction}.json', lambda b: review_change(b, 0, field, 'unrelated', rehash)) as new:
        with pytest.raises(ValueError, match=match):
            compare_direction(old, new, direction)


def test_swapped_archive_pins():
    with pytest.raises(ValueError, match='archive pin mismatch'):
        audit(NEW, OLD)


def test_wrong_review_direction():
    with mutated(NEW, 'probe/quality-review-en-uk.json', lambda b: b.replace(b'"direction": "en-uk"', b'"direction": "uk-en"')) as new:
        with pytest.raises(ValueError, match='review identity'):
            read_review(new, 'en-uk')


def test_duplicate_case():
    def change(b):
        review = json.loads(b)
        review['cases'][1]['id'] = 'Q001'
        return json.dumps(review).encode()
    with mutated(NEW, 'probe/quality-review-en-uk.json', change) as new:
        with pytest.raises(ValueError, match='case inventory'):
            read_review(new, 'en-uk')
