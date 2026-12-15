"""Use the reviewed local KX-47 GGUF runtime as a registered Studio voice."""
from contextlib import ExitStack, contextmanager
import csv
import io
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .engines import EngineUnavailable, Voice, _apply_pcm16_gain, _cancelled, _number, _output, _request, _run, _wave_info
from .jobs import (_json_bytes, _replacement_identity, atomic_json, checked_directory,
                   file_identity, publish_noreplace, regular_file, sha256_file, verified_reader)
from .kx47_voice_profile import _copy_input
from .model_manifest import LocalModelManifest, ModelManifestError, digest_file, local_path, offline_environment
from .models import digest, text
from . import omnivoice_cpu_runtime as _cpu
from ..native_file_metadata import stream_change_time
from ..progress import without_progress_observers


ENGINE = 'kx47-omnivoice'
_WAV, _TRANSCRIPT = 'sample.wav', 'sample.txt'
_REF_BYTES = 2 * 1024**2
_SCRIPT = 'Багатомовне ядро/Runtime/unified_model.py'
_CATALOG = 'Багатомовне ядро/omnivoice_languages.tsv'
_MODELS = 'Моделі/GGUF'
_NATIVE = 'Інструменти/OmniVoiceVulkan'
_CPU_NATIVE = 'Інструменти/OmniVoiceCPU'
_AVX2_NATIVE = 'Інструменти/OmniVoiceCPUAVX2'
# RES-02 reproducible producer 47221659574; guarded inference 47232455561.
_AVX2_DLL_SHA256 = '6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65'
_AVX2_OBSERVER_SHA256 = '653ffbfbf3b43dbb613a7483a149707642fd10c335333ddf6d2b2da95773849e'
# Two reproducible Windows builds and native ABI acceptance: run 47145374195.
_CPU_DLL_SHA256 = 'b119b3335bb17a4d16971ccf6165e32b7981a7f3f01b6a44210817d4c7765665'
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
_AVX2_MAX_TEXT = 200
_AVX2_STEPS = 16
_LEGACY_STEPS = 8


def _synthesis_policy(native):
    # Only the independently exercised AVX2 pack receives the new policy.
    if native == _AVX2_NATIVE:
        return _AVX2_MAX_TEXT, _AVX2_STEPS
    return _MAX_TEXT, _LEGACY_STEPS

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


# The pure receipt contract is received from the exact RES-02 reviewed
# res02_omnivoice_avx2.py at 4658ac9ef4ced69ac942e8ba5a32c1686402711c.
REQUIRED_LEAF1 = sum(1 << bit for bit in (0, 9, 12, 19, 20, 26, 27, 28))
REQUIRED_LEAF7 = 1 << 5
AVX2_OBSERVER_SHA256 = '@AVX2_OBSERVER_SHA256@'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_capabilities(value, *, expected_process_mask=None):
    keys = {'schema', 'kind', 'pid', 'processor_group', 'process_mask', 'system_mask',
            'process_mask_after', 'system_mask_after', 'thread_mask_before',
            'thread_mask_after', 'processors'}
    require(type(value) is dict and set(value) == keys
            and value['schema'] == 1 and type(value['schema']) is int
            and value['kind'] == 'windows-avx2-os-state', 'Wrong native capability receipt.')
    for key in ('pid', 'process_mask', 'system_mask', 'process_mask_after',
                'system_mask_after', 'thread_mask_before', 'thread_mask_after'):
        require(type(value[key]) is int and 0 < value[key] < 2**64,
                'Malformed native CPU observation: ' + key)
    require(type(value['processor_group']) is int and 0 <= value['processor_group'] < 64,
            'Unsupported processor group observation.')
    mask, system = value['process_mask'], value['system_mask']
    require(not mask & ~system and value['process_mask_after'] == mask
            and value['system_mask_after'] == system
            and value['thread_mask_before'] == value['thread_mask_after']
            and not value['thread_mask_before'] & ~mask,
            'Capability observation changed actual affinity.')
    if expected_process_mask is not None:
        require(type(expected_process_mask) is int and expected_process_mask == mask,
                'The capability child did not inspect its actual loading process affinity.')
    rows = value['processors']
    bits = [i for i in range(64) if mask & (1 << i)]
    require(type(rows) is list and len(rows) == len(bits), 'Missing permitted processor observations.')
    for bit, row in zip(bits, rows):
        require(type(row) is dict and set(row) ==
                {'bit', 'maximum_leaf', 'leaf1_ecx', 'leaf7_ebx', 'xgetbv_called', 'xcr0'},
                'Malformed per-processor capability evidence.')
        require(type(row['bit']) is int and row['bit'] == bit
                and type(row['maximum_leaf']) is int and 7 <= row['maximum_leaf'] < 2**32,
                'The CPUID observation is missing or belongs to another processor.')
        for key in ('leaf1_ecx', 'leaf7_ebx'):
            require(type(row[key]) is int and 0 <= row[key] < 2**32, 'Malformed CPUID register.')
        require(row['leaf1_ecx'] & REQUIRED_LEAF1 == REQUIRED_LEAF1
                and row['leaf7_ebx'] & REQUIRED_LEAF7 == REQUIRED_LEAF7,
                'A permitted processor lacks the explicit AVX2/FMA instruction capability.')
        require(row['xgetbv_called'] is True and type(row['xcr0']) is int
                and 0 <= row['xcr0'] < 2**64 and row['xcr0'] & 6 == 6,
                'Windows has not enabled both XMM and YMM state for this processor.')
    return value


