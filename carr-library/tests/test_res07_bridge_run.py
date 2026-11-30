"""Run the actual bridge over a synthetic worker; no private ASR or model."""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from scripts import supplied_asr_v43_bridge as bridge


WORKER = '''from pathlib import Path
import json

normalize_text = str.strip

def segments_to_srt(segments):
    return '1\\n00:00:00,000 --> 00:00:01,000\\n' + segments[0]['text'] + '\\n'

def segments_to_vtt(segments):
    return 'WEBVTT\\n\\n00:00:00.000 --> 00:00:01.000\\n' + segments[0]['text'] + '\\n'

class Worker:
    def __init__(self, stage):
        self.results_dir = stage / 'results'
        self.status_file = stage / 'status.json'
        self.done = 0
    def meta_path(self, item):
        return self.output_base(item).with_suffix('.meta')
    def output_base(self, item):
        return self.results_dir / item['group'] / Path(item['relative']).stem
    def status(self, state):
        pass
    def run(self):
        items = self.discover()
        for item in items:
            settings = self.get_settings()
            language = 'uk' if item['relative'] == 'uk.wav' else 'en'
            text = 'Привіт world' if language == 'uk' else 'Hello world'
            segments = [dict(start=0.0, end=1.0, text=text)]
            meta = dict(source=item['path'], relative=item['relative'], group=item['group'],
                        settings=settings, selected_language=settings['language'], detected_language=language,
                        v43_attempt='original', v43_attempt_no=1, text=text, segments=segments, duration=1.0)
            base = self.output_base(item)
            base.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(meta, ensure_ascii=False)
            self.meta_path(item).write_text(raw, encoding='utf-8')
            for suffix, value in [('txt', text + '\\n'), ('json', raw),
                                  ('srt', segments_to_srt(segments)), ('vtt', segments_to_vtt(segments))]:
                base.with_suffix('.' + suffix).write_text(value, encoding='utf-8')
            self.done += 1
            self.status('running')
        self.status_file.write_text(json.dumps(dict(state='завершено', done=self.done,
            total=len(items), failed=0, active_count=0)), encoding='utf-8')
'''


@pytest.fixture
def job_fixture(tmp_path, monkeypatch):
    # Do not install a permanent process-wide audit hook inside pytest. The
    # native network boundary is not being qualified by this synthetic fixture.
    monkeypatch.setattr(bridge, 'attach_local_boundary', lambda job, stage: None)
    runtime = tmp_path / 'runtime'
    runtime.mkdir()
    worker = runtime / 'supplied_v43.py'
    worker.write_text(WORKER, encoding='utf-8')
    monkeypatch.setattr(bridge, '__file__', str(runtime / 'bridge.py'))
    monkeypatch.setattr(bridge, 'PREPARED_SHA256', sha256(worker.read_bytes()).hexdigest())
    manifest = runtime / 'manifest.json'
    manifest.write_text(json.dumps(dict(settings={'models_dir': 'models'}, files={
        'models/tiny/model.bin': 'synthetic-model-inventory'})), encoding='utf-8')
    job = tmp_path / 'job'
    root = job / 'inputs' / 'group'
    root.mkdir(parents=True)
    (job / 'results').mkdir()
    (job / 'logs').mkdir()
    inputs = []
    for name in ('uk.wav', 'en.wav'):
        source = root / name
        source.write_bytes(('synthetic audio ' + name).encode())
        inputs.append(dict(path=str(source), root=str(root), relative=name,
                           bytes=source.stat().st_size, sha256=sha256(source.read_bytes()).hexdigest()))
    settings = dict(language='auto', model='tiny', output_mode='separate', include_headers=False,
                    **{'output_' + f: True for f in bridge.FORMATS})
    config = dict(run_id='a' * 32, results_root=str(job / 'results'), settings=settings, inputs=inputs,
                  runtime_manifest=str(manifest), runtime_manifest_sha256=sha256(manifest.read_bytes()).hexdigest())
    (job / 'job_config.json').write_text(json.dumps(config), encoding='utf-8')
    return job, worker, manifest


def assert_complete(job):
    receipt = json.loads((job / 'logs/completion-v1.json').read_bytes())
    payload = receipt['payload']
    assert receipt['sha256'] == sha256(bridge.canonical(payload)).hexdigest()
    status = json.loads((job / 'job_status.json').read_bytes())
    assert status['state'] == 'completed' and status['done'] == 2
    outputs = payload['outputs']
    assert len(outputs) == 8
    for index in (0, 1):
        assert {row['format'] for row in outputs if row['source_indexes'] == [index]} == set(bridge.FORMATS)
    for row in outputs:
        data = (Path(payload['results_root']) / row['path']).read_bytes()
        assert len(data) == row['bytes'] and sha256(data).hexdigest() == row['sha256']
    assert 'Привіт world' in (Path(payload['results_root']) / 'input-0001/uk.txt').read_text(encoding='utf-8')


def test_run_two_inputs_four_formats(job_fixture):
    job, _, _ = job_fixture
    bridge.run(job)
    assert_complete(job)


def test_run_does_not_execute_source_replacement_after_hash(job_fixture, monkeypatch):
    job, worker, _ = job_fixture
    def replace_source(job, stage):
        worker.write_text('raise RuntimeError("unverified replacement executed")', encoding='utf-8')
    monkeypatch.setattr(bridge, 'attach_local_boundary', replace_source)
    bridge.run(job)
    assert_complete(job)


def test_run_refuses_output_replacement_after_format_check(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    select = bridge.selected_outputs
    def replace_output(*args):
        selected = select(*args)
        path = next(path for path in selected if path.name == 'uk.txt')
        path.write_bytes(path.read_bytes().replace(b'world', b'WORLD'))
        return selected
    monkeypatch.setattr(bridge, 'selected_outputs', replace_output)
    with pytest.raises(ValueError, match='changed after format verification'):
        bridge.run(job)
    assert not (job / 'logs/completion-v1.json').exists()
    assert json.loads((job / 'job_status.json').read_bytes())['state'] != 'completed'


def test_run_refuses_changed_manifest(job_fixture):
    job, _, manifest = job_fixture
    manifest.write_bytes(b'{}')
    with pytest.raises(ValueError, match='runtime changed'):
        bridge.run(job)
    assert not (job / 'logs/completion-v1.json').exists()


def test_run_stop_after_format_check_does_not_publish_receipt(job_fixture, monkeypatch):
    job, _, _ = job_fixture
    select = bridge.selected_outputs
    def stop(*args):
        selected = select(*args)
        (job / 'stop.flag').touch()
        return selected
    monkeypatch.setattr(bridge, 'selected_outputs', stop)
    with pytest.raises(InterruptedError):
        bridge.run(job)
    assert not (job / 'logs/completion-v1.json').exists()
