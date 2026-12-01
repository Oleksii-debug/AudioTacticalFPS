"""Speech-copy admission: exact structure, bounded output, final cancellation."""
from hashlib import sha256

import pytest

from carr_library.reader import speech_normalization as module, ukrainian_stress
from carr_library.reader.speech_normalization import SpeechOptions, prepare_speech


def spoken(locale='en-US', **choices):
    return SpeechOptions(mode='speech', locale=locale, **choices)


@pytest.mark.parametrize('timeout', [10**400, -(10**400), float('inf'), float('-inf'), float('nan'),
                                     False, 0, .0001, 11, '2'])
def test_invalid_deadline_fails_with_the_same_actionable_error(timeout):
    with pytest.raises(ValueError, match='deadline'):
        prepare_speech('12', spoken(numbers=True), timeout=timeout)


@pytest.mark.parametrize('cancelled', [None, False, 'stop'])
def test_invalid_cancellation_is_rejected_at_preview_boundary(cancelled):
    with pytest.raises(ValueError, match='callable'):
        prepare_speech('12', spoken(numbers=True), cancelled=cancelled)


@pytest.mark.parametrize('cancelled', [None, False, 'stop'])
def test_invalid_stress_cancellation_does_not_call_dictionary(cancelled, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('The dictionary must not run with an invalid cancellation check.')
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', forbidden)
    with pytest.raises(ValueError, match='callable'):
        module.prepare_ukrainian_stress('слово', None, cancelled=cancelled)


def test_stress_preview_cancellation_before_dictionary(monkeypatch):
    calls = []
    def worker(root, text, **kwargs):
        calls.append(text)
        return text
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', worker)
    with pytest.raises(InterruptedError):
        module.prepare_ukrainian_stress('слово', None, cancelled=lambda: True)
    assert calls == []


@pytest.mark.parametrize('proposed', ['слово', 'сло́во'])
def test_stress_preview_cancellation_after_dictionary(proposed, monkeypatch):
    stop = False
    def worker(root, text, **kwargs):
        nonlocal stop
        stop = True
        return proposed
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', worker)
    with pytest.raises(InterruptedError):
        module.prepare_ukrainian_stress('слово', None, cancelled=lambda: stop)


def test_stress_preview_cancellation_during_final_validation(monkeypatch):
    stop = False
    actual = module.validate_preview
    def review(preview):
        nonlocal stop
        result = actual(preview)
        stop = True
        return result
    monkeypatch.setattr(module, 'validate_preview', review)
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress',
                        lambda *a, **k: 'сло́во')
    with pytest.raises(InterruptedError):
        module.prepare_ukrainian_stress('слово', None, cancelled=lambda: stop)


@pytest.mark.parametrize('proposed', [None, 42, '\ud800'])
def test_stress_preview_rejects_malformed_dictionary_output(proposed, monkeypatch):
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', lambda *a, **k: proposed)
    with pytest.raises(ValueError, match='Unicode'):
        module.prepare_ukrainian_stress('слово', None)


def test_stress_preview_binds_original_and_mixed_text(monkeypatch):
    original = 'слово, за́мок, New York 42.'
    proposed = 'сло́во, за́мок, New York 42.'
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', lambda *a, **k: proposed)
    result = module.prepare_ukrainian_stress(original, None)
    assert result.source == original and result.text == proposed
    assert result.source_sha256 == sha256(original.encode()).hexdigest()
    assert result.output_sha256 == sha256(proposed.encode()).hexdigest()
    assert module.validate_preview(result) is result


MALFORMED = [
    '| A | B |\n| --- | --- | --- |\n| x | y |\n',
    '| A | B | C |\n| --- | --- |\n| x | y | z |\n',
    '| A |\n| --- | --- |\n| x |\n',
    '| A | B |\n|| --- | --- ||\n| x | y |\n',
]


@pytest.mark.parametrize('source', MALFORMED)
@pytest.mark.parametrize('action', ['read', 'skip'])
def test_inconsistent_table_separator_requires_review(source, action):
    with pytest.raises(ValueError, match='consistent pipe tables'):
        prepare_speech(source, spoken(tables=action))


