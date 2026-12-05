"""Exercise the actual render reuse and quarantine boundary with synthetic speech."""
from pathlib import Path

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_production import FFMPEG, ToneEngine


@pytest.fixture
def retained(tmp_path):
    if not FFMPEG.is_file():
        pytest.skip('Requires installed local FFmpeg')
    plan = production.parse_script('[output format=wav sample_rate=8000 stems=true]\nAlice: One.')
    engine = ToneEngine()
    result = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    directory = Path(result['manifest']).parent
    assert directory.is_dir()
    assert engine.calls
    return plan, engine, directory, result


def inventory(directory):
    return {path.name: path.read_bytes() for path in directory.iterdir()}


def corrupt_master(directory):
    path = directory / 'master.wav'
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))


@pytest.mark.parametrize('boundary', ['receipt', 'master-hash', 'verified-return', 'quarantine-admission'])
def test_stop_preserves_retained_render_before_quarantine(tmp_path, retained, monkeypatch, boundary):
    plan, engine, directory, _ = retained
    corrupt_master(directory)
    before = inventory(directory)
    journal = tmp_path / 'render-journal.json'
    journal_before = journal.read_bytes()
    calls_before = list(engine.calls)
    stopped = False

    original_read = production._read_json
    original_hash = production.sha256_file
    original_verify = production._verified_output
    original_directory = production.checked_directory

    def read(path, *args, **kwargs):
        nonlocal stopped
        value = original_read(path, *args, **kwargs)
        if boundary == 'receipt' and Path(path) == directory / 'complete.json':
            stopped = True
        return value

    def hash_file(path, **kwargs):
        nonlocal stopped
        value = original_hash(path, **kwargs)
        if boundary == 'master-hash' and Path(path) == directory / 'master.wav':
            stopped = True
        return value

    def verify(path, *args, **kwargs):
        nonlocal stopped
        value = original_verify(path, *args, **kwargs)
        if boundary == 'verified-return' and Path(path) == directory:
            assert value is None
            stopped = True
        return value

    def checked(path, *args, **kwargs):
        nonlocal stopped
        value = original_directory(path, *args, **kwargs)
        if boundary == 'quarantine-admission' and Path(path) == tmp_path / 'quarantine':
            stopped = True
        return value

    monkeypatch.setattr(production, '_read_json', read)
    monkeypatch.setattr(production, 'sha256_file', hash_file)
    monkeypatch.setattr(production, '_verified_output', verify)
    monkeypatch.setattr(production, 'checked_directory', checked)
    with pytest.raises(RenderCancelled):
        production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG,
                                  cancelled=lambda: stopped)
    assert stopped, 'The intended cancellation boundary was not reached'
    assert directory.is_dir() and inventory(directory) == before
    assert journal.read_bytes() == journal_before
    assert engine.calls == calls_before
    quarantine = tmp_path / 'quarantine'
    assert not quarantine.exists() or not list(quarantine.iterdir())


def test_uncancelled_invalid_render_is_quarantined_then_rebuilt(tmp_path, retained):
    plan, engine, directory, result = retained
    original = inventory(directory)
    corrupt_master(directory)
    corrupted = inventory(directory)
    assert corrupted != original
    rebuilt = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    assert rebuilt['manifest'] == result['manifest']
    moved = list((tmp_path / 'quarantine').iterdir())
    assert len(moved) == 1 and inventory(moved[0]) == corrupted
    assert (directory / 'master.wav').read_bytes() == original['master.wav']
    assert production._verified_output(directory, rebuilt['run_key'], lambda: False, plan=plan) is not None


def test_uncancelled_valid_render_is_reused_without_synthesis_or_quarantine(tmp_path, retained):
    plan, engine, directory, result = retained
    original = inventory(directory)
    calls = list(engine.calls)
    reused = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    assert reused['manifest'] == result['manifest']
    assert inventory(directory) == original and engine.calls == calls
    assert not (tmp_path / 'quarantine').exists()
