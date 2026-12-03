"""Portable contracts for the OmniVoice reader probe; all PCM here is synthetic.

No model, private recording, native runtime, audio device or network is used.
The scenario tests use the actual LibraryApp, ReadingDesk and SpeechSession.
"""
from dataclasses import replace
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from carr_library.application import LibraryApp
from carr_library.audio.engines import Voice, VoiceRegistry
from carr_library.reader.live_speech import RenderedUtterance, SpeechSelection
from carr_library.audio.jobs import file_identity, regular_file

PROJECT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'res02_omnivoice_reader_probe_contract', PROJECT / 'scripts/res02_omnivoice_reader_probe.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def synthetic_pcm(rate=24000, frames=2400, *, silent=False):
    """An obvious deterministic test signal, never a reference for actual inference."""
    target = io.BytesIO()
    with wave.open(target, 'wb') as audio:
        audio.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(b''.join(struct.pack('<h', 0 if silent else (index % 127 - 63) * 32)
                                  for index in range(frames)))
    return target.getvalue()


class PcmContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='omni-reader-pcm-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / 'synthetic.wav'
        self.raw = synthetic_pcm()
        self.path.write_bytes(self.raw)
        self.excerpt = RenderedUtterance(SpeechSelection(0, len(probe.FIRST)),
            self.path, sha256(self.raw).hexdigest(), 2400, 24000,
            sha256(probe.FIRST.encode('utf-8')).hexdigest(),
            file_identity(regular_file(self.path)), 'uk')

    def test_exact_bytes_and_original_range_are_retained_create_only(self):
        target = self.root / 'evidence.wav'
        row = probe.retain_excerpt(self.excerpt, probe.FIRST, target)
        self.assertEqual(target.read_bytes(), self.raw)
        self.assertEqual(row['sha256'], sha256(self.raw).hexdigest())
        self.assertEqual((row['start'], row['end'], row['text']), (0, len(probe.FIRST), probe.FIRST))
        self.assertEqual((row['frames'], row['sample_rate'], row['language']), (2400, 24000, 'uk'))

    def test_existing_evidence_is_not_overwritten(self):
        target = self.root / 'evidence.wav'
        target.write_bytes(b'previous evidence')
        with self.assertRaises(FileExistsError):
            probe.retain_excerpt(self.excerpt, probe.FIRST, target)
        self.assertEqual(target.read_bytes(), b'previous evidence')

    def test_changed_range_or_text_digest_is_refused_before_publication(self):
        for changed in (replace(self.excerpt, selection=SpeechSelection(1, len(probe.FIRST))),
                        replace(self.excerpt, text_sha256='0' * 64),
                        replace(self.excerpt, language='en')):
            with self.subTest(changed=changed):
                target = self.root / 'rejected.wav'
                with self.assertRaises(AssertionError):
                    probe.retain_excerpt(changed, probe.FIRST, target)
                self.assertFalse(target.exists())

    def test_receipt_hash_frames_and_sample_rate_cannot_replace_actual_pcm(self):
        for changed in (replace(self.excerpt, sha256='0' * 64),
                        replace(self.excerpt, frames=2401),
                        replace(self.excerpt, sample_rate=22050)):
            with self.subTest(changed=changed):
                target = self.root / 'rejected.wav'
                with self.assertRaisesRegex(AssertionError, 'receipt differs'):
                    probe.retain_excerpt(changed, probe.FIRST, target)
                self.assertFalse(target.exists())

    def test_wrong_pcm_geometry_is_rejected(self):
        self.path.write_bytes(synthetic_pcm(rate=22050))
        with self.assertRaisesRegex(AssertionError, 'geometry'):
            probe.pcm_snapshot(self.path, 24000)

    def test_silent_or_truncated_pcm_is_rejected(self):
        for raw in (synthetic_pcm(silent=True), self.raw[:-2]):
            with self.subTest(size=len(raw)):
                self.path.write_bytes(raw)
                with self.assertRaisesRegex(AssertionError, 'incomplete or digitally silent'):
                    probe.pcm_snapshot(self.path, 24000)

    def test_zero_frames_is_rejected(self):
        self.path.write_bytes(synthetic_pcm(frames=0))
        with self.assertRaisesRegex(AssertionError, 'duration'):
            probe.pcm_snapshot(self.path, 24000)

    def test_bounded_snapshot_refuses_excessive_bytes(self):
        self.path.write_bytes(b'x' * (probe.MAX_PCM_BYTES + 1))
        with self.assertRaisesRegex(AssertionError, 'byte allowance'):
            probe.pcm_snapshot(self.path, 24000)

    def test_exact_three_second_reference_boundary_is_admitted(self):
        self.path.write_bytes(synthetic_pcm(frames=3 * 24000))
        _, row = probe.pcm_snapshot(self.path, 24000, minimum_seconds=3, maximum_seconds=30)
        self.assertEqual(row['frames'], 3 * 24000)

    def test_reference_shorter_than_three_seconds_is_not_padded_into_admission(self):
        with self.assertRaisesRegex(AssertionError, 'duration'):
            probe.pcm_snapshot(self.path, 24000, minimum_seconds=3, maximum_seconds=30)

    def test_long_reference_is_refused_without_reading_a_second_file(self):
        self.path.write_bytes(synthetic_pcm(rate=8000, frames=31 * 8000))
        with self.assertRaisesRegex(AssertionError, 'duration'):
            probe.pcm_snapshot(self.path, 8000, minimum_seconds=3, maximum_seconds=30)

    def test_missing_utterance_cannot_be_saved_as_success(self):
        with self.assertRaisesRegex(AssertionError, 'no utterance'):
            probe.retain_excerpt(None, probe.FIRST, self.root / 'absent.wav')


