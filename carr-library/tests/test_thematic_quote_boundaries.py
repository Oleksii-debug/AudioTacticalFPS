"""Thematic query boundaries must not manufacture a concatenated concept."""
from hashlib import sha256

import pytest

from carr_library.search.thematic import Passage, _groups, search


CASES = (
    ('railway"industrial history"archive', 'railway industrial history archive',
     'railwayarchive industrial history'),
    ('залізниця"історична пам’ять"архів', 'залізниця історична пам’ять архів',
     'залізницяархів історична пам’ять'),
    ('železnica"priemyselné dejiny"archív', 'železnica priemyselné dejiny archív',
     'železnicaarchív priemyselné dejiny'),
    ('Herzen"political exile"archive', 'Gertsen political exile archive',
     'Herzenarchive political exile'),
    ('ratio:"historical data"archive', 'ratio historical data archive',
     'ratioarchive historical data'),
    ('railway"history""archive"catalog', 'railway history archive catalog',
     'railwaycatalog history archive'),
    ('content:railway"industrial history"archive', 'railway industrial history archive',
     'railwayarchive industrial history'),
    ('ratio:1:2"historical data"archive', 'ratio 1:2 historical data archive',
     'ratio 1:2archive historical data'),
)


def passage(identity, text, *, workspace='library'):
    raw = '« ' + text + ' »'
    return Passage(workspace, 'work-' + identity, 'edition-' + identity,
                   'revision-' + identity, identity, None, 2, 2 + len(text),
                   raw, sha256(raw.encode('utf-8')).hexdigest(), 1)


@pytest.mark.parametrize('query,relevant,irrelevant', CASES)
def test_adjacent_quotes_keep_concepts_and_exact_source(query, relevant, irrelevant):
    good = passage('correct', relevant)
    bad = passage('distractor', irrelevant)
    hits = search('library', [bad, good], query)
    # Relevance and source integrity are independent assertions.
    assert [hit['passage_id'] for hit in hits] == ['correct']
    hit = hits[0]
    assert (hit['edition_id'], hit['revision_id']) == (good.edition_id, good.revision_id)
    assert (hit['start'], hit['end']) == (good.start, good.end)
    assert hit['raw_quote'] == good.raw_page[good.start:good.end] == relevant
    assert hit['page_sha256'] == good.page_sha256
    assert hit['locator_kind'] == 'logical_segment'
    assert hit['segment_index'] == 1
    assert hit['physical_index'] is None


@pytest.mark.parametrize('query,expected', (
    ('railway "industrial history" archive',
     [('industrial history',), ('railway',), ('archive',)]),
    ('Herzen "political exile" archive',
     [('political exile',), ('Herzen', 'Gertsen'), ('archive',)]),
    ('ratio:1:2 "historical data" archive',
     [('historical data',), ('archive',), ('ratio:1:2',)]),
    ('"content: railway" archive', [('content: railway',), ('archive',)]),
    ('"AND" archive', [('AND',), ('archive',)]),
    ('content:railway archive', [('railway',), ('archive',)]),
    ('"історична пам’ять" архів', [('історична пам’ять',), ('архів',)]),
    ('"" railway', [('railway',)]),
))
def test_spaced_phrases_and_legacy_query_concepts_unchanged(query, expected):
    assert _groups(query) == expected


EMPTY_QUOTE_CASES = (
    ('railway""archive', 'railway old archive', 'railway only'),
    ('залізниця""архів', 'залізниця старий архів', 'залізниця лише'),
    ('železnica""archív', 'železnica starý archív', 'železnica iba'),
    ('railway"""industrial history"archive', 'railway old industrial history archive',
     'railway industrial archive history'),
    ('"""industrial history"railway', 'industrial history old railway',
     'industrial old history railway'),
    ('railway"industrial history"""archive', 'railway industrial history old archive',
     'railway industrial archive history'),
    ('railway" "archive', 'railway old archive', 'railway only'),
    ('railway"\t"archive', 'railway old archive', 'railway only'),
    ('railway""""archive', 'railway old archive', 'railway only'),
    ('Herzen""archive', 'Gertsen old archive', 'Gertsen only'),
    ('ratio:1:2""archive', 'ratio 1:2 old archive', 'ratio 1:3 archive'),
    ('content:""railway archive', 'railway old archive', 'railway only'),
)


@pytest.mark.parametrize('query,relevant,irrelevant', EMPTY_QUOTE_CASES)
def test_empty_quotes_do_not_change_concepts(query, relevant, irrelevant):
    good = passage('correct', relevant)
    bad = passage('distractor', irrelevant)
    hit, = search('library', [bad, good], query)
    assert hit['passage_id'] == good.passage_id
    assert (hit['edition_id'], hit['revision_id']) == (good.edition_id, good.revision_id)
    assert (hit['start'], hit['end']) == (good.start, good.end)
    assert hit['raw_quote'] == good.raw_page[good.start:good.end] == relevant
    assert hit['page_sha256'] == good.page_sha256
    assert hit['locator_kind'] == 'logical_segment'
    assert hit['segment_index'] == 1
    assert hit['physical_index'] is None


@pytest.mark.parametrize('query,expected', (
    ('""', []),
    ('" "', []),
    ('"" railway', [('railway',)]),
    ('railway "industrial history" archive', [('industrial history',), ('railway',), ('archive',)]),
    ('railway"history""archive"catalog', [('history',), ('archive',), ('railway',), ('catalog',)]),
    ('"AND" archive', [('AND',), ('archive',)]),
))
def test_empty_and_legacy_query_groups(query, expected):
    assert _groups(query) == expected
