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
                    files=(('sample.wav', reference),), verify=lambda **kw: kw['require_complete'])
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
                        dict(settings={'owner_authorized': True, 'languages': ['en']}), dict(files=())):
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



class RealManifestContractTests(unittest.TestCase):
    """Use the production loader and complete inventory, not a dict-shaped fake."""

    def setUp(self):
        from carr_library.audio.model_manifest import LocalModelManifest
        self.load = LocalModelManifest.load
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve(strict=True)

    def profile(self, name, marker):
        import hashlib
        import json
        import wave
        folder = self.root / name
        folder.mkdir()
        with wave.open(str(folder / 'sample.wav'), 'wb') as audio:
            audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(marker.to_bytes(2, 'little', signed=True) * 240)
        (folder / 'sample.txt').write_text('Synthetic fixture', encoding='utf-8')
        files = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in folder.iterdir()}
        manifest = folder / 'manifest.json'
        manifest.write_text(json.dumps(dict(schema_version=1, engine='kx47-omnivoice',
            model_id=name, revision='a' * 40, license='synthetic-test-only',
            files=files, settings=dict(owner_authorized=True, languages=['uk']),
            license_accepted=True, trusted_weights=True, personal_noncommercial=True)),
            encoding='utf-8')
        return manifest

    def test_real_loaded_pair(self):
        a, b = self.profile('a', 100), self.profile('b', 200)
        pair, inventories = admit_pair((a, b), self.load)
        self.assertTrue(all(isinstance(m.files, tuple) for m in pair))
        self.assertEqual([i['files'] for i in inventories], [2, 2])
        self.assertEqual([m.path for m in pair], [a, b])

    def test_real_duplicate_audio(self):
        a, b = self.profile('a', 100), self.profile('b', 100)
        with self.assertRaisesRegex(ValueError, 'distinct reference'):
            admit_pair((a, b), self.load)

    def test_real_changed_asset(self):
        a, b = self.profile('a', 100), self.profile('b', 200)
        (b.parent / 'sample.txt').write_text('Changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Checksum mismatch'):
            admit_pair((a, b), self.load)


if __name__ == '__main__':
    unittest.main()