class PublicPiperInventoryContracts(unittest.TestCase):
    def test_actual_registered_manifest_and_speakers_are_bound_without_native_inference(self):
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

        with TemporaryDirectory(prefix='public-piper-registry-contract-') as folder:
            root = Path(folder)
            library, runtime = root / 'library', root / 'runtime'
            library.mkdir()
            runtime.mkdir()
            config = {'num_speakers': 3,
                      'speaker_id_map': {'lada': 0, 'mykyta': 1, 'tetiana': 2}}
            files = {'python.exe': b'inert fixture; never executed',
                     'model.onnx': b'inert fixture; no model inference',
                     'model.onnx.json': json.dumps(config).encode('utf-8')}
            for name, raw in files.items():
                (runtime / name).write_bytes(raw)
            document = dict(schema_version=1, engine='piper', model_id='synthetic-three-speaker-contract',
                revision='a' * 40, license='synthetic fixture only', license_accepted=True,
                trusted_weights=True, personal_noncommercial=False,
                files={name: sha256(raw).hexdigest() for name, raw in files.items()},
                settings=dict(executable='python.exe', cli='python-module', language='uk',
                              model='model.onnx', config='model.onnx.json', speaker_ids=[0, 1, 2]))
            path = runtime / 'piper-manifest.json'
            path.write_text(json.dumps(document), encoding='utf-8')
            manifest = LocalModelManifest.load(path, engine='piper')
            profile = EngineProfileStore(library).register(path, name='Synthetic reference contract',
                expected_sha256=manifest.manifest_sha256)
            engine_id = 'local-' + profile.id
            # Only ambient system discovery is replaced. Registration, profile
            # wrapper, Piper adapter, asset checks and speaker parsing are real.
            with patch('carr_library.audio.engines.default_registry', return_value=VoiceRegistry(())):
                configured = configured_voice_registry(library)
            registry = VoiceRegistry((configured.engines[engine_id],))
            rows = registry.voices()
            expected = [f'{engine_id}:{manifest.manifest_sha256[:24]}:speaker:{i}' for i in (0, 1, 2)]
            self.assertEqual([row.id for row in rows], expected)
            self.assertEqual([row.languages for row in rows], [('uk',)] * 3)
            self.assertEqual(probe.public_piper_voice(registry, engine_id, manifest), rows[0])
            for index, row in enumerate(rows):
                identity = registry.cache_identity(row.id)
                self.assertEqual(identity['speaker_id'], index)
                self.assertEqual(identity['local_profile_id'], profile.id)
                self.assertEqual(identity['manifest_sha256'], manifest.manifest_sha256)
            rejected = (
                (), rows[:2], tuple(reversed(rows)),
                tuple(replace(row, id=f'{engine_id}:{i}') for i, row in enumerate(rows)),
                tuple(replace(row, id=f'{engine_id}:wrong-manifest:speaker:{i}')
                      for i, row in enumerate(rows)),
                tuple(replace(row, engine='another-profile') for row in rows),
                tuple(replace(row, languages=('en',)) for row in rows),
            )
            for changed in rejected:
                with self.subTest(ids=[row.id for row in changed]):
                    observed = SimpleNamespace(voices=lambda: changed)
                    with self.assertRaisesRegex(AssertionError, 'Unexpected public Piper speaker inventory'):
                        probe.public_piper_voice(observed, engine_id, manifest)
            # A real changed asset also becomes an unavailable inventory; it is
            # never replaced by guessed speaker IDs or accepted from a notice.
            (runtime / 'model.onnx.json').write_bytes(b'{}')
            changed_registry = VoiceRegistry((configured.engines[engine_id],))
            with self.assertRaisesRegex(AssertionError, 'Unexpected public Piper speaker inventory'):
                probe.public_piper_voice(changed_registry, engine_id, manifest)
            self.assertTrue(changed_registry.notices)


