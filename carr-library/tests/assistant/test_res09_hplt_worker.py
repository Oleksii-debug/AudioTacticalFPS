"""Explicit synthetic tokenizer/translator boundary tests; no quality claim."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hplt_worker as subject


class Tokenizer:
    def encode(self, text, **options):
        if 'UNREPRESENTABLE' in text:
            return ['<unk>']
        return list(text)
    def decode(self, values):
        return ''.join(values)


class Translator:
    def __init__(self, *, end=True):
        self.calls = []
        self.end = end
    def translate_batch(self, batch, **options):
        self.calls.append((batch, options))
        tokens = batch[0] + (['</s>'] if self.end else [])
        return [SimpleNamespace(hypotheses=[tokens])]


class HpltWorkerContracts(unittest.TestCase):
    def test_explicit_wire_contract_rejects_auto_extra_fields_duplicates_and_non_text(self):
        base = {'q': 'Public text.', 'source': 'en', 'target': 'uk', 'format': 'text'}
        self.assertEqual(subject.source_request(json.dumps(base).encode()), ('Public text.', 'en', 'uk'))
        variants = [dict(base, source='auto'), dict(base, source='uk'),
                    dict(base, q=17), dict(base, reference='Must not be accepted.'),
                    dict(base, format='html')]
        raw = [json.dumps(row).encode() for row in variants]
        raw.append(b'{"q":"one","q":"two","source":"en","target":"uk","format":"text"}')
        for value in raw:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    subject.source_request(value)

    def test_partition_covers_all_original_whitespace_without_truncation(self):
        text = ' \n' + ('A complete sentence. ' * 30) + '\r\n\tSecond paragraph.\n'
        prepared = subject.segments(Tokenizer(), text)
        self.assertEqual(''.join(text[a:b] for a, b, _ in prepared), text)
        self.assertGreater(sum(tokens is not None for _, _, tokens in prepared), 1)
        self.assertTrue(all(tokens is None or len(tokens) <= subject.MAX_SEGMENT_TOKENS
                            for _, _, tokens in prepared))

    def test_unknown_or_unbroken_oversize_source_precedes_every_inference_call(self):
        for text in ('Useful first sentence. ' + 'UNREPRESENTABLE', 'x' * 300):
            with self.subTest(text=text[:40]):
                translator = Translator()
                with self.assertRaises(ValueError):
                    subject.infer(Tokenizer(), {'en-uk': translator}, text, 'en', 'uk')
                self.assertEqual(translator.calls, [])

    def test_actual_inference_boundary_uses_explicit_pair_and_nontruncating_settings(self):
        text = ('One sentence. ' * 25) + '\n\nAnother sentence.'
        en, uk = Translator(), Translator()
        output, spans = subject.infer(Tokenizer(), {'en-uk': en, 'uk-en': uk}, text, 'en', 'uk')
        self.assertEqual(output, text)  # Explicit identity fixture, never a real-model verdict.
        self.assertEqual(uk.calls, [])
        self.assertEqual(len(en.calls), len(spans))
        for batch, options in en.calls:
            self.assertEqual(options['max_input_length'], 0)
            self.assertEqual(options['beam_size'], 4)
            self.assertTrue(options['return_end_token'])
            self.assertNotIn('</s>', batch[0])  # Config alone adds source EOS.

    def test_missing_eos_never_publishes_a_partial_translation(self):
        translator = Translator(end=False)
        with self.assertRaisesRegex(RuntimeError, 'EOS'):
            subject.infer(Tokenizer(), {'en-uk': translator}, 'Public source.', 'en', 'uk')
        self.assertEqual(len(translator.calls), 1)

    def test_cancellation_after_first_native_result_stops_before_the_next_fragment(self):
        translator = Translator()
        with self.assertRaises(InterruptedError):
            subject.infer(Tokenizer(), {'en-uk': translator}, 'A complete sentence. ' * 40,
                          'en', 'uk', cancelled=lambda: bool(translator.calls))
        self.assertEqual(len(translator.calls), 1)

    def test_same_language_and_surrogate_sources_are_refused(self):
        translator = Translator()
        with self.assertRaises(ValueError):
            subject.infer(Tokenizer(), {'en-uk': translator}, 'Text.', 'en', 'en')
        with self.assertRaises(UnicodeError):
            subject.infer(Tokenizer(), {'en-uk': translator}, '\ud800', 'en', 'uk')
        self.assertEqual(translator.calls, [])


if __name__ == '__main__':
    unittest.main()
