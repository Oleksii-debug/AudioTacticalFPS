"""Stop OpenVoice reference selection before any further path I/O or native dispatch."""

import pytest
from carr_library.audio import kx47_voice_profile as adapter


@pytest.mark.parametrize('operation', ['enroll', 'transfer'])
@pytest.mark.parametrize('stop_after', [0, 1, 2])
def test_cancelled_selection_does_not_dispatch(tmp_path, monkeypatch, operation, stop_after):
    calls = []
    paths = [tmp_path / 'one.wav', tmp_path / ('two.wav' if operation == 'enroll' else 'two.npz')]
    for path in paths:
        path.write_bytes(b'synthetic selection')
    original = adapter.local_path

    def resolve(path):
        calls.append(path)
        return original(path)

    def cancelled():
        return len(calls) >= stop_after

    def dispatch(*args, **kwargs):
        pytest.fail('Cancelled operation reached runtime dispatch')

    monkeypatch.setattr(adapter, 'local_path', resolve)
    monkeypatch.setattr(adapter, '_run', dispatch)
    output = tmp_path / ('out.npz' if operation == 'enroll' else 'out.wav')
    with pytest.raises(InterruptedError):
        if operation == 'enroll':
            adapter.create_voice_profile(tmp_path, paths, output, cancelled=cancelled)
        else:
            adapter.transfer_voice_profile(tmp_path, *paths, output, cancelled=cancelled)
    assert calls == paths[:stop_after]
    assert not output.exists()


@pytest.mark.parametrize('count', [1, 2, 8])
def test_valid_reference_selection_preserves_order_and_options(tmp_path, monkeypatch, count):
    paths = [tmp_path / f'{i}.wav' for i in range(count)]
    for path in paths:
        path.write_bytes(b'synthetic selection')
    output = tmp_path / 'out.npz'
    runtime = {'synthetic': 'identity'}
    cancelled = lambda: False
    progress = lambda message: None
    calls = []

    def dispatch(*args, **kwargs):
        calls.append((args, kwargs))
        return 'sentinel'

    monkeypatch.setattr(adapter, '_run', dispatch)
    assert adapter.create_voice_profile(tmp_path, paths, output, cancelled=cancelled,
                                        progress=progress, expected_runtime=runtime) == 'sentinel'
    assert calls == [((tmp_path, paths, output), dict(action='enroll', python=None,
                     cancelled=cancelled, progress=progress, expected_runtime=runtime))]


@pytest.mark.parametrize('case', ['empty', 'too-many', 'duplicate', 'wrong-suffix'])
def test_invalid_reference_selection_never_dispatches(tmp_path, monkeypatch, case):
    paths = [tmp_path / f'{i}.wav' for i in range(9)]
    for path in paths:
        path.write_bytes(b'synthetic selection')
    wrong = tmp_path / 'not-a-wave.txt'
    wrong.write_text('synthetic')
    selected = {'empty': [], 'too-many': paths, 'duplicate': [paths[0], paths[0]],
                'wrong-suffix': [wrong]}[case]
    monkeypatch.setattr(adapter, '_run', lambda *a, **k: pytest.fail('Invalid input dispatched'))
    with pytest.raises(ValueError):
        adapter.create_voice_profile(tmp_path, selected, tmp_path / 'out.npz')


def test_transfer_preserves_exact_expected_profile_digest(tmp_path, monkeypatch):
    recording, profile = tmp_path / 'a.wav', tmp_path / 'a.npz'
    for path in (recording, profile):
        path.write_bytes(b'synthetic selection')
    output = tmp_path / 'out.wav'
    expected = 'a' * 64
    seen = []

    def dispatch(*args, **kwargs):
        seen.append((args, kwargs))
        return 'sentinel'

    monkeypatch.setattr(adapter, '_run', dispatch)
    assert adapter.transfer_voice_profile(tmp_path, recording, profile, output,
                                          expected_profile_sha256=expected) == 'sentinel'
    assert seen[0][0] == (tmp_path, (recording, profile), output)
    assert seen[0][1]['expected_profile_sha256'] == expected
    assert seen[0][1]['action'] == 'transfer'


@pytest.mark.parametrize('operation', ['enroll', 'transfer'])
def test_already_cancelled_missing_input_reports_cancellation(tmp_path, operation):
    with pytest.raises(InterruptedError):
        if operation == 'enroll':
            adapter.create_voice_profile(tmp_path, [tmp_path / 'missing.wav'], tmp_path / 'out.npz',
                                         cancelled=lambda: True)
        else:
            adapter.transfer_voice_profile(tmp_path, tmp_path / 'missing.wav', tmp_path / 'missing.npz',
                                           tmp_path / 'out.wav', cancelled=lambda: True)
