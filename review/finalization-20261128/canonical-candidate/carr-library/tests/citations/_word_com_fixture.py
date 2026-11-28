"""Real current library/CSL/files with an explicitly controlled Word boundary.

These cases qualify the protocol and ownership contracts, never installed Office.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace as N
from zipfile import ZipFile

import pytest

from carr_library.application import LibraryApp
from carr_library.citations import word_com as word
from carr_library.citations.documents import (
    CitationParagraph, SCHEMA, _PART, _NAMESPACE, _MAX_METADATA, _read_citation_bytes,
    _citation_xml, _read_citation_xml, read_citation_docx, citation_document,
)
from carr_library.citations.word_com import CitationRequest
from carr_library.citations.bibliography_workbench import BibliographyWorkbench, records_for_style
from carr_library.ui.academic_library_dialog import AcademicController


class ControlledDocument:
    """Only Word is controlled; real source checks, CSL and publication run."""
    next_window = 100

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.state = read_citation_docx(self.path)
        self.saved, self.editable, self.managed = True, True, False
        self.generation, self.applied, self.adopted = 0, [], 0
        self.before_paragraphs = lambda: None
        self.selection_supported = True
        type(self).next_window += 1
        self.window = type(self).next_window

    def owner(self):
        return (7, self.window, str(self.path))

    def snapshot(self):
        return deepcopy(self.state)

    def require_editable(self, *, saved=False):
        if not self.editable or (saved and not self.saved):
            raise ValueError('Save an editable document first.')

    def signature(self, *, selection=True):
        return sha256(json.dumps([self.state, self.generation, self.managed],
                                 sort_keys=True).encode()).hexdigest()

    def preflight(self, snapshot):
        self.require_editable()
        assert snapshot == self.state

    def adopt(self, snapshot, *, cancelled):
        word._check(cancelled)
        self.preflight(snapshot)
        self.managed = True
        self.adopted += 1

    def capture(self, snapshot, *, insertion=False):
        if not self.managed or snapshot != self.state:
            raise ValueError('The actual controlled visible citations differ from metadata.')
        if insertion and not self.selection_supported:
            raise ValueError('Place a collapsed caret in ordinary managed body text.')
        anchors = tuple((identity, index * 100 + 10, index * 100 + 20)
                        for index, identity in enumerate(word._ids(snapshot)))
        return dict(ids=word._ids(snapshot), anchors=anchors, caret=10_000)

    def paragraphs(self, snapshot, *, insertion=None):
        self.before_paragraphs()
        result = [CitationParagraph(row['text'], tuple(row['citation_ids']))
                  for row in snapshot['document']['paragraphs']]
        if insertion is not None:
            result.append(CitationParagraph('Explicit additional prose 😀', (insertion[1],)))
        return tuple(result)

    def apply(self, previous, snapshot, *, insertion, cancelled):
        word._check(cancelled)
        assert self.state == previous
        assert _read_citation_xml(_citation_xml(snapshot).decode()) == snapshot
        self.state = deepcopy(snapshot)
        self.applied.append((previous, snapshot, insertion))


class ControlledApplication:
    def __init__(self, source):
        self.document = ControlledDocument(source)
        self.opens = []

    def active(self):
        return self.document

    def open_copy(self, path):
        self.opens.append(Path(path))
        self.document = ControlledDocument(path)
        return self.document


@pytest.fixture
def research(tmp_path):
    app = LibraryApp(tmp_path / 'private')
    workspace = app.create_workspace('Word controlled-contract library')
    academic = AcademicController(app, workspace)
    source = app.add_text(workspace, 'Real retained source', 'Exact source wording 😀.')
    row = academic.create(dict(title='Synthetic methods 😀', authors=('Smith, Jane',),
        year='2024', publisher='Test Press', pages='1-200', edition_id=source['edition'],
        notes='Private notes never sent to Word', abstract='Private abstract'))
    other = academic.create(dict(title='Second source', authors=('Reader, Ana',), year='2025'))
    formatter = BibliographyWorkbench(academic)
    yield N(app=app, academic=academic, row=row, other=other, formatter=formatter, source=source)
    assert app.close_search()


def prepare(research, tmp_path, *, style='apa', locator=False):
    preview = research.formatter.preview(style=style)
    records, _ = records_for_style(research.formatter.check(preview))
    source = tmp_path / 'original.docx'
    source.write_bytes(citation_document(records, style=style, paragraphs=[
        CitationParagraph('Original body 😀', ('citation-1',)),
        CitationParagraph('Second original body', ('citation-2',)),
    ]))
    payload = source.read_bytes()
    application = ControlledApplication(source)
    @contextmanager
    def connector():
        yield application
    bridge = word.WordBridge(research.formatter, preview, connector=connector)
    return bridge, application, source, payload

def replace_zip(payload, *, rename=False, duplicate=False, addition=None, xml=None):
    target = BytesIO()
    with ZipFile(BytesIO(payload)) as original, ZipFile(target, 'w') as result:
        for info in original.infolist():
            name = 'customXml/item19.xml' if rename and info.filename == _PART else info.filename
            raw = xml if xml is not None and info.filename == _PART else original.read(info)
            result.writestr(name, raw)
        if duplicate:
            result.writestr('customXml/item20.xml', original.read(_PART))
        if addition:
            result.writestr(*addition)
    return target.getvalue()


