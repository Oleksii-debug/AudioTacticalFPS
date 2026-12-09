"""False-PASS boundaries for the separate real-NVDA acceptance oracle.

These are parser/identity unit tests. They do not execute or impersonate NVDA,
and their results never qualify native speech, focus, keyboard or audio.
"""
from copy import deepcopy
import ast
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch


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

    def test_native_edit_textinfo_preserves_all_content_except_windows_line_endings(self):
        expected = 'Synthetic source; автор Україна.\nReading position 2 of 2.'
        self.assertTrue(probe.native_text_matches(expected.replace('\n', '\r\n'), expected))
        self.assertFalse(probe.native_text_matches(None, expected))
        self.assertFalse(probe.native_text_matches(expected.replace('2 of 2', '1 of 2'), expected))
        self.assertFalse(probe.native_text_matches(expected + ' ', expected))



class LocalizedSourceSpeechTests(unittest.TestCase):
    def setUp(self):
        self.source = 'First exact source abcdefghijklmnopabcdefghijklmnop. Україна.'
        self.name = 'Повна сторінка джерела або текстовий сегмент'
        self.row = dict(sequence=8, kind='speech', target_pid=17,
                        focus=dict(process_id=17, name=self.name, role='EDITABLETEXT',
                                   states=['READONLY', 'FOCUSED'], value=self.source,
                                   text_info=self.source), text=[self.source])

    def find(self, row):
        return probe.spoken([row], 7, 17, text=self.source.split('.')[0],
                            name=self.name, native_text=self.source)

    def test_actual_uk_name_and_exact_native_source_qualify_together(self):
        self.assertIs(self.find(self.row), self.row)
        self.assertIsNone(probe.spoken([self.row], 7, 17, text=self.source,
            name='Full source page or text segment', native_text=self.source))

    def test_spoken_phrase_never_replaces_exact_native_value_and_textinfo(self):
        for key in ('value', 'text_info'):
            for value in (self.source + ' ', self.source.replace('First', 'Other'), ''):
                row = deepcopy(self.row)
                row['focus'][key] = value
                with self.subTest(field=key, value=value):
                    self.assertIsNone(self.find(row))
        row = deepcopy(self.row)
        row['focus']['text_info'] = None
        self.assertIsNone(self.find(row))

    def test_editbase_none_value_still_requires_exact_real_textinfo(self):
        row = deepcopy(self.row)
        row['focus']['value'] = None
        self.assertIs(self.find(row), row)
        row['focus']['text_info'] = 'another source'
        self.assertIsNone(self.find(row))

    def test_mutable_non_edit_foreign_or_generated_records_cannot_qualify(self):
        changes = ({'states': ['FOCUSED']}, {'role': 'DIALOG'}, {'process_id': 18},
                   {'name': 'Different source control'})
        for change in changes:
            row = deepcopy(self.row)
            row['focus'].update(change)
            self.assertIsNone(self.find(row))
        self.assertIsNone(self.find({**self.row, 'kind': 'generated_speech'}))
        self.assertIsNone(self.find({**self.row, 'sequence': 7}))
        self.assertIsNone(self.find({**self.row, 'text': [self.source.replace('First', 'Other')]}))

    def test_original_split_hex_speech_is_not_normalized_into_a_match(self):
        expected = 'First exact source 109a8efb1b8847feaa0a20b943a8e891'
        row = deepcopy(self.row)
        row['text'] = ['First exact source 109a 8efb 1b 8847feaa 0a 20b 943a 8e 891']
        self.assertIsNone(probe.spoken([row], 7, 17, text=expected, name=self.name))

    def test_explicit_voice_and_language_must_both_match_actual_observation(self):
        for language, voice, voice_language in (('en', 'en', 'en-gb'), ('uk', 'uk', 'uk')):
            row = dict(voice=voice, voice_language=voice_language)
            probe.validate_voice(row, language)
            for key, value in (('voice', None), ('voice', 'default'),
                               ('voice_language', None), ('voice_language', 'wrong')):
                with self.subTest(language=language, field=key), self.assertRaises(AssertionError):
                    probe.validate_voice({**row, key: value}, language)
        with self.assertRaises(AssertionError):
            probe.validate_voice(dict(voice='en-gb', voice_language='en-gb'), 'en')
        for language in ('ua', 'uk\n', None):
            with self.assertRaises(AssertionError):
                probe.espeak_voice(language)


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



