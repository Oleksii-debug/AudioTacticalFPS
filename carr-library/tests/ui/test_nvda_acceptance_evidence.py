"""False-PASS boundaries for the separate real-NVDA acceptance oracle.

These are parser/identity unit tests. They do not execute or impersonate NVDA,
and their results never qualify native speech, focus, keyboard or audio.
"""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_nvda_reader_smoke.py'
spec = importlib.util.spec_from_file_location('nvda_acceptance_contract', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class RuntimePinTests(unittest.TestCase):
    def receipt(self):
        return dict(schema=1, version=probe.VERSION, download_url=probe.ASSET_URL,
                    download_bytes=probe.ASSET_BYTES, download_sha256=probe.ASSET_SHA256,
                    executable='owned/portable/nvda.exe', executable_sha256='a' * 64,
                    preparation='official_create_portable_silent', existing_nvda='ABSENT')

    def test_exact_official_pin_is_admitted(self):
        probe.validate_runtime_receipt(self.receipt())

    def test_changed_release_url_size_hash_or_unowned_preparation_is_rejected(self):
        changes = dict(schema=True, version='latest', download_url='https://example.test/nvda.exe',
                       download_bytes=probe.ASSET_BYTES + 1, download_sha256='0' * 64,
                       executable=None, executable_sha256='a' * 63,
                       preparation='preinstalled', existing_nvda='PRESENT')
        for key, value in changes.items():
            with self.subTest(field=key), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt({**self.receipt(), key: value})

    def test_real_ready_identity_includes_pid_version_profile_and_genuine_synth(self):
        with TemporaryDirectory() as temporary:
            profile = Path(temporary) / 'profile'
            observer = profile / 'scratchpad/globalPlugins/probe.py'
            ready = dict(kind='ready', nvda_pid=91, target_pid=17, version=probe.VERSION,
                         synthesizer='espeak', config_path=str(profile), observer_path=str(observer))
            kwargs = dict(pid=91, target_pid=17, profile=profile, observer=observer)
            probe.validate_ready(ready, **kwargs)
            for key, value in dict(kind='speech', nvda_pid=92, target_pid=18,
                                   version='2025.3.2', synthesizer='speechSpySynthDriver',
                                   config_path=str(profile.parent), observer_path=str(profile)).items():
                with self.subTest(field=key), self.assertRaises(AssertionError):
                    probe.validate_ready({**ready, key: value}, **kwargs)


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / 'events.ndjson'

    def write(self, rows):
        self.path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')

    def test_absent_transcript_is_not_evidence(self):
        self.assertEqual([], probe.read_events(self.path))

    def test_partial_live_record_cannot_be_counted_as_speech(self):
        self.path.write_bytes(b'{"sequence":1,"kind":"ready"}\n{"sequence":2,"kind":"speech"')
        self.assertEqual([dict(sequence=1, kind='ready')], probe.read_events(self.path))
        with self.assertRaises(AssertionError):
            probe.read_events(self.path, complete=True)

    def test_truncated_first_record_is_not_evidence(self):
        self.path.write_bytes(b'{"sequence":1')
        self.assertEqual([], probe.read_events(self.path))

    def test_duplicate_missing_and_reordered_records_fail(self):
        for sequence in ([1, 1], [1, 3], [2, 1]):
            with self.subTest(sequence=sequence), self.assertRaises(AssertionError):
                self.write([dict(sequence=value) for value in sequence])
                probe.read_events(self.path)

    def test_malformed_complete_record_fails(self):
        self.path.write_bytes(b'{broken}\n')
        with self.assertRaises(json.JSONDecodeError):
            probe.read_events(self.path)

    def test_unbounded_transcript_fails_before_parse(self):
        self.path.write_bytes(b' ' * (probe.MAX_TRANSCRIPT_BYTES + 1))
        with self.assertRaises(AssertionError):
            probe.read_events(self.path)


class FreshSpeechTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(sequence=7, kind='speech', target_pid=17,
                        focus=dict(process_id=17, name='Full source page or text segment'),
                        text=['First exact source', 'proof-token'])

    def find(self, row, after=6):
        return probe.spoken([row], after, 17, text='First exact source proof-token',
                            name='Full source page or text segment')

    def test_fresh_owned_queued_speech_qualifies(self):
        self.assertIs(self.row, self.find(self.row))

    def test_stale_speech_and_wrong_target_never_qualify(self):
        self.assertIsNone(self.find(self.row, after=7))
        self.assertIsNone(self.find(self.row, after=8))
        for key, value in dict(kind='focus', target_pid=18, text=None).items():
            with self.subTest(field=key):
                self.assertIsNone(self.find({**self.row, key: value}))

    def test_other_process_wrong_focus_and_nontext_items_never_qualify(self):
        for focus in (dict(process_id=18, name=self.row['focus']['name']),
                      dict(process_id=17, name='Other control')):
            self.assertIsNone(self.find({**self.row, 'focus': focus}))
        row = deepcopy(self.row)
        row['text'].append(17)
        self.assertIsNone(self.find(row))

    def test_source_nonce_is_required_in_actual_speech(self):
        self.assertIsNone(self.find({**self.row, 'text': ['First exact source different-token']}))

    def test_native_edit_textinfo_preserves_all_content_except_windows_line_endings(self):
        expected = 'Synthetic source; автор Україна.\nReading position 2 of 2.'
        self.assertTrue(probe.native_text_matches(expected.replace('\n', '\r\n'), expected))
        self.assertFalse(probe.native_text_matches(None, expected))
        self.assertFalse(probe.native_text_matches(expected.replace('2 of 2', '1 of 2'), expected))
        self.assertFalse(probe.native_text_matches(expected + ' ', expected))



class RealPcmCaptureBoundaryTests(unittest.TestCase):
    def test_native_pcm_chunk_requires_immutable_complete_stereo_frames(self):
        self.assertTrue(probe.validate_pcm_chunk(b'\x01\x00\xff\xff' * 288))
        self.assertFalse(probe.validate_pcm_chunk(b'\x01\x00\xff\xff'))
        self.assertFalse(probe.validate_pcm_chunk(b''))
        for data in (b'x', b'\0' * 1156, bytearray(1152)):
            with self.subTest(length=len(data)), self.assertRaises(AssertionError):
                probe.validate_pcm_chunk(data)

    def test_named_capture_rejects_default_microphone_absent_and_ambiguous_devices(self):
        owned = (2, 'CABLE Output (VB-Audio Virtual C', 2)
        self.assertEqual(owned, probe.select_owned_capture_device(
            [(0, 'Microphone (unrelated)', 2), owned, (3, 'CABLE In16Ch', 16)]))
        for devices in ([], [(0, 'Microphone', 2)], [(-1, 'CABLE Output', 2)],
                        [(0, 'CABLE Output impostor', 2)], [(0, 'CABLE Output', 1)],
                        [owned, (4, 'CABLE Output', 2)]):
            with self.subTest(devices=devices), self.assertRaises(AssertionError):
                probe.select_owned_capture_device(devices)

    def test_output_binding_requires_prepared_signed_pin_and_exact_mmdevice_id(self):
        endpoint = '{0.0.0.00000000}.{12345678-1234-1234-1234-123456789abc}'
        audio = dict(status='PASS', preparation='ordinary_signed_vbcable_pack46_driver',
                     download_sha256='bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90',
                     signing_policy='UNCHANGED', initial_state='ABSENT',
                     capture_endpoint_name='CABLE Output', render_endpoint_id=endpoint)
        self.assertEqual(endpoint, probe.owned_render_endpoint(audio))
        for key, value in dict(status='FAIL', preparation='preinstalled',
                               download_sha256='0' * 64, signing_policy='testsigning',
                               initial_state='PRESENT', capture_endpoint_name='Microphone',
                               render_endpoint_id='default').items():
            with self.subTest(field=key), self.assertRaises(AssertionError):
                probe.owned_render_endpoint({**audio, key: value})
        for value in (None, '', endpoint + '\n[speech]\nsynth=silence', endpoint.replace('0.0.0.', '0.0.1.')):
            with self.subTest(endpoint=value), self.assertRaises(AssertionError):
                probe.owned_render_endpoint({**audio, 'render_endpoint_id': value})


if __name__ == '__main__':
    unittest.main()
