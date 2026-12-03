"""Use the reviewed local KX-47 GGUF runtime as a registered Studio voice."""
from contextlib import ExitStack, contextmanager
import csv
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .engines import EngineUnavailable, Voice, _apply_pcm16_gain, _cancelled, _number, _output, _request, _run, _wave_info
from .jobs import _json_bytes, atomic_json, checked_directory, file_identity, publish_noreplace, regular_file, verified_reader
from .kx47_voice_profile import _copy_input
from .model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path, offline_environment
from .models import digest, text


ENGINE = 'kx47-omnivoice'
_WAV, _TRANSCRIPT = 'sample.wav', 'sample.txt'
_REF_BYTES = 2 * 1024**2
_SCRIPT = 'Багатомовне ядро/Runtime/unified_model.py'
_CATALOG = 'Багатомовне ядро/omnivoice_languages.tsv'
_MODELS = 'Моделі/GGUF'
_NATIVE = 'Інструменти/OmniVoiceVulkan'
_ASSETS = {
    _SCRIPT: 'cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc',
    _CATALOG: '0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27',
    _NATIVE + '/libomnivoice.dll': '2af9aac5a9047904ca2917724133917e75739dfcfdea5cb7d6a908f8b338abc9',
    _NATIVE + '/libc++.dll': 'a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e',
    _NATIVE + '/libunwind.dll': '609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4',
    _MODELS + '/omnivoice-base-Q4_K_M.gguf': '4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6',
    _MODELS + '/omnivoice-tokenizer-Q4_K_M.gguf': '988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d',
}
_LOCALE = re.compile(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*\Z')
_DEVICE = re.compile(r'CPU|Vulkan[0-9]{1,2}')
_MAX_TEXT = 400
_PROFILE_FIELDS = {'toolkit_root', 'owner_authorized', 'device', 'languages', 'interpreter_sha256', 'runtime'}
_CPU_PROFILE_FIELDS = _PROFILE_FIELDS | {'profile_format', 'runtime_profile', 'runtime_manifest_sha256'}


_WORKER = r'''
from hashlib import sha256
from pathlib import Path
import ctypes
import sys
import wave

script, expected, models, native, device, language, slots, output = sys.argv[1:]
with Path(script).open('rb') as stream:
    source = stream.read(512 * 1024 + 1)
if len(source) > 512 * 1024 or sha256(source).hexdigest() != expected:
    raise RuntimeError('The reviewed OmniVoice loader changed.')

def offline(event, args):
    if event.startswith('socket.') or event in ('os.system', 'subprocess.Popen'):
        raise PermissionError('The OmniVoice worker uses local inputs and no subprocesses.')

sys.addaudithook(offline)
if sys.platform == 'win32':
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.GetProcessAffinityMask.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t),
                                             ctypes.POINTER(ctypes.c_size_t))
    kernel.SetProcessAffinityMask.argtypes = (wintypes.HANDLE, ctypes.c_size_t)
    process, allowed, system = kernel.GetCurrentProcess(), ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(process, ctypes.byref(allowed), ctypes.byref(system)):
        raise RuntimeError('Could not inspect the worker CPU budget.')
    remaining, mask = allowed.value, 0
    for _ in range(int(slots)):
        mask |= remaining & -remaining
        remaining &= remaining - 1
    if not mask or not kernel.SetProcessAffinityMask(process, mask):
        raise RuntimeError('Could not apply the worker CPU budget.')
raw = sys.stdin.buffer.read(1601)
if len(raw) > 1600:
    raise ValueError('Choose a short OmniVoice speech segment.')
text = raw.decode('utf-8')
if not 1 <= len(text) <= 400:
    raise ValueError('Choose a short OmniVoice speech segment.')
import numpy as np
namespace = {'__name__': '_kx47_omnivoice', '__file__': script}
exec(compile(source, script, 'exec'), namespace)
model = namespace['UnifiedVoiceModel'](Path(models), Path.cwd(), Path(native), device=device)
try:
    samples, rate = model.synthesize('sample', language, text, steps=8)
    if (not isinstance(samples, np.ndarray) or samples.dtype.kind != 'f'
            or rate != 24000 or samples.ndim != 1 or not 1 <= samples.size <= 120 * rate
            or not np.isfinite(samples).all()):
        raise ValueError('OmniVoice returned invalid or excessive PCM.')
    # Promote float16 before clipping: its nearest value to 32767/32768
    # is 1.0, which would otherwise wrap positive full scale to -32768.
    samples = samples.astype(np.result_type(samples.dtype, np.float32), copy=False)
    pcm = (np.clip(samples, -1, 32767 / 32768) * 32768).astype('<i2')
    if not np.any(pcm):
        raise ValueError('OmniVoice returned silent PCM.')
    with wave.open(output, 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm.tobytes())
finally:
    model.close()
'''


def _interpreter(root):
    return root / '.venv-host' / 'Scripts' / 'python.exe'


def _language(value):
    normalized = (value.lower().replace('_', '-')
                  if type(value) is str and len(value) <= 36 and value.isascii() else '')
    if len(normalized) > 36 or not _LOCALE.fullmatch(normalized):
        raise ValueError('Choose an explicit OmniVoice language code.')
    return normalized


def _catalog(stream):
    raw = stream.read(128 * 1024 + 1)
    if len(raw) > 128 * 1024:
        raise ValueError('The OmniVoice language catalog exceeds its byte budget.')
    rows = csv.DictReader(raw.decode('utf-8-sig').splitlines(), delimiter='\t')
    fields = rows.fieldnames or []
    if fields.count('language_id') != 1 or len(fields) != len(set(fields)):
        raise ValueError('The OmniVoice language catalog has an invalid header.')
    codes = {row['language_id'] for row in rows if row.get('language_id')}
    if not codes:
        raise ValueError('The OmniVoice language catalog contains no language IDs.')
    return codes


def _languages(values, available=None):
    if not isinstance(values, (tuple, list)) or not 1 <= len(values) <= 1024:
        raise ValueError('Choose one or more explicit languages from the KX-47 OmniVoice catalog.')
    languages = tuple(_language(value) for value in values)
    if len(set(languages)) != len(languages) or (available is not None and not set(languages) <= available):
        raise ValueError('Choose distinct languages declared by the reviewed OmniVoice package.')
    return languages


def _reference(path, *, cancelled=lambda: False):
    from .ffmpeg import measure_peak
    from .jobs import RenderCancelled

    _cancelled(cancelled)
    before = regular_file(path)
    if before.st_size > _REF_BYTES:
        raise ValueError('The OmniVoice reference exceeds its WAV byte budget.')
    # Retain the same file identity through geometry and signal admission.
    with verified_reader(path, expected_identity=file_identity(before)):
        info = _wave_info(path, cancelled=cancelled)
        if info['sample_rate'] != 24000 or info['channels'] != 1 or not 72000 <= info['frames'] <= 720000:
            raise ValueError('Choose a 3–30 second mono PCM16 reference at 24 kHz.')
        try:
            signal = measure_peak(path, cancelled=cancelled)
        except RenderCancelled as exc:
            raise InterruptedError('Speech operation cancelled.') from exc
        if signal['peak'] == 0:
            raise ValueError('Choose an audible OmniVoice reference; the recording is silent.')
    _cancelled(cancelled)


@contextmanager
def _runtime(root, cancelled, *, interpreter_sha=None):
    root = checked_directory(local_path(root))
    if os.name == 'nt':
        expected_dlls = {Path(name).name for name in _ASSETS if name.startswith(_NATIVE + '/')}
        if {path.name for path in checked_directory(root / _NATIVE).glob('*.dll')} != expected_dlls:
            raise ModelManifestError('The KX-47 OmniVoice DLL set differs from the reviewed package.')
    python = local_path(_interpreter(root))
    with ExitStack() as stack:
        stack.enter_context(verified_reader(python))
        python_sha = digest_file(python, cancelled=cancelled)
        if interpreter_sha is not None and python_sha != interpreter_sha:
            raise ModelManifestError('The reviewed local Python executable changed.')
        streams = {}
        for component, expected in _ASSETS.items():
            path = local_path(root / component)
            info = regular_file(path)
            streams[component] = stack.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            if digest_file(path, cancelled=cancelled, max_bytes=1024**3) != expected:
                raise ModelManifestError('The reviewed OmniVoice file changed: ' + Path(component).name)
        yield root, python, python_sha, _catalog(streams[_CATALOG])


def _cpu_settings(cfg):
    """Resolve only the explicit independently qualified CPU profile."""
    from . import omnivoice_cpu_runtime as cpu
    if (set(cfg) != _CPU_PROFILE_FIELDS or type(cfg.get('profile_format')) is not int
            or cfg['profile_format'] != 3 or cfg['runtime_profile'] != cpu.PROFILE_ID
            or cfg['device'] != 'CPU'):
        raise ModelManifestError('Choose the explicit qualified OmniVoice CPU profile.')
    checksum = cpu.require_qualified(cfg['runtime_manifest_sha256'])
    return cpu, cpu.runtime_identity(checksum)


@contextmanager
def _preparation_runtime(root, cancelled, runtime_profile):
    if runtime_profile is None:
        with _runtime(root, cancelled) as (root, python, python_sha, languages):
            yield root, python, python_sha, languages, {
                'profile_format': 2, 'runtime': digest(_ASSETS)}
        return
    from . import omnivoice_cpu_runtime as cpu
    if type(runtime_profile) is not str or runtime_profile != cpu.PROFILE_ID:
        raise ModelManifestError('Choose an explicitly supported OmniVoice runtime profile.')
    with cpu.admitted_runtime(root, cancelled=cancelled) as admitted:
        checksum = admitted['manifest_sha256']
        yield admitted['root'], admitted['python'], admitted['interpreter_sha256'], admitted['languages'], {
            'profile_format': 3, 'runtime_profile': cpu.PROFILE_ID,
            'runtime_manifest_sha256': checksum, 'runtime': cpu.runtime_identity(checksum)}


@contextmanager
def _profile_runtime(cfg, cancelled):
    """Retain the exact selected runtime through the existing owned worker."""
    if cfg.get('profile_format') == 3:
        cpu, expected = _cpu_settings(cfg)
        if cfg['runtime'] != expected:
            raise ModelManifestError('The selected OmniVoice CPU runtime identity changed.')
        with cpu.admitted_runtime(cfg['toolkit_root'],
                expected_manifest_sha256=cfg['runtime_manifest_sha256'],
                cancelled=cancelled) as admitted:
            if admitted['interpreter_sha256'] != cfg['interpreter_sha256']:
                raise ModelManifestError('The reviewed local Python executable changed.')
            yield admitted
        return
    with _runtime(cfg['toolkit_root'], cancelled,
                  interpreter_sha=cfg['interpreter_sha256']) as (root, python, python_sha, languages):
        yield {'root': root, 'python': python, 'interpreter_sha256': python_sha,
               'languages': languages, 'binding': root / _SCRIPT,
               'binding_sha256': _ASSETS[_SCRIPT], 'models': root / _MODELS,
               'native': root / _NATIVE}


def profile_parameters(manifest, *, cancelled=lambda: False):
    _cancelled(cancelled)
    cfg = manifest.settings
    portable = (set(cfg) == _PROFILE_FIELDS | {'profile_format'}
                and type(cfg['profile_format']) is int and cfg['profile_format'] == 2)
    cpu_profile = (set(cfg) == _CPU_PROFILE_FIELDS
                   and type(cfg['profile_format']) is int and cfg['profile_format'] == 3)
    expected_runtime = _cpu_settings(cfg)[1] if cpu_profile else digest(_ASSETS)
    if (manifest.engine != ENGINE or set(dict(manifest.files)) != {_WAV, _TRANSCRIPT}
            or (not portable and not cpu_profile and set(cfg) != _PROFILE_FIELDS)
            or cfg['owner_authorized'] is not True or not manifest.personal_noncommercial
            or type(cfg['toolkit_root']) is not str or not Path(cfg['toolkit_root']).is_absolute()
            or type(cfg['device']) is not str or not _DEVICE.fullmatch(cfg['device'])
            or type(cfg['interpreter_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', cfg['interpreter_sha256'])
            or cfg['runtime'] != expected_runtime or manifest.revision != digest({'files': dict(manifest.files), 'settings': cfg})):
        raise ModelManifestError('Choose an authorized profile for the reviewed personal OmniVoice GGUF package.')
    _reference(manifest.asset(_WAV), cancelled=cancelled)
    with verified_reader(manifest.asset(_TRANSCRIPT)) as transcript:
        raw = transcript.read(16001)
    _cancelled(cancelled)
    if len(raw) > 16000:
        raise ValueError('The OmniVoice transcript exceeds its byte budget.')
    text(raw.decode('utf-8'), 'Exact reference transcript', maximum=4000)
    languages = _languages(cfg['languages'])
    _cancelled(cancelled)
    return languages


def portable_binding(manifest):
    """Keep approved v2/v3 scene links portable across verified installations."""
    cfg = manifest.settings
    version = cfg.get('profile_format')
    if type(version) is not int or version not in (2, 3):
        return None
    value = {'profile_format': version, 'name': manifest.model_id, 'files': dict(manifest.files),
             'languages': sorted(cfg['languages']), 'runtime': cfg['runtime']}
    if version == 3:
        cpu, expected = _cpu_settings(cfg)
        if cfg['runtime'] != expected:
            raise ModelManifestError('The selected OmniVoice CPU runtime identity changed.')
        value.update(runtime_profile=cpu.PROFILE_ID,
                     runtime_manifest_sha256=cfg['runtime_manifest_sha256'])
    return digest(value)


def prepare_profile(recording, transcript, toolkit, destination, *, name, languages, device, authorized,
                    cancelled=lambda: False, return_manifest_sha=False, runtime_profile=None):
    """Prepare a private profile; optionally return its exact intended manifest SHA."""
    _cancelled(cancelled)
    if type(return_manifest_sha) is not bool:
        raise ValueError('Choose an explicit manifest receipt mode.')
    if authorized is not True:
        raise PermissionError('Confirm permission to use this reference and the personal OmniVoice weights.')
    if type(device) is not str or not _DEVICE.fullmatch(device):
        raise ValueError('Choose CPU or the explicit Vulkan device for this voice.')
    if runtime_profile is not None:
        from . import omnivoice_cpu_runtime as cpu
        if type(runtime_profile) is not str or runtime_profile != cpu.PROFILE_ID or device != 'CPU':
            raise ValueError('The qualified OmniVoice CPU profile requires its explicit CPU runtime.')
    name = text(name, 'OmniVoice profile name', maximum=128).strip()
    transcript = text(transcript, 'Exact reference transcript', maximum=4000).strip()
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent).stat()
    with TemporaryDirectory(prefix='.omnivoice-profile-', dir=destination.parent) as temp:
        stage = Path(temp) / 'profile'
        stage.mkdir()
        with _preparation_runtime(toolkit, cancelled, runtime_profile) as (root, _, python_sha, available, identity):
            settings = {**identity, 'toolkit_root': str(root), 'owner_authorized': True, 'device': device,
                        'languages': list(_languages(languages, available)), 'interpreter_sha256': python_sha}
            _, wav_sha = _copy_input(local_path(recording), stage / _WAV, maximum=_REF_BYTES, cancelled=cancelled)
            _reference(stage / _WAV, cancelled=cancelled)
            raw = transcript.encode('utf-8')
            (stage / _TRANSCRIPT).write_bytes(raw)
            files = {_WAV: wav_sha, _TRANSCRIPT: sha256(raw).hexdigest()}
            manifest = dict(schema_version=1, engine=ENGINE, model_id=name,
                revision=digest({'files': files, 'settings': settings}), files=files, settings=settings,
                license='Reviewed local OmniVoice GGUF; personal noncommercial use', trusted_weights=True,
                license_accepted=True, personal_noncommercial=True)
            # Hash the intended serialization, not bytes re-read from a published path.
            manifest_sha = sha256(_json_bytes(manifest)).hexdigest()
            atomic_json(stage / 'manifest.json', manifest)
        _cancelled(cancelled)
        # The intended receipt covers the manifest, not just its pathname.
        # Re-admit the entire private stage after the runtime readers settle;
        # refuse a changed reference, transcript, manifest or extra asset.
        prepared = LocalModelManifest.load(stage / 'manifest.json', engine=ENGINE,
                                           expected_sha256=manifest_sha)
        prepared.verify(require_complete=True, cancelled=cancelled)
        _cancelled(cancelled)
        if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
            raise ModelManifestError('The selected profile directory changed during preparation.')
        publish_noreplace(stage, destination, cancelled=cancelled)
    path = destination / 'manifest.json'
    return (path, manifest_sha) if return_manifest_sha else path


def prepare_cpu_profile(recording, transcript, toolkit, destination, *, name, languages, authorized,
                        cancelled=lambda: False, return_manifest_sha=False):
    """Enroll through the explicit same-source CPU package, without legacy fallback."""
    from .omnivoice_cpu_runtime import PROFILE_ID
    return prepare_profile(recording, transcript, toolkit, destination,
        name=name, languages=languages, device='CPU', authorized=authorized,
        cancelled=cancelled, return_manifest_sha=return_manifest_sha, runtime_profile=PROFILE_ID)


class OmniVoiceEngine:
    max_segment_chars = _MAX_TEXT

    def __init__(self, store, profile):
        self.store, self.profile_id, self.name = store, profile.id, profile.name
        self.id = 'local-' + profile.id
        self.voice_id = self.id + ':voice'

    def _selected(self, voice, cancelled):
        if voice != self.voice_id:
            raise ValueError('Choose the named voice in this registered OmniVoice profile.')
        manifest = self.store.admit(self.profile_id, engine=ENGINE, cancelled=cancelled).manifest
        return manifest, profile_parameters(manifest, cancelled=cancelled)

    def voices(self, *, cancelled=lambda: False):
        manifest, languages = self._selected(self.voice_id, cancelled)
        return (Voice(self.voice_id, self.name, languages, self.id, controls=('volume',),
                      license=manifest.license, revision=manifest.revision),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        manifest, languages = self._selected(voice, cancelled)
        cfg = manifest.settings
        with _profile_runtime(cfg, cancelled) as admitted:
            _languages(languages, admitted['languages'])
        return {'engine': ENGINE, 'revision': manifest.revision, 'manifest_sha256': manifest.manifest_sha256,
                'local_profile_id': self.profile_id,
                'adapter': 'kx47-omnivoice-cpu-1' if cfg.get('profile_format') == 3 else 'kx47-omnivoice-3'}

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1, cancelled=lambda: False):
        _cancelled(cancelled)
        _request(text, language, rate, pitch, volume)
        if rate or pitch:
            raise EngineUnavailable('This OmniVoice adapter uses Studio processing for tempo and pitch.')
        volume = _number(volume, 0, 1, 'Speech volume')
        manifest, languages = self._selected(voice, cancelled)
        locale = _language(language)
        if locale not in languages:
            raise EngineUnavailable('Choose an explicit language declared by this OmniVoice voice.')
        if len(text) > _MAX_TEXT:
            raise ValueError('OmniVoice renders at most 400 characters per segment.')
        cfg = manifest.settings
        output = _output(output)
        parent = checked_directory(output.parent).stat()
        with TemporaryDirectory(prefix='.omnivoice-render-', dir=output.parent) as temp:
            stage = Path(temp)
            assets = dict(manifest.files)
            for name in (_WAV, _TRANSCRIPT):
                _, actual = _copy_input(manifest.asset(name), stage / name, maximum=_REF_BYTES, cancelled=cancelled)
                if actual != assets[name]:
                    raise ModelManifestError('The approved OmniVoice reference changed.')
            ready = stage / 'speech.wav'
            env = offline_environment()
            env.update(TEMP=str(stage), TMP=str(stage), OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1',
                       MKL_NUM_THREADS='1')
            device = cfg['device']
            with _profile_runtime(cfg, cancelled) as admitted:
                _languages(languages, admitted['languages'])
                command = [admitted['python'], '-I', '-B']
                if cfg.get('profile_format') == 3:
                    command += ['-X', 'utf8']
                _run(command + ['-c', _WORKER, admitted['binding'], admitted['binding_sha256'],
                      admitted['models'], admitted['native'], device, locale, '1' if device == 'CPU' else '2', ready],
                     data=text.encode('utf-8'), cwd=stage, env=env, output=ready, timeout=600, cancelled=cancelled)
                info = _wave_info(ready, cancelled=cancelled)
                if (info['sample_rate'], info['channels']) != (24000, 1) or not 1 <= info['frames'] <= 120 * 24000:
                    raise ModelManifestError('Unexpected OmniVoice output geometry.')
                if volume < 1:
                    adjusted = stage / 'gain.wav'
                    _apply_pcm16_gain(ready, adjusted, volume, cancelled)
                    if _wave_info(adjusted, cancelled=cancelled) != info:
                        raise ModelManifestError('OmniVoice gain changed output geometry.')
                    ready = adjusted
                current, _ = self._selected(voice, cancelled)
                if current.manifest_sha256 != manifest.manifest_sha256:
                    raise ModelManifestError('The registration changed during local synthesis.')
            _cancelled(cancelled)
            if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                raise ModelManifestError('The output folder changed during local synthesis.')
            publish_noreplace(ready, output, cancelled=cancelled)
        return output
