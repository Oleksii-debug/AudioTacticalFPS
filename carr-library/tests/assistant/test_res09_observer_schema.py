"""Independent observer schema admission, synthetic wire and export evidence only."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location('res09_probe', Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def wire(value, bom):
    return bom + json.dumps(value, ensure_ascii=True).encode('utf-8')


BOMS = (b'', b'\xef\xbb\xbf')
BAD_OUTPUTS = (
    '', ' ', '\t\r\n', '\u2003', '\x00', 'before\x00after',
    '\ud800', '\udfff', 'a' * 200001, None, False, 0, [], {},
)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('value', BAD_OUTPUTS, ids=[f'output-{i}' for i in range(len(BAD_OUTPUTS))])
def test_invalid_output_cannot_be_observed(value, bom):
    raw = wire({'translatedText': value}, bom)
    assert probe.response_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('field', ('detectedLanguage', 'error', 'alternatives', 'model', 'source', 'target', 'q', 'metadata'))
@pytest.mark.parametrize('value', (None, {}, 'anything'))
def test_unrequested_response_field_refused(field, value, bom):
    raw = wire({'translatedText': 'valid', field: value}, bom)
    assert probe.response_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('text', ('Олена &amp; 42', 'line\n\t2', 'a' * 200000, '\u200b', '🧪'),
                         ids=('uk-html-entity', 'line-controls', 'maximum-output', 'zero-width', 'non-bmp'))
def test_valid_output_observation(text, bom):
    raw = wire({'translatedText': text}, bom)
    assert probe.response_evidence(raw) == (probe.digest(raw), probe.digest(text.encode()))


CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Українська', 'targets': ['en']}]


def bad_catalog(case, index):
    rows = deepcopy(CATALOG)
    row = rows[index]
    peer = rows[1-index]
    mutations = {
        'code-auto': ('code', 'auto'), 'code-auto-upper': ('code', 'AUTO'),
        'code-long': ('code', 'abcdefghi'), 'code-digit': ('code', '12'),
        'code-non-ascii': ('code', 'ук'), 'code-null': ('code', None),
        'code-list': ('code', []), 'code-duplicate': ('code', peer['code']),
        'name-null': ('name', None), 'name-number': ('name', 42),
        'name-list': ('name', []), 'name-long': ('name', 'a' * 513),
        'name-nul': ('name', 'x\x00'), 'name-surrogate': ('name', '\ud800'),
        'targets-null': ('targets', None), 'targets-string': ('targets', peer['code']),
        'targets-dict': ('targets', {}), 'targets-duplicate': ('targets', [peer['code']] * 2),
        'targets-unknown': ('targets', ['de']), 'targets-auto': ('targets', ['auto']),
        'targets-bool': ('targets', [True]), 'targets-nested': ('targets', [[peer['code']]]),
        'targets-long': ('targets', [peer['code']] * 1001),
        'targets-invalid': ('targets', ['en--US']),
        'extra': ('extra', 1),
    }
    key, value = mutations[case]
    row[key] = value
    return rows


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('index', (0, 1))
@pytest.mark.parametrize('case', ('code-auto', 'code-auto-upper', 'code-long', 'code-digit', 'code-non-ascii',
    'code-null', 'code-list', 'code-duplicate', 'name-null', 'name-number', 'name-list', 'name-long',
    'name-nul', 'name-surrogate', 'targets-null', 'targets-string', 'targets-dict', 'targets-duplicate',
    'targets-unknown', 'targets-auto', 'targets-bool', 'targets-nested', 'targets-long', 'targets-invalid', 'extra'))
def test_invalid_catalog_cannot_be_observed(case, index, bom):
    raw = wire(bad_catalog(case, index), bom)
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('rows', ([], CATALOG * 501))
def test_catalog_count_bounds(rows, bom):
    raw = wire(rows, bom)
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('reverse', (False, True))
@pytest.mark.parametrize('empty_name', (False, True))
def test_valid_catalog_order_preserved(bom, reverse, empty_name):
    rows = deepcopy(CATALOG)
    if reverse:
        rows.reverse()
    if empty_name:
        rows[0]['name'] = ''
    raw = wire(rows, bom)
    expected = [{'language': row['code'], 'name': row['name'], 'targets': row['targets']} for row in rows]
    assert probe.discovery_evidence(raw) == (probe.digest(raw), probe.catalog_digest(expected))


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('kind', ('translation', 'catalog'))
def test_oversized_wire_refused(bom, kind):
    raw = wire({'translatedText': 'a'} if kind == 'translation' else CATALOG, bom)
    raw += b' ' * (1024 * 1024 + 1 - len(raw))
    observer = probe.response_evidence if kind == 'translation' else probe.discovery_evidence
    assert observer(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('first,second', [('en', 'EN'), ('uk', 'UK'), ('zh-Hant', 'ZH-hant'), ('sr-Latn', 'SR-latn')])
def test_case_alias_languages_refused(bom, first, second):
    rows = [{'code': first, 'name': '', 'targets': [second]},
            {'code': second, 'name': '', 'targets': [first]}]
    raw = wire(rows, bom)
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('first,second', [('en', 'EN'), ('uk', 'UK'), ('zh-Hant', 'ZH-hant')])
def test_case_alias_targets_refused(bom, first, second):
    rows = [{'code': 'fr', 'name': '', 'targets': [first, second]},
            {'code': first, 'name': '', 'targets': []}]
    raw = wire(rows, bom)
    assert probe.discovery_evidence(raw) == (probe.digest(raw), None)


@pytest.mark.parametrize('bom', BOMS)
@pytest.mark.parametrize('tags', [('EN', 'UK'), ('zh-Hant', 'zh-Hans'), ('sr-Latn', 'sr-Cyrl'), ('en-GB', 'en-US')])
def test_distinct_exact_tags_preserved(bom, tags):
    rows = [{'code': tags[0], 'name': 'A', 'targets': [tags[1]]},
            {'code': tags[1], 'name': 'B', 'targets': [tags[0]]}]
    raw = wire(rows, bom)
    expected = [{'language': row['code'], 'name': row['name'], 'targets': row['targets']} for row in rows]
    assert probe.discovery_evidence(raw) == (probe.digest(raw), probe.catalog_digest(expected))
