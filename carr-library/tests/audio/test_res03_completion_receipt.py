"""RES-03: completion receipts must describe the full mandatory output."""
import hashlib
import json
import wave

import pytest

from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import _verified_output, parse_script


PLAN = parse_script('[output format=mp3 sample_rate=8000 stems=true]\n# First\nOne.\n# Second\nTwo.')


def _verify(root, cancelled=lambda: False, plan=PLAN):
    return _verified_output(root, 'key', cancelled, plan=plan)


@pytest.fixture
def receipt(tmp_path):
    names = ['master.mp3', 'master.wav', 'timeline.json', 'subtitles.srt',
             'chapters.ffmeta', 'chapter-000001.wav', 'chapter-000002.wav', 'stem-001.wav']
    records = []
    for name in names:
        path = tmp_path / name
        if path.suffix == '.wav':
            frames = 4000 if name.startswith('chapter-') else 8000
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((2, 2, 8000, 0, 'NONE', 'not compressed'))
                stream.writeframes(b'\x00\x00\x01\x00' * frames)
        else:
            path.write_bytes(name.encode())
        records.append({'name': name, 'size': path.stat().st_size,
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    result = dict(schema_version=1, status='complete', run_key='key',
                  frames=8000, sample_rate=8000, duration_seconds=1.0,
                  output_name='master.mp3', stem_names=['stem-001.wav'], files=records)
    # Synthetic receipt fields bind to the exact fixture bytes. This test checks
    # receipt integrity; it does not claim a measured audio signal.
    # Undefined level/peak still require finite nonnegative LRA (silent input: 0.0).
    result['measurement_artifact'] = 'master.wav'
    result['encoded_measurements'] = {
        'artifact': 'master.mp3', 'format': 'mp3', 'sha256': records[0]['sha256'],
        'integrated_lufs': None, 'true_peak_dbfs': None, 'loudness_range_lu': 0.0,
        'status': 'unmeasurable', 'true_peak_over_full_scale': None,
        'measurement': 'FFmpeg loudnorm decoded input measurements',
    }
    result['encoded_peak_guard'] = {
        'attempts': 1, 'gain_db': 0.0, 'initial_true_peak_dbfs': None, 'status': 'unknown',
    }
    return tmp_path, result


def write(root, data):
    (root / 'complete.json').write_text(json.dumps(data), encoding='utf-8')


@pytest.mark.parametrize('name', ['master.wav', 'timeline.json', 'chapters.ffmeta',
                                  'chapter-000001.wav', 'chapter-000002.wav'])
def test_missing_required(receipt, name):
    root, data = receipt
    data['files'] = [r for r in data['files'] if r['name'] != name]
    (root / name).unlink()
    write(root, data)
    assert _verify(root) is None


@pytest.mark.parametrize('field,value', [
    ('schema_version', True), ('output_name', 'master.wav'), ('frames', True),
    ('duration_seconds', None), ('duration_seconds', True), ('duration_seconds', 2),
    ('sample_rate', 16000), ('stem_names', []),
    ('stem_names', ['stem-001.wav', 'stem-001.wav']),
])
def test_invalid_field(receipt, field, value):
    root, data = receipt
    data[field] = value
    write(root, data)
    assert _verify(root) is None


def test_top_level_list(receipt):
    root, _ = receipt
    write(root, [])
    assert _verify(root) is None


def test_bool_size(receipt):
    root, data = receipt
    path = root / 'master.mp3'
    path.write_bytes(b'x')
    data['files'][0].update(size=True, sha256=hashlib.sha256(b'x').hexdigest())
    write(root, data)
    assert _verify(root) is None


def test_valid(receipt):
    root, data = receipt
    write(root, data)
    assert _verify(root) == data


def test_cancel(receipt):
    root, data = receipt
    write(root, data)
    with pytest.raises(RenderCancelled):
        _verify(root, lambda: True)


def test_corrupt(receipt):
    root, data = receipt
    write(root, data)
    (root / 'master.mp3').write_bytes(b'bad')
    assert _verify(root) is None


def test_valid_wav_no_stems(receipt):
    root, data = receipt
    data['output_name'] = 'master.wav'
    for field in ('measurement_artifact', 'encoded_measurements', 'encoded_peak_guard'):
        data.pop(field)
    data['stem_names'] = []
    data['files'] = [r for r in data['files'] if r['name'] not in ('master.mp3', 'stem-001.wav')]
    for name in ('master.mp3', 'stem-001.wav'):
        (root / name).unlink()
    write(root, data)
    plan = parse_script('[output format=wav sample_rate=8000 stems=false]\n# First\nOne.\n# Second\nTwo.')
    assert _verify(root, plan=plan) == data


def test_valid_silent_stem_enabled(receipt):
    root, data = receipt
    data['stem_names'] = []
    data['files'] = [r for r in data['files'] if r['name'] != 'stem-001.wav']
    (root / 'stem-001.wav').unlink()
    write(root, data)
    plan = parse_script('[output format=mp3 sample_rate=8000 stems=true]\n# First\n[pause 0.5]\n# Second\n[pause 0.5]')
    assert _verify(root, plan=plan) == data


@pytest.mark.parametrize('bad', [None, -1.0, True, float('nan'), float('inf'), '-inf'])
def test_invalid_encoded_loudness_range(receipt, bad):
    root, data = receipt
    data['encoded_measurements']['loudness_range_lu'] = bad
    write(root, data)
    assert _verify(root) is None


# A new production must bind its PCM measurements to the exact published bytes.
# Old, unversioned receipts remain readable, but a present digest is mandatory
# evidence and may not disagree with the independently verified master record.
@pytest.mark.parametrize('damage', ['none', 'digest', 'artifact', 'type'])
def test_retained_pcm_measurement_digest(receipt, damage):
    root, data = receipt
    _bind_pcm_measurement(data)
    if damage == 'digest':
        data['measurement_sha256'] = '0' * 64
    elif damage == 'artifact':
        data['measurement_artifact'] = 'master.mp3'
    elif damage == 'type':
        data['measurement_sha256'] = True
    write(root, data)
    assert _verify(root) == (data if damage == 'none' else None)


def _fake_loudness(path, **kwargs):
    return {'integrated_lufs': -18.0, 'true_peak_dbfs': -1.0,
            'loudness_range_lu': 0.0, 'measurement': 'synthetic meter fixture'}


def _change_master(path):
    import os
    before = path.stat()
    payload = path.read_bytes()
    path.write_bytes(payload[:-1] + bytes([payload[-1] ^ 1]))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))


