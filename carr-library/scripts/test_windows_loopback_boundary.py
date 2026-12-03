"""The firewall readback admits equivalent notation, never a broader/holed set."""
from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    'verified_windows_boundary', Path(__file__).with_name('verify_windows_loopback_boundary.py'))
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)

CIDRS = ['0.0.0.0/2', '64.0.0.0/3', '96.0.0.0/4', '112.0.0.0/5',
         '120.0.0.0/6', '124.0.0.0/7', '126.0.0.0/8', '128.0.0.0/1',
         '::/1', '8000::/1']
RANGES = ['0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
          '::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff']


class BoundaryTests(unittest.TestCase):
    def accept(self, observed, expected=None):
        result = subject.require_exact_boundary(expected or CIDRS, observed)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['intervals']['ipv4'],
                         [['0.0.0.0', '126.255.255.255'],
                          ['128.0.0.0', '255.255.255.255']])
        self.assertEqual(result['intervals']['ipv6'],
                         [['::', 'ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff']])

    def refuse(self, observed, expected=None):
        with self.assertRaises(ValueError):
            subject.require_exact_boundary(expected or CIDRS, observed)

    def test_reviewed_cidrs_are_accepted(self):
        self.accept(CIDRS)

    def test_windows_documented_ipv4_netmasks_are_equivalent(self):
        values = ['0.0.0.0/192.0.0.0', '64.0.0.0/224.0.0.0',
                  '96.0.0.0/240.0.0.0', '112.0.0.0/248.0.0.0',
                  '120.0.0.0/252.0.0.0', '124.0.0.0/254.0.0.0',
                  '126.0.0.0/255.0.0.0', '128.0.0.0/128.0.0.0']
        self.accept(values + CIDRS[-2:])

    def test_numeric_ranges_and_expanded_ipv6_are_equivalent(self):
        self.accept(RANGES)
        self.accept(CIDRS[:-2] + ['0:0:0:0:0:0:0:0/1', '8000:0:0:0:0:0:0:0/1'])

    def test_order_and_redundant_entries_do_not_change_the_set(self):
        self.accept(list(reversed(CIDRS)) + ['1.1.1.1', '::1'])

    def test_adjacent_single_address_and_range_merge_exactly(self):
        self.accept(['0.0.0.0', '0.0.0.1-126.255.255.255'] + RANGES[1:])

    def test_equivalent_expected_representation_is_accepted(self):
        self.accept(CIDRS, RANGES)

    def test_host_bits_have_documented_subnet_semantics(self):
        self.accept(['0.0.0.1/2'] + CIDRS[1:])

    def test_any_loopback_addition_is_rejected(self):
        for addition in ('127.0.0.0/8', '127.0.0.1', '127.255.255.255'):
            with self.subTest(addition=addition):
                self.refuse(CIDRS + [addition])

    def test_a_hole_in_either_family_is_rejected(self):
        for observed in (CIDRS[1:], CIDRS[:-1],
                         ['0.0.0.0-126.255.255.254'] + RANGES[1:]):
            with self.subTest(observed=observed):
                self.refuse(observed)

    def test_broader_ipv4_rule_is_rejected(self):
        self.refuse(['0.0.0.0/0', '::/0'])

    def test_expected_boundary_must_itself_be_approved(self):
        self.refuse(CIDRS, ['0.0.0.0/0', '::/0'])

    def test_symbols_and_scoped_addresses_are_rejected(self):
        for value in ('Any', '*', 'LocalSubnet', 'DNS', 'localhost', 'fe80::1%1'):
            with self.subTest(value=value):
                self.refuse(CIDRS + [value])

    def test_invalid_ranges_and_netmasks_are_rejected(self):
        for value in ('0.0.0.0-::1', '1.1.1.2-1.1.1.1', '0.0.0.0/255.0.255.0',
                      '0.0.0.0/0.0.0.255', '::/129', '::/-1'):
            with self.subTest(value=value):
                self.refuse(CIDRS + [value])

    def test_address_collection_is_bounded_and_typed(self):
        for value in ([], {}, tuple(CIDRS), [True], ['1.1.1.1'] * 65,
                      ['1' * 129], [' 1.1.1.1'], ['1.1.1.1 '], ['１.１.１.１']):
            with self.subTest(value=value):
                self.refuse(value)

    def test_json_schema_is_exact_and_duplicate_fields_refuse(self):
        for raw in (b'{"expected":[],"observed":[],"observed":[]}',
                    b'{"expected":[],"observed":[],"ignored":true}', b'[]'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                subject.read_observation(raw)

    def test_json_byte_bound_and_encoding_are_enforced(self):
        for raw in (b'', b' ' * (subject.MAX_INPUT_BYTES + 1), b'\xff'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeError)):
                subject.read_observation(raw)

    def test_cli_reports_the_exact_numeric_intervals(self):
        raw = json.dumps({'expected': CIDRS, 'observed': RANGES}).encode('utf-8')
        output = io.StringIO()
        self.assertEqual(subject.main(io.BytesIO(raw), output), 0)
        self.assertEqual(json.loads(output.getvalue())['status'], 'PASS')
        self.assertIn('"0.0.0.0", "126.255.255.255"', output.getvalue())

    def test_cli_failure_cannot_emit_pass(self):
        raw = json.dumps({'expected': CIDRS, 'observed': CIDRS + ['127.0.0.1']}).encode('utf-8')
        output = io.StringIO()
        self.assertEqual(subject.main(io.BytesIO(raw), output), 1)
        self.assertEqual(json.loads(output.getvalue())['status'], 'FAIL')


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BoundaryTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 18
                     and not result.skipped and not result.expectedFailures
                     and not result.unexpectedSuccesses else 1)