class SyntheticEngine:
    id = 'synthetic-reader-fixture'
    max_segment_chars = 400

    def __init__(self, *, sample_rate=24000, fail_at=None, change_identity=False):
        self.calls = []
        self.revision = 'synthetic-only-1'
        self.sample_rate = sample_rate
        self.fail_at = fail_at
        self.change_identity = change_identity

    def voices(self, *, cancelled=lambda: False):
        cancelled()
        return (Voice(self.id + ':voice', 'Synthetic receiver contract only', ('uk',),
                      self.id, controls=('volume',)),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        cancelled()
        return dict(engine=self.id, revision=self.revision, voice=voice)

    def synthesize(self, text, output, *, voice, language, cancelled=lambda: False, **settings):
        cancelled()
        self.calls.append((text, voice, language, settings))
        if len(self.calls) == self.fail_at:
            raise RuntimeError('Synthetic second-utterance failure')
        with Path(output).open('xb') as stream:
            stream.write(synthetic_pcm(self.sample_rate))
        if self.change_identity:
            self.revision = 'synthetic-only-changed'
        cancelled()
        return output


class RealReaderScenarioContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='omni-reader-scenario-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.output = self.root / 'evidence'
        self.output.mkdir()
        self.app = LibraryApp(self.root / 'library')

    def run_scenario(self, engine, **options):
        return probe.reader_scenario(self.app, self.root, self.output,
            lambda app: VoiceRegistry((engine,)), engine.id + ':voice', **options)

    def assert_no_live_speech_directories(self):
        self.assertEqual(list(self.root.glob('carr-live-reading-*')), [])

    def test_real_reader_stop_retry_bookmark_reopen_and_changed_source_boundaries(self):
        engine = SyntheticEngine()
        result = self.run_scenario(engine)
        self.assertEqual([call[0] for call in engine.calls], [probe.FIRST, probe.FIRST, probe.SECOND])
        self.assertTrue(all(call[1] == engine.id + ':voice' and call[2] == 'uk' for call in engine.calls))
        self.assertEqual([row['case'] for row in result['records']],
                         ['first_stopped', 'first_retry', 'second_after_reopen'])
        self.assertEqual(result['rejected'], ['missing_voice', 'unsupported_language', 'changed_source'])
        self.assertEqual(result['final_cursor'], len(probe.TEXT))
        self.assertEqual(result['original_sha256'], sha256(probe.TEXT.encode('utf-8')).hexdigest())
        self.assertEqual((result['bookmark'], result['resume']), ('PASS', 'PASS'))
        self.assertEqual(result['physical_playback'], 'NOT_RUN')
        self.assertEqual(result['completion'], 'explicit test acknowledgement')
        self.assertFalse((self.root / 'source.txt').exists())
        self.assert_no_live_speech_directories()
        for row in result['records']:
            self.assertEqual(sha256((self.output / row['wav']).read_bytes()).hexdigest(), row['sha256'])

    def test_later_inference_failure_retains_partial_evidence_but_never_returns_completion(self):
        engine = SyntheticEngine(fail_at=3)
        with self.assertRaisesRegex(RuntimeError, 'second-utterance'):
            self.run_scenario(engine)
        self.assertEqual([path.name for path in sorted(self.output.iterdir())],
                         ['first_retry.wav', 'first_stopped.wav'])
        self.assert_no_live_speech_directories()

    def test_wrong_output_rate_cannot_pass_the_reader_probe(self):
        with self.assertRaisesRegex(AssertionError, 'geometry'):
            self.run_scenario(SyntheticEngine(sample_rate=22050))
        self.assertEqual(list(self.output.iterdir()), [])
        self.assert_no_live_speech_directories()

    def test_real_session_refuses_voice_identity_change_during_render(self):
        with self.assertRaisesRegex(ValueError, 'voice/runtime changed'):
            self.run_scenario(SyntheticEngine(change_identity=True))
        self.assertEqual(list(self.output.iterdir()), [])
        self.assert_no_live_speech_directories()

    def test_selected_voice_cannot_be_substituted_from_another_registration(self):
        engine = SyntheticEngine()
        with self.assertRaisesRegex(AssertionError, 'explicitly registered'):
            probe.reader_scenario(self.app, self.root, self.output,
                lambda app: VoiceRegistry((engine,)), 'another-registration:voice')
        self.assertEqual(engine.calls, [])
        self.assertEqual(list(self.output.iterdir()), [])

    def test_cooperative_source_check_failure_does_not_emit_pcm_or_advance(self):
        engine = SyntheticEngine()
        def cancelled():
            raise TimeoutError('Synthetic deadline expired')
        with self.assertRaisesRegex(TimeoutError, 'deadline'):
            self.run_scenario(engine, check=cancelled)
        self.assertEqual(engine.calls, [])
        self.assertEqual(list(self.output.iterdir()), [])
        self.assert_no_live_speech_directories()


class OwnershipAndEvidenceContracts(unittest.TestCase):
    def test_session_cleanup_is_attempted_without_replacing_the_first_failure(self):
        original = RuntimeError('first reader failure')
        closed = []
        def close():
            closed.append(True)
            raise OSError('secondary close failure')
        with self.assertRaises(RuntimeError) as caught:
            with probe.owned_session(SimpleNamespace(close=close)):
                raise original
        self.assertIs(caught.exception, original)
        self.assertEqual(closed, [True])
        self.assertIn('secondary close failure', original.__notes__[0])

    def test_cleanup_failure_on_success_does_not_return_success(self):
        def close():
            raise OSError('reader close failed')
        with self.assertRaisesRegex(OSError, 'reader close failed'):
            with probe.owned_session(SimpleNamespace(close=close)):
                pass

    def test_workspace_cleanup_does_not_replace_the_original_reader_failure(self):
        original = RuntimeError('reader failed before workspace cleanup')
        with TemporaryDirectory() as parent:
            temporary = SimpleNamespace(name=parent, cleanup=lambda: None)
            with patch.object(probe, 'TemporaryDirectory', return_value=temporary), \
                 patch.object(temporary, 'cleanup', side_effect=OSError('workspace cleanup failed')):
                with self.assertRaises(RuntimeError) as caught:
                    with probe.owned_workspace(Path(parent)):
                        raise original
        self.assertIs(caught.exception, original)
        self.assertIn('workspace cleanup failed', original.__notes__[0])

    def test_pending_owned_native_child_settles_before_failure_escapes(self):
        from carr_library.audio.capture_types import AudioCleanupPending
        from carr_library.audio.cleanup import CleanupOwner
        events = []
        def settle():
            events.append('settled')
            return True
        owner = CleanupOwner(settle)
        failure = AudioCleanupPending('Synthetic pending conversion', cleanup_owner=owner)
        with patch('carr_library.audio.capture_process.run_process', side_effect=failure):
            with self.assertRaises(AudioCleanupPending) as caught:
                probe.checked_process(['/synthetic/not-executed'])
        self.assertIs(caught.exception, failure)
        self.assertEqual(events, ['settled'])
        self.assertTrue(owner.quiescent_event.is_set())

    def test_first_error_remains_primary_when_evidence_record_also_fails(self):
        original = RuntimeError('first inference failure')
        with TemporaryDirectory() as folder:
            with patch.object(probe, 'save', side_effect=OSError('evidence disk failure')):
                with self.assertRaises(RuntimeError) as caught:
                    probe.finish_report(Path(folder), dict(status='FAIL'), original)
        self.assertIs(caught.exception, original)
        self.assertIn('evidence disk failure', original.__notes__[0])

    def test_record_failure_after_completed_scenario_never_returns_success(self):
        with TemporaryDirectory() as folder:
            with patch.object(probe, 'save', side_effect=OSError('record unavailable')):
                with self.assertRaisesRegex(OSError, 'record unavailable'):
                    probe.finish_report(Path(folder), dict(status='APPLICATION_PATH_PASS'))

    def test_exact_evidence_inventory_is_recorded_without_model_files(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            raw = synthetic_pcm()
            (root / 'public.wav').write_bytes(raw)
            report = dict(status='APPLICATION_PATH_PASS', actual_inference='synthetic fixture only')
            probe.finish_report(root, report)
            self.assertEqual(report['files'], {'public.wav': dict(bytes=len(raw), sha256=sha256(raw).hexdigest())})
            self.assertTrue((root / 'reader-evidence.json').is_file())


if __name__ == '__main__':
    unittest.main()
