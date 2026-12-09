"""Bind assistant renderer admission to the same file identities as its receipts."""
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.assistant import production
from carr_library.audio import jobs


@pytest.fixture
def harness(tmp_path, monkeypatch):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    monkeypatch.setattr(production, 'resolve_ffmpeg', lambda _: tmp_path / 'ffmpeg')
    state = SimpleNamespace(mode='normal', stop=False, calls=0, fired=False,
                            budget=1024**2, data=b'original', second=b'{}')

    def renderer(plan, project, **kwargs):
        state.calls += 1
        project.mkdir()
        master = project / 'Сцена.wav'
        master.write_bytes(state.data)
        other = project / 'timeline.json'
        if state.mode == 'hardlink':
            try:
                os.link(master, other)
            except OSError:
                pytest.skip('The test filesystem does not support hard links.')
        else:
            other.write_bytes(state.second)
        state.master, state.other = master, other
        def receipt(path):
            data = path.read_bytes()
            return {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}
        records = [receipt(master), receipt(other)]
        if state.mode == 'change-before-hash':
            records[0]['sha256'] = sha256(state.replacement).hexdigest()
        elif state.mode == 'bad-digest':
            records[0]['sha256'] = '0' * 64
        elif state.mode == 'bad-size':
            records[0]['size'] += 1
        return {'status': 'complete', 'output': str(master), 'files': records}

    adapter = production.LocalProduction(private, renderer=renderer, registry=object())
    monkeypatch.setattr(adapter, 'plan', lambda *args, **kwargs: SimpleNamespace(
        synthesis_roles=(), source_sha256='0'*64, input_kind='script', scenes=()))
    state.run = lambda: adapter({'operation_id':'a'*32, '_artifact_budget_bytes':state.budget},
                                output, lambda: state.stop, lambda _: None)
    return state


@pytest.mark.parametrize('mutation', ['grow-over-budget', 'truncate', 'replace-same-size', 'overwrite-restored-mtime'])
def test_bind_size_and_digest_to_same_identity(harness, monkeypatch, mutation):
    h = harness
    h.mode = 'change-before-hash'
    h.replacement = {'grow-over-budget': b'x'*(h.budget+1), 'truncate': b'x',
                     'replace-same-size': b'x'*len(h.data),
                     'overwrite-restored-mtime': b'y'*len(h.data)}[mutation]
    actual = production.regular_file

    def mutate(path):
        info = actual(path)
        if Path(path) == h.master and not h.fired:
            h.fired = True
            if mutation == 'replace-same-size':
                replacement = path.with_suffix('.tmp')
                replacement.write_bytes(h.replacement)
                os.replace(replacement, path)
            else:
                path.write_bytes(h.replacement)
                if mutation == 'overwrite-restored-mtime':
                    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        return info

    monkeypatch.setattr(production, 'regular_file', mutate)
    with pytest.raises((RuntimeError, ValueError), match='changed|checksum'):
        h.run()
    assert h.fired and h.calls == 1
    # Windows denies the actual attempted writer under the admitted reader;
    # POSIX detects the real mutation at the identity/content boundary.
    assert h.master.read_bytes() == (h.data if os.name == 'nt' else h.replacement)


@pytest.mark.parametrize('mutation', ['replace', 'delete', 'grow', 'truncate', 'overwrite',
                                     'overwrite-restored-mtime'])
def test_earlier_verified_artifact_changed_during_later_receipt(harness, monkeypatch, mutation):
    h = harness
    if mutation == 'overwrite-restored-mtime':
        # Independently force all metadata freshness signals to coincide.
        # The real content recheck, not a simulated digest, must refuse.
        from carr_library import native_file_metadata
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
        monkeypatch.setattr(production, 'path_change_time', lambda path: 1)
        monkeypatch.setattr(production, 'stream_change_time', lambda stream: 1)
        monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    actual = production.sha256_file
    def digest(path, **kwargs):
        if Path(path) == h.other and not h.fired:
            h.fired = True
            if mutation == 'replace':
                replacement = h.master.with_suffix('.tmp')
                replacement.write_bytes(h.data)
                os.replace(replacement, h.master)
            elif mutation == 'delete':
                h.master.unlink()
            elif mutation == 'grow':
                h.master.write_bytes(h.data+b'new')
            elif mutation == 'truncate':
                h.master.write_bytes(h.data[:1])
            else:
                original = h.master.stat()
                h.master.write_bytes(b'z'*len(h.data))
                stamp = (original.st_mtime_ns if mutation == 'overwrite-restored-mtime'
                         else original.st_mtime_ns + 1_000_000_000)
                os.utime(h.master, ns=(original.st_atime_ns, stamp))
        return actual(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', digest)
    with pytest.raises((RuntimeError, OSError, ValueError)):
        h.run()
    assert h.fired and h.calls == 1


def test_late_cancel_before_receipt_acceptance(harness, monkeypatch):
    h = harness
    actual = production.sha256_file
    def digest(path, **kwargs):
        value = actual(path, **kwargs)
        if Path(path) == h.other:
            h.stop = True
        return value
    monkeypatch.setattr(production, 'sha256_file', digest)
    with pytest.raises(jobs.RenderCancelled):
        h.run()
    assert h.calls == 1 and h.stop
    assert h.master.read_bytes() == h.data and h.other.read_bytes() == h.second


@pytest.mark.parametrize('mode', ['normal', 'empty-second', 'exact-budget', 'hardlink'])
def test_stable_unicode_inventory_is_accepted(harness, mode):
    h = harness
    if mode == 'empty-second':
        h.second = b''
    elif mode == 'exact-budget':
        h.data = b'x'*(h.budget-len(h.second))
    elif mode == 'hardlink':
        h.mode = mode
    result = h.run()
    assert h.calls == 1 and result['output'] == str(h.master)
    assert result['artifacts'] == [str(h.master), str(h.other)]
    assert h.master.read_bytes() == h.data
    assert h.other.read_bytes() == (h.data if mode == 'hardlink' else h.second)


@pytest.mark.parametrize('mode', ['bad-digest', 'bad-size', 'over-budget'])
def test_invalid_receipt_still_rejected(harness, mode):
    h = harness
    h.mode = mode
    if mode == 'over-budget':
        h.data = b'x'*h.budget
    with pytest.raises(ValueError, match='checksum|budget'):
        h.run()
    assert h.calls == 1
