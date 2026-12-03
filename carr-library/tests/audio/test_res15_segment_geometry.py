import importlib
import os
import unicodedata

import pytest

# Full checkout: omit RES15_SEGMENT_MODULE. Isolated replay: explicit fragment.
module = importlib.import_module(os.environ.get('RES15_SEGMENT_MODULE', 'carr_library.audio.production'))
speech_segments = module.speech_segments


@pytest.mark.parametrize('maximum', [32, 400, 7000])
@pytest.mark.parametrize('marks', ['\u0301', '\u0301\u0323', '\u034f\u0301'])
def test_forced_boundary_keeps_combining_marks(maximum, marks):
    value = 'я' * (maximum - 1) + 'а' + marks + 'б' * (maximum + 11)
    pieces = speech_segments(value, maximum)
    assert ''.join(pieces) == value
    assert all(0 < len(piece) <= maximum for piece in pieces)
    assert all(not unicodedata.category(piece[0]).startswith('M') for piece in pieces[1:])


@pytest.mark.parametrize('value', ['Українська мова. ' * 60, 'Dzień dobry! ' * 80,
                                   '日本語の文章です。' * 100, 'Word\t\n' * 120,
                                   'x' * 801, 'A' + ' ' * 1000])
def test_exact_unicode_and_whitespace(value):
    pieces = speech_segments(value, 400)
    assert ''.join(pieces) == value
    assert all(0 < len(piece) <= 400 for piece in pieces)


@pytest.mark.parametrize('maximum', [True, False, 0, -1, 1.5, '400'])
def test_invalid_engine_budget(maximum):
    with pytest.raises(ValueError):
        speech_segments('sample', maximum)


def test_cluster_larger_than_limit_is_rejected():
    with pytest.raises(ValueError, match='combined character'):
        speech_segments('а' + '\u0301' * 401, 400)


def test_empty_and_exact_limit():
    assert speech_segments('', 400) == ()
    assert speech_segments('а' * 399 + '\u0301', 400) == ('а' * 399 + '\u0301',)
