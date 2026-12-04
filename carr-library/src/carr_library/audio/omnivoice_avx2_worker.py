"""One owned saved-profile OmniVoice AVX2 invocation from the current product.

The imported product files are source-local or installed-wheel-local. This
worker never reads a legacy loader, changes a profile, acquires model bytes,
or chooses another runtime after a refusal.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes as C
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import wave

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))
from carr_library.audio import omnivoice_avx2 as runtime
from carr_library.audio import omnivoice_avx2_contract as native
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.jobs import checked_directory, file_identity, regular_file, verified_reader
from carr_library.audio.model_manifest import digest_file, local_path

for module in (runtime, native, native.catalog):
    if Path(module.__file__).resolve().parent != Path(__file__).resolve().parent:
        raise RuntimeError('The native worker requires its exact current product siblings.')

_RETAINED_LOG_CALLBACKS = []
_LOG = C.CFUNCTYPE(None, C.c_int, C.c_char_p, C.c_void_p)


def unique(pairs):
    value = {}
    for key, item in pairs:
        native.require(key not in value, 'Duplicate native request or capability field.')
        value[key] = item
    return value


def parse(raw):
    def nonfinite(value):
        raise ValueError('Nonfinite native request or capability field.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=nonfinite)


class NativeMessages:
    """Keep the actual C callback alive through native context destruction."""
    def __init__(self, library):
        self.library, self.lock = library, threading.Lock()
        self.first, self.attempted = None, False
        self.messages, self.errors, self.bytes = [], [], 0
        self.native_threads = None
        self.library.ov_log_set.argtypes, self.library.ov_log_set.restype = [C.c_void_p, C.c_void_p], None

        def receive(level, message, unused):
            with self.lock:
                try:
                    native.require(type(message) is bytes and len(message) <= 8192
                                   and len(self.messages) < 1024 and self.bytes + len(message) <= 256 * 1024,
                                   'Native logging exceeded its fixed byte bound.')
                    value = message.decode('utf-8', 'strict')
                    native.require(type(level) is int and level in (0, 1, 2, 3),
                                   'Native logging returned another level.')
                    self.messages.append((level, value))
                    self.bytes += len(message)
                except BaseException as error:
                    if not self.errors:
                        self.errors.append(error)
        self.callback = _LOG(receive)

    def _disarm(self, first):
        if self.attempted:
            try:
                self.library.ov_log_set(None, None)
            except BaseException as error:
                _RETAINED_LOG_CALLBACKS.append((self.library, self.callback))
                first = native.retain(first, error,
                    'Native logging disarm failed; callback retained until the owned process exits')
        return first

    def __enter__(self):
        self.attempted = True
        try:
            self.library.ov_log_set(C.cast(self.callback, C.c_void_p), None)
        except BaseException as error:
            first = self._disarm(error)
            raise first.with_traceback(first.__traceback__)
        return self

    def __exit__(self, kind, value, traceback):
        first = self._disarm(value)
        try:
            if self.errors:
                raise self.errors[0]
            matches = []
            for _, text in self.messages:
                match = re.fullmatch(r'\[Load\] LM backend: CPU \(CPU threads: ([1-9][0-9]*)\)', text)
                if match:
                    matches.append(int(match.group(1)))
            native.require(matches == [2], 'The actual native runtime did not configure exactly two CPU threads.')
            self.native_threads = 2
        except BaseException as error:
            first = native.retain(first, error, 'Native thread-count observation also failed')
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        return False


def offline(event, arguments):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
        raise PermissionError('The OmniVoice child uses only fixed local inputs.')


def capability_before_load(root, budget, deadline):
    """Execute the held baseline guard under the exact actual loader mask."""
    before = native.recheck_two_cpu_slot(budget)
    path = root / 'native/capability.exe'
    result = runtime.owned_call([path],
        budget=AudioBudget(timeout=15, max_output_bytes=4096, max_log_bytes=native.MAX_CAPABILITY_BYTES,
                           threads=2, reserve_disk_bytes=0),
        cancelled=lambda: time.monotonic() >= deadline, cwd=path.parent,
        env=dict(os.environ))
    native.require(type(result.stdout) is bytes and len(result.stdout) <= native.MAX_CAPABILITY_BYTES
                   and type(result.stderr) is bytes and not result.stderr,
                   'The capability child did not return its one bounded original observation.')
    observed = native.validate_capabilities(parse(result.stdout),
                                           expected_process_mask=before['selected_mask'])
    native.require(observed['system_mask'] == before['system_mask'],
                   'The native observer inspected another system mask.')
    native.recheck_two_cpu_slot(budget)
    for name in ('native/libomnivoice.dll', 'native/capability.exe'):
        row = native.ASSETS[name]
        native.require(regular_file(root / name).st_size == row['bytes']
                       and digest_file(root / name, max_bytes=row['bytes']) == row['sha256'],
                       'A held optimized native input changed before DLL loading.')
    return observed


def _read_request(path, expected):
    native.require(type(expected) is str and re.fullmatch('[0-9a-f]{64}', expected),
                   'The parent must bind the exact saved-profile request.')
    native.require(digest_file(path, max_bytes=32768) == expected,
                   'The exact saved-profile request changed.')
    with verified_reader(path) as stream:
        raw = stream.read(32769)
    native.require(len(raw) <= 32768, 'The saved-profile request exceeds its byte bound.')
    value = parse(raw)
    keys = {'schema', 'family', 'text', 'language', 'reference_sha256', 'transcript_sha256',
            'toolkit_manifest_sha256', 'interpreter_sha256'}
    native.require(type(value) is dict and set(value) == keys and type(value['schema']) is int
                   and value['schema'] == 1 and value['family'] == native.FAMILY,
                   'The saved-profile request has another family or schema.')
    native.require(type(value['text']) is str and 1 <= len(value['text'].strip()) <= 400
                   and len(value['text'].encode('utf-8')) <= 1600 and '\0' not in value['text']
                   and value['language'] in native.LANGUAGES,
                   'Choose one bounded utterance in the explicitly admitted language.')
    for key in keys - {'schema', 'family', 'text', 'language'}:
        native.require(type(value[key]) is str and re.fullmatch('[0-9a-f]{64}', value[key]),
                       'The saved-profile request is missing an exact input identity.')
    return value


def run(toolkit, request_path, expected_request, output):
    native.require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8
                   and sys.version_info[:3] == (3, 11, 18),
                   'This exact runtime requires Windows x64 CPython 3.11.18.')
    native.require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
                   'Use the isolated current application interpreter.')
    native.verify_compiled_layout()
    started, deadline = time.monotonic(), time.monotonic() + 600
    request_path = local_path(request_path)
    stage = checked_directory(request_path.parent)
    output = Path(output)
    native.require(output.is_absolute() and output.parent == stage and output.name == 'speech.wav'
                   and not os.path.lexists(output) and request_path.name == 'request.json',
                   'Use the new owned speech output beside the retained request.')
    request = _read_request(request_path, expected_request)
    reference, transcript_path = stage / runtime.WAV, stage / runtime.TRANSCRIPT
    with ExitStack() as held:
        for path, expected, maximum in (
                (request_path, expected_request, 32768),
                (reference, request['reference_sha256'], runtime.MAX_REFERENCE_BYTES),
                (transcript_path, request['transcript_sha256'], 16000)):
            before = regular_file(local_path(path))
            native.require(before.st_nlink == 1, 'The native private input has a hard-link alias.')
            held.enter_context(verified_reader(path, expected_identity=file_identity(before)))
            native.require(digest_file(path, max_bytes=maximum) == expected,
                           'A retained saved-profile input changed before native work.')
        with verified_reader(transcript_path) as stream:
            raw_transcript = stream.read(16001)
        native.require(len(raw_transcript) <= 16000, 'The saved transcript exceeds its byte bound.')
        transcript = raw_transcript.decode('utf-8')
        pcm = native.reference_pcm(reference)
        with runtime.runtime(toolkit, interpreter_sha=request['interpreter_sha256'],
                             manifest_sha=request['toolkit_manifest_sha256']) as (root, _, _, _):
            native.require(not output.is_relative_to(root) and not root.is_relative_to(stage),
                           'Keep saved reference and output outside the toolkit inventory.')
            before_inputs = {name: dict(row) for name, row in native.ASSETS.items()}
            cpu = native.two_cpu_slot()
            sys.addaudithook(offline)
            capabilities = capability_before_load(root, cpu, deadline)
            # Exactly one optimized load; every invocation gets a fresh guard.
            library = C.CDLL(str(root / 'native/libomnivoice.dll'), winmode=0x900)
            library.ov_version.argtypes, library.ov_version.restype = [], C.c_char_p
            version = library.ov_version()
            native.require(version == native.VERSION.encode('ascii'), 'The native source version changed.')
            languages = native.native_languages(library)
            native.require(request['language'] in languages, 'The native model does not declare the selected language.')
            paths = {'base': root / 'models/omnivoice-base-Q4_K_M.gguf',
                     'tokenizer': root / 'models/omnivoice-tokenizer-Q4_K_M.gguf'}
            with NativeMessages(library) as messages:
                rendered, geometry = native.render(library, paths, pcm, transcript, request['text'],
                                                   request['language'], deadline=deadline)
            cpu_after = native.recheck_two_cpu_slot(cpu)
            after_inputs = {}
            for name, expected in native.ASSETS.items():
                path = root / name
                after_inputs[name] = {'bytes': regular_file(path).st_size,
                                     'sha256': digest_file(path, max_bytes=expected['bytes'])}
            native.require(after_inputs == before_inputs and time.monotonic() < deadline,
                           'The fixed toolkit changed or the native deadline expired.')
        for path, expected, maximum in (
                (request_path, expected_request, 32768),
                (reference, request['reference_sha256'], runtime.MAX_REFERENCE_BYTES),
                (transcript_path, request['transcript_sha256'], 16000)):
            native.require(digest_file(path, max_bytes=maximum) == expected,
                           'A retained profile input changed during native work.')
        with native.closing_primary(output.open('xb')) as stream:
            with wave.open(stream, 'wb') as audio:
                audio.setparams((1, 2, native.RATE, 0, 'NONE', 'not compressed'))
                audio.writeframes(rendered)
            stream.flush()
            os.fsync(stream.fileno())
        result = {'schema': 1, 'status': 'GENERATED', 'family': native.FAMILY,
                  'runtime': runtime.runtime_id(), 'language': request['language'],
                  'text_sha256': sha256(request['text'].encode('utf-8')).hexdigest(),
                  'reference_sha256': request['reference_sha256'],
                  'transcript_sha256': request['transcript_sha256'],
                  'parameters': {'steps': 8, 'guidance': 2.0, 'seed': 19, 'cpu_slots': 2},
                  'native_version': native.VERSION, 'native_threads': messages.native_threads,
                  'native_language_catalog': native.catalog.inventory_identity(),
                  'capability': capabilities, 'cpu_before': cpu, 'cpu_after': cpu_after,
                  'inputs_before': before_inputs, 'inputs_after': after_inputs,
                  'output': {'bytes': regular_file(output).st_size,
                             'sha256': digest_file(output, max_bytes=native.MAX_SAMPLES * 2 + 4096),
                             'frames': geometry['frames'], 'sample_rate': native.RATE, 'channels': 1},
                  'elapsed_seconds': time.monotonic() - started}
    native.require(time.monotonic() < deadline, 'The native worker exceeded its unchanged deadline.')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('toolkit', type=Path)
    parser.add_argument('request', type=Path)
    parser.add_argument('request_sha256')
    parser.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    result = run(args.toolkit, args.request, args.request_sha256, args.output)
    raw = 'OMNIVOICE_AVX2_RESULT ' + json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False) + '\n'
    native.require(len(raw.encode('ascii')) <= 65536, 'The complete native result exceeds its bound.')
    native.require(sys.stdout.write(raw) == len(raw), 'The complete native result was not written.')
    sys.stdout.flush()


if __name__ == '__main__':
    main()
