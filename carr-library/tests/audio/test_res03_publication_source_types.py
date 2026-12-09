"""Completed publication must not accept numerically equal but differently typed receipts."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import publishing as pub


@pytest.fixture
def completed(tmp_path, monkeypatch):
    run = 'a' * 64
    root = tmp_path / 'project'
    directory = root / 'renders' / run
    directory.mkdir(parents=True)
    plan_data = {'source': 'Synthetic'}
    plan = SimpleNamespace(source_sha256='b' * 64, sample_rate=16000,
                           input_kind='script', to_dict=lambda: plan_data)
    chapters = [{'id': 'chapter', 'title': 'Chapter', 'start_frame': 0,
                 'end_frame': 1, 'sample_rate': 16000}]
    timeline = {'chapters': chapters}
    master = directory / 'master.wav'
    with wave.open(str(master), 'wb') as stream:
        stream.setparams((2, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00' * 4)
    (directory / 'timeline.json').write_text(json.dumps(timeline), encoding='utf-8')
    (directory / 'subtitles.srt').write_text('Synthetic', encoding='utf-8')
    files = [{'name': p.name, 'size': p.stat().st_size,
              'sha256': sha256(p.read_bytes()).hexdigest()} for p in
             (master, directory / 'timeline.json', directory / 'subtitles.srt')]
    receipt = {'schema_version': 1, 'status': 'complete', 'run_key': run,
               'source_sha256': plan.source_sha256, 'plan_sha256': pub.digest(plan_data),
               'sample_rate': 16000, 'frames': 1, 'chapters': deepcopy(chapters),
               'duration_seconds': 1 / 16000, 'files': files}
    path = directory / 'complete.json'
    (root / ('plan-' + run + '.json')).write_text(json.dumps(plan_data), encoding='utf-8')
    monkeypatch.setattr(pub, 'ProductionPlan', SimpleNamespace(from_dict=lambda _: plan))
    monkeypatch.setattr(pub, '_segments', lambda *args: ([], [], 1 / 16000))
    service = pub.PublicationService.__new__(pub.PublicationService)
    service.root, service.max_bytes, service.expected_plan_sha256 = root, 1024**2, None
    return service, run, path, receipt


@pytest.mark.parametrize('bad', [True, 1.0])
def test_schema_requires_integer(completed, bad):
    service, run, path, receipt = completed
    receipt['schema_version'] = bad
    path.write_text(json.dumps(receipt), encoding='utf-8')
    with pytest.raises(ValueError, match='typed-plan binding'):
        service._source(run, lambda: None, lambda _: None)


@pytest.mark.parametrize('field,bad', [('start_frame', False), ('start_frame', 0.0),
    ('end_frame', True), ('end_frame', 1.0), ('sample_rate', 16000.0)])
def test_chapter_metadata_requires_exact_json_type(completed, field, bad):
    service, run, path, receipt = completed
    receipt['chapters'][0][field] = bad
    path.write_text(json.dumps(receipt), encoding='utf-8')
    before = path.read_bytes()
    with pytest.raises(ValueError, match='measured plan and timeline'):
        service._source(run, lambda: None, lambda _: None)
    assert path.read_bytes() == before


def test_valid_receipt_retains_exact_artifacts(completed):
    service, run, path, receipt = completed
    path.write_text(json.dumps(receipt), encoding='utf-8')
    before = path.read_bytes()
    _, timeline, _, proof, info = service._source(run, lambda: None, lambda _: None)
    assert info.frames == 1 and info.rate == 16000 and info.channels == 2
    assert timeline['chapters'] == receipt['chapters']
    assert proof['artifacts'] == sorted(receipt['files'], key=lambda x: x['name'])
    assert path.read_bytes() == before
