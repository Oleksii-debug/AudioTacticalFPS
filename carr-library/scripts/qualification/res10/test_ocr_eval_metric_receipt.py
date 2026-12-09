import unittest
from ocr_eval_metric_receipt import paired, parse_log


def log(rows, total='0.000'):
    return ''.join(f'Truth:{truth}\nOCR  :{actual}\nLine BCER=0.000000, BWER=0.000000\n\n'
                   for truth, actual in rows) + f'BCER eval={total}, BWER eval=0.000\n'


class MetricReceiptTests(unittest.TestCase):
    def test_equal_bcer_different_exact_cer(self):
        expected = ['п’ять — 7–9', 'пʼять']
        a = log([(expected[0], "п'ять - 7-9"), (expected[1], "п'ять")])
        b = log([(s, s) for s in expected])
        result = paired(a, b, expected)
        self.assertEqual(result['control']['edits'], 4)
        self.assertEqual(result['candidate']['edits'], 0)
        self.assertEqual(result['equal_native_line_bcer'], 2)
        self.assertEqual(result['different_raw_outputs'], 2)
        self.assertEqual(result['scope'], 'DIAGNOSTIC_ONLY_NOT_QUALIFIED')

    def test_windows_crlf(self):
        self.assertEqual(parse_log(log([("Ґ", "Г")]).replace("\n", "\r\n"), ["Ґ"])[1]["edits"], 1)

    def test_nonfinite_metric_rejected(self):
        with self.assertRaises(ValueError):
            parse_log(log([("Ґ", "Ґ")], total="9" * 400), ["Ґ"])

    def test_empty_ocr_is_counted(self):
        self.assertEqual(parse_log(log([('Ґ', '')]), ['Ґ'])[1]['edits'], 1)

    def test_nfc_equivalence(self):
        self.assertEqual(parse_log(log([('Ї', 'І\u0308')]), ['Ї'])[1]['edits'], 0)

    def test_repeated_references_preserved(self):
        self.assertEqual(parse_log(log([('Ґ', 'Ґ'), ('Ґ', 'Г')]), ['Ґ', 'Ґ'])[1]['lines'], 2)

    def test_missing_duplicate_unexpected_reference(self):
        for rows in ([('Ґ', 'Ґ')], [('Ґ', 'Ґ'), ('Ґ', 'Ґ')], [('Ґ', 'Ґ'), ('Г', 'Г'), ('Г', 'Г')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse_log(log(rows), ['Ґ', 'Г'])

    def test_malformed_observation(self):
        text = log([('Ґ', 'Ґ')]).replace('Line BCER=0.000000', 'Line BCER=NaN')
        with self.assertRaises(ValueError):
            parse_log(text, ['Ґ'])

    def test_truncated_or_duplicate_total(self):
        text = log([('Ґ', 'Ґ')])
        for invalid in (text.split('BCER eval=')[0], text + 'BCER eval=0.000, BWER eval=0.000\n', text + 'aborted\n'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_log(invalid, ['Ґ'])

    def test_different_reference_order(self):
        with self.assertRaises(ValueError):
            paired(log([('Ґ', 'Ґ'), ('Г', 'Г')]), log([('Г', 'Г'), ('Ґ', 'Ґ')]), ['Ґ', 'Г'])

    def test_empty_or_invalid_reference_inventory(self):
        for refs in ([], [''], ['\n'], 'Ґ', [1]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                parse_log(log([('Ґ', 'Ґ')]), refs)


if __name__ == '__main__':
    unittest.main()
