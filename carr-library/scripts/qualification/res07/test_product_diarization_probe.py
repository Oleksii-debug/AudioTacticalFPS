"""Small synthetic contracts for the bounded public product observer.

Only model execution is replaced in the storage tests. Native neural execution
belongs to the separate explicit Windows workflow step, never this unit suite.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import product_diarization_probe as probe
from compare_native_product import compare


class ProductProbeContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.pack = self.root / 'admitted'
        self.pack.mkdir()
        for relative, raw in (
            (probe.admitted.EXE, b'SYNTHETIC EXECUTABLE; NEVER RUN'),
            (probe.admitted.MODEL_FILE, b'SYNTHETIC MODEL; NEVER RUN'),
            ('notices/license.txt', b'Synthetic fixture notice'),
        ):
            target = self.pack / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        self.inventory = probe.admitted.inventory(self.pack)
        self.private = self.root / 'library'
        self.private.mkdir()
        self.evidence = self.root / 'evidence'
        self.evidence.mkdir()
        self.media = self.root / 'public.wav'
        self.media.write_bytes(b'SYNTHETIC HASH-BOUND PUBLIC MEDIA FIXTURE')

    def reviewed(self):
        return probe.materialize_runtime(self.pack, self.root / 'product', self.inventory,
            platform='windows-x86_64', executable=probe.admitted.EXE)

    def result(self, project, reviewed, *, empty=False):
        revised = deepcopy(project)
        rows = [] if empty else [dict(speaker='speaker_1', start_ms=0,
                                       end_ms=project['duration_ms'])]
        observation = dict(schema='res07-observation-v1', role='hypothesis',
            origin='observed_output', media_sha256=project['source']['input_sha256'],
            duration_ms=project['duration_ms'], text=None, cues=None, speakers=rows)
        checksums = dict(reviewed.manifest.files)
        revised['speaker_annotation'] = dict(mode='native_intervals',
            scope='observed_intervals', media_sha256=observation['media_sha256'],
            sha256=probe.subtitles._observation_digest(observation), observation=observation,
            runtime=dict(engine=probe.native.ENGINE, protocol=probe.native.PROTOCOL,
                model_id=probe.native.MODEL_ID, model_revision=probe.admitted.MODEL_REVISION,
                manifest_sha256=reviewed.manifest.manifest_sha256,
                executable_sha256=checksums[probe.admitted.EXE],
                model_sha256=checksums[probe.admitted.MODEL_FILE],
                decoded_sha256=observation['media_sha256'], rttm_sha256='1' * 64))
        for cue in revised['cues']:
            cue['speakers'] = [] if empty else ['speaker_1']
        return probe.subtitles.validate_project(revised)

    def test_independent_complete_pack_uses_real_product_inspection(self):
        reviewed = self.reviewed()
        reviewed.manifest.verify(require_complete=True, require_unlinked=True)
        self.assertEqual(probe.admitted.inventory(self.pack), self.inventory)
        self.assertEqual(set(dict(reviewed.manifest.files)),
            {name for name, row in self.inventory.items() if row != {'kind': 'directory'}})
        for name, row in self.inventory.items():
            if row != {'kind': 'directory'}:
                copied = reviewed.manifest.root / name
                self.assertEqual(copied.read_bytes(), (self.pack / name).read_bytes())
                self.assertFalse(copied.samefile(self.pack / name))
        self.assertNotIn('fixture', reviewed.manifest.settings)

    def test_source_change_is_refused_before_copy(self):
        (self.pack / probe.admitted.MODEL_FILE).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'source inventory changed'):
            self.reviewed()
        self.assertFalse((self.root / 'product').exists())

    def test_containment_and_existing_destination_do_not_modify_source(self):
        for target in (self.pack / 'nested', self.root):
            with self.subTest(target=target), self.assertRaises(ValueError):
                probe.materialize_runtime(self.pack, target, self.inventory,
                    platform='windows-x86_64', executable=probe.admitted.EXE)
        target = self.root / 'existing'
        target.mkdir()
        with self.assertRaises(FileExistsError):
            probe.materialize_runtime(self.pack, target, self.inventory,
                platform='windows-x86_64', executable=probe.admitted.EXE)
        self.assertEqual(probe.admitted.inventory(self.pack), self.inventory)

    def test_saved_and_exported_project_preserves_native_provenance(self):
        reviewed = self.reviewed()
        def execute(project, media, manifest, **kwargs):
            self.assertEqual(kwargs['expected_manifest_sha256'], reviewed.manifest.manifest_sha256)
            self.assertEqual(kwargs['timeout'], 300)
            self.assertEqual(media, self.media)
            return self.result(project, reviewed)
        with mock.patch.object(probe.native, 'diarize_project', side_effect=execute) as run:
            report = probe.observe_case('speech', self.media, 5000, reviewed,
                                        self.private, self.evidence)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(report['status'], 'PASS')
        self.assertTrue(report['synthetic_timed_text'])
        self.assertEqual(report['asr_inference'], 'NOT_RUN')
        self.assertEqual(report['save_reopen_export'], 'PASS')
        export = self.evidence / 'speech/exports'
        self.assertTrue(all((export / ('transcript.' + name)).is_file()
                            for name in ('txt', 'srt', 'vtt', 'json')))
        receipt = json.loads((export / 'edited-export.json').read_text('utf-8'))
        self.assertFalse(receipt['inference_performed'])
        self.assertEqual(receipt['speaker_labels'], 'project_edits_with_native_observation')

    def test_independent_export_semantics_reject_rehashed_payloads(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe.native, 'diarize_project',
                side_effect=lambda project, *a, **kw: self.result(project, reviewed)):
            probe.observe_case('audit', self.media, 5000, reviewed, self.private, self.evidence)
        case = self.evidence / 'audit'
        project = json.loads((case / 'saved-project.json').read_text('utf-8'))
        folder = case / 'exports'
        receipt_path = folder / 'edited-export.json'
        original_receipt = receipt_path.read_bytes()
        for name in ('transcript.txt', 'transcript.srt', 'transcript.vtt',
                     'transcript.json', 'subtitle-project.json'):
            with self.subTest(name=name):
                path = folder / name
                original = path.read_bytes()
                raw = b'{}' if name.endswith('.json') else b'wrong'
                path.write_bytes(raw)
                receipt = json.loads(original_receipt)
                for row in receipt['outputs']:
                    if row['path'] == name:
                        row.update(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                receipt_path.write_text(json.dumps(receipt), encoding='utf-8')
                with self.assertRaises(ValueError):
                    probe.verify_exports(project, folder)
                path.write_bytes(original)
                receipt_path.write_bytes(original_receipt)
        probe.verify_exports(project, folder)

    def test_independent_export_inventory_and_truthful_provenance(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe.native, 'diarize_project',
                side_effect=lambda project, *a, **kw: self.result(project, reviewed)):
            probe.observe_case('audit', self.media, 5000, reviewed, self.private, self.evidence)
        case = self.evidence / 'audit'
        project = json.loads((case / 'saved-project.json').read_text('utf-8'))
        folder = case / 'exports'
        path = folder / 'edited-export.json'
        original = path.read_bytes()
        receipt = json.loads(original)
        receipt['outputs'][-1] = receipt['outputs'][0]
        path.write_text(json.dumps(receipt), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'inventory'):
            probe.verify_exports(project, folder)
        receipt = json.loads(original)
        receipt['inference_performed'] = True
        path.write_text(json.dumps(receipt), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'provenance'):
            probe.verify_exports(project, folder)
        path.write_bytes(original)
        (folder / 'transcript.vtt').unlink()
        with self.assertRaisesRegex(ValueError, 'inventory'):
            probe.verify_exports(project, folder)

    def test_full_attention_mode_must_reach_product_and_retained_provenance(self):
        reviewed = self.reviewed()
        def execute(project, media, manifest, **kwargs):
            self.assertEqual(kwargs['inference_mode'], 'full-attention')
            revised = self.result(project, reviewed)
            revised['speaker_annotation']['runtime']['inference_mode'] = 'full-attention'
            return probe.subtitles.validate_project(revised)
        with mock.patch.object(probe.native, 'diarize_project', side_effect=execute):
            result = probe.observe_case('full-attention', self.media, 5000, reviewed,
                self.private, self.evidence, inference_mode='full-attention')
        self.assertEqual(result['runtime']['inference_mode'], 'full-attention')
        self.assertEqual(result['save_reopen_export'], 'PASS')

    def test_wrong_retained_mode_is_not_admitted(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe.native, 'diarize_project',
                side_effect=lambda project, *a, **kw: self.result(project, reviewed)):
            with self.assertRaisesRegex(ValueError, 'selected inference mode'):
                probe.observe_case('wrong-mode', self.media, 5000, reviewed,
                    self.private, self.evidence, inference_mode='full-attention')

    def test_product_score_rejects_mismatched_pcm_before_loading_project(self):
        work = self.root / 'work'
        media = work / 'pack' / probe.admitted.PCM_FILE
        media.parent.mkdir(parents=True)
        media.write_bytes(b'actual fixture bytes')
        case = {'media_sha256': probe.admitted._digest(media),
                'runtime': {'decoded_sha256': '0' * 64}}
        with self.assertRaisesRegex(ValueError, 'exact public PCM'):
            probe.score_product_case(work, self.evidence, case)

    def test_empty_silence_round_trips_as_success(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe.native, 'diarize_project',
                side_effect=lambda project, *a, **kw: self.result(project, reviewed, empty=True)):
            report = probe.observe_case('quiet', self.media, 5000, reviewed,
                                        self.private, self.evidence, silence=True)
        self.assertEqual(report['intervals'], 0)
        self.assertTrue(report['silence_no_intervals'])
        self.assertEqual(report['status'], 'PASS')

    def test_silence_false_positive_preserves_failed_case_evidence(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe.native, 'diarize_project',
                side_effect=lambda project, *a, **kw: self.result(project, reviewed)):
            with self.assertRaisesRegex(ValueError, 'control expectation failed'):
                probe.observe_case('quiet', self.media, 5000, reviewed,
                                   self.private, self.evidence, silence=True)
        report = json.loads((self.evidence / 'quiet/case-report.json').read_text('utf-8'))
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual(report['functional_execution'], 'PASS')
        self.assertFalse(report['silence_no_intervals'])

    def test_mutation_of_callers_original_project_is_refused(self):
        reviewed = self.reviewed()
        def execute(project, *a, **kw):
            result = self.result(project, reviewed)
            project['cues'][0]['text'] = 'accidental mutation'
            return result
        with mock.patch.object(probe.native, 'diarize_project', side_effect=execute):
            with self.assertRaisesRegex(ValueError, 'mutated its original'):
                probe.observe_case('changed', self.media, 5000, reviewed,
                                   self.private, self.evidence)

    def source_responses(self, *, wrong=False):
        entries = []
        for module in (probe.native, probe.subtitles, probe.capture_process,
                       probe.model_manifest, probe.native.media_worker):
            path = Path(module.__file__).resolve()
            raw = path.read_bytes()
            checksum = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
            entries.append('100644 blob ' + ('0' * 40 if wrong else checksum) + '\t'
                + 'carr-library/' + path.relative_to(probe.SOURCE).as_posix())
        return [SimpleNamespace(stdout=b'a' * 40 + b'\n'),
                SimpleNamespace(stdout=('\n'.join(entries) + '\n').encode())]

    def test_source_identity_uses_exact_committed_blobs_and_source_mode(self):
        with mock.patch.object(probe.shutil, 'which', return_value=str(self.root / 'git')), \
                mock.patch.object(probe.capture_process, 'run_process',
                    side_effect=self.source_responses()) as run:
            result = probe.source_identity('a' * 40)
        self.assertEqual(result['mode'], 'source')
        self.assertIn('ls-tree', run.call_args_list[1].args[0])
        self.assertIn('HEAD', run.call_args_list[1].args[0])
        self.assertEqual(len(result['modules']), 5)

    def test_changed_committed_module_is_refused(self):
        with mock.patch.object(probe.shutil, 'which', return_value=str(self.root / 'git')), \
                mock.patch.object(probe.capture_process, 'run_process',
                    side_effect=self.source_responses(wrong=True)):
            with self.assertRaisesRegex(ValueError, 'differ from'):
                probe.source_identity('a' * 40)

    def test_failed_native_attempt_retains_attempt_state_and_firewall_scope(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe, 'source_identity', return_value={'mode': 'source'}), \
                mock.patch.object(probe.admitted, 'review_pack', return_value={}), \
                mock.patch.object(probe.native, 'inspect_runtime', return_value=reviewed), \
                mock.patch.object(probe.admitted, 'observe_firewall', return_value={'enforced': False}), \
                mock.patch.object(probe, 'observe_cases', side_effect=RuntimeError('observed failure')):
            with self.assertRaisesRegex(RuntimeError, 'observed failure'):
                probe.qualify(self.root, self.evidence, '1' * 64, '2' * 64, 'a' * 40)
        report = json.loads((self.evidence / 'product-report.json').read_text('utf-8'))
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual(report['native_inference'], 'ATTEMPTED')
        self.assertEqual(report['os_network_isolation_scope'], 'ADMITTED_PRIMARY_EXECUTABLE_ONLY')
        self.assertFalse(report['os_network_isolation'])

    def test_primary_native_failure_survives_report_write_failure(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe, 'source_identity', return_value={'mode': 'source'}), \
                mock.patch.object(probe.admitted, 'review_pack', return_value={}), \
                mock.patch.object(probe.native, 'inspect_runtime', return_value=reviewed), \
                mock.patch.object(probe.admitted, 'observe_firewall', return_value={'enforced': False}), \
                mock.patch.object(probe, 'observe_cases', side_effect=RuntimeError('native primary')), \
                mock.patch.object(probe.admitted, '_json', side_effect=OSError('diagnostic disk')):
            with self.assertRaisesRegex(RuntimeError, 'native primary'):
                probe.qualify(self.root, self.evidence, '1' * 64, '2' * 64, 'a' * 40)


    def test_full_recording_observer_uses_whole_duration_and_separate_silence(self):
        reviewed = self.reviewed()
        root = self.root / 'long-library'
        evidence = self.root / 'long-evidence'
        with mock.patch.object(probe, 'observe_case', return_value={'status': 'PASS'}) as run:
            reports = probe.observe_cases(reviewed, self.media, root, evidence,
                fixture_name='full-recording')
        self.assertEqual(len(reports), 2)
        self.assertEqual(run.call_args_list[0].args[:3], ('ami-public', self.media, 60000))
        self.assertEqual(run.call_args_list[1].args[2], 5000)
        self.assertTrue(run.call_args_list[1].kwargs['silence'])
        with probe.wave.open(str(evidence / 'silence-control.wav'), 'rb') as source:
            self.assertEqual(source.getnframes(), 80000)

    def test_full_recording_score_rejects_wrong_duration_before_loading_project(self):
        work = self.root / 'work'
        fixture = probe.admitted.fixture_for('full-recording')
        media = work / 'pack' / fixture['pcm']
        media.parent.mkdir(parents=True)
        media.write_bytes(b'actual full fixture bytes')
        digest = probe.admitted._digest(media)
        case = {'media_sha256': digest, 'runtime': {'decoded_sha256': digest},
                'duration_ms': 30000}
        with mock.patch.object(probe.subtitles, 'load_project') as load:
            with self.assertRaisesRegex(ValueError, 'wrong fixture duration'):
                probe.score_product_case(work, self.evidence, case, fixture_name='full-recording')
        load.assert_not_called()

    def test_full_recording_score_uses_exact_fixture_id_and_reference(self):
        work = self.root / 'work'
        fixture = probe.admitted.fixture_for('full-recording')
        media = work / 'pack' / fixture['pcm']
        reference = work / 'pack' / fixture['reference']
        media.parent.mkdir(parents=True)
        media.write_bytes(b'actual full fixture bytes')
        reference.write_bytes(b'actual full reference bytes')
        digest = probe.admitted._digest(media)
        runtime = {'decoded_sha256': digest}
        case = {'media_sha256': digest, 'runtime': runtime, 'duration_ms': 60000,
                'project_sha256': 'p', 'native_observation_sha256': 'h'}
        project = {'duration_ms': 60000, 'speaker_annotation': {
            'sha256': 'h', 'runtime': runtime, 'observation': {}}}
        with mock.patch.object(probe.subtitles, 'load_project', return_value=(project, 'p')), \
                mock.patch.object(probe.admitted, 'rttm_observation', return_value={}) as ref, \
                mock.patch.object(probe.admitted, 'score_pcm', return_value={'der': 0.25}) as score:
            result = probe.score_product_case(work, self.evidence, case, fixture_name='full-recording')
        self.assertEqual(result, {'der': 0.25})
        self.assertEqual(ref.call_args.args, (media, reference))
        self.assertEqual(ref.call_args.kwargs['duration_ms'], 60000)
        self.assertEqual(ref.call_args.kwargs['recording_id'], fixture['recording_id'])
        self.assertEqual(score.call_args.args[0], media)

    def test_full_recording_preparation_binds_selected_pack(self):
        reviewed = self.reviewed()
        with mock.patch.object(probe, 'source_identity'), \
                mock.patch.object(probe.admitted, 'review_pack', return_value={'files': self.inventory}) as review, \
                mock.patch.object(probe, 'materialize_runtime', return_value=reviewed):
            result = probe.prepare(self.root, self.evidence, '1' * 64, 'a' * 40,
                fixture_name='full-recording')
        review.assert_called_once_with(self.root, '1' * 64, 'a' * 40, fixture_name='full-recording')
        self.assertEqual(result['fixture']['duration_ms'], 60000)
        self.assertEqual(result['native_inference'], 'NOT_RUN')



class ParityContracts(unittest.TestCase):
    def inputs(self):
        fixture = {'duration_ms': 60000, 'recording_id': 'fixed'}
        metrics = {'der': {'status': 'MEASURED', 'result': dict(
            duration_ms=60000, reference_speaker_ms=28, hypothesis_speaker_ms=21,
            reference_overlap_ms=0, missed_speaker_ms=7, false_alarm_speaker_ms=0,
            confusion_speaker_ms=0, correct_speaker_ms=21, error_speaker_ms=7,
            der=.25, hypothesis_to_reference={'H': 'R'}, reference_speakers=1,
            hypothesis_speakers=1, collar_ms=0, overlap_scored=True)}}
        hashes = dict(media_sha256='1'*64, reference_sha256='2'*64, hypothesis_sha256='3'*64)
        standalone = dict(schema='res07-native-diarization-run-v1', status='PASS', phase='complete',
            inference='NATIVE_PIPELINE_RETURNED', child_exit_code=0, source_commit='a'*40,
            manifest_sha256='4'*64, fixture=fixture, duration_ms=60000, inference_mode='streaming',
            segmentation_profile='default', model={'sha256': '5'*64, 'revision': 'pinned'},
            metrics=metrics, **hashes)
        score = dict(duration_ms=60000, metrics=deepcopy(metrics), **hashes)
        case = dict(duration_ms=60000, media_sha256='1'*64,
            runtime=dict(model_sha256='5'*64, model_revision='pinned', decoded_sha256='1'*64))
        args = dict(fixture=fixture, source_commit='a'*40, manifest_sha256='4'*64, inference_mode='streaming')
        return standalone, score, case, args

    def test_equal_observations(self):
        native, score, case, args = self.inputs()
        report = compare(native, score, case, **args)
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(len(report['checks']), 9)

    def test_stale_or_failed_standalone(self):
        for key, value in [('source_commit', 'b'*40), ('manifest_sha256', '6'*64),
                           ('child_exit_code', 1), ('phase', 'preflight'), ('inference_mode', 'full-attention'),
                           ('segmentation_profile', 'short-turns'), ('duration_ms', 30000)]:
            with self.subTest(key=key):
                native, score, case, args = self.inputs()
                native[key] = value
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_missing_or_changed_hashes(self):
        for key in ('media_sha256', 'reference_sha256', 'hypothesis_sha256'):
            with self.subTest(key=key):
                native, score, case, args = self.inputs()
                score[key] = '6'*64
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')
                del score[key]
                del native[key]
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_model_or_decoded_pcm_change(self):
        for key in ('model_sha256', 'model_revision', 'decoded_sha256'):
            with self.subTest(key=key):
                native, score, case, args = self.inputs()
                case['runtime'][key] = 'wrong'
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_same_der_scalar_different_components_fails(self):
        native, score, case, args = self.inputs()
        score['metrics']['der']['result']['missed_speaker_ms'] = 8
        self.assertFalse(compare(native, score, case, **args)['checks']['der_components'])

    def test_not_measured_is_not_parity(self):
        native, score, case, args = self.inputs()
        native['metrics'] = score['metrics'] = {'der': {'status': 'NOT_RUN'}}
        self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_exact_execution_and_duration_types(self):
        for key, value in [('child_exit_code', False), ('child_exit_code', 0.0),
                           ('duration_ms', 60000.0)]:
            with self.subTest(key=key, value=value):
                native, score, case, args = self.inputs()
                native[key] = value
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')
        for index in (1, 2):
            with self.subTest(index=index):
                inputs = self.inputs()
                inputs[index]['duration_ms'] = 60000.0
                self.assertEqual(compare(*inputs[:3], **inputs[3])['status'], 'FAIL')
        native, score, case, args = self.inputs()
        native['fixture'] = dict(native['fixture'], duration_ms=60000.0)
        self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_matching_malformed_der_is_not_parity(self):
        for key, value in [('missed_speaker_ms', None), ('correct_speaker_ms', True),
                           ('duration_ms', 60000.0), ('der', .5), ('der', float('inf')),
                           ('der', float('nan')), ('overlap_scored', 1), ('collar_ms', 1),
                           ('reference_speaker_ms', -1), ('reference_speakers', 13),
                           ('hypothesis_to_reference', {'H': []}), ('error_speaker_ms', 6)]:
            with self.subTest(key=key, value=value):
                native, score, case, args = self.inputs()
                for row in (native, score):
                    result = row['metrics']['der']['result']
                    if value is None:
                        del result[key]
                    else:
                        result[key] = value
                self.assertFalse(compare(native, score, case, **args)['checks']['der_components'])
        native, score, case, args = self.inputs()
        for row in (native, score):
            row['metrics']['der']['result'] = {'der': .25}
        self.assertFalse(compare(native, score, case, **args)['checks']['der_components'])

    def test_matching_physically_impossible_core_der_is_not_parity(self):
        # Even two identical receipts must respect the integer-ms scorer's
        # active speaker counts, overlap capacity and positive assignment.
        cases = (
            (2, 0, 1, 0, 0, 0, 0, {}),
            (0, 2, 0, 1, 0, 0, 0, {}),
            (1, 1, 0, 0, 0, 0, 0, {}),
            (1, 1, 8, 8, 1, 8, 0, {'H': 'R'}),
            (2, 2, 15, 15, 0, 15, 0, {'H': 'R', 'I': 'S'}),
            (1, 1, 5, 5, 0, 5, 0, {}),
            (1, 1, 5, 5, 0, 0, 0, {'H': 'R'}),
            (2, 2, 4, 4, 0, 1, 0, {'H': 'R', 'I': 'S'}),
            (2, 2, 15, 15, 5, 15, 0, {'H': 'R'}),
            (1, 1, 5, 5, 0, 0, 5, {}),
        )
        for nr, nh, ref, hyp, overlap, correct, confusion, mapping in cases:
            with self.subTest(case=(nr, nh, ref, hyp, overlap, correct, confusion, mapping)):
                native, score, case, args = self.inputs()
                args['fixture']['duration_ms'] = 10
                for row in (native, score, case):
                    row['duration_ms'] = 10
                missed, false_alarm = ref - correct - confusion, hyp - correct - confusion
                error = missed + false_alarm + confusion
                for row in (native, score):
                    row['metrics']['der']['result'].update(
                        duration_ms=10, reference_speakers=nr, hypothesis_speakers=nh,
                        reference_speaker_ms=ref, hypothesis_speaker_ms=hyp,
                        reference_overlap_ms=overlap, correct_speaker_ms=correct,
                        confusion_speaker_ms=confusion, missed_speaker_ms=missed,
                        false_alarm_speaker_ms=false_alarm, error_speaker_ms=error,
                        der=error / ref if ref else None, hypothesis_to_reference=mapping)
                self.assertFalse(compare(native, score, case, **args)['checks']['der_components'])

    def test_real_scorer_small_timelines_satisfy_core_and_diagnostic_bounds(self):
        from itertools import product
        from carr_library.transcription_timing import review_speaker_timing

        def intervals(pattern, prefix):
            return [dict(speaker=f'{prefix}{speaker}', start_ms=ms, end_ms=ms + 1)
                    for ms, mask in enumerate(pattern) for speaker in range(2)
                    if mask & (1 << speaker)]

        patterns = list(product(range(4), repeat=2))
        for first, second in product(patterns, repeat=2):
            for diagnostics in (False, True):
                with self.subTest(first=first, second=second, diagnostics=diagnostics):
                    result = review_speaker_timing(
                        intervals(first, 'R'), intervals(second, 'H'),
                        duration_ms=2, include_diagnostics=diagnostics)
                    native, score, case, args = self.inputs()
                    args['fixture']['duration_ms'] = 2
                    for row in (native, score, case):
                        row['duration_ms'] = 2
                    for row in (native, score):
                        row['metrics']['der']['result'] = deepcopy(result)
                    self.assertTrue(compare(native, score, case, **args)['checks']['der_components'])

    def test_python_equal_but_differently_typed_nested_diagnostics(self):
        native, score, case, args = self.inputs()
        native['metrics']['der']['result']['diagnostics'] = {'flag': True}
        score['metrics']['der']['result']['diagnostics'] = {'flag': 1}
        self.assertFalse(compare(native, score, case, **args)['checks']['der_components'])

    def test_reference_silence_and_der_above_one_remain_valid(self):
        for changes in (dict(reference_speaker_ms=0, hypothesis_speaker_ms=7,
                             reference_speakers=0, correct_speaker_ms=0, missed_speaker_ms=0,
                             false_alarm_speaker_ms=7, error_speaker_ms=7, der=None,
                             hypothesis_to_reference={}),
                        dict(hypothesis_speaker_ms=56, false_alarm_speaker_ms=35,
                             error_speaker_ms=42, der=1.5)):
            with self.subTest(changes=changes):
                native, score, case, args = self.inputs()
                for row in (native, score):
                    row['metrics']['der']['result'].update(changes)
                self.assertEqual(compare(native, score, case, **args)['status'], 'PASS')


    def diagnostic_inputs(self):
        native, score, case, args = self.inputs()
        for row in (native, score, case, args['fixture']):
            row['duration_ms'] = 1000
        # Synthetic 1 s recording: R1 0-500, R2 300-600; H1 0-500,
        # H2 300-550 and 700-800. Global mapping; 200 ms overlap.
        def stratum(wall, ref, hyp, missed, false_alarm, correct):
            error = missed + false_alarm
            return dict(wall_ms=wall, reference_speaker_ms=ref, hypothesis_speaker_ms=hyp,
                missed_speaker_ms=missed, false_alarm_speaker_ms=false_alarm,
                confusion_speaker_ms=0, correct_speaker_ms=correct, error_speaker_ms=error,
                der=error / ref if ref else None)
        result = dict(duration_ms=1000, reference_speaker_ms=800, hypothesis_speaker_ms=850,
            reference_overlap_ms=200, missed_speaker_ms=50, false_alarm_speaker_ms=100,
            confusion_speaker_ms=0, correct_speaker_ms=750, error_speaker_ms=150,
            der=.1875, hypothesis_to_reference={'H1': 'R1', 'H2': 'R2'}, reference_speakers=2,
            hypothesis_speakers=2, collar_ms=0, overlap_scored=True,
            diagnostics=dict(reference_strata=dict(silence=stratum(400, 0, 100, 0, 100, 0),
                single=stratum(400, 400, 350, 50, 0, 350), overlap=stratum(200, 400, 400, 0, 0, 400)),
                per_reference_speaker=dict(R1=dict(reference_ms=500, correct_ms=500, recall=1.0, hypothesis_label='H1'),
                    R2=dict(reference_ms=300, correct_ms=250, recall=250/300, hypothesis_label='H2'))))
        for row in (native, score):
            row['metrics']['der']['result'] = deepcopy(result)
        return native, score, case, args

    def test_complete_diagnostics_remain_valid(self):
        native, score, case, args = self.diagnostic_inputs()
        self.assertEqual(compare(native, score, case, **args)['status'], 'PASS')

    def test_identical_corrupt_strata_are_not_parity(self):
        for name, key, value in [('overlap', 'wall_ms', 199), ('overlap', 'reference_speaker_ms', 399),
                ('silence', 'der', 0), ('single', 'der', .5), ('single', 'correct_speaker_ms', True),
                ('silence', 'false_alarm_speaker_ms', 99), ('overlap', 'error_speaker_ms', 1),
                ('single', 'wall_ms', 399), ('single', 'hypothesis_speaker_ms', 351)]:
            with self.subTest(name=name, key=key, value=value):
                native, score, case, args = self.diagnostic_inputs()
                for row in (native, score):
                    row['metrics']['der']['result']['diagnostics']['reference_strata'][name][key] = value
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_identical_corrupt_speaker_recall_is_not_parity(self):
        for label, key, value in [('R1', 'reference_ms', 501), ('R2', 'correct_ms', 249),
                ('R2', 'recall', 0), ('R1', 'recall', True), ('R1', 'hypothesis_label', 'H2'),
                ('R2', 'hypothesis_label', None), ('R2', 'reference_ms', 0), ('R1', 'correct_ms', 501)]:
            with self.subTest(label=label, key=key, value=value):
                native, score, case, args = self.diagnostic_inputs()
                for row in (native, score):
                    row['metrics']['der']['result']['diagnostics']['per_reference_speaker'][label][key] = value
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')

    def test_identical_incomplete_diagnostics_are_not_parity(self):
        for key in ('reference_strata', 'per_reference_speaker'):
            with self.subTest(key=key):
                native, score, case, args = self.diagnostic_inputs()
                for row in (native, score):
                    del row['metrics']['der']['result']['diagnostics'][key]
                self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')
        native, score, case, args = self.diagnostic_inputs()
        for row in (native, score):
            del row['metrics']['der']['result']['diagnostics']['per_reference_speaker']['R2']
        self.assertEqual(compare(native, score, case, **args)['status'], 'FAIL')


    def test_der_optimal_assignment_and_label_domain(self):
        def receipt(nr=1, nh=1, ref=5, hyp=5, correct=5, confusion=0,
                    overlap=0, duration=10, mapping=None):
            missed, false_alarm = ref - correct - confusion, hyp - correct - confusion
            error = missed + false_alarm + confusion
            return dict(duration_ms=duration, reference_speakers=nr,
                hypothesis_speakers=nh, reference_speaker_ms=ref, hypothesis_speaker_ms=hyp,
                reference_overlap_ms=overlap, correct_speaker_ms=correct,
                confusion_speaker_ms=confusion, missed_speaker_ms=missed,
                false_alarm_speaker_ms=false_alarm, error_speaker_ms=error,
                der=error / ref if ref else None,
                hypothesis_to_reference={'H': 'R'} if mapping is None else mapping,
                collar_ms=0, overlap_scored=True)

        def evaluate(result):
            native, score, case, args = self.inputs()
            args['fixture']['duration_ms'] = result['duration_ms']
            for row in (native, score, case):
                row['duration_ms'] = result['duration_ms']
            for row in (native, score):
                row['metrics']['der']['result'] = deepcopy(result)
            return compare(native, score, case, **args)['checks']['der_components']

        invalid_labels = (' ', 'x\x00', 'x\x7f', 'x\x85', 'x\ud800', 'x' * 129)
        bad = [receipt(correct=2, confusion=2),
               receipt(nr=2, nh=2, correct=1, confusion=2),
               receipt(nr=1, nh=3, correct=1, confusion=3),
               receipt(duration=7*24*3600*1000+1)]
        for label in invalid_labels:
            bad.extend((receipt(mapping={label: 'R'}), receipt(mapping={'H': label})))

        def stratum(wall, ref, hyp, correct, confusion):
            row = receipt(ref=ref, hyp=hyp, correct=correct, confusion=confusion)
            keys = ('reference_speaker_ms', 'hypothesis_speaker_ms', 'correct_speaker_ms',
                    'confusion_speaker_ms', 'missed_speaker_ms', 'false_alarm_speaker_ms',
                    'error_speaker_ms', 'der')
            return dict(wall_ms=wall, **{key: row[key] for key in keys})

        impossible = receipt(nr=2, nh=2, ref=5, hyp=5, correct=2, confusion=1, overlap=1)
        impossible['diagnostics'] = dict(reference_strata=dict(
            silence=stratum(6, 0, 0, 0, 0), single=stratum(3, 3, 3, 0, 1),
            overlap=stratum(1, 2, 2, 2, 0)),
            per_reference_speaker={'R': dict(reference_ms=3, correct_ms=2, recall=2/3,
                                            hypothesis_label='H'),
                                   'S': dict(reference_ms=2, correct_ms=0, recall=0.0,
                                            hypothesis_label=None)})
        bad.append(impossible)
        impossible_label = receipt(nr=2, nh=1, ref=5, hyp=3, correct=3)
        impossible_label['diagnostics'] = dict(reference_strata=dict(
            silence=stratum(5, 0, 0, 0, 0), single=stratum(5, 5, 3, 3, 0),
            overlap=stratum(0, 0, 0, 0, 0)),
            per_reference_speaker={'R': dict(reference_ms=3, correct_ms=3, recall=1.0,
                                            hypothesis_label='H'),
                                   'x\x00': dict(reference_ms=2, correct_ms=0, recall=0.0,
                                                hypothesis_label=None)})
        bad.append(impossible_label)
        for i, result in enumerate(bad):
            with self.subTest(invalid=i):
                self.assertFalse(evaluate(result))
        valid = [receipt(), receipt(correct=2, ref=3, hyp=4),
                 receipt(nr=0, nh=1, ref=0, hyp=5, correct=0, mapping={}),
                 receipt(duration=7*24*3600*1000), receipt(mapping={'Голос 🎙': 'Мовець'}),
                 receipt(nr=1, nh=1, ref=2, hyp=7, correct=2)]
        for i, result in enumerate(valid):
            with self.subTest(valid=i):
                self.assertTrue(evaluate(result))

    def test_der_optimality_three_label_discrete_oracle(self):
        from itertools import permutations, product
        from compare_native_product import _same_der_result

        labels = range(3)
        assignments = list(permutations(labels))
        patterns = list(product(range(8), repeat=2))
        for a, b in product(patterns, repeat=2):
            first = [{i for i in labels if mask & (1 << i)} for mask in a]
            second = [{i for i in labels if mask & (1 << i)} for mask in b]
            best = max(assignments, key=lambda perm: sum(
                len(u & {perm[i] for i in v}) for u, v in zip(first, second)))
            weights = {(i, j): sum(i in u and j in v for u, v in zip(first, second))
                       for i in labels for j in labels}
            mapping = {f'H{j}': f'R{i}' for j, i in enumerate(best) if weights[i, j]}
            correct = sum(weights[i, j] for j, i in enumerate(best))
            potential = sum(min(len(u), len(v)) for u, v in zip(first, second))
            ref, hyp = sum(map(len, first)), sum(map(len, second))
            missed, false_alarm = ref - potential, hyp - potential
            confusion = potential - correct
            error = missed + false_alarm + confusion
            result = dict(duration_ms=2, reference_speakers=len(set.union(*first)),
                hypothesis_speakers=len(set.union(*second)), reference_speaker_ms=ref,
                hypothesis_speaker_ms=hyp, reference_overlap_ms=sum(len(u)>1 for u in first),
                correct_speaker_ms=correct, confusion_speaker_ms=confusion,
                missed_speaker_ms=missed, false_alarm_speaker_ms=false_alarm,
                error_speaker_ms=error, der=error / ref if ref else None,
                hypothesis_to_reference=mapping, collar_ms=0, overlap_scored=True)
            with self.subTest(first=a, second=b):
                self.assertTrue(_same_der_result(result, deepcopy(result), 2))


if __name__ == '__main__':
    unittest.main()