def _avx2_affinity(kernel, process):
    from ctypes import wintypes
    allowed, system = ctypes.c_size_t(), ctypes.c_size_t()
    require(kernel.GetProcessAffinityMask(process, ctypes.byref(allowed), ctypes.byref(system)),
            'Cannot recheck the optimized worker CPU mask.')
    count = wintypes.USHORT(64)
    groups = (wintypes.USHORT * 64)()
    kernel.GetProcessGroupAffinity.argtypes = (wintypes.HANDLE,
        ctypes.POINTER(wintypes.USHORT), ctypes.POINTER(wintypes.USHORT))
    kernel.GetProcessGroupAffinity.restype = wintypes.BOOL
    require(kernel.GetProcessGroupAffinity(process, ctypes.byref(count), groups)
            and count.value == 1 and 0 <= groups[0] < 64,
            'The optimized worker requires a single observed processor group.')
    require(allowed.value and not allowed.value & ~system.value,
            'The optimized worker has an invalid CPU mask.')
    return allowed.value, system.value, groups[0]


def _avx2_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate key in native capability observation.')
        result[key] = value
    return result


def _avx2_guard(native, kernel, process, expected_mask):
    import json
    import subprocess
    before = _avx2_affinity(kernel, process)
    require(before[0] == expected_mask, 'The optimized worker CPU mask changed before inspection.')
    observer = Path(native) / 'capability.exe'
    require(observer.is_absolute(), 'Use the authenticated local capability executable.')
    with observer.open('rb') as stream:
        raw = stream.read(23041)
    require(len(raw) == 23040 and sha256(raw).hexdigest() == AVX2_OBSERVER_SHA256,
            'The reviewed baseline capability executable changed.')
    # The parent runtime retains exact readers for both executable and DLL.
    # This one fixed child is launched before any third-party code and remains
    # inside the existing owned Windows job. No breakaway or shell is allowed.
    result = subprocess.run([str(observer)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
        cwd=str(Path.cwd()), timeout=15, check=False,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    require(result.returncode == 0 and not result.stderr and 0 < len(result.stdout) <= 32768,
            'The native capability observation failed.')
    receipt = validate_capabilities(json.loads(result.stdout, object_pairs_hook=_avx2_pairs),
                                    expected_process_mask=before[0])
    require(receipt['system_mask'] == before[1] and receipt['processor_group'] == before[2],
            'The capability child observed another processor group or system mask.')
    require(_avx2_affinity(kernel, process) == before,
            'The optimized worker CPU mask changed during inspection.')
    return before

optimized = Path(native).name == '@AVX2_DIR@'
if optimized and (device != 'CPU' or sys.platform != 'win32'
                  or ctypes.sizeof(ctypes.c_void_p) != 8):
    raise RuntimeError('The optimized OmniVoice pack requires Windows x64 CPU execution.')
if not optimized:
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
    requested = int(slots)
    # The CPU worker must not silently run with fewer slots than requested.
    # Keep the existing Vulkan path unchanged.
    if device == 'CPU' and (not 1 <= requested <= 2 or not allowed.value
                            or allowed.value & ~system.value):
        raise RuntimeError('The worker cannot obtain the requested CPU budget.')
    for _ in range(requested):
        mask |= remaining & -remaining
        remaining &= remaining - 1
    if device == 'CPU' and mask.bit_count() != requested:
        raise RuntimeError('The worker cannot obtain the requested CPU budget.')
    if not mask or not kernel.SetProcessAffinityMask(process, mask):
        raise RuntimeError('Could not apply the worker CPU budget.')
    if device == 'CPU':
        actual, current_system = ctypes.c_size_t(), ctypes.c_size_t()
        if (not kernel.GetProcessAffinityMask(process, ctypes.byref(actual), ctypes.byref(current_system))
                or actual.value != mask or actual.value & ~current_system.value):
            raise RuntimeError('Could not verify the applied worker CPU budget.')
if optimized:
    avx2_state = _avx2_guard(native, kernel, process, mask)
    # From here onwards even the optimized worker forbids Python subprocesses.
    sys.addaudithook(offline)
segment_limit = @AVX2_MAX_TEXT@ if optimized else @MAX_TEXT@
raw = sys.stdin.buffer.read(4 * segment_limit + 1)
if len(raw) > 4 * segment_limit:
    raise ValueError('Choose a short OmniVoice speech segment.')
text = raw.decode('utf-8')
if not 1 <= len(text) <= segment_limit:
    raise ValueError('Choose a short OmniVoice speech segment.')
import numpy as np
namespace = {'__name__': '_kx47_omnivoice', '__file__': script}
exec(compile(source, script, 'exec'), namespace)
if optimized:
    require(_avx2_affinity(kernel, process) == avx2_state,
            'The optimized worker CPU mask changed before the pinned loader opens the DLL.')
model = namespace['UnifiedVoiceModel'](Path(models), Path.cwd(), Path(native), device=device)
try:
    samples, rate = model.synthesize('sample', language, text, steps=(@AVX2_STEPS@ if optimized else @LEGACY_STEPS@))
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
'''.replace('@AVX2_OBSERVER_SHA256@', _AVX2_OBSERVER_SHA256).replace(
    '@AVX2_DIR@', Path(_AVX2_NATIVE).name).replace(
    '@AVX2_MAX_TEXT@', str(_AVX2_MAX_TEXT)).replace('@MAX_TEXT@', str(_MAX_TEXT)).replace(
    '@AVX2_STEPS@', str(_AVX2_STEPS)).replace('@LEGACY_STEPS@', str(_LEGACY_STEPS))


# The sealed portable CPU inventory has its own verified capability contract.
# Do not route it through the distinct legacy AVX2 observer worker by folder name.
_PORTABLE_CPU_WORKER = r'''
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
    requested = int(slots)
    # Preserve the canonical verified CPU-budget contract for the separately
    # sealed portable worker, without routing it through the legacy observer.
    if device == 'CPU' and (not 1 <= requested <= 2 or not allowed.value
                            or allowed.value & ~system.value):
        raise RuntimeError('The worker cannot obtain the requested CPU budget.')
    for _ in range(requested):
        mask |= remaining & -remaining
        remaining &= remaining - 1
    if device == 'CPU' and mask.bit_count() != requested:
        raise RuntimeError('The worker cannot obtain the requested CPU budget.')
    if not mask or not kernel.SetProcessAffinityMask(process, mask):
        raise RuntimeError('Could not apply the worker CPU budget.')
    if device == 'CPU':
        actual, current_system = ctypes.c_size_t(), ctypes.c_size_t()
        if (not kernel.GetProcessAffinityMask(process, ctypes.byref(actual), ctypes.byref(current_system))
                or actual.value != mask or actual.value & ~current_system.value):
            raise RuntimeError('Could not verify the applied worker CPU budget.')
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

def _worker_cpu_slots(device, native):
    # The separately reviewed baseline and AVX2 CPU packs use the same broker.
    # Do not increase unbrokered work or change the legacy/Vulkan route.
    if device != 'CPU':
        return '2'
    if native not in (_CPU_NATIVE, _AVX2_NATIVE):
        return '1'
    from ..operations.broker import current_cpu_allowance
    allowed = current_cpu_allowance()
    if allowed == 0:
        raise EngineUnavailable('The active local resource reservation has no CPU slots.')
    return '2' if allowed is not None and allowed >= 2 else '1'


def _interpreter(root):
    return root / '.venv-host' / 'Scripts' / 'python.exe'


def _worker_environment(stage):
    env = offline_environment()
    env.update(TEMP=str(stage), TMP=str(stage), OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1',
               MKL_NUM_THREADS='1')
    return env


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
    codes = set()
    try:
        rows = csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline=''),
                              delimiter='\t', strict=True)
        fields = rows.fieldnames or []
        if (fields.count('language_id') != 1 or len(fields) != len(set(fields))
                or not all(fields)):
            raise ValueError('The OmniVoice language catalog has an invalid header.')
        for row in rows:
            if None in row or any(value is None for value in row.values()):
                raise ValueError('The OmniVoice language catalog has an invalid row.')
            code = row['language_id']
            if _language(code) != code or code in codes:
                raise ValueError('The OmniVoice language catalog contains a duplicate or noncanonical ID.')
            codes.add(code)
            if len(codes) > 1024:
                raise ValueError('The OmniVoice language count exceeds the profile limit.')
    except csv.Error as exc:
        raise ValueError('The OmniVoice language catalog has invalid TSV syntax.') from exc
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


