"""Direct export admission must fail before format-specific rendering."""
from dataclasses import replace
import hashlib

import pytest
from carr_library.research.evidence_export import Evidence, _records, _locator


def row():
    raw = 'До. Точна цитата — čítanie\x00\n'
    return Evidence('W', 'T', 'E', 'edition-1', 'old', 'a'*64,
                    hashlib.sha256(raw.encode()).hexdigest(), 'physical_page', 2, None,
                    'candidate', False, raw, 4, len(raw), raw[4:],
                    'Назва', 'Autor', '', True, '=SUM(1,2)\nНотатка')


@pytest.mark.parametrize('field', ['title', 'author', 'edition', 'volume', 'note'])
@pytest.mark.parametrize('value', [None, 42, ['not text'], '\ud800'])
def test_metadata_requires_unicode_text(field, value):
    with pytest.raises(ValueError):
        list(_records('W', 'T', [replace(row(), **{field: value})]))


@pytest.mark.parametrize('field', ['evidence_id', 'edition_id', 'revision_id'])
@pytest.mark.parametrize('value', ['a\x00b', 'a\ud800b'])
def test_identity_rejects_unrepresentable_values(field, value):
    with pytest.raises(ValueError):
        list(_records('W', 'T', [replace(row(), **{field: value})]))


@pytest.mark.parametrize('scope,topic', [('W\x00','T'),('W','T\ud800')])
def test_empty_export_validates_scope(scope, topic):
    with pytest.raises(ValueError):
        list(_records(scope, topic, []))


@pytest.mark.parametrize('change', [{'asset_sha256': None}, {'asset_sha256': b'a'*64},
                                  {'raw_text': None}, {'raw_text': b'abc'},
                                  {'raw_text_sha256': 42}, {'quote': None}])
def test_invalid_source_fields_fail_as_value_error(change):
    with pytest.raises(ValueError):
        list(_records('W', 'T', [replace(row(), **change)]))


@pytest.mark.parametrize('invalid', [None, {}, 'not evidence'])
def test_invalid_row_fails_as_value_error(invalid):
    with pytest.raises(ValueError):
        list(_records('W', 'T', [invalid]))


def test_preserve_exact_source_and_note_and_unknown_page():
    original = row()
    assert list(_records('W', 'T', [original])) == [original]
    assert original.quote.endswith('\x00\n')
    assert original.note == '=SUM(1,2)\nНотатка'
    assert _locator(original) == 'PDF page 2; printed page unknown'


def test_reject_other_workspace_and_changed_source():
    original = row()
    for invalid in [replace(original, workspace_id='other'),
                    replace(original, raw_text=original.raw_text+'changed'),
                    replace(original, quote='forged')]:
        with pytest.raises(ValueError):
            list(_records('W', 'T', [invalid]))
