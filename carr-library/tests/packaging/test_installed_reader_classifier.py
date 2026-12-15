"""Finite acceptance-gate contracts; these do not claim a Windows installation."""
import ast
from hashlib import sha256
import importlib.metadata as metadata
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/windows_installed_reader_classifier.py'
spec = importlib.util.spec_from_file_location('res02_installed_classifier_under_test', SCRIPT)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


def stable_ast_digest(node):
    # Python 3.12 adds an empty type_params field to ordinary functions/classes.
    # Strip only that empty field so the independently frozen 3.11 and 3.12
    # oracles compare identically; actual generic syntax would remain visible.
    for child in ast.walk(node):
        if hasattr(child, 'type_params') and not child.type_params:
            child._fields = tuple(field for field in child._fields if field != 'type_params')
    return sha256(ast.dump(node).encode()).hexdigest()


def historical_oracle_digest(name):
    tree = ast.parse((ROOT / 'scripts' / name).read_text('utf-8'))
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
    start = next(index for index, node in enumerate(main.body) if isinstance(node, ast.Assign)
                 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('checks', 'failures'))
    end = max(index for index, node in enumerate(main.body) if isinstance(node, ast.Expr)
              and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
              and node.value.func.id == 'print')
    return stable_ast_digest(ast.Module(body=main.body[start:end + 1], type_ignores=[]))


def good_results():
    return ({'checks': 158, 'passed': 158, 'failures': []},
            {'checks': 365, 'passed': 365, 'synthetic_pcm_only': True},
            {'status': 'PASS', 'scope': 'COPIED_INSTALLED_APPLICATION_MISSING_CLASSIFIER',
             'check_names': list(M.NEGATIVE_CHECKS), 'checks': len(M.NEGATIVE_CHECKS), 'ranker_mocks': False})


class FrozenHistoricalOracles(unittest.TestCase):
    def test_all_original_classifier_and_session_oracle_statements_are_preserved(self):
        # Independently calculated from the original #3061 diagnostic blobs:
        # 0503b8d6ca858c11f22c193fcc7a76835ff0e8a6 and
        # cafa528a3b7d7e49f67811b5078688359f3fc091. No expected language,
        # holdout, loop, span, retry, cleanup assertion or comparison changed.
        self.assertEqual(historical_oracle_digest('res02_full_classifier_probe.py'),
                         'c03eb96eb06327d267c2ceb504371aab835ebba6061e2b5331b6f2fe12627753')
        self.assertEqual(historical_oracle_digest('res02_full_reader_session_probe.py'),
                         '08b9ac8f4f6f2aa8c4c29186115920c0242f4c9a229d2bb85d42d887f40afdd2')

    def test_original_synthetic_pcm_boundary_is_explicit_and_unchanged(self):
        tree = ast.parse((ROOT / 'scripts/res02_full_reader_session_probe.py').read_text('utf-8'))
        engine = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        self.assertEqual(stable_ast_digest(engine),
                         'd48a28def44e6989716b06e96301a8e8efe59402e192f11d20c18b595187de4d')

    def test_complete_historical_corpus_is_byte_exact(self):
        self.assertEqual(M.digest(M.FIXTURE), M.FIXTURE_SHA256)
        corpus = json.loads(M.FIXTURE.read_text('utf-8'))
        self.assertEqual(len(corpus['records']), 10)
        self.assertEqual(sum(len(row['expected']) for row in corpus['records']), 22)
        for row in corpus['records']:
            self.assertEqual(sha256(row['mixed_source'].encode()).hexdigest(), row['source_sha256'])

    def test_no_historical_oracle_can_inject_a_checkout_import_path(self):
        for name in ('res02_full_classifier_probe.py', 'res02_full_reader_session_probe.py'):
            text = (ROOT / 'scripts' / name).read_text('utf-8')
            self.assertFalse(any(isinstance(node, ast.Attribute) and node.attr == 'path' and
                             isinstance(node.value, ast.Name) and node.value.id == 'sys'
                             for node in ast.walk(ast.parse(text))))
            self.assertNotIn('mock', text)


class CompleteReceiptAdmission(unittest.TestCase):
    def test_complete_original_results_are_admitted(self):
        M.validate_results(*good_results())

    def test_prefix_extra_failed_or_synthetic_classifier_results_are_rejected(self):
        for index, field, value in ((0, 'checks', 157), (0, 'passed', 157),
                (0, 'checks', 159), (0, 'failures', ['actual failure']),
                (1, 'checks', 364), (1, 'passed', 364), (1, 'synthetic_pcm_only', False)):
            rows = good_results()
            rows[index][field] = value
            with self.subTest(index=index, field=field, value=value), self.assertRaises(AssertionError):
                M.validate_results(*rows)

    def test_missing_reordered_or_mocked_negative_case_is_rejected(self):
        for field, value in (('status', 'NOT_RUN'), ('scope', 'SOURCE_TEST'), ('ranker_mocks', True),
                            ('checks', len(M.NEGATIVE_CHECKS) - 1),
                            ('check_names', list(reversed(M.NEGATIVE_CHECKS))),
                            ('check_names', list(M.NEGATIVE_CHECKS[:-1]))):
            rows = good_results()
            rows[2][field] = value
            with self.subTest(field=field), self.assertRaises(AssertionError):
                M.validate_results(*rows)

    def test_different_application_source_is_not_relabelled_as_qualifier_only(self):
        with mock.patch.object(M, 'git', side_effect=subprocess.CalledProcessError(1, ['git'])):
            with self.assertRaises(subprocess.CalledProcessError):
                M.unchanged_application('a' * 40)

    def test_changed_frozen_input_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'one.py').write_text('changed input', encoding='utf-8')
            with mock.patch.object(M, 'ROOT', root), mock.patch.object(M, 'INPUTS', ('one.py',)), \
                    mock.patch.object(M, 'git', side_effect=['a' * 40, 'b' * 40]):
                with self.assertRaisesRegex(AssertionError, 'differs from the exact source'):
                    M.source_inputs('c' * 40)

    def test_copied_tree_does_not_follow_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'real').write_bytes(b'preserved')
            try:
                (root / 'alias').symlink_to(root / 'real')
            except OSError:
                return  # Native Windows runners may not grant symlink creation.
            with self.assertRaisesRegex(AssertionError, 'does not admit links'):
                M.snapshot_tree(root)


