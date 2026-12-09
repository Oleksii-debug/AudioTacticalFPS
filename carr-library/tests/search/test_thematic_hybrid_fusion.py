"""Synthetic rank lists; no model inference or production authorization claim."""
import sqlite3

import pytest

from carr_library.search.thematic import fuse_scoped_rankings
from carr_library.search._vendor.rifflux.rrf import rrf_fuse

A = ('w', 'ed', 'r1', 'a')
B = ('w', 'ed', 'r1', 'b')
C = ('w', 'other', 'r1', 'c')


def test_upstream_formula_and_overlap():
    assert rrf_fuse({'a': ['1', '2'], 'b': ['2']}) == {
        '2': 1 / 62 + 1 / 61, '1': 1 / 61}
    ranked = fuse_scoped_rankings('w', [A, B, C], [A, B], [C, B])
    assert ranked[0] == (B, 2 / 62)
    assert [key for key, _ in ranked] == [B, A, C]


def test_fallback_and_empty():
    assert [k for k, _ in fuse_scoped_rankings('w', [A, B], [B, A], [])] == [B, A]
    assert fuse_scoped_rankings('w', [A], [], []) == []
    assert fuse_scoped_rankings('w', [], [], []) == []


def test_ties_and_limit():
    first = fuse_scoped_rankings('w', [A, B], [A], [B])
    assert first == fuse_scoped_rankings('w', [B, A], [B], [A])
    assert first[0][0] == A
    assert fuse_scoped_rankings('w', [A, B], [A], [B], limit=1) == first[:1]


@pytest.mark.parametrize('bad', [('other', 'ed', 'r1', 'a'),
    ('w', 'ed', 'old', 'a'), ('w', 'foreign-ed', 'r1', 'a'),
    ('w', 'ed', 'r1', 'unknown'), ('w', 'ed', 'r1', ''), 'a'])
def test_reject_unapproved_semantic_keys(bad):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', [A], [A], [bad])


@pytest.mark.parametrize('allowed,lexical,semantic', [([A, A], [], []),
    ([A], [A, A], []), ([A], [], [A, A]), ([A], [B], []),
    ([('other', 'ed', 'r1', 'a')], [], [])])
def test_reject_duplicate_and_foreign_inputs(allowed, lexical, semantic):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', allowed, lexical, semantic)


@pytest.mark.parametrize('limit', [0, 101, True, 1.5])
def test_limit(limit):
    with pytest.raises(ValueError):
        fuse_scoped_rankings('w', [A], [A], [], limit=limit)


def test_native_fts_rank_handoff():
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE VIRTUAL TABLE hits USING fts5(raw)')
        raw = ['railway railway transport', 'railway transport', 'залізничний транспорт']
        db.executemany('INSERT INTO hits(raw) VALUES(?)', [(v,) for v in raw])
        keys = [A, B, C]
        lexical = [keys[rowid-1] for rowid, in db.execute(
            'SELECT rowid FROM hits WHERE hits MATCH ? ORDER BY bm25(hits),rowid', ('railway',))]
        # A synthetic semantic ranking, NOT actual embeddings.
        ranked = fuse_scoped_rankings('w', keys, lexical, [B, C])
        assert ranked[0][0] == B
        assert {key for key, _ in ranked} == set(keys)
        assert db.execute('SELECT raw FROM hits ORDER BY rowid').fetchall() == [(v,) for v in raw]


