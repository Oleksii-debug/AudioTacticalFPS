"""Synthetic review control/known-silence checks, not ASR inference evidence."""
import pytest
from carr_library import transcription_quality as quality


def test_cancelled_before_text_processing(monkeypatch):
    def forbidden(*args):
        pytest.fail('tokenization after cancellation')
    monkeypatch.setattr(quality, '_words', forbidden)
    with pytest.raises(InterruptedError):
        quality.review_recognized_words('a', 'b', cancelled=lambda: True)


@pytest.mark.parametrize('stop_after', [1, 2])
def test_cancel_between_tokenization_phases(monkeypatch, stop_after):
    original = quality._words
    calls = []
    def tokenize(text):
        calls.append(text)
        return original(text)
    monkeypatch.setattr(quality, '_words', tokenize)
    with pytest.raises(InterruptedError):
        quality.review_recognized_words('a', 'b', cancelled=lambda: len(calls) >= stop_after)
    assert len(calls) == stop_after


def test_cancel_before_first_reading_aid_region(monkeypatch):
    original = quality.SequenceMatcher.__init__
    stopped = False
    def initialize(self, *args, **kwargs):
        nonlocal stopped
        original(self, *args, **kwargs)
        stopped = True
    def forbidden(*args, **kwargs):
        pytest.fail('matching region after cancellation')
    monkeypatch.setattr(quality.SequenceMatcher, '__init__', initialize)
    monkeypatch.setattr(quality.SequenceMatcher, 'find_longest_match', forbidden)
    with pytest.raises(InterruptedError):
        quality.review_recognized_words('one two one three', 'four two five three', cancelled=lambda: stopped)


def test_cancel_after_first_reading_aid_region(monkeypatch):
    original = quality.SequenceMatcher.find_longest_match
    stopped = False
    calls = []
    def match(self, *args, **kwargs):
        nonlocal stopped
        calls.append(1)
        result = original(self, *args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(quality.SequenceMatcher, 'find_longest_match', match)
    with pytest.raises(InterruptedError):
        quality.review_recognized_words('one two one three', 'four two five three', cancelled=lambda: stopped)
    assert len(calls) == 1


def test_cancel_after_final_opcode_processing(monkeypatch):
    original = quality.SequenceMatcher.get_opcodes
    stopped = False
    def opcodes(self):
        nonlocal stopped
        original(self)
        stopped = True
        return []
    monkeypatch.setattr(quality.SequenceMatcher, 'get_opcodes', opcodes)
    with pytest.raises(InterruptedError):
        quality.review_recognized_words('same', 'same', cancelled=lambda: stopped)


@pytest.mark.parametrize('recognized,count', [('', 0), ('!!!', 0), ('Hello', 1), ('Привіт world!', 2)])
def test_known_silence_is_explicit_and_never_fabricates_wer(recognized, count):
    report = quality.review_recognized_words('', recognized, allow_empty_reference=True)
    assert report['reference_words'] == 0
    assert report['recognized_words'] == count
    assert report['matches'] == (count == 0)
    if count:
        assert report['differences'][0]['kind'] == 'insert'
    if 'word_error_rate' in report:
        assert report['word_error_rate'] is None
        assert report['word_errors'] == report['insertions'] == count
        assert report['deletions'] == report['substitutions'] == 0


@pytest.mark.parametrize('expected,flag', [('', False), ('!!!', True), (' ', True), ('', 1)])
def test_accidental_empty_reference_remains_rejected(expected, flag):
    with pytest.raises(ValueError, match='exact words'):
        quality.review_recognized_words(expected, 'Hello', allow_empty_reference=flag)


def test_normalized_existing_review_is_unchanged():
    old = quality.review_recognized_words('П’ять слів в Украї́ні!', "п'ять слів в Україні.")
    new = quality.review_recognized_words('П’ять слів в Украї́ні!', "п'ять слів в Україні.", cancelled=lambda: False, allow_empty_reference=True)
    assert old == new and new['matches']
    report = quality.review_recognized_words('We checked each word carefully.', 'We checked word very carefully.')
    assert [row['kind'] for row in report['differences']] == ['delete', 'insert']