def _runtime_spec(device=None, *, runtime_sha=None, root=None):
    """Select a pinned inventory; existing manifests never auto-switch packs."""
    cpu = {name: checksum for name, checksum in _ASSETS.items()
           if not name.startswith(_NATIVE + '/')}
    optimized = dict(cpu)
    cpu[_CPU_NATIVE + '/libomnivoice.dll'] = _CPU_DLL_SHA256
    optimized[_AVX2_NATIVE + '/libomnivoice.dll'] = _AVX2_DLL_SHA256
    optimized[_AVX2_NATIVE + '/capability.exe'] = _AVX2_OBSERVER_SHA256
    if runtime_sha is None:
        # Keep the existing CPU preference when both variants are present.
        # An owner may select the separate AVX2-only toolkit for new enrollment.
        if device == 'CPU' and root is not None:
            if os.path.lexists(Path(root) / _CPU_NATIVE):
                return _CPU_NATIVE, cpu
            if os.path.lexists(Path(root) / _AVX2_NATIVE):
                return _AVX2_NATIVE, optimized
        return _NATIVE, _ASSETS
    if runtime_sha == digest(_ASSETS):
        return _NATIVE, _ASSETS
    if device == 'CPU' and runtime_sha == digest(cpu):
        return _CPU_NATIVE, cpu
    if device == 'CPU' and runtime_sha == digest(optimized):
        return _AVX2_NATIVE, optimized
    raise ModelManifestError('The OmniVoice runtime identity is not reviewed for this device; choose an exact reviewed runtime profile.')


