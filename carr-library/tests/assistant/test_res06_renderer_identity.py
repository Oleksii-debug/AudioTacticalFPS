"""Bind assistant renderer admission to the same file identities as its receipts."""
from hashlib import sha256
import os
from pathlib import Path
from threading import Event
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
    def run(*, cancelled=None, content_cancelled=None):
        return adapter({'operation_id':'a'*32, '_artifact_budget_bytes':state.budget},
                       output, (lambda: state.stop) if cancelled is None else cancelled,
                       lambda _: None, content_cancelled=content_cancelled)
    state.run = run
    state.adapter = adapter
    return state


@pytest.mark.parametrize('mutation', ['grow-over-budget', 'truncate', 'replace-same-size', 'overwrite-restored-mtime'])
def test_bind_size_and_digest_to_same_identity(harness, monkeypatch, mutation):
    h = harness
    h.mode = 'change-before-hash'
    h.replacement = {'grow-over-budget': b'x'*(h.budget+1), 'truncate': b'x',
                     'replace-same-size': b'x'*len(h.data),
                     'overwrite-restored-mtime': b'y'*len(h.data)}[mutation]
    actual = production.regular_file
    denied = []

    def mutate(path):
        info = actual(path)
        if Path(path) == h.master and not h.fired:
            h.fired = True
            try:
                if mutation == 'replace-same-size':
                    replacement = path.with_suffix('.tmp')
                    replacement.write_bytes(h.replacement)
                    os.replace(replacement, path)
                else:
                    path.write_bytes(h.replacement)
                    if mutation == 'overwrite-restored-mtime':
                        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
            except PermissionError as error:
                denied.append(error)
                raise
        return info

    monkeypatch.setattr(production, 'regular_file', mutate)
    with pytest.raises((RuntimeError, ValueError), match='changed|checksum|denied|conflicts'):
        h.run()
    assert h.fired and h.calls == 1
    if os.name == 'nt':
        # Exercise the actual native reader and writer. The first budget stat
        # already holds read authority, so denied writes retain original bytes.
        assert len(denied) == 1
        assert h.master.read_bytes() == h.data
        # Failure must close the reader, allowing a later ordinary write.
        h.master.write_bytes(h.data)
    else:
        assert denied == []
        assert h.master.read_bytes() == h.replacement
    assert h.other.read_bytes() == h.second


