"""Complete source contracts for the distinct optimized two-CPU counterpart.

PEs, API responses, native calls and hardware observations are explicit inert
fixtures. Real source functions, file readers, ZIP CRCs, hashes, exact receipts,
isolated CLI imports and the actual guarded worker sequence execute here.
"""
from __future__ import annotations
from contextlib import ExitStack
import copy
import base64
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import qualify_res02_omnivoice_avx2_inference as probe
import res02_omnivoice_avx2_inference_worker as worker


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


old = load('_avx_inference_existing_fixtures', ROOT / 'tests/packaging/test_res02_omnivoice_cpu_inference.py')
avx_cases = load('_avx_inference_capability_fixtures', ROOT / 'tests/packaging/test_res02_omnivoice_avx2.py')
two_cases = load('_avx_inference_two_cpu_fixtures', ROOT / 'tests/packaging/test_res02_omnivoice_two_cpu.py')


class Boundaries(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='avx-controlled-source-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)

    def file(self, name, raw=b'inert qualification fixture'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def pins(self, runtime=(5120, 'a' * 64), artifact=(123, 456, 'c' * 64)):
        for key, value in (('OBSERVED_DLL', runtime), ('OBSERVED_ARTIFACT', artifact)):
            self.enterContext(patch.object(probe, key, value))

    def compile_fixture(self, package):
        source, build = 'C:/owned/source', 'C:/owned/build'
        flags = ['-march=x86_64', '-mtune=x86_64', '-mfma', '-mavx', '-mavx2']
        raw, observed, selected = [], [], {}
        for leaf in ('quants.c', 'repack.cpp'):
            relative = 'ggml/src/ggml-cpu/arch/x86/' + leaf
            command = '"C:/pinned/zig.exe" cc ' + ' '.join(flags) + ' -c "' + source + '/' + relative + '"'
            raw.append(dict(directory=build, file=source + '/' + relative, command=command))
            observed.append(dict(file=relative, flags=list(flags)))
            selected[relative] = dict(command=command, flags=list(flags))
        probe.producer.write_json(package / 'compile_commands.json', raw)
        compilation = dict(kind='actual-avx2-compiler-observation', selected=selected,
            command_count=2, commands_sha256=probe.producer.digest(package / 'compile_commands.json'), flags=observed)
        probe.producer.write_json(package / 'compiler-observation.json', compilation)
        return dict(command_configuration=['C:/pinned/cmake.exe', '-S', source, '-B', build, *probe.avx2.cmake_options()],
                    compiler_observation=compilation), raw

    def replace_fixture_json(self, path, value):
        # Only intentionally mutable, already-created inert test data is replaced.
        # The production write_json remains an exclusive-create publisher.
        self.assertTrue(path.is_file() and path.is_relative_to(self.root))
        raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                          allow_nan=False) + '\n').encode('utf-8')
        path.write_bytes(raw)

    def original_fixture(self, phase):
        directory = self.root / ('originals-' + phase)
        directory.mkdir()
        originals = {}
        for index, (relative, _) in enumerate(probe.original_plan(phase)):
            path = directory / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if relative.endswith('.stderr.log'):
                raw = b''
            elif relative.endswith('.wav'):
                # Exact binary preservation only; no PCM qualification is inferred.
                raw = bytes(range(256)) * 41
            elif relative.endswith('.stdout.log'):
                raw = ('original Україна 🙂\r\n' * 800).encode('utf-8') + b'\x00\xff'
            else:
                raw = (json.dumps({'inert_original': relative, 'index': index},
                                  ensure_ascii=True, sort_keys=True) + '\r\n').encode('ascii')
            path.write_bytes(raw)
            originals[relative] = raw
        return directory, originals

    def decoded_original_frames(self, text, phase, originals):
        frames = []
        for line in text.splitlines():
            tag, raw = line.split(' ', 1)
            self.assertLessEqual(len((line + '\n').encode('ascii')), probe.PRIMARY_FRAME_BYTES)
            frames.append((tag, json.loads(raw)))
        complete = [row for tag, row in frames if tag == 'OMNI_ORIGINAL_COMPLETE']
        self.assertEqual(len(complete), 1)
        value = complete[0]
        self.assertEqual(value['phase'], phase)
        self.assertEqual(value['source_control'], 'a' * 40)
        self.assertEqual(value['gate_status'], 'PASS')
        self.assertEqual(value['retention_status'], 'COMPLETE')
        self.assertEqual(value['missing'], [])
        self.assertEqual(value['errors'], [])
        self.assertEqual(value['expected_files'], list(originals))
        self.assertEqual(value['total_bytes'], sum(map(len, originals.values())))
        for relative, expected in originals.items():
            begin = [row for tag, row in frames if tag == 'OMNI_ORIGINAL_BEGIN' and row['path'] == relative]
            end = [row for tag, row in frames if tag == 'OMNI_ORIGINAL_END' and row['path'] == relative]
            chunks = [row for tag, row in frames if tag == 'OMNI_ORIGINAL_CHUNK' and row['path'] == relative]
            self.assertEqual(len(begin), 1)
            self.assertEqual(end, begin)
            self.assertEqual(begin[0]['bytes'], len(expected))
            self.assertEqual(begin[0]['sha256'], sha256(expected).hexdigest())
            self.assertEqual([row['index'] for row in chunks], list(range(begin[0]['chunks'])))
            decoded = []
            for row in chunks:
                self.assertEqual((row['phase'], row['chunks']), (phase, begin[0]['chunks']))
                part = base64.b64decode(row['base64'], validate=True)
                self.assertEqual((len(part), sha256(part).hexdigest()), (row['bytes'], row['sha256']))
                decoded.append(part)
            self.assertEqual(b''.join(decoded), expected)
        return frames

    def producer_fixture(self):
        directory, qualification = old.ProducerReceiptTests.fixture(self)
        definition = probe.avx2.definition()
        qualification.update(kind='res02-omnivoice-explicit-avx2-fma-producer',
            status='EXPLICIT_AVX2_FMA_BUILD_AND_GUARDED_NATIVE_ABI_PASS',
            variant=definition['variant'], variant_sha256=probe.producer.digest(probe.avx2.DATA / 'variant.json'),
            derivative=definition)
        qualification['source']['control'].update(commit=probe.PRODUCER_HEAD, tree=probe.PRODUCER_TREE)
        qualification['ggml']['files'][definition['ggml']['path']] = definition['ggml']['original']['git_blob']
        qualification['ggml']['bytes'] += definition['ggml']['original']['bytes']
        for row in qualification['builds']:
            package = directory / row['name']
            row['variant'] = definition['variant']
            row['ggml'] = copy.deepcopy(qualification['ggml'])
            row['derivative'] = dict(kind=definition['kind'], variant=definition['variant'], definition=definition,
                upstream=probe.expected_derivative(row['source'], 'upstream', definition),
                ggml=probe.expected_derivative(row['ggml'], 'ggml', definition))
            self.replace_fixture_json(package / 'source-derivative.json', row['derivative'])
            for filename in ('repack-original.cpp', 'ggml-const.patch', 'variant.json', 'capability.c'):
                (package / filename).write_bytes((probe.avx2.DATA / filename).read_bytes())
            (package / 'repack-derived.cpp').write_bytes(
                probe.avx2.derive_const((probe.avx2.DATA / 'repack-original.cpp').read_bytes()))
            # A structurally valid inert console PE; never loaded or executed.
            capability_bytes = old.producer_tests.pe_image()
            struct.pack_into('<H', capability_bytes, 0x84 + 18, 0x22)
            (package / 'capability.exe').write_bytes(capability_bytes)
            capability_row = probe.file_row(package / 'capability.exe', 4 * 1024**2)
            cap = dict(source=definition['capability_source'], binary=capability_row,
                image=probe.inspect_file(package / 'capability.exe'),
                argv=['C:/pinned/zig.exe', 'cc', '-target', 'x86_64-windows-gnu', '-std=c11',
                    '-O2', '-Werror', '-Wall', '-Wextra', '-pedantic',
                    *probe.avx2.BASELINE_FLAGS, probe.avx2.LINK_FLAGS,
                    'C:/owned/capability.c', '-o', 'C:/owned/capability.exe'],
                observation=avx_cases.capabilities())
            row['capability'] = cap
            probe.producer.write_json(package / 'capability-before-build.json', cap)
            for mode, native in (('abi', row['native']), ('affinity', row['native_affinity'])):
                guarded = dict(schema=1, kind='omnivoice-avx2-guarded-native-observation',
                    variant=definition['variant'], status='GUARDED_NATIVE_PASS', mode=mode,
                    capability_binary=capability_row, capability_source=definition['capability_source'],
                    runtime=row['artifact'], runtime_after=row['artifact'], native=native,
                    model_inference='NOT_RUN', product_profile_admission='NOT_GRANTED',
                    capability=avx_cases.capabilities())
                probe.producer.write_json(package / ('guarded-' + mode + '.json'), guarded)
            compiled, _ = self.compile_fixture(package)
            row.update(compiled)
            self.replace_fixture_json(directory / (row['name'] + '-receipt.json'), row)
        self.replace_fixture_json(directory / 'qualification.json', qualification)
        runtime = qualification['builds'][0]['artifact']
        self.pins((runtime['bytes'], runtime['sha256']))
        return directory, qualification

    def guard_fixture(self, stack, *, bad=None, command_error=None, masks=None):
        capability = self.file('guard/capability.exe')
        dll = self.file('guard/libomnivoice.dll')
        layout = self.file('guard/abi-layout.json', b'{"inert":"layout"}')
        readers, calls = [], []
        original_open = probe.avx2.open_reader
        def opened(path):
            handle = original_open(path)
            readers.append(handle)
            return handle
        stack.enter_context(patch.object(probe.avx2, 'open_reader', side_effect=opened))
        stack.enter_context(patch.object(probe.avx2.pe, 'inspect_file', return_value={'dll': False, 'subsystem': 3}))
        if masks is None:
            stack.enter_context(patch.object(probe.avx2, 'process_affinity', return_value=(3, 15)))
        else:
            stack.enter_context(patch.object(probe.avx2, 'process_affinity', side_effect=masks))
        stack.enter_context(patch.dict(os.environ,
            OMP_NUM_THREADS='2', OPENBLAS_NUM_THREADS='2', MKL_NUM_THREADS='2',
            GH_READ_TOKEN='never-forward-this'))
        def run(label, argv, **kwargs):
            calls.append((label, argv, kwargs))
            self.assertTrue(all(not handle.closed for handle in readers))
            self.assertEqual(argv, [str(capability)])
            self.assertEqual(kwargs['timeout'], 15)
            self.assertNotIn('GH_READ_TOKEN', kwargs['env'])
            if command_error is not None:
                raise command_error
            value = copy.deepcopy(bad if bad is not None else avx_cases.capabilities())
            return self.file('guards/' + str(len(calls)) + '.json', json.dumps(value).encode('ascii'))
        commands = Mock()
        commands.run.side_effect = run
        gate = worker.NativeGuard(capability, probe.avx2.file_receipt(capability), dll, layout, commands=commands)
        return gate, readers, calls

    def worker_fixture(self, stack, *, bad_capability=None, guard_error=None):
        package = self.root / 'worker-package'
        package.mkdir()
        dll = package / 'libomnivoice.dll'; dll.write_bytes(b'inert optimized image')
        capability = package / 'capability.exe'; capability.write_bytes(b'inert baseline observer')
        layout = package / 'abi-layout.json'; layout.write_bytes(b'{"inert":"layout"}')
        model_dir = self.root / 'models'; model_dir.mkdir()
        rows = {}
        for role in ('base', 'codec'):
            raw = ('inert ' + role).encode('ascii')
            name = role + '.gguf'; (model_dir / name).write_bytes(raw)
            rows[role] = dict(name=name, bytes=len(raw), sha256=sha256(raw).hexdigest())
        reference = self.root / 'reference.wav'
        with wave.open(str(reference), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x01\x00' * (3 * 24000))
        request = self.root / 'request.json'
        probe.producer.write_json(request, dict(transcript=probe.reader.REFERENCE_TEXT, text=probe.TEXT, language='uk'))
        output_dir = self.root / 'worker-output'; output_dir.mkdir()
        args = SimpleNamespace(seconds=600, cpu_slots=2, dll=dll, models=model_dir, reference=reference,
            layout=layout, output=output_dir / 'out.wav',
            dll_sha256=probe.producer.digest(dll), reference_sha256=probe.producer.digest(reference),
            request_file=request, request_sha256=probe.producer.digest(request),
            product=self.root / 'product', control_commit='1' * 40, capability_exe=capability,
            capability_bytes=capability.stat().st_size, capability_sha256=probe.producer.digest(capability))
        calls, readers = [], []
        stack.enter_context(patch.dict(os.environ, {}, clear=False))
        original_open = probe.avx2.open_reader
        def opened(path):
            handle = original_open(path); readers.append(handle); return handle
        stack.enter_context(patch.object(probe.avx2, 'open_reader', side_effect=opened))
        stack.enter_context(patch.object(probe.avx2, 'process_affinity', return_value=(3, 15)))
        stack.enter_context(patch.object(probe.avx2.pe, 'inspect_file', return_value={'dll': False, 'subsystem': 3}))
        stack.enter_context(patch.object(worker, 'sys', SimpleNamespace(platform='win32',
            version_info=(3, 11, 18), version='synthetic source boundary', dont_write_bytecode=True,
            flags=SimpleNamespace(isolated=1, utf8_mode=1), addaudithook=lambda hook: calls.append('audit'),
            stderr=io.StringIO())))
        stack.enter_context(patch.object(worker.importlib.metadata, 'distributions', return_value=[]))
        stack.enter_context(patch.object(worker.producer, 'source_admission',
            return_value=(self.root / 'control', args.product, {'fixture': 'source boundary'})))
        stack.enter_context(patch.object(worker.producer, 'load_process_helpers', return_value=()))
        stack.enter_context(patch.object(worker, 'model_rows', return_value=rows))
        budget = two_cases.cpu_row()
        stack.enter_context(patch.object(worker, 'cpu_slot', return_value=budget))
        stack.enter_context(patch.object(worker, 'recheck_two_cpu_slot', return_value=budget))
        def guard(label, argv, **kwargs):
            calls.append(label)
            self.assertTrue(all(not handle.closed for handle in readers))
            if guard_error is not None:
                raise guard_error
            raw = copy.deepcopy(bad_capability if bad_capability is not None else avx_cases.capabilities())
            return self.file('worker-capability-' + str(len(calls)) + '.json', json.dumps(raw).encode('ascii'))
        commands = Mock(); commands.run.side_effect = guard
        stack.enter_context(patch.object(worker.producer, 'Commands', return_value=commands))
        def abi(*args):
            calls.append('ABI_LOAD')
            return {'result': 'inert native ABI observation'}
        native = stack.enter_context(patch.object(worker, 'native_check', side_effect=abi))
        def load_dll(*args, **kwargs):
            calls.append('INFERENCE_LOAD'); return object()
        library = stack.enter_context(patch.object(worker.C, 'CDLL', side_effect=load_dll))
        stack.enter_context(patch.object(worker, 'native_languages', return_value=['uk']))
        def render(library, paths, pcm, **kwargs):
            calls.append('RENDER')
            self.assertEqual(kwargs['text'], probe.TEXT)
            self.assertEqual(kwargs['transcript'], probe.reader.REFERENCE_TEXT)
            self.assertEqual(kwargs['language'], 'uk')
            return b'\x01\x00' * 240, {'frames': 240, 'sample_rate': 24000}
        rendered = stack.enter_context(patch.object(worker, 'render', side_effect=render))
        return args, calls, readers, native, library, rendered

    def test_plan_is_inert_and_preserves_the_exact_controlled_experiment(self):
        with patch.object(probe, 'ArtifactClient', side_effect=AssertionError('no acquisition in plan')), \
             patch.object(sys, 'stdout', io.StringIO()) as output:
            self.assertEqual(probe.main(['plan']), 0)
        row = json.loads(output.getvalue())
        self.assertEqual((row['cpu_slots'], row['timeout_seconds']), (2, 600))
        self.assertEqual(tuple(row['request']), probe.baseline.REFERENCE_REQUEST)
        self.assertEqual(tuple(row['reference_reuse']), probe.baseline.REFERENCE_ARTIFACT)
        self.assertEqual(row['product_runtime_admission'], 'NOT_GRANTED')
        self.assertEqual(probe.TEXT, 'На горі стоїть ста́рий за́мок. На дверях висить нови́й замо́к.')

    def test_absent_measured_pins_refuse_before_source_or_external_commands(self):
        for missing in ('OBSERVED_ARTIFACT', 'OBSERVED_DLL'):
            with self.subTest(missing=missing), patch.object(probe, missing, None), \
                 patch.object(probe, 'binding', side_effect=AssertionError('no source operation')), \
                 patch.object(probe, 'ArtifactClient', side_effect=AssertionError('no external request')):
                with self.assertRaisesRegex(ValueError, 'observations are still required'):
                    probe.qualify(SimpleNamespace(accept_personal_noncommercial_public=True))

    def test_original_run_and_artifact_identity_cannot_be_relabelled(self):
        self.pins()
        run = dict(id=probe.PRODUCER_RUN, run_attempt=1, head_sha=probe.PRODUCER_HEAD,
            head_branch=probe.PRODUCER_BRANCH, event='push', path=probe.PRODUCER_WORKFLOW,
            status='completed', conclusion='success', repository={'full_name': probe.REPOSITORY},
            head_repository={'full_name': probe.REPOSITORY})
        self.assertIs(probe.validate_run(run), run)
        jobs = dict(total_count=3, jobs=[dict(id=identity, name=name,
            run_id=probe.PRODUCER_RUN, run_attempt=1, head_sha=probe.PRODUCER_HEAD,
            status='completed', conclusion='success') for identity, name in (
                (144665188789, 'Producer contracts / windows-2022'),
                (144665189394, 'Producer contracts / ubuntu-24.04'),
                (probe.PRODUCER_JOB, 'Two explicit AVX2 DLLs and guarded native ABI/count witnesses'))])
        self.assertIs(probe.validate_jobs(jobs), jobs)
        route = '/actions/runs/' + str(probe.PRODUCER_RUN) + '/jobs?per_page=100'
        url = 'https://api.github.com/repos/' + probe.REPOSITORY + route
        opener = Mock()
        opener.open.return_value = old.Reply(json.dumps(jobs).encode('ascii'), url)
        client = probe.ArtifactClient('inert-read-token', time.monotonic() + 60, opener=opener)
        self.assertEqual(client.json(route), jobs)
        actual_request = opener.open.call_args.args[0]
        self.assertEqual(actual_request.full_url, url)
        self.assertEqual(actual_request.get_header('Authorization'), 'Bearer inert-read-token')
        opener.open.return_value = old.Reply(b'{}', 'https://foreign.invalid/jobs')
        with self.assertRaisesRegex(ValueError, 'unredirected'):
            client.json(route)
        for key, value in (('id', 7), ('head_sha', 'e' * 40), ('conclusion', 'failure'), ('run_attempt', 2)):
            changed = copy.deepcopy(jobs); changed['jobs'][-1][key] = value
            with self.subTest(job_key=key), self.assertRaises(ValueError):
                probe.validate_jobs(changed)
        for changed in (dict(jobs, total_count=4), dict(jobs, jobs=jobs['jobs'][:-1]),
                        dict(jobs, jobs=[jobs['jobs'][0]] * 3)):
            with self.subTest(job_shape=changed), self.assertRaises(ValueError):
                probe.validate_jobs(changed)
        for key, value in (('head_sha', 'f' * 40), ('run_attempt', 2), ('conclusion', 'failure'),
                           ('head_branch', probe.baseline.PRODUCER_BRANCH)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_run(dict(run, **{key: value}))
        artifact = dict(id=123, size_in_bytes=456, digest='sha256:' + 'c' * 64,
            name=probe.ARTIFACT_NAME, expired=False,
            workflow_run={key: run[key] for key in ('id', 'head_sha', 'head_branch')})
        self.assertIs(probe.validate_artifact(artifact), artifact)
        for key, value in (('id', 124), ('size_in_bytes', 457), ('digest', 'sha256:' + 'd' * 64),
                           ('name', probe.baseline.ARTIFACT_NAME), ('expired', True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_artifact(dict(artifact, **{key: value}))

    def test_complete_original_zip_extracts_only_the_declared_baseline_observer(self):
        path = self.root / 'original.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            for name in probe.SELECTED:
                archive.writestr(probe.PREFIX + name, ('inert ' + name).encode('ascii'))
            archive.writestr(probe.PREFIX + 'build-a/abi-layout.exe', b'never extracted or executed')
        row = probe.file_row(path, probe.MAX_ZIP)
        self.pins(artifact=(123, row['bytes'], row['sha256']))
        value = probe.extract_artifact(path, self.root / 'selected', row,
            admitted=SimpleNamespace(setup=old.setup), check=lambda: False)
        self.assertEqual(set(value['selected']), set(probe.SELECTED))
        self.assertTrue(all(item['crc_verified'] for item in value['members'].values()))
        self.assertTrue((self.root / 'selected/build-a/capability.exe').is_file())
        self.assertFalse((self.root / 'selected/build-a/abi-layout.exe').exists())
        self.assertEqual(value['archive_use']['status'], 'VERIFIED')
        # A caller may recompute its own metadata, but cannot authorize a
        # replacement observer by resealing a different otherwise valid ZIP.
        resealed = self.root / 'resealed.zip'
        with zipfile.ZipFile(path) as original, zipfile.ZipFile(resealed, 'w') as archive:
            for member in original.infolist():
                raw = original.read(member)
                if member.filename == probe.PREFIX + 'build-a/capability.exe':
                    raw += b'caller replacement'
                archive.writestr(member, raw)
        changed = probe.file_row(resealed, probe.MAX_ZIP)
        refused = self.root / 'must-not-extract'
        with self.assertRaisesRegex(ValueError, 'exact authenticated optimized artifact'):
            probe.extract_artifact(resealed, refused, changed,
                admitted=SimpleNamespace(setup=old.setup), check=lambda: False)
        self.assertFalse(refused.exists())

    def test_both_original_optimized_builds_require_real_file_pe_and_guard_receipts(self):
        directory, _ = self.producer_fixture()
        value = probe.validate_producer(directory)
        self.assertEqual(value['variant'], probe.avx2.CONTRACT['variant'])
        self.assertFalse(value['product_runtime_admission'])
        self.assertEqual(value['builds']['build-a']['artifact'], value['builds']['build-b']['artifact'])
        self.assertEqual(value['builds']['build-a']['capability']['binary'],
                         value['builds']['build-b']['capability']['binary'])

    def test_resealed_or_missing_native_guard_and_changed_second_binary_refuse(self):
        directory, _ = self.producer_fixture()
        path = directory / 'build-b/guarded-abi.json'
        original = path.read_bytes()
        value = json.loads(original)
        for key, changed in (('variant', 'legacy'), ('status', 'PASS'),
                             ('capability_binary', {'bytes': 1, 'sha256': '0' * 64}),
                             ('model_inference', 'PASS')):
            with self.subTest(key=key):
                self.replace_fixture_json(path, dict(value, **{key: changed}))
                with self.assertRaises(ValueError):
                    probe.validate_producer(directory)
                path.write_bytes(original)
        dll = directory / 'build-b/libomnivoice.dll'
        dll.write_bytes(dll.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'measured immutable'):
            probe.validate_producer(directory)

    def test_actual_kernel_compiler_flags_are_revalidated_from_original_bytes(self):
        package = self.root / 'compile'; package.mkdir()
        row, raw = self.compile_fixture(package)
        self.assertEqual(probe.validate_compilation(package, row), row['compiler_observation'])
        for flag in ('-mavx2', '-mfma'):
            changed = copy.deepcopy(raw)
            changed[0]['command'] = changed[0]['command'].replace(flag, '')
            self.replace_fixture_json(package / 'compile_commands.json', changed)
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                probe.validate_compilation(package, row)
        self.replace_fixture_json(package / 'compile_commands.json', raw)
        row['command_configuration'][-1] = '-DGGML_AVX512=ON'
        with self.assertRaises(ValueError):
            probe.validate_compilation(package, row)

    def test_two_fresh_guards_hold_all_inputs_and_preserve_order(self):
        with ExitStack() as stack:
            gate, readers, calls = self.guard_fixture(stack)
            with gate:
                gate.before_load('native-abi')
                gate.before_load('native-library-load')
                self.assertEqual(len(readers), 3)
                self.assertTrue(all(not item.closed for item in readers))
                with self.assertRaises(ValueError):
                    gate.before_load('native-library-load')
            self.assertTrue(all(item.closed for item in readers))
            self.assertEqual(len(calls), 2)
            self.assertEqual([row['site'] for row in gate.observations],
                             ['native-abi', 'native-library-load'])

    def test_changed_loader_mask_refuses_before_the_next_observer(self):
        with ExitStack() as stack:
            gate, readers, calls = self.guard_fixture(stack, masks=[(3, 15), (3, 15), (7, 15), (7, 15)])
            with self.assertRaisesRegex(ValueError, 'actual two-CPU') as caught:
                with gate:
                    gate.before_load('native-abi')
                    gate.before_load('native-library-load')
            self.assertEqual(len(calls), 1)
            self.assertTrue(all(item.closed for item in readers))
            self.assertIn('Final native guard mask', '\n'.join(caught.exception.__notes__))

    def test_actual_worker_checks_each_guard_before_the_corresponding_dll_load(self):
        with ExitStack() as stack:
            args, calls, readers, native, library, rendered = self.worker_fixture(stack)
            result = worker.run(args)
            self.assertEqual(calls, ['audit', 'inference-capability-native-abi', 'ABI_LOAD',
                                    'inference-capability-native-library-load', 'INFERENCE_LOAD', 'RENDER'])
            self.assertEqual((native.call_count, library.call_count), (1, 1))
            self.assertEqual(rendered.call_count, 1)
            self.assertTrue(all(handle.closed for handle in readers))
            self.assertEqual([row['site'] for row in result['capabilities_before_load']],
                             ['native-abi', 'native-library-load'])
            self.assertEqual(result['capability_inputs_after']['runtime'], result['inputs']['runtime'])

    def test_actual_worker_never_loads_after_missing_os_state_or_guard_timeout(self):
        for boundary in ('os-state', 'timeout'):
            with self.subTest(boundary=boundary), tempfile.TemporaryDirectory(dir=self.root) as temp:
                previous = self.root
                self.root = Path(temp).resolve()
                try:
                    with ExitStack() as stack:
                        bad = avx_cases.capabilities(); bad['processors'][0]['xcr0'] = 3
                        original = TimeoutError('original guard deadline')
                        args, calls, readers, native, library, rendered = self.worker_fixture(stack,
                            bad_capability=bad if boundary == 'os-state' else None,
                            guard_error=original if boundary == 'timeout' else None)
                        with self.assertRaises((ValueError, TimeoutError)) as caught:
                            worker.run(args)
                        if boundary == 'timeout':
                            self.assertIs(caught.exception, original)
                        self.assertFalse(native.called or library.called or rendered.called)
                        self.assertTrue(all(handle.closed for handle in readers))
                finally:
                    self.root = previous

    def test_original_python_network_and_subprocess_refusals_remain_strict(self):
        capability = self.file('observer/capability.exe')
        policy = worker.OfflinePolicy()
        # Even the exact native observer has no general Popen audit exception.
        argv = (str(capability), [str(capability)], str(capability.parent), {})
        for event, args in (('subprocess.Popen', argv),
                            ('subprocess.Popen', (None, '"C:/guard.exe"', 'C:/', {})),
                            ('socket.connect', ()), ('socket.getaddrinfo', ()), ('os.system', ())):
            with self.subTest(event=event), self.assertRaises(PermissionError):
                policy(event, args)
        policy('open', ('inert local evidence', 'rb', 0))


    def test_primary_guard_timeout_survives_input_close_failure(self):
        with ExitStack() as stack:
            original = TimeoutError('original capability deadline')
            gate, readers, calls = self.guard_fixture(stack, command_error=original)
            close = gate.held.close
            def failed_close():
                close()
                raise OSError('secondary close')
            stack.enter_context(patch.object(gate.held, 'close', side_effect=failed_close))
            with self.assertRaises(TimeoutError) as caught:
                with gate:
                    gate.before_load('native-abi')
            self.assertIs(caught.exception, original)
            self.assertTrue(all(handle.closed for handle in readers))
            self.assertIn('secondary close', '\n'.join(original.__notes__))

        directory, originals = self.original_fixture('source')
        for mode in ('short-write', 'flush-error', 'chunk-error'):
            with self.subTest(retention_failure=mode), ExitStack() as stack:
                original = TimeoutError('original operation deadline')
                readers, native_open = [], probe.avx2.open_reader
                class RetainedReader:
                    def __init__(self, stream, outer):
                        self.stream, self.outer = stream, outer
                    def __getattr__(self, name):
                        return getattr(self.stream, name)
                    def close(self):
                        self.stream.close()
                        if mode == 'chunk-error' and self.outer:
                            raise OSError('secondary retained-reader close')
                def opened(path):
                    stream = RetainedReader(native_open(path), len(readers) % 2 == 0)
                    readers.append(stream)
                    return stream
                class FailedOutput(io.StringIO):
                    def write(self, value):
                        if mode == 'short-write':
                            return super().write(value[:-1])
                        if mode == 'chunk-error' and value.startswith('OMNI_ORIGINAL_CHUNK '):
                            raise BrokenPipeError('secondary chunk output')
                        return super().write(value)
                    def flush(self):
                        if mode == 'flush-error':
                            raise OSError('secondary primary flush')
                        return super().flush()
                output = FailedOutput()
                stack.enter_context(patch.object(probe.avx2, 'open_reader', side_effect=opened))
                stack.enter_context(patch.object(sys, 'stdout', output))
                retained = probe.retain_primary_originals(
                    directory, phase='source', control_commit='a' * 40, first=original)
                self.assertIs(retained, original)
                self.assertTrue(readers and all(row.closed for row in readers))
                self.assertTrue(original.__notes__)
                self.assertNotIn('"gate_status": "PASS"', output.getvalue())
        # A failed native command has no synthetic output. Its original timeout
        # and every absent expected file are carried into the final frame.
        missing = self.root / 'missing-native'; missing.mkdir()
        original = TimeoutError('native timeout without PCM')
        with patch.object(sys, 'stdout', io.StringIO()) as output:
            retained = probe.retain_primary_originals(
                missing, phase='native', control_commit='a' * 40, first=original)
        self.assertIs(retained, original)
        frame = json.loads(output.getvalue().split(' ', 1)[1])
        self.assertEqual(frame['gate_status'], 'FAIL')
        self.assertEqual(frame['retention_status'], 'AVAILABLE_FAILURE_ORIGINALS')
        self.assertEqual(frame['originals'], [])
        self.assertIn('omnivoice-cpu-uk.wav', frame['missing'])

    def test_final_guard_receipt_requires_both_original_stdout_and_process_identity(self):
        chosen = dict(artifact={'bytes': 4, 'sha256': 'a' * 64}, image={'fixture': 'PE'},
                      layout={'fixture': 'layout'}, capability={'binary': {'bytes': 5, 'sha256': 'b' * 64}})
        output = self.root / 'child'; output.mkdir()
        self.file('child/original-producer/build-a/abi-layout.json', b'{"fixture":"layout"}')
        budget = two_cases.cpu_row()
        reference, request, pcm = ({'bytes': 6, 'sha256': 'c' * 64},
                                   {'bytes': 7, 'sha256': 'd' * 64},
                                   {'bytes': 8, 'sha256': 'e' * 64})
        receipt = dict(status='NATIVE_CPU_INFERENCE_PASS', runtime_admission='NOT_GRANTED_BY_THIS_OBSERVATION',
            application_build_install='NOT_RUN', registered_product_adapter='NOT_RUN', reader='NOT_RUN',
            listening='NOT_RUN', language='uk', native_declared_language_count=646, seconds=1,
            cpu_budget=budget, cpu_budget_after=budget, output=pcm,
            native_abi={'result': 'NATIVE_ABI_PASS', 'runtime': chosen['image'], 'layout': chosen['layout']},
            variant=probe.avx2.CONTRACT['variant'], capability_binary=chosen['capability']['binary'],
            capability_source=probe.avx2.CONTRACT['capability_source'], guard_source_control='1' * 40,
            capabilities_before_load=[])
        receipt['inputs'] = dict(runtime=chosen['artifact'], reference=reference, request=request,
            models={role: {key: row[key] for key in ('bytes', 'sha256')}
                    for role, row in probe.models.model_rows().items()})
        receipt['inputs_after'] = copy.deepcopy(receipt['inputs'])
        for index, site in enumerate(('native-abi', 'native-library-load')):
            prefix = str(index).zfill(2) + '-inference-capability-' + site
            stream = self.file('child/avx2-capability-commands/' + prefix + '.stdout.log',
                               json.dumps(avx_cases.capabilities()).encode('ascii'))
            command = dict(label='inference-capability-' + site, status='PASS', exit_code=0, pid=71,
                           stdout=stream.name, stderr=prefix + '.stderr.log')
            probe.producer.write_json(stream.with_name(prefix + '.json'), command)
            receipt['capabilities_before_load'].append(dict(site=site, capability=avx_cases.capabilities(),
                capability_binary=chosen['capability']['binary'], loader_process_mask=3, loader_system_mask=15,
                original=dict(path=stream.name, **probe.file_row(stream, 32768))))
        receipt['capability_inputs_after'] = dict(capability=chosen['capability']['binary'],
            runtime=chosen['artifact'], layout=probe.file_row(output / 'original-producer/build-a/abi-layout.json', 65536))
        arguments = dict(receipt=receipt, artifacts={'builds': {'build-a': chosen}}, reference=reference,
            request=request, pcm=pcm, cpu_observation=dict(status='OBSERVED_CONFIGURED_TWO',
                before=budget, after=budget, native_configured_threads=2), output=output, control_commit='1' * 40)
        self.assertIs(probe.verify_guarded_child(**arguments), receipt)
        for change in ('missing', 'pid', 'hash', 'mask', 'after'):
            broken = copy.deepcopy(receipt)
            if change == 'missing':
                broken['capabilities_before_load'].pop()
            elif change == 'pid':
                broken['capabilities_before_load'][0]['capability']['pid'] += 1
            elif change == 'hash':
                broken['capabilities_before_load'][0]['original']['sha256'] = '0' * 64
            elif change == 'mask':
                broken['capabilities_before_load'][1]['loader_process_mask'] = 7
            else:
                broken['capability_inputs_after']['runtime']['sha256'] = '0' * 64
            with self.subTest(change=change), self.assertRaises(ValueError):
                probe.verify_guarded_child(**dict(arguments, receipt=broken))

    def test_isolated_new_cli_imports_from_a_foreign_working_directory(self):
        for filename in ('qualify_res02_omnivoice_avx2_inference.py', 'res02_omnivoice_avx2_inference_worker.py'):
            child = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(SCRIPTS / filename), '--help'],
                cwd=self.root, capture_output=True, timeout=20, check=False)
            self.assertEqual(child.returncode, 0, child.stderr.decode('utf-8', 'replace'))
            self.assertIn(b'usage:', child.stdout)

    def test_full_legacy_contract_inventory_and_finite_cli_are_preserved(self):
        self.assertEqual(probe.CONTRACTS[:len(probe.baseline.CONTRACTS)], probe.baseline.CONTRACTS)
        self.assertEqual(sum(count for _, count in probe.baseline.CONTRACTS), 177)
        self.assertEqual(probe.CONTRACTS[-2:], (
            ('tests/packaging/test_res02_omnivoice_avx2.py', 24),
            ('tests/packaging/test_res02_omnivoice_avx2_inference.py', 16)))
        self.assertEqual(unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries).countTestCases(), 16)
        for unexpected in ('--seconds', '--cpu-slots', '--model-url', '--producer-run'):
            with patch.object(sys, 'stderr', io.StringIO()), self.assertRaises(SystemExit) as caught:
                probe.main(['plan', unexpected, '2'])
            self.assertEqual(caught.exception.code, 2)

        # Build the unchanged acquisition's real public-reference directory from
        # an authenticated inert ZIP. The production path is the independent
        # oracle here; constructing a file from original_plan alone is not.
        folder, reference_row, _ = two_cases.TwoCpuContracts.reference_fixture(self)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_STORED) as archive:
            for path in folder.iterdir():
                archive.writestr(probe.baseline.REFERENCE_PREFIX + path.name, path.read_bytes())
        body = buffer.getvalue()
        artifact = (15771916760, len(body), sha256(body).hexdigest())
        class ReferenceClient:
            def json(self, path):
                if path.endswith('/artifacts?per_page=100'):
                    return dict(total_count=1, artifacts=[two_cases.original_artifact()])
                if path.startswith('/actions/artifacts/'):
                    return two_cases.original_artifact()
                return two_cases.original_run()
            def download(self, selected, target):
                target.write_bytes(body)
                return dict(bytes=len(body), sha256=sha256(body).hexdigest(), authenticated_metadata=True)
        acquired = self.root / 'reference-acquired'; acquired.mkdir()
        with patch.object(probe.baseline, 'REFERENCE_WAV',
                          (reference_row['bytes'], reference_row['sha256'])), \
             patch.object(probe.baseline, 'REFERENCE_ARTIFACT', artifact):
            reference, evidence = probe.baseline.acquire_reference(
                ReferenceClient(), acquired, admitted=SimpleNamespace(setup=old.setup), check=lambda: False)
            validated, _ = probe.baseline.validate_reference_payload(reference.parent)
        self.assertEqual(reference, validated)
        relative = reference.relative_to(acquired).as_posix()
        self.assertEqual(relative, 'original-public-reference/public_piper_reference_24000.wav')
        self.assertIn((relative, 2 * 1024**2), probe.original_plan('native'))
        self.assertNotIn(('public_piper_reference_24000.wav', 2 * 1024**2),
                         probe.original_plan('native'))
        self.assertEqual(evidence['archive_use']['status'], 'VERIFIED')
        with patch.object(sys, 'stdout', io.StringIO()) as output:
            observed = probe.emit_original_file(acquired, relative, reference_row,
                                                phase='native', maximum=2 * 1024**2)
        chunks = [json.loads(line.split(' ', 1)[1]) for line in output.getvalue().splitlines()
                  if line.startswith('OMNI_ORIGINAL_CHUNK ')]
        self.assertEqual(b''.join(base64.b64decode(row['base64'], validate=True) for row in chunks),
                         (folder / reference.name).read_bytes())
        self.assertEqual(observed['sha256'], reference_row['sha256'])

        # Full original byte framing is mandatory even when optional archive
        # storage is unavailable. Both finite inventories use the same reader.
        for phase in ('source', 'native'):
            with self.subTest(primary_phase=phase):
                directory, originals = self.original_fixture(phase)
                readers, original_open = [], probe.avx2.open_reader
                def opened(path):
                    stream = original_open(path)
                    readers.append(stream)
                    return stream
                case = self
                class ObservedOutput(io.StringIO):
                    def write(self, value):
                        if value.startswith('OMNI_ORIGINAL_CHUNK '):
                            case.assertTrue(any(not stream.closed for stream in readers))
                        if value.startswith('OMNI_ORIGINAL_END '):
                            case.assertTrue(all(stream.closed for stream in readers))
                        return super().write(value)
                with patch.object(probe.avx2, 'open_reader', side_effect=opened), \
                     patch.object(sys, 'stdout', ObservedOutput()) as output:
                    error = probe.retain_primary_originals(directory, phase=phase, control_commit='a' * 40)
                self.assertIsNone(error)
                self.assertTrue(readers and all(stream.closed for stream in readers))
                self.decoded_original_frames(output.getvalue(), phase, originals)
                for relative, expected in originals.items():
                    self.assertEqual((directory / relative).read_bytes(), expected)
        directory = self.root / 'originals-source'
        report = directory / 'source-contracts.json'
        original = report.read_bytes()
        expected = {'bytes': len(original), 'sha256': sha256(original).hexdigest()}
        for changed in ({'bytes': len(original), 'sha256': '0' * 64},
                        {'bytes': True, 'sha256': expected['sha256']}):
            with self.subTest(changed_original=changed), patch.object(sys, 'stdout', io.StringIO()) as output:
                with self.assertRaises(ValueError):
                    probe.emit_original_file(directory, report.name, changed,
                        phase='source', maximum=probe.MAX_JSON)
                self.assertEqual(output.getvalue(), '')
        for case in ('missing', 'individual-bound', 'aggregate-bound'):
            with self.subTest(refusal=case), ExitStack() as stack:
                if case == 'missing':
                    report.unlink()
                elif case == 'individual-bound':
                    stack.enter_context(patch.object(probe, 'MAX_JSON', 8))
                else:
                    stack.enter_context(patch.object(probe, 'PRIMARY_SOURCE_BYTES', 8))
                output = stack.enter_context(patch.object(sys, 'stdout', io.StringIO()))
                error = probe.retain_primary_originals(directory, phase='source', control_commit='a' * 40)
                self.assertIsInstance(error, ValueError)
                complete = [json.loads(line.split(' ', 1)[1]) for line in output.getvalue().splitlines()
                            if line.startswith('OMNI_ORIGINAL_COMPLETE ')]
                self.assertEqual(len(complete), 1)
                self.assertEqual(complete[0]['gate_status'], 'FAIL')
                self.assertEqual(complete[0]['retention_status'], 'INCOMPLETE')
                if case == 'missing':
                    report.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
