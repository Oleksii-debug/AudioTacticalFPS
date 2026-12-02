"""Diagnostic repeats of one required suite; never additional acceptance counts."""
import argparse
import faulthandler
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import threading
import time
import traceback


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installed', action='store_true')
    parser.add_argument('--suite', choices=(
        'tests/reader/test_reader_boundaries.py',
        'tests/reader/test_live_playback_controls.py',
        'tests/reader/test_res02_navigation_admission.py'),
        default='tests/reader/test_reader_boundaries.py')
    parser.add_argument('--output', type=Path,
                        default=Path('res02-runner-results/runner-phases.txt'))
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('w', encoding='utf-8', buffering=1) as trace:
        started = time.monotonic()
        lock = threading.Lock()
        log_failed = False

        def mark(phase, *, error=None, **detail):
            nonlocal log_failed
            # Formatting and output failures must not unwind an owned scope.
            try:
                if error is not None:
                    detail['error'] = repr(error)[:2000]
                    detail['traceback'] = ''.join(traceback.format_exception(error))[:8000]
                line = json.dumps(dict(phase=phase, elapsed=round(time.monotonic() - started, 3),
                                       thread=threading.current_thread().name, **detail))
                with lock:
                    trace.write(line + '\n')
                    trace.flush()
                    print(line, flush=True)
            except Exception:
                log_failed = True

        faulthandler.enable(file=trace, all_threads=True)
        faulthandler.dump_traceback_later(30, repeat=True, file=trace)
        try:
            spec = importlib.util.spec_from_file_location(
                '_res02_runner_diagnostic', Path(__file__).with_name('ci_check.py'))
            runner = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(runner)
            runner.SUITE_TIMEOUT_SECONDS = 60  # This probe only; production stays unchanged.
            owner = runner._process_owner()
            cleanup = importlib.import_module(owner.__package__ + '.cleanup')
            original_start = owner.start_owned_process
            original_stop = owner.stop_owned_process
            original_close = cleanup.CleanupOwner.close
            original_relay = runner._relay_process_log
            seen_errors = set()

            def start(*positional, **keywords):
                mark('start-begin')
                process = original_start(*positional, **keywords)
                try:
                    original_wait = process.wait
                    reported_exit = False

                    def wait(*wait_args, **wait_keywords):
                        nonlocal reported_exit
                        code = original_wait(*wait_args, **wait_keywords)
                        if not reported_exit:
                            reported_exit = True
                            mark('leader-exit', pid=process.pid, returncode=code)
                        return code

                    process.wait = wait
                    mark('start-end', pid=process.pid)
                    return process
                except BaseException:
                    original_stop(process)
                    raise

            def stop(process):
                try:
                    mark('cleanup-begin', pid=process.pid)
                finally:
                    result = original_stop(process)
                mark('cleanup-end', pid=process.pid)
                return result

            def close(retained):
                result = original_close(retained)
                error = retained.last_error
                with lock:
                    first = error is not None and retained not in seen_errors
                    if first:
                        seen_errors.add(retained)
                if first:
                    mark('retained-cleanup-first-error', error=error)
                return result

            def relay(stream, descriptor):
                mark('relay-begin', descriptor=descriptor)
                result = original_relay(stream, descriptor)
                mark('relay-end', descriptor=descriptor)
                return result

            owner.start_owned_process = start
            owner.stop_owned_process = stop
            cleanup.CleanupOwner.close = close
            runner._relay_process_log = relay
            original_argv = sys.argv
            results = []
            try:
                for copies in (1, 3):
                    mark('batch-begin', copies=copies, installed=args.installed,
                         diagnostic_only=True, suite=args.suite, suite_timeout_seconds=60)
                    sys.argv = ['ci_check.py', '--jobs', str(copies)]
                    if args.installed:
                        sys.argv.append('--installed')
                    sys.argv.extend([args.suite] * copies)
                    result = runner.main()
                    results.append(result)
                    mark('batch-end', copies=copies, returncode=result)
            finally:
                sys.argv = original_argv
                owner.start_owned_process = original_start
                owner.stop_owned_process = original_stop
                cleanup.CleanupOwner.close = original_close
                runner._relay_process_log = original_relay
            mark('diagnostic-complete', returncodes=results, acceptance_counts_added=0)
            return 0 if all(code == 0 for code in results) and not log_failed else 1
        finally:
            faulthandler.cancel_dump_traceback_later()
            faulthandler.disable()


if __name__ == '__main__':
    raise SystemExit(main())
