"""Check that incremental verification cleanup preserves the primary Stop.

Actual canonical synthetic-media backup and final readers are used. Only a
temporary-directory cleanup failure is injected after the real cleanup runs.
No source or donor worktree is edited.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--fixture-root', type=Path, required=True)
    parser.add_argument('--expect', choices=('masked', 'preserved'), required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    source = args.source_root.resolve(strict=True)
    sys.path[:0] = [str(source), str(args.fixture_root.resolve(strict=True))]
    import pytest
    from carr_library.application import LibraryApp
    from carr_library import incremental_backup as incremental
    from tests.storage.test_incremental_media_cancellation import (
        add_completed_media, media_bytes, stop_during_content_read,
    )
    module = Path(incremental.__file__).resolve(strict=True)
    assert module.is_relative_to(source)
    results = []
    for operation in ('verify', 'parent-create'):
        with TemporaryDirectory(prefix='incremental-primary-stop-') as folder:
            root = Path(folder)
            app = LibraryApp(root/'library')
            app.create_workspace('Synthetic retained PCM')
            add_completed_media(app, root)
            repository = root/'repository'
            incremental.initialize_repository(repository)
            first = incremental.create_snapshot(app, repository)
            before = media_bytes(app.root)
            snapshots = {path.name: path.read_bytes() for path in (repository/'snapshots').iterdir()}
            stop = Event()
            primary = InterruptedError('The primary caller stopped media verification.')
            cleanup_error = OSError('Injected temporary-directory cleanup failure.')
            native_temporary = incremental.TemporaryDirectory
            selected_prefix = '.carr-incremental-' if operation == 'verify' else 'parent-'
            cleanups = []

            class FailedCleanup:
                def __init__(self, temporary):
                    self.temporary = temporary
                def __getattr__(self, name):
                    return getattr(self.temporary, name)
                def __enter__(self):
                    return self.temporary.__enter__()
                def __exit__(self, exc_type, exc_value, traceback):
                    self.cleanup()
                def cleanup(self):
                    self.temporary.cleanup()
                    cleanups.append(selected_prefix)
                    raise cleanup_error

            def temporary(*values, **options):
                value = native_temporary(*values, **options)
                return FailedCleanup(value) if options.get('prefix') == selected_prefix else value

            def pure_stop():
                if stop.is_set():
                    raise primary
                return False

            with pytest.MonkeyPatch.context() as monkeypatch:
                _, visits, reads = stop_during_content_read(monkeypatch, stop.set)
                monkeypatch.setattr(incremental, 'TemporaryDirectory', temporary)
                try:
                    if operation == 'verify':
                        incremental.verify_snapshot(repository, first['snapshot_sha256'],
                            cancelled=lambda: False, content_cancelled=pure_stop)
                    else:
                        incremental.create_snapshot(app, repository, parent=first['snapshot_sha256'],
                            cancelled=lambda: False, content_cancelled=pure_stop)
                except BaseException as error:
                    actual = error
                else:
                    actual = None
            assert stop.is_set() and len(visits) == 1 and reads == [1024**2]
            assert cleanups == [selected_prefix]
            assert media_bytes(app.root) == before
            assert {path.name: path.read_bytes() for path in (repository/'snapshots').iterdir()} == snapshots
            classification = ('preserved' if actual is primary else
                              'masked' if actual is cleanup_error and actual.__context__ is primary else 'unexpected')
            results.append({'operation': operation, 'classification': classification,
                'returned_exception': type(actual).__name__ if actual is not None else None,
                'same_primary_exception': actual is primary,
                'primary_retained_only_as_context': getattr(actual, '__context__', None) is primary,
                'read_bytes_before_stop': reads, 'media_and_published_snapshots_unchanged': True})

    result = {'incremental_backup_sha256': sha256(module.read_bytes()).hexdigest(),
              'expected': args.expect, 'matched_expectation': all(row['classification'] == args.expect for row in results),
              'cases': results,
              'scope': 'Linux source, real synthetic canonical snapshots and final Stop; injected cleanup OSError after real cleanup. No native Windows or completion claim.'}
    encoded = json.dumps(result, indent=2)+'\n'
    if args.output is not None:
        args.output.write_text(encoded, encoding='utf-8')
    print(encoded, end='')
    return 0 if result['matched_expectation'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
