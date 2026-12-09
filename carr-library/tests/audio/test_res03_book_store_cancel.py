"""Cancellation at retained book review and historical restore boundaries."""
from contextlib import contextmanager
from types import SimpleNamespace
import sqlite3

import pytest
from carr_library.audio import book_store as m


class Stop:
    value = False

    def __call__(self):
        return self.value

    def after(self, value):
        self.value = True
        return value


def retained_path(root, kind='plans'):
    path = root / m.DIRECTORY / kind / ('a' * 32 + '.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{}', encoding='utf-8')
    return path


@pytest.mark.parametrize('kind', ['missing', 'empty', 'plans'])
def test_inventory_cancelled(tmp_path, kind):
    if kind != 'missing':
        (tmp_path / m.DIRECTORY).mkdir(parents=True)
    if kind == 'plans':
        (tmp_path / m.DIRECTORY / 'plans').mkdir()
    with pytest.raises(InterruptedError):
        m.state_paths(tmp_path, cancelled=lambda: True)


def test_inventory_cancel_after_last_file(tmp_path, monkeypatch):
    path = retained_path(tmp_path)
    stop = Stop()
    original = m._ordinary

    def ordinary(p, directory=False):
        info = original(p, directory)
        return stop.after(info) if p == path else info

    monkeypatch.setattr(m, '_ordinary', ordinary)
    with pytest.raises(InterruptedError):
        m.state_paths(tmp_path, cancelled=stop)
    assert path.read_text() == '{}'


def test_missing_snapshot_never_enters(tmp_path):
    with pytest.raises(InterruptedError):
        with m.snapshot_guard(tmp_path, cancelled=lambda: True):
            pytest.fail('cancelled snapshot entered its body')


@pytest.mark.parametrize('phase', ['before', 'encode', 'lock'])
def test_save_cancellation_before_directory_creation(tmp_path, monkeypatch, phase):
    stop = Stop()

    class Plan:
        id = 'a' * 32
        fingerprint = 'b' * 64

        def to_dict(self):
            return {}

    @contextmanager
    def writer(root):
        if phase == 'lock':
            stop.value = True
        yield

    original_encode = m.encode
    monkeypatch.setattr(m, 'BookPlan', Plan)
    monkeypatch.setattr(m, 'exclusive_writer', writer)
    if phase == 'encode':
        monkeypatch.setattr(m, 'encode', lambda v: stop.after(original_encode(v)))
    stop.value = phase == 'before'
    store = m.BookStore(tmp_path)
    with pytest.raises(InterruptedError):
        store.save(Plan(), cancelled=stop)
    assert not store.root.exists()


@pytest.mark.parametrize('kind', ['plans', 'batches'])
def test_saved_cancel_after_last_load(tmp_path, monkeypatch, kind):
    retained_path(tmp_path, kind)
    stop = Stop()
    value = SimpleNamespace(workspace='w', source={'source_anchor': {'workspace': 'w'}})
    monkeypatch.setattr(m.BookStore, 'load', lambda *args: stop.after(value))
    with pytest.raises(InterruptedError):
        m.BookStore(tmp_path).saved(workspace='w', batches=kind == 'batches', cancelled=stop)


@pytest.mark.parametrize('phase', ['before', 'draft', 'reference', 'load', 'document'])
def test_part_plan_cancellation(tmp_path, monkeypatch, phase):
    stop = Stop()
    draft = SimpleNamespace(source_text='Го́лос')
    reference = {'kind': m.REFERENCE_KIND, 'plan': 'a' * 32, 'index': 0}
    payload = {'draft': {'source_text': draft.source_text}, 'source_reference': reference,
               'project_id': 'b' * 32, 'output_dir': None}
    calls = []

    def stage(name, value):
        calls.append(name)
        return stop.after(value) if phase == name else value

    plan = SimpleNamespace(document=lambda i: stage('document', payload))
    monkeypatch.setattr(m, 'NarrationDraft', SimpleNamespace(from_dict=lambda d: stage('draft', draft)))
    monkeypatch.setattr(m, 'validate_reference', lambda r, d: stage('reference', r))
    monkeypatch.setattr(m.BookStore, 'load', lambda *a: stage('load', plan))
    stop.value = phase == 'before'
    with pytest.raises(InterruptedError):
        m.part_plan(tmp_path, payload, cancelled=stop)
    expected = ['draft', 'reference', 'load', 'document']
    assert calls == ([] if phase == 'before' else expected[:expected.index(phase) + 1])
    stop.value = False
    phase = 'none'
    assert m.part_plan(tmp_path, payload, cancelled=stop) == (plan, 0)


def test_historical_empty_cancel(tmp_path):
    with sqlite3.connect(':memory:') as db:
        with pytest.raises(InterruptedError):
            m.validate_state_tree(db, tmp_path, cancelled=lambda: True)


def test_historical_project_read_cancel(tmp_path, monkeypatch):
    project = tmp_path / 'audio-projects' / 'a' / 'studio' / 'project.json'
    project.parent.mkdir(parents=True)
    project.write_text('{}', encoding='utf-8')
    stop = Stop()
    monkeypatch.setattr(m, 'read_json', lambda *a, **k: stop.after({}))
    with sqlite3.connect(':memory:') as db:
        with pytest.raises(InterruptedError):
            m.validate_state_tree(db, tmp_path, cancelled=stop)
    assert project.read_text() == '{}'


