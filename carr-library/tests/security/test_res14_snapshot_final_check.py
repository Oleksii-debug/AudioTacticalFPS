"""A final cooperative checkpoint must precede the last descriptor seal."""
from hashlib import sha256
import os

import pytest

from carr_library.security._files import TrustError
from carr_library.security.schema_transition_snapshot import file_snapshot


@pytest.mark.parametrize(
    'original', [b'', b'private synthetic payload', b'x' * (1024 * 1024 + 1)],
    ids=['empty', 'small-payload', 'two-block-payload'],
)
def test_unchanged_snapshot_and_checkpoint_count(tmp_path, original):
    path = tmp_path / 'data.bin'
    path.write_bytes(original)
    calls = []
    result = file_snapshot(path, len(original), lambda: calls.append(None))
    assert result == {'bytes': len(original), 'sha256': sha256(original).hexdigest()}
    assert len(calls) == (len(original) + 1024 * 1024 - 1) // (1024 * 1024) + 1
    assert path.read_bytes() == original


@pytest.mark.parametrize('damage', ['rewrite', 'grow', 'truncate', 'replace', 'remove'])
def test_final_checkpoint_cannot_return_stale_snapshot(tmp_path, damage):
    path = tmp_path / 'data.bin'
    original = b'abcdef'
    path.write_bytes(original)
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls != 2:
            return
        if damage == 'rewrite':
            old = path.stat()
            path.write_bytes(b'ABCDEF')
            os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
        elif damage == 'grow':
            with path.open('ab') as stream:
                stream.write(b'g')
        elif damage == 'truncate':
            path.write_bytes(b'')
        elif damage == 'replace':
            replacement = path.with_suffix('.new')
            replacement.write_bytes(original)
            try:
                os.replace(replacement, path)
            except PermissionError as error:
                # Windows may refuse renaming an open file. It must not be
                # accepted as a successfully observed changed snapshot either.
                raise TrustError('The open snapshot cannot be replaced.') from error
        else:
            try:
                path.unlink()
            except PermissionError as error:
                raise TrustError('The open snapshot cannot be removed.') from error

    with pytest.raises(TrustError):
        file_snapshot(path, len(original), check)
    assert calls == 2


def test_empty_file_is_sealed_after_final_checkpoint(tmp_path):
    path = tmp_path / 'empty.bin'
    path.write_bytes(b'')
    with pytest.raises(TrustError):
        file_snapshot(path, 1, lambda: path.write_bytes(b'x'))
    assert path.read_bytes() == b'x'


def test_final_cancellation_is_propagated_without_data_changes(tmp_path):
    path = tmp_path / 'data.bin'
    path.write_bytes(b'synthetic')
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise TimeoutError('synthetic deadline')

    with pytest.raises(TimeoutError, match='synthetic deadline'):
        file_snapshot(path, 32, check)
    assert calls == 2
    assert path.read_bytes() == b'synthetic'


def test_over_budget_refused_before_checkpoint(tmp_path):
    path = tmp_path / 'data.bin'
    path.write_bytes(b'123')
    with pytest.raises(TrustError, match='byte allowance'):
        file_snapshot(path, 2, lambda: pytest.fail('must not hash'))
