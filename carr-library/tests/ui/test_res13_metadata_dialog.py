"""Synthetic component contracts; not native wxPython or NVDA evidence."""
import importlib.util
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest


class Control:
    def __init__(self, parent=None, *args, **kwargs):
        self.parent = parent
        self.label = kwargs.get('label', args[1] if len(args) > 1 else '')
        self.value = kwargs.get('value', '')
        self.title = kwargs.get('title', '')
        self.enabled = True
        self.focuses = 0
        self.modal = []
        self.name = None

    def SetName(self, value): self.name = value
    def SetValue(self, value): self.value = value
    def GetValue(self): return self.value
    def Enable(self, value): self.enabled = value
    def SetFocus(self): self.focuses += 1
    def EndModal(self, value): self.modal.append(value)
    def Bind(self, *args): pass
    def SetSizer(self, *args): pass
    def SetMinSize(self, *args): pass
    def SetDefault(self): pass
    def Add(self, *args): pass


class Future:
    def __init__(self, error=None):
        self.error = error
        self.reads = 0

    def add_done_callback(self, callback): self.callback = callback
    def finish(self): self.callback(self)

    def result(self):
        self.reads += 1
        if self.error:
            raise self.error


class Executor:
    def __init__(self):
        self.futures = []
        self.calls = []
        self.error = None

    def submit(self, save, **values):
        self.calls.append((save, values))
        if self.error:
            raise self.error
        future = Future()
        self.futures.append(future)
        return future


class Close:
    def __init__(self, can_veto):
        self.can_veto = can_veto
        self.vetoed = self.skipped = False

    def CanVeto(self): return self.can_veto
    def Veto(self): self.vetoed = True
    def Skip(self): self.skipped = True


@pytest.fixture
def ui(monkeypatch):
    root = Path(os.environ.get('RES13_SOURCE_ROOT',
        Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'ui'))
    queue = []
    wx = ModuleType('wx')
    for key in ('Dialog', 'StaticText', 'TextCtrl', 'Button', 'BoxSizer'):
        setattr(wx, key, Control)
    for key in ('VERTICAL', 'HORIZONTAL', 'EXPAND', 'ALL', 'LEFT', 'RIGHT',
                'TOP', 'ALIGN_RIGHT', 'TE_MULTILINE', 'TE_READONLY',
                'EVT_BUTTON', 'EVT_CLOSE', 'ID_SAVE', 'ID_CANCEL', 'ID_OK'):
        setattr(wx, key, 1 << len(vars(wx)))
    wx.CallAfter = queue.append
    monkeypatch.setitem(sys.modules, 'wx', wx)
    package = ModuleType('_res13_metadata_contract')
    package.__path__ = [str(root)]
    monkeypatch.setitem(sys.modules, package.__name__, package)
    name = package.__name__ + '.catalog_metadata_dialog'
    spec = importlib.util.spec_from_file_location(name, root / 'catalog_metadata_dialog.py')
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    yield module, wx, queue
    sys.modules.pop(package.__name__ + '.studio_dialog_language', None)


def current():
    return NS(title='Книжка {1}', authors=('Åsa', 'Іван'), language='uk', edition='2', volume=None)


def dialog(ui, language='uk'):
    module, _, _ = ui
    executor = Executor()
    return module.MetadataDialog(NS(ui_language=language), current(), save=lambda **kw: kw,
                                 executor=executor), executor


@pytest.mark.parametrize('language,title,save,cancel', [
    ('en', 'Edit book metadata', '&Save metadata', '&Cancel'),
    ('uk', 'Редагувати метадані книжки', 'Зберегти метадані (&S)', 'Скасувати (&C)'),
])
def test_language_and_mnemonics(ui, language, title, save, cancel):
    d, _ = dialog(ui, language)
    assert (d.title, d.save_button.label, d.cancel_button.label) == (title, save, cancel)
    assert d.save_button.name == ('Save metadata' if language == 'en' else 'Зберегти метадані')
    assert d.cancel_button.name == ('Cancel' if language == 'en' else 'Скасувати')
    assert d.fields['title'].focuses == 1
    assert d.fields['authors'].value == 'Åsa\nІван'
    assert d.fields['title'].value == 'Книжка {1}'
    assert d.fields['title'].name == ('Title' if language == 'en' else 'Назва')
    assert d.status.name == ('Metadata save status' if language == 'en' else 'Стан збереження метаданих')


@pytest.mark.parametrize('field,value,expected', [
    ('title', '', 'Введіть назву'),
    ('authors', 'a\n' * 101, 'Введіть не більше 100 авторів'),
    ('language', 'a' * 4001, 'Мова, видання й том'),
])
def test_validation_localized_and_no_submission(ui, field, value, expected):
    d, ex = dialog(ui)
    d.fields[field].value = value
    d.on_save()
    assert d.status.value.startswith(expected)
    assert d.status.focuses == 1 and not ex.calls and not d.pending
    assert d.fields[field].value == value


