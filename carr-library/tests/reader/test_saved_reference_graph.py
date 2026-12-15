"""Saved derivatives retain the complete original authority of selected sources."""
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.research.saved_evidence import SavedEvidenceStore
from carr_library.research.span_snapshot import EvidenceReference
from carr_library.research.topic_tree import TopicTree


@pytest.fixture
def graph():
    db = sqlite3.connect(':memory:')
    db.execute('PRAGMA foreign_keys=ON')
    root = Path(__file__).parent
    db.executescript('CREATE TABLE workspace(id TEXT PRIMARY KEY);' +
                    (root / 'topic_tree_candidate.sql').read_text() +
                    (root / 'saved_evidence_candidate.sql').read_text())
    db.execute('BEGIN IMMEDIATE')
    db.execute("INSERT INTO workspace VALUES('w')")
    TopicTree(db, 'w').create('t', 'Independent sources')
    sources, metadata, anchors = {}, {}, {}
    for key, text in [('a', 'Observation lasted ten minutes.'),
                      ('b', 'The temperature was twenty degrees.')]:
        identity = Identity('w', key, key * 64, 'original')
        locator = Locator('logical_segment', 1)
        meta = Metadata('Synthetic author', 'Independent source ' + key)
        sources[identity] = text
        metadata[identity] = meta
        anchors[key] = make_anchor(identity, locator, text, 0, len(text), meta,
                                   text_verified=True)

    def load(identity, locator):
        if identity not in sources:
            raise ValueError('missing historical source')
        return identity, locator, sources[identity], True

    store = SavedEvidenceStore(db, 'w', load,
                              lambda identity, meta: metadata.get(identity) == meta)

    def reference(evidence):
        row = store.get_saved('t', evidence)
        return EvidenceReference('t', evidence, row.checksum, row.anchors)

    for key in ('a', 'b'):
        store.save('t', 'source-' + key, anchors[key])
    store.save('t', 'middle', anchors['a'], 'A summary of both originals.',
               references=(reference('source-a'), reference('source-b')))
    store.save('t', 'answer', anchors['a'], 'A later answer.',
               references=(reference('middle'),))
    yield SimpleNamespace(db=db, store=store, sources=sources, metadata=metadata,
                          anchors=anchors, reference=reference)
    db.close()


def invalidate_secondary(graph, change):
    identity = graph.anchors['b'].identity
    if change == 'missing':
        graph.sources.pop(identity)
    elif change == 'changed':
        graph.sources[identity] += ' Changed after approval.'
    else:
        graph.metadata.pop(identity)


@pytest.mark.parametrize('change', ['missing', 'changed', 'revoked'])
def test_transitive_original_revalidated_on_reopen(graph, change):
    assert graph.store.get_saved('t', 'answer').note == 'A later answer.'
    invalidate_secondary(graph, change)
    with pytest.raises(ValueError):
        graph.store.get_saved('t', 'middle')
    with pytest.raises(ValueError):
        graph.store.get_saved('t', 'answer')


@pytest.mark.parametrize('change', ['missing', 'changed', 'revoked'])
def test_topic_iterator_never_yields_invalid_derived_answer(graph, change):
    invalidate_secondary(graph, change)
    # "answer" sorts first; yielding it before the failing "middle" row
    # would expose a supposedly authenticated record to a partial consumer.
    with pytest.raises(ValueError):
        next(graph.store.iter_saved('t'))


def test_stale_reference_cannot_save_another_derived_answer(graph):
    approved = graph.reference('answer')
    invalidate_secondary(graph, 'missing')
    with pytest.raises(ValueError):
        graph.store.save('t', 'new-answer', graph.anchors['a'],
                         references=(approved,))
    assert graph.db.execute("SELECT 1 FROM research_evidence WHERE id='new-answer'").fetchone() is None


def test_note_edits_and_archive_preserve_valid_original_graph(graph):
    before = graph.store.get_saved('t', 'answer')
    graph.store.edit_note('t', 'middle', 'Edited user note; originals are unchanged.')
    TopicTree(graph.db, 'w').archive('t')
    assert graph.store.get_saved('t', 'answer') == before
    assert next(graph.store.iter_saved('t')) == before


def test_long_valid_reference_chain_keeps_the_original_authority(graph):
    previous = 'answer'
    for number in range(80):
        current = f'derived-{number}'
        graph.store.save('t', current, graph.anchors['a'],
                         references=(graph.reference(previous),))
        previous = current
    assert graph.store.get_saved('t', previous).anchor == graph.anchors['a']
    invalidate_secondary(graph, 'missing')
    with pytest.raises(ValueError):
        graph.store.get_saved('t', previous)


@pytest.mark.parametrize('route', ['get', 'iterate'])
def test_cancellation_after_transitive_source_read_stops_loading(graph, route):
    original = graph.store.load_page
    stopped = False

    def load(identity, locator):
        nonlocal stopped
        result = original(identity, locator)
        if identity == graph.anchors['b'].identity:
            stopped = True
        return result

    graph.store.load_page = load
    with pytest.raises(TimeoutError, match='cancelled or timed out'):
        if route == 'get':
            graph.store.get_saved('t', 'answer', cancelled=lambda: stopped)
        else:
            next(graph.store.iter_saved('t', cancelled=lambda: stopped))