def test_historical_forwards_cancel_to_part_review(tmp_path, monkeypatch):
    retained_path(tmp_path)
    project = tmp_path / 'audio-projects' / 'a' / 'studio' / 'project.json.recovery.json'
    project.parent.mkdir(parents=True)
    project.write_text('{}', encoding='utf-8')
    stop = Stop()
    source = {'source_anchor': {}, 'text': 'Го́лос',
              'source_metadata': dict(author='A', title='B', volume='', edition='1')}

    class Plan:
        id = 'a' * 32

    Plan.source = source
    monkeypatch.setattr(m, 'BookPlan', Plan)
    monkeypatch.setattr(m.BookStore, 'load', lambda *a: Plan())
    anchor = SimpleNamespace(workspace='w', edition='e', revision='r', positions=())
    monkeypatch.setattr(m, 'validate_anchor', lambda *a: anchor)
    monkeypatch.setattr(m, 'validate_anchor_database', lambda *a, **k: None)
    monkeypatch.setattr(m, 'read_json', lambda *a, **k: {
        'source_reference': {'kind': m.REFERENCE_KIND, 'plan': Plan.id}})
    calls = []

    def part(root, payload, *, exact, cancelled=lambda: False):
        calls.append(cancelled)
        assert exact is False
        assert cancelled is stop

    monkeypatch.setattr(m, 'part_plan', part)
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE source_metadata (workspace, edition, revision, author, title, volume, edition_label)')
        db.execute("INSERT INTO source_metadata VALUES ('w','e','r','A','B','','1')")
        m.validate_state_tree(db, tmp_path, cancelled=stop)
    assert calls == [stop]


def test_normal_inventory_and_scope(tmp_path, monkeypatch):
    p = retained_path(tmp_path)
    q = retained_path(tmp_path, 'batches')
    assert m.state_paths(tmp_path) == tuple(sorted((p, q)))
    value = SimpleNamespace(workspace='w', source={'source_anchor': {'workspace': 'w'}})
    monkeypatch.setattr(m.BookStore, 'load', lambda *a: value)
    store = m.BookStore(tmp_path)
    assert store.saved(workspace='w') == (value,)
    assert store.saved(workspace='other') == ()
    assert store.saved(workspace='w', batches=True) == (value,)


@pytest.mark.parametrize('phase,signal', [
    (phase, signal)
    for phase in ('inventory', 'load', 'existing-sync', 'new-sync', 'after-publish')
    for signal in ('stop', 'guard')
] + [('existing-success', 'stop'), ('new-success', 'stop'), ('stat', 'stop')])
def test_review_save_retry_and_staging_boundaries(tmp_path, monkeypatch, phase, signal):
    stop = Stop()
    reads, stages, stats = [], [], []

    class Plan:
        id = 'a' * 32
        fingerprint = 'b' * 64
        def to_dict(self):
            return {}

    @contextmanager
    def lock(*args, **kwargs):
        yield

    monkeypatch.setattr(m, 'BookPlan', Plan)
    monkeypatch.setattr(m, 'exclusive_writer', lock)
    monkeypatch.setattr(m, 'project_lock', lock)
    store = m.BookStore(tmp_path)
    path = store.path(Plan.id, 'plans')
    existing = phase not in ('new-sync', 'new-success', 'after-publish', 'stat')
    if existing:
        path.parent.mkdir(parents=True)
        path.write_bytes(b'original')

    def trigger(where):
        if where == phase:
            stop.value = True

    def cancelled():
        return stop.value and signal == 'stop'

    def guard():
        if stop.value and signal == 'guard':
            raise ValueError('stale guard')

    class Entry:
        def stat(self):
            stats.append(True)
            trigger('stat')
            return SimpleNamespace(st_size=1)

    def inventory(*args, **kwargs):
        trigger('inventory')
        if phase == 'stat':
            return (Entry(), Entry())
        return (path,) if existing else ()

    def load(*args):
        reads.append(True)
        trigger('load')
        return Plan()

    def sync(directory):
        if directory == path.parent:
            trigger('existing-sync')
        if directory == store.root:
            trigger('new-sync')

    real_temporary = m.NamedTemporaryFile
    def temporary(*args, **kwargs):
        stages.append(True)
        return real_temporary(*args, **kwargs)

    def publish(source, target, *, cancelled):
        if cancelled():
            raise InterruptedError('Stop before publication')
        source.rename(target)
        trigger('after-publish')

    monkeypatch.setattr(m, 'state_paths', inventory)
    monkeypatch.setattr(store, 'load', load)
    monkeypatch.setattr(m, '_sync_directory', sync)
    monkeypatch.setattr(m, 'NamedTemporaryFile', temporary)
    monkeypatch.setattr(m, 'publish_noreplace', publish)
    plan = Plan()
    if phase.endswith('success') or phase == 'after-publish':
        assert store.save(plan, cancelled=cancelled, guard=guard) is plan
        assert path.exists()
    else:
        with pytest.raises(InterruptedError if signal == 'stop' else ValueError):
            store.save(plan, cancelled=cancelled, guard=guard)
    if existing:
        assert path.read_bytes() == b'original'
        assert not stages
    if phase == 'inventory' and signal == 'stop':
        assert not reads
    if phase == 'new-sync':
        assert not path.exists()
        if signal == 'stop':
            assert not stages
    if phase == 'stat':
        assert stats == [True]
        assert not stages
        assert not path.exists()
    assert not list(path.parent.glob('.book-write-*'))
