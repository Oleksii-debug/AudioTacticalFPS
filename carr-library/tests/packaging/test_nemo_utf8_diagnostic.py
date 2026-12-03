"""Portable diagnostic-controller boundaries; no native process or asset acquisition."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[2] / 'scripts/qualify_nemo_utf8_source.py'
SPEC = importlib.util.spec_from_file_location('nemo_utf8_diagnostic_contract', PATH)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def full_log():
    return ''.join(
        f'PASS: {suite}: junit_passed={probe.FIXED_COUNTS.get(suite, 1)}, failed=0, '
        'skipped=0, pytest_exit=0, elapsed_seconds=1.00\n'
        for suite in probe.SUITES).encode('utf-8')


class DiagnosticContracts(unittest.TestCase):
    def test_complete_full_module_verdict_accepts_lf_crlf_and_refuses_false_success(self):
        raw = full_log()
        first = probe.parse_contracts(raw, 0)
        self.assertEqual(len(first), len(probe.SUITES))
        self.assertEqual(probe.parse_contracts(raw.replace(b'\n', b'\r\n'), 0), first)
        lines = raw.splitlines(keepends=True)
        invalid = (b''.join(lines[:-1]), raw + lines[0],
                   raw.replace(b'failed=0', b'failed=1', 1),
                   raw.replace(b'skipped=0', b'skipped=1', 1),
                   raw.replace(b'junit_passed=18', b'junit_passed=17', 1),
                   raw.replace(b'PASS:', b'FAIL:', 1),
                   raw.replace(probe.SUITES[0].encode(), b'tests/foreign.py', 1))
        for changed in invalid:
            with self.subTest(raw=changed[:80]), self.assertRaises(ValueError):
                probe.parse_contracts(changed, 0)
        with self.assertRaises(ValueError):
            probe.parse_contracts(raw, 1)

    def test_source_receipt_requires_the_actual_bound_original_log_and_exact_source(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            raw = full_log()
            (root / 'source-stdout.log').write_bytes(raw)
            context = SimpleNamespace(initial={'fixed': 'source and control'})
            rows = probe.parse_contracts(raw, 0)
            value = dict(schema=1, kind='nemo-utf8-source-contracts', status='PASS',
                identity_before=context.initial, source_after=dict(identity=context.initial),
                suites=list(probe.SUITES), application_build_install='NOT_RUN', native_inference='NOT_RUN',
                process=dict(exit_code=0, owned_family_settled=True,
                    stdout=dict(path='source-stdout.log', bytes=len(raw), sha256=sha256(raw).hexdigest())),
                modules=rows, passed=sum(r['passed'] for r in rows))
            path = root / 'source-report.json'
            def put(row):
                path.write_text(json.dumps(row), encoding='utf-8')
            put(value)
            self.assertEqual(probe.admit_source_report(path, context)['sha256'],
                             sha256(path.read_bytes()).hexdigest())
            for key, changed in (('identity_before', {}), ('status', 'FAIL'),
                                 ('passed', 1), ('modules', rows[:-1])):
                bad = deepcopy(value)
                bad[key] = changed
                put(bad)
                with self.subTest(key=key), self.assertRaises(ValueError):
                    probe.admit_source_report(path, context)
            put(value)
            (root / 'source-stdout.log').write_bytes(raw + b'changed')
            with self.assertRaises(ValueError):
                probe.admit_source_report(path, context)

    def test_authenticode_must_be_exact_independent_unsigned_observation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'Українська-😀.exe'
            row = dict(path=str(path), status='NotSigned', signer_present=False,
                       timestamp_present=False, signature_type='None')
            self.assertEqual(probe.signature_status(row, path), row)
            for key, value in (('status', 'Valid'), ('status', 'UnknownError'),
                               ('signer_present', 0), ('timestamp_present', 0),
                               ('path', str(path.with_name('other.exe')))):
                changed = {**row, key: value}
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    probe.signature_status(changed, path)
            with self.assertRaises(ValueError):
                probe.signature_status({**row, 'caller_certified': True}, path)

    def test_only_fixed_native_system_image_allows_hardlinks_and_retains_its_reader(self):
        utility = probe.load_module(PATH.with_name('nemo_utf8_manifest.py'),
                                    '_nemo_system_image_contract')
        context = SimpleNamespace(utility=utility)
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            system = root / 'System32'
            executable = system / 'WindowsPowerShell/v1.0/powershell.exe'
            executable.parent.mkdir(parents=True)
            original = b'inert system-image fixture; never executed'
            executable.write_bytes(original)
            alias = root / 'component-store-image'
            os.link(executable, alias)
            self.assertEqual(executable.stat().st_nlink, 2)
            with self.assertRaisesRegex(ValueError, 'independently owned'):
                probe.plain(executable)  # General independent-input guard is unchanged.
            streams, calls = [], []
            open_reader = utility._open_reader
            def opened(path):
                stream = open_reader(path)
                streams.append(stream)
                return stream
            def command(context, argv, evidence, stem, **options):
                self.assertEqual(argv[0], executable)
                self.assertFalse(streams[-1].closed)
                self.assertEqual(os.fstat(streams[-1].fileno()).st_ino,
                                 executable.stat().st_ino)
                self.assertEqual(options['timeout'], 30)
                self.assertFalse(any(key.upper() == 'PSMODULEPATH'
                                     for key in options['env']))
                self.assertEqual(options['env']['NEMO_PROBE_VALUE'], 'retained explicit value')
                self.assertEqual(options['env']['NEMO_PARENT_VALUE'], 'retained parent value')
                calls.append(argv)
                return SimpleNamespace(returncode=0), {'exit_code': 0}
            parent_values = {key: value for key, value in os.environ.items()
                             if key.upper() != 'PSMODULEPATH'}
            parent_values.update(SystemRoot=str(root / 'foreign'),
                                 PSModulePath=r'C:\Program Files\PowerShell\7\Modules',
                                 NEMO_PARENT_VALUE='retained parent value')
            with patch.object(probe, 'native_system_directory', return_value=system), \
                    patch.object(utility, '_open_reader', side_effect=opened), \
                    patch.object(probe, 'run_record', side_effect=command), \
                    patch.dict(os.environ, parent_values, clear=True):
                parent_environment = dict(os.environ)
                result, receipt = probe.powershell(context, 'inert script',
                    {'pSmOdUlEpAtH': r'C:\explicit\PowerShell7\Modules',
                     'NEMO_PROBE_VALUE': 'retained explicit value'}, root, 'system-ok')
                self.assertEqual(dict(os.environ), parent_environment)
            self.assertEqual(len(calls), 1)
            self.assertTrue(streams[-1].closed)
            row = receipt['system_executable']
            self.assertEqual(row['authority'], 'GetSystemDirectoryW')
            self.assertEqual(row['status'], 'PASS')
            self.assertEqual(row['observed_before']['links'], 2)
            self.assertFalse(row['observed_before']['general_owned_input_admissible'])
            self.assertEqual(row['file_before'], row['file_after'])
            self.assertEqual(row['file_before']['sha256'], sha256(original).hexdigest())
            environment = row['module_search_environment']
            self.assertFalse(environment['passed_to_child'])
            self.assertFalse(environment['parent_environment_changed'])
            self.assertEqual(len(environment['removed']), 2)
            self.assertEqual({entry['value'] for entry in environment['removed']},
                             {r'C:\Program Files\PowerShell\7\Modules',
                              r'C:\explicit\PowerShell7\Modules'})
            for entry in environment['removed']:
                self.assertEqual(entry['name'].upper(), 'PSMODULEPATH')
                raw = entry['value'].encode('utf-8')
                self.assertEqual(entry['bytes'], len(raw))
                self.assertEqual(entry['sha256'], sha256(raw).hexdigest())

            def attempt_change(context, argv, evidence, stem, **options):
                self.assertFalse(streams[-1].closed)
                if os.name == 'nt':
                    # The actual helper opens FILE_SHARE_READ only on Windows.
                    with self.assertRaises(PermissionError):
                        executable.write_bytes(b'changed while the image was held')
                else:
                    executable.write_bytes(b'changed while the image was held')
                return SimpleNamespace(returncode=0), {'exit_code': 0}
            with patch.object(probe, 'native_system_directory', return_value=system), \
                    patch.object(utility, '_open_reader', side_effect=opened), \
                    patch.object(probe, 'run_record', side_effect=attempt_change):
                if os.name == 'nt':
                    _, unchanged = probe.powershell(context, 'inert script', {}, root, 'system-held')
                    self.assertEqual(unchanged['system_executable']['file_before'],
                                     unchanged['system_executable']['file_after'])
                else:
                    with self.assertRaisesRegex(ValueError, 'identity changed'):
                        probe.powershell(context, 'inert script', {}, root, 'system-held')
            self.assertTrue(streams[-1].closed)
            executable.write_bytes(original)

            failure = RuntimeError('original owned command failure')
            class CloseFault:
                def __init__(self, actual):
                    self.actual = actual
                def __getattr__(self, name):
                    return getattr(self.actual, name)
                def close(self):
                    self.actual.close()
                    raise OSError('secondary system reader close')
            raw_stream = open_reader(executable)
            with patch.object(probe, 'native_system_directory', return_value=system), \
                    patch.object(utility, '_open_reader', return_value=CloseFault(raw_stream)), \
                    patch.object(probe, 'run_record', side_effect=failure):
                with self.assertRaises(RuntimeError) as caught:
                    probe.powershell(context, 'inert script', {}, root, 'system-failed')
            self.assertIs(caught.exception, failure)
            self.assertTrue(raw_stream.closed)
            self.assertTrue(any('secondary system reader close' in note
                                for note in failure.__notes__))

            # The special boundary does not admit a directory or oversized file.
            executable.unlink()
            executable.mkdir()
            with patch.object(probe, 'native_system_directory', return_value=system), \
                    patch.object(probe, 'run_record') as run:
                with self.assertRaisesRegex(ValueError, 'ordinary bounded file'):
                    probe.powershell(context, 'inert script', {}, root, 'system-directory')
                run.assert_not_called()
            observed = json.loads((root / 'system-directory-system-executable.json').read_text())
            self.assertFalse(observed['observed_before']['regular'])
            executable.rmdir()
            with executable.open('wb') as stream:
                stream.truncate(16 * 1024**2 + 1)
            with patch.object(probe, 'native_system_directory', return_value=system), \
                    patch.object(probe, 'run_record') as run:
                with self.assertRaisesRegex(ValueError, 'ordinary bounded file'):
                    probe.powershell(context, 'inert script', {}, root, 'system-oversized')
                run.assert_not_called()
            self.assertEqual(alias.read_bytes(), original)

    def test_two_derived_copies_require_equal_actual_bytes_and_exact_original(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            a, b = root / 'a.exe', root / 'b.exe'
            a.write_bytes(b'new inert PE fixture')
            b.write_bytes(a.read_bytes())
            original = dict(path=str(root / 'original.exe'), bytes=12, sha256='a' * 64)
            def record(path):
                return dict(schema=1, kind='nemo-utf8-manifest-copy', status='DERIVED_ONLY',
                    source=original, target=dict(path=str(path), **probe.file_row(path, 1024)),
                    manifest={'fixture': 'exact XML'}, original_pe={'fixture': 'old'},
                    derived_pe={'fixture': 'new'}, preservation='EXACT_NON_RESOURCE_SECTIONS_AND_OTHER_RESOURCES',
                    signature_scope='NO_EMBEDDED_CERTIFICATE_TABLE; EXTERNAL_CATALOG_NOT_INSPECTED',
                    native_execution='NOT_RUN', unicode_model_path='NOT_RUN')
            one, two = record(a), record(b)
            utility = SimpleNamespace(MAX_PE_BYTES=1024)
            result = probe.admit_derivations(original, one, two, a, b, utility)
            self.assertTrue(result['two_independent_copies_equal'])
            for field, changed in (('source', {}), ('status', 'PASS'),
                                   ('manifest', {}), ('derived_pe', {})):
                bad = {**two, field: changed}
                with self.subTest(field=field), self.assertRaises(ValueError):
                    probe.admit_derivations(original, one, bad, a, b, utility)
            b.write_bytes(b'different inert PE')
            with self.assertRaises(ValueError):
                probe.admit_derivations(original, one, two, a, b, utility)

    def test_new_private_manifest_changes_only_the_exact_executable_hash(self):
        original = dict(schema_version=1, engine='nemo-diarization',
            settings=dict(executable='runtime/nemo-speech.exe', model='model.gguf'),
            files={'runtime/nemo-speech.exe': 'a' * 64, 'model.gguf': 'b' * 64})
        before = deepcopy(original)
        revised = probe.updated_manifest(original, 'runtime/nemo-speech.exe', 'a' * 64, 'c' * 64)
        self.assertEqual(original, before)
        self.assertEqual(revised, {**original, 'files': {**original['files'], 'runtime/nemo-speech.exe': 'c' * 64}})
        with self.assertRaises(ValueError):
            probe.updated_manifest(original, 'runtime/nemo-speech.exe', '0' * 64, 'c' * 64)
        with self.assertRaises(ValueError):
            probe.updated_manifest(original, 'other.exe', 'a' * 64, 'c' * 64)

    def test_firewall_unavailable_never_attempts_creation_or_claims_isolation(self):
        state = dict(cleanup_required=False)
        result = SimpleNamespace(returncode=1, stdout=b'', stderr=b'unavailable')
        with patch.object(probe, 'powershell', return_value=(result, {'exit_code': 1})) as run:
            row = probe.firewall_create(None, 'RES07-Native-' + 'a' * 32, Path('/owned.exe'), None, state)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(row['available'])
        self.assertFalse(row['creation_attempted'])
        self.assertFalse(state['cleanup_required'])

    def test_failed_creation_after_observed_absence_retains_exact_cleanup_obligation(self):
        rule = 'RES07-Native-' + 'a' * 32
        result = SimpleNamespace(returncode=0, stdout=json.dumps(dict(absent=True, name=rule)).encode())
        state = dict(cleanup_required=False)
        failure = OSError('native creation interrupted after the real absence observation')
        with patch.object(probe, 'powershell', side_effect=[(result, {}), failure]) as run:
            with self.assertRaises(OSError) as caught:
                probe.firewall_create(None, rule, Path('/owned.exe'), None, state)
        self.assertIs(caught.exception, failure)
        self.assertEqual(run.call_count, 2)
        self.assertTrue(state['cleanup_required'])

    def test_evidence_and_secondary_errors_cannot_forge_native_success(self):
        first = RuntimeError('original native failure')
        second = OSError('secondary cleanup failure')
        self.assertIs(probe.retain(first, second, 'Cleanup'), first)
        self.assertIn('secondary cleanup failure', first.__notes__[0])
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / 'original.log').write_bytes(b'raw exact stderr')
            rows = probe.evidence_inventory(root)
            self.assertEqual(rows['original.log']['sha256'], sha256(b'raw exact stderr').hexdigest())
            (root / 'model.gguf').write_bytes(b'not diagnostic evidence')
            with self.assertRaises(ValueError):
                probe.evidence_inventory(root)


if __name__ == '__main__':
    unittest.main()
