"""Source-only regression checks for synthetic smoke evidence admission."""
import hashlib
import json
import sys

import pytest

import run_product_smoke as smoke

RUNTIME_PIN = 'a' * 64


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_corpus(tmp_path, mode='multilingual'):
    corpus = tmp_path / 'corpus'
    corpus.mkdir()
    rows = []
    for name in smoke.SELECTIONS[mode]:
        data = ('fixture:' + name).encode()
        (corpus / name).write_bytes(data)
        rows.append(dict(file=name, sha256=sha(data), utterances=[]))
    doc = dict(schema='res07-synthetic-corpus-v1', fixtures=rows)
    write_manifest(corpus, doc)
    return corpus, doc


def write_manifest(corpus, doc):
    (corpus / 'manifest.json').write_text(json.dumps(doc), encoding='utf-8')


def test_exact_manifest_and_media(tmp_path):
    corpus, doc = make_corpus(tmp_path)
    digest, rows = smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'],
                                      expected_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))
    assert digest == sha((corpus / 'manifest.json').read_bytes())
    assert rows == {row['file']: row for row in doc['fixtures']}


@pytest.mark.parametrize('bad', ['duplicate-name', 'duplicate-key', 'missing', 'changed',
                                 'wrong-digest', 'bad-row', 'bad-schema', 'bad-inventory'])
def test_bad_manifest_or_media_rejected(tmp_path, bad):
    corpus, doc = make_corpus(tmp_path)
    if bad == 'duplicate-name':
        doc['fixtures'] *= 2
    elif bad == 'missing':
        doc['fixtures'] = []
    elif bad == 'changed':
        (corpus / 'en-uk.wav').write_bytes(b'changed')
    elif bad == 'wrong-digest':
        doc['fixtures'][0]['sha256'] = '0' * 64
    elif bad == 'bad-row':
        doc['fixtures'] = ['en-uk.wav']
    elif bad == 'bad-schema':
        doc['schema'] = 'unknown'
    elif bad == 'bad-inventory':
        doc['fixtures'] = {}
    write_manifest(corpus, doc)
    if bad == 'duplicate-key':
        (corpus / 'manifest.json').write_text(
            '{"schema":"wrong","schema":"res07-synthetic-corpus-v1","fixtures":[]}',
            encoding='utf-8')
    with pytest.raises(ValueError):
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'],
                                      expected_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))


def test_manifest_budget(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    monkeypatch.setattr(smoke, 'MAX_ANNOTATION', 1)
    with pytest.raises(ValueError):
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'],
                                      expected_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))


def test_media_budget(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    monkeypatch.setattr(smoke, 'MAX_MEDIA', 1)
    with pytest.raises(ValueError):
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'],
                                      expected_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))


@pytest.mark.parametrize('bad', ['digest', 'order', 'missing', 'extra', 'settings', 'runtime'])
def test_retained_definition_must_match_selection(bad):
    selected = ('a.wav', 'b.wav')
    fixtures = {name: {'sha256': sha(name.encode())} for name in selected}
    settings = {'language': 'en'}
    definition = dict(inputs=[dict(relative=name, sha256=fixtures[name]['sha256'])
                              for name in selected], settings=dict(settings),
                      runtime_manifest_sha256=RUNTIME_PIN)
    if bad == 'digest':
        definition['inputs'][0]['sha256'] = '0' * 64
    elif bad == 'order':
        definition['inputs'].reverse()
    elif bad == 'missing':
        definition['inputs'].pop()
    elif bad == 'extra':
        definition['inputs'].append(dict(relative='c.wav', sha256='0' * 64))
    elif bad == 'settings':
        definition['settings']['language'] = 'uk'
    elif bad == 'runtime':
        definition['runtime_manifest_sha256'] = 'b' * 64
    with pytest.raises(ValueError):
        smoke._bind_prepared_definition(definition, selected, fixtures, settings,
                                        expected_runtime_sha256=RUNTIME_PIN)


