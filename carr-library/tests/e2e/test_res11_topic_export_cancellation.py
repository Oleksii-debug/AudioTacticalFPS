"""Topic export must finish its real render before reporting completion.

Use the full application, SQLite and real DOCX/HTML/text/RIS renderers. Only the
instant at which a user presses Stop is controlled; source authentication and
the rendering itself are not replaced.
"""
from io import BytesIO
from hashlib import sha256
from threading import Event

from docx import Document
import pytest

from carr_library import application
from carr_library.application import LibraryApp
from carr_library.catalog.reference_exchange import preview_references
from carr_library.catalog.ris_preview import preview_ris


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


@pytest.mark.parametrize('reference_count', [1, 2])
def test_real_topic_ris_export_reopens_in_both_bibliography_previews(
        research, tmp_path, reference_count):
    app, workspace, topics, source = research
    sources = [source]
    expected = {'Synthetic retained source': (('Test author',), (), ())}
    if reference_count == 2:
        sources.append(app.add_text(workspace, 'Інше {джерело} & Ž',
            'Distinct second quotation remains private.',
            authors=('Другий автор Ω',), edition='2', volume='III'))
        hit, = app.search(workspace, 'Distinct second quotation')
        app.save_hit(workspace, topics[True], hit.ref, hit.revision,
                     'Private second research note.')
        expected['Інше {джерело} & Ž'] = (('Другий автор Ω',), ('2',), ('III',))
    evidence = app.evidence(workspace, topics[True])
    database = app.database.read_bytes()
    originals = [app.assets.resolve(item['asset']).read_bytes() for item in sources]

    payload = app.export_topic(workspace, topics[True], format='ris',
                               cancelled=Event().is_set)
    path = tmp_path / 'дослідження.ris'
    path.write_bytes(payload.encode('utf-8'))
    reopened = path.read_bytes()

    assert reopened.decode('utf-8') == payload
    for hints in (preview_ris(reopened), preview_references(reopened, format='ris')):
        assert len(hints) == reference_count
        assert [hint.record_number for hint in hints] == list(range(1, reference_count + 1))
        assert {hint.titles[0]: (hint.authors, hint.editions, hint.volumes)
                for hint in hints} == expected
        assert all(len(hint.titles) == 1 and hint.reference_type == 'GEN'
                   and hint.batch_sha256 == sha256(reopened).hexdigest()
                   and hint.metadata_verified is False for hint in hints)
    assert payload.count('Source locator: Segment 1 (unpaginated)') == reference_count
    for private in ('The exact source quotation', 'Distinct second quotation',
                    'Separate note.', 'Private second research note.'):
        assert private not in payload
    assert app.evidence(workspace, topics[True]) == evidence
    assert app.database.read_bytes() == database
    assert [app.assets.resolve(item['asset']).read_bytes() for item in sources] == originals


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
