"""Terminal native-chord ownership contracts; these do not claim native UI."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('snapshot_merge_native_probe',
    Path(__file__).with_name('native_snapshot_merge_smoke.py'))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class TerminalChordTests(unittest.TestCase):
    def exercise(self, on_down):
        state = dict(owned=True, window=True)
        emitted, actions = [], []

        class Simulator:
            def KeyDown(self, key):
                emitted.append(('down', key))
                return on_down(key, state)

            def KeyUp(self, key):
                emitted.append(('up', key))
                return True

        def guard():
            if not state['owned']:
                raise AssertionError('Foreground is not owned.')

        def wait(predicate, label):
            yield predicate, label, 20

        return (probe.terminal_chord(Simulator(), (1, 2), guard,
            lambda: state['window'], actions, wait), emitted, actions, state)

    def test_retired_window_releases_only_the_two_already_pressed_keys(self):
        def down(key, state):
            if key == 2:
                state.update(owned=False, window=False)
            return True
        driver, emitted, actions, _ = self.exercise(down)
        self.assertEqual(len(list(driver)), 4)
        self.assertEqual(emitted, [('down', 1), ('down', 2), ('up', 2), ('up', 1)])
        self.assertFalse(any(row.get('cleanup') for row in actions))

    def test_takeover_before_final_key_never_sends_that_key(self):
        def down(key, state):
            state['owned'] = False
            return True
        driver, emitted, _, _ = self.exercise(down)
        with self.assertRaisesRegex(AssertionError, 'Foreground is not owned'):
            list(driver)
        self.assertEqual(emitted, [('down', 1), ('up', 1)])

    def test_retirement_before_final_key_still_does_not_allow_a_new_keydown(self):
        def down(key, state):
            state.update(owned=False, window=False)
            return True
        driver, emitted, _, _ = self.exercise(down)
        with self.assertRaisesRegex(AssertionError, 'Foreground is not owned'):
            list(driver)
        self.assertEqual(emitted, [('down', 1), ('up', 1)])

    def test_foreground_takeover_does_not_masquerade_as_window_retirement(self):
        def down(key, state):
            if key == 2:
                state['owned'] = False
            return True
        driver, emitted, actions, _ = self.exercise(down)
        with self.assertRaisesRegex(AssertionError, 'window is still alive'):
            list(driver)
        self.assertEqual(emitted, [('down', 1), ('down', 2), ('up', 2), ('up', 1)])
        self.assertEqual(sum(bool(row.get('cleanup')) for row in actions), 2)

    def test_rejected_keydown_still_releases_only_attempted_keys(self):
        driver, emitted, _, _ = self.exercise(lambda key, state: key != 2)
        with self.assertRaisesRegex(AssertionError, 'key-down was rejected'):
            list(driver)
        self.assertEqual(emitted, [('down', 1), ('down', 2), ('up', 2), ('up', 1)])

    def test_aborted_generator_releases_its_held_modifier(self):
        driver, emitted, actions, _ = self.exercise(lambda key, state: True)
        next(driver)
        driver.close()
        self.assertEqual(emitted, [('down', 1), ('up', 1)])
        self.assertTrue(actions[-1]['cleanup'])


if __name__ == '__main__':
    unittest.main()
