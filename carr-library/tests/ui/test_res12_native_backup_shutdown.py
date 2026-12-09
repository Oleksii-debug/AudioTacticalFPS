"""Portable lifecycle regressions; these do not claim native NVDA acceptance."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
from pathlib import Path
from threading import Event, get_ident
from types import SimpleNamespace
import unittest


_SPEC = importlib.util.spec_from_file_location(
    'res12_backup_shutdown_contract', Path(__file__).with_name('native_nvda_backup_restore_smoke.py'))
probe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(probe)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class ShutdownLifecycle(unittest.TestCase):
    def fixture(self, *, status='PASS', forced=False, exit_code=0, owned_pid=1234, error=None):
        executor = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(executor.shutdown, wait=True, cancel_futures=True)
        dispatch, started = Event(), Event()
        self.addCleanup(dispatch.set)
        observed = SimpleNamespace(hwnd_live=True, running=True, auto_exit=False,
                                   top='frame', close_calls=0, thread=None,
                                   close_progress=True, stop_timer=True)
        process = SimpleNamespace(pid=1234, returncode=None)
        progress = SimpleNamespace(closed=False, timer=SimpleNamespace(IsRunning=lambda: True))
        frame = SimpleNamespace(executor=executor, cancel_event=Event(), GetHandle=lambda: 12345,
                                operation_progress=progress, _closing=False)
        report, state = {}, {}

        def shutdown(actual_process, actual_native, observation):
            self.assertIs(actual_process, process)
            self.assertIs(actual_native, native)
            observed.thread = get_ident()
            started.set()
            if not dispatch.wait(timeout=2):
                raise TimeoutError('The GUI did not dispatch the outstanding accessibility call.')
            if error is not None:
                raise error
            observation.update(status=status, forced_termination=forced, owned_pid=owned_pid,
                               exit_code=exit_code)
            process.returncode = exit_code

        def close():
            self.assertTrue(state['nvda_shutdown_future'].done())
            self.assertEqual(process.returncode, 0)
            observed.close_calls += 1
            frame._closing = True
            progress.closed = observed.close_progress
            progress.timer.IsRunning = lambda: not observed.stop_timer
            return True

        frame.Close = close
        gui = SimpleNamespace(IsMainLoopRunning=lambda: observed.running,
            GetExitOnFrameDelete=lambda: observed.auto_exit,
            SetTopWindow=lambda window: setattr(observed, 'top', window))
        native = SimpleNamespace(IsWindow=lambda hwnd: hwnd == 12345 and observed.hwnd_live)
        support = SimpleNamespace(require=require, shutdown_owned_nvda=shutdown)
        driver = probe.retire_owned_reader(gui, frame, process, native, support, report, state)
        return SimpleNamespace(driver=driver, observed=observed, report=report, state=state,
                               dispatch=dispatch, started=started, frame=frame, process=process)

    def finish_worker(self, fixture):
        predicate, label, timeout = next(fixture.driver)
        self.assertEqual(timeout, 27)
        self.assertIn('native GUI dispatch', label)
        self.assertTrue(fixture.started.wait(timeout=1))
        self.assertFalse(predicate())
        fixture.dispatch.set()
        fixture.state['nvda_shutdown_future'].result(timeout=2)
        self.assertTrue(predicate())

    def test_shutdown_yields_for_gui_dispatch_before_exact_native_retirement(self):
        f = self.fixture()
        self.finish_worker(f)
        self.assertNotEqual(f.observed.thread, get_ident())
        self.assertEqual(f.observed.close_calls, 0)
        retired, label, timeout = next(f.driver)
        self.assertEqual(timeout, 20)
        self.assertIn('native retirement', label)
        self.assertEqual(f.observed.close_calls, 1)
        self.assertTrue(f.frame.cancel_event.is_set())
        self.assertIsNone(f.observed.top)
        self.assertFalse(retired())
        f.observed.hwnd_live = False
        self.assertTrue(retired())
        with self.assertRaises(StopIteration):
            next(f.driver)
        self.assertEqual(f.report['nvda_shutdown_dispatch'], 'native_main_loop')
        self.assertEqual(f.report['desktop_retirement'], dict(hwnd=12345, destroyed=True,
            progress_closed=True, progress_timer_stopped=True, main_loop_running=True,
            exit_on_frame_delete=False, initiation='production_close_handler'))

    def test_stopped_dispatcher_refuses_to_launch_shutdown(self):
        f = self.fixture()
        f.observed.running = False
        with self.assertRaisesRegex(AssertionError, 'live native GUI'):
            next(f.driver)
        self.assertNotIn('nvda_shutdown_future', f.state)
        self.assertFalse(f.started.is_set())

    def test_owned_shutdown_error_remains_primary_and_does_not_close_frame(self):
        error = TimeoutError('owned reader did not exit within its original deadline')
        f = self.fixture(error=error)
        next(f.driver)
        self.assertTrue(f.started.wait(timeout=1))
        f.dispatch.set()
        with self.assertRaises(TimeoutError) as raised:
            f.state['nvda_shutdown_future'].result(timeout=2)
        self.assertIs(raised.exception, error)
        with self.assertRaises(TimeoutError) as raised:
            next(f.driver)
        self.assertIs(raised.exception, error)
        self.assertEqual(f.observed.close_calls, 0)
        self.assertNotIn('nvda_shutdown_dispatch', f.report)

    def test_forced_failed_nonzero_and_wrong_pid_shutdown_are_refused(self):
        for variant in (dict(forced=True), dict(status='FAIL'), dict(exit_code=1), dict(owned_pid=4321)):
            with self.subTest(variant=variant):
                f = self.fixture(**variant)
                self.finish_worker(f)
                with self.assertRaisesRegex(AssertionError, 'exit normally'):
                    next(f.driver)
                self.assertEqual(f.observed.close_calls, 0)
                self.assertNotIn('desktop_retirement', f.report)

    def test_dispatcher_must_still_run_after_reader_exit(self):
        f = self.fixture()
        self.finish_worker(f)
        f.observed.running = False
        with self.assertRaisesRegex(AssertionError, 'exit normally'):
            next(f.driver)
        self.assertEqual(f.observed.close_calls, 0)

    def test_production_close_must_stop_progress_and_timer(self):
        for fault in ('close_progress', 'stop_timer'):
            with self.subTest(fault=fault):
                f = self.fixture()
                self.finish_worker(f)
                setattr(f.observed, fault, False)
                with self.assertRaisesRegex(AssertionError, 'progress callbacks'):
                    next(f.driver)

    def test_close_without_hwnd_destruction_cannot_pass(self):
        f = self.fixture()
        self.finish_worker(f)
        retired, _, _ = next(f.driver)
        self.assertFalse(retired())
        with self.assertRaisesRegex(AssertionError, 'bounded native retirement'):
            next(f.driver)
        self.assertNotIn('desktop_retirement', f.report)

    def test_native_retirement_requires_live_explicit_dispatcher(self):
        for fault in ('running', 'auto_exit'):
            with self.subTest(fault=fault):
                f = self.fixture()
                self.finish_worker(f)
                next(f.driver)
                f.observed.hwnd_live = False
                setattr(f.observed, fault, fault == 'auto_exit')
                with self.assertRaisesRegex(AssertionError, 'bounded native retirement'):
                    next(f.driver)
                self.assertNotIn('desktop_retirement', f.report)


if __name__ == '__main__':
    unittest.main()
