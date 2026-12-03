"""A revoked reading library must not receive a late cursor checkpoint."""
from hashlib import sha256
from pathlib import Path
import stat

import pytest

from carr_library.audio import jobs
from carr_library.reader import publication_state as state
from carr_library.reader.media_overlay import PreparedOverlay


def publication(tmp_path, kind='epub'):
    return PreparedOverlay('Synthetic cursor', kind, sha256(kind.encode()).hexdigest(), {},
        ({'id': 'chapter', 'title': 'Chapter', 'first_interval': 0},),
        ({'id': 'line', 'chapter': 'chapter', 'start': 0.0, 'text': 'Те́кст / text'},),
        tmp_path / 'not-retained-audio.wav', (), '0' * 64, 10.0, 8000, 80000, None)


@pytest.mark.parametrize('kind', ['epub', 'daisy'])
@pytest.mark.parametrize('phase', ['encode', 'stage', 'fsync', 'final_identity'])
def test_guard_revoked_at_checkpoint_boundaries(tmp_path, monkeypatch, kind, phase):
    doc = publication(tmp_path, kind)
    store = state.PublicationPositions(tmp_path)
    store.remember(doc, 1.25)
    before = store.path.read_bytes()
    revoked = False
    staged = []
    real_encode = jobs._json_bytes
    real_mkstemp = jobs.tempfile.mkstemp
    real_fsync = jobs.os.fsync
    real_regular = jobs.regular_file
    real_replace = jobs.replace_json_file
    replacing = False
    target_checks = 0

    def guard():
        if revoked:
            raise PermissionError('Reader library was revoked.')

    def encode(value):
        nonlocal revoked
        result = real_encode(value)
        if phase == 'encode' and value.get('schema') == 'carr-publication-reading/1':
            revoked = True
        return result

    def create(*args, **kwargs):
        nonlocal revoked
        result = real_mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == '.checkpoint-':
            staged.append(Path(result[1]))
            if phase == 'stage':
                revoked = True
        return result

    def sync(fd):
        nonlocal revoked
        real_fsync(fd)
        if phase == 'fsync' and staged and stat.S_ISREG(jobs.os.fstat(fd).st_mode):
            revoked = True

    def replace(*args, **kwargs):
        nonlocal replacing
        replacing = True
        try:
            return real_replace(*args, **kwargs)
        finally:
            replacing = False

    def regular(path):
        nonlocal revoked, target_checks
        result = real_regular(path)
        if replacing and Path(path) == store.path:
            target_checks += 1
            if phase == 'final_identity' and target_checks == 2:
                revoked = True
        return result

    monkeypatch.setattr(jobs, '_json_bytes', encode)
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', create)
    monkeypatch.setattr(jobs.os, 'fsync', sync)
    monkeypatch.setattr(jobs, 'regular_file', regular)
    monkeypatch.setattr(jobs, 'replace_json_file', replace)
    with pytest.raises(PermissionError, match='revoked'):
        store.remember(doc, 8.5, guard=guard)
    assert revoked
    assert store.path.read_bytes() == before and store.load(doc) == 1.25
    assert not list(tmp_path.glob('.checkpoint-*'))
    if phase == 'encode':
        assert staged == []


def test_guard_after_read_prevents_aggregate_validation(tmp_path, monkeypatch):
    store = state.PublicationPositions(tmp_path)
    doc = publication(tmp_path)
    store.remember(doc, 1)
    before = store.path.read_bytes()
    revoked = False
    validation_after_revocation = []
    real_read = store._read
    real_decode = state.decode_positions

    def read():
        nonlocal revoked
        result = real_read()
        revoked = True
        return result

    def decode(raw):
        if revoked:
            validation_after_revocation.append(raw)
        return real_decode(raw)

    def guard():
        if revoked:
            raise PermissionError('Reader library was revoked.')

    monkeypatch.setattr(store, '_read', read)
    monkeypatch.setattr(state, 'decode_positions', decode)
    with pytest.raises(PermissionError, match='revoked'):
        store.remember(doc, 5, guard=guard)
    assert validation_after_revocation == []
    assert store.path.read_bytes() == before


@pytest.mark.parametrize('guard', [None, False, 'invalid'])
def test_invalid_guard_is_rejected_before_writer(tmp_path, monkeypatch, guard):
    store = state.PublicationPositions(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail('A malformed guard must not acquire the writer.')

    monkeypatch.setattr(state, 'exclusive_writer', forbidden)
    with pytest.raises(ValueError, match='guard'):
        store.remember(publication(tmp_path), 2, guard=guard)
    assert not store.path.exists()


def test_revoked_after_successful_replace_is_not_false_failure(tmp_path, monkeypatch):
    store = state.PublicationPositions(tmp_path)
    doc = publication(tmp_path)
    revoked = False
    real_replace = jobs.replace_json_file

    def replace(*args, **kwargs):
        nonlocal revoked
        result = real_replace(*args, **kwargs)
        revoked = True
        return result

    def guard():
        if revoked:
            raise PermissionError('Reader library was revoked after commit.')

    monkeypatch.setattr(jobs, 'replace_json_file', replace)
    assert store.remember(doc, 7.25, guard=guard)['position'] == 7.25
    assert revoked and store.load(doc) == 7.25
    assert not list(tmp_path.glob('.checkpoint-*'))


def test_existing_unguarded_atomic_json_contract(tmp_path):
    target = tmp_path / 'legacy.json'
    jobs.atomic_json(target, {'text': 'Те́кст'})
    jobs.atomic_json(target, {'text': 'English'})
    assert jobs.read_json(target) == {'text': 'English'}
    assert not list(tmp_path.glob('.checkpoint-*'))