@pytest.mark.parametrize('word', ['railway', 'залізниця', 'železnica'])
@pytest.mark.parametrize('other_work', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('mode', ['thematic', 'empty-semantic'])
def test_lexical_edition_diversity_before_cap(word, other_work, reverse, mode):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search, search_hybrid

    # Identical matches deliberately leave the stable edition tie-break in charge.
    # A second page of the first edition must not displace another edition.
    rows = [('A', 'a', 1), ('A', 'a', 2), ('A', 'b', 1)]
    if other_work:
        rows.append(('B', 'c', 1))
    if reverse:
        rows.reverse()
    raw = '«' + word + '»'
    passages = [Passage('w', work, ed, 'r-' + ed, str(page), page, 1, len(raw)-1,
                        raw, sha256(raw.encode()).hexdigest())
                for work, ed, page in rows]
    def run(limit):
        if mode == 'thematic':
            return search('w', passages, word, limit=limit)
        return search_hybrid('w', passages, word, limit=limit,
                             semantic_ranker=lambda *_: [])

    expected = ['a', 'c', 'b', 'a'] if other_work else ['a', 'b', 'a']
    full = run(len(rows))
    assert [h['edition_id'] for h in full] == expected
    for limit in range(1, len(rows) + 1):
        assert run(limit) == full[:limit]
    for hit in full:
        source = next(p for p in passages if (p.edition_id, p.passage_id) ==
                      (hit['edition_id'], hit['passage_id']))
        assert hit['raw_quote'] == source.raw_page[hit['start']:hit['end']] == word
        assert hit['revision_id'] == source.revision_id
        assert hit['page_sha256'] == source.page_sha256
        assert hit['physical_index'] == source.physical_index
        assert hit['matched_terms'] == (word,)


def test_fusion_retains_scores_and_work_then_edition_priority():
    keys = [A, B, C]
    raw = fuse_scoped_rankings('w', keys, keys, [])
    diverse = fuse_scoped_rankings('w', keys, keys, [],
                                   work_ids={key: 'same' for key in keys})
    assert [key for key, _ in diverse] == [A, C, B]
    assert dict(diverse) == dict(raw)


@pytest.mark.parametrize('query,positive,decoy', [
    ('Where is the railway bridge?', 'The railway bridge was repaired.', 'The railway opened.'),
    ('Де розташований залізничний міст?', 'Залізничний міст відкрито.', 'Залізничний транспорт.'),
    ('Kde bol železničný most?', 'Železničný most otvorili.', 'Železničný vlak.'),
    ('What happened in 1907 at Lumen Harbor?', 'Lumen 1907.', 'Lumen 1911.'),
    ('Коли працював маяк Лумен у 1907 році?', 'Lumen маяк 1907.', 'Лумен маяк 1911.'),
    ('Aký bol maják Lumen v roku 1907?', 'Lumen 1907.', 'Lumen 19070.'),
])
def test_question_fallback_requires_two_evidence_concepts(query, positive, decoy):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search
    docs = [positive, decoy, '1907', 'unrelated']
    passages = [Passage('w', str(i), str(i), 'r', str(i), 1, 0, len(raw),
                        raw, sha256(raw.encode()).hexdigest()) for i, raw in enumerate(docs)]
    assert search('w', passages, query) == []
    hit, = search('w', passages, query, question_fallback=True)
    assert hit['raw_quote'] == positive and hit['page_sha256'] == passages[0].page_sha256
    assert 'partial terms' in hit['reason']


@pytest.mark.parametrize('query', [
    'railway bridge', 'railway bridge?', 'Where is "railway bridge"?',
    'What is content:railway?', 'What is railway OR bridge?',
    'What is railway not bridge?', 'Де міст без річки?', 'Kde most bez rieky?',
    'What is railway?', 'What is railway R?', 'What is 1907 1922 railway?',
    'What is 1907?', 'What is 1907-1922 railway bridge?', 'What is railway railway?',
    'What is Herzen Gertsen?', 'What is railway? bridge?', 'What is a?',
    'What is 1907 1907?',
    'Where is the railway bridge or station?',
    'Where is the railway bridge NOR station?',
    'Where is the railway bridge except station?',
    'Where is the railway bridge excluding station?',
    'Де міст або вокзал?', 'Де міст АБО вокзал?', 'Де міст чи вокзал?',
    'Де міст ані вокзал?', 'Де міст крім вокзалу?', 'Де міст окрім вокзалу?',
    'Kde je most alebo stanica?', 'Kde je most či stanica?', 'Kde je most okrem stanice?',
])
def test_question_relaxation_declines_ambiguous_or_structured_input(query):
    from carr_library.search.question_terms import question_match
    from carr_library.search.thematic import _groups, _quote
    assert question_match(query, _groups, _quote) is None


def test_question_fallback_keeps_strict_results_and_hybrid_default():
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search, search_hybrid
    query = 'Where is the railway bridge?'
    docs = ['The railway bridge was repaired.', query]
    passages = [Passage('w', str(i), str(i), 'r', str(i), 1, 0, len(raw),
                        raw, sha256(raw.encode()).hexdigest()) for i, raw in enumerate(docs)]
    assert search('w', passages, query, question_fallback=True) == search('w', passages, query)
    assert search_hybrid('w', passages[:1], query, semantic_ranker=lambda *_: []) == []


def test_question_fallback_numbers_diacritics_and_aliases():
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search
    docs = ['1907', 'bridge', 'bridge 1907', 'bridge 11907',
            'most Žilina', 'most Zilina', 'Gertsen letters', 'Herzen']
    passages = [Passage('w', str(i), str(i), 'r', str(i), 1, 0, len(raw),
                        raw, sha256(raw.encode()).hexdigest()) for i, raw in enumerate(docs)]
    for query, source in [('What is the bridge in 1907?', 'bridge 1907'),
                          ('Kde bol most Žilina?', 'most Žilina'),
                          ('Where did Herzen publish letters?', 'Gertsen letters')]:
        hit, = search('w', passages, query, question_fallback=True)
        assert hit['raw_quote'] == source


def test_question_fallback_expression_bound():
    from carr_library.search.question_terms import question_match
    from carr_library.search.thematic import _groups, _quote
    assert question_match('What ' + ' '.join('word'+str(i) for i in range(13)) + '?', _groups, _quote) is None


@pytest.mark.parametrize('query,affirmative', [
    ('Where is no railway bridge?', 'railway bridge'),
    ('Which railway bridge never reopened?', 'railway bridge reopened'),
    ('Which railway bridge has no station?', 'railway bridge has station'),
    ('Which railway bridge has neither station nor platform?', 'railway bridge has station platform'),
    ('Where is nobody using the railway bridge?', 'using railway bridge'),
    ('Where is nothing recorded about the railway bridge?', 'recorded railway bridge'),
    ('Де немає залізничного мосту?', 'залізничного мосту'),
    ('Де нема залізничного мосту?', 'залізничного мосту'),
    ('Де ніколи працював залізничний міст?', 'працював залізничний міст'),
    ('Де жодного залізничного мосту?', 'залізничного мосту'),
    ('Де нічого про залізничний міст?', 'залізничний міст'),
    ('Kde je žiadny železničný most?', 'železničný most'),
    ('Kde je žiadne železničné spojenie?', 'železničné spojenie'),
    ('Kde nikdy otvorili železničný most?', 'otvorili železničný most'),
    ('Kde nikto nepoužíva železničný most?', 'železničný most'),
])
def test_question_relaxation_never_ignores_negative_markers(query, affirmative):
    from hashlib import sha256
    from carr_library.search.question_terms import question_match
    from carr_library.search.thematic import Passage, search, _groups, _quote
    assert question_match(query, _groups, _quote) is None
    passage = Passage('w', 'work', 'edition', 'r', 'p', 1, 0, len(affirmative),
                      affirmative, sha256(affirmative.encode()).hexdigest())
    assert search('w', [passage], query, question_fallback=True) == search('w', [passage], query) == []


@pytest.mark.parametrize('word', ["didn't", "doesn't", "don't", "isn't", "aren't", "wasn't", "weren't", "won't", "wouldn't", "couldn't", "shouldn't", "mustn't", "hasn't", "haven't", "hadn't", "needn't", "ain't", "shan't"])
@pytest.mark.parametrize('style', ['straight', 'curly', 'uppercase'])
def test_negative_contraction_cannot_relax_to_affirmative(word, style):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search, _groups, _quote
    from carr_library.search.question_terms import question_match
    if style == 'curly':
        word = word.replace("'", '’')
    if style == 'uppercase':
        word = word.upper()
    query = f'Why {word} the railway bridge reopen?'
    raw = 'railway bridge reopen'
    p = Passage('w', 'work', 'edition', 'r', 'p', 1, 0, len(raw), raw, sha256(raw.encode()).hexdigest())
    assert search('w', [p], query) == []
    assert search('w', [p], query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query,raw', [
    ("Where is O'Connor railway archive?", "O'Connor railway archive"),
    ('Where is O’Connor railway archive?', 'O’Connor railway archive'),
    ('Where is north-west railway archive?', 'north-west railway archive'),
    ("Where's the railway bridge?", 'railway bridge'),
])
def test_non_negative_apostrophes_and_hyphens_unchanged(query, raw):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search
    p = Passage('w', 'work', 'edition', 'r', 'p', 1, 0, len(raw), raw, sha256(raw.encode()).hexdigest())
    strict = search('w', [p], query)
    relaxed = search('w', [p], query, question_fallback=True)
    if query.startswith("Where's"):
        assert relaxed == strict == []
    else:
        assert not strict and len(relaxed) == 1 and relaxed[0]['raw_quote'] == raw