@pytest.mark.parametrize('changed', [False, True])
def test_run_pins_definition_before_worker(tmp_path, monkeypatch, changed):
    corpus, doc = make_corpus(tmp_path)
    destination = tmp_path / 'result'
    called = []

    class Service:
        def __init__(self, library):
            self.library = library

        def prepare(self, sources, runtime_manifest, settings, *, title, expected_manifest_sha256):
            assert expected_manifest_sha256 == RUNTIME_PIN
            self.retained = dict(inputs=[dict(relative=source.name,
                                               sha256=sha(source.read_bytes()))
                                         for source in sources], settings=dict(settings),
                                 runtime_manifest_sha256=RUNTIME_PIN, model_sha256='d'*64)
            if changed:
                self.retained['inputs'][0]['sha256'] = sha(b'changed during preparation')
            return 'test-job'

        def definition(self, identity):
            assert identity == 'test-job'
            return self.retained

        def run(self, identity, runtime_manifest, **kwargs):
            called.append(kwargs['expected_definition_sha256'])
            assert called[0] == sha(smoke.canonical(self.retained).encode('utf-8'))
            raise RuntimeError('controlled test stop before inference')

    monkeypatch.setattr(smoke, 'TranscriptionService', Service)
    if changed:
        with pytest.raises(ValueError, match='Retained synthetic inputs'):
            smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual',
                      expected_runtime_sha256=RUNTIME_PIN,
                      expected_fixture_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))
    else:
        with pytest.raises(RuntimeError, match='controlled test stop'):
            smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual',
                      expected_runtime_sha256=RUNTIME_PIN,
                      expected_fixture_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))
    report = json.loads((destination / 'report.json').read_text(encoding='utf-8'))
    assert report['status'] == 'FAIL'
    assert report['job_id'] == 'test-job'
    if changed:
        assert not called
        assert 'job_definition_sha256' not in report
    else:
        assert len(called) == 1
        assert report['job_definition_sha256'] == called[0]


@pytest.mark.parametrize('bad_runtime,bad_fixture', [(None, False), ('A'*64, False), ('z'*64, False), (RUNTIME_PIN, True)])
def test_invalid_pins_before_destination(tmp_path, monkeypatch, bad_runtime, bad_fixture):
    corpus, _ = make_corpus(tmp_path)
    fixture_pin = sha((corpus / 'manifest.json').read_bytes())
    monkeypatch.setattr(smoke, 'TranscriptionService', lambda *_: pytest.fail('service constructed'))
    with pytest.raises(ValueError, match='independently recorded'):
        smoke.run(tmp_path / 'runtime.json', corpus, tmp_path / 'new', 'multilingual',
                  expected_runtime_sha256=bad_runtime,
                  expected_fixture_manifest_sha256='' if bad_fixture else fixture_pin)
    assert not (tmp_path / 'new').exists()


