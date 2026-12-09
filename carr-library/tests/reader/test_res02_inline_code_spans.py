"""Keep complete equal-delimiter inline code literal in speech proposals."""
import pytest
from types import SimpleNamespace
from carr_library.reader import speech_normalization as module

from carr_library.reader.speech_normalization import SpeechOptions, prepare_speech, validate_preview


@pytest.mark.parametrize(('source', 'expected'), [
    ('Text `` x ` y 12 `` 5', 'Text `` x ` y 12 `` five'),
    ('Text `a`` 12 ` 3', 'Text `a`` 12 ` three'),
    ('Text ``a`b`` `3` 4', 'Text ``a`b`` `3` four'),
    ('before ```x`` 12 ``` 4', 'before ```x`` 12 ``` four'),
    ('Text ``a``` 12 `` 8', 'Text ``a``` 12 `` eight'),
    ('Text `12` 5', 'Text `12` five'),
    ('a`x`b 9', 'a`x`b nine'),
    ('Text ``a ` 1``', 'Text ``a ` 1``'),
    ('Text `` e.g. & ` 12 `` 5', 'Text `` e.g. & ` 12 `` five'),
    ('Text `` 12 ` 5', 'Text `` twelve ` five'),
    ('Text `x\r\ny` 5', 'Text `x\r\ny` five'),
    ('Text ```` 12', 'Text ```` twelve'),
    ('12 13', 'twelve thirteen'),
])
def test_inline_code_delimiter_length(source, expected):
    options = SpeechOptions(mode='speech', locale='en-US', numbers=True,
                            abbreviations=True, symbols=True)
    preview = prepare_speech(source, options)
    assert preview.source == source
    assert preview.text == expected
    assert validate_preview(preview) is preview


def test_ukrainian_and_english_code_is_literal_in_ukrainian_profile():
    source = 'до ``ім’я ` 2026 & e.g.`` 5'
    preview = prepare_speech(source, SpeechOptions(mode='speech', locale='uk-UA',
                             numbers=True, abbreviations=True, symbols=True))
    assert preview.text == "до ``ім’я ` 2026 & e.g.`` п'ять"
    assert len(preview.edits) == 1
    assert preview.edits[0].before == '5'


def test_inline_code_inside_explicit_read_heading():
    source = '# Code `` x ` 12 `` 5\r\n'
    preview = prepare_speech(source, SpeechOptions(mode='speech', locale='en-US',
                             numbers=True, headings='read'))
    assert preview.text == 'Heading level one: Code `` x ` 12 `` five\r\n'
    assert preview.source == source


@pytest.mark.parametrize(('source', 'expected'), [
    ('Visit https://example.test/a`b 12` 3',
     'Visit https://example.test/a`b twelve` three'),
    ('Text `https://example.test/a`5', 'Text `https://example.test/a`five'),
    ('Text `https://example.test/a`2`www.test/`3',
     'Text `https://example.test/a`two`www.test/`three'),
    ('Text & `1` & 2', 'Text ampersand `1` ampersand two'),
    (r'Use \`12` 3', r'Use \`12` three'),
    ('Text `12\n5` 3', 'Text `twelve\nfive` three'),
    ('Text `12\r\n5` 3', 'Text `twelve\r\nfive` three'),
])
def test_bounded_code_scan_preserves_token_priority_and_line_boundaries(source, expected):
    preview = prepare_speech(source, SpeechOptions(mode='speech', locale='en-US',
                             numbers=True, symbols=True))
    assert preview.source == source
    assert preview.text == expected
    assert validate_preview(preview) is preview
    assert all(source[edit.start:edit.end] == edit.before for edit in preview.edits)


def unmatched_runs_source():
    return 'Text ' + ''.join('`' * size + ' x ' for size in range(1, 629)) + ' 12'


def test_many_unmatched_runs_keep_exact_source_and_bounded_progress(monkeypatch):
    source = unmatched_runs_source()
    assert len(source) == 199398
    # Count cooperative checkpoints instead of asserting a host-speed limit.
    monkeypatch.setattr(module, 'perf_counter_ns', lambda: 0)
    checks = 0
    def progress():
        nonlocal checks
        checks += 1
        assert checks <= 10 * 629
        return False
    preview = prepare_speech(source, SpeechOptions(mode='speech', locale='en-US',
                             numbers=True), cancelled=progress)
    assert checks >= 628
    assert preview.source == source and preview.text == source[:-2] + 'twelve'
    assert len(preview.edits) == 1
    edit = preview.edits[0]
    assert (edit.start, edit.end, edit.before, edit.after) == (len(source)-2, len(source), '12', 'twelve')
    assert validate_preview(preview) is preview


def forbid_ordinary_tokenization(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Ordinary tokenization was reached before the inline-scan checkpoint.')
    monkeypatch.setattr(module, '_TOKEN', SimpleNamespace(search=unexpected, finditer=unexpected))


@pytest.mark.parametrize('stop_at', [12, 650, 1280])
def test_cancellation_interrupts_inline_index_before_tokenization(monkeypatch, stop_at):
    forbid_ordinary_tokenization(monkeypatch)
    checks = 0
    def stop():
        nonlocal checks
        checks += 1
        return checks >= stop_at
    with pytest.raises(InterruptedError, match='cancelled'):
        prepare_speech(unmatched_runs_source(), SpeechOptions(mode='speech',
                       locale='en-US', numbers=True), cancelled=stop)
    assert checks == stop_at


@pytest.mark.parametrize('expire_at', [12, 650, 1280])
def test_deadline_interrupts_inline_index_before_tokenization(monkeypatch, expire_at):
    forbid_ordinary_tokenization(monkeypatch)
    ticks = 0
    def clock():
        nonlocal ticks
        ticks += 1
        return 1_000_000 if ticks >= expire_at else 0
    monkeypatch.setattr(module, 'perf_counter_ns', clock)
    with pytest.raises(TimeoutError, match='deadline'):
        prepare_speech(unmatched_runs_source(), SpeechOptions(mode='speech',
                       locale='en-US', numbers=True), timeout=.001)
    assert ticks == expire_at


def test_literal_code_spans_still_consume_the_existing_token_allowance(monkeypatch):
    monkeypatch.setattr(module, 'MAX_TOKENS', 2)
    with pytest.raises(ValueError, match='token allowance'):
        prepare_speech('`1` `2` `3`', SpeechOptions(mode='speech', locale='en-US', numbers=True))


def test_explicit_multiline_footnote_does_not_pair_code_across_lines():
    source = '[^note]: Text `12\n    5` 3\n'
    preview = prepare_speech(source, SpeechOptions(mode='speech', locale='en-US',
                             numbers=True, footnotes='read'))
    assert preview.source == source
    assert preview.text == 'Footnote note: Text `twelve\nfive` three\n'
    assert len(preview.edits) == 1 and preview.edits[0].kind == 'footnote'
    assert validate_preview(preview) is preview
