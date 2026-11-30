"""Synthetic component controls; natural-language quality is measured separately."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import pytest

from carr_library.search.thematic import Passage, search


GOLD = json.loads((Path(__file__).parent / 'fixtures' / 'res11_retrieval_gold_v1.json').read_text(encoding='utf-8'))


def passage(key, text, *, physical=1, start=0, end=None):
    return Passage('selected', key[0], key, 'revision-1', 'passage-' + key,
                   physical, start, len(text) if end is None else end, text,
                   sha256(text.encode()).hexdigest(), 1 if physical is None else None)


PASSAGES = tuple(passage(row['id'], row['text'], physical=None if i % 2 else 1)
                 for i, row in enumerate(GOLD['documents']))
BY_ID = {p.edition_id: p for p in PASSAGES}


@pytest.mark.parametrize('p', PASSAGES, ids=lambda p: p.edition_id)
def test_gold_exact_phrase_controls_preserve_source_slices(p):
    query = '"' + ' '.join(p.raw_page.split()[:4]) + '"'
    hits = search('selected', PASSAGES, query, limit=24)
    assert p.edition_id in {h['edition_id'] for h in hits}
    for hit in hits:
        original = BY_ID[hit['edition_id']]
        assert hit['raw_quote'] == original.raw_page[hit['start']:hit['end']]
        assert hit['page_sha256'] == sha256(original.raw_page.encode()).hexdigest()
        assert hit['revision_id'] == original.revision_id
        assert hit['physical_index'] == original.physical_index
        if original.physical_index is None:
            assert hit['locator_kind'] == 'logical_segment'
            assert hit['segment_index'] == 1


@pytest.mark.parametrize('kind', ['foreign', 'digest', 'offset', 'duplicate'])
def test_scope_and_integrity_fail_closed(kind):
    p = PASSAGES[0]
    bad = {'foreign': [replace(p, workspace='foreign')],
           'digest': [replace(p, page_sha256='0' * 64)],
           'offset': [replace(p, end=len(p.raw_page) + 1)],
           'duplicate': [p, p]}[kind]
    with pytest.raises(ValueError):
        search('selected', bad, 'water')


def test_cancellation_prevents_result_publication():
    with pytest.raises(TimeoutError):
        search('selected', PASSAGES, 'water', cancelled=lambda: True)


def test_normalized_query_does_not_normalize_the_returned_original():
    raw = '😀\r\nCafe\u0301 — Київ.\r\n'
    source = passage('unicode', raw, physical=None, start=3, end=len(raw)-2)
    hit, = search('selected', [source], '"Café"')
    assert hit['raw_quote'] == 'Cafe\u0301 — Київ.'
    assert hit['start'] == 3 and hit['end'] == len(raw)-2
    assert hit['page_sha256'] == sha256(raw.encode()).hexdigest()
    assert hit['locator_kind'] == 'logical_segment'


def test_all_terms_cannot_create_a_cross_page_quotation():
    first = passage('book', 'alpha occurs here')
    second = replace(passage('book', 'beta occurs there', physical=2), passage_id='page-2')
    assert search('selected', [first, second], 'alpha beta') == []
