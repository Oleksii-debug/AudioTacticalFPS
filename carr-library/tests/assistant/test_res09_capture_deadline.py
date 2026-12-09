"""The selected capture allowance includes page extraction and final validation."""

import pytest
from carr_library.assistant import translation_structure as structure
from carr_library.reader import book_source


@pytest.mark.parametrize('stage', ['capture', 'pages', 'blocks', 'validation', 'none'])
@pytest.mark.parametrize('elapsed', [0.1, 0.2, 1.0])
def test_capture_deadline_includes_all_source_work(monkeypatch, stage, elapsed):
    clock, calls = [0.0], []
    monkeypatch.setattr(structure, 'monotonic', lambda: clock[0])
    def advance(name):
        calls.append(name)
        if stage == name:
            clock[0] = elapsed
    def capture(*args, **kwargs):
        assert kwargs['timeout'] == 0.1
        advance('capture')
        return [dict(title='Synthetic', source_anchor={}, source_metadata={}, source_topic=None)]
    def pages(source):
        advance('pages')
        return [{'raw_text': 'Олена — Olena 42', 'location': {}, 'ordinal': 1}]
    def blocks(value, **kwargs):
        advance('blocks')
        return ([{'text': value}], None)
    def validate(value, *, cancelled=lambda: False):
        advance('validation')
        cancelled()
        return value
    monkeypatch.setattr(book_source, 'capture_sources', capture)
    monkeypatch.setattr(book_source, 'source_pages', pages)
    monkeypatch.setattr(structure, '_location', lambda value: value)
    monkeypatch.setattr(structure, '_blocks', blocks)
    monkeypatch.setattr(structure, 'validate_structure', validate)
    if stage == 'none':
        result = structure.capture_library(None, [{}], timeout=0.1)
        assert result['documents'][0]['sections'] == [{'text': 'Олена — Olena 42'}]
        assert calls == ['capture', 'pages', 'blocks', 'validation']
    else:
        with pytest.raises(TimeoutError):
            structure.capture_library(None, [{}], timeout=0.1)
        assert calls == {'capture': ['capture'], 'pages': ['capture', 'pages'],
                         'blocks': ['capture', 'pages', 'blocks', 'validation'],
                         'validation': ['capture', 'pages', 'blocks', 'validation']}[stage]


@pytest.mark.parametrize('timeout', [True, False, None, '1', 0, -1, 0.0001, 3601, float('inf'), float('nan')])
def test_invalid_capture_allowance_never_calls_source(monkeypatch, timeout):
    calls = []
    monkeypatch.setattr(book_source, 'capture_sources', lambda *args, **kwargs: calls.append('capture'))
    with pytest.raises(ValueError):
        structure.capture_library(None, [{}], timeout=timeout)
    assert calls == []
