"""Rank evidence and receipt consistency, not inference or source re-verification."""
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import aggregate, score, source_summary
from verify_retrieval_receipt import compare_axes, verify
from _res11_source_fixture import bound_source


def gold(relevant=('a', 'b')):
    return json.dumps({'schema': 'carr-retrieval-gold/1',
        'documents': [{'id': key, 'text': 'Synthetic material ' + key} for key in 'abc'],
        'queries': [{'language': 'uk', 'text': 'Вода', 'relevant': list(relevant)},
                    {'language': 'en', 'text': 'Unrelated', 'relevant': []}]}).encode()


def receipt(raw, order, k=2, relevant=('a', 'b'), negative=()):
    rows = []
    for i, (lang, ranks, rel) in enumerate((('uk', order, relevant), ('en', negative, ())), 1):
        rows.append(dict(ordinal=i, language=lang, milliseconds=i,
            returned_document_ordinals=list(ranks), source_verified_hits=len(ranks),
            **score(['abc'[n-1] for n in ranks], set(rel), k)))
    evidence = source_summary(rows)
    return dict(schema='carr-retrieval-evaluation/1', ranking_evidence='FIXTURE_DOCUMENT_ORDINALS_V1',
        fixture_sha256=sha256(raw).hexdigest(), documents=3, k=k,
        executed_modes=['thematic'], semantic_status='NOT_RUN', model=None, model_identity=None,
        harness_sha256='synthetic', module_sha256={}, versions={}, runtime_profile={},
        source_checks='NOT_RUN', executed_source_checks=evidence['status'],
        source_evidence={'thematic': evidence, 'semantic': dict(status='NOT_RUN', verified_hits=0, cases_with_hits=0)},
        modes={'thematic': dict(cases=rows, overall=aggregate(rows),
                               by_language={r['language']: aggregate([r]) for r in rows})})


# All ordered sequences of up to three returned hits, including repeated windows,
# across three cutoffs and two distinct gold relevance sets. No model is mocked.
@pytest.mark.parametrize('order', [p for n in range(4) for p in product(range(1,4), repeat=n)])
@pytest.mark.parametrize('k', [1,2,3])
@pytest.mark.parametrize('relevant', [('a',), ('a','b')])
def test_exact_receipt_order(order, k, relevant):
    raw = gold(relevant)
    result = receipt(raw, order, k, relevant, negative=(3,))
    assert verify(raw, result) == {'thematic': [order, (3,)]}


@pytest.mark.parametrize('key,value', [('ordinal', True), ('language','sk'),
    ('returned_document_ordinals',[0]), ('returned_document_ordinals',[True]),
    ('returned_document_ordinals',[4]), ('returned_document_ordinals',[1]*101),
    ('source_verified_hits',True), ('source_verified_hits',0), ('milliseconds',float('nan')),
    ('milliseconds',-1), ('recall',0), ('mrr',0), ('precision',0), ('ndcg',0),
    ('false_positive',False)])
def test_corrupt_case_rejected(key,value):
    raw = gold()
    report = receipt(raw,(1,2))
    report['modes']['thematic']['cases'][0][key] = value
    with pytest.raises(ValueError):
        verify(raw, report)


@pytest.mark.parametrize('field,value', [('fixture_sha256','bad'), ('k',True), ('documents',True),
    ('semantic_status','EXECUTED'), ('ranking_evidence',None), ('executed_source_checks','NOT_RUN')])
def test_corrupt_header_rejected(field,value):
    raw = gold()
    report = receipt(raw,(1,2))
    report[field] = value
    with pytest.raises(ValueError):
        verify(raw, report)


def test_aggregates_and_source_summary_checked():
    raw = gold()
    base = receipt(raw,(1,2))
    for target, key, value in [('overall','recall',0), ('by_language','uk',{}),
                                ('source_evidence','thematic',{})]:
        r = deepcopy(base)
        obj = r if target == 'source_evidence' else r['modes']['thematic']
        obj[target][key] = value
        with pytest.raises(ValueError):
            verify(raw,r)


def test_two_axes_same_ranks_different_relevance():
    a,b = gold(),gold(('b',))
    assert compare_axes(a,receipt(a,(1,2)),b,receipt(b,(1,2),relevant=('b',))) == {'thematic': []}


@pytest.mark.parametrize('bad', [None, True, [], 1, '', 'RELEVANCE'])
def test_invalid_ranking_identity_is_not_legacy_default(bad):
    raw = gold()
    report = receipt(raw, (1, 2))
    report['ranking'] = bad
    with pytest.raises(ValueError, match='ranking identity'):
        verify(raw, report)


def test_legacy_missing_ranking_means_only_original_diverse_order():
    raw = gold()
    legacy = receipt(raw, (1, 2))
    explicit = dict(legacy, ranking='diverse')
    assert compare_axes(raw, legacy, raw, explicit) == {'thematic': []}
    with pytest.raises(ValueError, match='execution identity: ranking'):
        compare_axes(raw, legacy, raw, dict(legacy, ranking='relevance'))


