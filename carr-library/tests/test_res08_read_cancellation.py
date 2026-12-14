from contextlib import contextmanager
from pathlib import Path

import pytest
from carr_library.audio import media_conversion as m


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / 'media'
    service = object.__new__(m.MediaConversionService)
    service.root = root
    state = {'stop': False, 'stale': False, 'reads': 0, 'lock': 0}
    def current():
        if state['stale']:
            raise ValueError('stale library')
    def read(*args, **kwargs):
        state['reads'] += 1
        return dict(total=1, completed=1, status='complete')
    def job(job_id):
        current()
        return root / job_id
    @contextmanager
    def lock(path):
        state['lock'] += 1
        yield
    service._current = current
    service._job = job
    monkeypatch.setattr(m, 'optional_present', Path.exists)
    monkeypatch.setattr(m, 'regular', lambda path, **kw: path.stat())
    monkeypatch.setattr(m, 'identity', lambda name: name)
    monkeypatch.setattr(m, 'read_definition', lambda job: {'title': job.name})
    monkeypatch.setattr(m, 'read_json', read)
    monkeypatch.setattr(m, 'validate_job', lambda raw, definition: raw)
    monkeypatch.setattr(m, 'project_lock', lock)
    monkeypatch.setattr(m, 'verified_results', lambda *a, **k: ({'index': 0, 'output': {'path': 'a.wav'}},))
    return service, state, lambda: state['stop']


def test_jobs_precancel(setup, monkeypatch):
    s, state, stop = setup
    state['stop'] = True
    monkeypatch.setattr(m, 'optional_present', lambda p: pytest.fail('filesystem touched after cancellation'))
    with pytest.raises(InterruptedError):
        s.jobs(cancelled=stop)


@pytest.mark.parametrize('kind', ['missing', 'empty', 'ignored', 'one'])
def test_jobs_late_cancel(setup, monkeypatch, kind):
    s, state, stop = setup
    if kind != 'missing':
        s.root.mkdir()
        if kind == 'ignored':
            (s.root / '.temporary').touch()
        elif kind == 'one':
            (s.root / 'one').mkdir()
    if kind == 'missing':
        def present(path):
            state['stop'] = True
            return False
        monkeypatch.setattr(m, 'optional_present', present)
    elif kind == 'one':
        def read(*a, **k):
            state['stop'] = True
            return dict(total=1, completed=1, status='complete')
        monkeypatch.setattr(m, 'read_json', read)
    else:
        scan = m.os.scandir
        @contextmanager
        def scandir(path):
            with scan(path) as entries:
                yield entries
            state['stop'] = True
        monkeypatch.setattr(m.os, 'scandir', scandir)
    with pytest.raises(InterruptedError):
        s.jobs(cancelled=stop)


def test_jobs_stale_after_read(setup, monkeypatch):
    s, state, stop = setup
    s.root.mkdir()
    (s.root / 'one').mkdir()
    def read(*a, **k):
        state['stale'] = True
        return dict(total=1, completed=1, status='complete')
    monkeypatch.setattr(m, 'read_json', read)
    with pytest.raises(ValueError, match='stale library'):
        s.jobs(cancelled=stop)


def test_jobs_order_and_empty(setup):
    s, state, stop = setup
    assert s.jobs(cancelled=stop) == ()
    s.root.mkdir()
    assert s.jobs(cancelled=stop) == ()
    for name in ('z', 'a', '.hidden', 'presets.json'):
        (s.root / name).mkdir()
    assert [r['id'] for r in s.jobs(cancelled=stop)] == ['a', 'z']
    assert state['reads'] == 2


def test_verify_precancel(setup):
    s, state, stop = setup
    state['stop'] = True
    with pytest.raises(InterruptedError):
        s.verify('one', cancelled=stop)
    assert state['lock'] == state['reads'] == 0


