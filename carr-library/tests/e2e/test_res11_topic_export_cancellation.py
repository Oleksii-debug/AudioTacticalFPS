"""Topic export must finish its real render before reporting completion.

Use the full application, SQLite and real DOCX/HTML/text renderers. Only the
instant at which a user presses Stop is controlled; source authentication and
the rendering itself are not replaced.
"""
from io import BytesIO
from threading import Event

from docx import Document
import pytest

from carr_library import application
from carr_library.application import LibraryApp


@pytest.fixture
def research(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Research export')
    empty = app.create_topic(workspace, 'Empty research topic')
    populated = app.create_topic(workspace, 'Research with evidence')
    source = app.add_text(workspace, 'Synthetic retained source',
        'The exact source quotation remains unchanged.', authors=('Test author',))
    hit, = app.search(workspace, 'exact source quotation')
    app.save_hit(workspace, populated, hit.ref, hit.revision, 'Separate note.')
    return app, workspace, {False: empty, True: populated}, source


def visible_text(payload, format):
    if format == 'docx':
        assert isinstance(payload, bytes)
        return '\n'.join(p.text for p in Document(BytesIO(payload)).paragraphs)
    assert isinstance(payload, str)
    return payload


@pytest.mark.parametrize('format', ['text', 'docx', 'html'])
@pytest.mark.parametrize('has_evidence', [False, True])
def test_uncancelled_export_returns_complete_rendered_content(research, format, has_evidence):
    app, workspace, topics, source = research
    original = app.assets.resolve(source['asset']).read_bytes()
    database = app.database.read_bytes()

    payload = app.export_topic(workspace, topics[has_evidence], format=format,
                               cancelled=Event().is_set)
    text = visible_text(payload, format)

    assert ('exact source quotation' in text) is has_evidence
    assert ('Separate note.' in text) is has_evidence
    if format != 'text':
        assert ('Research with evidence' if has_evidence else 'Empty research topic') in text
    assert app.database.read_bytes() == database
    assert app.assets.resolve(source['asset']).read_bytes() == original


@pytest.mark.parametrize('format', ['text', 'docx', 'html'])
@pytest.mark.parametrize('has_evidence', [False, True])
def test_stop_during_real_render_never_returns_completed_payload(
        research, monkeypatch, format, has_evidence):
    app, workspace, topics, source = research
    original = app.assets.resolve(source['asset']).read_bytes()
    database = app.database.read_bytes()
    stopped = Event()
    rendered = []
    actual_render = application.export_saved

    def finish_then_stop(*args, **kwargs):
        payload = actual_render(*args, **kwargs)
        rendered.append(payload)
        stopped.set()
        return payload

    monkeypatch.setattr(application, 'export_saved', finish_then_stop)
    with pytest.raises(InterruptedError, match='cancelled'):
        app.export_topic(workspace, topics[has_evidence], format=format,
                         cancelled=stopped.is_set)

    assert len(rendered) == 1
    assert ('exact source quotation' in visible_text(rendered[0], format)) is has_evidence
    assert app.database.read_bytes() == database
    assert app.assets.resolve(source['asset']).read_bytes() == original


@pytest.mark.parametrize('has_evidence', [False, True])
def test_stop_after_source_review_does_not_start_document_render(
        research, monkeypatch, has_evidence):
    app, workspace, topics, source = research
    original = app.assets.resolve(source['asset']).read_bytes()
    database = app.database.read_bytes()
    stopped = Event()
    actual_load = application.SavedEvidenceStore.list_saved
    renders = []

    def reviewed_then_stop(*args, **kwargs):
        rows = actual_load(*args, **kwargs)
        stopped.set()
        return rows

    def must_not_render(*args, **kwargs):
        renders.append(True)
        raise AssertionError('Cancelled export started document rendering.')

    monkeypatch.setattr(application.SavedEvidenceStore, 'list_saved', reviewed_then_stop)
    monkeypatch.setattr(application, 'export_saved', must_not_render)
    with pytest.raises(InterruptedError, match='cancelled'):
        app.export_topic(workspace, topics[has_evidence], format='docx',
                         cancelled=stopped.is_set)

    assert renders == []
    assert app.database.read_bytes() == database
    assert app.assets.resolve(source['asset']).read_bytes() == original