@contextmanager
def _runtime(root, cancelled, *, interpreter_sha=None, device=None, runtime_sha=None, runtime=None):
    _cancelled(cancelled)
    root = checked_directory(local_path(root))
    if runtime is not None:
        if runtime_sha is not None and runtime_sha != runtime:
            raise ModelManifestError('The selected OmniVoice runtime identities disagree.')
        runtime_sha = runtime
    if runtime_sha is None and _cpu.selected(root):
        runtime_sha = _cpu.RUNTIME_ID
    if runtime_sha == _cpu.RUNTIME_ID:
        if device is not None and device != 'CPU':
            raise ModelManifestError('The reviewed portable OmniVoice runtime requires CPU.')
        with _cpu.verified_runtime(root, cancelled, interpreter_sha=interpreter_sha) as (
                selected_root, python, python_sha, catalog):
            yield selected_root, python, python_sha, _catalog(catalog)
        return
    native, assets = _runtime_spec(device, runtime_sha=runtime_sha)
    def verify_dll_inventory():
        if os.name != 'nt' and native not in (_CPU_NATIVE, _AVX2_NATIVE):
            return
        expected_dlls = {Path(name).name for name in assets if name.startswith(native + '/')
                         and Path(name).suffix.casefold() == '.dll'}
        if {path.name for path in checked_directory(root / native).iterdir()
                if path.suffix.casefold() == '.dll'} != expected_dlls:
            raise ModelManifestError('The KX-47 OmniVoice DLL set differs from the reviewed package.')
    verify_dll_inventory()
    python = local_path(_interpreter(root))
    with ExitStack() as stack:
        stack.enter_context(verified_reader(python))
        python_sha = digest_file(python, cancelled=cancelled)
        if interpreter_sha is not None and python_sha != interpreter_sha:
            raise ModelManifestError('The reviewed local Python executable changed.')
        streams = {}
        for component, expected in assets.items():
            path = local_path(root / component)
            info = regular_file(path)
            streams[component] = stack.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            if digest_file(path, cancelled=cancelled, max_bytes=1024**3) != expected:
                raise ModelManifestError('The reviewed OmniVoice file changed: ' + Path(component).name)
        codes = _catalog(streams[_CATALOG])
        _cancelled(cancelled)
        verify_dll_inventory()
        yield root, python, python_sha, codes
        _cancelled(cancelled)
        verify_dll_inventory()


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
            or type(cfg['runtime']) is not str
            or (not portable and cfg['runtime'] != digest(_ASSETS))
            or (cpu and (not portable or cfg['device'] != 'CPU'))
            or manifest.revision != digest({'files': dict(manifest.files), 'settings': cfg})):
        raise ModelManifestError('Choose an authorized profile for the reviewed personal OmniVoice GGUF package.')
    if not cpu:
        _runtime_spec(cfg['device'], runtime_sha=cfg['runtime'])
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
                      device=cfg['device'], runtime=cfg['runtime']) as selected:
            yield selected