@pytest.mark.parametrize('boundary', ['later-receipt', 'last-observer'])
def test_final_receipt_rechecks_actual_bytes(harness, monkeypatch, boundary):
    from carr_library import native_file_metadata

    h = harness
    # Equal metadata is possible on real filesystems. Keep real file handles,
    # writes and hashes on both platforms, and require bytes to decide.
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
    monkeypatch.setattr(production, 'path_change_time', lambda path: 1)
    monkeypatch.setattr(production, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    real_hash, real_stat = production.sha256_file, production.regular_file
    later_stats = 0
    armed = False

    def change_master():
        h.fired = True
        before = h.master.stat()
        h.master.write_bytes(b'z' * len(h.data))
        os.utime(h.master, ns=(before.st_atime_ns, before.st_mtime_ns))

    def hash_file(path, **kwargs):
        if boundary == 'later-receipt' and Path(path) == h.other and not h.fired:
            change_master()
        return real_hash(path, **kwargs)

    def stat_file(path):
        nonlocal later_stats, armed
        info = real_stat(path)
        if Path(path) == h.other:
            later_stats += 1
            if later_stats == 2:
                # The last ordinary observer follows the first final sweep.
                armed = True
        return info

    def observer():
        if boundary == 'last-observer' and armed and not h.fired:
            change_master()
        return False

    monkeypatch.setattr(production, 'sha256_file', hash_file)
    monkeypatch.setattr(production, 'regular_file', stat_file)
    with pytest.raises(RuntimeError, match='changed before acceptance'):
        h.run(cancelled=observer)
    assert h.fired and h.calls == 1
    assert h.master.read_bytes() == b'z' * len(h.data)
    assert h.other.read_bytes() == h.second


def test_final_receipt_keeps_validated_marker_bytes(harness, monkeypatch):
    from carr_library import native_file_metadata
    from carr_library.audio.models import digest
    from carr_library.audio.production import _public_result

    h = harness
    run_key = 'b' * 64
    document = {'fixture': 'reviewed production plan'}
    plan = SimpleNamespace(synthesis_roles=(), source_sha256='0'*64,
                           input_kind='script', scenes=(), output_format='wav',
                           to_dict=lambda: document)

    def renderer(plan, project, **kwargs):
        h.calls += 1
        directory = project / 'renders' / run_key
        directory.mkdir(parents=True)
        h.master, h.other = directory / 'master.wav', directory / 'timeline.json'
        h.master.write_bytes(h.data)
        h.other.write_bytes(h.second)
        h.marker = directory / 'complete.json'
        published = {
            'schema_version': 1, 'status': 'complete', 'run_key': run_key,
            'output_name': h.master.name, 'stem_names': [], 'duration_seconds': 1.0,
            'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
            'plan_sha256': digest(plan.to_dict()),
            'files': [{'name': path.name, 'size': path.stat().st_size,
                       'sha256': sha256(path.read_bytes()).hexdigest()}
                      for path in (h.master, h.other)],
        }
        jobs.atomic_json(h.marker, published)
        return _public_result(published, directory)

    monkeypatch.setattr(production, 'render_project', renderer)
    monkeypatch.setattr(h.adapter, 'renderer', renderer)
    monkeypatch.setattr(h.adapter, 'plan', lambda *args, **kwargs: plan)
    monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
    monkeypatch.setattr(production, 'path_change_time', lambda path: 1)
    monkeypatch.setattr(production, 'stream_change_time', lambda stream: 1)
    monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
    real_stat = production.regular_file
    marker_stats = 0

    def stat_file(path):
        nonlocal marker_stats
        info = real_stat(path)
        if Path(path) == h.marker:
            marker_stats += 1
        return info

    def observer():
        if marker_stats == 2 and not h.fired:
            h.fired = True
            before, raw = h.marker.stat(), h.marker.read_bytes()
            changed = raw.replace(b'"complete"', b'"replaced"')
            assert changed != raw and len(changed) == len(raw)
            h.marker.write_bytes(changed)
            os.utime(h.marker, ns=(before.st_atime_ns, before.st_mtime_ns))
        return False

    monkeypatch.setattr(production, 'regular_file', stat_file)
    with pytest.raises(RuntimeError, match='changed before acceptance'):
        h.run(cancelled=observer)
    assert h.fired and h.calls == 1
    assert jobs.read_json(h.marker)['status'] == 'replaced'
    assert h.master.read_bytes() == h.data and h.other.read_bytes() == h.second


@pytest.mark.parametrize('signal', ['explicit', 'event'])
def test_final_receipt_read_obeys_pure_stop(harness, monkeypatch, signal):
    h = harness
    h.data = b'x' * (2 * 1024**2 + 11)
    h.budget = 4 * 1024**2
    event = Event()
    real_hash, real_open = production.sha256_file, jobs._open_payload_file
    observed = {'master_hashes': 0, 'observers': 0, 'final_observers': None, 'reads': []}

    class Reader:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def read(self, size=-1):
            data = self.stream.read(size)
            if observed['master_hashes'] == 2:
                observed['reads'].append(size)
                event.set()
            return data

    def hash_file(path, **kwargs):
        if Path(path) == h.master:
            observed['master_hashes'] += 1
            if observed['master_hashes'] == 2:
                observed['final_observers'] = observed['observers']
        return real_hash(path, **kwargs)

    def observer():
        observed['observers'] += 1
        return False

    monkeypatch.setattr(production, 'sha256_file', hash_file)
    monkeypatch.setattr(jobs, '_open_payload_file', lambda path: Reader(real_open(path)))
    with pytest.raises(jobs.RenderCancelled):
        h.run(cancelled=event.is_set if signal == 'event' else observer,
              content_cancelled=event.is_set if signal == 'explicit' else None)
    assert h.calls == 1 and event.is_set()
    assert observed['master_hashes'] == 2
    assert observed['reads'] == [1024**2]
    assert observed['final_observers'] == observed['observers']
    assert h.master.read_bytes() == h.data and h.other.read_bytes() == h.second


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