class VbCablePinTests(unittest.TestCase):
    """Synthetic receipt/file fixtures; no driver, signature or audio is qualified."""

    @staticmethod
    def native_log(payload=b'Synthetic parser fixture output.\r\n'):
        import base64
        from hashlib import sha256
        return dict(bytes=len(payload), sha256=sha256(payload).hexdigest(),
                    base64=base64.b64encode(payload).decode('ascii'),
                    utf8_preview=payload.decode('utf-8'))

    def receipt(self):
        receipt = RuntimePinTests().receipt()
        work = probe.PureWindowsPath(r'C:\runner\temp\owned')
        tool = r'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe'
        previous = receipt['audio_endpoint']
        audio = dict(schema=2, status='PASS',
            preparation='ordinary_signed_vbcable_pack46_win10_x64',
            official_source='https://vb-audio.com/Cable/',
            download=dict(url=probe.VBCABLE_URL, bytes=probe.VBCABLE_BYTES,
                          sha256=probe.VBCABLE_SHA256),
            work_directory=str(work), initial_state='ABSENT', capture='wasapi-loopback',
            signing_policy='UNCHANGED', trust_store_changes='NOT_RUN',
            vendor_installers_executed='NOT_RUN', kernel_policy=probe.VBCABLE_KERNEL_POLICY,
            operating_system='Synthetic parser fixture host', physical_hearing='NOT_RUN',
            run_id='123', run_attempt='1', devcon=previous['devcon'],
            installation_started=True, held_inputs_unchanged='PASS',
            files=[dict(path=name, bytes=size, sha256=digest)
                   for name, (size, digest) in probe.VBCABLE_PINS.items()],
            signatures=[
                dict(path=probe.VBCABLE_CATALOG, status='Valid', signature_type='Authenticode',
                     subject='CN=Microsoft Windows Hardware Compatibility Publisher, O=Microsoft Corporation',
                     thumbprint='6022340C9F4CB00307DF8DB036D392ADAC766212'),
                dict(path=probe.VBCABLE_SYS, status='Valid', signature_type='Authenticode',
                     subject='Synthetic parser fixture vendor',
                     thumbprint='762B6D6B2958E709F24C8DEA080150E2D4FB5889')],
            signtool=dict(path=tool, bytes=probe.VBCABLE_SIGNTOOL_BYTES,
                          sha256=probe.VBCABLE_SIGNTOOL_SHA256,
                          signature=dict(status='Valid', signature_type='Authenticode',
                              subject='CN=Microsoft Corporation, O=Microsoft Corporation, C=US',
                              thumbprint='A' * 40)),
            kernel_verifications=[],
            device_ids=previous['device_ids'],
            device_status=[dict(PNPDeviceID=previous['device_ids'][0], ConfigManagerErrorCode=0,
                                Service='VBAudioVACMME', HardwareID=['VBAudioVACWDM'])],
            installed_driver=dict(service='VBAudioVACMME', state='Running',
                hardware_id='VBAudioVACWDM', version='3.5.2.0', inf_name='oem17.inf',
                system_root=r'C:\Windows',
                path=r'C:\Windows\System32\DriverStore\FileRepository\synthetic\vbaudio_cable64_win10.sys',
                bytes=probe.VBCABLE_PINS[probe.VBCABLE_SYS][0],
                sha256=probe.VBCABLE_PINS[probe.VBCABLE_SYS][1]))
        for member in (probe.VBCABLE_INF, probe.VBCABLE_SYS):
            audio['kernel_verifications'].append(dict(member=member, catalog=probe.VBCABLE_CATALOG,
                result=dict(executable=tool, argv=['verify', '/kp', '/v', '/c',
                    str(work / 'audio' / 'package' / probe.VBCABLE_CATALOG),
                    str(work / 'audio' / 'package' / member)],
                    exit_code=0, stdout=self.native_log(), stderr=self.native_log(b''))))
        receipt['audio_endpoint'] = audio
        receipt['render_capture'] = dict(schema=1, backend='wasapi-loopback', endpoint=dict(
            endpoint_id='{0.0.0.00000000}.{12345678-1234-1234-1234-123456789abc}',
            adapter_device_id=r'\\?\ROOT#MEDIA#0000#{synthetic-adapter}',
            adapter_instance_id=audio['device_ids'][0], state=1,
            data_flow='eRender', connector_count=1))
        return receipt

    def test_complete_new_variant_requires_both_real_result_shapes(self):
        probe.validate_runtime_receipt(self.receipt())

    def test_new_variant_never_falls_back_to_legacy_udp_capture(self):
        receipt = self.receipt()
        receipt.pop('render_capture')
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)
        with self.assertRaises(AssertionError):
            probe.create_render_capture(receipt, Path('unused.wav'))
        for value in (None, {}, dict(schema=1, backend='udp', endpoint={})):
            with self.subTest(selection=value), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt({**receipt, 'render_capture': value})

    def test_package_pin_and_exact_full_inventory_cannot_be_relabelled(self):
        for field, value in (('url', 'https://example.test/package.zip'),
                             ('bytes', True), ('bytes', probe.VBCABLE_BYTES + 1),
                             ('sha256', '0' * 64)):
            receipt = self.receipt()
            receipt['audio_endpoint']['download'][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for change in ('extra', 'same_count_extra', 'missing', 'byte_change', 'duplicate', 'bool_size'):
            receipt = self.receipt()
            files = receipt['audio_endpoint']['files']
            if change == 'extra':
                files.append(dict(path='unexpected.exe', bytes=0, sha256='0' * 64))
            elif change == 'same_count_extra':
                files[0]['path'] = 'unexpected.exe'
            elif change == 'missing':
                files.pop()
            elif change == 'byte_change':
                files[0]['sha256'] = '0' * 64
            elif change == 'duplicate':
                files[0] = deepcopy(files[1])
            else:
                files[0]['bytes'] = True
            with self.subTest(change=change), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_ordinary_catalog_and_sys_trust_cannot_be_substituted(self):
        for index in (0, 1):
            for field, value in (('status', 'NotTrusted'), ('thumbprint', 'F' * 40),
                                 ('signature_type', 'None'), ('subject', '')):
                receipt = self.receipt()
                receipt['audio_endpoint']['signatures'][index][field] = value
                with self.subTest(index=index, field=field), self.assertRaises(AssertionError):
                    probe.validate_runtime_receipt(receipt)

    def test_two_distinct_member_checks_and_integer_zero_exits_are_required(self):
        for changes in ('missing', 'duplicate', 'wrong_member'):
            receipt = self.receipt()
            checks = receipt['audio_endpoint']['kernel_verifications']
            if changes == 'missing':
                checks.pop()
            elif changes == 'duplicate':
                checks[1] = deepcopy(checks[0])
            else:
                checks[1]['member'] = 'another.sys'
            with self.subTest(change=changes), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for index in (0, 1):
            for value in (None, False, 0.0, '0', 1):
                receipt = self.receipt()
                receipt['audio_endpoint']['kernel_verifications'][index]['result']['exit_code'] = value
                with self.subTest(index=index, exit_code=value), self.assertRaises(AssertionError):
                    probe.validate_runtime_receipt(receipt)

    def test_catalog_command_cannot_use_authenticode_or_alternate_os_policy(self):
        for change in ('pa', 'alternate_os', 'catalog', 'member', 'executable', 'extra'):
            receipt = self.receipt()
            check = receipt['audio_endpoint']['kernel_verifications'][0]
            result = check['result']
            if change == 'pa':
                result['argv'][1] = '/pa'
            elif change == 'alternate_os':
                result['argv'][2:2] = ['/o', '2:10.0.17763']
            elif change == 'catalog':
                result['argv'][-2] = r'C:\unowned\another.cat'
            elif change == 'member':
                result['argv'][-1] = r'C:\unowned\another.inf'
            elif change == 'executable':
                result['executable'] = r'C:\unowned\signtool.exe'
            else:
                result['argv'].append('/a')
            with self.subTest(change=change), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_original_verifier_output_bytes_must_match_their_bounded_digests(self):
        for field, value in (('bytes', True), ('bytes', 65537), ('bytes', 1),
                             ('sha256', '0' * 64), ('base64', '%%%invalid%%%'),
                             ('base64', 'A' * 87385)):
            receipt = self.receipt()
            receipt['audio_endpoint']['kernel_verifications'][0]['result']['stdout'][field] = value
            with self.subTest(field=field, value=str(value)[:40]), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        receipt = self.receipt()
        receipt['audio_endpoint']['kernel_verifications'][1]['result'].pop('stderr')
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)

    def test_installed_verifier_requires_exact_bytes_path_and_microsoft_trust(self):
        for field, value in (('path', r'C:\unowned\signtool.exe'), ('bytes', True),
                             ('bytes', 1), ('sha256', '0' * 64)):
            receipt = self.receipt()
            receipt['audio_endpoint']['signtool'][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for field, value in (('status', 'NotSigned'), ('signature_type', 'None'),
                             ('subject', 'CN=Other Corporation, O=Other Corporation'),
                             ('thumbprint', 'not-a-thumbprint')):
            receipt = self.receipt()
            receipt['audio_endpoint']['signtool']['signature'][field] = value
            with self.subTest(signature=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_running_device_and_original_driver_bytes_are_bound_to_driverstore(self):
        for field, value in (('service', 'Scream'), ('state', 'Stopped'),
                             ('hardware_id', 'Other'), ('version', '1.0'),
                             ('inf_name', 'another.inf'), ('bytes', True), ('sha256', '0' * 64),
                             ('system_root', r'C:\OtherWindows'),
                             ('path', r'C:\Windows\System32\drivers\vbaudio_cable64_win10.sys')):
            receipt = self.receipt()
            receipt['audio_endpoint']['installed_driver'][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for field, value in (('ConfigManagerErrorCode', True), ('ConfigManagerErrorCode', 10),
                             ('Service', 'Scream'), ('HardwareID', ['Other'])):
            receipt = self.receipt()
            receipt['audio_endpoint']['device_status'][0][field] = value
            with self.subTest(device=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_attempt_initial_state_and_all_devcon_phases_remain_required(self):
        for field, value in (('schema', 2.0), ('run_id', 'different'), ('run_attempt', '2'),
                             ('work_directory', r'C:\runner\temp\another'),
                             ('initial_state', 'PRESENT'), ('installation_started', False),
                             ('held_inputs_unchanged', 'FAIL'), ('trust_store_changes', 'IMPORTED'),
                             ('vendor_installers_executed', 'PASS'),
                             ('signing_policy', 'TESTSIGNING'), ('kernel_policy', '/pa')):
            receipt = self.receipt()
            receipt['audio_endpoint'][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)
        for phase in ('source', 'copied', 'used'):
            receipt = self.receipt()
            receipt['audio_endpoint']['devcon'].pop(phase)
            with self.subTest(phase=phase), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_readback_detects_same_length_changes_to_each_native_prerequisite(self):
        # Small synthetic files exercise only filesystem readback. They cannot
        # satisfy validate_runtime_receipt's immutable official source pins.
        from hashlib import sha256
        from unittest.mock import patch
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            work, pf, system = root / 'owned', root / 'program-files', root / 'windows'
            package = work / 'audio/package'
            tool = pf / 'Windows Kits/10/bin/10.0.26100.0/x64/signtool.exe'
            driver = system / 'System32/DriverStore/FileRepository/fixture' / probe.VBCABLE_SYS
            archive = work / 'audio/VBCABLE_Driver_Pack46.zip'
            data = b'parser-only readback payload'
            digest = sha256(data).hexdigest()
            paths = [archive, package / 'readme.txt', package / probe.VBCABLE_SYS, tool, driver]
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            audio = dict(work_directory=str(work), signtool=dict(path=str(tool)),
                         installed_driver=dict(path=str(driver), system_root=str(system)))
            with patch.multiple(probe, VBCABLE_BYTES=len(data), VBCABLE_SHA256=digest,
                                VBCABLE_SIGNTOOL_BYTES=len(data), VBCABLE_SIGNTOOL_SHA256=digest,
                                VBCABLE_PINS={'readme.txt': (len(data), digest),
                                              probe.VBCABLE_SYS: (len(data), digest)}):
                probe.validate_vbcable_files(audio, root, pf, system)
                for path in paths:
                    path.write_bytes(b'X' * len(data))
                    try:
                        with self.subTest(path=path.name), self.assertRaises(AssertionError):
                            probe.validate_vbcable_files(audio, root, pf, system)
                    finally:
                        path.write_bytes(data)
                probe.validate_vbcable_files(audio, root, pf, system)


class NativeReaderCheckpointTests(unittest.TestCase):
    def fixture(self, *, queued=True, exact=True, pump_seconds=10):
        source, name = 'Second exact source abcdefghijklmnop.', 'Повна сторінка джерела або текстовий сегмент'
        row = dict(sequence=8, kind='speech', target_pid=17,
                   focus=dict(process_id=17, name=name, role='EDITABLETEXT', states=['READONLY'],
                              value=source, text_info=source if exact else source + 'changed'), text=[source])
        clock, edge_times, observations, report = [0.0], [], [], dict(checks=[])
        class Action:
            reported = False
            def __call__(self):
                if not self.reported:
                    edge_times.append(clock[0])
                    self.reported = len(edge_times) == 8
                return self.reported
        action = Action()
        action.close = Mock()
        pump_calls = []
        def pump(predicate, seconds=10):
            pump_calls.append(seconds)
            while clock[0] < min(seconds, pump_seconds):
                if predicate():
                    return True
                clock[0] += .02
            return False
        namespace = dict(monotonic=lambda: clock[0], read_events=lambda path: [row] if queued else [],
                         events=None, spoken=probe.spoken, own_pid=17, pump=pump,
                         require=probe.require, observations=observations, report=report)
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        node, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == 'checkpoint']
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SCRIPT), 'exec'), namespace)
        def run():
            return namespace['checkpoint']('next page', 7, source, name, source, action)
        return SimpleNamespace(run=run, action=action, times=edge_times, observations=observations,
                               report=report, pump_calls=pump_calls)

    def test_same_focus_page_requires_real_read_edges_then_exact_fresh_speech(self):
        f = self.fixture()
        f.run()
        self.assertEqual(len(f.times), 8)
        self.assertTrue(all(b - a >= .12 for a, b in zip(f.times, f.times[1:])))
        self.assertEqual(f.pump_calls, [10])
        self.assertEqual(f.report['checks'], ['next page'])
        self.assertEqual(f.observations[0]['sequence'], 8)
        f.action.close.assert_called_once_with(suppress_errors=False)

    def test_keyboard_completion_without_genuine_speech_is_not_acceptance(self):
        f = self.fixture(queued=False)
        with self.assertRaisesRegex(AssertionError, 'did not queue'):
            f.run()
        self.assertEqual(f.pump_calls, [10])
        self.assertEqual(f.report['checks'], [])
        self.assertEqual(f.observations, [])
        f.action.close.assert_called_once_with(suppress_errors=True)

    def test_wrong_native_source_stays_failed_after_successful_keyboard_reading(self):
        f = self.fixture(exact=False)
        with self.assertRaisesRegex(AssertionError, 'did not queue'):
            f.run()
        self.assertEqual(f.report['checks'], [])
        f.action.close.assert_called_once_with(suppress_errors=True)

    def test_gesture_and_speech_share_one_checkpoint_budget(self):
        f = self.fixture(pump_seconds=.5)
        with self.assertRaisesRegex(AssertionError, 'did not queue'):
            f.run()
        self.assertLess(len(f.times), 8)
        self.assertEqual(f.pump_calls, [10])
        f.action.close.assert_called_once_with(suppress_errors=True)

    def test_successful_speech_does_not_hide_failed_owned_key_cleanup(self):
        f = self.fixture()
        primary = RuntimeError('owned release failure')
        f.action.close.side_effect = primary
        with self.assertRaises(RuntimeError) as caught:
            f.run()
        self.assertIs(caught.exception, primary)
        f.action.close.assert_called_once_with(suppress_errors=False)


