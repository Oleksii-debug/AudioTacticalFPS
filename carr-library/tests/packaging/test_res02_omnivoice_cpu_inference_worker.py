"""Native-boundary contracts with real ctypes buffers and explicit fake C calls.

No DLL/model, network, user recording or product installation is used. Native
allocation ownership, unsafe dimensions, callback failure and PCM conversion are
exercised independently of producer receipts.
"""
from __future__ import annotations

from array import array
import ctypes as C
from hashlib import sha256
import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import json
import os
import wave

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'res02_cpu_inference_contract', ROOT / 'scripts/res02_omnivoice_cpu_inference_worker.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class Boundary:
    def __init__(self):
        self.codes = (C.c_int32 * 32)(*range(32))
        self.audio = (C.c_float * 3)(-.5, .25, 1)
        self.events, self.request = [], None
        self.library = SimpleNamespace(
            ov_init_default_params=Mock(side_effect=self.init_defaults),
            ov_tts_default_params=Mock(side_effect=self.request_defaults),
            ov_init=Mock(side_effect=self.init),
            ov_free=Mock(side_effect=lambda value: self.events.append('free-context')),
            ov_last_error=Mock(return_value=b'explicit synthetic native failure'),
            ov_num_codebooks=Mock(return_value=8),
            ov_extract_voice_ref=Mock(side_effect=self.extract),
            ov_voice_ref_free=Mock(side_effect=lambda value: self.events.append('free-reference')),
            ov_audio_free=Mock(side_effect=lambda value: self.events.append('free-audio')),
            ov_synthesize=Mock(side_effect=self.synthesize),
        )

    def init_defaults(self, pointer):
        value = C.cast(pointer, C.POINTER(worker.Init)).contents
        value.abi_version, value.use_fa = 4, True

    def request_defaults(self, pointer):
        value = C.cast(pointer, C.POINTER(worker.Request)).contents
        value.abi_version, value.postproc = 4, True
        value.mg_guidance_scale = 2

    def init(self, pointer):
        value = C.cast(pointer, C.POINTER(worker.Init)).contents
        if value.device != b'CPU':
            raise AssertionError('The child did not select CPU explicitly.')
        self.events.append('init')
        return 7

    def extract(self, context, samples, count, pointer):
        if context != 7 or count != 3 * worker.RATE:
            raise AssertionError('Wrong original reference buffer.')
        value = C.cast(pointer, C.POINTER(worker.Reference)).contents
        value.ref_codes, value.ref_T, value.num_codebooks = self.codes, 4, 8
        self.events.append('extract')
        return 0

    def synthesize(self, context, pointer, output):
        value = C.cast(pointer, C.POINTER(worker.Request)).contents
        self.request = SimpleNamespace(mg_num_step=value.mg_num_step,
                                       mg_seed=value.mg_seed, lang=value.lang)
        if (context != 7 or not value.ref_audio_tokens or value.ref_T != 4
                or value.ref_audio_24k or value.ref_n_samples):
            raise AssertionError('Reference allocation/lifetime changed before synthesis.')
        if worker.CANCEL(value.cancel)(None):
            return -5
        audio = C.cast(output, C.POINTER(worker.Audio)).contents
        audio.samples, audio.n_samples = self.audio, len(self.audio)
        audio.sample_rate, audio.channels = worker.RATE, 1
        self.events.append('synthesize')
        return 0

    def run(self, **changes):
        options = dict(paths={'base': Path('synthetic-base.gguf'),
                             'tokenizer': Path('synthetic-tokenizer.gguf')},
                       pcm=b'\x01\x00' * (3 * worker.RATE),
                       transcript='Explicit synthetic reference boundary.',
                       text='Синтетичний контрольований уривок.', language='uk',
                       deadline=100, clock=lambda: 0)
        options.update(changes)
        return worker.render(self.library, **options)


