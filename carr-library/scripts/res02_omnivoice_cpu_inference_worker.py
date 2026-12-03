"""Bounded native inference child for the independently built OmniVoice CPU DLL.

The owning controller first verifies the exact producer artifact and holds its
runtime/model/reference readers through complete child-family cleanup. Arguments
bind this one observation; they do not admit a product runtime or voice profile.
This child uses only the standard library and the independently declared ABI4.
"""
from __future__ import annotations

import argparse
from array import array
import ctypes as C
from hashlib import sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import wave

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from res02_omnivoice_cpu_abi import Init, Audio, Reference, Request, native_check
from prepare_res02_omnivoice_cpu import plain, read_json, closing_primary, unique
from prepare_res02_omnivoice_models import model_rows
import res02_omnivoice_cpu_phases as phases

VERSION = 'a5bd24f6b675 (2026-11-13)'
# Exact src/lang-map.h blob adbd9974d6b41d0f7e114b569e5a99f61915f931.
# These are declared native IDs; this probe qualifies only its selected utterance.
NATIVE_LANGUAGE_COUNT = 646
RATE = 24000
MAX_SAMPLES = 120 * RATE
MAX_REFERENCE_SAMPLES = 30 * RATE
MAX_CODES = 16 * 1024**2
CANCEL = C.CFUNCTYPE(C.c_bool, C.c_void_p)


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


def checked_hash(path, expected, maximum, *, exact=None):
    require(type(expected) is str and re.fullmatch('[a-f0-9]{64}', expected),
            'Bind the selected input to an actual SHA256.')
    path = plain(path)
    before = path.stat()
    require(before.st_nlink == 1 and 0 < before.st_size <= maximum,
            'The selected input is linked, empty or oversized.')
    require(exact is None or before.st_size == exact, 'The selected input length changed.')
    hashed, count = sha256(), 0
    with closing_primary(path.open('rb')) as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())),
                'Input ownership changed before read.')
        while True:
            block = stream.read(min(1024**2, maximum - count + 1))
            if not block:
                break
            count += len(block)
            require(count <= maximum, 'The selected input grew beyond its byte bound.')
            hashed.update(block)
        after = os.fstat(stream.fileno())
        require(os.path.samestat(before, after) and after.st_size == before.st_size
                and after.st_mtime_ns == before.st_mtime_ns
                and os.path.samestat(before, path.stat()), 'The selected input changed during read.')
    require(count == before.st_size and hashed.hexdigest() == expected,
            'The selected input differs from its bound bytes.')
    return dict(bytes=count, sha256=hashed.hexdigest())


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
    library.ov_n_languages.argtypes, library.ov_n_languages.restype = [], C.c_int
    library.ov_language_id.argtypes, library.ov_language_id.restype = [C.c_int], C.c_char_p
    count = library.ov_n_languages()
    require(count == NATIVE_LANGUAGE_COUNT, 'The native language count differs from the pinned source.')
    languages = []
    for index in range(count):
        value = library.ov_language_id(index)
        require(value and len(value) <= 3, 'The native language code is invalid.')
        code = value.decode('ascii')
        require(re.fullmatch('[a-z]{2,3}', code), 'The native language code is invalid.')
        languages.append(code)
    require(len(set(languages)) == count, 'The native language inventory contains duplicate IDs.')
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


def cpu_slot(slots=1):
    require(type(slots) is int and slots in (1, 2), 'Select the explicit one- or two-CPU observation.')
    if slots == 2:
        return two_cpu_slot()
    from ctypes import wintypes as W
    kernel = C.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.GetProcessAffinityMask.argtypes = [W.HANDLE, C.POINTER(C.c_size_t), C.POINTER(C.c_size_t)]
    kernel.GetProcessAffinityMask.restype = W.BOOL
    kernel.SetProcessAffinityMask.argtypes, kernel.SetProcessAffinityMask.restype = [W.HANDLE, C.c_size_t], W.BOOL
    process, permitted, system = kernel.GetCurrentProcess(), C.c_size_t(), C.c_size_t()
    require(kernel.GetProcessAffinityMask(process, C.byref(permitted), C.byref(system)),
            'Cannot inspect the owned CPU budget.')
    selected = permitted.value & -permitted.value
    require(selected and kernel.SetProcessAffinityMask(process, selected),
            'Cannot restrict the native worker to its one-CPU allowance.')
    return dict(slots=1, allowed_mask=permitted.value, selected_mask=selected)