def test_changed_fixture_manifest_before_destination(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    fixture_pin = sha((corpus / 'manifest.json').read_bytes())
    with (corpus / 'manifest.json').open('a', encoding='utf-8') as stream:
        stream.write('\n')
    monkeypatch.setattr(smoke, 'TranscriptionService', lambda *_: pytest.fail('service constructed'))
    with pytest.raises(ValueError, match='fixture manifest differs'):
        smoke.run(tmp_path / 'runtime.json', corpus, tmp_path / 'new', 'multilingual',
                  expected_runtime_sha256=RUNTIME_PIN, expected_fixture_manifest_sha256=fixture_pin)
    assert not (tmp_path / 'new').exists()


@pytest.mark.parametrize('failure', ['preparation', 'definition', 'completion', 'historical'])
def test_pins_reach_prepare_and_bind_execution(tmp_path, monkeypatch, failure):
    corpus, _ = make_corpus(tmp_path)
    fixture_pin = sha((corpus / 'manifest.json').read_bytes())
    called = []

    class Service:
        def __init__(self, library):
            self.library = library

        def prepare(self, sources, runtime, settings, *, title, expected_manifest_sha256):
            called.append('prepare')
            assert expected_manifest_sha256 == RUNTIME_PIN
            if failure == 'preparation':
                raise ValueError('runtime manifest pin rejected')
            self.retained = dict(inputs=[dict(relative=source.name, sha256=sha(source.read_bytes())) for source in sources],
                                 settings=dict(settings), runtime_manifest_sha256='b'*64 if failure=='definition' else RUNTIME_PIN,
                                 model_sha256='d'*64)
            return 'test-job'

        def definition(self, identity):
            return self.retained

        def run(self, identity, runtime, **kw):
            called.append('run')
            assert kw['expected_definition_sha256'] == sha(smoke.canonical(self.retained).encode('utf-8'))
            return dict(completion_sha256='c'*64, runtime_manifest_sha256='b'*64 if failure=='completion' else RUNTIME_PIN,
                        run_id='test-run', model_sha256='d'*64, outputs=[], runtime_current_verified=True)

        def completed(self, identity):
            called.append('historical')
            return dict(completion_sha256='c'*64, runtime_manifest_sha256='b'*64 if failure=='historical' else RUNTIME_PIN)

    monkeypatch.setattr(smoke, 'TranscriptionService', Service)
    monkeypatch.setattr(smoke, 'export_results', lambda *args, **kw: pytest.fail('unbound results exported'))
    with pytest.raises(ValueError):
        smoke.run(tmp_path / 'runtime.json', corpus, tmp_path / 'new', 'multilingual',
                  expected_runtime_sha256=RUNTIME_PIN, expected_fixture_manifest_sha256=fixture_pin)
    report = json.loads((tmp_path / 'new' / 'report.json').read_text(encoding='utf-8'))
    assert report['expected_runtime_manifest_sha256'] == RUNTIME_PIN
    assert report['fixture_manifest_sha256'] == fixture_pin
    assert report['status'] == 'FAIL'
    assert called == {'preparation':['prepare'], 'definition':['prepare'],
                      'completion':['prepare','run'], 'historical':['prepare','run','historical']}[failure]


@pytest.mark.parametrize('missing', ['--reviewed-sha256', '--fixture-manifest-sha256'])
def test_cli_requires_reviewed_pins(monkeypatch, missing):
    args = ['smoke', '--runtime-manifest', 'runtime.json', '--corpus', 'corpus',
            '--destination', 'out', '--mode', 'en']
    pins = {'--reviewed-sha256': RUNTIME_PIN, '--fixture-manifest-sha256': 'b'*64}
    for key, value in pins.items():
        if key != missing:
            args.extend((key, value))
    monkeypatch.setattr(sys, 'argv', args)
    monkeypatch.setattr(smoke, 'run', lambda *args, **kw: pytest.fail('unreviewed execution'))
    with pytest.raises(SystemExit) as exc:
        smoke.main()
    assert exc.value.code == 2


def test_cli_propagates_reviewed_pins(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['smoke', '--runtime-manifest', 'runtime.json',
        '--corpus', 'corpus', '--destination', 'out', '--mode', 'en',
        '--reviewed-sha256', RUNTIME_PIN, '--fixture-manifest-sha256', 'b'*64])
    def run(*args, **kw):
        assert kw['expected_runtime_sha256'] == RUNTIME_PIN
        assert kw['expected_fixture_manifest_sha256'] == 'b'*64
        return dict(status='PASS', exported_files=4, elapsed_seconds=0)
    monkeypatch.setattr(smoke, 'run', run)
    smoke.main()


@pytest.mark.parametrize('bad', [
    None, 'completion_sha256', 'job_id', 'status', 'historical',
    'runtime_current_verified', 'files', 'missing', 'changed-json', 'oversize-json',
    'missing-txt', 'missing-srt', 'missing-vtt', 'changed-txt', 'changed-srt', 'changed-vtt',
    'wrong-size', 'missing-row', 'duplicate-row', 'duplicate-path', 'wrong-source',
    'multi-source', 'bool-source',
    'missing-receipt', 'duplicate-receipt-key', 'receipt-schema', 'receipt-job_id',
    'receipt-protocol', 'receipt-run_id', 'receipt-completion_sha256',
    'receipt-job_config_sha256', 'receipt-runtime_manifest_sha256', 'receipt-model_sha256',
    'receipt-historical', 'receipt-runtime_current_verified', 'receipt-outputs',
    'receipt-extra', 'receipt-bool-number',
])
def test_export_is_bound_to_accepted_execution(tmp_path, monkeypatch, bad):
    corpus, _ = make_corpus(tmp_path)
    destination = tmp_path / 'result'
    fixture_pin = sha((corpus / 'manifest.json').read_bytes())
    raw = json.dumps(dict(text='', segments=[], duration=1,
                          selected_language='auto', detected_language='en')).encode()
    calls = []
    data = dict(txt=b'text', srt=b'srt', vtt=b'vtt', json=raw)
    outputs = [dict(format=fmt, path='result.'+fmt, source_indexes=[0],
                    sha256=sha(blob), bytes=len(blob)) for fmt, blob in data.items()]
    if bad == 'wrong-size':
        outputs[0]['bytes'] += 1
    elif bad == 'missing-row':
        outputs.pop(0)
    elif bad == 'duplicate-row':
        outputs[0] = dict(outputs[1])
    elif bad == 'duplicate-path':
        outputs[0]['path'] = outputs[1]['path']
    elif bad == 'wrong-source':
        outputs[0]['source_indexes'] = [1]
    elif bad == 'multi-source':
        outputs[0]['source_indexes'] = [0, 0]
    elif bad == 'bool-source':
        outputs[0]['source_indexes'] = [False]

    class Service:
        def __init__(self, library):
            self.library = library

        def prepare(self, sources, runtime, settings, **kw):
            self.retained = dict(inputs=[dict(relative=source.name, sha256=sha(source.read_bytes()))
                                         for source in sources], settings=dict(settings),
                                 runtime_manifest_sha256=RUNTIME_PIN, model_sha256='d'*64)
            return 'test-job'

        def definition(self, identity):
            return self.retained

        def run(self, identity, runtime, **kw):
            return dict(completion_sha256='c'*64, runtime_manifest_sha256=RUNTIME_PIN,
                        run_id='test-run', model_sha256='d'*64,
                        results_root=str(tmp_path / 'not-an-export'),
                        outputs=outputs, protocol='v43', job_config_sha256='b'*64,
                        input_count=1, output_count=len(outputs), output_settings=dict(output_mode='separate'),
                        runtime_current_verified=True)

        def completed(self, identity):
            return dict(self.run(identity, None), historical=True, runtime_current_verified=False)

    def export(service, identity, path, *, formats):
        calls.append('export')
        assert formats == ('txt', 'srt', 'vtt', 'json')
        (path / 'files').mkdir(parents=True)
        for fmt, blob in data.items():
            if bad == 'missing-'+fmt:
                continue
            (path / 'files' / ('result.'+fmt)).write_bytes(blob+b' ' if bad == 'changed-'+fmt else blob)
        doc = dict(schema='carr-transcription-export/1', job_id=identity,
                   historical=True, runtime_current_verified=False, protocol='v43',
                   run_id='test-run', completion_sha256='c'*64, job_config_sha256='b'*64,
                   runtime_manifest_sha256=RUNTIME_PIN, model_sha256='d'*64, outputs=outputs)
        if bad == 'receipt-extra':
            doc['unexpected'] = True
        elif bad == 'receipt-bool-number':
            doc['historical'] = 1
        elif bad in ('receipt-historical', 'receipt-runtime_current_verified'):
            doc[bad[8:]] = not doc[bad[8:]]
        elif bad == 'receipt-outputs':
            doc['outputs'] = []
        elif bad and bad.startswith('receipt-') and bad[8:] in doc:
            doc[bad[8:]] = 'changed'
        receipt = json.dumps(doc).encode()
        if bad == 'duplicate-receipt-key':
            receipt = b'{"schema":"wrong",' + receipt[1:]
        if bad != 'missing-receipt':
            (path / 'transcription-export.json').write_bytes(receipt)
        result = dict(status='complete', job_id=identity, completion_sha256='c'*64,
                      files=4, historical=True, runtime_current_verified=False,
                      cleanup_warning='preserve warning')
        if bad in ('completion_sha256', 'job_id', 'status'):
            result[bad] = 'different'
        elif bad in ('historical', 'runtime_current_verified'):
            result[bad] = not result[bad]
        elif bad == 'files':
            result[bad] = 3
        elif bad == 'missing':
            del result['completion_sha256']
        elif bad == 'oversize-json':
            original_read = smoke.read_bound
            def limited_read(path, limit, *args, **kwargs):
                if path.name == 'result.json':
                    limit = len(raw) - 1
                return original_read(path, limit, *args, **kwargs)
            monkeypatch.setattr(smoke, 'read_bound', limited_read)
        return result

    monkeypatch.setattr(smoke, 'TranscriptionService', Service)
    monkeypatch.setattr(smoke, 'export_results', export)
    def run():
        return smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual',
                         expected_runtime_sha256=RUNTIME_PIN,
                         expected_fixture_manifest_sha256=fixture_pin)
    if bad is None:
        report = run()
        assert report['status'] == 'PASS'
        assert report['export_completion_sha256'] == report['completion_sha256']
        assert report['export_receipt_sha256'] == sha((destination / 'exports' / 'transcription-export.json').read_bytes())
        assert report['published_outputs'] == outputs
        assert report['export_cleanup_warning'] == 'preserve warning'
        assert report['outputs'][0]['output_sha256'] == sha(raw)
        assert report['acoustic_quality'] == 'NOT_QUALIFIED'
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            run()
        report = json.loads((destination / 'report.json').read_text(encoding='utf-8'))
        assert report['status'] == 'FAIL'
    assert calls == ['export']


