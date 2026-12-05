"""Portable owned-installed admission contracts; no Windows or audio result."""
from contextlib import contextmanager, ExitStack
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


research = load("installed_research_subject", ROOT / "tests/ui/native_nvda_research_smoke.py")
support = load("installed_research_support", ROOT / "scripts/windows_nvda_reader_smoke.py")


class OwnedInstalledOptionsTests(unittest.TestCase):
    def options(self, **changes):
        value = dict(mode="installed", owned_source_receipt=Path("owned-runtime.json"),
                     source=Path("exact-checkout"), source_commit="a" * 40,
                     speech_output="espeak")
        value.update(changes)
        return SimpleNamespace(**value)

    def test_explicit_installed_request_retains_exact_checkout_and_signed_runtime(self):
        self.assertTrue(research.owned_source_options(self.options()))

    def test_installed_request_cannot_fall_back_without_any_required_identity(self):
        for field in ("owned_source_receipt", "source", "source_commit"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                research.owned_source_options(self.options(**{field: None}))

    def test_generated_text_cannot_qualify_the_owned_installed_route(self):
        with self.assertRaisesRegex(ValueError, "genuine eSpeak"):
            research.owned_source_options(self.options(speech_output="text"))

    def test_unknown_or_non_string_modes_are_rejected(self):
        for mode in ("wheel", "installed\n", True, False, 1, []):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                research.owned_source_options(self.options(mode=mode))

    def test_nonliteral_commit_cannot_reach_owned_runtime_preparation(self):
        for commit in ("latest", "A" * 40, "a" * 39, "a" * 40 + "\n", True, 1):
            with self.subTest(commit=commit), self.assertRaises(ValueError):
                research.owned_source_options(self.options(source_commit=commit))

    def test_original_owned_source_default_and_explicit_source_remain_available(self):
        for mode in (None, "source"):
            self.assertTrue(research.owned_source_options(self.options(mode=mode)))


class OwnedImportOriginTests(unittest.TestCase):
    @contextmanager
    def fixture(self, mode="installed", installed_distribution=None):
        with TemporaryDirectory() as temporary, ExitStack() as stack:
            root = Path(temporary).resolve(strict=True)
            checkout, prefix = root / "checkout", root / "environment"
            purelib = prefix / "Lib/site-packages"
            source_roots = {"bootstrap": checkout / "bootstrap",
                            "carr_library": checkout / "src/carr_library"}
            installed_roots = {name: purelib / name for name in source_roots}
            for name in source_roots:
                content = ("# Exact synthetic " + name + " package.\n").encode()
                for directory in (source_roots[name], installed_roots[name]):
                    directory.mkdir(parents=True)
                    (directory / "__init__.py").write_bytes(content)
            (checkout / "pyproject.toml").write_text(
                '[project]\nname="universal-research-library"\nversion="0.2.0.dev3"\n',
                encoding="utf-8")
            selected = installed_roots if mode == "installed" else source_roots
            specifications = {name: SimpleNamespace(origin=str(directory / "__init__.py"),
                              submodule_search_locations=[str(directory)])
                              for name, directory in selected.items()}
            modules = {name: SimpleNamespace(__file__=str(directory / "__init__.py"),
                       __path__=[str(directory)]) for name, directory in selected.items()}
            imported = Mock(side_effect=lambda name: modules[name])
            path = [str(purelib), "unchanged-other-entry"]
            fake_sys = SimpleNamespace(prefix=str(prefix), path=path, modules=modules)
            installed = mode == "installed" if installed_distribution is None else installed_distribution
            stack.enter_context(patch.object(research, "sys", fake_sys))
            stack.enter_context(patch.object(support, "sys", fake_sys))
            stack.enter_context(patch.object(support, "CHECKOUT", checkout))
            stack.enter_context(patch.object(research.sysconfig, "get_paths", return_value={"purelib": str(purelib)}))
            stack.enter_context(patch.object(research.importlib.util, "find_spec",
                                            side_effect=lambda name: specifications.get(name)))
            stack.enter_context(patch.object(research.importlib, "import_module", imported))
            stack.enter_context(patch.object(support.importlib.metadata, "distributions",
                                            return_value=[object()] if installed else []))
            stack.enter_context(patch.object(support.importlib.metadata, "version", return_value="0.2.0.dev3"))
            yield SimpleNamespace(checkout=checkout, prefix=prefix, purelib=purelib,
                                  sources=source_roots, installed=installed_roots,
                                  specifications=specifications, modules=modules,
                                  imported=imported, path=path, fake_sys=fake_sys)

    def test_installed_roots_and_exact_bytes_pass_without_any_source_path_injection(self):
        with self.fixture() as f:
            before = list(f.path)
            hashes = research.bind_owned_imports(support, "installed")
            self.assertEqual(set(hashes), {"bootstrap", "carr_library"})
            self.assertEqual(f.path, before)
            self.assertEqual([call.args[0] for call in f.imported.call_args_list],
                             ["bootstrap", "carr_library"])

    def test_installed_marker_does_not_authorize_source_package_execution(self):
        with self.fixture() as f:
            spec = f.specifications["carr_library"]
            spec.origin = str(f.sources["carr_library"] / "__init__.py")
            spec.submodule_search_locations = [str(f.sources["carr_library"])]
            before = list(f.path)
            with self.assertRaisesRegex(AssertionError, "package origin"):
                research.bind_owned_imports(support, "installed")
            f.imported.assert_not_called()
            self.assertEqual(f.path, before)

    def test_foreign_interpreter_directory_is_rejected_before_root_imports(self):
        with self.fixture() as f:
            f.fake_sys.prefix = str(f.checkout)
            with self.assertRaisesRegex(AssertionError, "selected interpreter"):
                research.bind_owned_imports(support, "installed")
            f.imported.assert_not_called()

    def test_missing_namespace_or_foreign_package_search_roots_are_refused(self):
        for change in ("missing", "namespace", "extra-search-root", "foreign-origin"):
            with self.subTest(change=change), self.fixture() as f:
                spec = f.specifications["carr_library"]
                if change == "missing":
                    del f.specifications["carr_library"]
                elif change == "namespace":
                    spec.origin = None
                elif change == "extra-search-root":
                    spec.submodule_search_locations.append(str(f.sources["carr_library"]))
                else:
                    spec.origin = str(f.installed["bootstrap"] / "__init__.py")
                with self.assertRaisesRegex(AssertionError, "package origin"):
                    research.bind_owned_imports(support, "installed")
                f.imported.assert_not_called()

    def test_changed_installed_package_root_bytes_are_refused_before_execution(self):
        with self.fixture() as f:
            (f.installed["carr_library"] / "__init__.py").write_bytes(b"# Changed package.\n")
            with self.assertRaisesRegex(AssertionError, "package bytes"):
                research.bind_owned_imports(support, "installed")
            f.imported.assert_not_called()

    def test_actual_imported_module_cannot_relabel_its_source_origin_after_spec_admission(self):
        with self.fixture() as f:
            f.modules["carr_library"].__file__ = str(f.sources["carr_library"] / "__init__.py")
            f.modules["carr_library"].__path__ = [str(f.sources["carr_library"])]
            with self.assertRaisesRegex(AssertionError, "Unexpected product module origin"):
                research.bind_owned_imports(support, "installed")

    def test_loaded_product_submodule_bytes_are_checked_by_the_real_origin_verifier(self):
        with self.fixture() as f:
            for directory in (f.sources["carr_library"], f.installed["carr_library"]):
                (directory / "application.py").write_bytes(b"# Original application.\n")
            origin = f.installed["carr_library"] / "application.py"
            origin.write_bytes(b"# Different application.\n")
            f.modules["carr_library.application"] = SimpleNamespace(__file__=str(origin))
            with self.assertRaisesRegex(AssertionError, "Executed product bytes differ"):
                research.bind_owned_imports(support, "installed")

    def test_installed_mode_requires_an_actual_installed_distribution(self):
        with self.fixture(installed_distribution=False) as f:
            with self.assertRaisesRegex(AssertionError, "actual application distribution"):
                research.bind_owned_imports(support, "installed")
            f.imported.assert_not_called()

    def test_source_mode_still_refuses_an_installed_distribution(self):
        with self.fixture(mode="source", installed_distribution=True) as f:
            before = list(f.path)
            with self.assertRaisesRegex(AssertionError, "remain uninstalled"):
                research.bind_owned_imports(support, "source")
            f.imported.assert_not_called()
            self.assertEqual(f.path, before)

    def test_uninstalled_source_mode_retains_exact_source_roots(self):
        with self.fixture(mode="source") as f:
            hashes = research.bind_owned_imports(support, "source")
            self.assertEqual(set(hashes), {"bootstrap", "carr_library"})
            self.assertEqual(f.path[:2], [str(f.checkout / "src"), str(f.checkout)])

    def test_unknown_mode_is_refused_before_touching_any_import_path(self):
        with self.fixture() as f:
            before = list(f.path)
            with self.assertRaisesRegex(AssertionError, "Unknown"):
                research.bind_owned_imports(support, "wheel")
            self.assertEqual(f.path, before)
            f.imported.assert_not_called()


class ProductCommitAdmissionTests(unittest.TestCase):
    def test_actual_runtime_admission_rejects_another_checkout_before_reading_receipt(self):
        native_sys = SimpleNamespace(platform="win32", flags=SimpleNamespace(isolated=1),
                                     dont_write_bytecode=True)
        environment = dict(GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted", RUNNER_OS="Windows")
        with patch.object(support, "sys", native_sys), patch.dict(support.os.environ, environment), \
             patch.object(support.subprocess, "check_output", return_value="b" * 40 + "\n") as git:
            with self.assertRaisesRegex(AssertionError, "checkout differs"):
                support.admit_owned_runtime(Path("receipt-must-not-be-read.json"), "a" * 40)
        self.assertEqual(git.call_args.args[0], ["git", "--no-replace-objects", "rev-parse", "HEAD"])

    def test_preparer_accepts_an_explicit_product_commit_without_relabelling_the_run(self):
        script = (ROOT / "scripts/prepare_nvda_acceptance.ps1").read_text(encoding="utf-8")
        self.assertIn('[string]$SourceCommit = $env:GITHUB_SHA,', script)
        self.assertEqual(script.count('$env:GITHUB_SHA'), 1)
        self.assertIn('--source-commit $SourceCommit --installer', script)
        self.assertIn('$prepared.source_commit -cne $SourceCommit', script)
        self.assertIn('source_commit = $SourceCommit', script)
        self.assertIn("run_id = $env:GITHUB_RUN_ID", script)
        self.assertIn("run_attempt = $env:GITHUB_RUN_ATTEMPT", script)

    def test_preparer_rejects_wrong_checkout_before_installing_its_audio_device(self):
        script = (ROOT / "scripts/prepare_nvda_acceptance.ps1").read_text(encoding="utf-8")
        guard = script.index("if (-not $CleanupAudio) {")
        validation = script.index("$SourceCommit -cnotmatch '^[0-9a-f]{40}$'", guard)
        git = script.index('git --no-replace-objects -C $productCheckout rev-parse HEAD', validation)
        self.assertIn('$actualSource[0] -cne $SourceCommit', script[git:git + 300])
        self.assertLess(git, script.index('\nInitialize-OwnedAudioEndpoint\n'))
        self.assertIn('if ($CleanupAudio) {\n    Remove-OwnedAudioEndpoint\n    exit 0\n}', script)


if __name__ == "__main__":
    unittest.main()
