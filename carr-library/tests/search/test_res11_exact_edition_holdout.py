"""Frozen synthetic exact-edition holdout, never a model-quality receipt."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import load_gold
from project_retrieval_intents import project

FIXTURE = Path(__file__).with_name('fixtures') / 'res11_exact_edition_holdout_uk_en_sk.json'
RAW = FIXTURE.read_bytes()
DATA = json.loads(RAW)


@pytest.mark.parametrize('axis', ['topic', 'answer'])
def test_frozen_axis_preserves_inputs(axis):
    projected, counts = project(RAW, axis)
    docs, queries = load_gold(projected)
    assert list(docs.items()) == [(d['id'], d['text']) for d in DATA['documents']]
    assert queries == [(q['language'], q['text'], set(q[axis])) for q in DATA['queries']]
    assert counts == {lang: {'answer': 2, 'topic_only': 2, 'off_topic': 2}
                      for lang in ('uk', 'en', 'sk')}
    assert len(docs) == 15 and len(queries) == 18
    assert FIXTURE.read_bytes() == RAW


@pytest.mark.parametrize('ordinal,expected', [
    (0, {'clock-2019-en', 'clock-2019-sk'}),
    (1, {'bell-2016-sk'}),
    (2, {'lamp-2015-en'}),
    (3, {'bell-2022-uk', 'bell-2022-en'}),
    (4, {'lamp-2020-sk', 'lamp-2020-uk'}),
    (5, {'clock-2014-uk'}),
])
def test_exact_edition_gold_excludes_other_editions_and_numeric_decoys(ordinal, expected):
    q = DATA['queries'][ordinal]
    assert set(q['answer']) == expected
    assert len(q['topic']) == 4
    assert expected < set(q['topic'])
    assert not any(n.startswith('decoy-') for n in q['topic'])


@pytest.mark.parametrize('ordinal', range(6, 12))
def test_unknown_or_unreported_fact_is_not_answer(ordinal):
    q = DATA['queries'][ordinal]
    assert len(q['topic']) == 4 and q['answer'] == []


@pytest.mark.parametrize('ordinal', range(12, 18))
def test_off_topic_is_distinct_from_unknown_fact(ordinal):
    q = DATA['queries'][ordinal]
    assert q['topic'] == q['answer'] == []
