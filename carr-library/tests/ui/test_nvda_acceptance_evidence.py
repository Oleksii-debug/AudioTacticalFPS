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
        work = r'C:\runner\temp\owned'
        signature = dict(status='Valid', signature_type='Authenticode',
                         organization='Microsoft Corporation',
                         subject='CN=Microsoft Windows, O=Microsoft Corporation, C=US',
                         issuer='CN=Microsoft Code Signing PCA, O=Microsoft Corporation, C=US',
                         thumbprint='B' * 40)
        observation = dict(
            path=r'C:\Program Files (x86)\Windows Kits\10\Tools\10.0.26100.0\x64\devcon.exe',
            bytes=123456, sha256='c' * 64, machine='x64', original_filename='DEVCON.EXE',
            file_version='10.0.26100.1', product_version='10.0.26100.1', signature=signature)
        devcon = dict(schema=1, selection='installed_wdk_x64', source=deepcopy(observation),
                      copied=deepcopy(observation), used=deepcopy(observation))
        for phase in ('copied', 'used'):
            devcon[phase]['path'] = work + r'\audio\devcon-x64.exe'
        audio = dict(
            schema=1, status='PASS', preparation='ordinary_signed_scream_4.0_driver',
            official_source=f'https://github.com/duncanthrax/scream/tree/{probe.SCREAM_COMMIT}',
            source_commit=probe.SCREAM_COMMIT, license='MS-PL', work_directory=work,
            initial_state='ABSENT', destination='127.0.0.1:4010', signing_policy='UNCHANGED',
            physical_hearing='NOT_RUN', run_id='123', run_attempt='1', devcon=devcon,
            files=[dict(source=f'https://raw.githubusercontent.com/duncanthrax/scream/{probe.SCREAM_COMMIT}/{path}',
                        bytes=size, sha256=digest) for path, (size, digest) in probe.SCREAM_PINS.items()],
            signatures=[dict(file=name, status='Valid', subject='Synthetic parser fixture signer',
                             thumbprint='D' * 40) for name in ('Scream.sys', 'scream.cat')],
            device_ids=[r'ROOT\MEDIA\0000'],
            device_status=[dict(PNPDeviceID=r'ROOT\MEDIA\0000', ConfigManagerErrorCode=0)])
        return dict(schema=1, version=probe.VERSION, download_url=probe.ASSET_URL,
                    download_bytes=probe.ASSET_BYTES, download_sha256=probe.ASSET_SHA256,
                    executable=work + r'\portable\nvda.exe', executable_sha256='a' * 64,
                    preparation='official_create_portable_silent', existing_nvda='ABSENT',
                    audio_endpoint=audio, run_id='123', run_attempt='1')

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

    def test_missing_truncated_or_status_only_audio_is_not_evidence(self):
        for audio in (None, 'System.Collections.Hashtable', {}, {'status': 'PASS'}):
            with self.subTest(audio=audio), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt({**self.receipt(), 'audio_endpoint': audio})

    def test_original_scream_pins_signatures_and_attempt_ownership_remain_required(self):
        for field, value in dict(source_commit='0' * 40, license='unknown',
                                 initial_state='PRESENT', destination='0.0.0.0:4010',
                                 signing_policy='DISABLED', run_id='another', run_attempt='2').items():
            receipt = self.receipt()
            receipt['audio_endpoint'][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for field, value in (('bytes', True), ('bytes', 1), ('sha256', '0' * 64),
                             ('source', 'https://example.test/Scream.inf')):
            receipt = self.receipt()
            receipt['audio_endpoint']['files'][0][field] = value
            with self.subTest(pin=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for name in ('Scream.sys', 'scream.cat'):
            receipt = self.receipt()
            for signature in receipt['audio_endpoint']['signatures']:
                if signature['file'] == name:
                    signature['status'] = 'NotSigned'
            with self.subTest(signature=name), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_no_devcon_phase_can_be_omitted_or_replaced_with_a_pass_flag(self):
        for phase in ('source', 'copied', 'used'):
            for value in (None, 'System.Collections.Hashtable', {'status': 'PASS'}):
                receipt = self.receipt()
                receipt['audio_endpoint']['devcon'][phase] = value
                with self.subTest(phase=phase, value=value), self.assertRaises(AssertionError):
                    probe.validate_runtime_receipt(receipt)

    def test_devcon_requires_x64_microsoft_signature_and_versioned_identity(self):
        changes = dict(machine='x86', bytes=True, sha256='invalid',
                       original_filename='other.exe', file_version='', product_version='')
        for field, value in changes.items():
            receipt = self.receipt()
            for phase in ('source', 'copied', 'used'):
                receipt['audio_endpoint']['devcon'][phase][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for field, value in dict(status='NotSigned', signature_type='None',
                                 organization='Other Corporation', subject='', issuer='',
                                 thumbprint='bad').items():
            receipt = self.receipt()
            for phase in ('source', 'copied', 'used'):
                receipt['audio_endpoint']['devcon'][phase]['signature'][field] = value
            with self.subTest(signature=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_bounded_source_path_owned_copy_and_identical_used_bytes_are_required(self):
        for phase, field, value in (
                ('source', 'path', r'C:\arbitrary\devcon.exe'),
                ('source', 'path', r'\\server\Windows Kits\10\Tools\x64\devcon.exe'),
                ('copied', 'path', r'C:\runner\temp\another\audio\devcon-x64.exe'),
                ('used', 'path', r'C:\runner\temp\owned\audio\..\devcon-x64.exe'),
                ('copied', 'sha256', 'e' * 64),
                ('used', 'sha256', 'f' * 64),
                ('used', 'file_version', 'different')):
            receipt = self.receipt()
            receipt['audio_endpoint']['devcon'][phase][field] = value
            with self.subTest(phase=phase, field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_native_endpoint_requires_one_healthy_owned_device(self):
        for devices, states in (([], []), (['one', 'two'], []),
                               (['one'], [dict(PNPDeviceID='another', ConfigManagerErrorCode=0)]),
                               (['one'], [dict(PNPDeviceID='one', ConfigManagerErrorCode=True)]),
                               (['one'], [dict(PNPDeviceID='one', ConfigManagerErrorCode=10)])):
            receipt = self.receipt()
            receipt['audio_endpoint'].update(device_ids=devices, device_status=states)
            with self.subTest(devices=devices, states=states), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_actual_used_file_readback_rejects_changed_bytes_and_wrong_installed_root(self):
        # Synthetic bytes exercise the filesystem binding only; these do not
        # qualify a signature, installed DevCon, driver or native acceptance.
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            work = root / 'owned'
            path = work / 'audio' / 'devcon-x64.exe'
            path.parent.mkdir(parents=True)
            payload = b'parser-only copied-byte fixture'
            path.write_bytes(payload)
            receipt = self.receipt()
            receipt['audio_endpoint']['work_directory'] = str(work)
            receipt['audio_endpoint']['devcon']['used'].update(
                path=str(path), bytes=len(payload), sha256=probe.sha256(payload).hexdigest())
            probe.validate_devcon_files(receipt, root, r'C:\Program Files (x86)')
            with self.assertRaises(AssertionError):
                probe.validate_devcon_files(receipt, root, r'C:\Other program files')
            path.write_bytes(b'X' * len(payload))
            with self.assertRaises(AssertionError):
                probe.validate_devcon_files(receipt, root, r'C:\Program Files (x86)')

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
        nonce = '445baed380bb4050b4ef6082b6ac2b3f'
        marker = probe.spoken_source_marker(nonce)
        self.assertEqual(marker, 'elm elm fern maple lake river pine daisy')
        expected = 'First exact source ' + marker
        row = {**self.row, 'text': [expected + '. Україна.']}
        self.assertIs(probe.spoken([row], 6, 17, text=expected,
                                 name=self.row['focus']['name']), row)
        for changed in (marker.replace('fern', 'garden'), marker.rsplit(' ', 1)[0],
                        '445baed 380bb 4050b 4ef 6082b 6ac 2b 3f'):
            self.assertIsNone(probe.spoken(
                [{**row, 'text': ['First exact source ' + changed]}], 6, 17,
                text=expected, name=self.row['focus']['name']))
        for bad in ('', nonce[:-1], nonce.upper(), nonce + '0'):
            with self.subTest(nonce=bad), self.assertRaises(AssertionError):
                probe.spoken_source_marker(bad)

    def test_native_edit_textinfo_preserves_all_content_except_windows_line_endings(self):
        expected = 'Synthetic source; автор Україна.\nReading position 2 of 2.'
        self.assertTrue(probe.native_text_matches(expected.replace('\n', '\r\n'), expected))
        self.assertFalse(probe.native_text_matches(None, expected))
        self.assertFalse(probe.native_text_matches(expected.replace('2 of 2', '1 of 2'), expected))
        self.assertFalse(probe.native_text_matches(expected + ' ', expected))



class RealPcmFormatTests(unittest.TestCase):
    def packet(self):
        return bytes((129, 16, 2, 3, 0)) + b'\x01\x00\xff\xff' * 288

    def test_pinned_driver_header_describes_complete_pcm_frames(self):
        fmt, data = probe.parse_scream_packet(self.packet())
        self.assertEqual(fmt, (44100, 16, 2, 3))
        self.assertEqual(len(data), 1152)
        self.assertEqual(data[:4], b'\x01\x00\xff\xff')

    def test_truncated_oversized_and_mutable_packets_are_rejected(self):
        for packet in (self.packet()[:-1], self.packet() + b'x', bytearray(self.packet())):
            with self.subTest(length=len(packet)), self.assertRaises(AssertionError):
                probe.parse_scream_packet(packet)

    def test_invalid_rate_width_channel_count_and_incomplete_frames_are_rejected(self):
        for header in ((128, 16, 2, 3, 0), (129, 8, 2, 3, 0),
                       (129, 16, 0, 3, 0), (129, 16, 7, 3, 0)):
            with self.subTest(header=header), self.assertRaises(AssertionError):
                probe.parse_scream_packet(bytes(header) + self.packet()[5:])


if __name__ == '__main__':
    unittest.main()
