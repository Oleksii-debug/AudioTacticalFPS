import unittest
from profile_render_queue import PhaseProfiler


class ProfileTests(unittest.TestCase):
    def test_nested_wall_time_is_inclusive_and_outside_calls_ignored(self):
        ticks = iter((0, 1, 2, 5, 8, 10))
        profile = PhaseProfiler(lambda: next(ticks))
        inner = profile.stage('inner', lambda: 7)
        outer = profile.stage('outer', inner)
        self.assertEqual(outer(), 7)
        self.assertEqual(profile.phase(outer)(), 7)
        self.assertEqual(profile.rows, [{'phase': 'stop', 'outcome': 'returned', 'wall_ns': 10,
            'stages': {'outer': {'calls': 1, 'wall_ns': 7}, 'inner': {'calls': 1, 'wall_ns': 3}}}])

    def test_failure_is_preserved_and_next_phase_is_independent(self):
        profile = PhaseProfiler(iter(range(100)).__next__)
        def fail():
            raise InterruptedError('original')
        with self.assertRaisesRegex(InterruptedError, 'original'):
            profile.phase(profile.stage('read', fail))()
        self.assertEqual(profile.rows[0]['outcome'], 'InterruptedError')
        self.assertEqual(profile.rows[0]['stages']['read']['calls'], 1)
        self.assertEqual(profile.phase(lambda: 42)(), 42)
        self.assertEqual(profile.rows[1]['phase'], 'resume')
        self.assertEqual(profile.rows[1]['stages'], {})
        self.assertIsNone(profile.active)

    def test_unexpected_render_count_is_rejected(self):
        profile = PhaseProfiler(iter(range(100)).__next__)
        render = profile.phase(lambda: None)
        for _ in range(6):
            render()
        with self.assertRaisesRegex(RuntimeError, 'Unexpected queue'):
            render()


if __name__ == '__main__':
    unittest.main()
