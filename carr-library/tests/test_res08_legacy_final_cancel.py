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