def test_unicode_payload_and_double_submit(ui):
    d, ex = dialog(ui, 'en')
    d.on_save(); d.on_save()
    assert len(ex.calls) == 1
    assert ex.calls[0][1] == dict(title='Книжка {1}', authors=('Åsa', 'Іван'),
                                  language='uk', edition='2', volume=None)
    assert d.pending and not d.cancel_button.enabled


def test_submit_failure_keeps_edits_and_focus(ui):
    d, ex = dialog(ui)
    ex.error = RuntimeError('queue {raw}')
    d.fields['title'].value = 'Нова назва'
    d.on_save()
    assert d.status.value == 'Метадані не збережено: queue {raw}'
    assert d.status.focuses == 2 and not d.pending and d.cancel_button.enabled
    assert d.fields['title'].value == 'Нова назва'


def test_stale_callback_cannot_settle_retry(ui):
    _, wx, queue = ui
    d, ex = dialog(ui, 'en')
    d.on_save()
    old = ex.futures[0]
    old.error = RuntimeError('first')
    old.finish(); old.finish()
    queue.pop(0)()
    d.on_save()
    assert d.pending
    queue.pop(0)()
    assert d.pending and old.reads == 1 and not d.save_button.enabled
    new = ex.futures[1]
    new.finish(); new.finish()
    queue.pop(0)(); queue.pop(0)()
    assert d.modal == [wx.ID_OK] and new.reads == 1


def test_vetoable_close_is_not_cancel(ui):
    d, ex = dialog(ui)
    d.on_save()
    event = Close(True)
    d.on_close(event)
    assert event.vetoed and not event.skipped and d.pending
    assert d.status.value.startswith('Метадані зберігаються.')
    assert len(ex.calls) == 1


def test_forced_close_ignores_late_completion(ui):
    _, _, queue = ui
    d, ex = dialog(ui, 'en')
    d.on_save()
    future = ex.futures[0]
    future.finish()
    event = Close(False)
    d.on_close(event)
    assert event.skipped and not event.vetoed
    queue.pop(0)()
    future.finish()
    assert not queue and not d.modal and future.reads == 0


def test_failed_save_retains_edits_and_localizes_wrapper(ui):
    _, _, queue = ui
    d, ex = dialog(ui)
    d.fields['title'].value = 'Новий текст'
    d.on_save()
    ex.futures[0].error = ValueError('external {detail}')
    ex.futures[0].finish(); queue.pop(0)()
    assert d.fields['title'].value == 'Новий текст'
    assert d.status.value == 'Метадані не збережено: external {detail}\nВаші зміни залишилися в цій формі.'
    assert not d.pending and d.save_button.enabled and d.status.focuses == 2


def parent(ui, monkeypatch, mode):
    module, wx, _ = ui
    events = []
    class Library:
        def edition_metadata(self, workspace, identity): return current()
        def update_metadata(self, workspace, identity, **values):
            events.append((self, workspace, identity, values))
    original, replacement = Library(), Library()
    panel = NS(workspace=1, ready=True, books=Control(), status=Control(),
               _selection=lambda: ('a', 'b', 42))
    def refresh(**kwargs):
        if mode == 'refresh-error':
            raise RuntimeError('disk {raw}')
        events.append(('refresh', kwargs))
        return True
    panel.refresh = refresh
    book = NS(GetPage=lambda index: panel)
    frame = NS(ui_language='uk', working=False, busy=False, book=book, library=original,
               _workspace=lambda: 1, executor=Executor(), report=lambda msg: events.append(msg))
    class Modal:
        def __init__(self, frame, current, *, save, executor): self.save = save
        def ShowModal(self):
            if mode in ('changed', 'cancel-changed'):
                frame.library = replacement
            if mode.startswith('cancel'):
                return wx.ID_CANCEL
            self.save(title='new')
            return wx.ID_OK
        def Destroy(self): events.append('destroyed')
    monkeypatch.setattr(module, 'MetadataDialog', Modal)
    module.edit_selected_book(frame)
    return events, panel, original


def test_original_library_bound_and_stale_view_not_refreshed(ui, monkeypatch):
    events, panel, original = parent(ui, monkeypatch, 'changed')
    assert events[0][:3] == (original, 1, 42)
    assert events[0][3]['expected_metadata'].title == 'Книжка {1}'
    assert events[1].startswith('Метадані книжки збережено в початковій бібліотеці.')
    assert panel.status.focuses == 0 and events[-1] == 'destroyed'


def test_refresh_error_does_not_hide_committed_save(ui, monkeypatch):
    events, _, original = parent(ui, monkeypatch, 'refresh-error')
    assert events[0][0] is original
    assert events[1] == 'Метадані книжки збережено. Не вдалося оновити каталог: disk {raw}'


def test_cancel_focus_only_current_view(ui, monkeypatch):
    _, panel, _ = parent(ui, monkeypatch, 'cancel')
    assert panel.books.focuses == 1
    _, panel, _ = parent(ui, monkeypatch, 'cancel-changed')
    assert panel.books.focuses == 0


