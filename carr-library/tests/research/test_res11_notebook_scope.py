"""Synthetic SQLite and historical-reader fixtures; no personal source data."""
from dataclasses import replace
import sqlite3

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor, resolve_span
from carr_library.research.anchored_export import SavedEvidence
from carr_library.research.notebook_search import get_notebook_hit, search_notebook
from carr_library.research.topic_search import search_topic
from carr_library.research.topic_tree import TopicTree, _id, _name


class Store:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.executescript('''PRAGMA foreign_keys=ON;
          CREATE TABLE research_topic(workspace,id,parent,name,position,archived,PRIMARY KEY(workspace,id));
          CREATE TABLE research_evidence(workspace,topic,id,payload,note,PRIMARY KEY(workspace,topic,id));
          CREATE TABLE research_tag(workspace,id,name);
          CREATE TABLE research_evidence_tag(workspace,topic,evidence,tag);
          BEGIN IMMEDIATE;''')
        self.workspace = 'a'
        self.tree = TopicTree(self.db, self.workspace)
        self.rows, self.pages = {}, {}
        for workspace in ('a', 'b'):
            tree = TopicTree(self.db, workspace)
            tree.create('root', 'Дослідження 📚')
            tree.create('other', 'Інше', parent='root')

    def add(self, evidence, *texts, workspace='a', topic='root', note=''):
        identity = Identity(workspace, evidence, 'a' * 64, 'historical')
        anchors = []
        for n, raw in enumerate(texts, 1):
            locator = Locator('physical_page', n)
            self.pages[identity, locator] = raw
            anchors.append(make_anchor(identity, locator, raw, 0, len(raw),
                           Metadata('Автор', 'Source'), text_verified=True))
        row = SavedEvidence(topic, evidence, anchors[0], note, tuple(anchors))
        self.rows[workspace, topic, evidence] = row
        self.db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?)',
                        (workspace, topic, evidence, 'fixture', note))
        return row

    def load(self, identity, locator):
        return identity, locator, self.pages[identity, locator], True

    def get_saved(self, topic, evidence, *, cancelled):
        if cancelled():
            raise TimeoutError('cancelled')
        row = self.rows[self.workspace, topic, evidence]
        resolve_span(row.anchors, self.load)
        return row

    def iter_saved(self, topic, *, cancelled):
        for workspace, actual_topic, evidence in sorted(self.rows):
            if (workspace, actual_topic) == (self.workspace, topic):
                yield self.get_saved(topic, evidence, cancelled=cancelled)


@pytest.fixture
def store():
    s = Store()
    try:
        yield s
    finally:
        s.db.close()


@pytest.mark.parametrize('kind', ['topic', 'id', 'workspace', 'span', 'object'])
def test_fresh_getter_rejects_mismatched_store_response(store, monkeypatch, kind):
    good = store.add('wanted', 'Exact source')
    other = store.add('other', 'Different source', topic='other')
    foreign = store.add('wanted', 'Foreign source', workspace='b')
    bad = {'topic': replace(good, topic_id='other'), 'id': replace(good, evidence_id='other'),
           'workspace': foreign, 'span': replace(good, span=other.anchors), 'object': object()}[kind]
    monkeypatch.setattr(store, 'get_saved', lambda *args, **kwargs: bad)
    with pytest.raises(ValueError, match='scope'):
        get_notebook_hit(store, 'a', 'root', 'wanted')


@pytest.mark.parametrize('validator', [_id, _name])
@pytest.mark.parametrize('value', ['\ud800', 'text\udfff', '\ud83d\ude00'])
def test_invalid_unicode_rejected_before_sqlite(validator, value):
    with pytest.raises(ValueError, match='invalid topic') as caught:
        validator(value)
    assert type(caught.value) is ValueError


def test_topic_creation_rejects_surrogate_without_mutation(store):
    before = store.tree.list_topics()
    with pytest.raises(ValueError, match='invalid topic name'):
        store.tree.create('new', '\ud800')
    assert store.tree.list_topics() == before


@pytest.mark.parametrize('topic', ['\ud800', 'x\udfff'])
def test_topic_search_rejects_surrogate_before_sqlite(store, topic):
    with pytest.raises(ValueError, match='invalid topic') as caught:
        search_topic(store, 'a', topic, 'test')
    assert type(caught.value) is ValueError


def test_empty_topic_search_honors_cancellation_after_ready(store, monkeypatch):
    state = [False]
    ready = store.tree._ready
    def stop_after_ready():
        ready()
        state[0] = True
    monkeypatch.setattr(store.tree, '_ready', stop_after_ready)
    with pytest.raises(TimeoutError):
        search_topic(store, 'a', 'root', ' ', cancelled=lambda: state[0])


@pytest.mark.parametrize('query,expected', [('railway', {'strong','weak'}), ('їжак', {'uk'}),
    ('citácia', {'sk'}), ('railway archives', set()), ('rail*', set()), ('secret', set())])
def test_multilingual_token_search_preserves_source_and_scope(store, query, expected):
    store.add('strong', 'railway railway railway')
    store.add('weak', 'the railway', 'archives remain', note='secret')
    store.add('uk', 'І\u0308жак та джерела')
    store.add('sk', 'cita\u0301cia textu')
    store.add('foreign', 'railway secret', workspace='b')
    store.add('unrelated', 'other material')
    hits = search_topic(store, 'a', 'root', query)
    assert {h.evidence.evidence_id for h in hits} == expected
    assert all(h.matched_field == 'quote' and h.evidence.anchor.identity.revision == 'historical'
               and h.evidence.anchor.locator.display().endswith('(printed page unverified)') for h in hits)
    assert all(h.evidence == store.rows['a', 'root', h.evidence.evidence_id] for h in hits)
    if query == 'railway':
        assert [h.evidence.evidence_id for h in hits] == ['strong', 'weak']


def test_fresh_and_notebook_search_agree_and_reject_drift(store):
    row = store.add('wanted', 'Дослівна цитата', note='separate note')
    store.add('wanted', 'Дослівна цитата', workspace='b')
    hit, = search_notebook(store, 'a', 'Дослівна цитата').hits
    assert hit.evidence == row and hit.matched_fields == ('quote',)
    fresh = get_notebook_hit(store, 'a', 'root', 'wanted')
    assert fresh.evidence == row and fresh.matched_fields == ()
    store.pages[row.anchor.identity, row.anchor.locator] += ' changed'
    with pytest.raises(ValueError, match='digest'):
        get_notebook_hit(store, 'a', 'root', 'wanted')
