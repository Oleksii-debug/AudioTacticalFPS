"""Separate guarded AVX2/FMA counterpart of the exact 3eda two-CPU native worker.

The numerical render, request, PCM, affinity and phase operations are the unchanged
3eda helpers. Only the distinct authenticated runtime and mandatory fresh baseline
CPU/OS observer at each DLL load differ. This does not enroll a product family.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import ctypes as C
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
import time
import wave

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import prepare_res02_omnivoice_cpu as producer
import res02_omnivoice_avx2 as avx2
import res02_omnivoice_cpu_inference_worker as baseline
import res02_omnivoice_cpu_phases as phases
from res02_omnivoice_cpu_inference_worker import (
    require, retain, plain, read_json, closing_primary, model_rows, checked_hash,
    reference_pcm, read_request, cpu_slot, native_check, native_languages, render,
    recheck_two_cpu_slot, RATE, MAX_SAMPLES, VERSION)
for module in (producer, avx2, baseline, phases):
    require(Path(module.__file__).resolve().parent == HERE, 'Use only the exact source-local qualification helpers.')


class OfflinePolicy:
    """Preserve the original Python audit refusals without claiming OS isolation.

    The exact qualified Windows JobProcess launches the fixed held observer via
    CreateProcessW with a retained Job owner; it does not use subprocess.Popen.
    No general Python subprocess exception is introduced for the guard.
    """
    def __call__(self, event, arguments):
        if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
            raise PermissionError('The native inference child uses only local inputs.')


class NativeGuard:
    def __init__(self, capability, expected, dll, layout, *, commands):
        self.capability, self.expected = capability, dict(expected)
        self.dll, self.layout, self.commands = dll, layout, commands
        self.policy = OfflinePolicy()
        self.observations, self.after = [], {}
        self.held, self.initial_mask = ExitStack(), None
        self.rows = {'capability': (capability, dict(expected)),
                     'runtime': (dll, avx2.file_receipt(dll)),
                     'layout': (layout, avx2.file_receipt(layout))}
        require(self.rows['layout'][1]['bytes'] <= 65536, 'Keep the exact ABI layout bound.')

    def __enter__(self):
        first = None
        try:
            for path, row in self.rows.values():
                self.held.enter_context(avx2.held_input(path, row))
            image = avx2.pe.inspect_file(self.capability)
            require(not image['dll'] and image['subsystem'] == 3,
                    'Require the authenticated baseline console observer.')
            return self
        except BaseException as error:
            first = error
        try:
            self.held.close()
        except BaseException as error:
            first = retain(first, error, 'Partial native guard input release also failed')
        raise first

    def before_load(self, site):
        require(site in ('native-abi', 'native-library-load')
                and site not in [row['site'] for row in self.observations]
                and site == ('native-abi', 'native-library-load')[len(self.observations)],
                'Each actual optimized DLL load requires its one ordered fresh guard.')
        mask = avx2.process_affinity()
        require(mask[0].bit_count() == 2, 'Observe the actual two-CPU loader mask before every load.')
        if self.initial_mask is None:
            self.initial_mask = mask
        require(mask == self.initial_mask, 'The loading process CPU allowance changed between guards.')
        for path, row in self.rows.values():
            require(avx2.file_receipt(path) == row, 'A held capability/runtime/layout changed before its load.')
        env = {key: value for key, value in os.environ.items()
               if key.upper() not in ('GH_READ_TOKEN', 'GITHUB_TOKEN', 'ACTIONS_RUNTIME_TOKEN')}
        require(all(env.get(key) == '2' for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS')),
                'The capability child must inherit the same declared two-thread environment.')
        original = self.commands.run('inference-capability-' + site, [str(self.capability)],
            cwd=self.capability.parent, env=env, timeout=15)
        raw = avx2.base.read_json(original, avx2.MAX_CAPABILITY_BYTES)
        observed = avx2.validate_capabilities(raw, expected_process_mask=mask[0])
        require(avx2.process_affinity() == mask, 'Loading affinity changed after the fresh native observer.')
        for path, row in self.rows.values():
            require(avx2.file_receipt(path) == row, 'A held native input changed during capability execution.')
        self.observations.append(dict(site=site, capability=observed,
            original=dict(path=original.name, **avx2.file_receipt(original)), capability_binary=self.expected,
            loader_process_mask=mask[0], loader_system_mask=mask[1]))
        return observed

    def __exit__(self, kind, value, traceback):
        first = value
        if self.initial_mask is not None:
            try:
                require(avx2.process_affinity() == self.initial_mask,
                        'The native loader mask changed before full owned-worker return.')
            except BaseException as error:
                first = retain(first, error, 'Final native guard mask observation also failed')
        for name, (path, row) in self.rows.items():
            try:
                actual = avx2.file_receipt(path)
                require(actual == row, 'A held native guard input changed before worker return.')
                self.after[name] = actual
            except BaseException as error:
                first = retain(first, error, 'Final native guard input observation also failed: ' + name)
        try:
            self.held.close()
        except BaseException as error:
            first = retain(first, error, 'Native guard reader release also failed')
        if first is not None:
            raise first
        return False


def run(args, *, observe=lambda phase, state: None):
    require(sys.platform == 'win32' and C.sizeof(C.c_void_p) == 8
            and sys.version_info[:3] == (3, 11, 18), 'Use the pinned Windows x64 CPython 3.11.18 child.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            'Use -I -B -X utf8 for this owned child.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
            'The application distribution must remain absent.')
    require(type(args.seconds) is int and 1 <= args.seconds <= 600, 'Keep the existing 600-second worker bound.')
    cpu_slots = getattr(args, 'cpu_slots', 1)
    require(type(cpu_slots) is int and cpu_slots == 2, 'This distinct AVX2 counterpart requires exactly two CPU slots.')
    started, deadline = time.monotonic(), time.monotonic() + args.seconds
    control, product, identities = producer.source_admission(args.product, args.control_commit)
    avx2.definition()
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

    capability = plain(args.capability_exe)
    capability_expected = dict(bytes=args.capability_bytes, sha256=args.capability_sha256)
    require(type(args.capability_bytes) is int and 0 < args.capability_bytes <= 4 * 1024**2
            and type(args.capability_sha256) is str and re.fullmatch('[0-9a-f]{64}', args.capability_sha256),
            'Bind the authenticated baseline capability executable before any optimized load.')
    commands_dir = output.parent / 'avx2-capability-commands'
    commands_dir.mkdir(exist_ok=False)
    commands = producer.Commands(commands_dir, producer.load_process_helpers(product), deadline)
    with NativeGuard(capability, capability_expected, dll, plain(args.layout),
                     commands=commands) as gate:
        sys.addaudithook(gate.policy)
        observe('native-abi', 'ENTER')
        gate.before_load('native-abi')
        abi = native_check(dll, layout, VERSION)
        observe('native-abi', 'RETURN')
        observe('native-library-load', 'ENTER')
        gate.before_load('native-library-load')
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
        result = dict(schema=1, status='NATIVE_CPU_INFERENCE_PASS', inputs=inputs, inputs_after=after,
                    native_abi=abi, cpu_budget=budget, language=request['language'],
                    **({'cpu_budget_after': cpu_after} if cpu_slots == 2 else {}),
                    native_declared_language_count=len(languages),
                    transcript_sha256=sha256(request['transcript'].encode('utf-8')).hexdigest(),
                    text_sha256=sha256(request['text'].encode('utf-8')).hexdigest(),
                    output=dict(bytes=len(raw_output), sha256=sha256(raw_output).hexdigest(), **geometry),
                    seconds=time.monotonic() - started, python=sys.version,
                    registered_product_adapter='NOT_RUN', reader='NOT_RUN', listening='NOT_RUN',
                    application_build_install='NOT_RUN', runtime_admission='NOT_GRANTED_BY_THIS_OBSERVATION')

        result.update(variant=avx2.CONTRACT['variant'], capabilities_before_load=list(gate.observations),
                      capability_binary=capability_expected,
                      capability_source=avx2.CONTRACT['capability_source'],
                      guard_source_control=args.control_commit)
    require(len(gate.observations) == 2, 'Both actual optimized load sites require fresh capability evidence.')
    result['capability_inputs_after'] = dict(gate.after)
    return result

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dll', 'models', 'reference', 'layout', 'output', 'product', 'capability-exe'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--capability-sha256', required=True)
    parser.add_argument('--capability-bytes', type=int, required=True)
    parser.add_argument('--dll-sha256', required=True)
    parser.add_argument('--reference-sha256', required=True)
    parser.add_argument('--request-file', type=Path, required=True)
    parser.add_argument('--request-sha256', required=True)
    parser.add_argument('--seconds', type=int, choices=(600,), default=600)
    parser.add_argument('--cpu-slots', type=int, choices=(2,), default=2)
    parser.add_argument('--phase-log', type=Path, required=True)
    args = parser.parse_args(argv)
    require(args.phase_log.parent == args.output.parent and args.phase_log.name == 'omnivoice-phase.log',
            'Keep unchanged phase evidence in the owned output directory.')
    with phases.PhaseJournal(args.phase_log) as journal:
        journal.record('worker', 'ENTER')
        result = run(args, observe=journal.record)
        journal.record('worker', 'RETURN')
    print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))


if __name__ == '__main__':
    main()
