"""Pin both public carriers without touching the old Ukrainian default."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[2] / 'scripts/prepare_piper_studio_runtime.py'
spec = importlib.util.spec_from_file_location('public_piper_carriers', path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class CarrierPackTests(unittest.TestCase):
    def test_existing_uk_default_is_unchanged(self):
        assets, extra, revision, _, license_id, locale, _, speakers, marker = probe.carrier_pack('uk')
        self.assertIs(assets, probe.ASSETS)
        self.assertEqual(extra, probe.EXTRA)
        self.assertEqual(revision, probe.REVISION)
        self.assertEqual((license_id, locale, speakers, marker),
                         ('CC0-1.0', 'uk-UA', [0, 1, 2], '* License: CC0'))

    def test_english_exact_physical_pins(self):
        assets, extra, revision, model, license_id, locale, _, speakers, marker = probe.carrier_pack('en')
        self.assertEqual(revision, '0c9c5d340496a47205a799eb046aab69334a88e9')
        self.assertEqual((model, license_id, locale, speakers, marker),
            ('rhasspy/en_US-ljspeech-medium', 'MIT', 'en-US', None, '* License: public domain'))
        self.assertEqual([assets[x][0] for x in extra[:3]], [63531379, 4972, 517])
        self.assertEqual(assets[extra[0]][1], '6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22')
        self.assertEqual(assets[extra[1]][1], '141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860')
        self.assertEqual(assets[extra[2]][1], 'fbee1529c89d36b3fe76d7e9f3f832dce17f44900a52d76a9bda735654766b4d')
        self.assertEqual(assets['piper_windows_amd64.zip'], probe.ASSETS['piper_windows_amd64.zip'])
        self.assertNotEqual(assets['MODEL_CARD'], probe.ASSETS['MODEL_CARD'])

    def test_manifest_distinguishes_single_and_multi_speaker(self):
        for language in ('en', 'uk'):
            _, extra, _, _, _, locale, name, speakers, _ = probe.carrier_pack(language)
            settings = probe.carrier_settings('piper.exe', extra, locale, name, speakers)
            if language == 'en':
                self.assertNotIn('speaker_ids', settings)
            else:
                self.assertEqual(settings['speaker_ids'], [0, 1, 2])

    def test_no_english_download_or_output_without_explicit_terms(self):
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / 'new'
            with patch.object(probe, 'acquire', side_effect=AssertionError('unexpected acquisition')):
                with self.assertRaises(SystemExit) as exc:
                    probe.main(['--language', 'en', '--destination', str(target)])
            self.assertEqual(exc.exception.code, 2)
            self.assertFalse(target.exists())

    def test_local_asset_is_checked_against_selected_pin(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            supplied, output = root / 'supplied', root / 'output'
            supplied.mkdir(); output.mkdir()
            (supplied / 'MODEL_CARD').write_bytes(b'exact')
            assets = {'MODEL_CARD': (5, hashlib.sha256(b'exact').hexdigest(), 'https://unused.invalid/')}
            with patch.object(probe.urllib.request, 'urlopen', side_effect=AssertionError('network')):
                self.assertEqual(probe.acquire('MODEL_CARD', output, supplied, assets=assets).read_bytes(), b'exact')
                (output / 'MODEL_CARD').unlink()
                (supplied / 'MODEL_CARD').write_bytes(b'wrong')
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    probe.acquire('MODEL_CARD', output, supplied, assets=assets)

    def test_unsupported_pack_is_not_silently_substituted(self):
        with self.assertRaisesRegex(ValueError, 'reviewed public Piper carrier'):
            probe.carrier_pack('fr')


if __name__ == '__main__':
    unittest.main()
