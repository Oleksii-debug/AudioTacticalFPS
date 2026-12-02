"""Hybrid early exits must preserve cancellation and scope admission."""
from hashlib import sha256

import pytest

from carr_library.search import thematic


def passage():
    raw = 'Railway archives preserve evidence.'
    return thematic.Passage('w', 'work', 'edition', 'revision', 'page',
        1, 0, len(raw), raw, sha256(raw.encode()).hexdigest())


def forbidden(*args):
    pytest.fail('backend must not execute')


@pytest.mark.parametrize('workspace', [' ', '\x00w', '\ud800'],
                         ids=['blank', 'nul', 'surrogate'])
@pytest.mark.parametrize('query', [' ', 'railway'], ids=['empty', 'nonempty'])
def test_invalid_workspace_rejected_before_empty_exit(workspace, query):
    with pytest.raises(ValueError, match='scope'):
        thematic.search_hybrid(workspace, [], query, semantic_ranker=forbidden)


@pytest.mark.parametrize('stop', ['cancel', 'deadline'])
def test_empty_query_checks_stop_after_parsing(monkeypatch, stop):
    state = {'time': 100., 'cancelled': False}
    original = thematic._groups

    def parse(query):
        result = original(query)
        state['time'] = 106. if stop == 'deadline' else 100.
        state['cancelled'] = stop == 'cancel'
        return result

    monkeypatch.setattr(thematic, '_groups', parse)
    monkeypatch.setattr(thematic, 'monotonic', lambda: state['time'])
    with pytest.raises(TimeoutError):
        thematic.search_hybrid('w', [], ' ', semantic_ranker=forbidden,
            timeout=5., cancelled=lambda: state['cancelled'])


@pytest.mark.parametrize('stop', ['cancel', 'deadline'])
def test_empty_semantic_result_checks_stop_after_final_fusion(monkeypatch, stop):
    state = {'time': 100., 'cancelled': False}
    original = thematic.fuse_scoped_rankings

    def fuse(*args, **kwargs):
        result = original(*args, **kwargs)
        if kwargs.get('work_ids') is not None:
            state['time'] = 106. if stop == 'deadline' else 100.
            state['cancelled'] = stop == 'cancel'
        return result

    monkeypatch.setattr(thematic, 'fuse_scoped_rankings', fuse)
    monkeypatch.setattr(thematic, 'monotonic', lambda: state['time'])
    with pytest.raises(TimeoutError):
        thematic.search_hybrid('w', [passage()], 'railway',
            semantic_ranker=lambda query, candidates: [], timeout=5.,
            cancelled=lambda: state['cancelled'])


def test_empty_semantic_result_preserves_lexical_source():
    p = passage()
    assert thematic.search_hybrid('w', [p], 'railway',
        semantic_ranker=lambda query, candidates: []) == thematic.search('w', [p], 'railway')


def test_valid_empty_inputs_remain_empty():
    assert thematic.search_hybrid('w', [], 'railway', semantic_ranker=forbidden) == []
    assert thematic.search_hybrid('w', [passage()], ' ', semantic_ranker=forbidden) == []
