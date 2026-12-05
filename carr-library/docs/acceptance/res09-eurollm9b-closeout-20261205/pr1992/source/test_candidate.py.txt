import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import candidate


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(os.environ['RES09_DONOR'])
        cls.probe = candidate.load_donor(cls.path)

    def test_exact_pin(self):
        self.assertEqual(self.probe.MODEL, candidate.MODEL)
        self.assertEqual(self.probe.MODEL[1], 5582838496)
        self.assertEqual(self.probe.MODEL[2], '785a3b2883532381704ef74f866f822f179a931801d1ed1cf12e6deeb838806b')
        self.assertTrue(self.probe.MODEL[3].endswith('/' + candidate.MODEL_REVISION + '/' + candidate.MODEL_NAME))
        self.assertEqual(self.probe.CORPUS_SHA, '5cd0962f763092ceeb46ac569a17878abe9f28fdd03ced688c313ee63d32f06c')
        self.assertEqual(self.probe.RUNTIME[2], '66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5')

    def test_changed_donor_refused_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'probe.py'
            path.write_bytes(self.path.read_bytes() + b'\nraise RuntimeError("must not execute")\n')
            with self.assertRaisesRegex(ValueError, 'has changed'):
                candidate.load_donor(path)

    def test_both_directions_and_wrong_model_refusal(self):
        for direction in ('en-uk', 'uk-en'):
            with self.subTest(direction=direction):
                request = self.probe.wire('QX-17 42\n\nТест', direction)
                self.assertEqual(request['model'], candidate.MODEL_ALIAS)
                receipt = dict(index=0, content='Text', model=candidate.MODEL_ALIAS,
                               prompt=self.probe.expected_echo(request['prompt']), stop=True,
                               stop_type='eos', stopping_word='', truncated=False,
                               tokens_evaluated=40, tokens_predicted=5,
                               generation_settings=dict(max_tokens=512, temperature=0, seed=42,
                                   top_k=1, top_p=1, min_p=0, repeat_penalty=1,
                                   ignore_eos=False, stream=False, stop=[]))
                raw = lambda: json.dumps(receipt).encode()
                self.assertEqual(self.probe.accept(raw(), request), 'Text')
                receipt['model'] = 'eurollm-1.7b-instruct-q8_0-diagnostic'
                with self.assertRaises(ValueError):
                    self.probe.accept(raw(), request)
                receipt['model'] = candidate.MODEL_ALIAS
                receipt['prompt'] = receipt['prompt'].replace('QX-17', 'QX-18')
                with self.assertRaises(ValueError):
                    self.probe.accept(raw(), request)

    def test_exact_echo_rejects_legacy_spacing_and_other_changes(self):
        for direction in ('en-uk', 'uk-en'):
            request = self.probe.wire('QX-17 42\n\nТест', direction)
            exact = '<s>' + request['prompt']
            self.assertEqual(self.probe.expected_echo(request['prompt']), exact)
            receipt = dict(index=0, content='Text', model=candidate.MODEL_ALIAS,
                           prompt=exact, stop=True, stop_type='eos', stopping_word='',
                           truncated=False, tokens_evaluated=40, tokens_predicted=5,
                           generation_settings=dict(max_tokens=512, temperature=0, seed=42,
                               top_k=1, top_p=1, min_p=0, repeat_penalty=1,
                               ignore_eos=False, stream=False, stop=[]))
            self.assertEqual(self.probe.accept(json.dumps(receipt).encode(), request), 'Text')
            for invalid in (exact.replace('<|im_start|>', '<|im_start|> '),
                            exact[3:], exact.replace('QX-17', 'QX-18'),
                            exact + ' ', exact.replace('42', '43')):
                with self.subTest(direction=direction, invalid=invalid):
                    receipt['prompt'] = invalid
                    with self.assertRaises(ValueError):
                        self.probe.accept(json.dumps(receipt).encode(), request)

    def test_delegation_keeps_explicit_download_flag(self):
        import sys
        seen = []
        with patch.object(candidate, 'load_donor', return_value=type('M', (), {'main': lambda: seen.append(sys.argv[:])})), patch.object(sys, 'argv', ['candidate.py', '--donor', str(self.path), '--corpus', 'corpus', '--output', 'output']):
            candidate.main()
            self.assertEqual(sys.argv[1], '--donor')
        self.assertEqual(seen, [['candidate.py', '--corpus', 'corpus', '--output', 'output']])


if __name__ == '__main__':
    unittest.main()
