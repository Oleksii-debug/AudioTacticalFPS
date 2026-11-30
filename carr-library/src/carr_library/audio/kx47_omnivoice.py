"""Named local OmniVoice profile over the owner-supplied GGUF ABI.

The runtime is separately reviewed and shared by small private profiles. No
network fallback, model download, or language inference from the reference.
"""
from pathlib import Path
import hashlib
import json
import os
import re
from tempfile import TemporaryDirectory

from .engines import (EngineUnavailable, Voice, _apply_pcm16_gain, _cancelled, _output,
                      _publish, _request, _run, _wave_info)
from .kx47_voice_profile import _copy_input
from .ffmpeg import measure_peak
from .voice_profiles import quality_warnings
from .jobs import RenderCancelled, _json_bytes, atomic_json, checked_directory, publish_noreplace
from .model_manifest import LocalModelManifest, ModelManifestError, local_path, offline_environment
from .models import digest, text

ENGINE = 'kx47-omnivoice'
PROTOCOL = 'kx47-omnivoice-gguf-a5bd24f-v1'
# Exact identities from docs/reference/kx47/README.md, not redistributable assets.
PINS = {
    'unified_model.py': 'cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc',
    'omnivoice_languages.tsv': '0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27',
    'native/libomnivoice.dll': '2af9aac5a9047904ca2917724133917e75739dfcfdea5cb7d6a908f8b338abc9',
    'native/libc++.dll': 'a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e',
    'native/libunwind.dll': '609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4',
    'models/omnivoice-base-Q4_K_M.gguf': '4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6',
    'models/omnivoice-tokenizer-Q4_K_M.gguf': '988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d',
}
MAX_REFERENCE_BYTES = 30 * 24000 * 2 + 4096
MAX_TRANSCRIPT_BYTES = 16384
_LANGUAGE = re.compile('[a-z]{2,3}')
_SHA = re.compile('[0-9a-f]{64}')


def runtime_parameters(manifest):
    settings = manifest.settings
    if (manifest.engine != ENGINE or not manifest.trusted_weights or not manifest.license_accepted
            or set(settings) != {'protocol', 'python', 'device', 'languages'}
            or settings['protocol'] != PROTOCOL):
        raise ModelManifestError('Choose the reviewed OmniVoice GGUF runtime.')
    files = dict(manifest.files)
    if any(files.get(name) != checksum for name, checksum in PINS.items()):
        raise ModelManifestError('The OmniVoice runtime differs from the pinned GGUF/native ABI.')
    python = settings['python']
    if type(python) is not str or python not in files or python in PINS:
        raise ModelManifestError('Pin the local OmniVoice Python interpreter.')
    device = settings['device']
    if type(device) is not str or not re.fullmatch(r'CPU|Vulkan[0-9]{1,2}', device):
        raise ModelManifestError('Choose a reviewed CPU or Vulkan device explicitly.')
    languages = settings['languages']
    if (type(languages) is not list or not 1 <= len(languages) <= 646
            or any(type(code) is not str or not _LANGUAGE.fullmatch(code) for code in languages)
            or len(set(languages)) != len(languages)):
        raise ModelManifestError('List distinct declared OmniVoice language IDs explicitly.')
    with manifest.asset('omnivoice_languages.tsv').open('rb') as stream:
        catalog = stream.read(65536 + 1)
    if len(catalog) > 65536 or hashlib.sha256(catalog).hexdigest() != PINS['omnivoice_languages.tsv']:
        raise ModelManifestError('The OmniVoice language catalogue differs from the reviewed source.')
    rows = [line.split('\t') for line in catalog.decode('utf-8').splitlines() if line.strip()]
    if not rows or rows[0] != ['language_id', 'language_name', 'iso_639_3_id', 'train_data_duration']:
        raise ModelManifestError('Invalid OmniVoice language catalogue.')
    declared = {row[0] for row in rows[1:] if len(row) == 4}
    if len(declared) != len(rows) - 1 or not set(languages) <= declared:
        raise ModelManifestError('The selected languages are not in the reviewed OmniVoice catalogue.')
    return manifest.asset(python), device, tuple(languages)


