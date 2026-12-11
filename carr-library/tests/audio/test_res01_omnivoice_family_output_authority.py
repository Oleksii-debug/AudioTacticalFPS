"""Actual file publication, controlled native peer; not model inference."""
from contextlib import contextmanager
from hashlib import sha256
import os
from types import SimpleNamespace
import wave

import pytest

from carr_library import native_file_metadata
from carr_library.audio import jobs, omnivoice_avx2 as avx
from carr_library.audio.kx47_omnivoice import OmniVoiceEngine, ENGINE
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.progress import (ProgressHub, current_progress, report_progress,
                                   without_progress_observers)


class _PublicationProgressProbe:
    """Bind the real reporter; arm its clock only at an actual publisher check."""

    def __init__(self, callback_number, mutate):
        self.callback_number = callback_number
        self.mutate = mutate
        self.callback_calls = self.armed_calls = self.clock_calls = 0
        self.armed = False
        self.reporter = ProgressHub(clock=self.clock).start('Synthetic publication probe')

    def clock(self):
        self.clock_calls += 1
        if self.armed:
            self.armed_calls += 1
            if self.armed_calls == 2:
                self.mutate()
        return float(self.clock_calls)

    def wrap(self, callback):
        def checked():
            self.callback_calls += 1
            self.armed = self.callback_number is None or self.callback_calls == self.callback_number
            try:
                return callback()
            finally:
                self.armed = False
        return checked

    @contextmanager
    def bound(self):
        with self.reporter.bind():
            before = self.clock_calls
            yield
            # Ordinary work must still report progress, and the same reporter
            # must be restored after the final authority section.
            assert self.clock_calls > before
            assert current_progress() is self.reporter
            before = self.clock_calls
            report_progress(phase='After publication')
            assert self.clock_calls == before + 1
        assert self.callback_calls == 2
        assert self.armed_calls == 0


def test_progress_observer_scope_restores_after_failure():
    reporter = ProgressHub().start('Synthetic scope')
    with reporter.bind():
        with pytest.raises(RuntimeError, match='synthetic failure'):
            with without_progress_observers():
                assert current_progress() is None
                assert report_progress(phase='Must not report') is None
                raise RuntimeError('synthetic failure')
        assert current_progress() is reporter
        assert report_progress(phase='Restored').phase == 'Restored'


def write_pcm(path):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 24000)


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('boundary', ['unchanged', 'publisher-entry', 'post-flush'])
def test_separate_family_output_content_authority(tmp_path, monkeypatch, volume, boundary):
    _exercise_publication(tmp_path, monkeypatch, volume, boundary)


@pytest.mark.parametrize('volume', [0, .5, 1])
@pytest.mark.parametrize('boundary', ['publisher-entry', 'post-flush'])
@pytest.mark.parametrize('revocation', ['disabled', 'replacement', 'removed', 'engine'])
def test_separate_family_rechecks_registration_at_publication(tmp_path, monkeypatch, volume,
                                                               boundary, revocation):
    _exercise_publication(tmp_path, monkeypatch, volume, boundary, revocation)


@pytest.mark.parametrize('boundary', ['publisher-entry', 'post-flush'])
@pytest.mark.parametrize('asset_name', ['profile-manifest', 'reference', 'transcript',
                                       'toolkit-manifest', 'base-model', 'tokenizer-model',
                                       'dll', 'interpreter'])
def test_separate_family_rechecks_input_bytes_at_output_publication(
        tmp_path, monkeypatch, boundary, asset_name):
    _exercise_publication(tmp_path, monkeypatch, 1, boundary, input_mutation=asset_name)


@pytest.mark.parametrize('boundary', ['publisher-entry', 'post-flush'])
def test_separate_family_no_progress_observer_during_output_publication(
        tmp_path, monkeypatch, boundary):
    _exercise_publication(tmp_path, monkeypatch, 1, boundary,
                          input_mutation='dll', observer=True)