@pytest.mark.parametrize('phase', ['enter', 'inventory', 'exit'])
def test_verify_late_cancel(setup, monkeypatch, phase):
    s, state, stop = setup
    @contextmanager
    def lock(path):
        if phase == 'enter':
            state['stop'] = True
        yield
        if phase == 'exit':
            state['stop'] = True
    def inventory(*a, **k):
        if phase == 'inventory':
            state['stop'] = True
        return ({'index': 0, 'output': {'path': 'a.wav'}},)
    monkeypatch.setattr(m, 'project_lock', lock)
    monkeypatch.setattr(m, 'verified_results', inventory)
    with pytest.raises(InterruptedError):
        s.verify('one', cancelled=stop)
    if phase == 'enter':
        assert state['reads'] == 0


def test_verify_stale_after_inventory(setup, monkeypatch):
    s, state, stop = setup
    def inventory(*a, **k):
        state['stale'] = True
        return ({'index': 0, 'output': {'path': 'a.wav'}},)
    monkeypatch.setattr(m, 'verified_results', inventory)
    with pytest.raises(ValueError, match='stale library'):
        s.verify('one', cancelled=stop)


def test_verify_success_and_bad_checkpoint(setup, monkeypatch):
    s, state, stop = setup
    assert s.verify('one', cancelled=stop) == dict(id='one', status='complete', completed=1, total=1,
                                                    outputs=[dict(index=0, path='a.wav')])
    monkeypatch.setattr(m, 'verified_results', lambda *a, **k: ())
    with pytest.raises(ValueError, match='incomplete verified result inventory'):
        s.verify('one', cancelled=stop)


def test_jobs_stale_missing_root(setup, monkeypatch):
    s, state, stop = setup
    def present(path):
        state['stale'] = True
        return False
    monkeypatch.setattr(m, 'optional_present', present)
    with pytest.raises(ValueError, match='stale library'):
        s.jobs(cancelled=stop)


def test_verify_stale_on_lock(setup, monkeypatch):
    s, state, stop = setup
    @contextmanager
    def lock(path):
        state['stale'] = True
        yield
    monkeypatch.setattr(m, 'project_lock', lock)
    with pytest.raises(ValueError, match='stale library'):
        s.verify('one', cancelled=stop)
    assert state['reads'] == 0


@pytest.mark.parametrize('phase,expected', [
    ('pre', []), ('stat', ['stat']), ('open', ['stat', 'open', 'close']),
    ('read', ['stat', 'open', 'read', 'close']),
])
def test_legacy_queue_metadata_stop_before_next_observation(tmp_path, monkeypatch, phase, expected):
    from types import SimpleNamespace
    from carr_library.audio import legacy_playlist_state as legacy

    path = tmp_path / 'черга.json'
    raw = b'{"queue": []}'
    path.write_bytes(raw)
    stopped, armed = [phase == 'pre'], [True]
    events = []
    stat_file, reader = legacy.regular_file, legacy.verified_reader

    def observe_stat(candidate):
        events.append('stat')
        info = stat_file(candidate)
        if armed[0] and phase == 'stat':
            stopped[0] = True
        return info

    @contextmanager
    def observe_reader(candidate, **kwargs):
        events.append('open')
        with reader(candidate, **kwargs) as stream:
            try:
                if armed[0] and phase == 'open':
                    stopped[0] = True

                def observe_read(size):
                    events.append('read')
                    data = stream.read(size)
                    if armed[0] and phase == 'read':
                        stopped[0] = True
                    return data

                yield SimpleNamespace(read=observe_read)
                events.append('postread')
            finally:
                events.append('close')

    monkeypatch.setattr(legacy, 'regular_file', observe_stat)
    monkeypatch.setattr(legacy, 'verified_reader', observe_reader)
    with pytest.raises(InterruptedError, match='Historical playback queue verification cancelled'):
        legacy.read_bytes(path, 1024, cancelled=lambda: stopped[0])
    assert events == expected
    assert path.read_bytes() == raw
    armed[0] = stopped[0] = False
    assert legacy.read_bytes(path, 1024, cancelled=lambda: stopped[0]) == raw
    assert path.read_bytes() == raw
