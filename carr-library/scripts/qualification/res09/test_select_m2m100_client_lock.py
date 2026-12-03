"""Regression checks for the actual client selector and reused strict lock parser."""
from __future__ import annotations

import argparse
from pathlib import Path
import runpy
import tempfile
import unittest


HELPER = runpy.run_path(str(Path(__file__).with_name("select_m2m100_client_lock.py")))
APPLICATION_ROOT = None


class ClientLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.requirements, cls.pins, parser = HELPER["application_inputs"](APPLICATION_ROOT)
        cls.read_lock = staticmethod(parser)

    def parse(self, text):
        with tempfile.TemporaryDirectory(prefix="m2m-client-lock-") as temporary:
            path = Path(temporary) / "requirements.lock"
            path.write_text(text, encoding="utf-8")
            return self.read_lock(path)

    def select(self, requirements=None, pins=None):
        return HELPER["select_client_pins"](
            self.requirements if requirements is None else requirements,
            self.pins if pins is None else pins,
        )

    def test_actual_full_lock_and_selected_closure_have_no_dropped_rows(self):
        expected_all = {
            "comtypes", "defusedxml", "filelock", "lxml", "numpy", "pillow",
            "platformdirs", "pypdf", "pypdfium2", "python-docx", "typing-extensions",
            "wxpython", "bibtexparser", "pylatexenc", "quickjs-ng",
            "cryptography", "cffi", "pycparser",
        }
        self.assertEqual(set(self.pins), expected_all)
        original = {name: (version, set(hashes)) for name, (version, hashes) in self.pins.items()}
        selected = self.select()
        self.assertEqual(set(selected), set(HELPER["CLOSURE"]))
        self.assertEqual(len(selected), 12)
        for name in set(selected) - {"quickjs-ng"}:
            self.assertEqual(selected[name], original[name])
        self.assertEqual(selected["quickjs-ng"], (
            "0.18.0.2", {"46f6d9e0340a00e091b07b34000ad88fcc647e39f65302b74bbfb3603e96f378"}))
        self.assertEqual(self.pins, original, "selection must not mutate original pins")

    def test_contiguous_rows_and_backslash_blocks_preserve_every_hash(self):
        a, b, c = "a" * 64, "b" * 64, "c" * 64
        lines = [
            "alpha==1.0 \\",
            "    --hash=sha256:" + a + " \\",
            "    --hash=sha256:" + b,
            "beta==2.0 --hash=sha256:" + c,
            "Gamma_Delta==3.0 \\",
            "    --hash=sha256:" + a,
        ]
        self.assertEqual(self.parse("\n".join(lines) + "\n"), {
            "alpha": ("1.0", {a, b}), "beta": ("2.0", {c}),
            "gamma-delta": ("3.0", {a}),
        })

    def test_blank_lines_and_comments_do_not_change_contiguous_requirements(self):
        a, b = "a" * 64, "b" * 64
        contiguous = "alpha==1 --hash=sha256:" + a + "\nbeta==2 --hash=sha256:" + b + "\n"
        spaced = "# preface\n\nalpha==1 \\\n# comment inside continuation\n"
        spaced += "    --hash=sha256:" + a + "\n\n  # between entries\n"
        spaced += "beta==2 --hash=sha256:" + b + "\n"
        self.assertEqual(self.parse(contiguous), self.parse(spaced))
        self.assertEqual(len(self.parse(spaced)), 2)

    def test_selected_serialization_roundtrips_all_twelve_rows_and_hashes(self):
        selected = self.select()
        serialized = HELPER["serialize_pins"](selected)
        self.assertEqual(self.parse(serialized), selected)
        self.assertEqual(len(serialized.splitlines()), 12)
        self.assertEqual(serialized.count("--hash=sha256:"),
                         sum(len(hashes) for _, hashes in selected.values()))

    def test_missing_client_dependency_is_rejected(self):
        for missing in ("lxml", "typing-extensions", "pypdf", "quickjs-ng"):
            with self.subTest(missing=missing):
                reduced = {name: value for name, value in self.pins.items() if name != missing}
                with self.assertRaisesRegex(ValueError, "lacks the exact base closure"):
                    self.select(pins=reduced)

    def test_changed_exact_client_version_is_rejected(self):
        changed = dict(self.pins)
        changed["lxml"] = ("6.2.1", self.pins["lxml"][1])
        with self.assertRaisesRegex(ValueError, "changed client dependency pin"):
            self.select(pins=changed)

    def test_reused_parser_retains_its_negative_guards(self):
        digest = "a" * 64
        invalid = [
            "alpha==1 \\\n",
            "alpha==1\n",
            "alpha==1 --hash=sha256:" + digest + "\nalpha==1 --hash=sha256:" + digest,
            "alpha==1 --hash=sha256:" + digest + " --index-url=https://example.invalid/",
            "alpha>=1 --hash=sha256:" + digest,
        ]
        for text in invalid:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    self.parse(text)

    def test_changed_or_duplicate_application_roots_are_rejected(self):
        candidates = [
            list(self.requirements[:-1]),
            list(self.requirements) + [self.requirements[0]],
            [text.replace("pypdf==7.1.1", "pypdf==7.1.2") for text in self.requirements],
            [text.replace("pypdf==7.1.1", "pypdf>=7.1.1") for text in self.requirements],
        ]
        for requirements in candidates:
            with self.subTest(requirements=requirements):
                with self.assertRaises(ValueError):
                    self.select(requirements=requirements)

    def test_unreviewed_original_quickjs_hash_is_rejected(self):
        changed = dict(self.pins)
        changed["quickjs-ng"] = ("0.18.0.2", {"0" * 64})
        with self.assertRaisesRegex(ValueError, "unexpected original quickjs-ng"):
            self.select(pins=changed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-root", type=Path, required=True)
    arguments = parser.parse_args()
    APPLICATION_ROOT = arguments.application_root
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ClientLockTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun != 9 or result.skipped or not result.wasSuccessful():
        raise SystemExit("client-lock regression gate failed or did not run all nine cases")
    print("PASS: nine complete client-lock regression cases, zero failures/skips")