def _exercise_publication(tmp_path, monkeypatch, volume, boundary, revocation=None,
                          input_mutation=None, observer=False):
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    assets = {}
    for name in avx.contract.ASSETS:
        asset = toolkit / name
        asset.parent.mkdir(parents=True, exist_ok=True)
        data = ('synthetic source-only fixture: ' + name).encode('ascii')
        asset.write_bytes(data)
        assets[name] = {'bytes': len(data), 'sha256': sha256(data).hexdigest()}
    monkeypatch.setattr(avx.contract, 'ASSETS', assets)
    python = tmp_path / 'fixture-python.exe'
    python.write_bytes(b'synthetic interpreter identity only')
    monkeypatch.setattr(avx, 'sys', SimpleNamespace(executable=str(python)))
    toolkit_files = {name: row['sha256'] for name, row in assets.items()}
    settings = avx.contract.TOOLKIT_SETTINGS
    toolkit_manifest = toolkit / avx.contract.TOOLKIT_MANIFEST
    jobs.atomic_json(toolkit_manifest, dict(schema_version=1, engine=avx.ENGINE,
        model_id=avx.contract.FAMILY, revision=avx.digest({'files': toolkit_files, 'settings': settings}),
        files=toolkit_files, settings=settings, license=avx.contract.LICENSE,
        license_accepted=True, trusted_weights=True, personal_noncommercial=True))
    reference = tmp_path / 'reference.wav'
    with wave.open(str(reference), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 72000)
    profile_path = avx.prepare_profile(reference, 'Public synthetic fixture.', toolkit,
        tmp_path / 'voice-profile', name='Fixture profile', languages=('en',),
        authorized=True)
    manifest = avx.LocalModelManifest.load(profile_path, engine=avx.ENGINE)
    input_paths = {
        'profile-manifest': profile_path,
        'reference': manifest.asset(avx.WAV),
        'transcript': manifest.asset(avx.TRANSCRIPT),
        'toolkit-manifest': toolkit_manifest,
        'base-model': toolkit / 'models/omnivoice-base-Q4_K_M.gguf',
        'tokenizer-model': toolkit / 'models/omnivoice-tokenizer-Q4_K_M.gguf',
        'dll': toolkit / 'native/libomnivoice.dll',
        'interpreter': python,
    }
    profile = SimpleNamespace(id='fixture', name='Fixture', enabled=True, engine=ENGINE,
                              manifest_sha256=manifest.manifest_sha256)
    profiles = {profile.id: profile}

    def registered(profile_id):
        if profile_id not in profiles:
            raise ValueError('Missing registration')
        return profiles[profile_id]

    store = SimpleNamespace(snapshot=lambda: SimpleNamespace(profile=registered))
    engine = OmniVoiceEngine(store, profile)
    monkeypatch.setattr(engine, '_selected', lambda *args: (manifest, ('en',)))
    monkeypatch.setattr(avx, 'borrowed_lease', lambda *args: lambda: False)

    def owned_call(*args, watch, **kwargs):
        write_pcm(watch[0])
        return SimpleNamespace(stdout=b'')

    monkeypatch.setattr(avx, 'owned_call', owned_call)
    monkeypatch.setattr(avx, '_worker_result', lambda *args: {'output': {'frames': 24000}})

    creation = {}
    if os.name != 'nt':
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info:
                            creation.setdefault((info.st_dev, info.st_ino), info.st_ctime_ns))
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(avx, 'stream_change_time', lambda stream: 1, raising=False)
    real_publish = avx.publish_noreplace
    mutations = []

    def mutate(path):
        if revocation is not None:
            if revocation == 'disabled':
                profile.enabled = False
            elif revocation == 'replacement':
                profile.manifest_sha256 = 'd' * 64
            elif revocation == 'removed':
                del profiles[profile.id]
            elif revocation == 'engine':
                profile.engine = 'other'
            else:
                raise AssertionError(revocation)
            mutations.append(revocation)
            return
        if input_mutation is not None:
            path = input_paths[input_mutation]
        before = path.stat()
        original = path.read_bytes()
        with path.open('r+b') as stream:
            stream.seek(-1, os.SEEK_END)
            tail = stream.read(1)
            stream.seek(-1, os.SEEK_END)
            stream.write(bytes([tail[0] ^ 1]))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert path.read_bytes() != original
        assert jobs.file_identity(path.stat()) == jobs.file_identity(before)
        mutations.append(path)

    progress_probe = (_PublicationProgressProbe(
        {'publisher-entry': 1, 'post-flush': 2, 'unchanged': None}[boundary],
        lambda: mutate(input_paths[input_mutation])) if observer else None)

    def publish(source, destination, **kwargs):
        if progress_probe is not None:
            kwargs['cancelled'] = progress_probe.wrap(kwargs['cancelled'])
        elif boundary == 'publisher-entry':
            mutate(source)
        elif boundary == 'post-flush':
            original_callback = kwargs['cancelled']
            calls = 0

            def callback():
                nonlocal calls
                calls += 1
                if calls == 2:
                    mutate(source)
                return original_callback()

            kwargs['cancelled'] = callback
        return real_publish(source, destination, **kwargs)

    monkeypatch.setattr(avx, 'publish_noreplace', publish)
    output = tmp_path / 'take.wav'

    def render():
        return avx.synthesize(engine, manifest, ('en',), 'Fixture.', output,
                              voice=engine.voice_id, language='en', volume=volume,
                              cancelled=lambda: False, resource_lease=None)

    if progress_probe is not None:
        with progress_probe.bound():
            assert render() == output
        with wave.open(str(output), 'rb') as stream:
            assert stream.getnframes() == 24000
            assert stream.readframes(1) == round(0x1211 * volume).to_bytes(2, 'little', signed=True)
        assert not mutations
        assert sha256(input_paths[input_mutation].read_bytes()).hexdigest() == assets[
            'native/libomnivoice.dll']['sha256']
    elif boundary == 'unchanged':
        assert render() == output
        with wave.open(str(output), 'rb') as stream:
            assert stream.getnframes() == 24000
            assert stream.readframes(1) == round(0x1211 * volume).to_bytes(2, 'little', signed=True)
        assert not mutations
    else:
        if revocation is not None:
            with pytest.raises(ModelManifestError, match='registration changed'):
                render()
        elif input_mutation is not None:
            with pytest.raises(ModelManifestError):
                render()
        else:
            with pytest.raises((RuntimeError, ValueError), match='changed'):
                render()
        assert len(mutations) == 1
        assert not output.exists()
    assert not list(tmp_path.glob('.omnivoice-avx2-render-*'))


