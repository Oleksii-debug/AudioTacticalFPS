"""Synthetic orthography checks; not model or acoustic-quality evidence."""
import pytest
from carr_library.transcription_quality import _words, review_recognized_words


@pytest.mark.parametrize('expected,recognized', [
    ('п’ять books', 'п‘ять BOOKS'),
    ('об’єкт', 'обʼєкт'),
    ('well-known', 'well‐known'),
    ('українсько-англійський', 'українсько‑англійський'),
    ('It’s п’я́ть well-known books.', 'It‘s пʼять well‑known books!'),
    ('café', 'cafe\u0301'),
])
def test_orthographic_variants_do_not_inflate_word_errors(expected, recognized):
    report = review_recognized_words(expected, recognized)
    assert report['matches'] and report['differences'] == ()
    if 'word_error_rate' in report:
        assert report['word_error_rate'] == 0


@pytest.mark.parametrize('text,tokens', [
    ('किताब', ('किताब',)),
    ('ภาษาไทย', ('ภาษาไทย',)),
    ('عَرَبِيّ', ('عَرَبِيّ',)),
    ('q\u0307uiet', ('q\u0307uiet',)),
    ('q\u0307-word', ('q\u0307-word',)),
    ('п’ять 12,5 and 3.14', ("п'ять", '12,5', 'and', '3.14')),
    ('one—two 1−2', ('one', 'two', '1', '2')),
    ('one--two “quoted”', ('one', 'two', 'quoted')),
    ('\u0301word', ('word',)),
])
def test_token_geometry(text, tokens):
    assert _words(text) == tokens


@pytest.mark.parametrize('expected,recognized', [
    ('q\u0307uiet', 'quiet'),
    ('café', 'cafe'),
    ('عَرَبِيّ', 'عربي'),
    ('12,5', '12.5'),
    ('well-known', 'well known'),
    ('п’ять', 'пять'),
])
def test_meaningful_distinctions_remain_visible(expected, recognized):
    report = review_recognized_words(expected, recognized)
    assert not report['matches'] and report['differences']
    if 'word_error_rate' in report:
        assert report['word_error_rate'] > 0


@pytest.mark.parametrize('expected,recognized', [('a\ud800', 'a'), ('a', 'a\udfff')])
def test_non_unicode_scalar_text_is_rejected(expected, recognized):
    with pytest.raises(ValueError, match='Unicode'):
        review_recognized_words(expected, recognized)


@pytest.mark.parametrize('text', ['a ' * 2001, 'a' * 24001])
def test_original_bounds_remain(text):
    with pytest.raises(ValueError):
        _words(text)


def test_ascii_tokenization_remains_compatible_with_original_regex():
    import random
    import re
    import string
    old = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+(?:['-][^\W\d_]+)*")
    rng = random.Random(707)
    alphabet = string.ascii_letters + string.digits + "'-.,_!? \t\n"
    for _ in range(5000):
        text = ''.join(rng.choices(alphabet, k=rng.randrange(0, 100)))
        assert _words(text) == tuple(old.findall(text))


def test_exact_word_budget_is_accepted():
    assert len(_words('a ' * 2000)) == 2000
