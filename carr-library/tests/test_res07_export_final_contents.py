"""Final saved exports must still contain the accepted retained text and receipt."""
import hashlib
import json
from pathlib import Path

import pytest

from carr_library import transcription_exports as exports
from tests.test_transcription_service import prepared_environment, real_protocol_child


@pytest.mark.parametrize('which', ['transcript', 'receipt'])
@pytest.mark.parametrize('boundary', [1, 2])
def test_last_stop_observer_cannot_publish_changed_staged_contents(
        prepared_environment, real_protocol_child, tmp_path, monkeypatch, which, boundary):
    service, manifest, original, settings = prepared_environment(
        settings={'output_srt': True, 'output_json': True})
    identity = service.prepare([original], manifest, settings)
    summary = service.run(identity, manifest, timeout=10)
    accepted = {row['path']: (Path(summary['results_root']) / row['path']).read_bytes()
                for row in summary['outputs']}
    target = tmp_path / 'final-content-export'
    original_inventory = exports._verify_stage_inventory
    original_publish = exports.jobs.publish_noreplace
    observed, armed, changed = [], [], []
    publication_boundary = [0]

    def publish(stage, destination, **kwargs):
        if destination != target:
            return original_publish(stage, destination, **kwargs)
        # Exercise both real publisher boundaries, before and after the final
        # directory sync, independently of extra validation passes.
        cancelled = kwargs.pop('cancelled')
        def publisher_stop():
            publication_boundary[0] += 1
            return cancelled()
        return original_publish(stage, destination, cancelled=publisher_stop, **kwargs)

    def checked(stage, *args, **kwargs):
        result = original_inventory(stage, *args, **kwargs)
        if publication_boundary[0] == boundary and boundary not in observed:
            observed.append(boundary)
            armed.append(stage)
        return result

    def stop_observer():
        if armed:
            stage = armed.pop()
            if which == 'transcript':
                row = next(row for row in summary['outputs'] if row['format'] == 'txt')
                path = stage / 'files' / row['path']
                before = path.read_bytes()
                path.write_bytes(b'X' + before[1:])
            else:
                path = stage / 'transcription-export.json'
                value = json.loads(path.read_bytes())
                value['completion_sha256'] = '0' * 64
                path.write_text(json.dumps(value), encoding='utf-8')
            changed.append(path.name)
        return False

    monkeypatch.setattr(exports, '_verify_stage_inventory', checked)
    monkeypatch.setattr(exports.jobs, 'publish_noreplace', publish)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        exports.export_results(service, identity, target, cancelled=stop_observer)
    assert changed
    assert publication_boundary[0] >= boundary
    assert not target.exists()
    assert not list(tmp_path.glob('.transcription-export-*'))
    assert service.completed(identity)['completion_sha256'] == summary['completion_sha256']
    assert all((Path(summary['results_root']) / name).read_bytes() == raw
               for name, raw in accepted.items())
    assert all(hashlib.sha256(raw).hexdigest() == next(
        row['sha256'] for row in summary['outputs'] if row['path'] == name)
        for name, raw in accepted.items())
