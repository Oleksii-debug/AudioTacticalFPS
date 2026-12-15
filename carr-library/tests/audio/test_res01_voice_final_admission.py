"""Synthetic PCM and named OpenVoice final-publication regressions."""
from hashlib import sha256
import os
import shutil
import struct
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio import kx47_named_voice as named
from carr_library.audio import kx47_voice_profile as profile
from carr_library.audio import jobs


def make_wav(path, channels=1, width=2, frames=17, *, truncate=False):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, width, 8000, frames, 'NONE', 'not compressed'))
        audio.writeframes(b'\x11' * frames * channels * width)
    if truncate:
        path.write_bytes(path.read_bytes()[:-1])
    return path


@pytest.mark.parametrize('channels,width', [(c,w) for c in (1,2) for w in (1,2,3,4)])
def test_exact_pcm(tmp_path, channels, width):
    path = make_wav(tmp_path / 'референс.wav', channels, width)
    profile._read_wav(path)


@pytest.mark.parametrize('channels,width', [(c,w) for c in (1,2) for w in (1,2,3,4) if c*w>1])
@pytest.mark.parametrize('present', [False, True])
def test_declared_partial_frame(tmp_path, channels, width, present):
    path = make_wav(tmp_path / 'неповний.wav', channels, width)
    data = bytearray(path.read_bytes())
    struct.pack_into('<I', data, 40, struct.unpack_from('<I', data, 40)[0] + 1)
    struct.pack_into('<I', data, 4, len(data) - 8 + 1)
    if present:
        data += b'x'
    path.write_bytes(data)
    with pytest.raises(ValueError, match='incomplete'):
        profile._read_wav(path)


@pytest.mark.parametrize('channels,width', [(1,1),(1,2),(1,3),(1,4),(2,2)])
def test_missing_final_frame(tmp_path, channels, width):
    path = make_wav(tmp_path / 'missing.wav', channels, width, truncate=True)
    with pytest.raises(ValueError):
        profile._read_wav(path)


@pytest.mark.parametrize('minimum,maximum', [(0.01,None),(0,0.001)])
def test_existing_duration_bounds(tmp_path, minimum, maximum):
    path = make_wav(tmp_path / 'duration.wav')
    with pytest.raises(ValueError):
        profile._read_wav(path, minimum=minimum, maximum=maximum)


@pytest.mark.parametrize('fault,volume', [(fault,volume) for volume in (1,.5)
    for fault in ('runtime','parent','width','truncated','early-cancel','none')] + [('gain',.5)])
def test_named_final_boundary(tmp_path, monkeypatch, fault, volume):
    parent = tmp_path / 'вихід'
    parent.mkdir()
    target = parent / 'voice.wav'
    manifest = SimpleNamespace(settings={'runtime':{'model':'original'}},
        files=[('profile.npz','x')], manifest_sha256='same')
    model_identity = {'model':'original'}
    calls=[]
    def cancelled(): return fault == 'early-cancel'
    def select(voice, cb):
        calls.append('select')
        return manifest, tmp_path, {'uk':('carrier','sha')}, tmp_path/'profile.npz'
    def carrier(*args):
        calls.append('carrier')
        return SimpleNamespace(id='carrier')
    def carrier_synthesize(text, path, **kwargs):
        calls.append('synthesize')
        make_wav(path)
    def transfer(toolkit, carrier_path, embedding, ready, **kwargs):
        calls.append('transfer')
        make_wav(ready,width=1 if fault=='width' else 2,truncate=fault=='truncated')
        receipt = {'sha256': sha256(ready.read_bytes()).hexdigest()}
        if fault == 'runtime': model_identity['model']='changed'
        if fault == 'parent':
            stage = ready.parent.name
            parent.rename(tmp_path/'moved')
            parent.mkdir()
            (parent/stage).mkdir()
            make_wav(parent/stage/'voice.wav')
        return receipt
    def gain(source, dest, vol, cb):
        if fault=='gain': make_wav(dest,truncate=True)
        else: shutil.copyfile(source,dest)
    def publish(source, output, *, cancelled, expected_stage_identity, expected_parent_identity):
        if cancelled(): raise InterruptedError('cancelled')
        assert expected_stage_identity == jobs._replacement_identity(jobs.regular_file(source))
        directory = output.parent.stat()
        assert expected_parent_identity == (directory.st_dev, directory.st_ino)
        jobs.publish_noreplace(source, output, cancelled=cancelled,
            expected_stage_identity=expected_stage_identity,
            expected_parent_identity=expected_parent_identity)
    monkeypatch.setattr(named,'transfer_voice_profile',transfer)
    monkeypatch.setattr(named,'_apply_pcm16_gain',gain)
    monkeypatch.setattr(named,'openvoice_transfer_identity',lambda *a,**k:model_identity)
    monkeypatch.setattr(named,'publish_noreplace',publish)
    monkeypatch.setattr(named,'_publish',publish,raising=False)
    # Exercise the actual adapter, including its initial runtime review.
    owner = object.__new__(named.NamedOpenVoiceEngine)
    owner.profile_id = 'fixture'
    registration = SimpleNamespace(enabled=True, engine=named.ENGINE, manifest_sha256=manifest.manifest_sha256)
    owner.store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=lambda _: registration))
    owner._selected = select
    owner._verified_carrier = carrier
    owner.carriers = SimpleNamespace(synthesize=carrier_synthesize)
    if fault=='none':
        assert owner.synthesize('Тест',target,voice='v',language='uk',volume=volume,cancelled=cancelled)==target
        assert target.is_file()
    else:
        with pytest.raises((ValueError,named.EngineUnavailable,InterruptedError)):
            owner.synthesize('Тест',target,voice='v',language='uk',volume=volume,cancelled=cancelled)
        assert not target.exists()
        if fault=='early-cancel': assert not calls
        if fault=='runtime':
            # This is the late mutation test, not the initial admission test.
            assert calls.count('synthesize') == calls.count('transfer') == 1