@pytest.mark.parametrize('query,decoy', [
    ("What O’Neill O'Neill?", "O'Neill"),
    ("What d'Artagnan d-Artagnan?", "d'Artagnan"),
    ("Who Jean-Luc Jean'Luc?", "Jean-Luc"),
    ("Де п’ять п'ять?", "п’ять"),
    ("Який об’єкт об'єкт?", "об’єкт"),
    ("Kde O’Neill O-Neill?", "O-Neill"),
    ("Kto Anna-Mária Anna’Mária?", "Anna-Mária"),
    ("What O’NEILL o'neill?", "O'Neill"),
])
def test_fts_equivalent_spellings_are_not_two_concepts(query, decoy):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search, _groups, _quote
    from carr_library.search.question_terms import question_match
    p = Passage('w', 'work', 'edition', 'r', 'p', 1, 0, len(decoy),
                decoy, sha256(decoy.encode()).hexdigest())
    assert search('w', [p], query) == []
    assert question_match(query, _groups, _quote) is None
    assert search('w', [p], query, question_fallback=True) == []


@pytest.mark.parametrize('query,positive,decoy', [
    ("What O’Neill O'Neill letters?", "O'Neill letters", "O’Neill"),
    ("Де об’єкт об'єкт архіву?", "об’єкт архіву", "об'єкт"),
    ("Kde Anna-Mária Anna’Mária most?", "Anna-Mária most", "Anna’Mária"),
    ("What Jean-Luc letters?", "Jean-Luc letters", "Jean-Luc"),
    ("What rail-road railway?", "rail-road railway", "rail-road"),
    ("What O’Neill 1907?", "O'Neill 1907", "O'Neill"),
])
def test_real_distinct_question_concept_survives(query, positive, decoy):
    from hashlib import sha256
    from carr_library.search.thematic import Passage, search
    docs = [Passage('w', str(i), str(i), 'r', str(i), 1, 0, len(raw),
                    raw, sha256(raw.encode()).hexdigest())
            for i, raw in enumerate([positive, decoy])]
    hits = search('w', docs, query, question_fallback=True)
    assert [h['raw_quote'] for h in hits] == [positive]
    assert hits[0]['question_fallback'] is True
    assert hits[0]['page_sha256'] == docs[0].page_sha256


# Direct native FTS5 regressions for compound logical and numeric concepts.
def _compound_passage(raw, i=0):
    from hashlib import sha256
    from carr_library.search.thematic import Passage
    return Passage('w', f'w{i}', f'e{i}', f'r{i}', f'p{i}', 1, 0, len(raw),
                   raw, sha256(raw.encode()).hexdigest())