@pytest.mark.parametrize('probe', [1, 2])
@pytest.mark.parametrize('mutation', [
    'manifest.json', 'sample.wav', 'sample.txt', 'extra', 'hardlink', 'oversize',
    'toolkit-manifest', 'base-model', 'tokenizer-model', 'dll', 'interpreter', 'stop', 'none',
])
def test_separate_family_profile_rechecks_exact_runtime_and_private_bytes(
        tmp_path, monkeypatch, probe, mutation):
    _exercise_profile_publication(tmp_path, monkeypatch, probe, mutation)


@pytest.mark.parametrize('probe', [1, 2])
@pytest.mark.parametrize('mutation', ['manifest.json', 'dll'])
def test_separate_family_no_progress_observer_during_profile_publication(
        tmp_path, monkeypatch, probe, mutation):
    _exercise_profile_publication(tmp_path, monkeypatch, probe, mutation, observer=True)


def _exercise_profile_publication(tmp_path, monkeypatch, probe, mutation, observer=False):
    # Synthetic small assets exercise the actual toolkit/profile manifest,
    # hashing, cancellation and atomic publication paths. No DLL is loaded.
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    assets = {}
    for name in avx.contract.ASSETS:
        asset = toolkit / name
        asset.parent.mkdir(parents=True, exist_ok=True)
        data = ('synthetic source-only fixture: ' + name).encode('ascii')
        asset.write_bytes(data)
        assets[name] = {'bytes': len(data), 'sha256': sha256(data).hexdigest()}
    monkeypatch.setattr(avx.contract, 'ASSETS', assets)
    python = tmp_path / 'fixture-python.exe'
    python.write_bytes(b'synthetic interpreter identity only')
    monkeypatch.setattr(avx, 'sys', SimpleNamespace(executable=str(python)))
    files = {name: row['sha256'] for name, row in assets.items()}
    settings = avx.contract.TOOLKIT_SETTINGS
    toolkit_manifest = toolkit / avx.contract.TOOLKIT_MANIFEST
    jobs.atomic_json(toolkit_manifest, dict(schema_version=1, engine=avx.ENGINE,
        model_id=avx.contract.FAMILY, revision=avx.digest({'files': files, 'settings': settings}),
        files=files, settings=settings, license=avx.contract.LICENSE,
        license_accepted=True, trusted_weights=True, personal_noncommercial=True))
    reference = tmp_path / 'reference.wav'
    with wave.open(str(reference), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x12' * 72000)
    reference_bytes = reference.read_bytes()
    target = tmp_path / 'published'
    external = tmp_path / 'external-late'
    original_publish = avx.publish_noreplace
    stage = None
    calls = 0

    def mutate():
        if mutation == 'extra':
            (stage / 'unreviewed.txt').write_bytes(b'extra')
        elif mutation == 'hardlink':
            asset = stage / avx.TRANSCRIPT
            external.write_bytes(asset.read_bytes())
            asset.unlink()
            os.link(external, asset)
        elif mutation == 'oversize':
            with (stage / avx.TRANSCRIPT).open('r+b') as stream:
                stream.truncate(avx.MAX_REFERENCE_BYTES + 16001)
        else:
            asset = {
                'toolkit-manifest': toolkit_manifest,
                'base-model': toolkit / 'models/omnivoice-base-Q4_K_M.gguf',
                'tokenizer-model': toolkit / 'models/omnivoice-tokenizer-Q4_K_M.gguf',
                'dll': toolkit / 'native/libomnivoice.dll',
                'interpreter': python,
            }.get(mutation, stage / mutation)
            # Same-size in-place mutation; no directory-entry replacement.
            with asset.open('r+b') as stream:
                byte = stream.read(1)
                stream.seek(0)
                stream.write(bytes([byte[0] ^ 1]))

    def stop():
        nonlocal calls
        if stage is None:
            return False
        calls += 1
        if calls != probe or observer:
            return False
        if mutation == 'stop':
            return True
        if mutation != 'none':
            mutate()
        return False

    progress_probe = _PublicationProgressProbe(probe, mutate) if observer else None

    def publish(source_dir, destination, **kwargs):
        nonlocal stage
        stage = source_dir
        if progress_probe is not None:
            kwargs['cancelled'] = progress_probe.wrap(kwargs['cancelled'])
        return original_publish(source_dir, destination, **kwargs)

    monkeypatch.setattr(avx, 'publish_noreplace', publish)

    def prepare():
        return avx.prepare_profile(reference, 'Public synthetic reference.', toolkit, target,
            name='Fixture profile', languages=('en', 'uk'), authorized=True,
            cancelled=stop, return_manifest_sha=True)

    if progress_probe is not None:
        with progress_probe.bound():
            path, checksum = prepare()
        assert path == target / 'manifest.json'
        assert sha256(path.read_bytes()).hexdigest() == checksum
        assert (target / avx.WAV).read_bytes() == reference_bytes
        assert (target / avx.TRANSCRIPT).read_text() == 'Public synthetic reference.'
        assert sha256((toolkit / 'native/libomnivoice.dll').read_bytes()).hexdigest() == assets[
            'native/libomnivoice.dll']['sha256']
        assert calls == 2
    elif mutation == 'none':
        path, checksum = prepare()
        assert path == target / 'manifest.json'
        assert sha256(path.read_bytes()).hexdigest() == checksum
        assert (target / avx.WAV).read_bytes() == reference_bytes
        assert (target / avx.TRANSCRIPT).read_text() == 'Public synthetic reference.'
        assert calls == 2
    else:
        expected = InterruptedError if mutation == 'stop' else ModelManifestError
        with pytest.raises(expected):
            prepare()
        assert not target.exists()
        assert calls == probe
    assert reference.read_bytes() == reference_bytes
    assert not list(tmp_path.glob('.omnivoice-avx2-profile-*'))
    if mutation == 'hardlink':
        assert external.read_bytes() == b'Public synthetic reference.'
        assert external.stat().st_nlink == 1


def test_explicit_family_final_publication_does_not_reenter_progress(tmp_path, monkeypatch):
    _exercise_publication(tmp_path, monkeypatch, .5, 'unchanged',
                          input_mutation='dll', observer=True)
