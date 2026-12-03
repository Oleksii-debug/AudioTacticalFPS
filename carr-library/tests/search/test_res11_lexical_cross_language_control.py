"""Synthetic lexical control with independent topic/answer labels; no model."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest

from carr_library.search.thematic import Passage, search

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from evaluate_retrieval import load_gold, score
from project_retrieval_intents import project

FIXTURE = Path(__file__).parent / 'fixtures' / 'res11_lexical_cross_language_uk_en_sk.json'
RAW = FIXTURE.read_bytes()
# Hand-labelled expected lexical matches (not semantic gold or ranking order).
EXPECTED = (
    ('ceramic-ed1-uk', 'ceramic-ed2-uk'), ('clock-context-uk',),
    ('ceramic-ed1-uk', 'ceramic-ed2-uk'), ('clock-context-uk',), (), (),
    ('clock-ed1-en', 'clock-ed2-en'), ('orchard-context-en',),
    ('clock-ed1-en', 'clock-ed2-en'), ('orchard-context-en',), (), (),
    ('orchard-ed1-sk', 'orchard-ed2-sk'), ('ceramic-context-sk',),
    ('orchard-ed1-sk', 'orchard-ed2-sk'), ('ceramic-context-sk',), (), (),
)


@pytest.fixture(scope='module')
def control():
    topic, counts = project(RAW, 'topic')
    answer, other = project(RAW, 'answer')
    docs, tq = load_gold(topic)
    adocs, aq = load_gold(answer)
    assert docs == adocs and counts == other
    assert counts == {lang: {'answer': 2, 'topic_only': 2, 'off_topic': 2}
                      for lang in ('uk', 'en', 'sk')}
    assert len(docs) == 12 and len(tq) == len(aq) == len(EXPECTED)
    assert [(lang, q) for lang, q, _ in tq] == [(lang, q) for lang, q, _ in aq]
    return docs, tq, aq


@pytest.mark.parametrize('index', range(len(EXPECTED)))
def test_lexical_control_source_and_intent(control, index):
    docs, tq, aq = control
    _, query, topical = tq[index]
    _, _, factual = aq[index]
    passages = [Passage('local', key, key, 'r-' + key, key, None, 0, len(raw),
                        raw, sha256(raw.encode('utf-8')).hexdigest(), 1)
                for key, raw in docs.items()]
    hits = search('local', passages, query, limit=100)
    ranked = [h['edition_id'] for h in hits]
    assert len(ranked) == len(set(ranked))
    assert set(ranked) == set(EXPECTED[index])
    for hit in hits:
        key = hit['edition_id']
        raw = docs[key]
        assert hit['revision_id'] == 'r-' + key
        assert hit['raw_quote'] == raw[hit['start']:hit['end']] == raw
        assert hit['page_sha256'] == sha256(raw.encode('utf-8')).hexdigest()
        assert hit['physical_index'] is None
        assert hit['locator_kind'] == 'logical_segment' and hit['segment_index'] == 1
    assert set(ranked) <= topical
    assert factual <= topical
    topic_score, answer_score = score(ranked, topical, 5), score(ranked, factual, 5)
    if index % 6 == 0:
        assert answer_score['recall'] == 1 and topic_score['recall'] == .5
    elif index % 6 == 1:
        assert answer_score['recall'] == 0 and topic_score['recall'] == .25
    elif index % 6 in (2, 3):
        assert answer_score['false_positive'] is True and topic_score['recall'] > 0
    else:
        assert topic_score['false_positive'] is answer_score['false_positive'] is False


def test_foreign_passage_is_not_admitted(control):
    docs, _, _ = control
    key, raw = next(iter(docs.items()))
    p = Passage('foreign', key, key, 'r-' + key, key, None, 0, len(raw), raw,
                sha256(raw.encode('utf-8')).hexdigest(), 1)
    with pytest.raises(ValueError, match='foreign workspace'):
        search('local', [p], 'маса зразка')