def test_service_initialization_failure_retains_report(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    destination = tmp_path / 'result'
    def fail(_):
        raise RuntimeError('controlled initialization failure')
    monkeypatch.setattr(smoke, 'TranscriptionService', fail)
    with pytest.raises(RuntimeError, match='controlled initialization failure'):
        smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual',
                  expected_runtime_sha256=RUNTIME_PIN,
                  expected_fixture_manifest_sha256=sha((corpus / 'manifest.json').read_bytes()))
    report = json.loads((destination / 'report.json').read_text(encoding='utf-8'))
    assert report['status'] == 'FAIL'
    assert report['error_type'] == 'RuntimeError'
    assert 'job_id' not in report

@pytest.mark.parametrize('bad', [None, 'prepared-model', 'live-model', 'live-runtime-flag',
    'saved-protocol', 'saved-run_id', 'saved-job_config_sha256', 'saved-model_sha256',
    'saved-input_count', 'saved-output_count', 'saved-output_settings', 'saved-outputs',
    'saved-historical', 'saved-runtime_current_verified', 'saved-missing-field'])
def test_live_saved_completion_contract(tmp_path, monkeypatch, bad):
    corpus = tmp_path / 'corpus'; corpus.mkdir()
    name = 'en-uk.wav'; raw = b'fixture'; pin = 'a'*64
    def sha(data): return hashlib.sha256(data).hexdigest()
    (corpus / name).write_bytes(raw)
    manifest = json.dumps(dict(schema='res07-synthetic-corpus-v1', fixtures=[dict(file=name, sha256=sha(raw), utterances=[])])).encode()
    (corpus / 'manifest.json').write_bytes(manifest)
    data = dict(txt=b'text', srt=b'srt', vtt=b'vtt', json=b'{"text":"","segments":[]}')
    outputs = [dict(format=fmt, path='result.'+fmt, source_indexes=[0], sha256=sha(blob), bytes=len(blob)) for fmt,blob in data.items()]
    live = dict(completion_sha256='c'*64, runtime_manifest_sha256=pin, run_id='test-run', model_sha256='d'*64,
                outputs=outputs, protocol='v43', job_config_sha256='b'*64, input_count=1, output_count=4,
                output_settings=dict(output_mode='separate'), runtime_current_verified=True)
    if bad == 'live-model': live['model_sha256'] = 'e'*64
    if bad == 'live-runtime-flag': live['runtime_current_verified'] = 1
    saved = dict(live, historical=True, runtime_current_verified=False)
    if bad == 'saved-missing-field': saved.pop('output_settings')
    elif bad and bad.startswith('saved-'):
        field = bad[6:]
        if field in ('historical','runtime_current_verified'):
            saved[field] = int(saved[field])
        elif field in ('input_count','output_count'):
            saved[field] = float(saved[field])
        elif field in ('output_settings','outputs'):
            saved[field] = {} if field == 'output_settings' else []
        else: saved[field] = 'changed'
    calls = []
    class Service:
        def __init__(self, library): pass
        def prepare(self, sources, runtime, settings, **kw):
            self.retained = dict(inputs=[dict(relative=name, sha256=sha(raw))], settings=dict(settings),
                                 runtime_manifest_sha256=pin, model_sha256='invalid' if bad == 'prepared-model' else 'd'*64)
            return 'test-job'
        def definition(self, identity): return self.retained
        def run(self, identity, runtime, **kw):
            if bad == 'prepared-model': pytest.fail('invalid prepared model reached inference')
            return live
        def completed(self, identity): return saved
    def export(service, identity, path, *, formats):
        calls.append('export')
        (path / 'files').mkdir(parents=True)
        for fmt, blob in data.items(): (path / 'files' / ('result.'+fmt)).write_bytes(blob)
        doc = dict(schema='carr-transcription-export/1',job_id=identity,historical=True,runtime_current_verified=False,
                   **{key:live[key] for key in ('protocol','run_id','completion_sha256','job_config_sha256','runtime_manifest_sha256','model_sha256','outputs')})
        (path/'transcription-export.json').write_text(json.dumps(doc), encoding='utf-8')
        return dict(status='complete', job_id=identity, completion_sha256='c'*64, files=4, historical=True, runtime_current_verified=False)
    monkeypatch.setattr(smoke, 'TranscriptionService', Service)
    monkeypatch.setattr(smoke, 'export_results', export)
    destination = tmp_path/'result'
    def run():
        return smoke.run(tmp_path/'runtime.json', corpus, destination, 'multilingual', expected_runtime_sha256=pin, expected_fixture_manifest_sha256=sha(manifest))
    if bad is None:
        assert run()['status'] == 'PASS'
        assert calls == ['export']
    else:
        with pytest.raises(ValueError): run()
        assert not calls
        assert json.loads((destination/'report.json').read_text())['status'] == 'FAIL'
