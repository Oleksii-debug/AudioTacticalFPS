from hashlib import sha256
import wave

import pytest

from carr_library.audio import legacy_playlist_state as legacy


def pcm(tmp_path):
    path = tmp_path / 'синтетичний.wav'
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        out.writeframes(b'\x01\x00' * 64)
    raw = path.read_bytes()
    return path, dict(size_bytes=len(raw), sha256=sha256(raw).hexdigest(),
                      frames=64, sample_rate=8000, channels=1, sample_width=2)


@pytest.mark.parametrize('stop_at', [0, 1, 2])
def test_pcm_identity_boundary(tmp_path, monkeypatch, stop_at):
    path, item = pcm(tmp_path)
    original_identity, original_reader = legacy.native_identity, legacy.verified_reader
    state = {'stop': False, 'identities': 0, 'readers': 0, 'at_stop': 0}

    def identity(path):
        result = original_identity(path)
        state['identities'] += 1
        if state['identities'] == stop_at:
            state['stop'] = True
            state['at_stop'] = state['readers']
        return result

    def reader(*args, **kwargs):
        state['readers'] += 1
        return original_reader(*args, **kwargs)

    monkeypatch.setattr(legacy, 'native_identity', identity)
    monkeypatch.setattr(legacy, 'verified_reader', reader)
    if stop_at:
        with pytest.raises(InterruptedError):
            legacy.verify_pcm(path, item, cancelled=lambda: state['stop'])
        assert state['readers'] == state['at_stop']
    else:
        assert legacy.verify_pcm(path, item) == original_identity(path)