def read_request(request_file=None, request_sha256=None):
    """Read an explicit held public request, retaining the original stdin mode."""
    if request_file is None:
        require(request_sha256 is None, 'A request hash requires its explicit file.')
        raw = sys.stdin.buffer.read(16001)
    else:
        require(type(request_sha256) is str
                and re.fullmatch('[0-9a-f]{64}', request_sha256),
                'An explicit request file requires its exact SHA256.')
        path = plain(request_file)
        with closing_primary(path.open('rb')) as stream:
            raw = stream.read(16001)
        require(sha256(raw).hexdigest() == request_sha256,
                'The public request changed from its held bytes.')
    require(len(raw) <= 16000, 'The public inference request exceeds its byte bound.')
    request = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    require(type(request) is dict and set(request) == {'transcript', 'text', 'language'},
            'Use one explicit public transcript and utterance.')
    return request


def run(args, *, observe=lambda phase, state: None):
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8
            and sys.version_info[:3] == (3, 11, 18), 'Use the pinned Windows x64 CPython 3.11.18 child.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            'Use -I -B -X utf8 for this owned child.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'The application distribution must remain absent.')
    require(type(args.seconds) is int and 1 <= args.seconds <= 600, 'Keep the existing 600-second worker bound.')
    cpu_slots = getattr(args, 'cpu_slots', 1)
    require(type(cpu_slots) is int and cpu_slots in (1, 2), 'Use the declared one- or two-CPU observation.')
    started, deadline = time.monotonic(), time.monotonic() + args.seconds
    dll, models, reference = plain(args.dll), plain(args.models, directory=True), plain(args.reference)
    layout = read_json(plain(args.layout), 65536)
    require(dll.name == 'libomnivoice.dll'
            and {path.name for path in dll.parent.iterdir() if path.suffix.lower() == '.dll'}
                == {'libomnivoice.dll'}, 'Use only the separately built single-DLL CPU package.')
    output = Path(args.output)
    require(output.is_absolute() and not os.path.lexists(output)
            and output.parent == plain(output.parent, directory=True),
            'Choose a new owned absolute output file.')
    require(not output.is_relative_to(models) and not output.is_relative_to(dll.parent),
            'Keep output outside the held model and native package inventories.')
    rows = model_rows()
    require({path.name for path in models.iterdir()} == {row['name'] for row in rows.values()},
            'Use only the exact public model pair.')
    observe('input-admission', 'ENTER')
    inputs = dict(runtime=checked_hash(dll, args.dll_sha256, 128 * 1024**2),
                  reference=checked_hash(reference, args.reference_sha256, 2 * 1024**2))
    paths = {role: models / row['name'] for role, row in rows.items()}
    inputs['models'] = {role: checked_hash(paths[role], row['sha256'], row['bytes'], exact=row['bytes'])
                        for role, row in rows.items()}
    pcm = reference_pcm(reference)
    request_file = getattr(args, 'request_file', None)
    request_hash = getattr(args, 'request_sha256', None)
    request = read_request(request_file, request_hash)
    if request_file is not None:
        inputs['request'] = checked_hash(plain(request_file), request_hash, 16000)
    for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS'):
        os.environ[name] = str(cpu_slots)
    budget = cpu_slot(cpu_slots)
    if cpu_slots == 2:
        print('OMNI_CPU_AFFINITY ' + json.dumps(budget, ensure_ascii=True, sort_keys=True),
              file=sys.stderr, flush=True)
    observe('input-admission', 'RETURN')

    def offline(event, arguments):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
            raise PermissionError('The native inference child uses only local inputs.')
    sys.addaudithook(offline)
    observe('native-abi', 'ENTER')
    abi = native_check(dll, layout, VERSION)
    observe('native-abi', 'RETURN')
    observe('native-library-load', 'ENTER')
    library = C.CDLL(str(dll), winmode=0x900)
    observe('native-library-load', 'RETURN')
    observe('native-languages', 'ENTER')
    languages = native_languages(library)
    observe('native-languages', 'RETURN')
    require(request['language'] in languages,
            'The requested language is absent from the actual native runtime.')
    rendered, geometry = render(library, paths, pcm, **request, deadline=deadline, observe=observe)
    cpu_after = recheck_two_cpu_slot(budget) if cpu_slots == 2 else None
    if cpu_slots == 2:
        print('OMNI_CPU_AFFINITY_AFTER ' + json.dumps(cpu_after, ensure_ascii=True, sort_keys=True),
              file=sys.stderr, flush=True)
    observe('input-readback', 'ENTER')
    after = dict(runtime=checked_hash(dll, args.dll_sha256, 128 * 1024**2),
                 reference=checked_hash(reference, args.reference_sha256, 2 * 1024**2),
                 models={role: checked_hash(paths[role], row['sha256'], row['bytes'], exact=row['bytes'])
                         for role, row in rows.items()})
    if request_file is not None:
        after['request'] = checked_hash(plain(request_file), request_hash, 16000)
    require(after == inputs and time.monotonic() < deadline,
            'The native inputs changed or the owned deadline expired.')
    observe('input-readback', 'RETURN')
    observe('output-publication', 'ENTER')
    with closing_primary(output.open('xb')) as target:
        with wave.open(target, 'wb') as audio:
            audio.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            audio.writeframes(rendered)
        target.flush()
        os.fsync(target.fileno())
    with closing_primary(output.open('rb')) as stream:
        raw_output = stream.read(MAX_SAMPLES * 2 + 65537)
    require(len(raw_output) <= MAX_SAMPLES * 2 + 65536, 'The output WAV exceeds its byte bound.')
    observe('output-publication', 'RETURN')
    return dict(schema=1, status='NATIVE_CPU_INFERENCE_PASS', inputs=inputs, inputs_after=after,
                native_abi=abi, cpu_budget=budget, language=request['language'],
                **({'cpu_budget_after': cpu_after} if cpu_slots == 2 else {}),
                native_declared_language_count=len(languages),
                transcript_sha256=sha256(request['transcript'].encode('utf-8')).hexdigest(),
                text_sha256=sha256(request['text'].encode('utf-8')).hexdigest(),
                output=dict(bytes=len(raw_output), sha256=sha256(raw_output).hexdigest(), **geometry),
                seconds=time.monotonic() - started, python=sys.version,
                registered_product_adapter='NOT_RUN', reader='NOT_RUN', listening='NOT_RUN',
                application_build_install='NOT_RUN', runtime_admission='NOT_GRANTED_BY_THIS_OBSERVATION')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dll', 'models', 'reference', 'layout', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--dll-sha256', required=True)
    parser.add_argument('--reference-sha256', required=True)
    parser.add_argument('--request-file', type=Path)
    parser.add_argument('--request-sha256')
    parser.add_argument('--seconds', type=int, default=600)
    parser.add_argument('--cpu-slots', type=int, choices=(1, 2), default=1)
    parser.add_argument('--phase-log', type=Path)
    args = parser.parse_args(argv)
    if args.phase_log is None:
        result = run(args)
    else:
        require(args.phase_log.parent == args.output.parent
                and args.phase_log.name == 'omnivoice-phase.log',
                'Keep phase evidence in the exact owned output directory.')
        with phases.PhaseJournal(args.phase_log) as journal:
            journal.record('worker', 'ENTER')
            result = run(args, observe=journal.record)
            journal.record('worker', 'RETURN')
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