class PcmContracts(unittest.TestCase):
    def audio(self, values):
        keep = (C.c_float * len(values))(*values)
        value = worker.Audio()
        value.samples, value.n_samples = keep, len(values)
        value.sample_rate, value.channels = worker.RATE, 1
        return value, keep

    def test_real_float_buffer_saturates_positive_full_scale_without_wrap(self):
        value, keep = self.audio((-2, -1, -.5, 0, .5, 1, 2))
        actual = array('h')
        actual.frombytes(worker.pcm16_bytes(value))
        self.assertEqual(actual.tolist(), [-32768, -32768, -16384, 0, 16384, 32767, 32767])

    def test_nonfinite_or_quantized_silence_cannot_be_published(self):
        for values in ((float('nan'),), (float('inf'),), (-float('inf'),), (0., 0.), (1e-12,)):
            with self.subTest(values=values):
                value, keep = self.audio(values)
                with self.assertRaises(ValueError):
                    worker.pcm16_bytes(value)

    def test_invalid_dimensions_refuse_before_dereferencing_an_unusable_pointer(self):
        for field, replacement in (('n_samples', 0), ('n_samples', -1),
                                   ('n_samples', worker.MAX_SAMPLES + 1),
                                   ('sample_rate', 48000), ('channels', 2)):
            with self.subTest(field=field, replacement=replacement):
                value = worker.Audio()
                value.samples = C.cast(C.c_void_p(1), C.POINTER(C.c_float))
                value.n_samples, value.sample_rate, value.channels = 1, worker.RATE, 1
                setattr(value, field, replacement)
                with self.assertRaisesRegex(ValueError, 'dimensions or pointer'):
                    worker.pcm16_bytes(value)

    def test_null_pcm_pointer_is_rejected_before_copy(self):
        value = worker.Audio()
        value.n_samples, value.sample_rate, value.channels = 1, worker.RATE, 1
        with self.assertRaisesRegex(ValueError, 'dimensions or pointer'):
            worker.pcm16_bytes(value)

    def test_reference_dimensions_never_copy_a_native_array(self):
        value = worker.Reference()
        value.ref_codes = C.cast(C.c_void_p(1), C.POINTER(C.c_int32))
        value.ref_T, value.num_codebooks = 4, 8
        self.assertEqual(worker.reference_dimensions(value, 8, 100),
                         {'frames': 4, 'codebooks': 8, 'codes': 32})

    def test_reference_pointer_count_and_model_codebooks_are_all_required(self):
        for change in ('null', 'zero', 'negative', 'books', 'overflow', 'samples'):
            with self.subTest(change=change):
                value = worker.Reference()
                value.ref_codes = C.cast(C.c_void_p(1), C.POINTER(C.c_int32))
                value.ref_T, value.num_codebooks = 4, 8
                if change == 'null':
                    value.ref_codes = C.POINTER(C.c_int32)()
                elif change == 'zero':
                    value.ref_T = 0
                elif change == 'negative':
                    value.ref_T = -1
                elif change == 'books':
                    value.num_codebooks = 7
                elif change == 'overflow':
                    value.ref_T = worker.MAX_CODES
                with self.assertRaises(ValueError):
                    worker.reference_dimensions(value, 8, 3 if change == 'samples' else 10**9)


