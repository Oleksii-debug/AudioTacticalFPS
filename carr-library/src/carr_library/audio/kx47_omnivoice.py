"""Use the reviewed local KX-47 GGUF runtime as a registered Studio voice."""
from contextlib import ExitStack, contextmanager
import csv
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .engines import EngineUnavailable, Voice, _apply_pcm16_gain, _cancelled, _number, _output, _request, _run, _wave_info
from .jobs import (_json_bytes, _replacement_identity, atomic_json, checked_directory,
                   file_identity, publish_noreplace, regular_file, verified_reader)
from .kx47_voice_profile import _copy_input
from .model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path, offline_environment
from .models import digest, text
from . import omnivoice_cpu_runtime as _cpu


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
def _runtime(root, cancelled, *, interpreter_sha=None, runtime=None):
    root = checked_directory(local_path(root))
    if runtime is None:
        runtime = _cpu.RUNTIME_ID if _cpu.selected(root) else digest(_ASSETS)
    if runtime == _cpu.RUNTIME_ID:
        with _cpu.verified_runtime(root, cancelled, interpreter_sha=interpreter_sha) as (
                selected_root, python, python_sha, catalog):
            yield selected_root, python, python_sha, _catalog(catalog)
        return
    if runtime != digest(_ASSETS):
        raise ModelManifestError('Choose one of the exact reviewed OmniVoice runtime profiles.')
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


def profile_parameters(manifest, *, cancelled=lambda: False):
    _cancelled(cancelled)
    cfg = manifest.settings
    if 'runtime_family' in cfg:
        from .omnivoice_avx2 import profile_parameters as avx2_profile_parameters
        return avx2_profile_parameters(manifest, cancelled=cancelled)
    cpu = cfg.get('runtime') == _cpu.RUNTIME_ID
    portable = (set(cfg) == _PROFILE_FIELDS | {'profile_format'}
                and type(cfg['profile_format']) is int and cfg['profile_format'] == 2)
    if (manifest.engine != ENGINE or set(dict(manifest.files)) != {_WAV, _TRANSCRIPT}
            or (not portable and set(cfg) != _PROFILE_FIELDS)
            or cfg['owner_authorized'] is not True or not manifest.personal_noncommercial
            or type(cfg['toolkit_root']) is not str or not Path(cfg['toolkit_root']).is_absolute()
            or type(cfg['device']) is not str or not _DEVICE.fullmatch(cfg['device'])
            or type(cfg['interpreter_sha256']) is not str or not re.fullmatch('[a-f0-9]{64}', cfg['interpreter_sha256'])
            or cfg['runtime'] not in (digest(_ASSETS), _cpu.RUNTIME_ID)
            or (cpu and (not portable or cfg['device'] != 'CPU'))
            or manifest.revision != digest({'files': dict(manifest.files), 'settings': cfg})):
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


@contextmanager
def profile_runtime(manifest, cancelled):
    """Select only the runtime family explicitly bound by this saved profile."""
    cfg = manifest.settings
    if 'runtime_family' in cfg:
        from .omnivoice_avx2 import runtime, profile_parameters as avx2_profile_parameters
        avx2_profile_parameters(manifest, cancelled=cancelled)
        with runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                     manifest_sha=cfg['toolkit_manifest_sha256']) as selected:
            yield selected
    else:
        with _runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                      runtime=cfg['runtime']) as selected:
            yield selected


def portable_binding(manifest):
    """Keep v2 scene links portable while each installation is verified locally."""
    cfg = manifest.settings
    if cfg.get('profile_format') != 2:
        return None
    return digest({'profile_format': 2, 'name': manifest.model_id, 'files': dict(manifest.files),
                   'languages': sorted(cfg['languages']), 'runtime': cfg['runtime']})