def reference_parameters(wav, transcript, *, cancelled=lambda: False):
    if wav.stat().st_size > MAX_REFERENCE_BYTES or not 0 < transcript.stat().st_size <= MAX_TRANSCRIPT_BYTES:
        raise ModelManifestError('The OmniVoice reference or transcript exceeds its input budget.')
    info = _wave_info(wav, cancelled=cancelled)
    if (info['sample_rate'], info['channels'], info['sample_width']) != (24000, 1, 2):
        raise ModelManifestError('Choose a 24 kHz mono PCM16 reference.')
    if not 24000 <= info['frames'] <= 30 * 24000:
        raise ModelManifestError('Choose a reference from 1 to 30 seconds for this adapter.')
    with transcript.open('rb') as stream:
        data = stream.read(MAX_TRANSCRIPT_BYTES + 1)
    if len(data) > MAX_TRANSCRIPT_BYTES:
        raise ModelManifestError('The OmniVoice transcript exceeds its input budget.')
    text = data.decode('utf-8').strip()
    if not text or '\x00' in text:
        raise ModelManifestError('Provide the exact nonempty reference transcript.')
    try:
        measured = measure_peak(wav, cancelled=cancelled)
    except RenderCancelled as exc:
        raise InterruptedError('OmniVoice reference review cancelled.') from exc
    if (measured['frames'], measured['sample_rate'], measured['channels']) != (
            info['frames'], info['sample_rate'], info['channels']):
        raise ModelManifestError('The OmniVoice reference geometry changed during review.')
    if measured['peak'] == 0:
        raise ModelManifestError('A silent recording cannot be used as an OmniVoice reference.')
    return {**info, 'peak': measured['peak'], 'warnings': quality_warnings(measured)}


def _check_reference_review(info, accepted_warnings):
    if (type(accepted_warnings) not in (list, tuple)
            or tuple(accepted_warnings) != info['warnings']):
        raise ModelManifestError('Listen to the reference and explicitly accept its measured warnings.')


def profile_parameters(manifest, *, library_root, cancelled=lambda: False, verify_runtime=False):
    settings = manifest.settings
    if (manifest.engine != ENGINE or not manifest.trusted_weights or not manifest.license_accepted
            or set(dict(manifest.files)) != {'reference.wav', 'reference.txt'}
            or set(settings) != {'runtime_manifest', 'runtime_sha256', 'owner_authorized', 'accepted_warnings'}
            or type(settings['accepted_warnings']) is not list
            or settings['owner_authorized'] is not True
            or type(settings['runtime_manifest']) is not str
            or not Path(settings['runtime_manifest']).is_absolute()
            or type(settings['runtime_sha256']) is not str or not _SHA.fullmatch(settings['runtime_sha256'])):
        raise ModelManifestError('Choose an authorized private OmniVoice reference profile.')
    if digest({'files': dict(manifest.files), 'settings': settings}) != manifest.revision:
        raise ModelManifestError('The OmniVoice reference parameters differ from their saved revision.')
    runtime = LocalModelManifest.load(settings['runtime_manifest'], engine=ENGINE,
                                      expected_sha256=settings['runtime_sha256'])
    library_root = Path(library_root).resolve()
    if any(runtime.root.is_relative_to(path) or path.is_relative_to(runtime.root)
           for path in (manifest.root, library_root)):
        raise ModelManifestError('Keep the shared runtime, private reference and library separate.')
    python, device, languages = runtime_parameters(runtime)
    wav, transcript = manifest.asset('reference.wav'), manifest.asset('reference.txt')
    info = reference_parameters(wav, transcript, cancelled=cancelled)
    _check_reference_review(info, settings['accepted_warnings'])
    if verify_runtime:
        runtime.verify(require_complete=True, cancelled=cancelled)
    return runtime, python, device, languages, wav, transcript


