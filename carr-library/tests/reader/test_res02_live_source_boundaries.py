"""Preserve combined letters at automatic speech boundaries and bind resume lengths."""
from dataclasses import asdict
import json
import unicodedata

import pytest

from carr_library.reader import live_speech as ls
from carr_library.reader.reading_state import ReadingLocation


@pytest.mark.parametrize('prefix,cluster', [
    ('х' * 31, 'а\u0301'),
    ('х' * 30, 'ї\u0301\u0323'),
    ('x' * 31, 'и\u0306'),
    ('x' * 31, '!\u0301'),
    ('x' * 31, 'A\ufe0f'),
])
def test_automatic_boundaries_do_not_separate_combining_marks(prefix, cluster):
    text = prefix + cluster + ' далі.'
    first = ls.next_utterance(text, 0, len(text), maximum=32)
    assert text[first.start:first.end] == prefix
    second = ls.next_utterance(text, first.end, len(text), maximum=32)
    assert text[second.start:second.end] == cluster + ' далі.'
    assert not unicodedata.category(text[second.start]).startswith('M')
    assert ls.next_utterance(text, second.end, len(text), maximum=32) is None


def test_overlong_combining_sequence_fails_without_empty_or_split_utterance():
    text = 'а' + '\u0301' * 32 + ' далі.'
    with pytest.raises(ValueError, match='combined character'):
        ls.next_utterance(text, 0, len(text), maximum=32)


def test_explicit_range_does_not_extend_beyond_its_source_selection():
    text = 'x' * 31 + 'а\u0301'
    assert ls.next_utterance(text, 0, 32, maximum=32) == ls.SpeechSelection(0, 32)


@pytest.mark.parametrize('text', ['First sentence. Second!', 'first\nsecond', 'x' * 3100,
                                  'word ' * 900, 'Ки́їв — Україна. English text.'])
def test_normal_utterance_iteration_retains_every_nonspace_character(text):
    cursor = 0
    parts = []
    while (span := ls.next_utterance(text, cursor, len(text), maximum=32)) is not None:
        assert 0 < span.end - span.start <= 32
        assert span.start >= cursor and not text[cursor:span.start].strip()
        parts.append(text[span.start:span.end])
        cursor = span.end
    assert ''.join(''.join(parts).split()) == ''.join(text.split())


def saved_row(text, location, characters, cursor):
    digest = ls.text_hash(text)
    identity = ({'workspace': location.workspace, 'edition': location.edition}
                if location else {'text_sha256': digest, 'location': None})
    return {'key': ls.text_hash(json.dumps(identity, sort_keys=True, ensure_ascii=False)),
            'text_sha256': digest, 'characters': characters, 'cursor': cursor,
            'location': asdict(location) if location else None,
            'settings': asdict(ls.SpeechSettings('fixture:voice', 'uk')),
            'updated_at': '2026-01-01T00:00:00.000000Z'}


@pytest.mark.parametrize('anchored', [False, True])
@pytest.mark.parametrize('delta,cursor_beyond', [(20, False), (20, True), (-1, False)])
def test_resume_rejects_redundant_character_count_that_disagrees_with_exact_text(tmp_path, anchored, delta, cursor_beyond):
    text = 'Ки́їв. English.'
    loc = ReadingLocation('library', 'edition', 'rev', 'logical_segment', 1,
                          ls.text_hash(text), 'a' * 64) if anchored else None
    store = ls.SpeechPositionStore(tmp_path)
    row = saved_row(text, loc, len(text) + delta, len(text) + 1 if cursor_beyond else 1)
    raw = json.dumps({'schema': 'carr-live-reading/1', 'positions': [row]}).encode()
    store.path.write_bytes(raw)
    # The serialized row is structurally valid but not bound to the source length.
    assert len(ls.decode_positions(raw)) == 1
    with pytest.raises(ValueError, match='character count'):
        store.load(text, loc)
    assert store.path.read_bytes() == raw


@pytest.mark.parametrize('anchored', [False, True])
def test_resume_valid_unicode_and_stale_source_keep_existing_contract(tmp_path, anchored):
    text = 'Ки́їв. 📚 English.'
    loc = ReadingLocation('library', 'edition', 'rev', 'logical_segment', 1,
                          ls.text_hash(text), 'a' * 64) if anchored else None
    store = ls.SpeechPositionStore(tmp_path)
    row = saved_row(text, loc, len(text), len(text))
    raw = json.dumps({'schema': 'carr-live-reading/1', 'positions': [row]}).encode()
    store.path.write_bytes(raw)
    assert store.load(text, loc) == row
    assert store.load(text + ' changed', loc) is None
    assert store.path.read_bytes() == raw
