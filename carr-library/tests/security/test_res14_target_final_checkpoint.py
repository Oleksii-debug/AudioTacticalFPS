"""The signed target receipt must follow the last cooperative checkpoint.

Real temporary files and SHA-256; synthetic release metadata, no TUF/network.
"""
from hashlib import sha256
import os
from types import SimpleNamespace

import pytest

from carr_library.security import updates
from carr_library.security._files import TrustError


PAYLOAD = b'exact signed target bytes'


def release_for(raw):
    return SimpleNamespace(length=len(raw), sha256=sha256(raw).hexdigest())


def mutate(path, change):
    if change in ('replace', 'same-replacement'):
        replacement = path.with_suffix('.new')
        replacement.write_bytes(PAYLOAD if change == 'same-replacement' else b'x' * len(PAYLOAD))
        os.replace(replacement, path)
    elif change == 'overwrite':
        before = path.stat()
        path.write_bytes(b'x' * len(PAYLOAD))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns - 2_000_000_000))
    elif change == 'grow':
        with path.open('ab') as stream:
            stream.write(b'x')
    elif change == 'truncate':
        path.write_bytes(b'x')
    elif change == 'unlink':
        path.unlink()
    elif change == 'hardlink':
        os.link(path, path.with_suffix('.alias'))
    else:
        raise AssertionError(change)


@pytest.mark.parametrize('change', ['replace', 'same-replacement', 'overwrite', 'grow',
                                    'truncate', 'unlink', 'hardlink'])
@pytest.mark.parametrize('admitted', [False, True])
def test_last_checkpoint_cannot_return_stale_target_stamp(tmp_path, change, admitted):
    path = tmp_path / 'package.zip'
    path.write_bytes(PAYLOAD)
    release = release_for(PAYLOAD)
    expected = updates._target_admission(path, release) if admitted else None
    calls = []

    def cancelled():
        calls.append(None)
        # One block: entry, before read, after hash, after descriptor close.
        if len(calls) == 4:
            mutate(path, change)
        return False

    with pytest.raises(TrustError):
        updates._verify_download_bytes(path, release, cancelled, expected=expected)
    assert len(calls) == 4


@pytest.mark.parametrize('raw', [PAYLOAD, b'a' * (1024 * 1024 + 1)], ids=['one-block', 'two-blocks'])
def test_unchanged_target_keeps_exact_stamp(tmp_path, raw):
    path = tmp_path / 'package.zip'
    path.write_bytes(raw)
    release = release_for(raw)
    expected = updates._target_admission(path, release)
    calls = []
    def cancelled():
        calls.append(None)
        return False
    assert updates._verify_download_bytes(path, release, cancelled, expected=expected) == expected
    assert len(calls) == (4 if len(raw) <= 1024 * 1024 else 5)
    assert path.read_bytes() == raw


def test_last_checkpoint_stop_preserves_cache_and_allows_retry(tmp_path):
    path = tmp_path / 'package.zip'
    path.write_bytes(PAYLOAD)
    release = release_for(PAYLOAD)
    expected = updates._target_admission(path, release)
    calls = []
    def cancelled():
        calls.append(None)
        return len(calls) == 4
    with pytest.raises(updates.UpdateCancelled):
        updates._verify_download_bytes(path, release, cancelled, expected=expected)
    assert len(calls) == 4
    assert path.read_bytes() == PAYLOAD
    assert updates._verify_download_bytes(path, release, lambda: False, expected=expected) == expected


def test_wrong_bytes_refused_before_last_checkpoint(tmp_path):
    path = tmp_path / 'package.zip'
    path.write_bytes(b'x' * len(PAYLOAD))
    with pytest.raises(TrustError, match='bytes differ'):
        updates._verify_download_bytes(path, release_for(PAYLOAD), lambda: False)