class OwnershipContracts(unittest.TestCase):
    def test_success_keeps_native_reference_until_synthesis_and_frees_in_order(self):
        boundary = Boundary()
        pcm, receipt = boundary.run()
        values = array('h')
        values.frombytes(pcm)
        self.assertEqual(values.tolist(), [-16384, 8192, 32767])
        self.assertEqual(receipt['frames'], 3)
        self.assertEqual(receipt['reference'], {'frames': 4, 'codebooks': 8, 'codes': 32})
        self.assertEqual(boundary.events, ['init', 'extract', 'synthesize',
                         'free-audio', 'free-reference', 'free-context'])
        for name in ('ov_audio_free', 'ov_voice_ref_free', 'ov_free'):
            self.assertEqual(getattr(boundary.library, name).call_count, 1)
        self.assertEqual(boundary.request.mg_num_step, 8)
        self.assertEqual(boundary.request.mg_seed, 19)
        self.assertEqual(boundary.request.lang, b'uk')

    def test_invalid_text_reference_or_deadline_cannot_initialize_a_model(self):
        changes = ({'text': '\0'}, {'text': ' '}, {'text': 'a' * 401},
                   {'transcript': '\0'}, {'pcm': b''}, {'pcm': b'\0\0' * (3 * worker.RATE)},
                   {'language': 'auto!'}, {'deadline': float('inf')})
        for options in changes:
            with self.subTest(options=list(options)):
                boundary = Boundary()
                with self.assertRaises(ValueError):
                    boundary.run(**options)
                boundary.library.ov_init.assert_not_called()

    def test_unexpected_request_pointer_is_refused_before_initialization(self):
        boundary = Boundary()
        def corrupt(pointer):
            boundary.request_defaults(pointer)
            C.cast(pointer, C.POINTER(worker.Request)).contents.dump_dir = b'not admitted'
        boundary.library.ov_tts_default_params.side_effect = corrupt
        with self.assertRaisesRegex(ValueError, 'unexpected pointer'):
            boundary.run()
        boundary.library.ov_init.assert_not_called()
        boundary.library.ov_free.assert_not_called()

    def test_actual_guard_tail_detects_a_default_write_beyond_the_structure(self):
        def overwrite(pointer):
            value = C.cast(pointer, C.POINTER(worker.Init)).contents
            value.abi_version = 4
            C.memset(C.addressof(value) + C.sizeof(worker.Init), 0, 1)
        with self.assertRaisesRegex(ValueError, 'ABI4 layout'):
            worker.guarded_default(worker.Init, overwrite)

    def test_failed_initialization_never_frees_a_nonexistent_context(self):
        boundary = Boundary()
        boundary.library.ov_init.side_effect = lambda pointer: None
        with self.assertRaisesRegex(RuntimeError, 'initialization'):
            boundary.run()
        boundary.library.ov_free.assert_not_called()
        boundary.library.ov_voice_ref_free.assert_called_once()
        boundary.library.ov_audio_free.assert_called_once()

    def test_invalid_reference_never_reaches_synthesis_and_still_releases_owner(self):
        boundary = Boundary()
        def invalid(context, samples, count, pointer):
            value = C.cast(pointer, C.POINTER(worker.Reference)).contents
            value.ref_T, value.num_codebooks = 4, 8
            return 0
        boundary.library.ov_extract_voice_ref.side_effect = invalid
        with self.assertRaisesRegex(ValueError, 'reference dimensions'):
            boundary.run()
        boundary.library.ov_synthesize.assert_not_called()
        self.assertEqual(boundary.events[-3:], ['free-audio', 'free-reference', 'free-context'])

    def test_native_failure_remains_primary_through_two_cleanup_failures(self):
        boundary = Boundary()
        boundary.library.ov_synthesize.side_effect = lambda *arguments: -3
        boundary.library.ov_audio_free.side_effect = OSError('audio cleanup failed')
        boundary.library.ov_voice_ref_free.side_effect = OSError('reference cleanup failed')
        with self.assertRaisesRegex(RuntimeError, 'Native synthesis failed') as caught:
            boundary.run()
        self.assertTrue(any('audio cleanup failed' in note for note in caught.exception.__notes__))
        self.assertTrue(any('reference cleanup failed' in note for note in caught.exception.__notes__))
        boundary.library.ov_free.assert_called_once_with(7)

    def test_diagnostic_failure_cannot_replace_observed_native_status(self):
        boundary = Boundary()
        boundary.library.ov_synthesize.side_effect = lambda *arguments: -3
        boundary.library.ov_last_error.side_effect = OSError('diagnostic retrieval failed')
        with self.assertRaisesRegex(RuntimeError, r'Native synthesis failed \(-3\)') as caught:
            boundary.run()
        self.assertTrue(any('diagnostic retrieval failed' in note
                            for note in caught.exception.__notes__))
        self.assertEqual(boundary.events[-3:], ['free-audio', 'free-reference', 'free-context'])

    def test_successful_native_call_with_cleanup_failure_does_not_return_pcm(self):
        boundary = Boundary()
        failure = OSError('context release failed')
        boundary.library.ov_free.side_effect = failure
        with self.assertRaises(OSError) as caught:
            boundary.run()
        self.assertIs(caught.exception, failure)

    def test_expired_deadline_before_spawn_has_no_native_model(self):
        boundary = Boundary()
        with self.assertRaises(TimeoutError):
            boundary.run(clock=lambda: 100)
        boundary.library.ov_init.assert_not_called()

    def test_native_error_is_not_replaced_by_a_later_deadline_observation(self):
        boundary = Boundary()
        state = {'now': 0}
        def fail(*arguments):
            state['now'] = 200
            return -3
        boundary.library.ov_synthesize.side_effect = fail
        with self.assertRaisesRegex(RuntimeError, 'Native synthesis failed'):
            boundary.run(clock=lambda: state['now'])

    def test_callback_error_is_retained_and_all_native_owners_are_released(self):
        boundary = Boundary()
        state = {'callback': False}
        failure = RuntimeError('original callback clock failure')
        ordinary = boundary.synthesize
        def start_callback(*arguments):
            state['callback'] = True
            return ordinary(*arguments)
        def clock():
            if state['callback']:
                raise failure
            return 0
        boundary.library.ov_synthesize.side_effect = start_callback
        with self.assertRaises(RuntimeError) as caught:
            boundary.run(clock=clock)
        self.assertIs(caught.exception, failure)
        self.assertEqual(boundary.events[-3:], ['free-audio', 'free-reference', 'free-context'])