def initial_previous_button_name():
    """Execute the receiving branch's actual registered-button creation."""
    path = SCRIPT.parents[1] / 'src/carr_library/ui/reading_desk.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls, = [node for node in tree.body if isinstance(node, ast.ClassDef)
            and node.name == 'ReadingDialog']
    create, = [node for node in cls.body if isinstance(node, ast.FunctionDef)
               and node.name == '_button']
    call, = [node for node in ast.walk(cls) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Attribute) and node.func.attr == '_button'
             and any(kw.arg == 'command_id' and isinstance(kw.value, ast.Constant)
                     and kw.value.value == 'reader.previous' for kw in node.keywords)]
    label = ast.literal_eval(call.args[1])
    state = SimpleNamespace(name=None)
    button = SimpleNamespace(SetName=lambda name: setattr(state, 'name', name),
                             Bind=Mock())
    factory = Mock(return_value=button)
    owner = SimpleNamespace(wx=SimpleNamespace(Button=factory, EVT_BUTTON=1, ALL=2),
                            dialog=object(), buttons=[], command_buttons={},
                            _tr=Mock(side_effect=AssertionError('Registered buttons use canonical labels.')))
    namespace = {}
    exec(compile(ast.Module(body=[create], type_ignores=[]), str(path), 'exec'), namespace)
    handler = Mock()
    assert namespace['_button'](owner, SimpleNamespace(Add=Mock()), label, handler,
                                command_id='reader.previous') is button
    assert owner.command_buttons['reader.previous'] == (button, handler)
    factory.assert_called_once_with(owner.dialog, label=label)
    return state.name


