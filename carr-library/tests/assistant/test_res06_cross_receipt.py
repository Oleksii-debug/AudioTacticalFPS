"""The journal must retain the renderer's verified bytes, not a later replacement."""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os

import pytest
from carr_library.assistant import production, scheduling, service


@pytest.fixture
def harness(tmp_path, monkeypatch):
    private, output = tmp_path / 'private', tmp_path / 'output'
    private.mkdir()
    output.mkdir()
    h = SimpleNamespace(mode='normal', stop=False, calls=0, saved=[],
                        original=b'original', second=b'{}', budget=1024**2)
    monkeypatch.setattr(production, 'resolve_ffmpeg', lambda _: tmp_path / 'ffmpeg')
    monkeypatch.setattr(scheduling, 'prepare_run', lambda *args: None)
    monkeypatch.setattr(scheduling, 'settle_run', lambda *args: None)

    def renderer(plan, project, **kwargs):
        h.calls += 1
        project.mkdir()
        h.master, h.other = project / 'Сцена.wav', project / 'таймлайн.json'
        h.master.write_bytes(h.original)
        if h.mode == 'hardlink':
            try:
                os.link(h.master, h.other)
            except OSError:
                pytest.skip('Hard links unavailable on test filesystem.')
        else:
            h.other.write_bytes(h.second)
        def receipt(path):
            data = path.read_bytes()
            return {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}
        return {'status': 'complete', 'output': str(h.master),
                'files': [receipt(h.master), receipt(h.other)]}

    adapter = production.LocalProduction(private, renderer=renderer, registry=object())
    monkeypatch.setattr(adapter, 'plan', lambda *args, **kwargs: SimpleNamespace(
        synthesis_roles=(), source_sha256='0'*64, input_kind='script', scenes=()))
    h.render = lambda: adapter({'operation_id':'a'*32, '_artifact_budget_bytes':h.budget},
                                output, lambda: h.stop, lambda _: None)
    svc = object.__new__(service.AssistantService)
    svc.app = SimpleNamespace(root=private)
    svc.store = SimpleNamespace(lock=lambda _: nullcontext(), control=lambda _: 'run',
                                save=lambda record: h.saved.append(deepcopy(record)))
    h.record = {'id': 'b'*32, 'status': 'queued', 'workspace': None, 'message': '',
                'steps': [{'status':'pending', 'intent':{}, 'result':None, 'message':''}]}
    scope = SimpleNamespace(output_root=output, max_bytes=h.budget, max_files=4, max_seconds=60.0)
    plan = SimpleNamespace(scope=scope, steps=(SimpleNamespace(tool='audio.produce'),))
    svc._load = lambda _: (h.record, plan)
    svc._report = lambda record: deepcopy(record)
    h.service, h.scope = svc, scope

    def dispatch(*args):
        result = h.render()
        if h.mode == 'replace-before':
            replacement = h.master.with_suffix('.tmp')
            replacement.write_bytes(b'z'*len(h.original))
            os.replace(replacement, h.master)
        elif h.mode == 'rewrite-before':
            h.master.write_bytes(b'z'*len(h.original))
        elif h.mode == 'grow-before':
            h.master.write_bytes(h.original+b'new')
        elif h.mode == 'truncate-before':
            h.master.write_bytes(h.original[:1])
        elif h.mode == 'delete-before':
            h.master.unlink()
        elif h.mode == 'swap-order':
            result['artifacts'].reverse()
        elif h.mode == 'omit-other':
            result['artifacts'].pop()
        elif h.mode == 'legacy':
            result.pop('_renderer_receipts', None)
        elif h.mode == 'invalid-receipts':
            result['_renderer_receipts'] = None
        return result
    svc._execute = dispatch
    h.run = lambda: svc.run('b'*32, cancelled=lambda: h.stop)
    return h


def test_adapter_retains_exact_verified_inventory(harness):
    h = harness
    result = h.render()
    assert result['artifacts'] == [str(h.master), str(h.other)]
    assert result['_renderer_receipts'] == [
        {'path': str(path), 'size': len(data), 'sha256': sha256(data).hexdigest()}
        for path, data in ((h.master, h.original), (h.other, h.second))]


@pytest.mark.parametrize('mode', ['replace-before', 'rewrite-before', 'grow-before',
                                  'truncate-before', 'delete-before', 'swap-order',
                                  'omit-other', 'invalid-receipts'])
def test_journal_rejects_changed_or_incomplete_inventory(harness, mode):
    h = harness
    h.mode = mode
    report = h.run()
    assert h.calls == 1
    assert report['status'] in ('attention', 'failed')
    assert report['steps'][0]['result'] is None
    assert all(record['steps'][0]['status'] != 'complete' for record in h.saved)
    assert h.other.read_bytes() == h.second


@pytest.mark.parametrize('mode', ['rewrite', 'replace-same-bytes', 'delete', 'cancel'])
def test_boundary_recheck_after_shared_collector(harness, monkeypatch, mode):
    h = harness
    collect = h.service._artifacts
    def mutate(*args, **kwargs):
        records = collect(*args, **kwargs)
        if mode == 'rewrite':
            h.master.write_bytes(b'z'*len(h.original))
        elif mode == 'replace-same-bytes':
            replacement = h.master.with_suffix('.tmp')
            replacement.write_bytes(h.original)
            os.replace(replacement, h.master)
        elif mode == 'delete':
            h.master.unlink()
        else:
            h.stop = True
        return records
    monkeypatch.setattr(h.service, '_artifacts', mutate)
    report = h.run()
    assert h.calls == 1
    assert report['status'] in (('paused',) if mode == 'cancel' else ('attention', 'failed'))
    assert report['steps'][0]['result'] is None
    assert all(record['steps'][0]['status'] != 'complete' for record in h.saved)
    assert h.other.read_bytes() == h.second


@pytest.mark.parametrize('mode', ['normal', 'legacy', 'empty-second', 'hardlink'])
def test_unchanged_inventory_is_persisted_once(harness, mode):
    h = harness
    h.mode = mode
    if mode == 'empty-second':
        h.second = b''
    report = h.run()
    assert report['status'] == 'complete' and h.calls == 1
    result = report['steps'][0]['result']
    assert '_renderer_receipts' not in result
    assert result['artifacts'] == [
        {'path': str(path), 'size': path.stat().st_size, 'sha256': sha256(path.read_bytes()).hexdigest()}
        for path in (h.master, h.other)]
    assert h.master.read_bytes() == h.original
    assert h.other.read_bytes() == (h.original if mode == 'hardlink' else h.second)
    reopened = h.run()
    assert reopened['status'] == 'complete' and h.calls == 1
    assert reopened['steps'][0]['result'] == result