@pytest.mark.parametrize('replace_copy', [False, True])
def test_managed_reference_rollback_preserves_same_byte_replacement(tmp_path, monkeypatch, replace_copy):
    from carr_library.audio.voice_profiles import VoiceProfileStore

    library = tmp_path / 'library'
    library.mkdir()
    source = make_wav(tmp_path / 'source.wav', frames=24000)
    store = VoiceProfileStore(library)
    review = store.inspect_reference(source)
    original = source.read_bytes()
    displaced = tmp_path / 'displaced.wav'
    observed = []

    def fail_save(before, profiles):
        target = store.root / profiles[0]['versions'][0]['reference']['filename']
        assert target.read_bytes() == original
        observed.append(target)
        if replace_copy:
            target.rename(displaced)
            target.write_bytes(original)
            assert target.stat().st_ino != displaced.stat().st_ino
        raise OSError('synthetic catalog publication failure')

    monkeypatch.setattr(store, '_save', fail_save)
    with pytest.raises(OSError, match='synthetic catalog publication failure'):
        store.prepare(review, name='Synthetic voice', speaker='Synthetic',
            languages=['en'], consent=dict(authority='self', statement='Synthetic fixture',
                local_synthesis=True, protected_export=False), listened=True,
            accept_warnings=True, expected_revision=0)
    assert len(observed) == 1
    assert source.read_bytes() == original
    assert store.snapshot().revision == 0
    if replace_copy:
        assert observed[0].read_bytes() == original
        assert displaced.read_bytes() == original
    else:
        assert not observed[0].exists()


@pytest.mark.parametrize('fault', ['none', 'same-byte-replacement', 'same-inode-rewrite', 'stop'])
def test_managed_reference_delete_rechecks_after_digest(tmp_path, monkeypatch, fault):
    from carr_library.audio import voice_profiles

    library = tmp_path / 'library'
    library.mkdir()
    source = make_wav(tmp_path / 'source.wav', frames=24000)
    store = voice_profiles.VoiceProfileStore(library)
    review = store.inspect_reference(source)
    prepared = store.prepare(review, name='Synthetic voice', speaker='Synthetic',
        languages=['en'], consent=dict(authority='self', statement='Synthetic fixture',
            local_synthesis=True, protected_export=False), listened=True,
        accept_warnings=True, expected_revision=0)
    identity = prepared['profile']['id']
    path = store.root / prepared['profile']['versions'][0]['reference']['filename']
    original = path.read_bytes()
    displaced = tmp_path / 'displaced.wav'
    real_hash = voice_profiles.sha256_file

    def hash_then_fault(value, **kwargs):
        digest = real_hash(value, **kwargs)
        if value == path:
            if fault == 'same-byte-replacement':
                path.rename(displaced)
                path.write_bytes(original)
                assert path.stat().st_ino != displaced.stat().st_ino
            elif fault == 'same-inode-rewrite':
                inode = path.stat().st_ino
                path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                assert path.stat().st_ino == inode
            elif fault == 'stop':
                raise InterruptedError('synthetic Stop after digest')
        return digest

    monkeypatch.setattr(voice_profiles, 'sha256_file', hash_then_fault)
    result = store.delete(identity, expected_revision=prepared['revision'])
    tombstone = store.snapshot().profile(identity)
    assert tombstone['state'] == 'deleted'
    assert source.read_bytes() == original
    if fault == 'none':
        assert result['pending_files'] == 0
        assert not path.exists()
        assert tombstone['pending_delete'] == []
    else:
        assert result['pending_files'] == 1
        assert len(tombstone['pending_delete']) == 1
        assert path.exists()
        if fault == 'same-byte-replacement':
            assert path.read_bytes() == displaced.read_bytes() == original
        elif fault == 'same-inode-rewrite':
            assert path.read_bytes() != original
        else:
            assert path.read_bytes() == original
