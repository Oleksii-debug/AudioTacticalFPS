"""Checkpoint identity must bind the entire persisted settings and schema."""
import hashlib
import json
from pathlib import Path

import pytest

from carr_library.audio.music import render_music
from carr_library.audio.runtime import resolve_ffmpeg


@pytest.fixture
def ffmpeg():
    binary = resolve_ffmpeg()
    if not binary:
        pytest.skip('Actual local music tests require FFmpeg.')
    return Path(binary).resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stopped_score(tmp_path, ffmpeg):
    target = tmp_path / 'Музика.wav'
    options = dict(duration=10, sample_rate=8000, tempo=120, seed=13, ffmpeg=ffmpeg)
    def stop(message):
        raise InterruptedError('Controlled interruption')
    with pytest.raises(InterruptedError):
        render_music(target, **options, on_status=stop)
    work = target.with_name(target.stem + '.music-work')
    state = work / 'state.json'
    chunk = work / 'part-00000000.wav'
    assert len(json.loads(state.read_text())['chunks']) == 1
    assert not target.exists()
    return target, options, state, chunk


@pytest.mark.parametrize('mutation', ['schema-missing', 'schema-bool', 'schema-float', 'schema-future',
                                    'settings-missing', 'settings-list', 'settings-gain', 'settings-seed-bool'])
def test_invalid_persisted_checkpoint_identity_fails_before_reuse(tmp_path, ffmpeg, mutation):
    target, options, state, chunk = stopped_score(tmp_path, ffmpeg)
    record = json.loads(state.read_text())
    if mutation == 'schema-missing':
        record.pop('schema_version')
    elif mutation.startswith('schema-'):
        record['schema_version'] = {'schema-bool': True, 'schema-float': 1.0, 'schema-future': 2}[mutation]
    elif mutation == 'settings-missing':
        record.pop('settings')
    elif mutation == 'settings-list':
        record['settings'] = []
    elif mutation == 'settings-gain':
        record['settings']['gain'] = .99
    else:
        record['settings']['seed'] = True
    # Keep the original claimed hash: a copied digest is not a settings proof.
    state.write_text(json.dumps(record), encoding='utf-8')
    previous = state.read_bytes(), digest(chunk), chunk.stat().st_mtime_ns
    with pytest.raises(ValueError, match='another score'):
        render_music(target, **options)
    assert previous == (state.read_bytes(), digest(chunk), chunk.stat().st_mtime_ns)
    assert not target.exists()


def test_valid_checkpoint_settings_survive_reordering(tmp_path, ffmpeg):
    target, options, state, chunk = stopped_score(tmp_path, ffmpeg)
    record = json.loads(state.read_text())
    record['settings'] = dict(reversed(list(record['settings'].items())))
    state.write_text(json.dumps(record, indent=2), encoding='utf-8')
    previous = digest(chunk), chunk.stat().st_mtime_ns
    result = render_music(target, **options)
    assert result['provenance']['reused_chunks'] == 1
    assert previous == (digest(chunk), chunk.stat().st_mtime_ns)
    assert result['frames'] == 80000