@pytest.mark.parametrize('query, decoy', [
    ('Which no-longer operating railway bridge?', 'operating railway bridge'),
    ('What non-smoking railway station?', 'smoking railway station'),
    ('What railway bridge with no-access?', 'railway bridge'),
    ('What railway bridge with no-entry?', 'railway bridge'),
    ('What railway bridge without-access?', 'railway bridge'),
    ('What railway bridge isn’t-open?', 'railway bridge open'),
    ("What railway bridge isn't-open?", 'railway bridge open'),
    ('What railway bridge and-or station?', 'railway bridge'),
    ('What railway bridge NOT-open?', 'railway bridge open'),
    ('Де не-діючий залізничний міст?', 'діючий залізничний міст'),
    ('Де міст без-доступу до залізниці?', 'міст до залізниці'),
    ('Де міст або-вокзал біля річки?', 'міст біля річки'),
    ('Kde je nie-prístupný železničný most?', 'prístupný železničný most'),
    ('Kde je most bez-prístupu k železnici?', 'most k železnici'),
    ('Kde je most alebo-stanica pri rieke?', 'most pri rieke'),
])
def test_compound_logical_marker_keeps_strict(query, decoy):
    from carr_library.search.thematic import search, _groups, _quote
    from carr_library.search.question_terms import question_match
    docs = [_compound_passage(decoy)]
    assert search('w', docs, query) == []
    assert search('w', docs, query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query, positive, decoy', [
    ('What happened at bridge A1907 archive?', 'bridge A1907', 'bridge A1908 archive'),
    ('What railway bridge 1907-a opened?', 'bridge 1907-a', 'railway bridge 1907-b opened'),
    ('What railway bridge ISO-9001 archive?', 'bridge ISO-9001', 'railway bridge ISO-9002 archive'),
    ('Де міст A1907 біля архіву?', 'міст A1907', 'міст A1908 біля архіву'),
    ('Kde je most A1907 pri archíve?', 'most A1907', 'most A1908 pri archíve'),
    ('What railway bridge B52 archive?', 'B52 bridge', 'B53 railway bridge archive'),
])
def test_numeric_identifier_is_required(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(positive), _compound_passage(decoy, 1)]
    assert search('w', docs, query) == []
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['page_sha256'] == docs[0].page_sha256
    assert hit['edition_id'] == docs[0].edition_id
    assert hit['question_fallback'] is True


@pytest.mark.parametrize('query,decoy', [
    ('What railway bridge A1907 B1908 archive?', 'railway bridge A1907 archive'),
    ('What railway bridge 1907 A1908 archive?', 'railway bridge 1907 archive'),
    ('What railway bridge ISO-9001 ISO-9002 archive?', 'railway bridge ISO-9001 archive'),
])
def test_multiple_numeric_identifiers_keep_strict(query, decoy):
    from carr_library.search.thematic import search, _groups, _quote
    from carr_library.search.question_terms import question_match
    assert search('w', [_compound_passage(decoy)], query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query,positive,decoy', [
    ('Where is north-west railway archive?', 'north-west railway', 'unrelated'),
    ("What O'Neill railway archive?", "O'Neill railway", 'unrelated'),
    ('Kde je Anna-Mária most?', 'Anna-Mária most', 'Anna-Mária'),
    ('What railway bridge 1907 archive?', 'bridge 1907', 'bridge 1908 archive'),
])
def test_positive_controls_keep_partial_discovery(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(positive), _compound_passage(decoy, 1)]
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['page_sha256'] == docs[0].page_sha256


