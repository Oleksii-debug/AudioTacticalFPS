"""Full standalone bridge against synthetic worker and retained PCM, not ASR inference."""
from hashlib import sha256
import json
from pathlib import Path
import wave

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
    def output_base(self, item):
        return self.results_dir / item['group'] / Path(item['relative']).stem
    def meta_path(self, item):
        return self.output_base(item).with_suffix('.meta')
    def status(self, state):
        pass
    def run(self):
        items = self.discover()
        settings = self.get_settings()
        groups, whole = {}, []
        for item in items:
            language = 'uk' if item['relative'].startswith('uk') else 'en'
            if settings['language'] != 'auto':
                language = settings['language']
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
                if settings['output_' + suffix] and (suffix != 'txt' or settings['output_mode'] == 'separate'):
                    base.with_suffix('.' + suffix).write_text(value, encoding='utf-8')
            title = '### ' + item['relative'] + '\\n' if settings['include_headers'] else ''
            groups.setdefault(item['group'], []).append(title + text)
            title = '### ' + item['group'] + ' / ' + item['relative'] + '\\n' if settings['include_headers'] else ''
            whole.append(title + text)
            self.done += 1
            self.status('running')
        if settings['output_mode'] == 'one_per_folder':
            for name, parts in groups.items():
                (self.results_dir / (name + '.txt')).write_text('\\n\\n'.join(parts) + '\\n', encoding='utf-8')
        if settings['output_mode'] == 'one_whole_job':
            (self.results_dir / 'ALL_TRANSCRIPTS.txt').write_text('\\n\\n'.join(whole) + '\\n', encoding='utf-8')
        self.status_file.write_bytes(FINAL)
