"""Source contracts for the explicitly declared two-CPU counterpart.

Native API/log values and original-archive responses below are synthetic fixtures.
Real source admission helpers, ZIP/CRC/hash reads, resource locks, ordinary owned
children and first-error lifetimes execute. No model or native DLL is qualified.
"""
from __future__ import annotations

import copy
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import qualify_res02_omnivoice_cpu_inference as probe
import res02_omnivoice_cpu_inference_worker as worker

spec = importlib.util.spec_from_file_location('_res02_two_cpu_existing_fixtures',
    ROOT / 'tests/packaging/test_res02_omnivoice_cpu_inference.py')
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)


def cpu_row():
    return dict(slots=2, allowed_mask=15, selected_mask=3, observed_mask=3,
                system_mask=15, logical_processors=4, expected_native_threads=2,
                thread_environment={name: '2' for name in probe.CPU_ENVIRONMENT})


def cpu_log(*, after=True, count=2):
    row = cpu_row()
    text = 'OMNI_CPU_AFFINITY ' + json.dumps(row, sort_keys=True) + '\n'
    text += '[Load] LM backend: CPU (CPU threads: ' + str(count) + ')\n'
    text += '[MaskGIT-Step] 1/8 demask=11 remaining=725\n'
    if after:
        text += 'OMNI_CPU_AFFINITY_AFTER ' + json.dumps(row, sort_keys=True) + '\n'
    raw = text.encode('utf-8')
    return dict(content_status='FULL_UTF8', text=text, bytes=len(raw), sha256=sha256(raw).hexdigest())


def original_run():
    return dict(id=probe.REFERENCE_RUN, run_attempt=1, head_sha=probe.REFERENCE_HEAD,
        head_branch=probe.REFERENCE_BRANCH, event='push', path=probe.REFERENCE_WORKFLOW,
        status='completed', conclusion='failure',
        repository={'full_name': probe.REPOSITORY}, head_repository={'full_name': probe.REPOSITORY})


def original_artifact():
    identity, length, digest = probe.REFERENCE_ARTIFACT
    return dict(id=identity, size_in_bytes=length, digest='sha256:' + digest,
        name=probe.REFERENCE_NAME, expired=False,
        workflow_run={key: original_run()[key] for key in ('id', 'head_sha', 'head_branch')})


class TwoCpuContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)

    def kernel(self, *, mask=15, system=15, logical=4, apply=True):
        state = dict(mask=mask, system=system, logical=logical)
        kernel = SimpleNamespace(GetCurrentProcess=Mock(return_value=77),
                                 GetProcessAffinityMask=Mock(), SetProcessAffinityMask=Mock(),
                                 GetSystemInfo=Mock())
        def inspect(process, permitted, system_mask):
            permitted._obj.value, system_mask._obj.value = state['mask'], state['system']
            return 1
        def select(process, selected):
            if apply:
                state['mask'] = selected
            return 1
        def information(target):
            target._obj.logical_processors = state['logical']
        kernel.GetProcessAffinityMask.side_effect = inspect
        kernel.SetProcessAffinityMask.side_effect = select
        kernel.GetSystemInfo.side_effect = information
        return kernel, state

    def test_actual_affinity_api_shape_selects_only_two_existing_bits_and_default_one_survives(self):
        kernel, state = self.kernel(mask=0b10110, system=0b11111, logical=8)
        with patch.object(worker.C, 'WinDLL', return_value=kernel, create=True):
            with patch.dict(os.environ, {name: '2' for name in probe.CPU_ENVIRONMENT}):
                observed = worker.cpu_slot(2)
                self.assertEqual(observed['selected_mask'], 0b110)
                self.assertEqual(observed['observed_mask'], 0b110)
                self.assertEqual(observed['allowed_mask'], 0b10110)
                self.assertEqual(worker.recheck_two_cpu_slot(observed), observed)
        kernel.SetProcessAffinityMask.assert_called_once_with(77, 0b110)
        self.assertEqual(kernel.GetProcessAffinityMask.call_count, 3)
        kernel, state = self.kernel()
        with patch.object(worker.C, 'WinDLL', return_value=kernel, create=True):
            self.assertEqual(worker.cpu_slot(), dict(slots=1, allowed_mask=15, selected_mask=1))
        kernel.SetProcessAffinityMask.assert_called_once_with(77, 1)

    def test_insufficient_denied_or_unverified_affinity_never_passes(self):
        cases = ({'mask': 1}, {'logical': 2}, {'mask': 16}, {'mask': 0},
                 {'logical': 65}, {'apply': False})
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                kernel, _ = self.kernel(**kwargs)
                with patch.object(worker.C, 'WinDLL', return_value=kernel, create=True):
                    with patch.dict(os.environ, {name: '2' for name in probe.CPU_ENVIRONMENT}):
                        with self.assertRaises(ValueError):
                            worker.cpu_slot(2)
                if kwargs != {'apply': False}:
                    kernel.SetProcessAffinityMask.assert_not_called()
        for method in ('GetProcessAffinityMask', 'SetProcessAffinityMask'):
            kernel, _ = self.kernel()
            getattr(kernel, method).side_effect = None
            getattr(kernel, method).return_value = 0
            with self.subTest(method=method), patch.object(worker.C, 'WinDLL', return_value=kernel, create=True):
                with patch.dict(os.environ, {name: '2' for name in probe.CPU_ENVIRONMENT}):
                    with self.assertRaises(ValueError):
                        worker.cpu_slot(2)
        for value in (True, 0, 3, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                worker.cpu_slot(value)

    def test_actual_post_inference_affinity_and_environment_are_rechecked(self):
        for changed in ('mask', 'system', 'logical', 'environment'):
            kernel, state = self.kernel()
            with self.subTest(changed=changed), patch.object(worker.C, 'WinDLL', return_value=kernel, create=True):
                with patch.dict(os.environ, {name: '2' for name in probe.CPU_ENVIRONMENT}):
                    observed = worker.cpu_slot(2)
                    if changed == 'environment':
                        os.environ['OMP_NUM_THREADS'] = '1'
                    else:
                        state[changed] = {'mask': 1, 'system': 31, 'logical': 8}[changed]
                    with self.assertRaises(ValueError):
                        worker.recheck_two_cpu_slot(observed)

    def test_original_reference_api_is_literal_and_preserves_failed_run(self):
        self.assertEqual(probe.validate_reference_run(original_run()).get('run_attempt'), 1)
        self.assertEqual(probe.validate_reference_artifact(original_artifact())['id'], 15771916760)
        for key, value in (('conclusion', 'success'), ('run_attempt', 2),
                           ('head_sha', '0' * 40), ('id', True),
                           ('head_branch', 'another'), ('event', 'workflow_dispatch')):
            row = original_run()
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_reference_run(row)
        for key, value in (('id', 1), ('size_in_bytes', 1), ('digest', 'sha256:' + '0' * 64),
                           ('digest', None), ('expired', True), ('name', 'different')):
            row = original_artifact()
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_reference_artifact(row)
        row = original_artifact()
        row['workflow_run']['head_sha'] = '0' * 40
        with self.assertRaises(ValueError):
            probe.validate_reference_artifact(row)

    def reference_fixture(self):
        folder = self.root / 'fixture'
        folder.mkdir()
        reference = folder / probe.REFERENCE_MEMBERS[0]
        with wave.open(str(reference), 'wb') as audio:
            audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(struct.pack('<h', 1000) * 119815)
        reference_row = probe.file_row(reference, 2 * 1024**2)
        request = folder / 'public-request.json'
        probe.producer.write_json(request, dict(transcript=probe.reader.REFERENCE_TEXT,
                                               text=probe.TEXT, language='uk'))
        request_row = probe.file_row(request, 16000)
        self.assertEqual(request_row, dict(zip(('bytes', 'sha256'), probe.REFERENCE_REQUEST)))
        original = dict(schema=1, kind='res02-fixed-cpu-inference-qualification', status='FAIL',
            error=dict(type='AudioError', message='Audio worker exceeded its time allowance; completed chunks remain reusable.'),
            source=dict(control_commit=probe.REFERENCE_HEAD, control_tree=probe.REFERENCE_TREE,
                **dict(zip(('product_commit', 'product_tree', 'product_source'), probe.CONSUMER))),
            public_reference=dict(private_recording_input=False,
                transcript=probe.reader.REFERENCE_TEXT,
                transcript_sha256=sha256(probe.reader.REFERENCE_TEXT.encode('utf-8')).hexdigest(),
                model_revision='0f820d155f56c1eff931a0089e248431b2194181',
                manifest_sha256='4df9cff3864bad025752ea29415fd67ff456de34e4d513c6aaa03b4d48f8bfb2',
                converted=dict(reference_row, frames=119815, sample_rate=24000),
                native_inference='Piper registered adapter'),
            input_use={label: dict(reference=reference_row, request=request_row) for label in ('before', 'after')})
        probe.producer.write_json(folder / 'inference-qualification.json', original)
        return folder, reference_row, original

    def test_authenticated_original_archive_reuses_reference_and_reads_all_crc_without_execution(self):
        folder, reference_row, original = self.reference_fixture()
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, 'w', compression=zipfile.ZIP_STORED) as archive:
            for path in folder.iterdir():
                archive.writestr(probe.REFERENCE_PREFIX + path.name, path.read_bytes())
            archive.writestr('unselected/native.dll', b'inert fixture, never extracted')
        body = raw.getvalue()
        artifact_tuple = (15771916760, len(body), sha256(body).hexdigest())
        seen = []
        class Client:
            def json(self, path):
                seen.append(path)
                if path.endswith('/artifacts?per_page=100'):
                    return dict(total_count=1, artifacts=[original_artifact()])
                if path.startswith('/actions/artifacts/'):
                    return original_artifact()
                return original_run()
            def download(self, artifact, target):
                self.asserted = artifact
                target.write_bytes(body)
                return dict(bytes=len(body), sha256=sha256(body).hexdigest(), authenticated_metadata=True)
        output = self.root / 'evidence'
        output.mkdir()
        with patch.object(probe, 'REFERENCE_WAV', (reference_row['bytes'], reference_row['sha256'])):
            with patch.object(probe, 'REFERENCE_ARTIFACT', artifact_tuple):
                reference, evidence = probe.acquire_reference(Client(), output,
                    admitted=SimpleNamespace(setup=fixtures.setup), check=lambda: False)
        self.assertEqual(reference.read_bytes(), (folder / reference.name).read_bytes())
        self.assertEqual(evidence['original_outcome'], 'FAIL')
        self.assertEqual(evidence['reference_generation'], 'NOT_REPEATED')
        self.assertEqual(evidence['archive_use']['status'], 'VERIFIED')
        self.assertEqual(len(evidence['inventory']['members']), 4)
        self.assertTrue(all(row['crc_verified'] for row in evidence['inventory']['members'].values()))
        self.assertFalse((output / 'original-public-reference/unselected/native.dll').exists())
        self.assertEqual(seen.count('/actions/runs/' + str(probe.REFERENCE_RUN)), 2)
        self.assertEqual(seen.count('/actions/artifacts/' + str(probe.REFERENCE_ARTIFACT[0])), 2)
        corrupt = body.replace(b'inert fixture, never extracted', b'Inert fixture, never extracted', 1)
        self.assertNotEqual(corrupt, body)
        with self.assertRaises(zipfile.BadZipFile):
            probe._extract_members(io.BytesIO(corrupt), self.root / 'corrupt-unselected',
                lambda: False, prefix=probe.REFERENCE_PREFIX, selected_names=probe.REFERENCE_MEMBERS)

    def test_reference_bytes_provenance_requests_and_archive_names_fail_closed(self):
        folder, row, original = self.reference_fixture()
        with patch.object(probe, 'REFERENCE_WAV', (row['bytes'], row['sha256'])):
            for change in (
                    lambda x: x.update(status='PASS'),
                    lambda x: x['source'].update(control_commit='0' * 40),
                    lambda x: x['public_reference'].update(private_recording_input=True),
                    lambda x: x['public_reference'].update(transcript='changed'),
                    lambda x: x['public_reference'].update(model_revision='0' * 40),
                    lambda x: x['input_use']['after']['reference'].update(sha256='0' * 64)):
                changed = copy.deepcopy(original)
                change(changed)
                (folder / 'inference-qualification.json').write_text(json.dumps(changed), encoding='utf-8')
                with self.assertRaises(ValueError):
                    probe.validate_reference_payload(folder)
            (folder / 'inference-qualification.json').write_text(json.dumps(original), encoding='utf-8')
            request = folder / 'public-request.json'
            request.write_bytes(request.read_bytes() + b' ')
            with self.assertRaises(ValueError):
                probe.validate_reference_payload(folder)
        for index, name in enumerate(('../escape', 'A\\B', 'nul\0hidden')):
            raw = io.BytesIO()
            with zipfile.ZipFile(raw, 'w') as archive:
                archive.writestr(name, b'unsafe')
            raw.seek(0)
            with self.subTest(name=name), self.assertRaises(ValueError):
                probe._extract_members(raw, self.root / ('unsafe-' + str(index)), lambda: False,
                    prefix=probe.REFERENCE_PREFIX, selected_names=probe.REFERENCE_MEMBERS)

    def test_original_native_log_must_bind_exact_count_and_before_after_affinity(self):
        stream = cpu_log()
        observed = probe.observe_two_cpu_log(stream, completed=True)
        self.assertEqual(observed['native_configured_threads'], 2)
        self.assertEqual(observed['before'], observed['after'])
        partial = probe.observe_two_cpu_log(cpu_log(after=False), completed=False)
        self.assertEqual(partial['after'], 'NOT_RECORDED')
        for bad, completed in ((cpu_log(count=1), False), (cpu_log(count=3), True),
                               (cpu_log(after=False), True), (dict(stream, sha256='0' * 64), True),
                               (dict(stream, content_status='TRUNCATED'), False)):
            with self.subTest(bad=bad.get('sha256'), completed=completed), self.assertRaises(ValueError):
                probe.observe_two_cpu_log(bad, completed=completed)
        for key, value in (('selected_mask', 1), ('allowed_mask', 1), ('observed_mask', 15),
                           ('logical_processors', 2), ('expected_native_threads', True),
                           ('thread_environment', {'OMP_NUM_THREADS': '2'})):
            changed = cpu_row()
            changed[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                probe.validate_two_cpu_budget(changed)
        values = fixtures.ChildEvidenceTests().fixture()
        values[0].update(cpu_budget=cpu_row(), cpu_budget_after=cpu_row())
        self.assertIs(probe.verify_child(*values, cpu_slots=2, cpu_observation=observed), values[0])
        values[0]['cpu_budget_after']['selected_mask'] = 1
        with self.assertRaises(ValueError):
            probe.verify_child(*values, cpu_slots=2, cpu_observation=observed)

    def test_real_cpu_reservation_rejects_contention_and_releases_after_primary_error(self):
        from carr_library.operations import ResourceBroker, ResourceRequest, ResourceTimeout
        evidence, original = {}, TimeoutError('native deadline remains primary')
        directory = self.root / 'resources'
        with self.assertRaises(TimeoutError) as caught:
            with probe.two_cpu_resources(directory, check=lambda: False, evidence=evidence) as lease:
                self.assertEqual(lease.request.cpu_slots, 2)
                other = ResourceBroker(directory)
                with self.assertRaises(ResourceTimeout):
                    with other.reserve(ResourceRequest(cpu_slots=1), operation_id='challenger', timeout=0):
                        self.fail('A third CPU slot was admitted while two remain owned.')
                self.assertEqual(other.snapshot()['usage']['cpu_slots'], 2)
                raise original
        self.assertIs(caught.exception, original)
        self.assertEqual(evidence['held_after_command_settlement']['usage']['cpu_slots'], 2)
        self.assertEqual(evidence['after']['usage']['cpu_slots'], 0)
        with ResourceBroker(directory).reserve(ResourceRequest(cpu_slots=2), operation_id='after', timeout=0):
            pass

    def test_pending_native_cleanup_keeps_real_cpu_lease_and_original_timeout(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        from carr_library.operations import ResourceBroker, ResourceRequest, ResourceTimeout
        for native_count in (2, 3):
            output = self.root / ('output-' + str(native_count))
            output.mkdir()
            evidence, event, original, observed = {}, Event(), TimeoutError('original native timeout'), []
            directory = self.root / ('resources-' + str(native_count))
            def start(argv, **kwargs):
                self.assertEqual({name: kwargs['env'][name] for name in probe.CPU_ENVIRONMENT},
                                 {name: '2' for name in probe.CPU_ENVIRONMENT})
                kwargs['stderr'].write(cpu_log(after=False, count=native_count)['text'].encode('utf-8'))
                kwargs['stderr'].flush()
                observed.extend((kwargs['stdout'], kwargs['stderr']))
                error = AudioCleanupPending('actual pending contract fixture',
                                            cleanup_owner=SimpleNamespace(quiescent_event=event))
                raise error from original
            def settle(error):
                self.assertTrue(all(not stream.closed for stream in observed))
                other = ResourceBroker(directory)
                self.assertEqual(other.snapshot()['usage']['cpu_slots'], 2)
                with self.assertRaises(ResourceTimeout):
                    with other.reserve(ResourceRequest(cpu_slots=1), operation_id='pending-challenger', timeout=0):
                        self.fail('Cleanup released the live resource reservation.')
                event.set()
            with self.subTest(native_count=native_count), patch.object(sys, 'stdout', io.StringIO()):
                with self.assertRaises(TimeoutError) as caught:
                    with probe.two_cpu_resources(directory, check=lambda: False, evidence=evidence):
                        probe.file_owned_command([sys.executable, 'inert-pending-fixture'],
                            output=output, label='pending-two', watch=(), seconds=600, check=lambda: False,
                            cpu_slots=2, helpers=(start, lambda child: True, settle, AudioCleanupPending))
            self.assertIs(caught.exception, original)
            self.assertTrue(event.is_set())
            self.assertTrue(all(stream.closed for stream in observed))
            self.assertEqual(evidence['after']['usage']['cpu_slots'], 0)
            row = probe.producer.read_json(output / 'pending-two-command.json')
            self.assertEqual(row['owned_family_cleanup'], 'SETTLED_AFTER_PENDING')
            if native_count == 2:
                self.assertEqual(row['cpu_configuration']['native_configured_threads'], 2)
                self.assertEqual(row['cpu_configuration']['after'], 'NOT_RECORDED')
            else:
                self.assertEqual(row['cpu_configuration']['status'], 'NOT_CONFIRMED')
                self.assertIn('Actual two-CPU native evidence', '\n'.join(original.__notes__))

    def test_real_owned_child_receives_two_thread_environment_and_keeps_exact_deadline(self):
        from carr_library.audio import capture_process
        from carr_library.audio.capture_types import AudioCleanupPending
        children, evidence = [], {}
        output = self.root / 'output'
        output.mkdir()
        def start(argv, **kwargs):
            child = capture_process.start_owned_process(argv, **kwargs)
            children.append(child)
            return child
        # These native log strings are explicitly synthetic. The real child
        # proves environment/owner transfer, not an OmniVoice thread count.
        code = ('import json,os,sys; '
                'print(json.dumps({k:os.environ.get(k) for k in ' + repr(probe.CPU_ENVIRONMENT) + '})); '
                'sys.stderr.write(' + repr(cpu_log()['text']) + ')')
        try:
            with patch.object(sys, 'stdout', io.StringIO()):
                with probe.two_cpu_resources(self.root / 'resources', check=lambda: False, evidence=evidence):
                    result, row = probe.file_owned_command(
                        [sys.executable, '-I', '-B', '-X', 'utf8', '-c', code],
                        output=output, label='real-two', watch=(), seconds=600, check=lambda: False,
                        cpu_slots=2, helpers=(start, capture_process.stop_owned_process,
                                            capture_process.wait_for_cleanup, AudioCleanupPending))
            self.assertEqual(json.loads(result.stdout), {name: '2' for name in probe.CPU_ENVIRONMENT})
            self.assertEqual((row['timeout_seconds'], row['audio_budget_threads'], row['declared_cpu_slots']),
                             (600, 2, 2))
            self.assertEqual(row['owned_family_cleanup'], 'SETTLED')
            self.assertEqual(evidence['after']['usage']['cpu_slots'], 0)
        finally:
            for child in children:
                capture_process.stop_owned_process(child)

    def test_primary_failure_survives_resource_readback_and_release_errors(self):
        from carr_library.operations.broker import ResourceBroker, ResourceLease
        for boundary in ('readback', 'release'):
            evidence, original = {}, TimeoutError('native deadline first')
            original_snapshot, original_release = ResourceBroker.snapshot, ResourceLease.release
            calls = [0]
            def snapshot(owner, **kwargs):
                calls[0] += 1
                if boundary == 'readback' and calls[0] == 3:
                    raise OSError('secondary CPU snapshot')
                return original_snapshot(owner, **kwargs)
            def release(owner):
                original_release(owner)
                if boundary == 'release':
                    raise OSError('secondary CPU release')
            with self.subTest(boundary=boundary):
                with patch.object(ResourceBroker, 'snapshot', snapshot), patch.object(ResourceLease, 'release', release):
                    with self.assertRaises(TimeoutError) as caught:
                        with probe.two_cpu_resources(self.root / boundary, check=lambda: False, evidence=evidence):
                            raise original
                self.assertIs(caught.exception, original)
                self.assertIn('secondary CPU', '\n'.join(original.__notes__))
                self.assertEqual(evidence['after']['usage']['cpu_slots'], 0)

    def test_complete_historical_resource_verdict_and_explicit_cli_are_required(self):
        line = ('PASS: tests/operations/test_resources.py: junit_passed=63, failed=0, '
                'skipped=0, pytest_exit=0, elapsed_seconds=1.23')
        for ending in ('\n', '\r\n'):
            self.assertEqual(probe.resource_contract_verdict((line + ending).encode())['passed'], 63)
        for raw in (b'', (line + '\n' + line).encode(), line.replace('skipped=0', 'skipped=1').encode(),
                    line.replace('passed=63', 'passed=0').encode(),
                    line.replace('pytest_exit=0', 'pytest_exit=1').encode(),
                    (line + ' forged').encode(), line.replace('PASS:', 'FAIL:').encode()):
            with self.subTest(raw=raw[:80]), self.assertRaises(ValueError):
                probe.resource_contract_verdict(raw)
        with patch.object(probe, 'ArtifactClient', side_effect=AssertionError('no network in plan')):
            for args, expected in ((['plan'], 1), (['plan', '--cpu-slots', '2'], 2)):
                with patch.object(sys, 'stdout', io.StringIO()) as output:
                    self.assertEqual(probe.main(args), 0)
                plan = json.loads(output.getvalue())
                self.assertEqual((plan['cpu_slots'], plan['timeout_seconds']), (expected, 600))
        for invalid in ('0', '3', '-1', '1.5'):
            with patch.object(sys, 'stderr', io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    probe.main(['plan', '--cpu-slots', invalid])
            self.assertEqual(caught.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