# Direct native FTS5 tests for short scientific identifiers.
@pytest.mark.parametrize('query, decoy', [
    ('What vitamin C deficiency symptoms?', 'vitamin D deficiency symptoms'),
    ('What vitamin A deficiency symptoms?', 'vitamin B deficiency symptoms'),
    ('What vitamin B deficiency symptoms?', 'vitamin C deficiency symptoms'),
    ('What chromosome X disorder symptoms?', 'chromosome Y disorder symptoms'),
    ('What chromosome Y disorder symptoms?', 'chromosome X disorder symptoms'),
    ('What blood group O transfusion?', 'blood group B transfusion'),
    ('What protein p activation mechanism?', 'protein q activation mechanism'),
    ('Які симптоми дефіциту вітаміну А?', 'симптоми дефіциту вітаміну Б'),
    ('Які симптоми дефіциту вітаміну C?', 'симптоми дефіциту вітаміну D'),
    ('Aké príznaky nedostatku vitamínu A?', 'príznaky nedostatku vitamínu B'),
    ('Aké príznaky nedostatku vitamínu D?', 'príznaky nedostatku vitamínu C'),
    ('What isotope ² hydrogen spectrum?', 'isotope ³ hydrogen spectrum'),
    ('What phase Ⅲ clinical trial?', 'phase Ⅱ clinical trial'),
    ('What fraction ½ solution concentration?', 'fraction ¼ solution concentration'),
    ('What H₂O molecular structure?', 'CO₂ molecular structure'),
])
def test_short_or_unsupported_numeric_concept_never_discarded(query, decoy):
    from carr_library.search.thematic import search, _groups, _quote
    from carr_library.search.question_terms import question_match
    docs = [_compound_passage(decoy)]
    assert search('w', docs, query) == []
    assert search('w', docs, query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query, positive', [
    ('Where is a railway bridge?', 'railway bridge'),
    ('Де міст у долині?', 'міст долині'),
    ('Kde je most v doline?', 'most doline'),
    ('What railway bridge 1907 archive?', 'bridge 1907'),
])
def test_short_function_words_and_decimal_control(query, positive):
    from carr_library.search.thematic import search
    doc = _compound_passage(positive)
    hit, = search('w', [doc], query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['page_sha256'] == doc.page_sha256
    assert hit['question_fallback'] is True



# Explicit scientific identifiers must remain required during partial discovery.
@pytest.mark.parametrize('query,positive,decoy', [
    ('What NASA mission launch?', 'NASA launch', 'ESA mission launch'),
    ('What DNA sequencing method?', 'DNA method', 'RNA sequencing method'),
    ('What HIV infection treatment?', 'HIV treatment', 'HPV infection treatment'),
    ('What RNA vaccine 2021 trial?', 'RNA 2021', 'DNA vaccine 2021 trial'),
    ('What DNA RNA sequencing method?', 'DNA RNA method', 'DNA sequencing method'),
    ('What DNA RNA sequencing method?', 'DNA RNA method', 'RNA sequencing method'),
    ('What AS deficiency symptoms?', 'AS symptoms', 'other deficiency symptoms'),
    ('What nasa NASA launch mission?', 'NASA launch', 'ESA launch mission'),
    ('Який метод секвенування ДНК?', 'метод ДНК', 'метод секвенування РНК'),
    ('Які симптоми дефіциту АТФ?', 'дефіциту АТФ', 'симптоми дефіциту ГТФ'),
    ('Aký spôsob analýzy DNA?', 'analýzy DNA', 'spôsob analýzy RNA'),
    ('WHAT RAILWAY BRIDGE?', 'railway bridge', 'railway station'),
    ('What ISO-9001 certification requirements?', 'ISO-9001 requirements', 'ISO-9002 certification requirements'),
])
def test_scientific_anchor_required(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(decoy, 0), _compound_passage(positive, 1)]
    assert search('w', docs, query) == []
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['edition_id'] == docs[1].edition_id and hit['page_sha256'] == docs[1].page_sha256
    assert hit['question_fallback'] is True


@pytest.mark.parametrize('query,positive', [
    ('Where is the railway bridge?', 'railway bridge'),
    ('WHAT railway bridge?', 'railway bridge'),
    ('What NASA mission?', 'NASA mission'),
])
def test_acronym_discovery_controls(query, positive):
    from carr_library.search.thematic import search
    hit, = search('w', [_compound_passage(positive)], query, question_fallback=True)
    assert hit['raw_quote'] == positive


# Coverage ranks partial discovery, without claiming verified factual answers.
@pytest.mark.parametrize('query,decoy,partial,complete', [
    ('What DNA RNA sequencing method?', 'DNA RNA', 'DNA RNA method', 'DNA RNA sequencing method and supporting details.'),
    ('Який метод аналізу ДНК РНК?', 'ДНК РНК', 'ДНК РНК метод', 'ДНК РНК метод аналізу та додаткові матеріали.'),
    ('Aký spôsob analýzy DNA RNA?', 'DNA RNA', 'DNA RNA spôsob', 'DNA RNA spôsob analýzy a ďalšie materiály.'),
    ('What NASA launch 2021 mission?', 'NASA 2021', 'NASA 2021 launch', 'NASA 2021 launch mission and additional details.'),
])
def test_coverage_before_bm25_for_multiple_anchors(query, decoy, partial, complete):
    from carr_library.search.thematic import search
    docs = [_compound_passage(raw, i) for i, raw in enumerate((decoy, partial, complete))]
    assert search('w', docs, query) == []
    hits = search('w', docs, query, question_fallback=True)
    assert [h['passage_id'] for h in hits] == ['p2', 'p1', 'p0']
    assert search('w', docs, query, limit=1, question_fallback=True) == hits[:1]
    assert search('w', list(reversed(docs)), query, question_fallback=True) == hits
    for hit, doc in zip(hits, reversed(docs)):
        assert hit['raw_quote'] == doc.raw_page
        assert hit['page_sha256'] == doc.page_sha256
        assert hit['edition_id'] == doc.edition_id and hit['revision_id'] == doc.revision_id
        assert hit['question_fallback'] is True


def test_partial_coverage_aliases_count_as_one_concept():
    from carr_library.search.thematic import search
    query = 'What DNA RNA Herzen correspondence?'
    docs = [_compound_passage('DNA RNA Herzen Gertsen', 0),
            _compound_passage('DNA RNA Gertsen correspondence with additional notes', 1)]
    assert search('w', docs, query, question_fallback=True)[0]['passage_id'] == 'p1'


def test_partial_coverage_diversity_preserved():
    from dataclasses import replace
    from carr_library.search.thematic import search
    query = 'What DNA RNA sequencing method?'
    docs = [_compound_passage('DNA RNA sequencing method', 0),
            replace(_compound_passage('DNA RNA sequencing method with notes', 1), work_id='w0'),
            _compound_passage('DNA RNA', 2)]
    hits = search('w', docs, query, question_fallback=True)
    assert [h['work_id'] for h in hits] == ['w0', 'w2', 'w0']


def test_partial_coverage_strict_path_unchanged():
    from carr_library.search.thematic import search
    docs = [_compound_passage('What DNA RNA sequencing method?', 0),
            _compound_passage('DNA RNA sequencing method', 1)]
    query = 'What DNA RNA sequencing method?'
    assert search('w', docs, query, question_fallback=True) == search('w', docs, query)


# Lower-case scientific labels can coincide with multilingual stop words.
@pytest.mark.parametrize('query,decoy', [
    ('What vitamin a deficiency symptoms?', 'vitamin D deficiency symptoms'),
    ('What blood group o transfusion compatibility?', 'blood group B transfusion compatibility'),
    ('What protein a activation mechanism?', 'protein B activation mechanism'),
    ('What gene a expression regulation?', 'gene B expression regulation'),
    ('What chromosome i structural disorder?', 'chromosome II structural disorder'),
    ('What factor v coagulation activity?', 'factor VIII coagulation activity'),
    ('What subunit a receptor assembly?', 'subunit B receptor assembly'),
    ('Які симптоми дефіциту вітаміну a?', 'симптоми дефіциту вітаміну D'),
    ('Які ознаки групи o крові?', 'ознаки групи B крові'),
    ('Aké príznaky nedostatku vitamínu a?', 'príznaky nedostatku vitamínu D'),
    ('Aká je kompatibilita skupiny o krvi?', 'kompatibilita skupiny B krvi'),
    ('Aký spôsob aktivácie proteínu a?', 'spôsob aktivácie proteínu B'),
])
def test_ambiguous_scientific_stopword_not_dropped(query, decoy):
    from carr_library.search.thematic import search, _groups, _quote
    from carr_library.search.question_terms import question_match
    docs = [_compound_passage(decoy)]
    assert search('w', docs, query) == []
    assert search('w', docs, query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query,positive', [
    ('Where is a railway bridge?', 'railway bridge'),
    ('What is a vitamin deficiency?', 'vitamin deficiency'),
    ('What is the protein in milk?', 'protein milk'),
    ('Де міст у долині?', 'міст долині'),
    ('Kde je most v doline?', 'most doline'),
    ('Aký je nedostatok vitamínu D?', 'Aký je nedostatok vitamínu D?'),
])
def test_ordinary_function_word_or_strict_control(query, positive):
    from carr_library.search.thematic import search
    doc = _compound_passage(positive)
    hit, = search('w', [doc], query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['page_sha256'] == doc.page_sha256 and hit['edition_id'] == doc.edition_id


@pytest.mark.parametrize('query', [
    'What vitamin a deficiency symptoms?',
    'Aké príznaky nedostatku vitamínu a?',
])
def test_scientific_lowercase_strict_result_unchanged(query):
    from carr_library.search.thematic import search
    doc = _compound_passage(query)
    strict = search('w', [doc], query)
    assert strict and strict == search('w', [doc], query, question_fallback=True)

# Case-invariant, bounded biomedical identifiers: no factual support claim.
_CASEFOLD_SCIENTIFIC_CASES = [
    ("What dna sequencing method?", "DNA method", "RNA sequencing method"),
    ("What rna vaccine trial?", "RNA trial", "DNA vaccine trial"),
    ("What hiv infection treatment?", "HIV treatment", "HPV infection treatment"),
    ("What hpv vaccine study?", "HPV study", "HIV vaccine study"),
    ("What mRNA vaccine trial?", "mRNA trial", "DNA vaccine trial"),
    ("What tRNA transport mechanism?", "tRNA transport", "rRNA transport mechanism"),
    ("What rRNA structure analysis?", "rRNA analysis", "tRNA structure analysis"),
    ("What atp synthesis pathway?", "ATP pathway", "GTP synthesis pathway"),
    ("What gtp hydrolysis reaction?", "GTP reaction", "ATP hydrolysis reaction"),
    ("Який метод секвенування днк?", "метод ДНК", "метод секвенування РНК"),
    ("Який метод аналізу рнк?", "метод РНК", "метод аналізу ДНК"),
    ("Які симптоми дефіциту атф?", "дефіциту АТФ", "симптоми дефіциту ГТФ"),
    ("Який механізм гідролізу гтф?", "механізм ГТФ", "механізм гідролізу АТФ"),
    ("Aký spôsob analýzy dna?", "analýzy DNA", "spôsob analýzy RNA"),
    ("Aký spôsob analýzy rna?", "analýzy RNA", "spôsob analýzy DNA"),
    ("What dna rna sequencing method?", "DNA RNA method", "DNA sequencing method"),
    ("What dna rna sequencing method?", "DNA RNA method", "RNA sequencing method"),
]


@pytest.mark.parametrize('query,positive,decoy', _CASEFOLD_SCIENTIFIC_CASES)
def test_case_invariant_identifier_required(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(decoy, 0), _compound_passage(positive, 1)]
    assert search('w', docs, query) == []
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['edition_id'] == docs[1].edition_id and hit['revision_id'] == docs[1].revision_id
    assert hit['page_sha256'] == docs[1].page_sha256 and hit['question_fallback'] is True
    assert search('w', [docs[0]], query, question_fallback=True) == []


@pytest.mark.parametrize('query,positive', [
    ("Where is the railway bridge?", "railway bridge"),
    ("What is a vitamin deficiency?", "vitamin deficiency"),
    ("What dna DNA sequencing method?", "DNA method"),
    ("What dna sequencing 2021 trial?", "DNA 2021"),
    ("Де міст у долині?", "міст долині"),
    ("Kde je most v doline?", "most doline"),
])
def test_casefold_ordinary_or_numeric_controls(query, positive):
    from carr_library.search.thematic import search
    doc = _compound_passage(positive)
    hit, = search('w', [doc], query, question_fallback=True)
    assert hit['raw_quote'] == positive and hit['page_sha256'] == doc.page_sha256


@pytest.mark.parametrize('query,positive,decoy', _CASEFOLD_SCIENTIFIC_CASES[:3])
def test_casefold_strict_precedence(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(query, 0), _compound_passage(positive, 1), _compound_passage(decoy, 2)]
    strict = search('w', docs, query)
    assert strict and strict == search('w', docs, query, question_fallback=True)


# Bounded preposition-led natural questions; not morphology or answer verification.
_PREPOSITIONAL_QUESTION_CASES = [
    ('На скільки метрів знизився рівень озера 1931 року?', 'рівень озера 1931', 'рівень озера 1932'),
    ('На якій частоті резонувала мембрана 1956 року?', 'частоті мембрана 1956', 'частоті мембрана 1957'),
    ('У якому році відкрито обсерваторію Оріон?', 'відкрито обсерваторію Оріон', 'обсерваторію'),
    ('В якій бібліотеці зберігається рукопис Альфа?', 'бібліотеці рукопис Альфа', 'рукопис'),
    ('З якого матеріалу виготовлена мембрана?', 'матеріалу мембрана', 'мембрана'),
    ('За яким методом вимірювали напругу?', 'методом напругу', 'напругу'),
    ('At what frequency did the membrane resonate in 1956?', 'membrane frequency 1956', 'membrane frequency 1957'),
    ('In which archive was the manuscript preserved?', 'archive manuscript', 'manuscript'),
    ('For which material was the membrane designed?', 'material membrane', 'membrane'),
    ('V ktorom roku otvorili observatórium Orion?', 'otvorili observatórium Orion', 'observatórium'),
    ('Na akej frekvencii rezonovala membrána v roku 1956?', 'frekvencii membrána 1956', 'frekvencii membrána 1957'),
    ('O koľko metrov klesla hladina jazera v roku 1931?', 'hladina jazera 1931', 'hladina jazera 1932'),
    ('На якому рівні проводили вимірювання напруги?', 'рівні напруги', 'напруги'),
    ('На яку відстань перемістили датчик?', 'відстань датчик', 'датчик'),
    ('На який період встановили телескоп?', 'період телескоп', 'телескоп'),
    ('В якому архіві зберігається рукопис Альфа?', 'архіві рукопис Альфа', 'рукопис'),
    ('У якій лабораторії дослідили мембрану?', 'лабораторії мембрану', 'мембрану'),
    ('Із якого матеріалу виготовлена мембрана?', 'матеріалу мембрана', 'мембрана'),
    ('За якою методикою вимірювали напругу?', 'методикою напругу', 'напругу'),
    ('Від якого джерела живили датчик?', 'джерела датчик', 'датчик'),
    ('До якого архіву передали рукопис?', 'архіву рукопис', 'рукопис'),
    ('In what archive was the manuscript preserved?', 'archive manuscript', 'manuscript'),
    ('On what substrate was the membrane deposited?', 'substrate membrane', 'membrane'),
    ('On which substrate was the membrane deposited?', 'substrate membrane', 'membrane'),
    ('For what purpose was the membrane designed?', 'purpose membrane', 'membrane'),
    ('From what material was the membrane fabricated?', 'material membrane', 'membrane'),
    ('From which material was the membrane fabricated?', 'material membrane', 'membrane'),
    ('By what method was the membrane fabricated?', 'method membrane', 'membrane'),
    ('V ktorej knižnici uchovávali rukopis?', 'knižnici rukopis', 'rukopis'),
    ('V akom archíve uchovávali rukopis?', 'archíve rukopis', 'rukopis'),
    ('Na akom mieste uchovávali rukopis?', 'mieste rukopis', 'rukopis'),
    ('Z ktorého materiálu vyrobili membránu?', 'materiálu membránu', 'membránu'),
    ('Z akého materiálu vyrobili membránu?', 'materiálu membránu', 'membránu'),
    ('Do ktorého archívu odovzdali rukopis?', 'archívu rukopis', 'rukopis'),
    ('У якому досліді аналізували dna 1956 року?', 'DNA 1956', 'RNA 1956'),
    ('In which trial was mRNA analyzed in 1956?', 'mRNA 1956', 'DNA 1956'),
    ('V ktorom pokuse analyzovali dna v roku 1956?', 'DNA 1956', 'RNA 1956'),
]


@pytest.mark.parametrize('query,positive,decoy', _PREPOSITIONAL_QUESTION_CASES)
def test_prepositional_question_opener(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(decoy, 0), _compound_passage(positive, 1)]
    assert search('w', docs, query) == []
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive and hit['page_sha256'] == docs[1].page_sha256
    assert hit['edition_id'] == docs[1].edition_id and hit['revision_id'] == docs[1].revision_id
    assert hit['start'] == 0 and hit['end'] == len(positive)
    assert hit['question_fallback'] is True
    assert search('w', [docs[0]], query, question_fallback=True) == []


@pytest.mark.parametrize('query', [
    'На якій частоті не працювала мембрана?',
    'На якій частоті або напрузі працювала мембрана?',
    'На якій частоті працювала мембрана 1956 1957 року?',
    'На якій частоті працювала "мембрана"?',
    'На якій частоті працювала мембрана? Де?',
    'На мембрані працювала частота?',
    'At what frequency was no membrane used?',
    'V ktorom roku nikdy nepracovalo observatórium?',
    'У якому досліді вітамін a досліджували?',
    'In which study was vitamin A tested?',
    'На якій?',
    'На якій частоті?',
])
def test_prepositional_ambiguous_stays_strict(query):
    from carr_library.search.thematic import _groups, _quote
    from carr_library.search.question_terms import question_match
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query,positive,decoy', _PREPOSITIONAL_QUESTION_CASES[:3])
def test_prepositional_strict_precedence(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(query, 0), _compound_passage(positive, 1),
            _compound_passage(decoy, 2)]
    strict = search('w', docs, query)
    assert strict and strict == search('w', docs, query, question_fallback=True)


# Compound identifiers must remain mandatory in partial question discovery.
_SCIENTIFIC_COMPOUND_CASES = [
    ('What dna-based method detected membrane damage?', 'DNA-based method', 'RNA-based method detected membrane damage'),
    ('What DNA-dependent process repairs tissue?', 'DNA-dependent process', 'RNA-dependent process repairs tissue'),
    ('What mRNA-based vaccine trial measured immunity?', 'mRNA-based trial', 'DNA-based vaccine trial measured immunity'),
    ('What anti-hiv treatment reduced viral load?', 'anti-HIV treatment', 'anti-HPV treatment reduced viral load'),
    ('What atp-dependent pathway supports transport?', 'ATP-dependent pathway', 'GTP-dependent pathway supports transport'),
    ('What rna-binding protein regulates expression?', 'RNA-binding protein', 'DNA-binding protein regulates expression'),
    ('Який днк-залежний механізм відновлює тканини?', 'ДНК-залежний механізм', 'РНК-залежний механізм відновлює тканини'),
    ('Який рнк-залежний фермент каталізує реакцію?', 'РНК-залежний фермент', 'ДНК-залежний фермент каталізує реакцію'),
    ('Який атф-залежний білок переносить речовини?', 'АТФ-залежний білок', 'ГТФ-залежний білок переносить речовини'),
    ('Aký dna-viažuci proteín reguluje expresiu?', 'DNA-viažuci proteín', 'RNA-viažuci proteín reguluje expresiu'),
    ('Aký rna-závislý enzým katalyzuje reakciu?', 'RNA-závislý enzým', 'DNA-závislý enzým katalyzuje reakciu'),
    ("What dna's structure affects repair?", "DNA's structure", "RNA's structure affects repair"),
    ('What dna’s structure affects repair?', 'DNA’s structure', 'RNA’s structure affects repair'),
]


@pytest.mark.parametrize('query,positive,decoy', _SCIENTIFIC_COMPOUND_CASES)
def test_compound_scientific_anchor(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(decoy, 0), _compound_passage(positive, 1)]
    assert search('w', docs, query) == []
    hit, = search('w', docs, query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['edition_id'] == docs[1].edition_id and hit['revision_id'] == docs[1].revision_id
    assert hit['page_sha256'] == docs[1].page_sha256
    assert hit['start'] == 0 and hit['end'] == len(positive)
    assert hit['question_fallback'] is True
    assert search('w', [docs[0]], query, question_fallback=True) == []


@pytest.mark.parametrize('query,positive', [
    ('Where is north-west railway archive?', 'north-west railway'),
    ("What O'Neill railway archive?", "O'Neill railway"),
    ('What adaptation mechanism supports repair?', 'mechanism repair'),
    ('What dna-based method 1956 trial?', 'DNA-based 1956'),
])
def test_scientific_compound_controls(query, positive):
    from carr_library.search.thematic import search
    hit, = search('w', [_compound_passage(positive)], query, question_fallback=True)
    assert hit['raw_quote'] == positive


@pytest.mark.parametrize('query,positive,decoy', _SCIENTIFIC_COMPOUND_CASES[:3])
def test_scientific_compound_strict_precedence(query, positive, decoy):
    from carr_library.search.thematic import search
    docs = [_compound_passage(query, 0), _compound_passage(positive, 1),
            _compound_passage(decoy, 2)]
    strict = search('w', docs, query)
    assert strict and strict == search('w', docs, query, question_fallback=True)
