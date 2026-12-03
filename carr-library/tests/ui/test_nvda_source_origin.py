"""Source/installed origin boundaries for the native NVDA harness.

These stdlib tests use synthetic metadata/module files. They do not execute
NVDA, production widgets, a synthesizer or an installed application.
"""
import importlib.util
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_nvda_reader_smoke.py'
spec = importlib.util.spec_from_file_location('nvda_source_origin_contract', SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ApplicationIdentityTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.checkout = Path(temporary.name)
        self.project = self.checkout / 'pyproject.toml'
        self.project.write_text('[project]\nname = "universal-research-library"\nversion = "0.0.0+source"\n',
                                encoding='utf-8')

    def test_source_version_works_without_an_installed_distribution(self):
        with patch.object(probe.importlib.metadata, 'distributions', return_value=[]) as distributions, \
             patch.object(probe.importlib.metadata, 'version', side_effect=probe.importlib.metadata.PackageNotFoundError) as installed:
            identity = probe.application_identity('source', checkout=self.checkout, require_uninstalled=True)
        self.assertEqual(dict(product_version='0.0.0+source', application_installed=False,
                              source_uninstalled_required=True), identity)
        distributions.assert_called_once_with(name='universal-research-library')
        installed.assert_not_called()

    def test_explicit_source_only_mode_refuses_an_installed_application(self):
        with patch.object(probe.importlib.metadata, 'distributions', return_value=[object()]), \
             self.assertRaisesRegex(AssertionError, 'remain uninstalled'):
            probe.application_identity('source', checkout=self.checkout, require_uninstalled=True)

    def test_existing_source_mode_honestly_records_an_installed_distribution(self):
        with patch.object(probe.importlib.metadata, 'distributions', return_value=[object()]), \
             patch.object(probe.importlib.metadata, 'version') as installed:
            identity = probe.application_identity('source', checkout=self.checkout)
        self.assertEqual(dict(product_version='0.0.0+source', application_installed=True,
                              source_uninstalled_required=False), identity)
        installed.assert_not_called()

    def test_source_metadata_must_identify_this_application_and_an_explicit_version(self):
        documents = (
            '',
            'project = []',
            '[project]\nname = "other-application"\nversion = "1.0"',
            '[project]\nname = "universal-research-library"',
            '[project]\nname = "universal-research-library"\nversion = true',
            '[project]\nname = "universal-research-library"\nversion = ""',
        )
        for document in documents:
            with self.subTest(document=document):
                self.project.write_text(document, encoding='utf-8')
                with patch.object(probe.importlib.metadata, 'distributions', return_value=[]), \
                     self.assertRaises(AssertionError):
                    probe.application_identity('source', checkout=self.checkout)

    def test_installed_mode_preserves_its_distribution_version_contract(self):
        self.project.unlink()
        with patch.object(probe.importlib.metadata, 'version', return_value='1.2.3') as installed, \
             patch.object(probe.importlib.metadata, 'distributions', return_value=[object()]) as distributions:
            identity = probe.application_identity('installed', checkout=self.checkout)
        self.assertEqual(dict(product_version='1.2.3', application_installed=True,
                              source_uninstalled_required=False), identity)
        installed.assert_called_once_with('universal-research-library')
        distributions.assert_called_once_with(name='universal-research-library')

    def test_installed_mode_cannot_claim_uninstalled_acceptance(self):
        with patch.object(probe.importlib.metadata, 'version') as installed, \
             patch.object(probe.importlib.metadata, 'distributions') as distributions, \
             self.assertRaisesRegex(AssertionError, 'cannot require an uninstalled'):
            probe.application_identity('installed', checkout=self.checkout, require_uninstalled=True)
        installed.assert_not_called()
        distributions.assert_not_called()

    def test_unknown_mode_does_not_fall_back_to_installed_metadata(self):
        with patch.object(probe.importlib.metadata, 'version') as installed, \
             patch.object(probe.importlib.metadata, 'distributions') as distributions, \
             self.assertRaises(AssertionError):
            probe.application_identity('unknown', checkout=self.checkout)
        installed.assert_not_called()
        distributions.assert_not_called()


class ImportedModuleOriginTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.checkout = Path(temporary.name)
        self.installed = self.checkout / 'installed'
        self.modules = {}
        names = ('carr_library', 'bootstrap', 'carr_library.application',
                 'carr_library.ui.desktop_app', 'carr_library.ui.reading_desk',
                 'carr_library.ui.reading_shortcuts', 'carr_library.reader.reading_desk',
                 'carr_library.reader.reading_state')
        for name in names:
            parts = name.split('.')
            package = parts[0]
            directory = self.checkout / ('src/carr_library' if package == 'carr_library' else 'bootstrap')
            relative = Path('__init__.py') if len(parts) == 1 else Path(*parts[1:]).with_suffix('.py')
            filename = directory / relative
            filename.parent.mkdir(parents=True, exist_ok=True)
            filename.write_text('# Synthetic origin fixture for ' + name + '\n', encoding='utf-8')
            module = ModuleType(name)
            module.__file__ = str(filename)
            if len(parts) == 1:
                module.__path__ = [str(directory)]
            self.modules[name] = module

    def observe(self, mode):
        # The oracle reads this module inventory directly. No native observation
        # or application import is replaced or reported as having executed.
        with patch.object(probe, 'CHECKOUT', self.checkout), \
             patch.object(probe.sys, 'modules', self.modules), \
             patch.object(probe.sysconfig, 'get_paths', return_value={'purelib': str(self.installed)}):
            return probe.module_origins(mode)

    def test_source_origin_includes_the_actual_bootstrap_package_bytes(self):
        hashes = self.observe('source')
        self.assertEqual(set(self.modules), set(hashes))
        filename = self.checkout / 'bootstrap/__init__.py'
        self.assertEqual(probe.sha256(filename.read_bytes()).hexdigest(), hashes['bootstrap'])

    def test_bootstrap_from_another_location_is_rejected_even_with_identical_bytes(self):
        other = self.checkout / 'other-bootstrap/__init__.py'
        other.parent.mkdir()
        shutil.copyfile(self.checkout / 'bootstrap/__init__.py', other)
        self.modules['bootstrap'].__file__ = str(other)
        with self.assertRaisesRegex(AssertionError, 'Unexpected product module origin: bootstrap'):
            self.observe('source')

    def test_installed_bootstrap_bytes_must_match_the_selected_source(self):
        for name, module in self.modules.items():
            source = Path(module.__file__)
            package = name.split('.')[0]
            source_root = self.checkout / ('src/carr_library' if package == 'carr_library' else 'bootstrap')
            destination = self.installed / package / source.relative_to(source_root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
            module.__file__ = str(destination)
            if hasattr(module, '__path__'):
                module.__path__ = [str(self.installed / package)]
        self.assertEqual(set(self.modules), set(self.observe('installed')))
        (self.installed / 'bootstrap/__init__.py').write_text('# Changed installed bootstrap\n', encoding='utf-8')
        with self.assertRaisesRegex(AssertionError, 'Executed product bytes differ.*bootstrap'):
            self.observe('installed')


if __name__ == '__main__':
    unittest.main()
