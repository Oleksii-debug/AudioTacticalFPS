"""Check real Event Stop during final media reading and reader cleanup.

This finite harness uses the repository's real synthetic job fixture, service
and readers. An observer wrapper sets threading.Event after the first actual
final-read block, or after the final reader closes. It never mutates media.
It is a source acceptance check, not a native GUI or timing benchmark.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--fixture-root', type=Path, required=True)
    parser.add_argument('--expect', choices=('stopped', 'ignored'), required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    source = args.source_root.resolve(strict=True)
    fixture_root = args.fixture_root.resolve(strict=True)
    sys.path[:0] = [str(source), str(fixture_root)]
    from carr_library.audio import media_conversion as conversion
    from tests.audio.test_res12_media_graph import fixture
    actual_source = Path(conversion.__file__).resolve(strict=True)
    if not actual_source.is_relative_to(source):
        raise AssertionError('The selected source was not imported.')

    results = []
    for operation in ('helper', 'service'):
        for phase in ('read', 'close'):
            with TemporaryDirectory(prefix='media-final-stop-') as folder:
                root = Path(folder) / 'library'
                job, definition = fixture(root, committed=3, acknowledged=3, status='complete')
                # The ordinary service creates its native lock on first use.
                # Admit that real lock before freezing all durable job bytes.
                with conversion.project_lock(job):
                    pass
                before = {path.relative_to(job).as_posix(): sha256(path.read_bytes()).hexdigest()
                          for path in job.rglob('*') if path.is_file()}
                service = conversion.MediaConversionService(root)
                stop = Event()
                active = []
                final_path = []
                signals = []
                reads = []
                native_recheck = conversion._recheck_results
                native_reader = conversion.verified_reader

                def recheck(files, directories, **options):
                    active.append(True)
                    final_path[:] = [Path(files[-1][0])]
                    try:
                        return native_recheck(files, directories, **options)
                    finally:
                        active.pop()

                class ObservedReader:
                    def __init__(self, stream):
                        self.stream = stream

                    def __getattr__(self, name):
                        return getattr(self.stream, name)

                    def read(self, size):
                        if size < 0:
                            raise AssertionError('Unexpected unbounded read.')
                        block = self.stream.read(size)
                        reads.append({'requested': size, 'returned': len(block)})
                        if phase == 'read' and block and not signals:
                            signals.append('after-first-final-read')
                            stop.set()
                        return block

                @contextmanager
                def reader(path, **options):
                    with native_reader(path, **options) as stream:
                        yield ObservedReader(stream) if active else stream
                    if active and phase == 'close' and Path(path) == final_path[0]:
                        signals.append('after-last-final-close')
                        stop.set()

                with patch.object(conversion, '_recheck_results', recheck), \
                        patch.object(conversion, 'verified_reader', reader):
                    try:
                        if operation == 'helper':
                            value = conversion.verified_results(job, definition, cancelled=stop.is_set)
                            summary = {'completed': len(value)}
                        else:
                            value = service.verify(job.name, cancelled=stop.is_set)
                            summary = {'completed': value['completed'], 'status': value['status']}
                    except InterruptedError as error:
                        outcome = {'classification': 'stopped', 'exception': type(error).__name__}
                    except Exception as error:
                        outcome = {'classification': 'unexpected-error', 'exception': type(error).__name__}
                    else:
                        outcome = {'classification': 'ignored', 'returned': summary}

                after = {path.relative_to(job).as_posix(): sha256(path.read_bytes()).hexdigest()
                         for path in job.rglob('*') if path.is_file()}
                assert stop.is_set() and len(signals) == 1
                assert before == after, 'Read-only final verification changed the durable job.'
                results.append({
                    'operation': operation, 'phase': phase, 'signals': signals,
                    'final_read_bytes': sum(row['returned'] for row in reads),
                    'read_requests': [row['requested'] for row in reads],
                    'durable_job_unchanged': True, 'outcome': outcome,
                })

    result = {
        'media_conversion_sha256': sha256(actual_source.read_bytes()).hexdigest(),
        'python': '.'.join(map(str, sys.version_info[:3])),
        'platform': sys.platform,
        'expected': args.expect,
        'matched_expectation': all(row['outcome']['classification'] == args.expect for row in results),
        'cases': results,
        'scope': ('Real Event.is_set through ordinary helper and service APIs, synthetic real-file job, '
                  'finite final-read and final-close injection. No native Windows, GUI, model, '
                  'fixed cancellation-latency, or multi-file atomicity claim.'),
    }
    encoded = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output is not None:
        args.output.write_text(encoded, encoding='utf-8')
    print(encoded, end='')
    return 0 if result['matched_expectation'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
