"""Six stdlib receiver oracles; no product/model/native execution."""
from copy import deepcopy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('tg_receiver_under_test',
    ROOT / 'scripts/qualify_res09_translategemma_receiver.py')
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


def raw_log(manifest, phase, ending='\n'):
    return ''.join('PASS: ' + path + ': junit_passed=' + str(manifest['exact_new_cases'][path])
                   + ', failed=0, skipped=0, pytest_exit=0, elapsed_seconds=0.125' + ending
                   for path in manifest['groups'][phase]).encode('utf-8')


def completed_sources(folder, manifest):
    identity = {'synthetic_identity': 'receiver fixture only'}
    for phase in ('identity', 'common', 'loopback'):
        record = {'phase': phase, 'status': 'PASS',
                  'identity_before': identity, 'identity_after': identity}
        if phase != 'identity':
            raw = raw_log(manifest, phase)
            (folder / (phase + '.log')).write_bytes(raw)
            record.update(exit_code=0, log={'path': phase + '.log', 'bytes': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest()},
                module_results=subject.verdicts(raw, manifest['groups'][phase], manifest))
        (folder / (phase + '.json')).write_text(json.dumps(record), encoding='utf-8')
    return {'identity_before': identity}


def native_fixture():
    lock = {'model': {'fixed_fixture': True}, 'sampling': {'temperature': 0},
            'prompt': {'protocol': 'inert-fixture'}}
    qualification = {'schema': 'res09-translategemma-source-qualification/1',
        'status': 'SOURCE_NATIVE_PROTOCOL_PASS', 'native_protocol': 'PASS',
        'quality_acceptance': 'NOT_ACCEPTED', 'linguistic_quality': 'NOT_REVIEWED',
        'source': dict(commit=subject.PRODUCT, tree=subject.PRODUCT_TREE, clean=True,
                       application_installed=False, application_source_tree=subject.SOURCE_TREE,
                       base_product='a47715fdd645d960645a41a028cae1768c399e30'),
        'model': lock['model'], 'sampling': lock['sampling'], 'prompt': lock['prompt'],
        'retained_inputs_reverified_after_family_settlement': True,
        'original_pair_frames': dict(frozen64=64, previous16=16, fresh16=16),
        'frozen_cases': 64, 'previous_cases': 16, 'fresh_cases': 16,
        'server_process': {'pid': 41, 'owned_family_settled': True},
        'probe_process': {'pid': 42, 'owned_family_settled': True, 'status': 'PASS', 'returncode': 0}}
    rows = []
    for direction in ('en-uk', 'uk-en'):
        for prefix, count in (('Q', 32), ('H', 8), ('T', 8)):
            for i in range(1, count + 1):
                rows.append({'direction': direction, 'id': prefix + str(i).zfill(3),
                    'source': 'public fixture', 'derivative': 'synthetic output',
                    'source_sha256': hashlib.sha256(b'public fixture').hexdigest(),
                    'derivative_sha256': hashlib.sha256(b'synthetic output').hexdigest(),
                    'response_admitted': True, 'quality_acceptance': 'NOT_ACCEPTED'})
    probe = {'status': 'NATIVE_PROTOCOL_PASS', 'source_commit': subject.PRODUCT,
             'quality_acceptance': 'NOT_ACCEPTED', 'cases': rows}
    files = {'fixture.json': {'bytes': 2, 'sha256': hashlib.sha256(b'{}').hexdigest()}}
    return qualification, {'qualification': qualification, 'files': files}, files, probe, lock


