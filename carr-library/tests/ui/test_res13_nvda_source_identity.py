"""Source/workflow identity contracts; these tests do not claim native NVDA."""
import ast
from contextlib import contextmanager, ExitStack
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch


PROJECT = Path(__file__).resolve().parents[2]
SCRIPTS = PROJECT / 'scripts/qualification/res13_nvda'
SOURCE = 'a' * 40
WORKFLOW = 'b' * 40


def load(name):
    spec = importlib.util.spec_from_file_location('nvda_identity_' + name, SCRIPTS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preparer, reader = load('prepare'), load('first_run')
identity_tree = ast.parse((PROJECT / 'scripts/ci_check.py').read_text(encoding='utf-8'))
IDENTITY = next(ast.literal_eval(node.value) for node in identity_tree.body
                if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == 'INSTALLED_IDENTITY'
                        for target in node.targets))


@contextmanager
def installed_fixture():
    """Exercise the existing complete-file verifier with actual staged files."""
    with tempfile.TemporaryDirectory() as temporary, ExitStack() as stack:
        root = Path(temporary)
        checkout = root / 'checkout/carr-library'
        installed = root / 'installed'
        checkout.mkdir(parents=True)
        (checkout / 'pyproject.toml').write_text(
            '[tool.setuptools]\npackages = ["carr_library", "bootstrap"]\n', encoding='utf-8')
        modules = {}
        for name, relative in (('carr_library', 'src/carr_library'), ('bootstrap', 'bootstrap')):
            original, selected = checkout / relative, installed / name
            original.mkdir(parents=True)
            selected.mkdir(parents=True)
            for filename in ('__init__.py', 'binding.py'):
                raw = ('VALUE = ' + repr(name + '/' + filename) + '\n').encode('utf-8')
                (original / filename).write_bytes(raw)
                (selected / filename).write_bytes(raw)
            module = ModuleType(name)
            module.__file__ = str(selected / '__init__.py')
            modules[name] = module
        scripts = checkout / 'scripts'
        scripts.mkdir()
        (scripts / 'ci_check.py').write_text('INSTALLED_IDENTITY = ' + repr(IDENTITY) + '\n',
                                            encoding='utf-8')
        stack.enter_context(patch.object(reader, '__file__',
            str(scripts / 'qualification/res13_nvda/first_run.py')))
        stack.enter_context(patch.dict(reader.sys.modules, modules))
        stack.enter_context(patch.dict(os.environ, {'GITHUB_SHA': WORKFLOW}))
        head = stack.enter_context(patch.object(reader.subprocess, 'check_output', return_value=SOURCE + '\n'))
        reports = {}
        stack.enter_context(patch.object(reader, 'REPORT', reports))
        passed = stack.enter_context(patch.object(reader, 'passed'))
        yield SimpleNamespace(checkout=checkout, installed=installed, modules=modules,
                              head=head, reports=reports, passed=passed)


