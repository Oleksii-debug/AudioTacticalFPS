"""Exact source navigation for decimal points without an integer prefix."""
import pytest

from carr_library.reader.live_speech import SpeechSelection, select_range, next_utterance


@pytest.mark.parametrize('first', [
    '.5 is half.', 'Value .5.', 'Значення −.5.', 'Value +.5.',
    'Value -.5.', 'Value (.5).', '« .5» is half.', 'Value [.5].',
    'Значення .٥.', '3.14.', 'v1.2.3.', 'Value 3.14.',
])
def test_decimal_is_retained_in_one_sentence(first):
    text = first + ' Next.'
    for cursor in range(len(first)):
        assert select_range(text, 'sentence', cursor=cursor) == SpeechSelection(0, len(first))
    assert next_utterance(text, 0, len(text)) == SpeechSelection(0, len(first))
    assert select_range(text, 'sentence', cursor=len(first)) == SpeechSelection(len(first), len(text))


@pytest.mark.parametrize('first,second', [
    ('End.', 'Next.'), ('End..', '5.'), ('End...', '5.'),
    ('End!', '5.'), ('End?', '5.'), ('Done。', '5.'),
    ('v.', '5.'), ('!', '5.'), ('First.', ' Second.'),
])
def test_navigation_retains_terminal_punctuation(first, second):
    text = first + second
    assert select_range(text, 'sentence', cursor=0) == SpeechSelection(0, len(first))
    assert select_range(text, 'sentence', cursor=len(first)) == SpeechSelection(len(first), len(text))


@pytest.mark.parametrize('separator', ['\n', '\r\n', '\u2028', '\u2029'])
def test_leading_decimal_after_line_break(separator):
    text = 'First.' + separator + '.5 is half.'
    start = len('First.' + separator)
    assert select_range(text, 'sentence', cursor=start) == SpeechSelection(start, len(text))
    assert next_utterance(text, 6, len(text)) == SpeechSelection(start, len(text))
