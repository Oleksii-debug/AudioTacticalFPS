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


from ._word_com_fixture import (
    ControlledDocument, ControlledApplication, research, prepare, replace_zip,
)


def test_platform_absence_never_claims_office_qualification(monkeypatch):
    monkeypatch.setattr(word, 'os', N(name='posix'))
    with pytest.raises(word.WordUnavailable, match='Windows'):
        with word._running_word():
            pytest.fail('No Office connector should be returned.')


@pytest.mark.parametrize('fail_at', ['start', 'body', 'end'])
def test_named_native_undo_group_never_undoes_unrelated_host_actions(fail_at):
    events = []
    def start(name):
        events.append(('start', name))
        if fail_at == 'start':
            raise OSError('Ambiguous start')
    def end():
        events.append(('end',))
        if fail_at == 'end':
            raise OSError('Ambiguous end')
    def forbidden(*args):
        pytest.fail('The bridge must never call user Word Undo automatically.')
    native = word._ComDocument(N(UndoRecord=N(StartCustomRecord=start, EndCustomRecord=end)),
                               N(Undo=forbidden))
    native.require_editable = lambda **kwargs: None
    with pytest.raises(word.WordRecoveryRequired, match='no automatic Undo'):
        with native._undo('Controlled action'):
            if fail_at == 'body':
                events.append(('write',))
                raise OSError('Partial body')
    assert sum(value[0] == 'start' for value in events) == 1
    assert sum(value[0] == 'end' for value in events) == (0 if fail_at == 'start' else 1)


@pytest.mark.parametrize('mode', ['available', 'not-running', 'unexpected-com-error', 'changed-mode'])
def test_sta_is_explicit_on_actual_worker_and_refused_before_attach_on_changed_mode(monkeypatch, mode):
    from concurrent.futures import ThreadPoolExecutor
    import sys
    import threading
    from types import ModuleType
    calls, owner = [], threading.get_ident()
    runtime = ModuleType('comtypes')
    runtime.__path__ = []
    class ComError(Exception):
        def __init__(self, code):
            self.hresult = code
            super().__init__('Controlled COM error ' + str(code))
    runtime.COMError = ComError
    runtime.COINIT_APARTMENTTHREADED = 2
    def initialize(flag):
        calls.append(('initialize', threading.get_ident(), flag))
        if mode == 'changed-mode':
            raise ComError(0x80010106)
    runtime.CoInitializeEx = initialize
    runtime.CoUninitialize = lambda: calls.append(('uninitialize', threading.get_ident()))
    client = ModuleType('comtypes.client')
    def attach(name, *, dynamic):
        calls.append(('attach', threading.get_ident(), name, dynamic))
        assert dynamic is True
        if mode not in ('available', 'changed-mode'):
            raise ComError(0x800401e3 if mode == 'not-running' else 0x80004005)
        return object()
    client.GetActiveObject = attach
    monkeypatch.setattr(word, '_RUNTIME', (runtime, attach))
    monkeypatch.setitem(sys.modules, 'comtypes', runtime)
    monkeypatch.setitem(sys.modules, 'comtypes.client', client)
    monkeypatch.setattr(word, 'os', N(name='nt'))
    def operation():
        with word._running_word() as application:
            assert isinstance(application, word._WordApplication)
            return 'completed-boundary'
    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(operation)
        if mode == 'available':
            assert future.result(timeout=3) == 'completed-boundary'
        elif mode == 'not-running':
            with pytest.raises(word.WordUnavailable):
                future.result(timeout=3)
        else:
            with pytest.raises(RuntimeError, match='Controlled COM error'):
                future.result(timeout=3)
    assert [row[0] for row in calls] == (
        ['initialize'] if mode == 'changed-mode' else ['initialize', 'attach', 'uninitialize'])
    assert len({row[1] for row in calls}) == 1 and calls[0][1] != owner