class RefreshedReaderNavigationNameTests(unittest.TestCase):
    def test_native_previous_oracle_matches_actual_keyboard_adapter_refresh(self):
        from carr_library.ui.builtin_keyboard_commands import builtin_commands
        from carr_library.ui.command_registry import CommandRegistry
        from carr_library.ui.keyboard_labels import command_label, interface_language

        frame = SimpleNamespace(ui_language='uk')
        original = initial_previous_button_name()
        button_state = SimpleNamespace(name=original, label=original)
        button = SimpleNamespace(GetName=lambda: button_state.name,
            SetName=lambda name: setattr(button_state, 'name', name),
            SetLabel=lambda label: setattr(button_state, 'label', label))
        reader = SimpleNamespace(closed=False, command_buttons={'reader.previous': (button, Mock())},
                                 dialog=SimpleNamespace(SetAcceleratorTable=Mock()))
        adapter = SimpleNamespace(reader=reader, _disposed=False, _button_captions={}, _ids={})
        adapter.manager = SimpleNamespace(frame=frame, registry=CommandRegistry(builtin_commands()),
                                          shortcut=lambda identity: '')
        # Execute the exact production refresh body and real label functions;
        # the unrelated persisted-keymap/FileLock dependency is not needed to
        # exercise this native caption transformation.
        shortcut_source = SCRIPT.parents[1] / 'src/carr_library/ui/reading_shortcuts.py'
        shortcut_tree = ast.parse(shortcut_source.read_text(encoding='utf-8'))
        cls, = [node for node in shortcut_tree.body if isinstance(node, ast.ClassDef)
                and node.name == 'ReaderKeyboardAdapter']
        refresh, = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'refresh']
        namespace = dict(command_label=command_label, interface_language=interface_language,
                         accelerator_tuple=Mock(side_effect=AssertionError('No shortcut is assigned.')))
        exec(compile(ast.Module(body=[refresh], type_ignores=[]), str(shortcut_source), 'exec'), namespace)
        with patch.dict('sys.modules', wx=SimpleNamespace(AcceleratorTable=tuple)):
            namespace['refresh'](adapter)
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        assignment, = [node for node in ast.walk(tree) if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == 'previous_name'
                               for target in node.targets)]
        self.assertNotEqual(button_state.name, original)
        self.assertEqual(button_state.name, 'Попередня позиція джерела')
        self.assertEqual(ast.literal_eval(assignment.value), button_state.name)
        self.assertEqual(button_state.label, button_state.name)
        reader.dialog.SetAcceleratorTable.assert_called_once_with(())


