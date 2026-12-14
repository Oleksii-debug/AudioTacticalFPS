"""Exact desktop methods on synthetic library objects and actual temp paths."""
import ast
import sys
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture(params=['en', 'uk'])
def host(request, monkeypatch, tmp_path):
    import carr_library.ui
    source = Path(next(iter(carr_library.ui.__path__))) / 'desktop_app.py' if not carr_library.ui.__file__ else Path(carr_library.ui.__file__).parent / 'desktop_app.py'
    parsed = ast.parse(source.read_text(encoding='utf-8'))
    desktop = next(n for n in parsed.body if isinstance(n, ast.ClassDef) and n.name == 'DesktopFrame')
    desktop.bases, desktop.keywords = [], []
    desktop.body = [n for n in desktop.body if isinstance(n, ast.FunctionDef)
                    and n.name in {'_open_data_root', 'open_library_folder'}]
    # Filesystem identity is real; writer guard and application/schema work are controlled.
    package = ModuleType('carr_library.ingest')
    package.__path__ = []
    guard = ModuleType('carr_library.ingest.writer_guard')
    guard._private_root = lambda p: p
    guard._regular_if_present = lambda p: None
    monkeypatch.setitem(sys.modules, 'carr_library.ingest', package)
    monkeypatch.setitem(sys.modules, 'carr_library.ingest.writer_guard', guard)
    root = tmp_path / 'Бібліотека {A} & B'
    root.mkdir()
    (root / 'library.sqlite').write_bytes(b'synthetic')
    initial = SimpleNamespace(root=tmp_path / 'old', semantic_ranker=object())
    candidate = SimpleNamespace(root=root, list_scopes=object())
    dialog_events, reports, jobs, effects = [], [], [], []
    class Dialog:
        result = 1
        def __init__(self, parent, caption):
            dialog_events.append(('open', caption))
        def ShowModal(self):
            return self.result
        def GetPath(self):
            return str(root)
        def Destroy(self):
            dialog_events.append(('destroy',))
    wx = SimpleNamespace(DirDialog=Dialog, ID_OK=1)
    env = dict(__package__='carr_library.ui', Path=Path, wx=wx, LibraryApp=lambda *a, **k: candidate)
    exec(compile(ast.Module(body=[desktop], type_ignores=[]), str(source), 'exec'), env)
    value = env['DesktopFrame']()
    value.ui_language = request.param
    value.working = value._closing = False
    value.library = initial
    value.cancel_event = Event()
    value.report = reports.append
    value._confirm = lambda: True
    value.run_job = lambda title, worker, done: jobs.append((worker, done)) or object()
    value.remember_data_dir = lambda path: effects.append(('remember', path))
    value._drop = lambda: effects.append(('drop',))
    value.refresh_scopes = lambda: effects.append(('refresh',))
    value.scopes = []
    value.keyboard_commands = SimpleNamespace(change_root=lambda path: effects.append(('keyboard', path)), load_notice='external {діагностика}')
    return SimpleNamespace(value=value, root=root, initial=initial, candidate=candidate, env=env,
                           dialog=Dialog, dialogs=dialog_events, reports=reports, jobs=jobs, effects=effects)


def expected(h, en, uk):
    return uk if h.value.ui_language == 'uk' else en


def test_busy_folder_command_does_not_open_dialog(host):
    h = host
    h.value.working = True
    h.value.open_library_folder(None)
    assert not h.dialogs and not h.jobs
    assert h.reports == [expected(h, 'An operation is already running. Wait or choose Cancel current operation.',
                                 'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».')]


def test_closing_folder_command_does_not_open_dialog(host):
    host.value._closing = True
    host.value.open_library_folder(None)
    assert not host.dialogs and not host.reports and not host.jobs


def test_cancelled_dialog_is_localized_and_destroyed(host):
    h = host
    h.dialog.result = 0
    h.value.open_library_folder(None)
    assert h.dialogs == [('open', expected(h, 'Choose an existing research-library data folder',
                                           'Виберіть наявну папку даних дослідницької бібліотеки')), ('destroy',)]
    assert not h.jobs and not h.reports


def test_native_dialog_is_destroyed_before_validation_and_external_error_is_preserved(host):
    h = host
    def reject(path):
        assert path == h.root and h.dialogs[-1] == ('destroy',)
        raise OSError('external {diagnostic} / діагностика')
    h.value._open_data_root = reject
    h.value.open_library_folder(None)
    assert h.reports == [expected(h, 'Library folder was not opened: external {diagnostic} / діагностика',
                                 'Папку бібліотеки не відкрито: external {diagnostic} / діагностика')]


def test_missing_catalog_has_localized_error(host):
    h = host
    (h.root / 'library.sqlite').unlink()
    with pytest.raises(ValueError) as err:
        h.value._open_data_root(h.root)
    assert str(err.value) == expected(h, 'Choose an existing research-library data folder containing library.sqlite.',
                                       'Виберіть наявну папку даних дослідницької бібліотеки, що містить library.sqlite.')
    assert not h.jobs


def test_changed_context_has_localized_error(host):
    h = host
    def confirm():
        h.value.library = object()
        return True
    h.value._confirm = confirm
    with pytest.raises(ValueError) as err:
        h.value._open_data_root(h.root)
    assert str(err.value) == expected(h, 'The current library folder changed. Choose the folder again.',
                                       'Поточна папка бібліотеки змінилася. Виберіть папку ще раз.')
    assert not h.jobs


def test_replaced_catalog_is_rejected_with_localized_error(host):
    h = host
    assert h.value._open_data_root(h.root)
    catalog = h.root / 'library.sqlite'
    catalog.rename(h.root / 'old.sqlite')
    catalog.write_bytes(b'changed')
    with pytest.raises(ValueError) as err:
        h.jobs[0][0]()
    assert str(err.value) == expected(h, 'The selected library folder or catalog changed. Choose the folder again.',
                                       'Вибрана папка бібліотеки або каталог змінилися. Виберіть папку ще раз.')
    assert not h.effects and h.value.library is h.initial


def test_cancel_before_validation_has_localized_error(host):
    h = host
    assert h.value._open_data_root(h.root)
    h.value.cancel_event.set()
    with pytest.raises(InterruptedError) as err:
        h.jobs[0][0]()
    assert str(err.value) == expected(h, 'Opening the library folder was cancelled before validation.',
                                       'Відкриття папки бібліотеки скасовано до перевірки.')
    assert not h.effects


def test_cancel_after_validation_preserves_existing_library(host):
    h = host
    assert h.value._open_data_root(h.root)
    candidate = h.jobs[0][0]()
    h.value.cancel_event.set()
    h.jobs[0][1](candidate)
    assert h.reports == [expected(h, 'Library validation finished; opening was cancelled. Any completed schema upgrade was retained.',
                                 'Перевірку бібліотеки завершено; відкриття скасовано. Виконані оновлення схеми збережено.')]
    assert not h.effects and h.value.library is h.initial


def test_success_preserves_path_and_external_notice(host):
    h = host
    assert h.value._open_data_root(h.root)
    worker, done = h.jobs[0]
    done(worker())
    assert h.value.library is h.candidate
    assert h.effects == [('remember', h.root), ('drop',), ('keyboard', h.root), ('refresh',)]
    assert h.reports == [expected(h, 'Opened library folder: ', 'Відкрито папку бібліотеки: ')
                         + str(h.root) + '\nexternal {діагностика}']
