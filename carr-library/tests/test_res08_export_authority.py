"""Export authority must remain valid until the final no-replace publication."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path

import pytest
from carr_library.audio import media_conversion as mc


@pytest.fixture
def export_case(tmp_path, monkeypatch):
    root = tmp_path / 'library'
    job = root / mc.DIRECTORY / ('a' * 32)
    job.mkdir(parents=True)
    dest = tmp_path / 'export'
    service = mc.MediaConversionService(root)
    state = {'stale': False, 'stop': False, 'point': None, 'fault': None, 'reads': 0}
    actual_current = service._current

    def current():
        if state['stale']:
            raise ValueError('The selected media library has changed; reopen the tool.')
        actual_current()

    monkeypatch.setattr(service, '_current', current)
    rows, receipts, originals = [], [], {}
    for i, suffix in enumerate(('wav', 'flac'), 1):
        path = job / 'results' / f'{i:06d}' / f'{i:06d}-запис.{suffix}'
        path.parent.mkdir(parents=True)
        payload = (f'synthetic-{i}'.encode()) * 16384
        path.write_bytes(payload)
        originals[path] = payload
        rows.append({'index': i, 'origin': str(root / 'private-original')})
        receipts.append({'index': i, 'output': {'path': path.name, 'bytes': len(payload),
                                                'sha256': sha256(payload).hexdigest()}})
    definition = {'inputs': rows}

    def hit(point):
        if state['point'] == point:
            state[state['fault']] = True

    original_lock = mc.project_lock
    @contextmanager
    def lock(*args, **kwargs):
        with original_lock(*args, **kwargs):
            hit('lock')
            yield

    def read(_job):
        state['reads'] += 1
        return definition

    def verify(_job, _definition, *, cancelled):
        hit('inventory')
        mc.media_worker.check(cancelled)
        hit('after_inventory')
        return tuple(receipts)

    original_copy, original_hash = mc.publish_new, mc._hash
    original_json, original_publish = mc.atomic_json, mc.publish_noreplace

    def copy(source, target, *, cancelled):
        hit('copy')
        original_copy(source, target, cancelled=cancelled)
        hit('after_copy')

    def checksum(path, expected, cancelled):
        hit('checksum')
        result = original_hash(path, expected, cancelled)
        hit('after_checksum')
        return result

    def manifest(path, value):
        original_json(path, value)
        hit('manifest')

    def publish(stage, target, *, cancelled):
        hit('publication')
        original_publish(stage, target, cancelled=cancelled)
        hit('after_publication')

    for name, value in [('project_lock', lock), ('read_definition', read),
                        ('verified_results', verify), ('publish_new', copy), ('_hash', checksum),
                        ('atomic_json', manifest), ('publish_noreplace', publish)]:
        monkeypatch.setattr(mc, name, value)
    return service, job, dest, state, originals, receipts, hit


@pytest.mark.parametrize('point', ['before', 'lock', 'inventory', 'after_inventory', 'copy',
                                   'after_copy', 'checksum', 'after_checksum', 'manifest', 'publication'])
@pytest.mark.parametrize('fault', ['stale', 'stop'])
def test_export_rejects_lost_authority(export_case, point, fault):
    service, job, dest, state, originals, _, hit = export_case
    state.update(point=point, fault=fault)
    hit('before')
    expected = ValueError if fault == 'stale' else (InterruptedError, mc.RenderCancelled, mc.AudioCancelled)
    with pytest.raises(expected):
        service.export(job.name, dest, cancelled=lambda: state['stop'])
    assert not dest.exists()
    assert not list(dest.parent.glob('.media-export-*'))
    assert all(path.read_bytes() == payload for path, payload in originals.items())
    if point in ('before', 'lock'):
        assert state['reads'] == 0


@pytest.mark.parametrize('fault', [None, 'stale', 'stop'])
def test_export_preserves_commit_point(export_case, fault):
    service, job, dest, state, originals, receipts, _ = export_case
    state.update(point='after_publication', fault=fault)
    if fault is None:
        state['point'] = None
    assert service.export(job.name, dest, cancelled=lambda: state['stop']) == dest
    assert not list(dest.parent.glob('.media-export-*'))
    for path, payload in originals.items():
        assert (dest / path.name).read_bytes() == payload == path.read_bytes()
        assert (dest / path.name).stat().st_ino != path.stat().st_ino
    manifest = json.loads((dest / 'media-export.json').read_text(encoding='utf-8'))
    assert manifest['outputs'] == receipts
    assert 'private-original' not in json.dumps(manifest)


def test_export_never_replaces_existing_destination(export_case):
    service, job, dest, _, originals, _, _ = export_case
    dest.mkdir()
    sentinel = dest / 'existing'
    sentinel.write_bytes(b'keep')
    with pytest.raises(FileExistsError):
        service.export(job.name, dest)
    assert sentinel.read_bytes() == b'keep'
    assert all(p.read_bytes() == data for p, data in originals.items())


def test_export_rejects_changed_reviewed_parent(export_case):
    service, job, dest, _, _, _, _ = export_case
    info = dest.parent.stat()
    with pytest.raises(ValueError, match='parent changed'):
        service.export(job.name, dest, parent_identity=(info.st_dev, info.st_ino + 1))
    assert not dest.exists()
