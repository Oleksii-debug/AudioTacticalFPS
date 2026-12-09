"""Logical source locations must identify one and only one preview segment."""
from hashlib import sha256

import pytest

from carr_library.extract import document_formats as formats
from carr_library.extract import document_formats_text, document_formats_xml


DATA = 'Синтетичний документ — Žilina'.encode()


def row(locator, text):
    return dict(logical_locator=locator, raw_text=text,
                text_sha256=sha256(text.encode()).hexdigest(), physical_index=None,
                printed_label=None, printed_label_verified=False)


@pytest.fixture(params=['.html', '.fb2'])
def run_preview(monkeypatch, request):
    suffix = request.param
    module, name = ((document_formats_text, 'extract_text_document') if suffix == '.html'
                    else (document_formats_xml, 'extract_xml_document'))
    monkeypatch.setattr(formats, 'MAX_SEGMENT_CHARACTERS', 4)

    def run(rows):
        def parser(data, extension, **kwargs):
            assert data == DATA and extension == suffix
            return dict(status='review_required', records=rows, warnings=[], metadata={},
                        provenance={'asset_sha256': sha256(data).hexdigest()})
        monkeypatch.setattr(module, name, parser)
        return formats.extract_document(DATA, suffix)

    return run


@pytest.mark.parametrize('first,second,text', [
    ([1], [1], 'Б'),
    ([1], [1], 'А'),
    ({'path': [1], 'name': 'Ґ'}, {'name': 'Ґ', 'path': [1]}, 'Б'),
    ([1, [2]], (1, (2,)), 'Б'),
    ([1], [1], 'abcdef'),
])
def test_duplicate_source_locations_rejected(run_preview, first, second, text):
    with pytest.raises(ValueError, match='duplicate logical location'):
        run_preview([row(first, 'А'), row(second, text)])


@pytest.mark.parametrize('reverse', [False, True])
def test_split_location_cannot_alias_existing_location(run_preview, reverse):
    rows = [row([1], 'абвгґд'), row({'source_locator': [1], 'part': 1,
                                    'characters': [0, 4]}, 'other'[:4])]
    if reverse:
        rows.reverse()
    with pytest.raises(ValueError, match='duplicate logical location'):
        run_preview(rows)


def test_distinct_locations_preserve_identical_text_and_split_identity(run_preview):
    original = 'ҐґŽľšč'
    result = run_preview([row([1], 'А'), row([2], 'А'), row([3], original)])
    records = result['records']
    assert [r['raw_text'] for r in records] == ['А', 'А', original[:4], original[4:]]
    assert [r['logical_locator'] for r in records] == [[1], [2],
        {'source_locator': [3], 'part': 1, 'characters': [0, 4]},
        {'source_locator': [3], 'part': 2, 'characters': [4, 6]}]
    assert all(r['text_sha256'] == sha256(r['raw_text'].encode()).hexdigest() for r in records)
    assert all(r['physical_index'] is None and r['printed_label'] is None
               and r['printed_label_verified'] is False for r in records)
    assert result['status'] == 'review_required'
    assert result['provenance']['asset_sha256'] == sha256(DATA).hexdigest()
    assert 'long_text_split_without_changing_characters' in result['warnings']
