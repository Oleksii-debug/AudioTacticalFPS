"""Stop retained publication scans without mutating their metadata."""
import inspect
import json
from types import SimpleNamespace as NS

import pytest
from carr_library.audio import publishing
from carr_library.audio.book_audio import BookAudioService


@pytest.mark.parametrize('point', ['initial', 'read', 'validate', 'empty-close'])
def test_publication_scan_cancel(tmp_path, monkeypatch, point):
    state = NS(stopped=point == 'initial', reads=[], validated=[], scans=0)
    files = [tmp_path / ('publication-' + letter * 32 + '.json') for letter in 'abc']
    if point != 'empty-close':
        for path in files:
            path.write_text(json.dumps({'created': '2026-01-01', 'id': path.stem[12:]}), encoding='utf-8')
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def read(path, **kwargs):
        state.reads.append(path)
        result = json.loads(path.read_text(encoding='utf-8'))
        if point == 'read':
            state.stopped = True
        return result

    def validate(value, identity):
        state.validated.append(identity)
        if point == 'validate':
            state.stopped = True
        return value

    original = publishing.os.scandir

    class Scan:
        def __enter__(self):
            state.scans += 1
            self.context = original(tmp_path)
            return self.context.__enter__()
        def __exit__(self, *exc):
            if point == 'empty-close':
                state.stopped = True
            return self.context.__exit__(*exc)

    service = object.__new__(publishing.PublicationService)
    service.root = tmp_path
    with monkeypatch.context() as m:
        m.setattr(publishing, 'read_json', read)
        m.setattr(publishing, '_publication_receipt', validate)
        m.setattr(publishing.os, 'scandir', lambda path: Scan())
        with pytest.raises(InterruptedError):
            kwargs = {'cancelled': lambda: state.stopped} if 'cancelled' in inspect.signature(service.publications).parameters else {}
            service.publications(**kwargs)
    assert state.scans == (0 if point == 'initial' else 1)
    assert len(state.reads) == (1 if point in ('read', 'validate') else 0)
    assert len(state.validated) == (1 if point == 'validate' else 0)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_publication_scan_sorted_and_passive(tmp_path, monkeypatch):
    for letter in 'cba':
        identity = letter * 32
        (tmp_path / ('publication-' + identity + '.json')).write_text(json.dumps({'created':'2026-01-01','id':identity}), encoding='utf-8')
    (tmp_path / 'unrelated.txt').write_text('ignored')
    monkeypatch.setattr(publishing, 'read_json', lambda path, **kw: json.loads(path.read_text(encoding='utf-8')))
    monkeypatch.setattr(publishing, '_publication_receipt', lambda value, identity: value)
    service = object.__new__(publishing.PublicationService)
    service.root = tmp_path
    assert [row['id'] for row in service.publications()] == [c*32 for c in 'abc']


@pytest.mark.parametrize('point,forbidden', [('initial','load'), ('closed','load'), ('load','job'),
    ('job','paths'), ('paths','construct'), ('construct','scan'), ('scan','row'), ('row','next')])
def test_book_publication_stop(monkeypatch, point, forbidden):
    state = NS(stopped=point == 'initial', calls=[])
    def record(event):
        state.calls.append(event)
        if event == point:
            state.stopped = True
    def job(index):
        record('job')
        return 'project'
    def load(identity):
        record('load')
        return NS(job_id=job)
    def paths(identity):
        record('paths')
        return None, None, 'audio'
    class Row(dict):
        def __getitem__(self, key):
            record('row')
            return super().__getitem__(key)
    class Publication:
        def __init__(self, *args, **kwargs):
            record('construct')
        def publications(self, *, cancelled=lambda: False):
            record('scan')
            if cancelled():
                raise InterruptedError('stopped')
            def rows():
                yield Row(format='pcm-parts')
                record('next')
                yield {'format':'epub'}
            return rows()
    monkeypatch.setattr(publishing, 'PublicationService', Publication)
    service = NS(_stopping=lambda cancelled: point == 'closed' or cancelled(), load=load,
                 managed=NS(paths=paths), library=NS(root='private'))
    with pytest.raises(InterruptedError):
        method = BookAudioService.duration_publications
        kwargs = {'cancelled': lambda: state.stopped} if 'cancelled' in inspect.signature(method).parameters else {}
        method(service, 'plan', 1, **kwargs)
    assert forbidden not in state.calls


def test_book_publication_filters_without_changing_rows(monkeypatch):
    rows = ({'format':'epub'}, {'format':'pcm-parts','id':'a'}, {'format':'daisy-2.02'}, {'format':'pcm-parts','id':'b'})
    class Publication:
        def __init__(self, *args, **kwargs):
            pass
        def publications(self, **kwargs):
            return rows
    monkeypatch.setattr(publishing, 'PublicationService', Publication)
    service = NS(_stopping=lambda cancelled: cancelled(), load=lambda identity: NS(job_id=lambda i:'job'),
                 managed=NS(paths=lambda job:(None,None,'audio')), library=NS(root='private'))
    assert BookAudioService.duration_publications(service, 'plan', 1) == (rows[1], rows[3])