@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('has_item', [False, True])
def test_archive_final_ack(tmp_path, monkeypatch, stop, has_item):
    path, item = pcm(tmp_path)
    item['filename'] = 'state/studio/inputs/' + item['sha256'] + '.audio'
    raw = b'queue-fixture'
    queue_path = tmp_path / 'queue.json'
    queue_path.write_bytes(raw)
    declaration = dict(filename=legacy.NAME, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    state = {'stop': False}

    def decode(_raw):
        if not has_item:
            state['stop'] = stop
        return {'items': [item] if has_item else []}

    def verify(*args, **kwargs):
        state['stop'] = stop

    monkeypatch.setattr(legacy, 'decode_queue', decode)
    monkeypatch.setattr(legacy, 'verify_pcm', verify)
    entries = [declaration, item] if has_item else [declaration]
    def run():
        return legacy.validate_historical(entries, lambda name: queue_path if name == legacy.NAME else path,
                                          cancelled=lambda: state['stop'])
    if stop:
        with pytest.raises(InterruptedError):
            run()
    else:
        assert run() == frozenset([item['filename']] if has_item else [])


@pytest.mark.parametrize('stop', [False, True])
@pytest.mark.parametrize('mode', ['absent', 'empty', 'present'])
def test_provenance_final_ack(tmp_path, monkeypatch, stop, mode):
    path, item = pcm(tmp_path)
    state = {'stop': False}
    provenance = tmp_path / legacy.PROVENANCE_NAME
    if mode != 'absent':
        provenance.write_bytes(b'{}')

    def present(_path):
        if mode == 'absent':
            state['stop'] = stop
        return mode != 'absent'

    def validate(*args):
        if mode == 'empty':
            state['stop'] = stop
        return {'items': [item] if mode == 'present' else []}

    def verify(*args, **kwargs):
        state['stop'] = stop

    monkeypatch.setattr(legacy, 'optional_present', present)
    monkeypatch.setattr(legacy, '_decode', lambda *args: {})
    monkeypatch.setattr(legacy, 'validate_provenance', validate)
    monkeypatch.setattr(legacy, 'verify_pcm', verify)
    def run():
        return legacy.provenance_assets(tmp_path, 'a' * 32, cancelled=lambda: state['stop'])
    if stop:
        with pytest.raises(InterruptedError):
            run()
    else:
        expected = {} if mode == 'absent' else {legacy.PROVENANCE_NAME: provenance}
        if mode == 'present':
            name = 'assets/' + item['sha256'] + '.wav'
            expected[name] = tmp_path / name
        assert run() == expected


@pytest.mark.parametrize('point', ['first-block', 'final-check'])
@pytest.mark.parametrize('error_kind', ['runtime', 'cancelled'])
def test_pcm_replay_preserves_observer_exception(tmp_path, monkeypatch, point, error_kind):
    from contextlib import contextmanager
    from carr_library.audio.jobs import RenderCancelled
    path, item = pcm(tmp_path)
    original_reader = legacy.verified_reader
    original = path.read_bytes()
    error = (RuntimeError('observer failure') if error_kind == 'runtime'
             else RenderCancelled('observer cancelled'))
    opened, active, checks = 0, False, 0

    @contextmanager
    def reader(*args, **kwargs):
        nonlocal opened, active
        opened += 1
        replay = opened == 3  # initial PCM, first identity, replay PCM
        with original_reader(*args, **kwargs) as stream:
            active = replay
            try:
                yield stream
            finally:
                active = False

    def cancelled():
        nonlocal checks
        if active:
            checks += 1
            if checks == (1 if point == 'first-block' else 2):
                raise error
        return False

    with monkeypatch.context() as patch:
        patch.setattr(legacy, 'verified_reader', reader)
        with pytest.raises(type(error)) as caught:
            legacy.verify_pcm(path, item, cancelled=cancelled)
        assert caught.value is error
        assert opened == 3 and not active
    assert path.read_bytes() == original
    assert legacy.verify_pcm(path, item) == legacy.native_identity(path)


@pytest.mark.parametrize('reader_number', [1, 3])
def test_pcm_stop_after_reader_settlement_prevents_another_open(tmp_path, monkeypatch, reader_number):
    from contextlib import contextmanager
    path, item = pcm(tmp_path)
    original_reader = legacy.verified_reader
    original = path.read_bytes()
    opened, stopped = 0, False

    @contextmanager
    def reader(*args, **kwargs):
        nonlocal opened, stopped
        opened += 1
        number = opened
        with original_reader(*args, **kwargs) as stream:
            yield stream
        if number == reader_number:
            stopped = True

    with monkeypatch.context() as patch:
        patch.setattr(legacy, 'verified_reader', reader)
        with pytest.raises(InterruptedError):
            legacy.verify_pcm(path, item, cancelled=lambda: stopped)
        assert opened == reader_number
    assert path.read_bytes() == original
    assert legacy.verify_pcm(path, item) == legacy.native_identity(path)


@pytest.mark.parametrize('identity_number', [1, 2])
@pytest.mark.parametrize('stop', [False, True])
def test_pcm_stop_precedes_identity_conflict_after_successful_observation(tmp_path, monkeypatch,
                                                                       identity_number, stop):
    path, item = pcm(tmp_path)
    original_identity = legacy.native_identity
    original = path.read_bytes()
    observations, stopped = 0, False

    def identity(value):
        nonlocal observations, stopped
        result = original_identity(value)
        observations += 1
        if observations == identity_number:
            stopped = stop
            return result + ('different',)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(legacy, 'native_identity', identity)
        with pytest.raises(InterruptedError if stop else ValueError):
            legacy.verify_pcm(path, item, cancelled=lambda: stopped)
        assert observations == identity_number
    assert path.read_bytes() == original
    assert legacy.verify_pcm(path, item) == original_identity(path)


def test_pcm_replay_native_reader_conflict_still_reports_changed_recording(tmp_path, monkeypatch):
    from contextlib import contextmanager
    path, item = pcm(tmp_path)
    original_reader = legacy.verified_reader
    original = path.read_bytes()
    error = RuntimeError('native reader identity conflict')
    opened = 0

    @contextmanager
    def reader(*args, **kwargs):
        nonlocal opened
        opened += 1
        if opened == 3:
            raise error
        with original_reader(*args, **kwargs) as stream:
            yield stream

    with monkeypatch.context() as patch:
        patch.setattr(legacy, 'verified_reader', reader)
        with pytest.raises(ValueError, match='changed before verification') as caught:
            legacy.verify_pcm(path, item)
        assert caught.value.__cause__ is error
    assert path.read_bytes() == original
    assert legacy.verify_pcm(path, item) == legacy.native_identity(path)