'''


def make_job(tmp_path, monkeypatch, *, count=2, final=None, mode='separate', language='auto', headers=False):
    # The exact bridge and all file/receipt operations run; no permanent audit
    # hook inside pytest and no reviewed private recognition runtime is used.
    monkeypatch.setattr(bridge, 'attach_local_boundary', lambda job, stage: None)
    runtime = tmp_path / 'runtime'
    runtime.mkdir()
    worker = runtime / 'supplied_v43.py'
    if final is None:
        final = bridge.canonical(dict(state='завершено', done=count, total=count, failed=0, active_count=0))
    worker.write_text('FINAL = ' + repr(final) + '\n' + WORKER, encoding='utf-8')
    monkeypatch.setattr(bridge, '__file__', str(runtime / 'bridge.py'))
    monkeypatch.setattr(bridge, 'PREPARED_SHA256', sha256(worker.read_bytes()).hexdigest())
    manifest = runtime / 'manifest.json'
    manifest.write_bytes(bridge.canonical(dict(settings={'models_dir': 'models'}, files={
        'models/tiny/model.bin': 'synthetic-model-inventory'})))
    job = tmp_path / 'job'
    job.mkdir()
    (job / 'results').mkdir()
    (job / 'logs').mkdir()
    inputs = []
    for index in range(count):
        root = job / 'inputs' / ('Книга' if index < 2 else 'Second')
        root.mkdir(parents=True, exist_ok=True)
        name = ('uk' if index % 2 == 0 else 'en') + f'-{index}.wav'
        source = root / name
        with wave.open(str(source), 'wb') as stream:
            stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x00' * 16000)
        inputs.append(dict(path=str(source), root=str(root), relative=name,
                           bytes=source.stat().st_size, sha256=sha256(source.read_bytes()).hexdigest()))
    settings = dict(language=language, model='tiny', output_mode=mode, include_headers=headers,
                    **{'output_' + name: True for name in bridge.FORMATS})
    config = dict(run_id='a' * 32, results_root=str(job / 'results'), settings=settings, inputs=inputs,
                  runtime_manifest=str(manifest), runtime_manifest_sha256=sha256(manifest.read_bytes()).hexdigest())
    (job / 'job_config.json').write_bytes(bridge.canonical(config))
    return job, manifest, config


def assert_not_complete(job):
    assert not (job / 'logs/completion-v1.json').exists()
    status = job / 'job_status.json'
    if status.exists():
        assert json.loads(status.read_bytes())['state'] != 'completed'


@pytest.mark.parametrize('count,field,value', [
    (1, 'done', True), (1, 'total', True), (2, 'done', 2.0), (2, 'total', 2.0),
    (1, 'done', 1.0), (1, 'total', 1.0), (2, 'failed', False),
    (2, 'active_count', False), (2, 'failed', 0.0), (2, 'active_count', 0.0),
])
def test_worker_counters_must_be_exact_integers(tmp_path, monkeypatch, count, field, value):
    status = dict(state='завершено', done=count, total=count, failed=0, active_count=0)
    status[field] = value
    job, _, _ = make_job(tmp_path, monkeypatch, count=count, final=bridge.canonical(status))
    with pytest.raises(RuntimeError, match='complete every'):
        bridge.run(job)
    assert_not_complete(job)
    assert not list((job / 'results').iterdir())


def ambiguous(raw, kind):
    if kind == 'duplicate':
        return b'{"unused":0,"unused":1,' + raw[1:]
    if kind == 'nested_duplicate':
        return b'{"unused":{"a":0,"a":1},' + raw[1:]
    if kind == 'nan':
        return b'{"unused":NaN,' + raw[1:]
    if kind == 'infinite':
        return b'{"unused":1e999,' + raw[1:]
    if kind == 'surrogate':
        return b'{"unused":"\\ud800",' + raw[1:]
    if kind == 'utf16':
        return raw.decode('utf-8').encode('utf-16')
    raise AssertionError(kind)


@pytest.mark.parametrize('kind', ['duplicate', 'nested_duplicate', 'nan', 'infinite', 'surrogate', 'utf16'])
def test_ambiguous_worker_status_never_becomes_completion(tmp_path, monkeypatch, kind):
    raw = bridge.canonical(dict(state='завершено', done=2, total=2, failed=0, active_count=0))
    job, _, _ = make_job(tmp_path, monkeypatch, final=ambiguous(raw, kind))
    with pytest.raises(ValueError):
        bridge.run(job)
    assert_not_complete(job)
    assert not list((job / 'results').iterdir())


@pytest.mark.parametrize('kind', ['duplicate', 'nested_duplicate', 'nan', 'infinite', 'surrogate', 'utf16'])
@pytest.mark.parametrize('target', ['config', 'manifest'])
def test_ambiguous_admission_metadata_never_starts_worker(tmp_path, monkeypatch, target, kind):
    job, manifest, config = make_job(tmp_path, monkeypatch)
    cfg = job / 'job_config.json'
    path = cfg if target == 'config' else manifest
    path.write_bytes(ambiguous(path.read_bytes(), kind))
    if target == 'manifest':
        config['runtime_manifest_sha256'] = sha256(manifest.read_bytes()).hexdigest()
        cfg.write_bytes(bridge.canonical(config))
    with pytest.raises(ValueError):
        bridge.run(job)
    assert_not_complete(job)
    assert not (job / 'job_status.json').exists()


@pytest.mark.parametrize('phase', ['after-selection', 'during-publication'])
def test_changed_runtime_manifest_never_becomes_completion(tmp_path, monkeypatch, phase):
    job, manifest, _ = make_job(tmp_path, monkeypatch)
    changed = False
    if phase == 'after-selection':
        select = bridge.selected_outputs

        def selected(*args):
            nonlocal changed
            value = select(*args)
            manifest.write_bytes(b'{}')
            changed = True
            return value

        monkeypatch.setattr(bridge, 'selected_outputs', selected)
    else:
        open_path = Path.open

        def open_and_change(self, *args, **kwargs):
            nonlocal changed
            if not changed and self.is_relative_to(job / 'results') and args == ('xb',):
                manifest.write_bytes(b'{}')
                changed = True
            return open_path(self, *args, **kwargs)

        monkeypatch.setattr(Path, 'open', open_and_change)
    with pytest.raises(ValueError, match='runtime changed'):
        bridge.run(job)
    assert changed
    assert_not_complete(job)
    if phase == 'after-selection':
        assert not list((job / 'results').iterdir())


@pytest.mark.parametrize('language', ['uk', 'en', 'auto'])
@pytest.mark.parametrize('mode,headers', [('separate', False), ('one_per_folder', True), ('one_whole_job', True)])
def test_valid_modes_publish_exact_four_format_receipts(tmp_path, monkeypatch, language, mode, headers):
    job, _, config = make_job(tmp_path, monkeypatch, count=3, mode=mode, language=language, headers=headers)
    bridge.run(job)
    receipt_bytes = (job / 'logs/completion-v1.json').read_bytes()
    receipt = json.loads(receipt_bytes)
    status = json.loads((job / 'job_status.json').read_bytes())
    assert status['state'] == 'completed' and status['done'] == 3
    assert status['completion_sha256'] == sha256(receipt_bytes).hexdigest()
    payload = receipt['payload']
    assert receipt['sha256'] == sha256(bridge.canonical(payload)).hexdigest()
    assert payload['job_config_sha256'] == sha256((job / 'job_config.json').read_bytes()).hexdigest()
    assert payload['output_settings']['output_mode'] == mode
    assert len(payload['outputs']) == {'separate': 12, 'one_per_folder': 11, 'one_whole_job': 10}[mode]
    for row in payload['outputs']:
        path = Path(payload['results_root']) / row['path']
        data = path.read_bytes()
        assert sha256(data).hexdigest() == row['sha256'] and len(data) == row['bytes']
        if row['format'] == 'json':
            meta = json.loads(data)
            assert meta['settings']['language'] == language
            expected = ('uk' if meta['relative'].startswith('uk') else 'en') if language == 'auto' else language
            assert meta['detected_language'] == expected
        elif row['format'] == 'srt':
            assert '00:00:00,000 --> 00:00:01,000' in data.decode('utf-8')
        elif row['format'] == 'vtt':
            assert 'WEBVTT\n\n00:00:00.000 --> 00:00:01.000' in data.decode('utf-8').replace('\r\n', '\n')
    for row in config['inputs']:
        assert sha256(Path(row['path']).read_bytes()).hexdigest() == row['sha256']