def test_success_retains_selection(ui, monkeypatch):
    events, panel, _ = parent(ui, monkeypatch, 'success')
    assert events[1] == ('refresh', {'selection': ('a', 'b', 42)})
    assert panel.status.focuses == 1
    assert panel.status.value.startswith('Метадані книжки збережено.')


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_metadata_status_has_native_preceding_label(ui, language, monkeypatch):
    module, wx, _ = ui
    created = []
    def factory(kind):
        def create(*args, **kwargs):
            control = Control(*args, **kwargs)
            created.append((kind, control))
            return control
        return create
    monkeypatch.setattr(wx, 'StaticText', factory('label'))
    monkeypatch.setattr(wx, 'TextCtrl', factory('edit'))
    d, _ = dialog(ui, language)
    for target in (*d.fields.values(), d.status):
        index = created.index(('edit', target))
        assert index > 0
        kind, preceding = created[index - 1]
        assert kind == 'label' and preceding.parent is target.parent
        assert preceding.label == target.name



@pytest.mark.parametrize('point', [
    '_initialize_metadata_state', 'BoxSizer', 'StaticText', 'TextCtrl',
    'Button', 'SetSizer', 'Bind', 'SetFocus',
])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_failed_metadata_constructor_destroys_owned_window(ui, monkeypatch, point, language):
    module, wx, _ = ui
    destroyed = []
    error = RuntimeError('synthetic initialization error')
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(Control, 'Destroy', lambda self: destroyed.append(self), raising=False)
    owner = module.MetadataDialog if point == '_initialize_metadata_state' else (
        Control if point in ('SetSizer', 'Bind', 'SetFocus') else wx)
    monkeypatch.setattr(owner, point, fail)
    with pytest.raises(RuntimeError) as caught:
        dialog(ui, language)
    assert caught.value is error
    assert len(destroyed) == 1
    assert isinstance(destroyed[0], module.MetadataDialog)


def test_failed_metadata_cleanup_preserves_primary_diagnostic(ui, monkeypatch):
    module, wx, _ = ui
    primary = RuntimeError('initialization')
    attempts = []
    def fail(*args, **kwargs):
        raise primary
    def cleanup(self):
        attempts.append(self)
        raise RuntimeError('cleanup')
    monkeypatch.setattr(wx, 'BoxSizer', fail)
    monkeypatch.setattr(Control, 'Destroy', cleanup, raising=False)
    with pytest.raises(RuntimeError) as caught:
        dialog(ui)
    assert caught.value is primary
    assert len(attempts) == 1


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_metadata_constructor_failure_retry_persists_revision(ui, monkeypatch, tmp_path, language):
    from concurrent.futures import Future as CompletedFuture
    from carr_library.application import LibraryApp

    module, wx, queue = ui
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source metadata')
    topic = app.create_topic(workspace, 'Original evidence')
    source = tmp_path / 'Джерело.txt'
    original = 'Ґрунт та citácia. Exact original.\r\n'.encode('utf-8')
    source.write_bytes(original)
    imported = app.import_file(workspace, source, title='Old title', authors=('Автор',),
                               language='uk', edition='2')
    assert imported['state'] == 'complete'
    edition = imported['edition']
    reviewed = app.edition_metadata(workspace, edition)
    hit, = app.search(workspace, 'Ґрунт та citácia')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Original note')
    saved, = app.evidence(workspace, topic)
    destroyed, calls = [], []
    monkeypatch.setattr(Control, 'Destroy', lambda self: destroyed.append(self), raising=False)

    class ImmediateExecutor:
        def submit(self, save, **values):
            calls.append(values)
            result = CompletedFuture()
            try:
                result.set_result(save(**values))
            except Exception as exc:
                result.set_exception(exc)
            return result

    def save(**values):
        return app.update_metadata(workspace, edition, expected_metadata=reviewed, **values)

    executor = ImmediateExecutor()
    parent = NS(ui_language=language)
    def fail(*args, **kwargs):
        raise RuntimeError('form initialization')
    with monkeypatch.context() as scoped:
        scoped.setattr(wx, 'TextCtrl', fail)
        with pytest.raises(RuntimeError, match='form initialization'):
            module.MetadataDialog(parent, reviewed, save=save, executor=executor)
    assert len(destroyed) == 1 and not calls and not queue
    assert LibraryApp(app.root).edition_metadata(workspace, edition) == reviewed
    dialog = module.MetadataDialog(parent, reviewed, save=save, executor=executor)
    dialog.fields['title'].SetValue('Нова назва')
    dialog.on_save(); dialog.on_save()
    assert len(calls) == 1 and len(queue) == 1
    queue.pop(0)()
    assert dialog.modal == [wx.ID_OK] and not dialog.pending
    dialog.Destroy()
    assert destroyed[-1] is dialog and len(destroyed) == 2
    reopened = LibraryApp(app.root)
    metadata = reopened.edition_metadata(workspace, edition)
    assert metadata.title == 'Нова назва' and metadata.edition == '2'
    assert reopened.evidence(workspace, topic) == (saved,)
    assert reopened.assets.resolve(imported['asset']).read_bytes() == original
    assert source.read_bytes() == original
