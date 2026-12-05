"""Exact separate OmniVoice AVX2/FMA family; no import-time native operation.

ABI declarations and bounded render/affinity functions are retained from the
qualified f724/4658 source. The current product still requires its own source
and installed saved-profile qualification before any delivery claim.
"""
from __future__ import annotations

from array import array
from contextlib import contextmanager
import ctypes as C
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import wave

from . import omnivoice_avx2_languages as catalog

FAMILY = 'resonance-omnivoice-avx2-fma-v1'
VERSION = 'a5bd24f6b675 (2026-11-13)'
NATIVE_LANGUAGE_COUNT = 646
LANGUAGES = catalog.declared_ids()
RATE = 24000
MAX_SAMPLES = 120 * RATE
MAX_REFERENCE_SAMPLES = 30 * RATE
MAX_CODES = 16 * 1024**2
CANCEL = C.CFUNCTYPE(C.c_bool, C.c_void_p)
REQUIRED_LEAF1 = (1 << 12) | (1 << 26) | (1 << 27) | (1 << 28)
REQUIRED_LEAF7 = 1 << 5
MAX_CAPABILITY_BYTES = 65536
TOOLKIT_MANIFEST = 'toolkit.json'
TOOLKIT_SETTINGS = {'runtime_family': FAMILY,
                    'producer_commit': 'f72400e646a550d70cf5d77b1170c7ea9c559337',
                    'model_revision': '361609388ae572a820d085185bbbe2a2aac4b30e'}
ASSETS = {
    "native/libomnivoice.dll": {
        "bytes": 2716672,
        "sha256": "6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65"
    },
    "native/capability.exe": {
        "bytes": 23040,
        "sha256": "653ffbfbf3b43dbb613a7483a149707642fd10c335333ddf6d2b2da95773849e"
    },
    "models/omnivoice-base-Q4_K_M.gguf": {
        "bytes": 407485216,
        "sha256": "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6"
    },
    "models/omnivoice-tokenizer-Q4_K_M.gguf": {
        "bytes": 252474112,
        "sha256": "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d"
    },
    "notices/LICENSE-omnivoice.txt": {
        "bytes": 1087,
        "sha256": "cddbecd5db98ec5bd44af3e7221b6d44c3e9fed1c92940a3be5b0080c9b86475"
    },
    "notices/LICENSE-ggml.txt": {
        "bytes": 1078,
        "sha256": "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d"
    }
}
COMPILED_LAYOUT = {
    "abi": 4,
    "pointer_bytes": 8,
    "structures": {
        "ov_audio": {
            "alignment": 8,
            "offsets": {
                "channels": 16,
                "n_samples": 8,
                "sample_rate": 12,
                "samples": 0
            },
            "size": 24
        },
        "ov_init_params": {
            "alignment": 8,
            "offsets": {
                "abi_version": 0,
                "clamp_fp16": 25,
                "codec_path": 16,
                "device": 32,
                "model_path": 8,
                "use_fa": 24
            },
            "size": 40
        },
        "ov_tts_params": {
            "alignment": 8,
            "offsets": {
                "T_override": 32,
                "abi_version": 0,
                "cancel": 128,
                "cancel_user_data": 136,
                "chunk_duration_sec": 36,
                "chunk_threshold_sec": 40,
                "denoise": 44,
                "dump_dir": 120,
                "instruct": 24,
                "lang": 16,
                "mg_class_temperature": 68,
                "mg_guidance_scale": 52,
                "mg_layer_penalty_factor": 60,
                "mg_num_step": 48,
                "mg_position_temperature": 64,
                "mg_seed": 72,
                "mg_t_shift": 56,
                "on_chunk": 144,
                "on_chunk_user_data": 152,
                "postproc": 160,
                "preprocess_prompt": 45,
                "ref_T": 88,
                "ref_audio_24k": 96,
                "ref_audio_tokens": 80,
                "ref_n_samples": 104,
                "ref_text": 112,
                "text": 8
            },
            "size": 168
        },
        "ov_voice_ref": {
            "alignment": 8,
            "offsets": {
                "num_codebooks": 12,
                "ref_T": 8,
                "ref_codes": 0
            },
            "size": 16
        }
    }
}
PRODUCER_ARTIFACT = {
    'id': 15782596861, 'bytes': 5165163,
    'sha256': '6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691',
    'commit': 'f72400e646a550d70cf5d77b1170c7ea9c559337',
    'tree': '620630823f6a7b83f763b9d5239fbddbb8144dc4',
    'run_id': 47221659574, 'job_id': 144665532015,
}
LICENSE = 'Reviewed local OmniVoice GGUF; personal noncommercial use'

