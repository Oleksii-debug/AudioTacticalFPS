"""Exercise the final retained-asset boundary using real synthetic PCM files."""
from hashlib import sha256
import os
import wave

import pytest
from carr_library.audio import clips, jobs


@pytest.fixture(params=[8000, 48000])
def sample(tmp_path, request):
    root = tmp_path / 'project'
    root.mkdir()
    source = tmp_path / 'source.wav'
    with wave.open(str(source), 'wb') as out:
        out.setparams((2, 2, request.param, 257, 'NONE', 'not compressed'))
        out.writeframes(b'\x11\x01\x22\x02' * 257)
    original = source.read_bytes()
    digest = sha256(original).hexdigest()
    return root, source, original, digest, request.param


def retain(sample, cancelled=lambda: False):
    root, source, _, digest, _ = sample
    with jobs.project_lock(root):
        return clips._retain_pcm_asset(source, root, cancelled=cancelled,
            expected_sha256=digest, disk_budget_bytes=1024**3)


def seed(sample, reused):
    root, source, original, digest, _ = sample
    target = root / 'assets' / (digest + '.wav')
    if reused:
        target.parent.mkdir()
        target.write_bytes(original)
    return target


@pytest.mark.parametrize('reused', [False, True])
@pytest.mark.parametrize('which', ['source', 'target'])
@pytest.mark.parametrize('mutation', ['replace', 'rewrite-restored-mtime'])
def test_flush_does_not_acknowledge_mutation(sample, monkeypatch, reused, which, mutation):
    root, source, original, _, _ = sample
    target = seed(sample, reused)
    victim = source if which == 'source' else target
    attempted = []
    sync = clips._sync_directory
    def mutate(path):
        sync(path)
        assert path == target.parent
        attempted.append(True)
        changed = original[:-2] + b'\x00\x00'
        before = victim.stat()
        if mutation == 'replace':
            stage = root / 'replacement.wav'
            stage.write_bytes(changed)
            os.replace(stage, victim)
        else:
            victim.write_bytes(changed)
            os.utime(victim, ns=(before.st_atime_ns, before.st_mtime_ns))
    monkeypatch.setattr(clips, '_sync_directory', mutate)
    with pytest.raises((RuntimeError, PermissionError)) as caught:
        retain(sample)
    assert attempted
    if isinstance(caught.value, PermissionError):
        assert os.name == 'nt' and victim.read_bytes() == original
    else:
        assert 'changed' in str(caught.value).lower()
        assert victim.read_bytes() != original
    assert (target if which == 'source' else source).read_bytes() == original


@pytest.mark.parametrize('reused', [False, True])
def test_cancel_after_final_directory_sync(sample, monkeypatch, reused):
    _, source, original, _, _ = sample
    target = seed(sample, reused)
    stopped = []
    sync = clips._sync_directory
    def stop(path):
        sync(path)
        stopped.append(True)
    monkeypatch.setattr(clips, '_sync_directory', stop)
    with pytest.raises(jobs.RenderCancelled):
        retain(sample, cancelled=lambda: bool(stopped))
    assert stopped and source.read_bytes() == target.read_bytes() == original
    # The independent durable copy is reusable on retry, not a published edit.
    monkeypatch.setattr(clips, '_sync_directory', sync)
    assert retain(sample)[0] == target.name


@pytest.mark.parametrize('reused', [False, True])
def test_success_preserves_independent_pcm(sample, reused):
    _, source, original, digest, rate = sample
    target = seed(sample, reused)
    name, info = retain(sample)
    assert name == digest + '.wav'
    assert (info.frames, info.rate, info.channels) == (257, rate, 2)
    assert source.read_bytes() == target.read_bytes() == original
    assert target.stat().st_nlink == 1
    assert not os.path.samefile(source, target)


@pytest.mark.parametrize('reused', [False, True])
def test_geometry_validation_precedes_retention(sample, reused):
    root, source, original, digest, rate = sample
    target = seed(sample, reused)
    seen = []
    def invalid(info):
        seen.append((info.frames, info.rate, info.channels))
        raise ValueError('invalid selection')
    with jobs.project_lock(root), pytest.raises(ValueError, match='invalid selection'):
        clips._retain_pcm_asset(source, root, cancelled=lambda: False,
            expected_sha256=digest, disk_budget_bytes=1024**3, validate_pcm=invalid)
    assert seen == [(257, rate, 2)]
    assert target.exists() == reused
    assert source.read_bytes() == original


def test_wrong_retained_content_refused(sample):
    _, source, original, _, _ = sample
    target = seed(sample, True)
    changed = original[:-2] + b'\x00\x00'
    target.write_bytes(changed)
    with pytest.raises(ValueError, match='different or aliased'):
        retain(sample)
    assert source.read_bytes() == original and target.read_bytes() == changed