def prepare_omnivoice_profile(runtime_manifest, recording, transcript, destination, *,
                              library_root, name, authorized, accepted_warnings=(),
                              expected_runtime_sha256=None, expected_reference_sha256=None,
                              cancelled=lambda: False):
    """Create a private reviewed reference; do not copy the shared model assets."""
    if authorized is not True:
        raise PermissionError('Confirm authorization for the local voice reference.')
    _cancelled(cancelled)
    if expected_runtime_sha256 is not None and (type(expected_runtime_sha256) is not str
            or not _SHA.fullmatch(expected_runtime_sha256)):
        raise ModelManifestError('Choose an exact reviewed runtime digest.')
    if expected_reference_sha256 is not None:
        if (type(expected_reference_sha256) is not dict
                or set(expected_reference_sha256) != {'reference.wav', 'reference.txt'}
                or any(type(value) is not str or not _SHA.fullmatch(value)
                       for value in expected_reference_sha256.values())):
            raise ModelManifestError('Choose exact reviewed reference and transcript digests.')
        expected_reference_sha256 = dict(expected_reference_sha256)
    runtime = LocalModelManifest.load(runtime_manifest, engine=ENGINE,
                                      expected_sha256=expected_runtime_sha256)
    runtime_parameters(runtime)
    name = text(name, 'local profile name', maximum=128).strip()
    destination = local_path(destination, must_exist=False)
    library_root = Path(library_root).resolve()
    for root in (runtime.root, library_root):
        if destination.is_relative_to(root) or root.is_relative_to(destination):
            raise ModelManifestError('Keep the shared runtime, private reference and library separate.')
    parent = checked_directory(destination.parent).stat()
    if destination.exists():
        raise FileExistsError('Choose a new private voice profile directory.')
    with TemporaryDirectory(prefix='.kx47-omnivoice-profile-', dir=destination.parent) as folder:
        pending = Path(folder) / 'profile'
        pending.mkdir()
        files = {}
        for source, filename, maximum in ((recording, 'reference.wav', MAX_REFERENCE_BYTES),
                                          (transcript, 'reference.txt', MAX_TRANSCRIPT_BYTES)):
            _, files[filename] = _copy_input(local_path(source), pending / filename,
                                             maximum=maximum, cancelled=cancelled)
        if expected_reference_sha256 is not None and files != expected_reference_sha256:
            raise ModelManifestError('The selected reference or transcript changed after review.')
        info = reference_parameters(pending / 'reference.wav', pending / 'reference.txt', cancelled=cancelled)
        _check_reference_review(info, accepted_warnings)
        settings = dict(runtime_manifest=str(runtime.path), runtime_sha256=runtime.manifest_sha256,
                        owner_authorized=True, accepted_warnings=list(info['warnings']))
        payload = dict(schema_version=1, engine=ENGINE, model_id=name,
            revision=digest({'files': files, 'settings': settings}),
            license='Authorized local reference; separate runtime, model and reference rights apply',
            license_accepted=True, trusted_weights=True, personal_noncommercial=True,
            files=files, settings=settings)
        expected = hashlib.sha256(_json_bytes(payload)).hexdigest()
        atomic_json(pending / 'manifest.json', payload)
        # Verify the actual runtime after reference preparation, not just the
        # manifest bytes. No native model has run during preparation.
        runtime.verify(require_complete=True, cancelled=cancelled)
        prepared = LocalModelManifest.load(pending / 'manifest.json', engine=ENGINE,
                                           expected_sha256=expected)
        prepared.verify(require_complete=True, require_unlinked=True,
                        max_asset_bytes=MAX_REFERENCE_BYTES + MAX_TRANSCRIPT_BYTES,
                        cancelled=cancelled)
        LocalModelManifest.load(runtime.path, engine=ENGINE, expected_sha256=runtime.manifest_sha256)
        _cancelled(cancelled)
        if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
            raise ModelManifestError('The selected profile directory changed during preparation.')
        try:
            publish_noreplace(pending, destination, cancelled=cancelled)
        except RenderCancelled as exc:
            raise InterruptedError('OmniVoice reference preparation cancelled.') from exc
    return destination / 'manifest.json'


_WORKER = r'''
import hashlib, json, sys, wave
from pathlib import Path
def offline(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.sendto', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'}:
        raise PermissionError('Local OmniVoice worker denies network and child processes')
sys.addaudithook(offline)
import numpy as np
loader, expected, models, native, refs, device, output = sys.argv[1:]
with open(loader, 'rb') as stream:
    code = stream.read(512 * 1024 + 1)
if len(code) > 512 * 1024 or hashlib.sha256(code).hexdigest() != expected:
    raise ValueError('OmniVoice loader identity changed')
scope = {'__name__': 'kx47_verified_loader', '__file__': loader}
exec(compile(code, loader, 'exec'), scope)
request = json.load(sys.stdin)
model = scope['UnifiedVoiceModel'](models, refs, native, device=device)
try:
    samples, rate = model.synthesize('reference', request['language'], request['text'])
    if (rate != 24000 or samples.ndim != 1 or not 0 < samples.size <= 128 * 1024**2
            or not np.isfinite(samples).all()):
        raise ValueError('Invalid OmniVoice audio')
    pcm = np.rint(np.clip(samples, -1, 32767 / 32768) * 32768).astype('<i2')
    with open(output, 'xb') as stream, wave.open(stream, 'wb') as writer:
        writer.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        writer.writeframes(pcm.tobytes())
finally:
    model.close()
'''