def prepare_profile(recording, transcript, toolkit, destination, *, name, languages, device, authorized,
                    cancelled=lambda: False, return_manifest_sha=False):
    """Prepare a private profile; optionally return its exact intended manifest SHA."""
    _cancelled(cancelled)
    if type(return_manifest_sha) is not bool:
        raise ValueError('Choose an explicit manifest receipt mode.')
    if authorized is not True:
        raise PermissionError('Confirm permission to use this reference and the personal OmniVoice weights.')
    if type(device) is str and device == 'CPU-AVX2':
        from .omnivoice_avx2 import prepare_profile as prepare_avx2_profile
        return prepare_avx2_profile(recording, transcript, toolkit, destination,
            name=name, languages=languages, authorized=authorized, cancelled=cancelled,
            return_manifest_sha=return_manifest_sha)
    if type(device) is not str or not _DEVICE.fullmatch(device):
        raise ValueError('Choose CPU or the explicit Vulkan device for this voice.')
    name = text(name, 'OmniVoice profile name', maximum=128).strip()
    transcript = text(transcript, 'Exact reference transcript', maximum=4000).strip()
    destination = local_path(destination, must_exist=False)
    cpu = _cpu.selected(toolkit)
    runtime = _cpu.RUNTIME_ID if cpu else digest(_ASSETS)
    if cpu:
        cpu_root = checked_directory(local_path(toolkit))
        if device != 'CPU':
            raise ValueError('This separately named OmniVoice runtime uses CPU with AVX2 and FMA.')
        if destination == cpu_root or destination.is_relative_to(cpu_root):
            raise ValueError('Choose a private voice-profile folder outside the prepared CPU runtime.')
    parent = checked_directory(destination.parent).stat()
    with TemporaryDirectory(prefix='.omnivoice-profile-', dir=destination.parent) as temp:
        stage = Path(temp) / 'profile'
        stage.mkdir()
        with _runtime(toolkit, cancelled, runtime=runtime) as (root, python, python_sha, available):
            if cpu:
                _cpu.check_cpu(python, run=_run, env=offline_environment(), cancelled=cancelled)
            settings = {'profile_format': 2, 'toolkit_root': str(root), 'owner_authorized': True, 'device': device,
                        'languages': list(_languages(languages, available)), 'interpreter_sha256': python_sha,
                        'runtime': runtime}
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
        if 'runtime_family' in cfg:
            from .omnivoice_avx2 import runtime_id
            with profile_runtime(manifest, cancelled) as (_, _, _, codes):
                _languages(languages, frozenset(codes))
            return {'engine': ENGINE, 'revision': manifest.revision, 'manifest_sha256': manifest.manifest_sha256,
                    'local_profile_id': self.profile_id, 'adapter': 'omnivoice-avx2-fma-1',
                    'runtime_family': cfg['runtime_family'], 'runtime': runtime_id()}
        with _runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                      runtime=cfg['runtime']) as (_, _, _, codes):
            _languages(languages, codes)
        return {'engine': ENGINE, 'revision': manifest.revision, 'manifest_sha256': manifest.manifest_sha256,
                'local_profile_id': self.profile_id,
                'adapter': 'kx47-omnivoice-cpu-avx2-1' if cfg['runtime'] == _cpu.RUNTIME_ID else 'kx47-omnivoice-4'}

    def synthesize_admitted(self, text, output, *, resource_lease, **settings):
        return self.synthesize(text, output, resource_lease=resource_lease, **settings)

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False, resource_lease=None):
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
        if 'runtime_family' in cfg:
            from .omnivoice_avx2 import synthesize as synthesize_avx2
            return synthesize_avx2(self, manifest, languages, text, output, voice=voice,
                language=locale, volume=volume, cancelled=cancelled, resource_lease=resource_lease)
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
            # Registration admission also verifies the complete runtime. Keep
            # its descriptor set sequential while retaining the output reader.
            with ExitStack() as output_guard:
                with _runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                              runtime=cfg['runtime']) as (root, python, _, codes):
                    _languages(languages, codes)
                    cpu = cfg['runtime'] == _cpu.RUNTIME_ID
                    if cpu:
                        _cpu.check_cpu(python, run=_run, env=env, cancelled=cancelled)
                    # Re-admit both private copies after runtime checks and retain
                    # their readers until the child settles, as in direct OpenVoice.
                    with ExitStack() as guard:
                        for name in (_WAV, _TRANSCRIPT):
                            candidate = stage / name
                            guard.enter_context(verified_reader(candidate))
                            if digest_file(candidate, cancelled=cancelled, max_bytes=_REF_BYTES) != assets[name]:
                                raise ModelManifestError('A staged OmniVoice reference changed before launch.')
                        command = ([python, '-I', '-B', '-X', 'utf8', '-c'] if cpu
                                   else [python, '-I', '-B', '-c'])
                        _run([*command, _WORKER, root / _SCRIPT, _ASSETS[_SCRIPT],
                              root / _MODELS, root / (_cpu.NATIVE if cpu else _NATIVE), device, locale,
                              '1' if device == 'CPU' else '2', ready],
                             data=text.encode('utf-8'), cwd=stage, env=env, output=ready, timeout=600, cancelled=cancelled)
                    # Retain exact output identity through geometry, gain and
                    # registration checks; publication admits that same identity.
                    raw_stat = regular_file(ready)
                    output_guard.enter_context(verified_reader(ready, expected_identity=file_identity(raw_stat)))
                    info = _wave_info(ready, cancelled=cancelled)
                    if (info['sample_rate'], info['channels']) != (24000, 1) or not 1 <= info['frames'] <= 120 * 24000:
                        raise ModelManifestError('Unexpected OmniVoice output geometry.')
                    output_identity = _replacement_identity(raw_stat)
                    if volume < 1:
                        adjusted = stage / 'gain.wav'
                        _apply_pcm16_gain(ready, adjusted, volume, cancelled)
                        adjusted_stat = regular_file(adjusted)
                        output_guard.enter_context(verified_reader(adjusted, expected_identity=file_identity(adjusted_stat)))
                        if _wave_info(adjusted, cancelled=cancelled) != info:
                            raise ModelManifestError('OmniVoice gain changed output geometry.')
                        ready = adjusted
                        output_identity = _replacement_identity(adjusted_stat)
                current, _ = self._selected(voice, cancelled)
                if current.manifest_sha256 != manifest.manifest_sha256:
                    raise ModelManifestError('The registration changed during local synthesis.')
            _cancelled(cancelled)
            if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                raise ModelManifestError('The output folder changed during local synthesis.')
            publish_noreplace(ready, output, cancelled=cancelled,
                              expected_stage_identity=output_identity,
                              expected_parent_identity=(parent.st_dev, parent.st_ino))
        return output
