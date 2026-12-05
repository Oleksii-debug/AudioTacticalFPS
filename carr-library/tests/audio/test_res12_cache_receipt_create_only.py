"""Immutable cache receipts cannot overwrite another publisher's record."""
import os
import wave

import pytest

from carr_library.audio import jobs


KEY = 'b' * 64
FOREIGN = b'{"external": "independent receipt"}\n'


def fixture(tmp_path):
    source = tmp_path / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 64)
    source.with_suffix('.mid').write_bytes(b'synthetic companion')
    cache = jobs.ChunkCache(tmp_path / 'cache')
    receipt = cache.root / (KEY + '.json')
    return source, cache, receipt


@pytest.mark.parametrize('point', ['existing', 'after_payload', 'after_stage'])
def test_seal_never_replaces_foreign_receipt(tmp_path, monkeypatch, point):
    source, cache, receipt = fixture(tmp_path)
    payload = cache.root / (KEY + '.wav')
    companion = cache.root / (KEY + '.mid')
    source_before = source.read_bytes()
    companion_before = source.with_suffix('.mid').read_bytes()
    foreign_identity = []

    def publish_foreign():
        receipt.write_bytes(FOREIGN)
        foreign_identity.append((receipt.stat().st_ino, receipt.stat().st_mtime_ns))

    if point == 'existing':
        publish_foreign()
    elif point == 'after_payload':
        real_publish = jobs.publish_new

        def publish(*args, **kwargs):
            result = real_publish(*args, **kwargs)
            if args[1] == payload:
                publish_foreign()
            return result

        monkeypatch.setattr(jobs, 'publish_new', publish)
    else:
        real_admit = jobs._admit_json_stage

        def admit(*args, **kwargs):
            result = real_admit(*args, **kwargs)
            publish_foreign()
            return result

        monkeypatch.setattr(jobs, '_admit_json_stage', admit)

    with pytest.raises(FileExistsError):
        cache.seal(KEY, source, companions=('.mid',))
    assert receipt.read_bytes() == FOREIGN
    assert (receipt.stat().st_ino, receipt.stat().st_mtime_ns) == foreign_identity[0]
    assert not list(cache.root.glob('.checkpoint-*'))
    assert not list(cache.root.glob('.publish-*'))
    assert source.read_bytes() == source_before
    assert source.with_suffix('.mid').read_bytes() == companion_before
    if point == 'existing':
        assert not payload.exists() and not companion.exists()
    else:
        # A visible receipt may describe payloads. Do not delete them until
        # ordinary cache verification can inspect the complete inventory.
        assert payload.read_bytes() == source_before
        assert companion.read_bytes() == companion_before
        assert cache.used == jobs.storage_bytes(cache.root)


def test_native_no_replace_protects_receipt_after_admission(tmp_path, monkeypatch):
    source, cache, receipt = fixture(tmp_path)
    if os.name == 'nt':
        real_rename = os.rename

        def rename(src, dst, *args, **kwargs):
            if dst == receipt:
                receipt.write_bytes(FOREIGN)
            return real_rename(src, dst, *args, **kwargs)

        monkeypatch.setattr(os, 'rename', rename)
    elif jobs.sys.platform.startswith('linux'):
        real_cdll = jobs.ctypes.CDLL

        class Rename:
            def __init__(self, real):
                self.real = real

            def __call__(self, *args):
                if os.fsdecode(args[3]) == str(receipt):
                    receipt.write_bytes(FOREIGN)
                return self.real(*args)

        class Library:
            def __init__(self, real):
                self.renameat2 = Rename(real.renameat2)

        def cdll(*args, **kwargs):
            return Library(real_cdll(*args, **kwargs))

        monkeypatch.setattr(jobs.ctypes, 'CDLL', cdll)
    else:
        pytest.skip('Native no-replace supported on Windows/Linux.')

    with pytest.raises(FileExistsError):
        cache.seal(KEY, source)
    assert receipt.read_bytes() == FOREIGN
    assert (cache.root / (KEY + '.wav')).read_bytes() == source.read_bytes()
    assert not list(cache.root.glob('.checkpoint-*'))
    assert cache.used == jobs.storage_bytes(cache.root)


def test_normal_seal_reuses_exact_immutable_receipt(tmp_path):
    source, cache, receipt = fixture(tmp_path)
    target, metadata = cache.seal(KEY, source, companions=('.mid',))
    before = {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
              for p in cache.root.iterdir()}
    assert jobs.ChunkCache(cache.root).get(KEY) == (target, metadata)
    with pytest.raises(FileExistsError):
        cache.seal(KEY, source, companions=('.mid',))
    assert {p.name: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns)
            for p in cache.root.iterdir()} == before


def test_normal_mutable_checkpoint_still_replaces(tmp_path):
    receipt = tmp_path / 'mutable.json'
    jobs.atomic_json(receipt, {'generation': 1})
    jobs.atomic_json(receipt, {'generation': 2})
    assert jobs.read_json(receipt) == {'generation': 2}
