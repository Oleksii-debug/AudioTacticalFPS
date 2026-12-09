"""Receipt and complete-byte boundaries for the data-only NVDA preparation.

Synthetic parser fixtures do not qualify native NVDA, speech or audio. The
separate Windows acceptance still starts the actual pinned screen reader.
"""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fixtures = load('nvda_distribution_fixture', ROOT / 'tests/ui/test_nvda_acceptance_evidence.py')
probe = load('nvda_distribution_admission', ROOT / 'scripts/windows_nvda_reader_smoke.py')
helper = load('nvda_distribution_helper', ROOT / 'scripts/prepare_nvda_portable.py')


class DistributionAdmissionTests(unittest.TestCase):
    def receipt(self):
        receipt = fixtures.RuntimePinTests().receipt()
        receipt.update(source_commit='1' * 40, preparation='pinned_distribution_portable_copy',
                       executable_sha256=probe.PORTABLE_COPY_PIN['executable_sha256'])
        receipt['portable_preparation'] = dict(
            schema=1, status='PREPARED', preparation=receipt['preparation'],
            version=probe.VERSION, installer_sha256=probe.ASSET_SHA256,
            installer_bytes=probe.ASSET_BYTES, source_commit=receipt['source_commit'],
            executable=receipt['executable'], owned_family='SETTLED', temporary_stage='REMOVED',
            nvda_started=False, runtime_acceptance='NOT_RUN', receipt_bytes=254000,
            receipt_sha256='e' * 64, **probe.PORTABLE_COPY_PIN,
            extractor={r'C:\Program Files\7-Zip\7z.exe': dict(bytes=12345, sha256='a' * 64),
                       r'C:\Program Files\7-Zip\7z.dll': dict(bytes=54321, sha256='b' * 64)})
        return receipt

    def test_exact_data_only_receipt_preserves_existing_audio_acceptance(self):
        probe.validate_runtime_receipt(self.receipt())
        probe.validate_runtime_receipt(fixtures.RuntimePinTests().receipt())

    def test_pins_agree_with_the_independently_reviewed_official_payload(self):
        pin = json.loads((ROOT / 'scripts/nvda-runtime.json').read_text(encoding='utf-8'))
        self.assertEqual(pin['portable_copy'], probe.PORTABLE_COPY_PIN)
        self.assertEqual(pin['portable_copy'], helper.PORTABLE_PIN)
        self.assertEqual(pin['portable_copy']['files'], 1878)
        self.assertEqual(pin['portable_copy']['total_bytes'], 341143584)
        self.assertEqual(pin['portable_copy']['manifest_sha256'],
                         '036a3e4ad11513ee64f347d4d3e4bcd8f21ef7783838f4bec0dfd5130eb9130f')

    def test_changed_release_manifest_and_alias_are_refused(self):
        changes = dict(schema=True, status='PASS', version='latest',
                       preparation='official_create_portable_silent',
                       installer_sha256='0' * 64, installer_bytes=True,
                       files=1877, total_bytes=341143583, manifest_sha256='0' * 64,
                       executable_sha256='0' * 64, alias_source='nvda_uiAccess.exe',
                       upstream_commit='0' * 40)
        for field, value in changes.items():
            with self.subTest(field=field), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['portable_preparation'][field] = value
                probe.validate_runtime_receipt(receipt)

    def test_cleanup_and_no_start_evidence_cannot_be_replaced_with_success(self):
        changes = dict(owned_family='RUNNING', temporary_stage='RETAINED', nvda_started=True,
                       runtime_acceptance='PASS')
        for field, value in changes.items():
            with self.subTest(field=field), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['portable_preparation'][field] = value
                probe.validate_runtime_receipt(receipt)
        receipt = self.receipt()
        receipt['portable_preparation']['nvda_started'] = 0
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)

    def test_every_preparation_field_is_required_and_unknown_fields_are_rejected(self):
        for field in self.receipt()['portable_preparation']:
            with self.subTest(missing=field), self.assertRaises(AssertionError):
                receipt = self.receipt()
                del receipt['portable_preparation'][field]
                probe.validate_runtime_receipt(receipt)
        receipt = self.receipt()
        receipt['portable_preparation']['skip_complete_manifest'] = True
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)

    def test_source_and_executable_identity_cannot_be_relabelled(self):
        for field, value in (('source_commit', '2' * 40), ('source_commit', None),
                             ('executable', r'C:\runner\temp\other\nvda.exe')):
            with self.subTest(field=field, value=value), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['portable_preparation'][field] = value
                probe.validate_runtime_receipt(receipt)
        for value in (None, 'latest', 'A' * 40, True):
            receipt = self.receipt()
            receipt['source_commit'] = receipt['portable_preparation']['source_commit'] = value
            with self.subTest(source=value), self.assertRaises(AssertionError):
                probe.validate_runtime_receipt(receipt)

    def test_original_complete_receipt_identity_is_bounded_and_typed(self):
        for field, value in (('receipt_bytes', True), ('receipt_bytes', 0),
                             ('receipt_bytes', 4 * 1024**2 + 1), ('receipt_sha256', 'e' * 63),
                             ('receipt_sha256', None)):
            with self.subTest(field=field, value=value), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['portable_preparation'][field] = value
                probe.validate_runtime_receipt(receipt)

    def test_extractor_requires_a_complete_bounded_local_installation(self):
        original = self.receipt()['portable_preparation']['extractor']
        bad = (None, {}, {next(iter(original)): next(iter(original.values()))},
               {r'C:\Program Files\7-Zip\7z.exe': original[next(iter(original))],
                r'C:\Other\7-Zip\7z.dll': dict(bytes=1, sha256='b' * 64)},
               {r'\\server\7-Zip\7z.exe': dict(bytes=1, sha256='a' * 64),
                r'\\server\7-Zip\7z.dll': dict(bytes=1, sha256='b' * 64)})
        for value in bad:
            with self.subTest(value=value), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['portable_preparation']['extractor'] = value
                probe.validate_runtime_receipt(receipt)
        for field, value in (('bytes', True), ('bytes', 0), ('bytes', 512 * 1024**2 + 1),
                             ('sha256', 'A' * 64), ('sha256', None), ('unreviewed', True)):
            with self.subTest(field=field, value=value), self.assertRaises(AssertionError):
                receipt = self.receipt()
                next(iter(receipt['portable_preparation']['extractor'].values()))[field] = value
                probe.validate_runtime_receipt(receipt)

    def test_data_only_route_never_bypasses_native_audio_and_run_ownership(self):
        for field, value in (('initial_state', 'PRESENT'), ('run_id', 'other'),
                             ('signing_policy', 'DISABLED'), ('device_status', [])):
            with self.subTest(field=field), self.assertRaises(AssertionError):
                receipt = self.receipt()
                receipt['audio_endpoint'][field] = value
                probe.validate_runtime_receipt(receipt)
        receipt = self.receipt()
        receipt['audio_endpoint']['signatures'][0]['status'] = 'NotSigned'
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)

    def test_legacy_label_cannot_hide_a_new_preparation_proof(self):
        receipt = self.receipt()
        receipt['preparation'] = 'official_create_portable_silent'
        with self.assertRaises(AssertionError):
            probe.validate_runtime_receipt(receipt)

    def test_complete_payload_verifier_runs_before_admission_and_refuses_changes(self):
        receipt = self.receipt()
        executable = Path('/synthetic-owned-runtime/portable/nvda.exe')
        verified = Mock(return_value=[dict(path='parser-only-fixture')])
        identity = {key: probe.PORTABLE_COPY_PIN[key]
                    for key in ('files', 'total_bytes', 'manifest_sha256')}
        module = SimpleNamespace(__file__=str(ROOT / 'scripts/prepare_nvda_portable.py'),
                                 PORTABLE_PIN=deepcopy(probe.PORTABLE_COPY_PIN),
                                 reviewed_tree_manifest=verified,
                                 _manifest_identity=Mock(return_value=identity))
        spec = SimpleNamespace(loader=SimpleNamespace(exec_module=Mock()))
        with patch.object(probe.importlib.util, 'spec_from_file_location', return_value=spec), \
             patch.object(probe.importlib.util, 'module_from_spec', return_value=module), \
             patch.dict(probe.os.environ, {'ProgramFiles': r'C:\Program Files'}):
            probe.validate_distribution_files(receipt, executable, receipt['source_commit'])
            verified.assert_called_once_with(executable.parent)
            verified.side_effect = RuntimeError('complete pinned payload changed')
            with self.assertRaisesRegex(RuntimeError, 'complete pinned payload changed'):
                probe.validate_distribution_files(receipt, executable, receipt['source_commit'])

    def test_wrong_source_and_host_extractor_root_are_not_admitted(self):
        receipt = self.receipt()
        with self.assertRaisesRegex(AssertionError, 'different source'):
            probe.validate_distribution_files(receipt, Path('/unused/nvda.exe'), '2' * 40)
        identity = {key: probe.PORTABLE_COPY_PIN[key]
                    for key in ('files', 'total_bytes', 'manifest_sha256')}
        module = SimpleNamespace(__file__=str(ROOT / 'scripts/prepare_nvda_portable.py'),
                                 PORTABLE_PIN=deepcopy(probe.PORTABLE_COPY_PIN),
                                 reviewed_tree_manifest=Mock(return_value=[]),
                                 _manifest_identity=Mock(return_value=identity))
        spec = SimpleNamespace(loader=SimpleNamespace(exec_module=Mock()))
        with patch.object(probe.importlib.util, 'spec_from_file_location', return_value=spec), \
             patch.object(probe.importlib.util, 'module_from_spec', return_value=module), \
             patch.dict(probe.os.environ, {'ProgramFiles': r'C:\Actual programs'}), \
             self.assertRaisesRegex(AssertionError, 'actual host ProgramFiles'):
            probe.validate_distribution_files(receipt, Path('/unused/nvda.exe'), receipt['source_commit'])


if __name__ == '__main__':
    unittest.main()
