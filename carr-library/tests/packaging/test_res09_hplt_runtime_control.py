"""Portable evidence contracts for the actual-model receiver; no model is loaded."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


control = load('hplt_actual_control_test', 'qualify_res09_hplt_runtime.py')
quality = load('hplt_actual_corpus_test', 'res09_quality_cases.py')
holdout = json.loads((ROOT / 'scripts/res09_hplt_holdout.json').read_text(encoding='utf-8'))['cases']


def pairs():
    expected = control.expected_cases(quality, holdout)
    grouped = {'PUBLIC_QUALITY_PAIR': [], 'PUBLIC_HOLDOUT_PAIR': []}
    lines = []
    for (kind, direction, identity), (source, reference, checklist) in expected.items():
        derivative = 'Synthetic wire fixture: ' + reference
        value = dict(id=identity, direction=direction, source=source, derivative=derivative,
                     reference=reference, checklist=checklist,
                     source_sha256=sha256(source.encode('utf-8')).hexdigest(),
                     derivative_sha256=sha256(derivative.encode('utf-8')).hexdigest(),
                     semantic_review='NOT_RUN', fluency_review='NOT_RUN')
        grouped[kind].append(value)
        # Deliberately retain noncanonical whitespace and Unicode in the actual raw JSON.
        raw = json.dumps(value, ensure_ascii=False, separators=(', ', ': ')).encode('utf-8')
        lines.append(kind.encode('ascii') + b' ' + raw)
    probe = dict(frozen_cases=grouped['PUBLIC_QUALITY_PAIR'],
                 holdout_cases=grouped['PUBLIC_HOLDOUT_PAIR'])
    return expected, probe, lines


class HpltRuntimeEvidenceTests(unittest.TestCase):
    def test_all80_original_json_lines_and_individual_hashes_are_retained(self):
        expected, probe, lines = pairs()
        original = b'Non-pair child diagnostic\r\n' + b'\r\n'.join(lines) + b'\r\n'
        copied, hashes = control.original_pairs(original, probe, expected)
        self.assertEqual(copied, b'\n'.join(lines) + b'\n')
        self.assertEqual(len(hashes), 80)
        self.assertEqual(sum(row['kind'] == 'PUBLIC_QUALITY_PAIR' for row in hashes), 64)
        self.assertEqual(sum(row['kind'] == 'PUBLIC_HOLDOUT_PAIR' for row in hashes), 16)
        for record, line in zip(hashes, lines, strict=True):
            self.assertEqual(record['original_line_sha256'], sha256(line).hexdigest())
            self.assertEqual(record['original_json_sha256'], sha256(line.partition(b' ')[2]).hexdigest())

    def test_missing_duplicate_foreign_and_receipt_disagreement_are_refused(self):
        expected, probe, lines = pairs()
        cases = [lines[:-1], lines + [lines[0]], lines[:-1] + [lines[-1].replace(b'H008', b'H099')]]
        for changed in cases:
            with self.subTest(case=len(changed)), self.assertRaises(ValueError):
                control.original_pairs(b'\n'.join(changed) + b'\n', probe, expected)
        changed = deepcopy(probe)
        changed['frozen_cases'][0]['derivative'] = 'different retained result'
        with self.assertRaises(ValueError):
            control.original_pairs(b'\n'.join(lines) + b'\n', changed, expected)

    def test_source_reference_hash_and_unperformed_review_cannot_change(self):
        expected, probe, lines = pairs()
        for key, replacement in (
            ('source', 'changed source'), ('reference', 'changed reference'),
            ('checklist', 'changed checklist'), ('source_sha256', '0' * 64),
            ('derivative_sha256', '0' * 64), ('semantic_review', 'PASS'),
            ('fluency_review', 'PASS'), ('derivative', '')):
            with self.subTest(field=key):
                changed = deepcopy(probe)
                value = changed['frozen_cases'][0]
                value[key] = replacement
                edited = list(lines)
                edited[0] = b'PUBLIC_QUALITY_PAIR ' + json.dumps(value, ensure_ascii=False).encode('utf-8')
                with self.assertRaises(ValueError):
                    control.original_pairs(b'\n'.join(edited) + b'\n', changed, expected)

    def test_source_gate_requires_actual_raw_verdict_identity_and_settlement(self):
        gate = control.load_gate()
        identity = dict(product={'commit': 'fixture-product'}, control={'commit': 'fixture-control'})
        raw = ''.join(
            'PASS: ' + suite + ': junit_passed=' + str(count) +
            ', failed=0, skipped=0, pytest_exit=0, elapsed_seconds=0.10\r\n'
            for suite, count in gate.SUITES.items()).encode('utf-8')
        result = dict(schema='res09-hplt-source-contracts/1', status='PASS', source_only=True,
                      totals=dict(modules=4, passed=30, failed=0, skipped=0),
                      identity_before=identity, identity_after=identity,
                      raw_stdout=control.row(raw), module_results=gate.verdicts(raw),
                      process=dict(returncode=0, owned_family_settled=True, stdout=control.row(raw)),
                      model_download='NOT_RUN', conversion='NOT_RUN', inference='NOT_RUN',
                      application_build_install='NOT_RUN')
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'source-contracts.stdout.log').write_bytes(raw)
            receipt = folder / 'source-qualification.json'
            receipt.write_text(json.dumps(result), encoding='utf-8')
            observed, digest = control.source_gate(folder, gate, identity)
            self.assertEqual(observed, result)
            self.assertEqual(digest, control.row(receipt.read_bytes()))
            for changed in (
                {**result, 'status': 'FAIL'},
                {**result, 'identity_after': {}},
                {**result, 'totals': dict(modules=4, passed=29, failed=0, skipped=1)},
                {**result, 'process': {**result['process'], 'owned_family_settled': False}},
                {**result, 'model_download': 'COMPLETE'},
            ):
                with self.subTest(change=changed):
                    receipt.write_text(json.dumps(changed), encoding='utf-8')
                    with self.assertRaises(ValueError):
                        control.source_gate(folder, gate, identity)
            receipt.write_text(json.dumps(result), encoding='utf-8')
            (folder / 'source-contracts.stdout.log').write_bytes(raw + b'changed')
            with self.assertRaises(ValueError):
                control.source_gate(folder, gate, identity)

    def test_runtime_result_needs_settled_children_and_never_grants_language_acceptance(self):
        expected, _, _ = pairs()
        source, runtime = {'commit': 'a' * 40}, {'actual': 'synthetic-only'}
        conversion = dict(schema='res09-hplt-conversion/1', status='CONVERSION_COMPLETE',
                          family=control.FAMILY, runtime=runtime, source_lock_sha256='b' * 64,
                          linguistic_quality='NOT_REVIEWED',
                          converted={direction: {} for direction in control.DIRECTIONS})
        raw = json.dumps(conversion).encode('utf-8')
        process = dict(returncode=0, owned_family_settled=True)
        server = dict(status='BOUND', family=control.FAMILY, endpoint='http://127.0.0.1:4242',
                      conversion_sha256=sha256(raw).hexdigest())
        qualification = dict(schema='res09-hplt-source-qualification/1',
            status='SOURCE_RUNTIME_PATH_PASS', source=source, family=control.FAMILY,
            conversion='COMPLETE', application_path='PASS', frozen_cases=64, holdout_cases=16,
            owned_server_family_settled=True, linguistic_quality='NOT_REVIEWED',
            holdout_quality='NOT_REVIEWED', installed_runtime='NOT_RUN',
            conversion_process=process, probe_process=process,
            conversion_sha256=sha256(raw).hexdigest(), server=server)
        probe = dict(schema='res09-hplt-runtime-probe/1', status='APPLICATION_PATH_PASS',
            family=control.FAMILY, source_commit=source['commit'], endpoint=server['endpoint'],
            holdout_sha256=control.HOLDOUT_SHA256, linguistic_quality='NOT_REVIEWED',
            model_identity='NOT_ATTESTED_BY_API')
        options = dict(source=source, runtime=runtime, lock_sha256='b' * 64,
                       conversion_raw=raw, expected=expected)
        control.admit_result(qualification, conversion, probe, **options)
        for changes in (
            {'linguistic_quality': 'PASS'}, {'installed_runtime': 'PASS'},
            {'holdout_pairs': 0, 'holdout_cases': 0},
            {'owned_server_family_settled': False},
            {'probe_process': dict(returncode=0, owned_family_settled=False)},
            {'conversion_sha256': 'c' * 64},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                control.admit_result({**qualification, **changes}, conversion, probe, **options)

    def test_collector_retains_public_exports_and_excludes_weight_trees(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'work'
            work.mkdir()
            export = work / 'probe/frozen-en-uk/export'
            export.mkdir(parents=True)
            (export / 'original.txt').write_text('Exact public source: Архів', encoding='utf-8')
            (export / 'structured-bilingual.html').write_text('<p>Public derivative</p>', encoding='utf-8')
            (work / 'qualification.json').write_text('{"status":"FAIL"}', encoding='utf-8')
            (work / 'assets').mkdir()
            (work / 'assets/en-uk.npz').write_bytes(b'NEVER EXPORT A WEIGHT')
            (work / 'converted/en-uk').mkdir(parents=True)
            (work / 'converted/en-uk/model.bin').write_bytes(b'NEVER EXPORT A CONVERSION')
            copied = root / 'evidence'
            rows = control.collect(work, copied)
            self.assertEqual({row['path'] for row in rows}, {
                'qualification.json', 'probe/frozen-en-uk/export/original.txt',
                'probe/frozen-en-uk/export/structured-bilingual.html'})
            for record in rows:
                self.assertEqual((copied / record['path']).read_bytes(), (work / record['path']).read_bytes())
            self.assertFalse((copied / 'assets').exists())
            self.assertFalse((copied / 'converted').exists())
            (work / 'probe/foreign.py').write_text('raise RuntimeError()', encoding='utf-8')
            with self.assertRaises(ValueError):
                control.collect(work, root / 'rejected')


if __name__ == '__main__':
    unittest.main()
