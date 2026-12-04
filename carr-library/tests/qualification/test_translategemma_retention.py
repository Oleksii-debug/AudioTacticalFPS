"""Four finite complete-Tape retention contracts using the unchanged real Tape."""
import copy
import hashlib
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
BASE = 'carr-library/scripts/qualification/translategemma12/'


def loaded(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / BASE / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


caller = loaded('_tg_complete_tape_caller', 'translategemma_diagnostic.py')
worker = loaded('_tg_complete_tape_worker', 'native_worker.py')


class CompleteTapeContracts(unittest.TestCase):
    def complete(self):
        expected = [('GET', '/props'), ('GET', '/v1/models')]
        expected += [('POST', '/tokenize')] * 3 + [('POST', '/apply-template')] * 2
        expected += [('POST', '/tokenize')] * 93
        expected += [('POST', path) for _ in range(93) for path in ('/completion', '/detokenize')]
        tape = worker.Tape()
        for number, (method, path) in enumerate(expected, 1):
            request = b'' if method == 'GET' else worker.encoded({'index': number, 'source': 'точні bytes\n'})
            response = worker.encoded({'index': number, 'content': 'повний переклад\n'})
            tape.add(method, path, request, 200, response, complete=True, closed=True)
        report = {'native_alive': False, 'native_cleanup_complete': True,
                  'native_reader_failed': False, 'native_wire': tape.snapshot()}
        self.assertEqual(report['native_wire']['total_records'], 286)
        return report

    def test_real_tape_preserves_every_unicode_body_and_exact_successful_sequence(self):
        report = self.complete()
        prior = copy.deepcopy(report)
        result = caller.complete_wire(report)
        self.assertEqual(result['native_calls'], 286)
        self.assertEqual(result['native_wire_dropped_records'], 0)
        self.assertEqual(result['linguistic_quality'], 'NOT_REVIEWED')
        self.assertEqual(report, prior)
        for record in report['native_wire']['records']:
            raw = record['response_utf8'].encode('utf-8')
            self.assertEqual(len(raw), record['response_bytes'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), record['response_sha256'])

    def test_missing_extra_dropped_or_reordered_original_records_are_refused(self):
        original = self.complete()
        variants = []
        for field, value in (('total_records', 285), ('retained_records', 287),
                             ('dropped_records', 1), ('dropped_records', False),
                             ('total_records', 286.0)):
            value_ = copy.deepcopy(original)
            value_['native_wire'][field] = value
            variants.append(value_)
        removed = copy.deepcopy(original)
        removed['native_wire']['records'].pop()
        variants.append(removed)
        moved = copy.deepcopy(original)
        rows = moved['native_wire']['records']
        rows[101], rows[102] = rows[102], rows[101]
        variants.append(moved)
        wrong = copy.deepcopy(original)
        wrong['native_wire']['records'][100]['route'] = '/tokenize'
        variants.append(wrong)
        boolean = copy.deepcopy(original)
        boolean['native_wire']['records'][0]['sequence'] = True
        variants.append(boolean)
        for number, value in enumerate(variants):
            with self.subTest(number=number), self.assertRaises(ValueError):
                caller.complete_wire(value)

    def test_body_hash_size_text_or_incomplete_connection_cannot_be_projected_away(self):
        original = self.complete()
        changes = (('request_utf8', '{}'), ('request_bytes', 0),
                   ('request_sha256', '0' * 64), ('response_utf8', None),
                   ('response_bytes', 1), ('response_sha256', '0' * 64),
                   ('response_complete', False), ('response_utf8_complete', False),
                   ('connection_closed', False), ('error_type', 'TimeoutError'),
                   ('status', 503), ('status', 200.0))
        for key, value in changes:
            changed = copy.deepcopy(original)
            changed['native_wire']['records'][101][key] = value
            with self.subTest(field=key, value=repr(value)), self.assertRaises(ValueError):
                caller.complete_wire(changed)

    def test_complete_tape_does_not_substitute_for_native_process_and_reader_settlement(self):
        original = self.complete()
        for key, value in (('native_alive', True), ('native_cleanup_complete', False),
                           ('native_reader_failed', True), ('native_cleanup_complete', 1)):
            changed = copy.deepcopy(original)
            changed[key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                caller.complete_wire(changed)


if __name__ == '__main__':
    unittest.main(verbosity=2)
