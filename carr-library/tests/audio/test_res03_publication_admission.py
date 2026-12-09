"""Stop book publication and measured review at external admission boundaries."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from carr_library.audio import book_plan, jobs, measured_audio, publishing
from carr_library.research import export_file


class _Book:
    def job_id(self, index):
        assert index == 0
        return 'a' * 64


@pytest.mark.parametrize('format,suffix', [('epub', '.epub'), ('daisy-2.02', '.zip'), ('pcm-parts', '.zip')])
@pytest.mark.parametrize('boundary', ['preflight', 'capture', 'lock-entry'])
def test_publication_admission_stops_before_source(tmp_path, monkeypatch, format, suffix, boundary):
    root = tmp_path / 'project'
    root.mkdir()
    destination = tmp_path / ('book' + suffix)
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root = service.private_root = root
    service.timeout = 60
    stopped = boundary == 'preflight'
    calls = []

    def capture(*args, **kwargs):
        nonlocal stopped
        assert not stopped, 'Stop reached destination capture'
        calls.append('capture')
        stopped = boundary == 'capture'
        return SimpleNamespace(target=destination, require_absent=True)

    @contextmanager
    def lock(*args):
        nonlocal stopped
        assert not stopped, 'Stop acquired a project lock'
        calls.append('lock')
        stopped = True
        try:
            yield
        finally:
            calls.append('unlock')

    def source(*args):
        raise AssertionError('Stop reached completed source review')

    monkeypatch.setattr(publishing, 'capture_export_destination', capture)
    monkeypatch.setattr(publishing, 'project_lock', lock)
    monkeypatch.setattr(service, '_source', source)
    monkeypatch.setattr(book_plan, 'BookPlan', _Book)
    monkeypatch.setattr(measured_audio, 'options', lambda *args: None)
    measured = (_Book(), 0, 1000, '{index}', 'b' * 64, lambda: None)
    with pytest.raises(publishing.PublicationCancelled):
        service._export('a' * 64, destination, book_format=format, language='en',
                        creator='', publisher='Publisher', cancelled=lambda: stopped,
                        progress=None, approval=None, measured=measured if format == 'pcm-parts' else None)
    assert calls == {'preflight': [], 'capture': ['capture'],
                     'lock-entry': ['capture', 'lock', 'unlock']}[boundary]
    assert not destination.exists()
    assert list(root.iterdir()) == []


@pytest.mark.parametrize('boundary', ['guard', 'capture', 'lock-entry', 'final-capture', 'result', 'success'])
def test_measured_review_admission_and_return(tmp_path, monkeypatch, boundary):
    root = tmp_path / 'project'
    root.mkdir()
    destination = tmp_path / 'book.zip'
    service = publishing.PublicationService.__new__(publishing.PublicationService)
    service.root = service.private_root = root
    service.timeout = 60
    service.broker = None
    stopped = False
    calls = []
    selection = SimpleNamespace(target=destination, requested=destination, require_absent=True)

    def guard():
        nonlocal stopped
        calls.append('guard')
        if boundary == 'guard':
            stopped = True

    def capture(*args, **kwargs):
        nonlocal stopped
        assert not stopped, 'Stop reached destination capture'
        calls.append('capture')
        if boundary == 'capture' or (boundary == 'final-capture' and calls.count('capture') == 2):
            stopped = True
        return selection

    @contextmanager
    def lock(*args):
        nonlocal stopped
        assert not stopped, 'Stop acquired a project lock'
        calls.append('lock')
        if boundary == 'lock-entry':
            stopped = True
        try:
            yield
        finally:
            calls.append('unlock')

    def source(*args):
        assert not stopped, 'Stop reached source review'
        calls.append('source')
        return None, None, {'master.wav': ('master.wav', {})}, {'proof': 1}, None

    def document(*args):
        nonlocal stopped
        assert not stopped, 'Stop constructed a review result'
        calls.append('result')
        if boundary == 'result':
            stopped = True
        return {'approved': True}

    monkeypatch.setattr(measured_audio, 'BookPlan', _Book)
    monkeypatch.setattr(measured_audio, 'options', lambda *args: None)
    monkeypatch.setattr(jobs, 'project_lock', lock)
    monkeypatch.setattr(export_file, 'capture_export_destination', capture)
    monkeypatch.setattr(service, '_source', source)
    monkeypatch.setattr(measured_audio, 'context', lambda *args: (None, None))
    monkeypatch.setattr(measured_audio, 'pcm_info', lambda *args: None)
    monkeypatch.setattr(measured_audio, 'content_review', lambda *args: None)
    monkeypatch.setattr(measured_audio, 'review_document', document)

    def run():
        return measured_audio.review(service, 'a' * 64, destination, book=_Book(), part_index=0,
                                     maximum_ms=1000, name_template='{index}', source_guard=guard,
                                     cancelled=lambda: stopped)

    if boundary == 'success':
        assert run() == {'approved': True}
    else:
        with pytest.raises(publishing.PublicationCancelled):
            run()
    assert calls == {
        'guard': ['guard'],
        'capture': ['guard', 'capture'],
        'lock-entry': ['guard', 'capture', 'lock', 'unlock'],
        'final-capture': ['guard', 'capture', 'lock', 'source', 'source', 'guard', 'capture', 'unlock'],
        'result': ['guard', 'capture', 'lock', 'source', 'source', 'guard', 'capture', 'result', 'unlock'],
        'success': ['guard', 'capture', 'lock', 'source', 'source', 'guard', 'capture', 'result', 'unlock'],
    }[boundary]
    assert not destination.exists()
    assert list(root.iterdir()) == []
