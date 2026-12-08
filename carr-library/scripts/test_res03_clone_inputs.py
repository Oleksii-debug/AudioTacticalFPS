import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from res03_clone_inputs import admit_pair, private_paths, select_pair


def local(path, *, must_exist=True):
    return Path(path).resolve(strict=must_exist)


class CloneInputsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.a = self.root / 'a' / 'manifest.json'
        self.b = self.root / 'b' / 'manifest.json'
        for path in (self.a, self.b):
            path.parent.mkdir()
            path.write_text('{}')
        self.output = self.root / 'output'

    def paths(self, a=None, b=None, output=None):
        return private_paths((a or self.a, b or self.b), output or self.output, self.repo, local)

    def test_private_paths(self):
        self.assertEqual(self.paths(), ((self.a, self.b), self.output))
        self.assertFalse(self.output.exists())

    def test_noncanonical_path_inputs(self):
        # Windows TEMP can use an 8.3 alias; callers may also pass dot-dot paths.
        # Compare the resolved identities, not the spellings returned by TEMP.
        a = self.a.parent / '..' / self.a.parent.name / self.a.name
        out = self.a.parent / '..' / self.output.name
        self.assertEqual(self.paths(a=a, output=out), ((self.a, self.b), self.output))
        self.assertFalse(self.output.exists())

    def test_duplicate_path(self):
        with self.assertRaises(ValueError):
            self.paths(b=self.a)

    def test_checkout_output(self):
        with self.assertRaises(ValueError):
            self.paths(output=self.repo / 'out')

    def test_checkout_manifest(self):
        a = self.repo / 'manifest.json'
        a.write_text('{}')
        with self.assertRaises(ValueError):
            self.paths(a=a)

    def test_profile_output_overlap(self):
        with self.assertRaises(ValueError):
            self.paths(output=self.a.parent / 'out')

    def test_existing_output(self):
        self.output.mkdir()
        with self.assertRaises(ValueError):
            self.paths()

    def manifest(self, reference, **kwargs):
        data = dict(personal_noncommercial=True, settings={'owner_authorized': True, 'languages': ['en', 'uk']},
                    files={'sample.wav': reference}, verify=lambda **kw: kw['require_complete'])
        data.update(kwargs)
        return NS(**data)

    def admit(self, a, b):
        def load(path, *, engine):
            self.assertEqual(engine, 'kx47-omnivoice')
            return a if path == self.a else b
        return admit_pair((self.a, self.b), load)

    def test_distinct_approved_references(self):
        a, b = self.manifest('a'), self.manifest('b')
        self.assertEqual(self.admit(a, b), ((a, b), (True, True)))

    def test_same_reference(self):
        with self.assertRaises(ValueError):
            self.admit(self.manifest('a'), self.manifest('a'))

    def test_missing_consent_language_or_terms(self):
        for changes in (dict(personal_noncommercial=False), dict(settings={'owner_authorized': False, 'languages': ['uk']}),
                        dict(settings={'owner_authorized': True, 'languages': ['en']}), dict(files={})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.admit(self.manifest('a'), self.manifest('b', **changes))

    def test_manifest_verification_failure_propagates(self):
        def reject(**kwargs):
            raise RuntimeError('changed bytes')
        with self.assertRaises(RuntimeError):
            self.admit(self.manifest('a'), self.manifest('b', verify=reject))

    def voice(self, profile, **kwargs):
        data = dict(engine='local-' + profile, id=profile + ':voice', languages=('en', 'uk'), controls=('volume',))
        data.update(kwargs)
        return NS(**data)

    def test_select_in_profile_order(self):
        a, b = self.voice('a'), self.voice('b')
        self.assertEqual(select_pair([b, self.voice('c'), a], [NS(id='a'), NS(id='b')]), (a, b))

    def test_reject_duplicate_profiles_or_voices(self):
        a, b = self.voice('a'), self.voice('b', id='a:voice')
        for voices, profiles in (([a, b], [NS(id='a'), NS(id='a')]), ([a, b], [NS(id='a'), NS(id='b')]),
                                 ([a, a, self.voice('b')], [NS(id='a'), NS(id='b')])):
            with self.subTest(profiles=profiles), self.assertRaises(ValueError):
                select_pair(voices, profiles)

    def test_reject_wrong_language_or_controls(self):
        for changes in (dict(languages=('en',)), dict(controls=())):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                select_pair([self.voice('a'), self.voice('b', **changes)], [NS(id='a'), NS(id='b')])


if __name__ == '__main__':
    unittest.main()
