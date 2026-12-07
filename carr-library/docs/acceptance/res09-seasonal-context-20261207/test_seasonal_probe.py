"""Source-only checks; actual model outputs are independently reviewed."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import seasonal_probe as probe


class PlanTests(unittest.TestCase):
    def test_exact_historical_sources_and_bounds(self):
        probe.validate()
        self.assertEqual([len(c[2].encode()) for c in probe.CASES if c[0] in ('LONG', 'UKCONTROL')], [483, 433])

    def test_same_source_opposite_context(self):
        seasonal, mechanical = probe.CASES[2:4]
        self.assertEqual(seasonal[2], mechanical[2])
        self.assertIn('весняна перевірка', seasonal[3])
        self.assertIn('перевірка пружини', mechanical[3])
        self.assertNotEqual(seasonal[3], mechanical[3])

    def test_both_directions_and_negation(self):
        self.assertEqual({row[1] for row in probe.CASES}, {'en-uk', 'uk-en'})
        self.assertIn('не прийняв', probe.UK_CONTROL)
        self.assertIn('не доводить', probe.CASES[-1][2])

    def test_modified_historical_source_refused(self):
        with patch.object(probe, 'EN_LONG', probe.EN_LONG + '!'), self.assertRaisesRegex(ValueError, 'English source'):
            probe.validate()

    def test_modified_controller_refused_before_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'fake.py'
            path.write_text('raise AssertionError("must not execute")', encoding='utf-8')
            with patch.dict(os.environ, {'RES09_CONTEXT_PROBE': str(path)}), self.assertRaisesRegex(ValueError, 'controller identity'):
                probe.load_donor()

    @unittest.skipUnless(os.environ.get('RES09_CONTEXT_PROBE'), 'Pinned real controller not supplied')
    def test_pinned_controller_message_contract(self):
        donor = probe.load_donor()
        wrapper = donor.ContextProtocol(donor.FakeProtocol())
        for case in probe.CASES:
            for arm in ('baseline', 'context'):
                with self.subTest(case=case[0], arm=arm):
                    wrapper.active = (arm, case)
                    message = wrapper.template_request(case[2], case[1])['messages'][0]['content']
                    self.assertTrue(message.endswith(case[2]))
                    self.assertEqual(message.count(case[2]), 1)
                    self.assertEqual(case[3] in message, arm == 'context')
                    self.assertEqual(wrapper.rendered_prompt({'prompt': message}, case[2], case[1]), message)


if __name__ == '__main__':
    unittest.main()