def test_measure_pcm_master_and_match_collected_records(receipt, monkeypatch):
    from carr_library.audio import production
    root, _ = receipt
    master = root / 'master.wav'
    monkeypatch.setattr(production.audio, 'measure_loudness', _fake_loudness)
    measured, snapshot = production._measure_master_snapshot(
        master, ffmpeg=None, cancelled=lambda: False)
    assert measured['frames'] == 8000
    assert measured['peak'] == 1 / 32768
    assert measured['integrated_lufs'] == -18.0
    assert snapshot[3] == hashlib.sha256(master.read_bytes()).hexdigest()
    files, snapshots = production._collect_output_records(root, cancelled=lambda: False)
    production._require_measured_master(snapshot, snapshots)
    assert next(row['sha256'] for row in files if row['name'] == master.name) == snapshot[3]


def test_pcm_master_changed_between_meters_is_rejected(receipt, monkeypatch):
    from carr_library.audio import production
    root, _ = receipt
    master = root / 'master.wav'
    def replace_signal(path, **kwargs):
        _change_master(path)
        return _fake_loudness(path)
    monkeypatch.setattr(production.audio, 'measure_loudness', replace_signal)
    # Windows holds a read-only sharing lease throughout both meters. The
    # attempted write itself must fail there; POSIX detects changed identity.
    # Neither route may return a measurement receipt for modified bytes.
    import errno
    import sys
    if sys.platform == 'win32':
        original = master.read_bytes()
        with pytest.raises(PermissionError) as denied:
            production._measure_master_snapshot(master, ffmpeg=None, cancelled=lambda: False)
        assert denied.value.errno == errno.EACCES
        assert master.read_bytes() == original
        # The failure must release the lease, not merely leave a locked file.
        _change_master(master)
        assert master.read_bytes() != original
    else:
        with pytest.raises(RuntimeError, match='changed'):
            production._measure_master_snapshot(master, ffmpeg=None, cancelled=lambda: False)


def test_pcm_master_changed_after_meters_is_rejected(receipt, monkeypatch):
    from carr_library.audio import production
    root, _ = receipt
    master = root / 'master.wav'
    monkeypatch.setattr(production.audio, 'measure_loudness', _fake_loudness)
    _, snapshot = production._measure_master_snapshot(master, ffmpeg=None, cancelled=lambda: False)
    _change_master(master)
    _, snapshots = production._collect_output_records(root, cancelled=lambda: False)
    with pytest.raises(RuntimeError, match='PCM master changed'):
        production._require_measured_master(snapshot, snapshots)