@pytest.mark.parametrize('source', MALFORMED)
def test_keep_preserves_ambiguous_table_bytes(source):
    result = prepare_speech(source, spoken(tables='keep', numbers=True))
    assert result.text == source and not result.edits


@pytest.mark.parametrize(('locale', 'expected'), [
    ('en-US', 'Table.\r\nRow one. Column one: A; Column two: B\r\nRow two. Column one: x; Column two: two\r\n'),
    ('uk-UA', 'Таблиця.\r\nРядок один. Стовпець один: A; Стовпець два: B\r\nРядок два. Стовпець один: x; Стовпець два: два\r\n'),
])
def test_consistent_table_preserves_exact_source_and_labels(locale, expected):
    source = '| A | B |\r\n| :--- | ---: |\r\n| x | 2 |\r\n'
    result = prepare_speech(source, spoken(locale, tables='read', numbers=True))
    assert result.source == source and result.text == expected
    assert len(result.edits) == 1 and result.edits[0].before == source
    assert module.validate_preview(result) is result
    assert prepare_speech(source, spoken(locale, tables='skip')).text == '\r\n'


def test_row_limit_is_checked_before_materializing_all_cells(monkeypatch):
    source = '| A | B |\n| --- | --- |\n' + '| x | y |\n' * 2000
    actual = module._table_cells
    calls = []
    def parse(line):
        calls.append(line)
        return actual(line)
    monkeypatch.setattr(module, '_table_cells', parse)
    with pytest.raises(ValueError, match='consistent pipe tables'):
        prepare_speech(source, spoken(tables='skip'), timeout=10)
    assert len(calls) <= 2


def test_invalid_early_row_stops_before_materializing_later_rows(monkeypatch):
    source = '| A | B |\n| --- | --- |\n| x |\n' + '| x | y |\n' * 100
    actual = module._table_cells
    calls = []
    def parse(line):
        calls.append(line)
        return actual(line)
    monkeypatch.setattr(module, '_table_cells', parse)
    with pytest.raises(ValueError, match='consistent pipe tables'):
        prepare_speech(source, spoken(tables='skip'))
    assert len(calls) <= 3


def test_output_allowance_charges_final_prefix_not_unprocessed_suffix(monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 7)
    source = '1\n```\n' + 'x' * 50 + '\n```\n'
    result = prepare_speech(source, spoken(numbers=True, code='skip'))
    assert result.text == 'one\n\n' and result.source == source
    assert module.validate_preview(result) is result


@pytest.mark.parametrize('source', ['& ' * 20, '&\n' * 20])
def test_output_budget_stops_accumulating_edits_before_final_join(source, monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 40)
    actual = module.SpeechEdit
    calls = []
    def retain(*args):
        calls.append(args)
        return actual(*args)
    monkeypatch.setattr(module, 'SpeechEdit', retain)
    with pytest.raises(ValueError, match='output allowance'):
        prepare_speech(source, spoken(symbols=True))
    assert len(calls) <= 5


def test_table_output_budget_stops_before_rendering_all_rows(monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 100)
    source = '| A | B |\n| --- | --- |\n' + '| x | y |\n' * 100
    actual = module._cardinal
    calls = []
    def ordinal(*args, **kwargs):
        calls.append(args)
        return actual(*args, **kwargs)
    monkeypatch.setattr(module, '_cardinal', ordinal)
    with pytest.raises(ValueError, match='output allowance'):
        prepare_speech(source, spoken(tables='read'))
    assert len(calls) <= 12


@pytest.mark.parametrize('limit, succeeds', [(7, True), (6, False)])
def test_exact_output_limit(limit, succeeds, monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', limit)
    if succeeds:
        assert prepare_speech('1 2', spoken(numbers=True)).text == 'one two'
    else:
        with pytest.raises(ValueError, match='output allowance'):
            prepare_speech('1 2', spoken(numbers=True))


def test_unchanged_tail_counts_against_output_allowance(monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 8)
    with pytest.raises(ValueError, match='output allowance'):
        prepare_speech('1\nabcdef', spoken(numbers=True))
