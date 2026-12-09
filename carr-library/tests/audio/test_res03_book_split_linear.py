"""Blank-line geometry and bounded scan work on synthetic literal books."""
import pytest
from carr_library.audio.book_plan import SplitOptions, split_parts


def split(text, mode='blank-lines', **kwargs):
    return split_parts({'text': text, 'source_anchor': {'positions': []}},
                       SplitOptions(mode=mode, **kwargs))


@pytest.mark.parametrize('separator', ['\n\n', '\r\r', '\r\n\r\n', '\r\n\n', '\n\r', '\r\n\r', '\r \t\r', '\r\n \t\n'])
def test_blank_lines_keep_exact_source(separator):
    first = 'Перша глава' + separator
    text = first + 'Second chapter'
    parts = split(text)
    assert [(p.start, p.end) for p in parts] == [(0, len(first)), (len(first), len(text))]
    assert ''.join(text[p.start:p.end] for p in parts) == text


@pytest.mark.parametrize('separator', ['\r\n', '\r', '\n'])
def test_single_line_break_is_not_blank_line(separator):
    text = 'А' + separator + 'Б'
    assert [(p.start, p.end) for p in split(text)] == [(0, len(text))]


class CountedText(str):
    def __new__(cls, value):
        obj = super().__new__(cls, value)
        obj.sliced = 0
        return obj

    def __getitem__(self, key):
        result = super().__getitem__(key)
        if isinstance(key, slice):
            self.sliced += len(result)
        return result


@pytest.mark.parametrize('mode,options,prefix', [
    ('paragraphs', {}, '\n' * 4000),
    ('characters', {'characters': 8}, ' ' * 32000),
])
def test_whitespace_is_scanned_at_most_once(mode, options, prefix):
    text = CountedText(prefix + 'А')
    parts = split(text, mode, **options)
    assert [(p.start, p.end) for p in parts] == [(0, len(text))]
    assert text.sliced <= len(text)


def test_whitespace_only_candidate_ranges_stay_attached():
    text = '  А\n\n\nБ\n\n  '
    parts = split(text, 'paragraphs')
    assert [text[p.start:p.end] for p in parts] == ['  А\n', '\n\nБ\n\n  ']


def test_scan_still_checks_cancel_between_whitespace_boundaries():
    calls = iter([False, False, True])
    with pytest.raises(InterruptedError):
        split_parts({'text': '\n' * 100 + 'А', 'source_anchor': {'positions': []}},
                    SplitOptions(mode='paragraphs'), cancelled=lambda: next(calls))