@pytest.mark.parametrize('outcome', ['success', 'exception', 'cancel'])
def test_all_session_document_proxies_detach_before_balanced_sta_release(monkeypatch, outcome):
    from concurrent.futures import ThreadPoolExecutor
    from types import ModuleType
    import sys
    import threading
    import weakref
    wrappers, sessions, weak_objects, events = [], [], [], []
    owner = threading.get_ident()
    class Document:
        def Activate(self):
            events.append('activate')
        def Close(self, *args, **kwargs):
            pytest.fail('Never close a user document.')
    class Documents:
        Count = 1
        def Open(self, **kwargs):
            document = Document()
            weak_objects.append(weakref.ref(document))
            return document
    class Application:
        def __init__(self):
            self.ActiveDocument = Document()
            weak_objects.append(weakref.ref(self.ActiveDocument))
            self.Documents = Documents()
        def Quit(self, *args, **kwargs):
            pytest.fail('Never quit user Word.')
    runtime = ModuleType('comtypes')
    runtime.__path__ = []
    runtime.COINIT_APARTMENTTHREADED = 2
    runtime.COMError = type('ControlledComError', (Exception,), {})
    runtime.CoInitializeEx = lambda flag: events.append('initialize')
    def uninitialize():
        assert threading.get_ident() != owner
        assert len(wrappers) == 2
        assert all(document.doc is None and document.app is None for document in wrappers)
        assert sessions[0].application is None and not sessions[0]._documents
        assert all(reference() is None for reference in weak_objects)
        events.append('uninitialize')
    runtime.CoUninitialize = uninitialize
    client = ModuleType('comtypes.client')
    def attach(name, *, dynamic):
        assert name == 'Word.Application' and dynamic
        application = Application()
        weak_objects.append(weakref.ref(application))
        return application
    client.GetActiveObject = attach
    monkeypatch.setattr(word, '_RUNTIME', (runtime, attach))
    monkeypatch.setitem(sys.modules, 'comtypes', runtime)
    monkeypatch.setitem(sys.modules, 'comtypes.client', client)
    monkeypatch.setattr(word, 'os', N(name='nt'))
    def operation():
        with word._running_word() as application:
            sessions.append(application)
            wrappers.extend([application.active(), application.open_copy('controlled-copy.docx')])
            if outcome == 'exception':
                raise RuntimeError('Controlled operation failed')
            if outcome == 'cancel':
                word._check(lambda: True)
            return 'completed'
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(operation)
        if outcome == 'success':
            assert future.result(timeout=3) == 'completed'
        else:
            with pytest.raises(RuntimeError if outcome == 'exception' else InterruptedError):
                future.result(timeout=3)
    assert events == ['initialize', 'activate', 'uninitialize']
    sessions[0]._release()


def test_runtime_first_import_is_owned_by_main_and_worker_never_imports_it(monkeypatch):
    import builtins
    import sys
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from types import ModuleType
    calls, main = [], threading.get_ident()
    runtime = ModuleType('comtypes')
    runtime.__path__ = []
    runtime.COINIT_APARTMENTTHREADED = 2
    runtime.COMError = type('ControlledComError', (Exception,), {})
    runtime.CoInitializeEx = lambda flag: calls.append(('worker-init', threading.get_ident()))
    runtime.CoUninitialize = lambda: calls.append(('worker-uninit', threading.get_ident()))
    client = ModuleType('comtypes.client')
    client.GetActiveObject = lambda name, **kwargs: object()
    real_import = builtins.__import__
    def importing(name, *args, **kwargs):
        if name == 'comtypes':
            calls.append(('first-import', threading.get_ident()))
            monkeypatch.setitem(sys.modules, 'comtypes', runtime)
            return runtime
        if name == 'comtypes.client':
            return client
        return real_import(name, *args, **kwargs)
    monkeypatch.delitem(sys.modules, 'comtypes', raising=False)
    monkeypatch.delitem(sys.modules, 'comtypes.client', raising=False)
    monkeypatch.setattr(word, '_RUNTIME', None)
    monkeypatch.setattr(word, 'os', N(name='nt'))
    monkeypatch.setattr(builtins, '__import__', importing)
    word.prepare_word_runtime()
    word.prepare_word_runtime()
    def operation():
        with word._running_word():
            return True
    with ThreadPoolExecutor(max_workers=1) as executor:
        assert executor.submit(operation).result(timeout=3)
    assert [row[0] for row in calls] == ['first-import', 'worker-init', 'worker-uninit']
    assert calls[0][1] == main and calls[1][1] == calls[2][1] != main


def test_worker_cannot_trigger_first_import_and_unowned_prior_import_is_refused(monkeypatch):
    import sys
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(word, '_RUNTIME', None)
    monkeypatch.setattr(word, 'os', N(name='nt'))
    with ThreadPoolExecutor(max_workers=1) as executor:
        with pytest.raises(word.WordUnavailable, match='main thread'):
            executor.submit(word.prepare_word_runtime).result(timeout=3)
    monkeypatch.setitem(sys.modules, 'comtypes', object())
    with pytest.raises(word.WordUnavailable, match='outside'):
        word.prepare_word_runtime()
    assert word._RUNTIME is None