PTR = C.c_void_p


class Init(C.Structure):
    _fields_ = [('abi_version', C.c_int), ('model_path', C.c_char_p),
                ('codec_path', C.c_char_p), ('use_fa', C.c_bool),
                ('clamp_fp16', C.c_bool), ('device', C.c_char_p)]


class Audio(C.Structure):
    _fields_ = [('samples', C.POINTER(C.c_float)), ('n_samples', C.c_int),
                ('sample_rate', C.c_int), ('channels', C.c_int)]


class Reference(C.Structure):
    _fields_ = [('ref_codes', C.POINTER(C.c_int32)), ('ref_T', C.c_int),
                ('num_codebooks', C.c_int)]


class Request(C.Structure):
    _fields_ = [
        ('abi_version', C.c_int), ('text', C.c_char_p), ('lang', C.c_char_p),
        ('instruct', C.c_char_p), ('T_override', C.c_int),
        ('chunk_duration_sec', C.c_float), ('chunk_threshold_sec', C.c_float),
        ('denoise', C.c_bool), ('preprocess_prompt', C.c_bool),
        ('mg_num_step', C.c_int), ('mg_guidance_scale', C.c_float),
        ('mg_t_shift', C.c_float), ('mg_layer_penalty_factor', C.c_float),
        ('mg_position_temperature', C.c_float), ('mg_class_temperature', C.c_float),
        ('mg_seed', C.c_uint64), ('ref_audio_tokens', C.POINTER(C.c_int32)),
        ('ref_T', C.c_int), ('ref_audio_24k', C.POINTER(C.c_float)),
        ('ref_n_samples', C.c_int), ('ref_text', C.c_char_p), ('dump_dir', C.c_char_p),
        ('cancel', PTR), ('cancel_user_data', PTR), ('on_chunk', PTR),
        ('on_chunk_user_data', PTR), ('postproc', C.c_bool),
    ]


STRUCTURES = {'ov_init_params': Init, 'ov_audio': Audio,
              'ov_voice_ref': Reference, 'ov_tts_params': Request}


def expected_layout():
    return dict(abi=4, pointer_bytes=C.sizeof(PTR), structures={
        name: dict(size=C.sizeof(kind), alignment=C.alignment(kind),
                   offsets={field: getattr(kind, field).offset for field, _ in kind._fields_})
        for name, kind in STRUCTURES.items()})


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, error, label):
    if first is None:
        return error
    try:
        first.add_note(label + ': ' + repr(error))
    except BaseException:
        pass
    return first



@contextmanager
def closing_primary(stream):
    first = None
    try:
        yield stream
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            stream.close()
        except BaseException as error:
            if first is None:
                raise
            retain(first, error, 'Retained stream close also failed')


def runtime_identity():
    return {'family': FAMILY, 'files': ASSETS, 'abi': 4, 'version': VERSION,
            'generation': {'steps': 8, 'guidance': 2.0, 'seed': 19,
                           'cpu_slots': 2, 'timeout_seconds': 600}}


def verify_compiled_layout():
    require(C.sizeof(PTR) == 8 and expected_layout() == COMPILED_LAYOUT,
            'The current Python ABI differs from the qualified C layout.')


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



def reference_pcm(path):
    with closing_primary(Path(path).open('rb')) as stream:
        with wave.open(stream, 'rb') as audio:
            require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(),
                     audio.getcomptype()) == (1, 2, RATE, 'NONE'),
                    'Use a complete 24 kHz mono PCM16 public reference.')
            count = audio.getnframes()
            require(3 * RATE <= count <= MAX_REFERENCE_SAMPLES,
                    'The public reference must contain three to thirty seconds.')
            raw = audio.readframes(count + 1)
            require(len(raw) == 2 * count, 'The public reference PCM is truncated.')
    return raw


def reference_dimensions(value, codebooks, samples):
    require(type(codebooks) is int and 1 <= codebooks <= 256,
            'The native model returned an invalid codebook count.')
    require(bool(value.ref_codes) and value.num_codebooks == codebooks
            and 1 <= value.ref_T <= samples
            and value.ref_T * codebooks <= MAX_CODES,
            'The native reference dimensions or pointer are invalid.')
    return dict(frames=value.ref_T, codebooks=codebooks,
                codes=value.ref_T * codebooks)


