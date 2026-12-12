"""Synthetic archive admission and current retained-service roundtrip.

The protocol child is deliberately synthetic; actual historical inference is
qualified separately using the independently pinned private archive.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.models import canonical
from carr_library.library_backup import create_backup, restore_backup
from tests.test_transcription_service import prepared_environment, real_protocol_child


@pytest.fixture
def helper():
    path = Path(__file__).resolve().parents[2] / 'scripts/qualification/res12/qualify_saved_asr_graph.py'
    spec = importlib.util.spec_from_file_location('res12_saved_graph_admission', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def saved_archive(prepared_environment, real_protocol_child, tmp_path):
    service, manifest, source, settings = prepared_environment(settings={
        'output_txt': True, 'output_srt': True, 'output_vtt': True, 'output_json': True})
    identity = service.prepare([source], manifest, settings)
    summary = service.run(identity, manifest, timeout=10)
    definition = service.definition(identity)
    report = dict(schema='resonance-private-asr-product-qualification/1', status='PASS',
        source_commit='a' * 40, runtime_manifest_sha256=summary['runtime_manifest_sha256'],
        actual_inferences=1, exported_files=4, results=[dict(
            status='PASS', language='en', inputs=1, job_id=identity, exported_files=4,
            definition_sha256=sha256(canonical(definition).encode('utf-8')).hexdigest(),
            completion_sha256=summary['completion_sha256'])])
    archive = tmp_path / 'synthetic-evidence.zip'
    with ZipFile(archive, 'x') as output:
        output.writestr('evidence/private-product-qualification.json', json.dumps(report))
        for path in service.library_root.rglob('*'):
            if path.is_file():
                output.write(path, 'evidence/product-en/fixture/' + path.relative_to(service.library_root).as_posix())
    return archive, sha256(archive.read_bytes()).hexdigest()


def test_saved_protocol_data_roundtrip_without_runtime_after_archive_receipt(
        helper, saved_archive, tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'joined')
    app.create_workspace('Source scope')
    archive, pin = saved_archive
    result = helper.receive_saved_jobs(archive, pin, app.root)
    before = helper.verify_received_jobs(app.root, result, tmp_path / 'before')
    backup = tmp_path / 'snapshot'
    seal = create_backup(app, backup)
    app.root.rename(tmp_path / 'detached')
    archive.unlink()
    restored = tmp_path / 'restored'
    restore_backup(backup, restored, seal)
    from carr_library import transcription_service
    def forbidden(*args, **kwargs):
        pytest.fail('A retained archive cannot activate inference.')
    monkeypatch.setattr(transcription_service, 'review_runtime', forbidden)
    monkeypatch.setattr(transcription_service.TranscriptionService, 'run', forbidden)
    assert helper.verify_received_jobs(restored, result, tmp_path / 'after') == before
    assert not app.root.exists()


def test_pin_mismatch_refuses_before_creating_any_job(helper, saved_archive, tmp_path):
    archive, _ = saved_archive
    target = tmp_path / 'refused'
    target.mkdir()
    with pytest.raises(ValueError, match='independently reviewed identity'):
        helper.receive_saved_jobs(archive, '0' * 64, target)
    assert not list(target.iterdir())


def test_changed_completed_output_cannot_be_admitted_even_with_a_new_archive_pin(
        helper, saved_archive, tmp_path):
    archive, _ = saved_archive
    changed = tmp_path / 'changed.zip'
    replaced = 0
    with ZipFile(archive) as source, ZipFile(changed, 'x') as output:
        for row in source.infolist():
            raw = source.read(row)
            if '/results/' in row.filename and row.filename.endswith('.txt'):
                raw = b'Unaccepted changed transcript.'
                replaced += 1
            output.writestr(row, raw)
    assert replaced
    target = tmp_path / 'refused'
    target.mkdir()
    with pytest.raises(ValueError):
        helper.receive_saved_jobs(changed, sha256(changed.read_bytes()).hexdigest(), target)


def test_archive_alias_is_refused_before_any_destination_write(helper, saved_archive, tmp_path):
    archive, _ = saved_archive
    changed = tmp_path / 'alias.zip'
    with ZipFile(archive) as source, ZipFile(changed, 'x') as output:
        for row in source.infolist():
            output.writestr(row, source.read(row))
        output.writestr('EVIDENCE/PRIVATE-PRODUCT-QUALIFICATION.JSON', b'{}')
    target = tmp_path / 'refused'
    target.mkdir()
    with pytest.raises(ValueError, match='duplicate member aliases'):
        helper.receive_saved_jobs(changed, sha256(changed.read_bytes()).hexdigest(), target)
    assert not list(target.iterdir())
