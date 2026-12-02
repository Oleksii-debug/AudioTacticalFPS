"""Keep complete equal-delimiter inline code literal in speech proposals."""
import pytest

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