def pcm16_bytes(audio):
    # Check every dimension before dereferencing the native pointer.
    require(audio.sample_rate == RATE and audio.channels == 1
            and 1 <= audio.n_samples <= MAX_SAMPLES and bool(audio.samples),
            'The native PCM dimensions or pointer are invalid.')
    require(sys.byteorder == 'little' and array('f').itemsize == 4
            and array('h').itemsize == 2, 'Unsupported native PCM representation.')
    values = array('f')
    values.frombytes(C.string_at(audio.samples, audio.n_samples * 4))
    require(all(math.isfinite(value) for value in values), 'Native PCM contains non-finite values.')
    result = array('h', (int(max(-1.0, min(32767 / 32768, value)) * 32768)
                         for value in values))
    require(any(result), 'Native PCM quantizes to silence.')
    return result.tobytes()


def bind(library):
    signatures = {
        'ov_init_default_params': ([C.POINTER(Init)], None),
        'ov_init': ([C.POINTER(Init)], C.c_void_p),
        'ov_free': ([C.c_void_p], None),
        'ov_last_error': ([], C.c_char_p),
        'ov_num_codebooks': ([C.c_void_p], C.c_int),
        'ov_tts_default_params': ([C.POINTER(Request)], None),
        'ov_extract_voice_ref': ([C.c_void_p, C.POINTER(C.c_float), C.c_int,
                                  C.POINTER(Reference)], C.c_int),
        'ov_voice_ref_free': ([C.POINTER(Reference)], None),
        'ov_audio_free': ([C.POINTER(Audio)], None),
        'ov_synthesize': ([C.c_void_p, C.POINTER(Request), C.POINTER(Audio)], C.c_int),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(library, name)
        function.argtypes, function.restype = arguments, result


def guarded_default(kind, function):
    class Guard(C.Structure):
        _fields_ = [('value', kind), ('tail', C.c_ubyte * 32)]
    box = Guard()
    for index in range(32):
        box.tail[index] = 0xa5
    function(C.byref(box.value))
    require(bytes(box.tail) == b'\xa5' * 32 and box.value.abi_version == 4,
            'Native defaults differ from the admitted ABI4 layout.')
    return box


def render(library, paths, pcm, transcript, text, language, *, deadline, clock=time.monotonic,
           observe=lambda phase, state: None):
    """Render one bounded utterance; release every native allocation once.

    Native codes stay in their original allocation until synthesis completes.
    No native-backed array is created for a reference. PCM is copied only after
    its count, pointer, channel and rate checks succeed.
    """
    require(sys.byteorder == 'little' and array('f').itemsize == 4 and array('h').itemsize == 2,
            'Unsupported native PCM representation.')
    require(type(pcm) is bytes and len(pcm) % 2 == 0
            and 3 * RATE <= len(pcm) // 2 <= MAX_REFERENCE_SAMPLES,
            'The public reference PCM is incomplete or outside its duration bound.')
    require(type(transcript) is str and 1 <= len(transcript.strip()) <= 4000
            and '\0' not in transcript and len(transcript.encode('utf-8')) <= 16000,
            'Use the exact bounded public reference transcript.')
    require(type(text) is str and 1 <= len(text.strip()) <= 400
            and '\0' not in text and len(text.encode('utf-8')) <= 1600,
            'Choose one bounded utterance.')
    require(type(language) is str and re.fullmatch('[a-z]{2,3}(?:-[a-z0-9]{2,8})*', language),
            'Choose an explicit language code.')
    require(type(deadline) in (int, float) and math.isfinite(deadline),
            'Use a finite owned inference deadline.')
    require(set(paths) == {'base', 'tokenizer'}, 'Use the exact base and tokenizer pair.')
    names = {key: str(value).encode('utf-8') for key, value in paths.items()}
    require(all(value and b'\0' not in value for value in names.values()),
            'Model paths contain an invalid string.')
    integers = array('h')
    integers.frombytes(pcm)
    require(any(integers), 'The public reference is silent.')
    floats = array('f', (value / 32768 for value in integers))
    native_input = (C.c_float * len(floats)).from_buffer(floats)
    callback_errors = []

    def stopped(_=None):
        try:
            return clock() >= deadline
        except BaseException as error:
            if not callback_errors:
                callback_errors.append(error)
            return True

    def check():
        if stopped():
            if callback_errors:
                raise callback_errors[0]
            raise TimeoutError('The owned CPU inference deadline expired.')

    def failed(stage, code):
        primary = RuntimeError(stage + ' failed (' + str(code) + ').')
        try:
            message = library.ov_last_error() or b''
            message = message[:4096].decode('utf-8', 'replace')
            if message:
                primary.args = (stage + ' failed (' + str(code) + '): ' + message,)
        except BaseException as error:
            retain(primary, error, 'Secondary native diagnostic retrieval')
        raise primary

    def returned(phase, check_result):
        # RETURN means the native function returned, not that its result passed.
        # Determine any native failure before a secondary journal write can fail.
        primary = None
        try:
            check_result()
        except BaseException as error:
            primary = error
        try:
            observe(phase, 'RETURN')
        except BaseException as error:
            primary = retain(primary, error, 'Native return phase observation')
        if primary is not None:
            raise primary

    def synthesis_result(code):
        if callback_errors:
            raise callback_errors[0]
        if code:
            if code == -5 and stopped():
                check()
            failed('Native synthesis', code)

    bind(library)
    context, reference, audio = None, Reference(), Audio()
    first, output, observation = None, None, None
    cancel = CANCEL(stopped)  # Keep this callback alive through the native call.
    try:
        check()
        init = guarded_default(Init, library.ov_init_default_params)
        request = guarded_default(Request, library.ov_tts_default_params)
        require(not init.value.model_path and not init.value.codec_path and not init.value.device,
                'Native initialization defaults contain an unexpected pointer.')
        for field in ('text', 'lang', 'instruct', 'ref_audio_tokens', 'ref_audio_24k',
                      'ref_text', 'dump_dir', 'cancel', 'cancel_user_data',
                      'on_chunk', 'on_chunk_user_data'):
            require(not getattr(request.value, field), 'Native request defaults contain an unexpected pointer.')
        init.value.model_path, init.value.codec_path = names['base'], names['tokenizer']
        init.value.device = b'CPU'
        observe('model-initialization', 'ENTER')
        context = library.ov_init(C.byref(init.value))
        returned('model-initialization',
                 lambda: failed('Native model initialization', 'NULL') if not context else None)
        check()
        codebooks = library.ov_num_codebooks(context)
        require(type(codebooks) is int and 1 <= codebooks <= 256,
                'The native model returned an invalid codebook count.')
        observe('reference-extraction', 'ENTER')
        code = library.ov_extract_voice_ref(context, native_input, len(floats), C.byref(reference))
        returned('reference-extraction',
                 lambda: failed('Native reference extraction', code) if code else None)
        dimensions = reference_dimensions(reference, codebooks, len(floats))
        check()
        request.value.text, request.value.lang = text.encode('utf-8'), language.encode('ascii')
        request.value.mg_num_step, request.value.mg_guidance_scale = 8, 2.0
        request.value.mg_seed = 19
        request.value.ref_audio_tokens, request.value.ref_T = reference.ref_codes, reference.ref_T
        request.value.ref_text = transcript.encode('utf-8')
        request.value.cancel = C.cast(cancel, C.c_void_p)
        observe('synthesis', 'ENTER')
        code = library.ov_synthesize(context, C.byref(request.value), C.byref(audio))
        returned('synthesis', lambda: synthesis_result(code))
        check()
        output = pcm16_bytes(audio)
        observation = dict(reference=dimensions, frames=len(output) // 2, sample_rate=RATE,
                           channels=1, sample_width=2, steps=8, seed=19, device_requested='CPU')
    except BaseException as error:
        first = error
    finally:
        # Both ABI release functions explicitly accept a zero initialized POD.
        for label, release in (
                ('audio', lambda: library.ov_audio_free(C.byref(audio))),
                ('reference', lambda: library.ov_voice_ref_free(C.byref(reference))),
                ('context', lambda: library.ov_free(context) if context else None)):
            try:
                observe('free-' + label, 'ENTER')
            except BaseException as error:
                first = retain(first, error, 'Native cleanup phase observation')
            try:
                release()
            except BaseException as error:
                first = retain(first, error, 'Secondary native ' + label + ' cleanup')
            else:
                try:
                    observe('free-' + label, 'RETURN')
                except BaseException as error:
                    first = retain(first, error, 'Native cleanup phase observation')
    if first is not None:
        raise first
    check()
    return output, observation


def native_languages(library):
    """Match the actual DLL's whole code/name inventory before model initialization."""
    declared = catalog.declared_languages()
    library.ov_n_languages.argtypes, library.ov_n_languages.restype = [], C.c_int
    library.ov_language_id.argtypes, library.ov_language_id.restype = [C.c_int], C.c_char_p
    library.ov_language_name.argtypes, library.ov_language_name.restype = [C.c_int], C.c_char_p
    count = library.ov_n_languages()
    require(type(count) is int and count == NATIVE_LANGUAGE_COUNT == len(declared),
            'The native language count differs from the pinned source.')
    languages = []
    for index, (expected_code, expected_name) in enumerate(declared):
        value = library.ov_language_id(index)
        name = library.ov_language_name(index)
        require(type(value) is bytes and 1 <= len(value) <= 3
                and type(name) is bytes and 1 <= len(name) <= 256,
                'The native language declaration is invalid.')
        require(value == expected_code.encode('ascii') and name == expected_name.encode('utf-8'),
                'The actual native language inventory differs from the pinned source.')
        languages.append(expected_code)
    require(tuple(languages) == LANGUAGES,
            'The native language inventory differs from the current declared choices.')
    return tuple(languages)



def _two_cpu_kernel():
    """Read the current Windows process allowance; never broaden its mask."""
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.argtypes, kernel.GetCurrentProcess.restype = [], W.HANDLE
    kernel.GetProcessAffinityMask.argtypes = [W.HANDLE, C.POINTER(C.c_size_t), C.POINTER(C.c_size_t)]
    kernel.GetProcessAffinityMask.restype = W.BOOL
    kernel.SetProcessAffinityMask.argtypes, kernel.SetProcessAffinityMask.restype = [W.HANDLE, C.c_size_t], W.BOOL

    class SystemInfo(C.Structure):
        _fields_ = [('architecture', W.WORD), ('reserved', W.WORD), ('page_size', W.DWORD),
                    ('minimum', C.c_void_p), ('maximum', C.c_void_p),
                    ('active_mask', C.c_size_t), ('logical_processors', W.DWORD),
                    ('processor_type', W.DWORD), ('allocation_granularity', W.DWORD),
                    ('processor_level', W.WORD), ('processor_revision', W.WORD)]

    kernel.GetSystemInfo.argtypes, kernel.GetSystemInfo.restype = [C.POINTER(SystemInfo)], None
    info, permitted, system = SystemInfo(), C.c_size_t(), C.c_size_t()
    kernel.GetSystemInfo(C.byref(info))
    process = kernel.GetCurrentProcess()
    require(kernel.GetProcessAffinityMask(process, C.byref(permitted), C.byref(system))
            and 0 < permitted.value < 2**64 and 0 < system.value < 2**64
            and permitted.value & ~system.value == 0
            and 1 <= info.logical_processors <= 64,
            'Cannot observe the actual bounded Windows CPU allowance.')
    return kernel, process, dict(logical_processors=int(info.logical_processors),
                                 process_mask=permitted.value, system_mask=system.value)


def two_cpu_slot():
    kernel, process, before = _two_cpu_kernel()
    allowed = before['process_mask']
    first = allowed & -allowed
    remainder = allowed ^ first
    selected = first | (remainder & -remainder)
    require(selected.bit_count() == 2 and selected & ~allowed == 0
            and min(max(1, before['logical_processors'] // 2), selected.bit_count()) == 2,
            'The fixed native derivative requires two permitted CPUs and at least four logical processors.')
    require(kernel.SetProcessAffinityMask(process, selected),
            'Cannot restrict this owned native child to its explicit two-CPU allowance.')
    _, _, after = _two_cpu_kernel()
    require(after['process_mask'] == selected
            and after['system_mask'] == before['system_mask']
            and after['logical_processors'] == before['logical_processors'],
            'Actual Set-to-Get affinity readback differs from the selected two-CPU subset.')
    environment = {name: os.environ.get(name) for name in
                   ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')}
    require(set(environment.values()) == {'2'}, 'Native thread environment must match the two-CPU allowance.')
    return dict(slots=2, allowed_mask=allowed, selected_mask=selected,
                observed_mask=after['process_mask'], system_mask=after['system_mask'],
                logical_processors=after['logical_processors'], expected_native_threads=2,
                thread_environment=environment)


def recheck_two_cpu_slot(budget):
    _, _, current = _two_cpu_kernel()
    require(current['process_mask'] == budget['selected_mask']
            and current['system_mask'] == budget['system_mask']
            and current['logical_processors'] == budget['logical_processors']
            and all(os.environ.get(name) == value
                    for name, value in budget['thread_environment'].items()),
            'The actual native CPU allowance changed during inference.')
    return dict(budget)