def test_rank_drift_detected_even_same_metrics_and_count():
    a,b = gold(),gold()
    x,y = receipt(a,(1,2)),receipt(b,(2,1))
    assert x['modes']['thematic']['overall'] == y['modes']['thematic']['overall']
    assert compare_axes(a,x,b,y) == {'thematic': [1]}


def test_duplicate_window_drift_detected():
    raw = gold()
    assert compare_axes(raw,receipt(raw,(1,2,1)),raw,receipt(raw,(1,1,2))) == {'thematic':[1]}


def test_incompatible_axes_rejected():
    raw = gold()
    x,y = receipt(raw,(1,2)),receipt(raw,(1,2))
    y['harness_sha256']='different'
    with pytest.raises(ValueError,match='execution identity'):
        compare_axes(raw,x,raw,y)
    other = json.loads(raw)
    other['documents'].reverse()
    with pytest.raises(ValueError,match='document or query'):
        compare_axes(raw,x,json.dumps(other).encode(),y)


def test_invalid_shapes_and_huge_duration():
    raw = gold()
    r = receipt(raw,(1,2))
    for invalid in (None, [], {'schema': 'invalid'}):
        with pytest.raises(ValueError):
            verify(raw, invalid)
    for value in (None, [], 'invalid'):
        bad = deepcopy(r)
        bad['modes']['thematic'] = value
        with pytest.raises(ValueError):
            verify(raw, bad)
        bad = deepcopy(r)
        bad['modes']['thematic']['cases'][0] = value
        with pytest.raises(ValueError):
            verify(raw, bad)
    r['modes']['thematic']['cases'][0]['milliseconds'] = 10**400
    with pytest.raises(ValueError, match='duration'):
        verify(raw, r)


def test_evaluator_emits_actual_rank_order_without_text(monkeypatch, tmp_path):
    from types import ModuleType, SimpleNamespace
    import carr_library
    from carr_library.search.thematic import Passage, search
    from evaluate_retrieval import evaluate

    module = ModuleType('carr_library.application')
    module.__file__ = str(tmp_path / 'adapter.py')
    Path(module.__file__).write_text('# Controlled routing adapter.\n', encoding='utf-8')

    class LibraryApp:
        def __init__(self, path, *, semantic_ranker):
            assert semantic_ranker is None
            self.docs = {}

        def create_workspace(self, title):
            return 'selected'

        def add_text(self, workspace, title, text, *, work_id, edition_id, edition=None):
            assert workspace == 'selected'
            assert edition is None
            assert work_id == sha256(('res11-gold-work\0' + title).encode('utf-8')).hexdigest()[:32]
            assert edition_id == sha256(('res11-gold-edition\0' + title).encode('utf-8')).hexdigest()[:32]
            assert work_id != edition_id and edition_id not in self.docs
            self.docs[edition_id] = (work_id, title, text)
            return {'edition': edition_id, 'id': 'r1', 'asset': sha256(text.encode('utf-8')).hexdigest()}

        def search(self, workspace, query, *, mode, limit, on_status, ranking):
            assert mode == 'thematic'
            assert ranking == 'diverse'
            passages = [Passage(workspace, work_id, edition, 'r1', edition, 1, 0, len(text),
                                text, sha256(text.encode()).hexdigest())
                        for edition, (work_id, title, text) in self.docs.items()]
            results = []
            self.contexts = {}
            for h in search(workspace, passages, query, limit, ranking=ranking):
                edition = h['edition_id']
                _, title, text = self.docs[edition]
                hit, page = bound_source(workspace, edition, 'r1', title,
                                         text, h['start'], h['end'])
                hit.ref = f"{edition}:{h['start']}:{h['end']}"
                assert hit.quote == h['raw_quote']
                self.contexts[hit.ref] = page
                results.append(hit)
            return results

        def context(self, workspace, ref, revision):
            assert revision == 'r1'
            return SimpleNamespace(pages=(self.contexts[ref],))

        def copy(self, workspace, ref, revision, field):
            assert revision == 'r1' and field == 'quote'
            return self.contexts[ref].anchor.quote

    module.LibraryApp = LibraryApp
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(carr_library, 'application', module, raising=False)
    data = json.loads(gold())
    data['documents'][1]['text'] = 'Вода чиста'
    data['queries'][0]['relevant'] = ['b']
    raw = json.dumps(data).encode()
    result = evaluate(raw, None, 2, thematic_only=True)
    assert verify(raw, result) == {'thematic': [(2,), ()]}
    assert 'Вода чиста' not in json.dumps(result, ensure_ascii=False)
    assert result['semantic_status'] == 'NOT_RUN'