def portable_binding(manifest):
    """Keep v2 scene links portable while each installation is verified locally."""
    cfg = manifest.settings
    if cfg.get('profile_format') != 2:
        return None
    return digest({'profile_format': 2, 'name': manifest.model_id, 'files': dict(manifest.files),
                   'languages': sorted(cfg['languages']), 'runtime': cfg['runtime']})


def prepare_profile(recording, transcript, toolkit, destination, *, name, languages, device, authorized,
                    cancelled=lambda: False, return_manifest_sha=False, runtime_sha=None):
    """Prepare a private profile; optionally return its exact intended manifest SHA."""
    from .media_conversion import _cancellation_queries
    _, content_cancelled = _cancellation_queries(cancelled, None)
    _cancelled(cancelled)
    if type(return_manifest_sha) is not bool:
        raise ValueError('Choose an explicit manifest receipt mode.')
    if authorized is not True:
        raise PermissionError('Confirm permission to use this reference and the personal OmniVoice weights.')
    if type(device) is str and device == 'CPU-AVX2':
        if runtime_sha is not None:
            raise ModelManifestError('Choose the explicit AVX2 runtime family without a legacy runtime identity.')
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
    if cpu:
        if runtime_sha is not None and runtime_sha != _cpu.RUNTIME_ID:
            raise ModelManifestError('The prepared CPU runtime differs from the selected runtime identity.')
        runtime = _cpu.RUNTIME_ID
        cpu_root = checked_directory(local_path(toolkit))
        if device != 'CPU':
            raise ValueError('This separately named OmniVoice runtime uses CPU with AVX2 and FMA.')
        if destination == cpu_root or destination.is_relative_to(cpu_root):
            raise ValueError('Choose a private voice-profile folder outside the prepared CPU runtime.')
    else:
        _, assets = _runtime_spec(device, runtime_sha=runtime_sha, root=local_path(toolkit))
        runtime = digest(assets)
    parent = checked_directory(destination.parent).stat()
    with TemporaryDirectory(prefix='.omnivoice-profile-', dir=destination.parent) as temp:
        stage = Path(temp) / 'profile'
        stage.mkdir()
        with _runtime(toolkit, cancelled, device=device, runtime=runtime) as (root, python, python_sha, available):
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
        # A newly prepared private profile owns its own bytes. An identical
        # hard-linked asset is not an independent copy, and a substituted huge
        # file must not consume the generic model-weight verification budget.
        prepared.verify(require_complete=True, require_unlinked=True,
                        max_asset_bytes=_REF_BYTES + 16000, cancelled=cancelled)
        stage_identity = _replacement_identity(checked_directory(stage).lstat())
        _cancelled(cancelled)
        if not os.path.samestat(parent, checked_directory(destination.parent).stat()):
            raise ModelManifestError('The selected profile directory changed during preparation.')

        def publication_cancelled():
            # The publisher invokes the observer before admission and again
            # after flushing. Recheck the bounded private files after each
            # invocation: in-place mutations need not change directory stat.
            _cancelled(cancelled)
            with without_progress_observers():
                prepared.verify(require_complete=True, require_unlinked=True,
                                max_asset_bytes=_REF_BYTES + 16000, cancelled=content_cancelled)
                _cancelled(content_cancelled)
            return False

        publish_noreplace(stage, destination, cancelled=publication_cancelled,
                          expected_stage_identity=stage_identity,
                          expected_parent_identity=(parent.st_dev, parent.st_ino))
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

    def _current_registration(self, manifest):
        """Recheck local authority after callbacks without reopening model weights."""
        try:
            profile = self.store.snapshot().profile(self.profile_id)
        except ValueError as exc:
            raise ModelManifestError('The registration changed during OmniVoice use.') from exc
        if (not profile.enabled or profile.engine != ENGINE
                or profile.manifest_sha256 != manifest.manifest_sha256):
            raise ModelManifestError('The registration changed during OmniVoice use.')
        return profile

    def voices(self, *, cancelled=lambda: False):
        manifest, languages = self._selected(self.voice_id, cancelled)
        profile = self._current_registration(manifest)
        return (Voice(self.voice_id, profile.name, languages, self.id, controls=('volume',),
                      license=manifest.license, revision=manifest.revision),)


    def _profile_segment_limit(self, manifest):
        cfg = manifest.settings
        # The explicit family and sealed portable worker retain their separate
        # ABI and existing limit. Only the legacy optimized pack changes.
        if 'runtime_family' in cfg or cfg['runtime'] == _cpu.RUNTIME_ID:
            return _MAX_TEXT
        native, _ = _runtime_spec(cfg['device'], runtime_sha=cfg['runtime'])
        return _synthesis_policy(native)[0]

    def segment_limit(self, voice, *, cancelled=lambda: False):
        manifest, _ = self._selected(voice, cancelled)
        limit = self._profile_segment_limit(manifest)
        self._current_registration(manifest)
        return limit

    def cache_identity(self, voice, *, cancelled=lambda: False):
        # Do not reuse takes admitted before final PCM content verification.
        # Keep receiver-specific keys distinct from canonical revisions and
        # retain separate identities for the four existing synthesis routes.
        manifest, languages = self._selected(voice, cancelled)
        cfg = manifest.settings
        if 'runtime_family' in cfg:
            from .omnivoice_avx2 import runtime_id
            with profile_runtime(manifest, cancelled) as (_, _, _, codes):
                _languages(languages, frozenset(codes))
            self._current_registration(manifest)
            return {'engine': ENGINE, 'revision': manifest.revision, 'manifest_sha256': manifest.manifest_sha256,
                    'local_profile_id': self.profile_id, 'adapter': 'omnivoice-avx2-fma-5',
                    'runtime_family': cfg['runtime_family'], 'runtime': runtime_id()}
        with _runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                      device=cfg['device'], runtime=cfg['runtime']) as (_, _, _, codes):
            _languages(languages, codes)
        identity = {'engine': ENGINE, 'revision': manifest.revision, 'manifest_sha256': manifest.manifest_sha256,
                    'local_profile_id': self.profile_id,
                    'adapter': 'kx47-omnivoice-cpu-avx2-5' if cfg['runtime'] == _cpu.RUNTIME_ID else 'kx47-omnivoice-8'}
        if cfg['runtime'] != _cpu.RUNTIME_ID:
            native, _ = _runtime_spec(cfg['device'], runtime_sha=cfg['runtime'])
            if native == _AVX2_NATIVE:
                limit, steps = _synthesis_policy(native)
                identity.update(adapter='kx47-omnivoice-8-avx2-quality',
                                synthesis_steps=steps, segment_limit=limit)
        self._current_registration(manifest)
        return identity

    def synthesize_admitted(self, text, output, *, resource_lease, **settings):
        return self.synthesize(text, output, resource_lease=resource_lease, **settings)

    def synthesize(self, text, output, *, voice, language='en', rate=0, pitch=0, volume=1,
                   cancelled=lambda: False, resource_lease=None):
        from .media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, None)
        _cancelled(cancelled)
        _request(text, language, rate, pitch, volume)
        if rate or pitch:
            raise EngineUnavailable('This OmniVoice adapter uses Studio processing for tempo and pitch.')
        volume = _number(volume, 0, 1, 'Speech volume')
        manifest, languages = self._selected(voice, cancelled)
        locale = _language(language)
        if locale not in languages:
            raise EngineUnavailable('Choose an explicit language declared by this OmniVoice voice.')
        limit = self._profile_segment_limit(manifest)
        if len(text) > limit:
            raise ValueError(f'OmniVoice renders at most {limit} characters per segment.')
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
            env = _worker_environment(stage)
            device = cfg['device']
            # Registration admission also verifies the complete runtime. Keep
            # its descriptor set sequential while retaining the output reader.
            with ExitStack() as output_guard:
                with _runtime(cfg['toolkit_root'], cancelled, interpreter_sha=cfg['interpreter_sha256'],
                              device=device, runtime=cfg['runtime']) as (root, python, _, codes):
                    _languages(languages, codes)
                    cpu = cfg['runtime'] == _cpu.RUNTIME_ID
                    if cpu:
                        _cpu.check_cpu(python, run=_run, env=env, cancelled=cancelled)
                        worker, native, runtime_assets = _PORTABLE_CPU_WORKER, _cpu.NATIVE, _ASSETS
                        slots = '1'
                    else:
                        worker = _WORKER
                        native, runtime_assets = _runtime_spec(device, runtime_sha=cfg['runtime'])
                        slots = _worker_cpu_slots(device, native)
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
                        _run([*command, worker, root / _SCRIPT, runtime_assets[_SCRIPT],
                              root / _MODELS, root / native, device, locale, slots, ready],
                             data=text.encode('utf-8'), cwd=stage, env=env, output=ready, timeout=600, cancelled=cancelled)
                    # Retain exact output identity through geometry, gain and
                    # registration checks; publication admits that same identity.
                    raw_stat = regular_file(ready)
                    output_reader = output_guard.enter_context(verified_reader(ready, expected_identity=file_identity(raw_stat)))
                    output_change_time = stream_change_time(output_reader)
                    raw_path = ready
                    raw_identity = _replacement_identity(raw_stat)
                    raw_change_time = output_change_time
                    info = _wave_info(ready, cancelled=cancelled)
                    if (info['sample_rate'], info['channels']) != (24000, 1) or not 1 <= info['frames'] <= 120 * 24000:
                        raise ModelManifestError('Unexpected OmniVoice output geometry.')
                    # Independently admit the raw WAV at the parent boundary.
                    # A zero-filled worker artifact must not become a successful
                    # take, even when the requested gain is an intentional mute.
                    from .ffmpeg import measure_peak
                    from .jobs import RenderCancelled
                    try:
                        signal = measure_peak(ready, cancelled=cancelled)
                    except RenderCancelled as exc:
                        raise InterruptedError('Speech operation cancelled.') from exc
                    if signal['peak'] == 0:
                        raise EngineUnavailable('OmniVoice returned silent PCM.')
                    output_identity = _replacement_identity(raw_stat)
                    if volume < 1:
                        adjusted = stage / 'gain.wav'
                        _apply_pcm16_gain(ready, adjusted, volume, cancelled)
                        adjusted_stat = regular_file(adjusted)
                        output_reader = output_guard.enter_context(verified_reader(adjusted, expected_identity=file_identity(adjusted_stat)))
                        output_change_time = stream_change_time(output_reader)
                        if _wave_info(adjusted, cancelled=cancelled) != info:
                            raise ModelManifestError('OmniVoice gain changed output geometry.')
                        ready = adjusted
                        output_identity = _replacement_identity(adjusted_stat)
                    output_sha256 = sha256_file(ready, cancelled=lambda: _cancelled(cancelled),
                                                expected_identity=output_identity[:5])
                current, _ = self._selected(voice, cancelled)
                if current.manifest_sha256 != manifest.manifest_sha256:
                    raise ModelManifestError('The registration changed during local synthesis.')
            # Windows readers close before the writable publication flush.
            # Bind exact bytes as well as native ChangeTime across callbacks.
            def publication_cancelled():
                _cancelled(cancelled)
                with without_progress_observers():
                    self._current_registration(manifest)
                    # Hold the original and gain PCM while re-admitting the
                    # pinned runtime and private profile. Release before the
                    # publisher opens its writable flush handle on Windows.
                    outputs = [(raw_path, raw_identity, raw_change_time)]
                    if ready != raw_path:
                        outputs.append((ready, output_identity, output_change_time))
                    with ExitStack() as publication_guard:
                        streams = []
                        for path, identity, change_time in outputs:
                            if _replacement_identity(regular_file(path)) != identity:
                                raise ModelManifestError('Publication stage changed before admission.')
                            stream = publication_guard.enter_context(
                                verified_reader(path, expected_identity=identity[:5]))
                            if stream_change_time(stream) != change_time:
                                raise ModelManifestError('OmniVoice output changed after validation.')
                            streams.append((stream, change_time))
                        with _runtime(cfg['toolkit_root'], content_cancelled,
                                      interpreter_sha=cfg['interpreter_sha256'],
                                      device=device, runtime=cfg['runtime']) as (_, _, _, codes):
                            _languages(languages, codes)
                        manifest.verify(require_complete=True, require_unlinked=True,
                                        max_asset_bytes=_REF_BYTES + 16000, cancelled=content_cancelled)
                        self._current_registration(manifest)
                        if any(stream_change_time(stream) != change_time
                               for stream, change_time in streams):
                            raise ModelManifestError('OmniVoice output changed after validation.')
                        if sha256_file(ready, expected_identity=output_identity[:5],
                                       cancelled=lambda: _cancelled(content_cancelled)) != output_sha256:
                            raise ModelManifestError('OmniVoice output changed after validation.')
                        _cancelled(content_cancelled)
                return False

            publication_cancelled()
            if not os.path.samestat(parent, checked_directory(output.parent).stat()):
                raise ModelManifestError('The output folder changed during local synthesis.')
            publish_noreplace(ready, output, cancelled=publication_cancelled,
                              expected_stage_identity=output_identity,
                              expected_parent_identity=(parent.st_dev, parent.st_ino))
        return output