class DurablePhaseContracts(unittest.TestCase):
    def test_real_journal_flushes_entry_before_call_and_records_actual_return(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'omnivoice-phase.log'
            boundary = Boundary()
            seen = []
            original = boundary.library.ov_init.side_effect
            def initialization(pointer):
                # Read while the real journal descriptor is still open.
                actual = worker.phases.observe(path)
                self.assertIn('model-initialization', actual['entered_without_return'])
                self.assertFalse(actual['completed'])
                seen.append(actual['records'][-1]['state'])
                return original(pointer)
            boundary.library.ov_init.side_effect = initialization
            with worker.phases.PhaseJournal(path, clock=lambda: 1) as journal:
                journal.record('worker', 'ENTER')
                boundary.run(observe=journal.record)
                journal.record('worker', 'RETURN')
            actual = worker.phases.observe(path)
            self.assertEqual(seen, ['ENTER'])
            self.assertTrue(actual['completed'])
            self.assertEqual(actual['bytes'], len(path.read_bytes()))
            self.assertEqual(actual['sha256'], sha256(path.read_bytes()).hexdigest())
            self.assertEqual(actual['pid'], os.getpid())
            self.assertEqual(boundary.events, ['init', 'extract', 'synthesize',
                             'free-audio', 'free-reference', 'free-context'])

    def test_incomplete_or_partial_final_phase_never_becomes_completion(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'omnivoice-phase.log'
            with worker.phases.PhaseJournal(path, clock=lambda: 1) as journal:
                journal.record('worker', 'ENTER')
                journal.record('model-initialization', 'ENTER')
            raw = path.read_bytes()
            with path.open('ab') as stream:
                stream.write(b'{"partial":')
            actual = worker.phases.observe(path)
            self.assertEqual(actual['status'], 'INCOMPLETE')
            self.assertFalse(actual['completed'])
            self.assertEqual(actual['entered_without_return'], ['worker', 'model-initialization'])
            self.assertEqual(actual['incomplete_tail_bytes'], len(b'{"partial":'))
            self.assertEqual(path.read_bytes(), raw + b'{"partial":')
            absent = worker.phases.observe(Path(folder).resolve() / 'absent.log')
            self.assertEqual(absent['status'], 'NOT_CREATED')
            self.assertFalse(absent['completed'])

    def test_unknown_changed_identity_reordered_or_oversized_phase_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / 'omnivoice-phase.log'
            with worker.phases.PhaseJournal(path, clock=lambda: 1) as journal:
                journal.record('worker', 'ENTER')
                journal.record('worker', 'RETURN')
            original = [json.loads(line) for line in path.read_bytes().splitlines()]
            for index, key, value in ((0, 'phase', 'foreign'), (1, 'pid', os.getpid() + 1),
                                      (1, 'sequence', 1), (1, 'elapsed_seconds', -1),
                                      (1, 'state', 'ENTER'), (0, 'schema', True)):
                changed = [dict(row) for row in original]
                changed[index][key] = value
                path.write_text(''.join(json.dumps(row) + '\n' for row in changed), encoding='ascii')
                with self.subTest(key=key), self.assertRaises(ValueError):
                    worker.phases.observe(path)
            path.write_bytes(b'x' * (worker.phases.MAX_BYTES + 1))
            with self.assertRaisesRegex(ValueError, 'byte bound'):
                worker.phases.observe(path)
            with self.assertRaisesRegex(ValueError, 'existing phase'):
                worker.phases.PhaseJournal(path)

    def test_native_failure_stays_primary_when_cleanup_phase_record_also_fails(self):
        boundary = Boundary()
        original = RuntimeError('actual boundary model initialization failed')
        boundary.library.ov_init.side_effect = original
        rows = []
        def record(phase, state):
            rows.append((phase, state))
            if phase.startswith('free-'):
                raise OSError('phase disk fault during cleanup')
        with self.assertRaises(RuntimeError) as caught:
            boundary.run(observe=record)
        self.assertIs(caught.exception, original)
        self.assertIn(('model-initialization', 'ENTER'), rows)
        self.assertNotIn(('model-initialization', 'RETURN'), rows)
        self.assertTrue(any('phase disk fault' in note for note in original.__notes__))
        boundary.library.ov_audio_free.assert_called_once()
        boundary.library.ov_voice_ref_free.assert_called_once()
        boundary.library.ov_free.assert_not_called()

        for kind, phase, expected in (
                ('null-init', 'model-initialization', 'Native model initialization failed (NULL)'),
                ('extract-code', 'reference-extraction', 'Native reference extraction failed (-2)'),
                ('synthesis-code', 'synthesis', 'Native synthesis failed (-3)'),
                ('callback', 'synthesis', 'original callback clock failure')):
            with self.subTest(native_result=kind):
                boundary = Boundary()
                callback_failure = RuntimeError('original callback clock failure')
                state, rows = {'callback': False}, []
                def clock():
                    if state['callback']:
                        raise callback_failure
                    return 0
                def start_callback(*arguments):
                    state['callback'] = True
                    return boundary.synthesize(*arguments)
                if kind == 'null-init':
                    boundary.library.ov_init.side_effect = None
                    boundary.library.ov_init.return_value = None
                elif kind == 'extract-code':
                    boundary.library.ov_extract_voice_ref.side_effect = lambda *arguments: -2
                elif kind == 'synthesis-code':
                    boundary.library.ov_synthesize.side_effect = lambda *arguments: -3
                else:
                    boundary.library.ov_synthesize.side_effect = start_callback
                def record_return_fault(observed, value):
                    rows.append((observed, value))
                    if (observed, value) == (phase, 'RETURN'):
                        raise OSError('phase RETURN write fault after native failure')
                with self.assertRaises(RuntimeError) as caught:
                    boundary.run(observe=record_return_fault, clock=clock)
                self.assertIn(expected, str(caught.exception))
                if kind == 'callback':
                    self.assertIs(caught.exception, callback_failure)
                    boundary.library.ov_last_error.assert_not_called()
                else:
                    boundary.library.ov_last_error.assert_called_once()
                self.assertEqual(rows.count((phase, 'RETURN')), 1)
                self.assertTrue(any('phase RETURN write fault' in note
                                    for note in caught.exception.__notes__))
                boundary.library.ov_audio_free.assert_called_once()
                boundary.library.ov_voice_ref_free.assert_called_once()
                if kind == 'null-init':
                    boundary.library.ov_free.assert_not_called()
                    boundary.library.ov_extract_voice_ref.assert_not_called()
                else:
                    boundary.library.ov_free.assert_called_once_with(7)
                if kind in ('null-init', 'extract-code'):
                    boundary.library.ov_synthesize.assert_not_called()

    def test_phase_close_failure_preserves_a_native_error_and_attempts_close_once(self):
        with tempfile.TemporaryDirectory() as folder:
            journal = worker.phases.PhaseJournal(Path(folder).resolve() / 'omnivoice-phase.log', clock=lambda: 1)
            original = RuntimeError('native call did not return a result')
            stream = Mock()
            stream.close.side_effect = OSError('phase close fault')
            journal.stream = stream
            self.assertFalse(journal.__exit__(RuntimeError, original, None))
            stream.close.assert_called_once()
            self.assertIn('phase close fault', original.__notes__[0])


class LanguageContracts(unittest.TestCase):
    def table(self):
        # A synthetic C boundary with the actual pinned table's finite size;
        # no real language or model is qualified by these generated ID values.
        from itertools import product
        codes = [''.join(value) for value in product('abcdefghijklmnopqrstuvwxyz', repeat=3)][:645]
        codes.append('uk')
        return [value.encode('ascii') for value in codes]

    def test_complete_source_sized_native_inventory_is_accepted(self):
        values = self.table()
        library = SimpleNamespace(ov_n_languages=Mock(return_value=len(values)),
                                  ov_language_id=Mock(side_effect=lambda i: values[i]))
        result = worker.native_languages(library)
        self.assertEqual(len(result), 646)
        self.assertIn('uk', result)
        self.assertEqual(library.ov_language_id.call_count, 646)

    def test_wrong_count_is_refused_before_reading_any_language_pointer(self):
        for count in (0, 135, 256, 645, 647):
            with self.subTest(count=count):
                library = SimpleNamespace(ov_n_languages=Mock(return_value=count),
                                          ov_language_id=Mock())
                with self.assertRaisesRegex(ValueError, 'pinned source'):
                    worker.native_languages(library)
                library.ov_language_id.assert_not_called()

    def test_null_duplicate_or_invalid_native_code_is_refused(self):
        for replacement in (None, b'', b'long', b'A', b'\xff', b'aaa'):
            with self.subTest(replacement=replacement):
                values = self.table()
                values[-1] = replacement
                library = SimpleNamespace(ov_n_languages=Mock(return_value=len(values)),
                                          ov_language_id=Mock(side_effect=lambda i: values[i]))
                with self.assertRaises(ValueError):
                    worker.native_languages(library)


class RealFileContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)

    def test_bound_hash_refuses_changed_or_excessive_real_input(self):
        path = self.root / 'input.bin'
        raw = b'synthetic immutable input'
        path.write_bytes(raw)
        expected = sha256(raw).hexdigest()
        self.assertEqual(worker.checked_hash(path, expected, 100, exact=len(raw)),
                         {'bytes': len(raw), 'sha256': expected})
        path.write_bytes(b'X' * len(raw))
        with self.assertRaisesRegex(ValueError, 'bound bytes'):
            worker.checked_hash(path, expected, 100)
        with self.assertRaisesRegex(ValueError, 'oversized'):
            worker.checked_hash(path, expected, 2)

    def test_real_wav_truncation_and_wrong_geometry_are_refused(self):
        path = self.root / 'reference.wav'
        with wave.open(str(path), 'wb') as audio:
            audio.setparams((1, 2, worker.RATE, 0, 'NONE', 'not compressed'))
            audio.writeframes(b'\x01\x00' * (3 * worker.RATE))
        expected = worker.reference_pcm(path)
        self.assertEqual(len(expected), 6 * worker.RATE)
        raw = path.read_bytes()
        path.write_bytes(raw[:-2])
        with self.assertRaisesRegex(ValueError, 'truncated'):
            worker.reference_pcm(path)
        with wave.open(str(path), 'wb') as audio:
            audio.setparams((2, 2, worker.RATE, 0, 'NONE', 'not compressed'))
            audio.writeframes(b'\x01\x00' * (6 * worker.RATE))
        with self.assertRaisesRegex(ValueError, 'mono PCM16'):
            worker.reference_pcm(path)



class PublicRequestContracts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name).resolve(strict=True) / 'request.json'
        self.raw = b'{"transcript":"public reference","text":"public test","language":"uk"}'
        self.path.write_bytes(self.raw)

    def test_exact_held_public_file_and_original_stdin_are_equivalent(self):
        import io
        from unittest.mock import patch
        expected = {'transcript': 'public reference', 'text': 'public test', 'language': 'uk'}
        self.assertEqual(worker.read_request(self.path, sha256(self.raw).hexdigest()), expected)
        with patch.object(worker.sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(self.raw))):
            self.assertEqual(worker.read_request(), expected)

    def test_changed_request_is_refused_before_json_or_native_work(self):
        expected = sha256(self.raw).hexdigest()
        self.path.write_bytes(self.raw.replace(b'public test', b'other test!'))
        with self.assertRaisesRegex(ValueError, 'held bytes'):
            worker.read_request(self.path, expected)

    def test_partial_selection_cannot_fall_back_to_another_input(self):
        import io
        from unittest.mock import patch
        stream = io.BytesIO(self.raw)
        with patch.object(worker.sys, 'stdin', SimpleNamespace(buffer=stream)):
            with self.assertRaises(ValueError):
                worker.read_request(request_sha256='a' * 64)
            with self.assertRaises(ValueError):
                worker.read_request(self.path)
        self.assertEqual(stream.tell(), 0)

    def test_request_size_duplicate_keys_and_foreign_fields_are_refused(self):
        for raw in (b' ' * 16001,
                    b'{"transcript":"a","transcript":"b","text":"c","language":"uk"}',
                    b'{"transcript":"a","text":"c","language":"uk","executable":"foreign"}'):
            with self.subTest(raw=raw[:80]):
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    worker.read_request(self.path, sha256(raw).hexdigest())


if __name__ == '__main__':
    unittest.main()
