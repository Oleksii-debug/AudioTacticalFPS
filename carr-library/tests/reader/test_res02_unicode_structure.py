"""Keep the splitlines() boundary contract in reviewed speech copies."""
from hashlib import sha256

import pytest
from carr_library.reader.speech_normalization import SpeechOptions, prepare_speech, validate_preview
from carr_library.assistant.translation_literals import backtick_run_links

BREAKS = ('\n', '\r\n', '\r', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029')


def verify(source, expected, locale='en-US', **choices):
    p = prepare_speech(source, SpeechOptions(mode='speech', locale=locale, numbers=True, **choices))
    assert p.source == source
    assert p.source_sha256 == sha256(source.encode()).hexdigest()
    assert p.text == expected
    assert p.output_sha256 == sha256(expected.encode()).hexdigest()
    assert validate_preview(p) is p
    return p


@pytest.mark.parametrize('sep', BREAKS)
@pytest.mark.parametrize('locale,title,num', [('en-US','Heading level one: Title ', 'two'), ('uk-UA','Заголовок рівня один: Title ', 'два')])
def test_heading_skip_and_read_keep_exact_line_boundary(sep, locale, title, num):
    source = '# Title 2' + sep + 'Text 2'
    verify(source, sep + 'Text ' + num, locale, headings='skip')
    verify(source, title + num + sep + 'Text ' + num, locale, headings='read')


@pytest.mark.parametrize('sep', BREAKS)
@pytest.mark.parametrize('marker', ['```', '~~~'])
def test_fence_read_and_skip_keep_exact_boundary(sep, marker):
    source = marker + 'txt' + sep + '12 & x' + sep + marker + sep + 'Text 2'
    verify(source, sep + 'Text two', code='skip')
    verify(source, 'Code.' + sep + '12 & x' + sep + 'End code.' + sep + 'Text two', code='read')
    verify(source, source[:-1] + 'two', code='keep')


@pytest.mark.parametrize('sep', BREAKS)
def test_footnote_multiline_inline_code_does_not_cross_boundary(sep):
    source = '[^note]: Text `12' + sep + '    5` 3' + sep + 'Next 2'
    verify(source, 'Footnote note: Text `twelve' + sep + 'five` three' + sep + 'Next two', footnotes='read')
    verify(source, sep + 'Next two', footnotes='skip')
    verify(source, source[:-1] + 'two', footnotes='keep')


@pytest.mark.parametrize('sep', BREAKS)
def test_table_read_skip_preserve_original_line_boundary(sep):
    source = sep.join(('| A | B |', '| --- | --- |', '| x | 2 |', 'Next 2'))
    verify(source, sep + 'Next two', tables='skip')
    verify(source, sep.join(('Table.', 'Row one. Column one: A; Column two: B',
        'Row two. Column one: x; Column two: two', 'Next two')), tables='read')


@pytest.mark.parametrize('sep', BREAKS)
def test_shared_inline_scan_respects_single_line_only(sep):
    text = '`12' + sep + '5`'
    runs, following = backtick_run_links(text, check=lambda: None, run_limit=10, single_line=True)
    assert len(runs) == 2 and following == [None, None]
    assert backtick_run_links(text, check=lambda: None, run_limit=10, single_line=False)[1] == [1, None]
