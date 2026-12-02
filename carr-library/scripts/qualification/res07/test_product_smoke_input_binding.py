"""Source-only regression checks for synthetic smoke evidence admission."""
import hashlib
import json

import pytest

import run_product_smoke as smoke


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
    digest, rows = smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'])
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
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'])


def test_manifest_budget(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    monkeypatch.setattr(smoke, 'MAX_ANNOTATION', 1)
    with pytest.raises(ValueError):
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'])


def test_media_budget(tmp_path, monkeypatch):
    corpus, _ = make_corpus(tmp_path)
    monkeypatch.setattr(smoke, 'MAX_MEDIA', 1)
    with pytest.raises(ValueError):
        smoke._read_fixture_selection(corpus, smoke.SELECTIONS['multilingual'])


@pytest.mark.parametrize('bad', ['digest', 'order', 'missing', 'extra', 'settings'])
def test_retained_definition_must_match_selection(bad):
    selected = ('a.wav', 'b.wav')
    fixtures = {name: {'sha256': sha(name.encode())} for name in selected}
    settings = {'language': 'en'}
    definition = dict(inputs=[dict(relative=name, sha256=fixtures[name]['sha256'])
                              for name in selected], settings=dict(settings))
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
    with pytest.raises(ValueError):
        smoke._bind_prepared_definition(definition, selected, fixtures, settings)


@pytest.mark.parametrize('changed', [False, True])
def test_run_pins_definition_before_worker(tmp_path, monkeypatch, changed):
    corpus, doc = make_corpus(tmp_path)
    destination = tmp_path / 'result'
    called = []

    class Service:
        def __init__(self, library):
            self.library = library

        def prepare(self, sources, runtime_manifest, settings, *, title):
            self.retained = dict(inputs=[dict(relative=source.name,
                                               sha256=sha(source.read_bytes()))
                                         for source in sources], settings=dict(settings))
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
            smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual')
    else:
        with pytest.raises(RuntimeError, match='controlled test stop'):
            smoke.run(tmp_path / 'runtime.json', corpus, destination, 'multilingual')
    report = json.loads((destination / 'report.json').read_text(encoding='utf-8'))
    assert report['status'] == 'FAIL'
    assert report['job_id'] == 'test-job'
    if changed:
        assert not called
        assert 'job_definition_sha256' not in report
    else:
        assert len(called) == 1
        assert report['job_definition_sha256'] == called[0]