def test_stop_after_pcm_peak_prevents_loudness(receipt, monkeypatch):
    from carr_library.audio import production
    root, _ = receipt
    master = root / 'master.wav'
    stopped = []
    actual = production.audio.measure_peak
    def peak(path, **kwargs):
        report = actual(path, **kwargs)
        stopped.append(True)
        return report
    def forbidden(*args, **kwargs):
        pytest.fail('Loudness must not run after Stop')
    monkeypatch.setattr(production.audio, 'measure_peak', peak)
    monkeypatch.setattr(production.audio, 'measure_loudness', forbidden)
    with pytest.raises(RenderCancelled):
        production._measure_master_snapshot(master, ffmpeg=None, cancelled=lambda: bool(stopped))


def _bind_pcm_measurement(data):
    data['measurement_sha256'] = next(
        row['sha256'] for row in data['files'] if row['name'] == 'master.wav')
    data['measurements'] = {
        'peak': 1 / 32768, 'clipped': False, 'frames': data['frames'],
        'sample_rate': data['sample_rate'], 'channels': 2,
        'duration_seconds': data['duration_seconds'],
        'integrated_lufs': -18.0, 'true_peak_dbfs': -1.0,
        'loudness_range_lu': 0.0, 'measurement': 'FFmpeg loudnorm input measurements',
    }


@pytest.mark.parametrize('field,value', [
    ('frames', 7999), ('frames', 8000.0), ('sample_rate', 16000),
    ('sample_rate', 8000.0), ('channels', 1), ('channels', 2.0),
    ('duration_seconds', True), ('duration_seconds', 2.0),
    ('peak', True), ('peak', -1.0), ('peak', 2.0), ('peak', 0.1),
    ('peak', float('nan')), ('peak', float('inf')), ('peak', 10**400),
    ('clipped', 0), ('clipped', True),
    ('integrated_lufs', True), ('integrated_lufs', '-18'),
    ('integrated_lufs', float('inf')), ('true_peak_dbfs', False),
    ('true_peak_dbfs', float('nan')), ('loudness_range_lu', None),
    ('loudness_range_lu', -1), ('loudness_range_lu', float('inf')),
    ('measurement', 'invented measurement'),
    ('measurement', 'FFmpeg loudnorm input measurements; true peak only uses zero padding to one second'),
])
def test_hash_bound_pcm_measurement_rejects_bad_fields(receipt, field, value):
    root, data = receipt
    _bind_pcm_measurement(data)
    data['measurements'][field] = value
    write(root, data)
    assert _verify(root) is None


@pytest.mark.parametrize('field', [
    'peak', 'clipped', 'frames', 'sample_rate', 'channels', 'duration_seconds',
    'integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu', 'measurement',
])
def test_hash_bound_pcm_measurement_rejects_missing_fields(receipt, field):
    root, data = receipt
    _bind_pcm_measurement(data)
    del data['measurements'][field]
    write(root, data)
    assert _verify(root) is None


@pytest.mark.parametrize('value', [None, [], 'report', True])
def test_hash_bound_pcm_measurement_rejects_invalid_report(receipt, value):
    root, data = receipt
    _bind_pcm_measurement(data)
    data['measurements'] = value
    write(root, data)
    assert _verify(root) is None


def test_hash_bound_pcm_measurement_rejects_missing_report(receipt):
    root, data = receipt
    _bind_pcm_measurement(data)
    del data['measurements']
    write(root, data)
    assert _verify(root) is None


def test_hash_bound_pcm_measurement_rejects_clipped_master(receipt):
    root, data = receipt
    _bind_pcm_measurement(data)
    data['measurements'].update(peak=32767 / 32768, clipped=True)
    write(root, data)
    assert _verify(root) is None


def test_hash_bound_pcm_measurement_allows_undefined_level(receipt):
    root, data = receipt
    _bind_pcm_measurement(data)
    data['measurements'].update(integrated_lufs=None, true_peak_dbfs=None)
    write(root, data)
    assert _verify(root) == data


def test_master_measurement_short_padding_contract():
    from carr_library.audio.production import _master_measurements_match
    report = {
        'frames': 16, 'sample_rate': 8000, 'channels': 2,
        'duration_seconds': 16 / 8000, 'peak': 1 / 32768, 'clipped': False,
        'integrated_lufs': None, 'true_peak_dbfs': -90.3, 'loudness_range_lu': 0.0,
        'measurement': 'FFmpeg loudnorm input measurements; true peak only uses zero padding to one second',
    }
    assert _master_measurements_match(report, 16, 8000)
    report['true_peak_dbfs'] = None
    assert not _master_measurements_match(report, 16, 8000)