class NvdaSourceIdentityContracts(unittest.TestCase):
    def test_default_is_the_unchanged_workflow_event_commit(self):
        with patch.dict(os.environ, {'GITHUB_SHA': WORKFLOW}):
            for module in (preparer, reader):
                self.assertEqual(module.selected_source_commit(), WORKFLOW)
                self.assertEqual(os.environ['GITHUB_SHA'], WORKFLOW)

    def test_explicit_cross_repository_source_never_rewrites_workflow_identity(self):
        with patch.dict(os.environ, {'GITHUB_SHA': WORKFLOW}):
            for module in (preparer, reader):
                self.assertEqual(module.selected_source_commit(SOURCE), SOURCE)
                self.assertEqual(os.environ['GITHUB_SHA'], WORKFLOW)

    def test_short_symbolic_malformed_and_empty_explicit_sources_are_refused(self):
        with patch.dict(os.environ, {'GITHUB_SHA': WORKFLOW}):
            for module in (preparer, reader):
                for value in ('', 'main', SOURCE[:12], 'A' * 40, 'g' * 40, SOURCE + '\n', 1, True):
                    with self.subTest(module=module.__name__, value=value):
                        with self.assertRaisesRegex(ValueError, 'full lowercase source commit'):
                            module.selected_source_commit(value)

    def test_missing_default_event_is_never_a_source_identity(self):
        with patch.dict(os.environ, {}, clear=True):
            for module in (preparer, reader):
                with self.assertRaisesRegex(ValueError, 'full lowercase source commit'):
                    module.selected_source_commit()

    def test_preparation_requires_exact_checkout_before_acquisition_or_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(preparer.sys, 'platform', 'win32'), \
                    patch.dict(os.environ, {'GITHUB_ACTIONS': 'true', 'GITHUB_SHA': WORKFLOW}), \
                    patch.object(preparer.subprocess, 'check_output', return_value=WORKFLOW + '\n'), \
                    patch.object(preparer, 'retrieve') as retrieve:
                with self.assertRaisesRegex(ValueError, 'selected source commit'):
                    preparer.prepare(root / 'nvda', root / 'receipt.json', SOURCE)
                retrieve.assert_not_called()
                self.assertFalse((root / 'nvda').exists())
                self.assertFalse((root / 'receipt.json').exists())
                self.assertEqual(os.environ['GITHUB_SHA'], WORKFLOW)

    def test_mismatched_preparation_source_or_workflow_cannot_start_a_process(self):
        for source, workflow in ((WORKFLOW, WORKFLOW), (SOURCE, SOURCE)):
            with self.subTest(source=source, workflow=workflow), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                receipt = root / 'inputs.json'
                receipt.write_text(json.dumps(dict(status='PASS', source_commit=source,
                                                  workflow_commit=workflow)), encoding='utf-8')
                args = SimpleNamespace(source_commit=SOURCE, preparation=receipt,
                                       private=root / 'private', report=root / 'report.json')
                with patch.object(reader.sys, 'platform', 'win32'), \
                        patch.dict(os.environ, {'GITHUB_ACTIONS': 'true', 'GITHUB_SHA': WORKFLOW}), \
                        patch.object(reader, 'REPORT', {'status': 'IN_PROGRESS'}), \
                        patch.object(reader, 'REPORT_PATH', None), \
                        patch.object(reader.subprocess, 'Popen') as launch, \
                        patch.object(reader, 'installed_origin') as origin:
                    with self.assertRaisesRegex(AssertionError, 'exact source and workflow'):
                        reader.run(args)
                    launch.assert_not_called()
                    origin.assert_not_called()
                    self.assertFalse(args.private.exists())
                    self.assertEqual(os.environ['GITHUB_SHA'], WORKFLOW)

    def test_matching_installed_files_bind_exact_cross_repository_source(self):
        with installed_fixture() as fixture:
            reader.installed_origin(SOURCE)
            self.assertEqual(fixture.reports['source_commit'], SOURCE)
            self.assertEqual(fixture.reports['installed_python_files'], 4)
            self.assertEqual(Path(fixture.reports['installed_origin']),
                             (fixture.installed / 'carr_library/__init__.py').resolve(strict=True))
            fixture.passed.assert_called_once()
            self.assertEqual(os.environ['GITHUB_SHA'], WORKFLOW)

    def test_matching_files_do_not_waive_exact_checkout_head(self):
        with installed_fixture() as fixture:
            fixture.head.return_value = WORKFLOW + '\n'
            with self.assertRaisesRegex(AssertionError, 'selected source commit'):
                reader.installed_origin(SOURCE)
            self.assertNotIn('source_commit', fixture.reports)
            fixture.passed.assert_not_called()

    def test_installed_content_inventory_and_source_shadowing_remain_strict(self):
        for mutation in ('content', 'extra', 'missing', 'shadow'):
            with self.subTest(mutation=mutation), installed_fixture() as fixture:
                package = fixture.installed / 'carr_library'
                if mutation == 'content':
                    (package / 'binding.py').write_bytes(b'VALUE = "changed"\n')
                elif mutation == 'extra':
                    (package / 'unexpected.py').write_bytes(b'VALUE = "extra"\n')
                elif mutation == 'missing':
                    (package / 'binding.py').unlink()
                else:
                    fixture.modules['carr_library'].__file__ = str(
                        fixture.checkout / 'src/carr_library/__init__.py')
                with self.assertRaises(SystemExit):
                    reader.installed_origin(SOURCE)
                self.assertNotIn('source_commit', fixture.reports)
                fixture.passed.assert_not_called()


if __name__ == '__main__':
    unittest.main()