class ProfileAdmission(unittest.TestCase):
    def fixture(self, root):
        source, bundle = root / 'source', root / 'bundle'
        (source / 'packaging').mkdir(parents=True)
        (bundle / '.venv/Lib/site-packages').mkdir(parents=True)
        pins = (('py3langid', '0.4.0'), ('numpy', '2.3.5'), ('filelock', '3.29.0'))
        components = [{'name': name, 'version': version} for name, version in pins]
        sbom = json.dumps({'components': components}).encode()
        (source / 'packaging/windows-semantic-sbom.cdx.json').write_bytes(sbom)
        (bundle / 'runtime-sbom.cdx.json').write_bytes(sbom)
        roots = ''.join(name + '==' + version + '\n' for name, version in pins)
        lock = ''.join(name + '==' + version + ' --hash=sha256:' + 'a' * 64 + '\n' for name, version in pins)
        (source / 'packaging/windows-semantic-roots.in').write_text(roots, encoding='utf-8')
        (source / 'packaging/windows-semantic-cp311.lock').write_text(lock, encoding='utf-8')
        (bundle / 'install.lock').write_text(lock, encoding='utf-8')
        distributions = {}
        for name, version in pins:
            init = bundle / '.venv/Lib/site-packages' / name / '__init__.py'
            init.parent.mkdir()
            init.write_bytes(b'')
            distributions[name] = SimpleNamespace(version=version, locate_file=lambda leaf: bundle / '.venv/Lib/site-packages' / leaf)
        manifest = {'files': {name: M.digest(bundle / name) for name in ('install.lock', 'runtime-sbom.cdx.json')}}
        return source, bundle, manifest, distributions

    def test_exact_profile_and_only_reviewed_wheel_hashes_are_admitted(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, bundle, manifest, distributions = self.fixture(Path(temporary))
            def spec(name):
                return None if name == 'langid' else SimpleNamespace(origin=distributions[name].locate_file(name + '/__init__.py'))
            with mock.patch.object(M, 'ROOT', source), mock.patch.object(M.metadata, 'distribution', side_effect=distributions.__getitem__), \
                    mock.patch.object(M.importlib.util, 'find_spec', side_effect=spec), mock.patch.dict(M.os.environ, {}, clear=True):
                self.assertEqual(M.verify_profile(bundle, manifest)['name'], 'FULL')
                path = bundle / 'install.lock'
                path.write_text(path.read_text().replace('a' * 64, 'b' * 64), encoding='utf-8')
                manifest['files']['install.lock'] = M.digest(path)
                with self.assertRaisesRegex(AssertionError, 'outside the reviewed FULL lock'):
                    M.verify_profile(bundle, manifest)

    def test_another_sbom_is_refused_even_when_self_consistent(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, bundle, manifest, _ = self.fixture(Path(temporary))
            (bundle / 'runtime-sbom.cdx.json').write_text('{}', encoding='utf-8')
            manifest['files']['runtime-sbom.cdx.json'] = M.digest(bundle / 'runtime-sbom.cdx.json')
            with mock.patch.object(M, 'ROOT', source), self.assertRaisesRegex(AssertionError, 'reviewed FULL SBOM'):
                M.verify_profile(bundle, manifest)


class RealMissingComponentControl(unittest.TestCase):
    def test_real_no_site_process_rejects_missing_classifier_and_keeps_explicit_voice(self):
        # This source-only execution validates the negative-control mechanism.
        # Native acceptance additionally binds the copied inputs to the actual
        # installed bundle; this unit test does not make that installed claim.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            packages = root / 'packages'
            packages.mkdir()
            shutil.copytree(ROOT / 'src/carr_library', packages / 'carr_library',
                            ignore=shutil.ignore_patterns('__pycache__'))
            distribution = metadata.distribution('filelock')
            self.assertEqual(distribution.version, '3.29.0')
            for name in ('filelock', 'filelock-3.29.0.dist-info'):
                shutil.copytree(distribution.locate_file(name), packages / name,
                                ignore=shutil.ignore_patterns('__pycache__'))
            report = root / 'negative.json'
            result = subprocess.run([sys.executable, '-I', '-S', '-B', str(SCRIPT),
                                     '--negative-copy', str(packages), '--report', str(report)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            data = json.loads(report.read_text('utf-8'))
            self.assertEqual(data['check_names'], list(M.NEGATIVE_CHECKS))
            self.assertEqual(data['status'], 'PASS')
            self.assertFalse(data['ranker_mocks'])
            self.assertTrue(data['synthetic_pcm_only'])
            self.assertIn('carr_library.reader.language_routing', data['executed_modules'])


if __name__ == '__main__':
    unittest.main()