class NativeNavigationCaptionTests(unittest.TestCase):
    def oracle(self):
        tree = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        exercise = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == 'exercise_reader')
        assignments = [node for node in exercise.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name)
                               and target.id in ('previous_name', 'previous_native_name')
                               for target in node.targets)]
        namespace = {}
        exec(compile(ast.Module(body=assignments, type_ignores=[]), str(SCRIPT), 'exec'), namespace)
        call, = [node for node in ast.walk(exercise) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == 'checkpoint'
                 and node.args and isinstance(node.args[0], ast.Constant)
                 and node.args[0].value == 'Tab reaches an announced native navigation button']
        value = lambda index: eval(compile(ast.Expression(call.args[index]), str(SCRIPT), 'eval'), namespace)
        scenario = next(node for node in ast.walk(exercise)
                        if isinstance(node, ast.FunctionDef) and node.name == 'scenario')
        return SimpleNamespace(text=value(2), name=value(3), namespace=namespace, scenario=scenario)

    @staticmethod
    def native_row():
        # Authored parser fixture matching the observed native BUTTON shape;
        # it is not evidence that a screen reader or audio ran in this test.
        return dict(sequence=8, kind='speech', target_pid=17,
            focus=dict(process_id=17, hwnd=101, role='BUTTON', states=['FOCUSABLE', 'FOCUSED'],
                       name='Попередня позиція джерела (Ctrl+PageUp)'),
            text=['Попередня позиція джерела (Ctrl плюс Page Up)  ', 'button  '])

    def test_native_caption_matches_actual_refresh_with_real_default_shortcut(self):
        from carr_library.ui.builtin_keyboard_commands import builtin_commands
        from carr_library.ui.command_registry import CommandRegistry
        from carr_library.ui.keyboard_labels import command_label, interface_language

        frame = SimpleNamespace(ui_language='uk')
        command = next(item for item in builtin_commands() if item.command_id == 'reader.previous')
        registry = CommandRegistry((command,))
        state = SimpleNamespace(name=initial_previous_button_name(), label=None)
        button = SimpleNamespace(GetName=lambda: state.name,
            SetName=lambda name: setattr(state, 'name', name),
            SetLabel=lambda label: setattr(state, 'label', label))
        dialog = SimpleNamespace(SetAcceleratorTable=Mock())
        adapter = SimpleNamespace(_disposed=False, _button_captions={}, _ids={'reader.previous': 901},
            reader=SimpleNamespace(closed=False, command_buttons={'reader.previous': (button, Mock())},
                                   dialog=dialog),
            manager=SimpleNamespace(frame=frame, registry=registry,
                                    shortcut=lambda identity: registry.shortcut(identity, {})))
        path = SCRIPT.parents[1] / 'src/carr_library/ui/reading_shortcuts.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        cls = next(node for node in tree.body
                   if isinstance(node, ast.ClassDef) and node.name == 'ReaderKeyboardAdapter')
        refresh = next(node for node in cls.body
                       if isinstance(node, ast.FunctionDef) and node.name == 'refresh')
        accelerator = Mock(return_value=(1, 2, 901))
        namespace = dict(command_label=command_label, interface_language=interface_language,
                         accelerator_tuple=accelerator)
        exec(compile(ast.Module(body=[refresh], type_ignores=[]), str(path), 'exec'), namespace)
        with patch.dict('sys.modules', wx=SimpleNamespace(AcceleratorTable=tuple)):
            namespace['refresh'](adapter)
        self.assertEqual(registry.shortcut('reader.previous', {}), 'Ctrl+PageUp')
        self.assertEqual(state.name, 'Попередня позиція джерела')
        self.assertEqual(state.label, 'Попередня позиція джерела (Ctrl+PageUp)')
        self.assertNotEqual(state.name, state.label)
        expectation = self.oracle()
        self.assertEqual(expectation.text, state.name)
        self.assertEqual(expectation.name, state.label)
        accelerator.assert_called_once_with('Ctrl+PageUp', 901)
        dialog.SetAcceleratorTable.assert_called_once_with(((1, 2, 901),))

    def test_native_caption_match_keeps_exact_name_owner_freshness_and_real_speech(self):
        expectation = self.oracle()
        row = self.native_row()
        find = lambda candidate: probe.spoken([candidate], 7, 17,
                                               text=expectation.text, name=expectation.name)
        self.assertIs(find(row), row)
        wrong = []
        for name in ('Попередня позиція джерела',
                     'Попередня позиція джерела (Ctrl+PageDown)',
                     'Наступна позиція джерела (Ctrl+PageDown)'):
            candidate = deepcopy(row)
            candidate['focus']['name'] = name
            wrong.append(candidate)
        wrong.extend(({**row, 'kind': 'focus'}, {**row, 'sequence': 7},
                      {**row, 'target_pid': 18}, {**row, 'text': ['Наступна позиція джерела']}))
        foreign = deepcopy(row)
        foreign['focus']['process_id'] = 18
        wrong.append(foreign)
        for candidate in wrong:
            with self.subTest(candidate=candidate):
                self.assertIsNone(find(candidate))

    def test_actual_tab_section_still_requires_the_previous_native_control(self):
        expectation = self.oracle()
        statements = expectation.scenario.body[0].body
        start, = [index for index, node in enumerate(statements)
                  if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                  and isinstance(node.value.func, ast.Name) and node.value.func.id == 'press'
                  and len(node.value.args) == 1 and isinstance(node.value.args[0], ast.Attribute)
                  and node.value.args[0].attr == 'WXK_TAB']
        block = ast.Module(body=statements[start:start + 3], type_ignores=[])
        button, foreign = object(), object()
        focused = [button]
        press = Mock()
        row = self.native_row()
        def checkpoint(label, after, text, name):
            probe.require(probe.spoken([row], after, 17, text=text, name=name) is row,
                          'The exact queued native speech is absent.')
        namespace = dict(expectation.namespace, before=7, press=press, checkpoint=checkpoint,
            require=probe.require, reader=SimpleNamespace(command_buttons={'reader.previous': (button, None)}),
            wx=SimpleNamespace(WXK_TAB=9, Window=SimpleNamespace(FindFocus=lambda: focused[0])))
        exec(compile(block, str(SCRIPT), 'exec'), namespace)
        press.assert_called_once_with(9)
        focused[0] = foreign
        with self.assertRaisesRegex(AssertionError, 'expected production navigation button'):
            exec(compile(block, str(SCRIPT), 'exec'), namespace)


if __name__ == '__main__':
    unittest.main()


class ReceivingReaderCaptionTests(unittest.TestCase):
    def test_exact_native_oracle_names_match_receiving_translation_table(self):
        """Keep the independent literal oracle aligned with the actual receiver."""
        path = SCRIPT.parents[1] / 'src/carr_library/ui/reading_desk.py'
        module = ast.parse(path.read_text(encoding='utf-8'))
        mapping = next(ast.literal_eval(n.value) for n in module.body
                       if isinstance(n, ast.Assign) and any(
                           isinstance(t, ast.Name) and t.id == '_READING_UK' for t in n.targets))
        oracle = ast.parse(SCRIPT.read_text(encoding='utf-8'))
        names = {n.targets[0].id: ast.literal_eval(n.value)
                 for n in ast.walk(oracle) if isinstance(n, ast.Assign)
                 and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                 and n.targets[0].id in ('source_name', 'location_name')
                 and isinstance(n.value, ast.Constant)}
        self.assertEqual(names, {
            'source_name': mapping['Full source page or text segment'],
            'location_name': mapping['Current source location and verification status'],
        })
