"""Admission/locator contracts of the production extended-document dispatcher."""
import json
from hashlib import sha256
from types import ModuleType
import sys

import pytest
from carr_library.extract import document_formats as formats


@pytest.mark.parametrize('suffix', sorted(formats.FORMAT_BY_SUFFIX))
@pytest.mark.parametrize('deadline', [10**400, -(10**400), 10**1000, -(10**1000),
    float('inf'), -float('inf'), float('nan'), True, False, '100', [], {}],
    ids=['huge-positive', 'huge-negative', 'larger-positive', 'larger-negative',
         'inf', 'negative-inf', 'nan', 'true', 'false', 'string', 'list', 'dict'])
def test_invalid_deadline_rejected_before_parser(suffix, deadline):
    with pytest.raises(ValueError, match='Invalid document extraction request'):
        formats.extract_document(b'preview', suffix, deadline=deadline)


@pytest.mark.parametrize('suffix', sorted(formats.FORMAT_BY_SUFFIX))
@pytest.mark.parametrize('deadline', [-10**100, -1, 0, -0.5])
def test_elapsed_finite_deadline_rejected_before_parser(suffix, deadline):
    with pytest.raises(TimeoutError):
        formats.extract_document(b'preview', suffix, deadline=deadline)


@pytest.mark.parametrize('suffix', sorted(formats.FORMAT_BY_SUFFIX))
def test_cancelled_before_parser(suffix):
    with pytest.raises(InterruptedError):
        formats.extract_document(b'preview', suffix, cancelled=lambda: True)


@pytest.mark.parametrize('surrogate', ['\ud800', '\udbff', '\udc00', '\udfff'])
@pytest.mark.parametrize('shape', ['value', 'key', 'nested', 'tuple'])
def test_unserializable_locator_rejected(surrogate, shape):
    locators = {'value': {'path': surrogate}, 'key': {surrogate: 1},
                'nested': [1, {'path': [surrogate]}], 'tuple': (surrogate, 1)}
    assert not formats._valid_locator(locators[shape])


@pytest.mark.parametrize('locator', [
    {'path': 'книга/розділ'}, {'path': 'c\u030c/č'}, {'位置': ['章', 3]},
    {'path': '📝'}, ['section', 0], ('section', 1_000_000_000), {}, [],
    {'path': 'x' * 1024}, {'x' * 64: 1}, [0] * 255,
])
def test_valid_locator_remains_serializable(locator):
    assert formats._valid_locator(locator)
    assert json.dumps(locator, ensure_ascii=False).encode('utf-8')


@pytest.mark.parametrize('locator', [None, 'text', 1, True, {'': 1}, {'x' * 65: 1},
    {'path': 'x' * 1025}, {'path': '\x00'}, {'\x00': 1}, [-1], [1_000_000_001],
    [False], [0] * 256, [float('nan')], {'a': object()}])
def test_existing_locator_limits(locator):
    assert not formats._valid_locator(locator)


@pytest.mark.parametrize('suffix', ['.md', '.fb2'])
@pytest.mark.parametrize('locator', [{'path': '\ud800'}, {'\udfff': 1}])
def test_dispatch_rejects_bad_parser_locator(monkeypatch, suffix, locator):
    # Deliberately injected parser output exercises the dispatcher contract,
    # not a real parser's fidelity or the full import pipeline.
    data = b'preview'
    module_name = ('document_formats_text' if suffix == '.md' else 'document_formats_xml')
    module = ModuleType('carr_library.extract.' + module_name)
    def extract(*args, **kwargs):
        return {'status': 'review_required', 'records': [{
            'raw_text': 'preview', 'text_sha256': sha256(data).hexdigest(),
            'physical_index': None, 'printed_label': None,
            'printed_label_verified': False, 'logical_locator': locator}],
            'provenance': {'asset_sha256': sha256(data).hexdigest()}, 'warnings': []}
    setattr(module, 'extract_text_document' if suffix == '.md' else 'extract_xml_document', extract)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    with pytest.raises(ValueError, match='invalid logical segment'):
        formats.extract_document(data, suffix)
