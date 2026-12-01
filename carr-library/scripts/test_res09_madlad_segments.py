from copy import deepcopy
import pytest
from res09_madlad_segments import refine, segments


@pytest.mark.parametrize('value,limit', [
    ('short', 5), ('One. Two. Three. Four.', 12), ('абв гґд єжи зій', 5),
    ('  abc   def\tghi\r\njkl  ', 6), ('a b\u00a0c\u202fd e', 3),
    ('a'*8 + ' ' + 'b'*8, 8), (' '*15, 5), ('é🙂 你好世界 abc def', 5),
])
def test_exact_segmentation(value, limit):
    rows = segments(value, limit)
    assert ''.join(text for _, text in rows) == value
    assert all(text and (not text.strip() if literal else len(text) <= limit)
               for literal, text in rows)
    if len(value) > limit:
        assert all(text == text.strip() for literal, text in rows if not literal)


@pytest.mark.parametrize('limit', [0, -1, True, 4501, 3.2, None])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        segments('x', limit)
    with pytest.raises(ValueError):
        refine({'documents': []}, limit)


def test_sentence_preference():
    assert segments('First sentence. More words follow.', 22)[0] == (False, 'First sentence.')


def test_unbroken_token():
    with pytest.raises(ValueError, match='unbroken'):
        segments('abcdefghijk', 5)


def test_exact_offsets_and_immutable_input():
    value = 'First sentence.  Друге речення. Third sentence. '
    origin = {'start': 42, 'end': 42 + len(value), 'location': {'id': 'p'}, 'ordinal': 2}
    original = {'schema': 'carr-translation-structure/1', 'documents': [{'title': 'x', 'kind': 'document',
        'context': {'source': 'immutable'}, 'sections': [
        {'kind': 'heading', 'level': 1, 'text': 'Heading', 'origin': None},
        {'kind': 'paragraph', 'level': 0, 'text': value, 'origin': origin},
        {'kind': 'literal', 'level': 0, 'text': 'X'*50, 'origin': None}]}]}
    before = deepcopy(original)
    result = refine(original, 18)
    assert original == before
    sections = result['documents'][0]['sections']
    assert sections[0] == before['documents'][0]['sections'][0]
    assert sections[-1] == before['documents'][0]['sections'][-1]
    assert result['documents'][0]['context'] == before['documents'][0]['context']
    offset = 42
    for row in sections[1:-1]:
        assert row['origin']['start'] == offset
        offset += len(row['text'])
        assert row['origin']['end'] == offset
        assert row['origin']['location'] == origin['location']
        assert row['origin']['ordinal'] == 2
    assert offset == origin['end']
    assert ''.join(row['text'] for row in sections[1:-1]) == value
    assert refine(result, 18) == result


def test_long_heading_rejected():
    with pytest.raises(ValueError, match='heading'):
        refine({'documents': [{'sections': [{'kind': 'heading', 'text': 'long heading'}]}]}, 5)


def test_section_budget(monkeypatch):
    monkeypatch.setattr('res09_madlad_segments.MAX_SECTIONS', 2)
    with pytest.raises(ValueError, match='budget'):
        refine({'documents': [{'sections': [{'kind': 'paragraph', 'text': 'abc def ghi', 'origin': None}]}]}, 3)
