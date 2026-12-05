"""Reproduce final media verification I/O after a concurrent POSIX append.

This is an independent, finite review harness, not a native Windows test or a
multi-file snapshot test. Pair it with the metadata-collision regression suite:
eventual rejection alone does not establish that the admitted read bound held.

Example:
  python check_media_final_read_bound.py --source-root /exact/carr-library/src \
      --expect bounded --output final-read-bound.json
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import inspect
from threading import Event
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--expect', choices=('bounded', 'overshoot'), required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if os.name != 'posix':
        parser.error('This finite append fixture requires POSIX file sharing; no Windows claim is made.')
    root = args.source_root.resolve(strict=True)
    sys.path.insert(0, str(root))
    from carr_library import native_file_metadata
    from carr_library.audio import jobs
    from carr_library.audio import media_conversion as conversion

    actual_source = Path(conversion.__file__).resolve(strict=True)
    if not actual_source.is_relative_to(root):
        raise AssertionError('The selected exact source was not imported.')

    # Fixed small values deliberately keep this adversarial check inexpensive.
    admitted_bytes = 64
    appended_bytes = 1024**2
    reads = []
    mutations = []
    native_reader = conversion.verified_reader

    class CountReads:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def read(self, size=-1):
            if size < 0:
                raise AssertionError('The final verification requested an unbounded read.')
            value = self.stream.read(size)
            reads.append({'requested': size, 'returned': len(value)})
            return value

        def __getattr__(self, name):
            return getattr(self.stream, name)

    with TemporaryDirectory(prefix='media-final-read-bound-') as folder:
        path = Path(folder) / 'retained.media'
        original = b'x' * admitted_bytes
        path.write_bytes(original)
        identity = jobs.file_identity(path.stat())
        checksum = sha256(original).hexdigest()

        @contextmanager
        def grow_after_reader_admission(selected, **kwargs):
            with native_reader(selected, **kwargs) as stream:
                if Path(selected) == path and not mutations:
                    with path.open('ab') as writer:
                        writer.write(b'y' * appended_bytes)
                    mutations.append(appended_bytes)
                yield CountReads(stream)

        # A coincident ChangeTime is an observed Windows contract. Freezing it
        # here isolates the size-bound question on actual POSIX file contents.
        with patch.object(native_file_metadata, 'stream_change_time', lambda stream: 7), \
                patch.object(conversion, 'stream_change_time', lambda stream: 7), \
                patch.object(conversion, 'verified_reader', grow_after_reader_admission):
            try:
                conversion._recheck_results([(path, identity, 7, checksum)], {}, **(
                    {'content_cancelled': Event().is_set}
                    if 'content_cancelled' in inspect.signature(conversion._recheck_results).parameters else {}))
            except (ValueError, RuntimeError) as error:
                outcome = {'rejected': True, 'type': type(error).__name__, 'message': str(error)}
            else:
                outcome = {'rejected': False, 'type': None, 'message': 'Unexpected acceptance.'}

        assert mutations == [appended_bytes]
        assert path.stat().st_size == admitted_bytes + appended_bytes

    read_bytes = sum(row['returned'] for row in reads)
    classification = 'bounded' if read_bytes <= admitted_bytes + 1 else 'overshoot'
    result = {
        'source': str(actual_source),
        'source_files_sha256': {
            str(selected.relative_to(root)): sha256(selected.read_bytes()).hexdigest()
            for selected in (actual_source, Path(jobs.__file__).resolve(),
                             Path(conversion.media_worker.__file__).resolve())
        },
        'environment': {'platform': sys.platform, 'python': sys.version},
        'admitted_bytes': admitted_bytes,
        'appended_bytes': appended_bytes,
        'allowed_final_read_bytes_with_eof_sentinel': admitted_bytes + 1,
        'read_bytes': read_bytes,
        'reads': reads,
        'outcome': outcome,
        'classification': classification,
        'expected': args.expect,
        'matched_expectation': outcome['rejected'] and classification == args.expect,
        'scope': ('POSIX same-file growth after retained-reader admission, before final content read; '
                  'finite append and read counts. No native Windows, cancellation-latency, '
                  'or atomic multi-file snapshot claim.'),
    }
    encoded = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output is not None:
        args.output.write_text(encoded, encoding='utf-8')
    print(encoded, end='')
    return 0 if result['matched_expectation'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