class NamedOmniVoiceEngine:
    def __init__(self, store, profile):
        self.store, self.profile_id = store, profile.id
        self.id = 'local-' + profile.id
        self.voice_id = self.id + ':voice'

    def _selected(self, voice, cancelled):
        if voice != self.voice_id:
            raise EngineUnavailable('Choose this registered OmniVoice profile.')
        manifest = self.store.admit(self.profile_id, engine=ENGINE, cancelled=cancelled).manifest
        return manifest, profile_parameters(manifest, library_root=self.store.library_root, cancelled=cancelled)

    def voices(self, *, cancelled=lambda: False):
        manifest, (_, _, _, languages, _, _) = self._selected(self.voice_id, cancelled)
        profile = self.store.snapshot().profile(self.profile_id)
        return (Voice(self.voice_id, profile.name, languages, self.id, controls=('volume',),
                      license=manifest.license, revision=manifest.revision),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        manifest, (runtime, _, _, _, _, _) = self._selected(voice, cancelled)
        return {**manifest.cache_identity(), 'local_profile_id': self.profile_id,
                'runtime_sha256': runtime.manifest_sha256, 'adapter': PROTOCOL}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        _request(text, language, rate, pitch, volume)
        manifest, (runtime, python, device, languages, wav, transcript) = self._selected(voice, cancelled)
        if language not in languages:
            raise EngineUnavailable('Choose an explicit declared OmniVoice language; no fallback is used.')
        if rate != 0 or pitch != 0:
            raise EngineUnavailable('Rate and pitch are not qualified for this OmniVoice adapter.')
        output = _output(output)
        parent = checked_directory(output.parent).stat()
        with TemporaryDirectory(prefix='.kx47-omnivoice-', dir=output.parent) as folder:
            stage = Path(folder)
            for source, name, maximum in ((wav, 'reference.wav', MAX_REFERENCE_BYTES),
                                          (transcript, 'reference.txt', MAX_TRANSCRIPT_BYTES)):
                _, checksum = _copy_input(source, stage / name, maximum=maximum, cancelled=cancelled)
                if checksum != dict(manifest.files)[name]:
                    raise ModelManifestError('The selected reference changed after review.')
            info = reference_parameters(stage / 'reference.wav', stage / 'reference.txt', cancelled=cancelled)
            _check_reference_review(info, manifest.settings['accepted_warnings'])
            ready = stage / 'speech.wav'
            command = [python, '-I', '-B', '-u', '-c', _WORKER, runtime.asset('unified_model.py'),
                       PINS['unified_model.py'], runtime.directory('models'), runtime.directory('native'),
                       stage, device, ready]
            _run(command, data=json.dumps({'text': text, 'language': language}).encode('utf-8'),
                 cancelled=cancelled, timeout=900, env=offline_environment(), cwd=stage, output=ready)
            info = _wave_info(ready, cancelled=cancelled)
            if (info['sample_rate'], info['channels']) != (24000, 1):
                raise ModelManifestError('Unexpected OmniVoice output geometry.')
            if volume < 1:
                adjusted = stage / 'gain.wav'
                _apply_pcm16_gain(ready, adjusted, volume, cancelled)
                ready = adjusted
            current, (current_runtime, _, _, _, _, _) = self._selected(voice, cancelled)
            if (current.manifest_sha256 != manifest.manifest_sha256
                    or current_runtime.manifest_sha256 != runtime.manifest_sha256):
                raise EngineUnavailable('The OmniVoice profile or runtime changed during synthesis.')
            if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                raise ModelManifestError('The selected output directory changed during synthesis.')
            _publish(ready, output, cancelled=cancelled)
        return output
