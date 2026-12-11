"""Finite contracts for the installed-bulk scheduler, without app/model execution."""
from __future__ import annotations

from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tomllib
from types import SimpleNamespace
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/installed_bulk_qualification.py'
spec = importlib.util.spec_from_file_location('installed_bulk_under_test', SCRIPT)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def completed(node='tests/example.py::test_example'):
    return {'nodeid': node, 'phases': {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'},
            'subtests': []}


def collected(node='tests/example.py::test_example'):
    module, name = node.split('::', 1)
    return {'nodeid': node, 'classname': module[:-3].replace('/', '.'), 'name': name}


def execution(rows):
    return {'pytest_exit': 0, 'collected': len(rows), 'completed': len(rows),
            'adverse': [], 'cases': [completed(row['nodeid']) for row in rows]}


def subreport(node, *, context='synthetic subtest'):
    return {'nodeid': node, 'phase': 'call', 'outcome': 'passed', 'duration': 0.0,
            'wasxfail': False, 'context': context}


def make_result(directory, worker, rows):
    # This finite receipt fixture has one installed Python file. It is not a
    # measurement of the product wheel or a substitute for Windows collection.
    directory.mkdir()
    M.write_json(directory / 'collection.json', rows)
    M.write_json(directory / 'execution.json', execution(rows))
    M.write_json(directory / 'result.json', {'status': 'PASS', 'worker': worker, 'cases': len(rows),
                 'installed_python_files': 1, 'native_dll_paths': 'PASS'})
    for name in ('installed-before.json', 'installed-after.json'):
        M.write_json(directory / name, {'python_files': 1, 'same': True})
    root = ET.Element('testsuites')
    suite = ET.SubElement(root, 'testsuite', tests=str(len(rows)), errors='0', failures='0', skipped='0')
    for row in rows:
        ET.SubElement(suite, 'testcase', classname=row['classname'], name=row['name'], time='0.1')
    ET.ElementTree(root).write(directory / 'junit.xml', encoding='utf-8', xml_declaration=True)


class SelectionAndResults(unittest.TestCase):
    def test_installed_python_pin_matches_declared_package_files(self):
        config = tomllib.loads((M.ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
        setuptools = config['tool']['setuptools']
        files = set()
        for package in setuptools['packages']:
            root, *parts = package.split('.')
            directory = M.ROOT.joinpath(setuptools['package-dir'][root], *parts)
            self.assertTrue(directory.is_dir(), package)
            # Source-only probes are not declared installed packages.
            files.update(directory.glob('*.py'))
        self.assertTrue(files)
        if M.EXPECTED_PYTHON_FILES is None:
            # Until the exact Windows collection is bound, the controller
            # must refuse, never treat historical counts as current evidence.
            self.assertEqual(M.EXPECTED_CASES, {'A': None, 'B': None})
            self.assertIsNone(M.EXPECTED_TOTAL)
        else:
            self.assertEqual(M.EXPECTED_PYTHON_FILES, len(files))

    def test_unbound_inventory_refuses_controller_and_worker_before_any_launch(self):
        inventories = (
            (None, {'A': 1, 'B': 1}, 2),
            (1, {'A': None, 'B': 1}, 2),
            (1, {'A': True, 'B': 1}, 2),
            (1, {'A': 1, 'B': 1}, None),
            (1, {'A': 1, 'B': 1}, 3),
        )
        with (mock.patch.object(M, 'worker') as worker,
              mock.patch.object(M, 'tooling') as tooling):
            for files, cases, total in inventories:
                with (self.subTest(files=files, cases=cases, total=total),
                      mock.patch.multiple(M, EXPECTED_PYTHON_FILES=files,
                                          EXPECTED_CASES=cases, EXPECTED_TOTAL=total)):
                    for arguments in ([], ['--worker', 'uncreated-worker/plan.json']):
                        with self.assertRaisesRegex(RuntimeError, 'inventory is not bound'):
                            M.main(arguments)
            worker.assert_not_called()
            tooling.assert_not_called()

    def test_partition_keeps_every_occurrence_and_both_real_duplicates(self):
        original = [*M.BASE_SELECTORS, *M.CONTENTS_SUITES]
        plans = M.partition([*M.ORIGINAL_OPTIONS, *M.BASE_SELECTORS])
        final = [*original, *M.FINAL_ADDITIONAL_SUITES]
        self.assertEqual([selector for _, selector in sorted(plans['A'] + plans['B'])], final)
        self.assertEqual(len(original), 242)
        self.assertEqual(hashlib.sha256(('\n'.join(original[:-4]) + '\n').encode()).hexdigest(),
                         'adceb62034b2963df654e543a9bd0304a59770000d985edef00dedad3269c9f4')
        self.assertEqual(hashlib.sha256(('\n'.join(original[:-3]) + '\n').encode()).hexdigest(),
                         '6b7dceaae6bff20f4cd624276185526b8fa663381bfab282977617f6a47d6ea8')
        self.assertEqual(hashlib.sha256(('\n'.join(original[:-2]) + '\n').encode()).hexdigest(),
                         '0d1b69c208381937f0724f7ff4c3e3b9213b0356e0b50762d44d7e4fe91ff6df')
        composition = [*original[:-3], *original[-2:]]
        self.assertEqual(hashlib.sha256(('\n'.join(composition) + '\n').encode()).hexdigest(),
                         '3832182cbea4cadbf6d5cfa0ef699b52edc4f0a95834ace2b7f42cc54997314a')
        self.assertEqual(original[-4], 'tests/audio/test_res03_book_error_receipts.py')
        self.assertEqual(original[-3], 'tests/audio/test_res01_named_openvoice_output_authority.py')
        self.assertEqual(original[-2:], ['tests/audio/test_media_verification_coherence.py',
                                       'tests/assistant/test_resume_control_ownership.py'])
        self.assertEqual(hashlib.sha256(('\n'.join(original) + '\n').encode()).hexdigest(),
                         'a240c779d4db3f3b6d6c66090d94f25338f181a17e0ee5b40214819c2de2073d')
        self.assertEqual(M.FINAL_ADDITIONAL_SUITES,
                         ('tests/storage/test_incremental_media_cancellation.py',))
        self.assertEqual(len(final), 243)
        self.assertEqual(final[:242], original)
        self.assertEqual(hashlib.sha256(('\n'.join(final) + '\n').encode()).hexdigest(),
                         'b6779ab1d2173454132dbf67f5176cdf043369d8a3c5d9aef21ea93a9d49d506')
        self.assertEqual(len(plans['A']), 237)
        self.assertEqual(len(plans['B']), 6)
        self.assertEqual([selector for _, selector in plans['B']], list(M.WORKER_B))
        repeated = {key: count for key, count in Counter(original).items() if count > 1}
        self.assertEqual(len(repeated), 2)
        self.assertEqual({key: Counter(value for _, value in plans['A'])[key] for key in repeated}, repeated)

    def test_all_canonical_union_selectors_resolve_to_retained_source_modules(self):
        plans = M.partition([*M.ORIGINAL_OPTIONS, *M.BASE_SELECTORS])
        for _, selector in plans['A'] + plans['B']:
            with self.subTest(selector=selector):
                self.assertTrue((M.ROOT / selector.split('::', 1)[0]).is_file())

    def test_final_extension_cannot_replace_duplicate_or_expand_the_retained_prefix(self):
        arguments = [*M.ORIGINAL_OPTIONS, *M.BASE_SELECTORS]
        required = M.FINAL_ADDITIONAL_SUITES
        for extension in ((), (*required, *required),
                          ('tests/audio/test_media_conversion.py',),
                          (*required, 'tests/example.py')):
            with self.subTest(extension=extension), mock.patch.object(M, 'FINAL_ADDITIONAL_SUITES', extension):
                with self.assertRaises(RuntimeError):
                    M.partition(arguments)

    def test_missing_reordered_extra_or_filter_argument_is_refused_before_launch(self):
        original = [*M.ORIGINAL_OPTIONS, *M.BASE_SELECTORS]
        variants = [original[:-1], [*original, '-k', 'tiny'], [*original, original[-1]],
                    [*original[:-2], original[-1], original[-2]]]
        for args in variants:
            with self.subTest(args=args[-3:]), self.assertRaises(RuntimeError):
                M.partition(args)
        # All full receipt, named-output and composition modules are mandatory; none can
        # move an old occurrence or hide a missing selector behind the same count.
        contents = M.CONTENTS_SUITES
        for selected in (contents[:-1], [*contents, contents[-1]],
                         [contents[-1], *contents[:-1]],
                         [*contents[:-2], contents[-1], contents[-2]],
                         [*contents[:-2], 'tests/audio/test_not_book_receipts.py', contents[-1]]):
            with self.subTest(contents=selected[-3:]), mock.patch.object(M, 'CONTENTS_SUITES', selected):
                with self.assertRaises(RuntimeError):
                    M.partition(original)

    def test_shared_deadline_reserves_cleanup_and_does_not_grant_another_hour(self):
        deadline, remaining = M.remaining_deadline(4_000_000, wall_now=1_000, monotonic_now=50)
        self.assertEqual(remaining, 3000)
        self.assertEqual(deadline, 2990)
        for stamp in (1_060_000, 1_059_999, 4_600_001, 5_500_001):
            with self.subTest(stamp=stamp), self.assertRaises(RuntimeError):
                M.remaining_deadline(stamp, wall_now=1_000, monotonic_now=50)

    def test_prefix_only_or_swapped_completed_occurrence_is_refused(self):
        rows = [collected(), collected('tests/example.py::test_second')]
        for result in (execution(rows[:1]), execution(list(reversed(rows)))):
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                M.validate_execution(rows, result, 2)

    def test_any_adverse_phase_or_xfail_and_nonzero_exit_is_refused(self):
        rows = [collected()]
        for phase in ('setup', 'call', 'teardown'):
            for outcome in ('failed', 'skipped'):
                result = execution(rows)
                result['cases'][0]['phases'][phase] = outcome
                with self.subTest(phase=phase, outcome=outcome), self.assertRaises(RuntimeError):
                    M.validate_execution(rows, result, 1)
        for key, value in (('adverse', ['XPASS']), ('pytest_exit', 1)):
            result = execution(rows)
            result[key] = value
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                M.validate_execution(rows, result, 1)

    def test_missing_teardown_is_not_complete_despite_equal_counts(self):
        rows = [collected()]
        result = execution(rows)
        del result['cases'][0]['phases']['teardown']
        with self.assertRaises(RuntimeError):
            M.validate_execution(rows, result, 1)

    def test_equal_junit_count_with_wrong_case_or_failure_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / 'A'
            rows = [collected()]
            make_result(directory, 'A', rows)
            path = directory / 'junit.xml'
            tree = ET.parse(path)
            case = next(tree.iter('testcase'))
            case.set('name', 'different_test')
            tree.write(path)
            with self.assertRaises(RuntimeError):
                M.checked_junit(path, rows)
            case.set('name', rows[0]['name'])
            ET.SubElement(case, 'failure', message='real failure')
            tree.write(path)
            with self.assertRaises(RuntimeError):
                M.checked_junit(path, rows)

    @mock.patch.object(M, 'EXPECTED_PYTHON_FILES', 1)
    def test_merge_preserves_duplicate_cases_and_writes_only_after_both_validate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            duplicates = [collected(), collected()]
            make_result(root / 'A', 'A', duplicates)
            make_result(root / 'B', 'B', [collected('tests/other.py::test_other')])
            final = root / 'merged.xml'
            result = M.merge_results(root, final, {'A': 2, 'B': 1})
            self.assertEqual(result, {'A': 2, 'B': 1})
            self.assertEqual(len(list(ET.parse(final).iter('testcase'))), 3)
            final.unlink()
            (root / 'B' / 'installed-after.json').write_text('{"same":false}')
            with self.assertRaises(RuntimeError):
                M.merge_results(root, final, {'A': 2, 'B': 1})
            self.assertFalse(final.exists())
            self.assertFalse(final.with_suffix('.xml.writing').exists())


    def test_subreport_ledger_rejects_adverse_or_foreign_parent_records(self):
        rows = [collected()]
        valid = subreport(rows[0]['nodeid'])
        result = execution(rows)
        result['cases'][0]['subtests'] = [valid]
        M.validate_execution(rows, result, 1)
        for field, value in (('nodeid', 'tests/other.py::test_foreign'), ('phase', 'setup'),
                             ('outcome', 'failed'), ('outcome', 'skipped'), ('wasxfail', True)):
            changed = dict(valid, **{field: value})
            result = execution(rows)
            result['cases'][0]['subtests'] = [changed]
            with self.subTest(field=field, value=value), self.assertRaises(RuntimeError):
                M.validate_execution(rows, result, 1)
        for invalid in (None, {}, 'not an observation list'):
            result = execution(rows)
            result['cases'][0]['subtests'] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                M.validate_execution(rows, result, 1)

    def test_duplicate_ordinary_call_report_is_still_refused(self):
        from _pytest.reports import TestReport
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            node = 'tests/example.py::test_example'
            policy = M.CompleteCollection(directory, ['tests/example.py'], 1)
            try:
                policy.collected = [collected(node)]
                policy.pytest_runtest_logstart(node, ('tests/example.py', 1, 'test_example'))
                for phase in ('setup', 'call'):
                    report = TestReport(nodeid=node, location=('tests/example.py', 1, 'test_example'),
                                        keywords={}, outcome='passed', longrepr=None, when=phase,
                                        duration=0.0)
                    policy.pytest_runtest_logreport(report)
                with self.assertRaisesRegex(RuntimeError, 'Repeated or unknown test phase'):
                    policy.pytest_runtest_logreport(report)
                self.assertEqual(policy.current['subtests'], [])
                self.assertEqual(policy.current['phases'], {'setup': 'passed', 'call': 'passed'})
            finally:
                policy.events.close()

    def test_junit_subreports_are_bound_to_each_duplicate_parent_occurrence(self):
        with tempfile.TemporaryDirectory() as temp:
            rows = [collected(), collected()]
            result = execution(rows)
            result['cases'][0]['subtests'] = [
                subreport(rows[0]['nodeid'], context='first'),
                subreport(rows[0]['nodeid'], context='second')]
            path = Path(temp) / 'junit.xml'
            root = ET.Element('testsuites')
            suites = []
            for row, total in zip(rows, (3, 1)):
                suite = ET.SubElement(root, 'testsuite', tests=str(total),
                                      errors='0', failures='0', skipped='0')
                ET.SubElement(suite, 'testcase', classname=row['classname'], name=row['name'])
                suites.append(suite)
            ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)
            original = path.read_bytes()
            self.assertEqual(len(M.checked_junit(path, rows, result)), 2)
            self.assertEqual(path.read_bytes(), original)
            suites[0].set('tests', '1')
            suites[1].set('tests', '3')
            ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)
            with self.assertRaises(RuntimeError):
                M.checked_junit(path, rows, result)

    def test_junit_refuses_forged_totals_or_a_foreign_parent_allowance(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / 'A'
            rows = [collected()]
            make_result(directory, 'A', rows)
            path = directory / 'junit.xml'
            result = execution(rows)
            result['cases'][0]['subtests'] = [subreport(rows[0]['nodeid'])]
            tree = ET.parse(path)
            suite = next(tree.iter('testsuite'))
            suite.set('tests', '2')
            tree.write(path)
            with self.assertRaises(RuntimeError):
                M.checked_junit(path, rows)
            self.assertEqual(len(M.checked_junit(path, rows, result)), 1)
            for forged in ('0', '1', '3'):
                suite.set('tests', forged)
                tree.write(path)
                with self.subTest(forged=forged), self.assertRaises(RuntimeError):
                    M.checked_junit(path, rows, result)
            suite.set('tests', '2')
            tree.write(path)
            result['cases'][0]['subtests'][0]['nodeid'] = 'tests/other.py::test_foreign'
            with self.assertRaises(RuntimeError):
                M.checked_junit(path, rows, result)


class ActualPytestObserver(unittest.TestCase):
    def run_observed(self, source, *, expected, duplicate=False, extra=()):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        evidence = root / 'evidence'
        evidence.mkdir()
        test = root / 'test_example.py'
        test.write_text(source, encoding='utf-8')
        selectors = ['test_example.py'] * (2 if duplicate else 1)
        harness = root / 'observe.py'
        harness.write_text(
            "import importlib.util,json,os,pathlib,sys,pytest\n"
            f"spec=importlib.util.spec_from_file_location('bulk',{str(SCRIPT)!r})\n"
            "m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
            f"root=pathlib.Path({str(root)!r}); evidence=root/'evidence'; os.chdir(root)\n"
            f"policy=m.CompleteCollection(evidence,{selectors!r},{expected!r})\n"
            "arguments=['-o','addopts=','-o','pythonpath=','-o','xfail_strict=true',"
            "'--import-mode=importlib','--junitxml='+str(evidence/'junit.xml'),"
            "'--basetemp',str(root/'pytest'),'-o','cache_dir='+str(root/'cache')]\n"
            f"arguments += {list(extra)!r} + {selectors!r}\n"
            "status=pytest.main(arguments,plugins=[policy])\n"
            "try:\n"
            " result=policy.finish(status); m.checked_junit(evidence/'junit.xml',policy.collected,result)\n"
            "except RuntimeError as error:\n"
            " m.write_json(evidence/'verdict.json',{'status':'REFUSED','error':str(error)})\n"
            "else:\n"
            " m.write_json(evidence/'verdict.json',{'status':'PASS'})\n",
            encoding='utf-8')
        env = dict(__import__('os').environ)
        env['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
        code = M.tooling()._run_test_process([sys.executable, '-I', '-B', str(harness)], env=env,
                                            cwd=root, timeout=30)
        self.assertEqual(code, 0)
        return evidence

    def test_real_pytest_keeps_original_duplicate_argument_collection_semantics(self):
        evidence = self.run_observed(
            "import pytest\n@pytest.mark.parametrize('text',['a.b','x::y'])\n"
            "def test_parameter(text): assert text\n", expected=2, duplicate=True)
        self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'PASS')
        collection = json.loads((evidence / 'collection.json').read_text())
        # Pytest 9.0.2 deduplicates identical file arguments by default. Keep
        # those argument occurrences, without inventing --keep-duplicates.
        self.assertEqual(len(collection), 2)
        self.assertEqual(Counter(row['nodeid'] for row in collection).most_common()[0][1], 1)
        self.assertEqual(len(list(ET.parse(evidence / 'junit.xml').iter('testcase'))), 2)

    def test_real_pytest_failure_skip_and_xfail_retain_original_reason_and_are_refused(self):
        for body, reason in (("assert False, 'original assertion'", 'original assertion'),
                             ("pytest.skip('original skip')", 'original skip'),
                             ("pytest.xfail('original expected failure')", 'original expected failure')):
            with self.subTest(body=body):
                evidence = self.run_observed('import pytest\ndef test_case(): ' + body + '\n', expected=1)
                self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'REFUSED')
                marker = json.loads((evidence / 'failure.json').read_text())
                self.assertIn(reason, json.dumps(marker))

    def test_real_pytest_deselection_cannot_be_hidden_by_matching_remaining_count(self):
        evidence = self.run_observed('def test_keep(): pass\ndef test_drop(): pass\n',
                                     expected=1, extra=('-k', 'keep'))
        self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'REFUSED')
        self.assertIn('deselection', json.loads((evidence / 'failure.json').read_text())['reason'])


    def test_real_pytest_accepts_unittest_subtests_without_extra_parent_cases(self):
        evidence = self.run_observed(
            "import unittest\n"
            "class Case(unittest.TestCase):\n"
            " def test_case(self):\n"
            "  for value in (1,2):\n"
            "   with self.subTest(value=value): self.assertGreater(value,0)\n", expected=1)
        self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'PASS')
        result = json.loads((evidence / 'execution.json').read_text())
        self.assertEqual((result['collected'], result['completed'], result['pytest_exit']), (1, 1, 0))
        self.assertEqual(result['adverse'], [])
        parent, = result['cases']
        self.assertEqual(parent['phases'], {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'})
        self.assertEqual(len(parent['subtests']), 2)
        self.assertTrue(all(row['nodeid'] == parent['nodeid'] and row['phase'] == 'call'
                            and row['outcome'] == 'passed' and row['wasxfail'] is False
                            for row in parent['subtests']))
        self.assertEqual(len({row['context'] for row in parent['subtests']}), 2)
        tree = ET.parse(evidence / 'junit.xml')
        self.assertEqual(len(list(tree.iter('testcase'))), 1)
        self.assertEqual(next(tree.iter('testsuite')).get('tests'), '3')
        self.assertFalse((evidence / 'failure.json').exists())

    def test_real_pytest_subtests_in_setup_call_and_teardown_keep_one_parent(self):
        evidence = self.run_observed(
            "import pytest\n"
            "@pytest.fixture\n"
            "def phases(subtests):\n"
            " with subtests.test(phase='setup'): assert True\n"
            " yield\n"
            " with subtests.test(phase='teardown'): assert True\n"
            "def test_case(phases,subtests):\n"
            " with subtests.test(phase='call'): assert True\n", expected=1)
        self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'PASS')
        result = json.loads((evidence / 'execution.json').read_text())
        self.assertEqual((result['collected'], result['completed'], result['pytest_exit']), (1, 1, 0))
        self.assertEqual(result['adverse'], [])
        parent, = result['cases']
        self.assertEqual(parent['phases'], {'setup': 'passed', 'call': 'passed', 'teardown': 'passed'})
        self.assertEqual(len(parent['subtests']), 3)
        self.assertTrue(all(row['nodeid'] == parent['nodeid'] and row['phase'] == 'call'
                            and row['outcome'] == 'passed' and row['wasxfail'] is False
                            for row in parent['subtests']))
        for phase, row in zip(('setup', 'call', 'teardown'), parent['subtests']):
            self.assertIn(phase, row['context'])
        tree = ET.parse(evidence / 'junit.xml')
        self.assertEqual(len(list(tree.iter('testcase'))), 1)
        self.assertEqual(next(tree.iter('testsuite')).get('tests'), '4')
        self.assertFalse((evidence / 'failure.json').exists())

    def test_real_subtest_failures_skips_and_xfail_keep_original_reasons(self):
        variants = [
            ('unittest', "self.fail('original unittest subtest assertion')",
             'original unittest subtest assertion'),
            ('unittest', "raise unittest.SkipTest('original unittest subtest skip')",
             'original unittest subtest skip'),
            ('pytest', "assert False, 'original pytest subtest assertion'",
             'original pytest subtest assertion'),
            ('pytest', "pytest.skip('original pytest subtest skip')",
             'original pytest subtest skip'),
            ('pytest', "pytest.xfail('original pytest subtest xfail')",
             'original pytest subtest xfail')]
        for flavour, body, reason in variants:
            with self.subTest(flavour=flavour, reason=reason):
                if flavour == 'unittest':
                    source = ("import unittest\nclass Case(unittest.TestCase):\n"
                              " def test_case(self):\n"
                              "  with self.subTest(marker='original nested context'):\n"
                              "   " + body + "\n")
                else:
                    source = ("import pytest\ndef test_case(subtests):\n"
                              " with subtests.test(marker='original nested context'):\n"
                              "  " + body + "\n")
                evidence = self.run_observed(source, expected=1)
                self.assertEqual(json.loads((evidence / 'verdict.json').read_text())['status'], 'REFUSED')
                marker = json.loads((evidence / 'failure.json').read_text())
                self.assertIn('subtest', marker['reason'])
                self.assertIn(reason, marker['details']['traceback'])
                self.assertIn('original nested context', marker['details']['context'])
                result = json.loads((evidence / 'execution.json').read_text())
                self.assertTrue(result['adverse'])
                self.assertEqual(result['collected'], 1)


class RealOwnedWorkers(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.ci = M.tooling()
        self.owner = self.ci._process_owner()
        self.processes = []
        self.stop_observations = []
        original_start, original_stop = self.owner.start_owned_process, self.owner.stop_owned_process

        def start(*args, **kwargs):
            process = original_start(*args, **kwargs)
            self.processes.append((process, kwargs['stdout'], kwargs['stderr']))
            return process

        def stop(process):
            selected = next(row for row in self.processes if row[0] is process)
            self.stop_observations.append((selected[1].closed, selected[2].closed))
            return original_stop(process)

        self.start_patch = mock.patch.object(self.owner, 'start_owned_process', side_effect=start)
        self.stop_patch = mock.patch.object(self.owner, 'stop_owned_process', side_effect=stop)
        self.start_patch.start()
        self.stop_patch.start()
        self.addCleanup(self.start_patch.stop)
        self.addCleanup(self.stop_patch.stop)

    def jobs(self, sources):
        result = []
        for name, source in zip(('A', 'B'), sources):
            directory = self.root / name
            directory.mkdir()
            script = directory / 'child.py'
            script.write_text(source, encoding='utf-8')
            result.append({'worker': name, 'directory': directory, 'env': dict(__import__('os').environ),
                           'command': [sys.executable, '-I', '-B', str(script)]})
        return result

    def assert_settled_before_close(self):
        self.assertEqual(len(self.processes), 2)
        for process, output, errors in self.processes:
            self.assertTrue(getattr(process, '_carr_family_quiescent', False))
            self.assertIsNotNone(process.poll())
            self.assertTrue(output.closed)
            self.assertTrue(errors.closed)
        self.assertTrue(self.stop_observations)
        self.assertFalse(any(stdout or stderr for stdout, stderr in self.stop_observations))
        rows = json.loads((self.root / 'processes.json').read_bytes())
        self.assertTrue(all(row['family_quiescent'] for row in rows))

    def test_two_real_children_complete_without_default_600_second_wrapper(self):
        jobs = self.jobs(["print('A complete', flush=True)\n", "print('B complete', flush=True)\n"])
        M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assert_settled_before_close()
        self.assertIn('A complete', (self.root / 'A/stdout.txt').read_text())
        self.assertIn('B complete', (self.root / 'B/stdout.txt').read_text())

    def test_failure_stops_parallel_waiting_family_and_preserves_original_trace(self):
        marker = self.root / 'b-started'
        first = ("from pathlib import Path\nimport time\n"
                 f"marker=Path({str(marker)!r})\n"
                 "while not marker.exists(): time.sleep(.01)\n"
                 "raise ValueError('original synthetic worker failure')\n")
        second = ("from pathlib import Path\nimport time\n"
                  f"Path({str(marker)!r}).write_text('ready')\n"
                  "time.sleep(30)\n")
        jobs = self.jobs([first, second])
        with self.assertRaises(RuntimeError):
            M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assert_settled_before_close()
        self.assertIn('original synthetic worker failure', (self.root / 'A/stderr.txt').read_text())

    def test_shared_deadline_stops_both_real_families_before_logs_close(self):
        jobs = self.jobs(["import time; time.sleep(30)\n", "import time; time.sleep(30)\n"])
        started = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            M.run_owned_workers(self.ci, jobs, started + .2, self.root)
        self.assertLess(time.monotonic() - started, 10)
        self.assert_settled_before_close()

    def test_completed_leader_cannot_leave_a_descendant_alive(self):
        descendant = self.root / 'descendant.py'
        descendant.write_text('import time; time.sleep(30)\n')
        source = ("import subprocess,sys\n"
                  f"subprocess.Popen([sys.executable,'-I','-B',{str(descendant)!r}])\n")
        jobs = self.jobs([source, "print('second complete')\n"])
        M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assert_settled_before_close()

    def test_failure_marker_cancels_both_before_the_leader_exits(self):
        source = ("from pathlib import Path\nimport time\n"
                  "Path(__file__).with_name('failure.json').write_text('{\"reason\":\"test failure\"}')\n"
                  "time.sleep(30)\n")
        jobs = self.jobs([source, 'import time; time.sleep(30)\n'])
        with self.assertRaisesRegex(RuntimeError, 'retained a failure'):
            M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assert_settled_before_close()
        self.assertEqual(json.loads((self.root / 'A/failure.json').read_text())['reason'], 'test failure')

    def test_deferred_cleanup_retains_both_streams_until_actual_family_settlement(self):
        jobs = self.jobs(['import time; time.sleep(30)\n', 'import time; time.sleep(30)\n'])
        deferred = set()
        installed_stop = self.owner.stop_owned_process
        state = {}
        original_sleep = time.sleep
        interrupted = []

        def defer_interrupt(seconds):
            if len(deferred) == 2 and not state['families_quiescent'] and not interrupted:
                interrupted.append(True)
                raise KeyboardInterrupt('original retained-cleanup interruption')
            return original_sleep(seconds)

        def once_pending(process):
            if process.pid not in deferred:
                deferred.add(process.pid)
                for _, output, errors in self.processes:
                    self.assertFalse(output.closed)
                    self.assertFalse(errors.closed)
                self.assertFalse(state['families_quiescent'])
                return False
            return installed_stop(process)

        with (mock.patch.object(self.owner, 'stop_owned_process', side_effect=once_pending),
              mock.patch.object(M.time, 'sleep', side_effect=defer_interrupt)):
            with self.assertRaises(subprocess.TimeoutExpired) as raised:
                M.run_owned_workers(self.ci, jobs, time.monotonic() + .1, self.root, state)
        self.assertEqual(len(deferred), 2)
        self.assertEqual(interrupted, [True])
        self.assertIn('original retained-cleanup interruption', '\n'.join(raised.exception.__notes__))
        self.assertTrue(state['families_quiescent'])
        self.assertTrue(any('pending' in note for note in raised.exception.__notes__))
        self.assert_settled_before_close()

    def test_second_stream_open_failure_closes_first_and_stops_existing_family(self):
        jobs = self.jobs(['import time; time.sleep(30)\n', 'import time; time.sleep(30)\n'])
        opened = []
        original_open = M._open_log

        def fail_second(path):
            if path == self.root / 'B/stderr.txt':
                raise OSError('original second stream open failure')
            stream = original_open(path)
            opened.append(stream)
            return stream

        with mock.patch.object(M, '_open_log', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'original second stream open failure'):
                M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assertEqual(len(self.processes), 1)
        self.assertTrue(self.processes[0][0]._carr_family_quiescent)
        self.assertEqual(len(opened), 3)
        self.assertTrue(all(stream.closed for stream in opened))

    def test_close_and_evidence_failures_do_not_replace_original_failure(self):
        jobs = self.jobs(["raise ValueError('original child error')\n", 'import time; time.sleep(30)\n'])
        original_open, original_write = M._open_log, M.write_json
        streams = []

        class CloseFailure:
            def __init__(self, stream):
                self.stream = stream
            def __getattr__(self, name):
                return getattr(self.stream, name)
            def close(self):
                self.stream.close()
                raise OSError('secondary close failure')

        def open_output(path):
            stream = original_open(path)
            streams.append(stream)
            return CloseFailure(stream) if path == self.root / 'A/stdout.txt' else stream

        def fail_evidence(path, value):
            if path.name == 'processes.json':
                raise OSError('secondary evidence failure')
            return original_write(path, value)

        with (mock.patch.object(M, '_open_log', side_effect=open_output),
              mock.patch.object(M, 'write_json', side_effect=fail_evidence)):
            with self.assertRaisesRegex(RuntimeError, 'exited unsuccessfully') as raised:
                M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assertTrue(all(process._carr_family_quiescent for process, _, _ in self.processes))
        self.assertTrue(all(stream.closed for stream in streams))
        notes = '\n'.join(raised.exception.__notes__)
        self.assertIn('secondary close failure', notes)
        self.assertIn('secondary evidence failure', notes)
        self.assertIn('original child error', (self.root / 'A/stderr.txt').read_text())

    def test_output_overrun_stops_both_without_accepting_truncation(self):
        jobs = self.jobs(["print('x'*4096,flush=True); import time; time.sleep(30)\n",
                          'import time; time.sleep(30)\n'])
        with mock.patch.object(self.ci, 'PROCESS_LOG_LIMIT_BYTES', 1024):
            with self.assertRaisesRegex(RuntimeError, 'bounded output allowance'):
                M.run_owned_workers(self.ci, jobs, time.monotonic() + 10, self.root)
        self.assert_settled_before_close()
        self.assertGreater((self.root / 'A/stdout.txt').stat().st_size, 1024)


if __name__ == '__main__':
    unittest.main()