class ReceiverOracles(unittest.TestCase):
    def test_exact_manifest_pins_four_complete_modules_and_35_cases(self):
        manifest, _ = subject.inventory()
        self.assertEqual(sum(manifest['exact_new_cases'].values()), 35)
        self.assertEqual(len(sum(manifest['groups'].values(), [])), 4)
        with TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'cases.json'
            for field in ('commit', 'tree', 'source_tree', 'ci_check_blob'):
                changed = deepcopy(manifest)
                changed['product'][field] = '0' * 40
                path.write_text(json.dumps(changed), encoding='utf-8')
                with patch.object(subject, 'MANIFEST', path), self.assertRaises(AssertionError):
                    subject.inventory()

    def test_original_lf_crlf_verdicts_require_every_case_without_skip(self):
        manifest, _ = subject.inventory()
        modules = manifest['groups']['common']
        for ending in ('\n', '\r\n'):
            self.assertEqual(sum(row['passed'] for row in
                             subject.verdicts(raw_log(manifest, 'common', ending), modules, manifest)), 28)
        raw = raw_log(manifest, 'common')
        for changed in (raw + raw.splitlines(keepends=True)[0], raw.splitlines(keepends=True)[0],
                        raw.replace(b'junit_passed=12', b'junit_passed=11'),
                        raw.replace(b'skipped=0', b'skipped=1', 1),
                        raw.replace(b'pytest_exit=0', b'pytest_exit=1', 1),
                        raw.replace(b'elapsed_seconds=0.125', b'elapsed_seconds=nan', 1)):
            with self.subTest(prefix=changed[:80]), self.assertRaises(AssertionError):
                subject.verdicts(changed, modules, manifest)

    def test_finalization_rereads_logs_and_identity_instead_of_summary_pass(self):
        manifest, _ = subject.inventory()
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            report = completed_sources(folder, manifest)
            subject.finalize(folder, manifest, report)
            self.assertEqual(report['totals'], {'modules': 4, 'passed': 35, 'failed': 0, 'skipped': 0})
            path = folder / 'common.log'
            original = path.read_bytes()
            path.write_bytes(original + b'changed after execution')
            with self.assertRaises(AssertionError):
                subject.finalize(folder, manifest, report)
            path.write_bytes(original)
            record = json.loads((folder / 'loopback.json').read_bytes())
            record['identity_after'] = {'wrong': True}
            (folder / 'loopback.json').write_text(json.dumps(record), encoding='utf-8')
            with self.assertRaises(AssertionError):
                subject.finalize(folder, manifest, report)

    def test_direct_native_selection_cannot_bypass_missing_source_receipts(self):
        manifest, _ = subject.inventory()
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            with patch.object(subject, 'runtime') as runtime:
                with self.assertRaises(FileNotFoundError):
                    subject.run_native(folder / 'not-product', folder, folder / 'native',
                                       manifest, {'identity_before': {}})
            runtime.assert_not_called()
            self.assertFalse((folder / 'native').exists())

    def test_native_requires_both_settled_owners_exact_pins_and_original_files(self):
        values = native_fixture()
        subject.native_contract(*values)
        changes = [
            lambda v: v[0]['server_process'].update(owned_family_settled=False),
            lambda v: v[0]['probe_process'].update(pid=True),
            lambda v: v[0]['probe_process'].update(returncode=1),
            lambda v: v[0]['source'].update(commit='0' * 40),
            lambda v: v[0].update(model={'other_family': True}),
            lambda v: v[0].update(retained_inputs_reverified_after_family_settlement=False),
            lambda v: v[1].update(files={}),
        ]
        for change in changes:
            candidate = deepcopy(values)
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(AssertionError):
                subject.native_contract(*candidate)

    def test_native_cannot_drop_case_hide_refusal_or_promote_linguistic_quality(self):
        changes = [
            lambda v: v[3]['cases'].pop(),
            lambda v: v[3]['cases'].__setitem__(0, deepcopy(v[3]['cases'][1])),
            lambda v: v[3]['cases'][0].update(response_admitted=False),
            lambda v: v[3]['cases'][0].update(derivative_sha256='0' * 64),
            lambda v: v[3]['cases'][0].update(quality_acceptance='PASS'),
            lambda v: v[0].update(linguistic_quality='PASS'),
            lambda v: v[0].update(quality_acceptance='ACCEPTED'),
        ]
        for change in changes:
            candidate = deepcopy(native_fixture())
            change(candidate)
            with self.subTest(change=repr(change)), self.assertRaises(AssertionError):
                subject.native_contract(*candidate)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReceiverOracles)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun != 6 or result.skipped or not result.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps({'status': 'PASS', 'scope': 'synthetic receiver contracts only',
                      'tests': 6, 'failures': 0, 'skips': 0}))
