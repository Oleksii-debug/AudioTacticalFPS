"""Exact installed namespace admission; synthetic filesystem checks are not native UI evidence."""
from hashlib import sha256
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


GUARD = runpy.run_path(str(Path(__file__).with_name(
    'native_res11_academic_edition_smoke.py')))['require_installed_origins']


class InstalledOriginGuardContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='native-origin-contract-')
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name).resolve()
        self.environment = root / 'environment'
        self.site = self.environment / 'Lib/site-packages'
        self.application = root / 'application/carr-library'
        self.qualification = root / 'qualification/carr-library'
        self.external = root / 'outside'
        for folder in (self.site, self.application, self.qualification, self.external):
            folder.mkdir(parents=True)
        self.modules, self.origins = {}, {}
        for name in ('carr_library', 'bootstrap'):
            package = self.site / name
            package.mkdir()
            path = package / '__init__.py'
            path.write_bytes(b'# exact synthetic package\n')
            self.modules[name] = SimpleNamespace(__file__=str(path), __path__=[str(package)])
            self.origins[name] = dict(path=str(path), sha256=sha256(path.read_bytes()).hexdigest())
        self.application_file = self.site / 'carr_library/application.py'
        self.application_file.write_bytes(b'VALUE = "original"\n')
        self.modules['carr_library.application'] = SimpleNamespace(__file__=str(self.application_file))
        self.origins['carr_library.application'] = dict(
            path=str(self.application_file), sha256=sha256(self.application_file.read_bytes()).hexdigest())
        self.catalog = self.site / 'carr_library/catalog'
        self.catalog.mkdir()
        self.modules['carr_library.catalog'] = SimpleNamespace(__file__=None, __path__=[str(self.catalog)])

    def check_origins(self):
        return GUARD(self.environment, (self.application, self.qualification),
                     self.origins, modules=self.modules)

    def test_single_exact_namespace_and_ordinary_packages_are_admitted(self):
        result = self.check_origins()
        self.assertEqual(result['file_modules'], 3)
        self.assertEqual(result['namespace_packages'], {'carr_library.catalog': str(self.catalog)})
        self.assertFalse((self.catalog / '__init__.py').exists())

    def test_namespace_outside_environment_is_refused(self):
        self.modules['carr_library.catalog'].__path__ = [str(self.external)]
        with self.assertRaises(AssertionError):
            self.check_origins()

    def test_namespace_from_either_source_checkout_is_refused(self):
        for checkout in (self.application, self.qualification):
            with self.subTest(checkout=checkout.name):
                directory = checkout / 'src/carr_library/catalog'
                directory.mkdir(parents=True)
                self.modules['carr_library.catalog'].__path__ = [str(directory)]
                with self.assertRaises(AssertionError):
                    self.check_origins()

    def test_another_directory_inside_installed_prefix_is_refused(self):
        wrong = self.site / 'carr_library/another_catalog'
        wrong.mkdir()
        self.modules['carr_library.catalog'].__path__ = [str(wrong)]
        with self.assertRaises(AssertionError):
            self.check_origins()

    def test_multiple_or_duplicated_namespace_paths_are_refused(self):
        for paths in ([str(self.catalog), str(self.external)], [str(self.catalog)] * 2):
            with self.subTest(paths=len(paths), duplicate=paths[0] == paths[1]):
                self.modules['carr_library.catalog'].__path__ = paths
                with self.assertRaises(AssertionError):
                    self.check_origins()

    def test_missing_empty_or_invalid_namespace_paths_are_refused(self):
        for module in (SimpleNamespace(__file__=None),
                       SimpleNamespace(__file__=None, __path__=[]),
                       SimpleNamespace(__file__=None, __path__=None)):
            with self.subTest(module=repr(module)):
                self.modules['carr_library.catalog'] = module
                with self.assertRaises(AssertionError):
                    self.check_origins()

    def test_nonexistent_namespace_directory_is_refused(self):
        self.modules['carr_library.catalog'].__path__ = [str(self.catalog / 'missing')]
        with self.assertRaises(AssertionError):
            self.check_origins()

    def test_namespace_path_must_be_a_directory(self):
        self.catalog.rmdir()
        self.catalog.write_bytes(b'not a directory\n')
        with self.assertRaises(AssertionError):
            self.check_origins()

    def test_ordinary_file_must_match_its_exact_installed_module_path(self):
        for directory in (self.application, self.qualification, self.external, self.site):
            with self.subTest(directory=str(directory)):
                wrong = directory / 'different.py'
                wrong.write_bytes(self.application_file.read_bytes())
                self.modules['carr_library.application'].__file__ = str(wrong)
                with self.assertRaises(AssertionError):
                    self.check_origins()

    def test_changed_ordinary_file_bytes_are_refused(self):
        self.check_origins()
        self.application_file.write_bytes(b'VALUE = "modified"\n')
        with self.assertRaisesRegex(AssertionError, 'changed while running'):
            self.check_origins()

    def test_origin_record_cannot_retarget_equal_bytes(self):
        replacement = self.site / 'carr_library/different.py'
        replacement.write_bytes(self.application_file.read_bytes())
        self.origins['carr_library.application']['path'] = str(replacement)
        with self.assertRaisesRegex(AssertionError, 'changed while running'):
            self.check_origins()

    def test_missing_ordinary_file_is_a_hard_failure(self):
        self.application_file.unlink()
        with self.assertRaises(FileNotFoundError):
            self.check_origins()

    def test_installed_directory_cannot_overlap_either_checkout(self):
        for checkout in (self.application, self.qualification):
            with self.subTest(checkout=str(checkout)):
                with self.assertRaisesRegex(AssertionError, 'overlaps'):
                    GUARD(self.environment, (checkout, self.environment),
                          self.origins, modules=self.modules)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(InstalledOriginGuardContracts)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != 13:
        raise SystemExit(1)
