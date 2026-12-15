"""Keep the stopped reader's final persistence warning visible after modal close."""
import errno
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs
from carr_library.audio.playback import PlaybackStatus
from carr_library.reader.media_overlay import OverlaySession, PreparedOverlay
from carr_library.reader.publication_state import PublicationPositions
from carr_library.ui import keyboard_settings, media_overlay_dialog as ui
from carr_library.ui.publication_labels import publication_text


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('failure', [False, True])
def test_close_reports_actual_position_save_result(tmp_path, monkeypatch, language, failure):
    root = tmp_path / 'Бібліотека'
    root.mkdir()
    document = PreparedOverlay('Book', 'epub', 'a' * 64, {}, (),
        ({'start': 0.0},), Path('unused.wav'), (), 'b' * 64, 10.0, 8000, 80000, None)
    store = PublicationPositions(root)
    store.remember(document, 1.0)
    before = store.path.read_bytes()
    player = SimpleNamespace(status=PlaybackStatus, stop=lambda: None, close=lambda: None)
    session = OverlaySession(document, player)
    session.seek(5.5)
    if failure:
        def fail_before_replace(*args, **kwargs):
            raise OSError(errno.ENOSPC, 'Synthetic no space before replacement')
        monkeypatch.setattr(jobs, 'replace_json_file', fail_before_replace)

    reports, bound = [], []
    menu = SimpleNamespace(Append=lambda *args: object())
    frame = SimpleNamespace(ui_language=language, report=reports.append,
        menu_bar=SimpleNamespace(FindMenu=lambda name: 0, GetMenu=lambda index: menu),
        Bind=lambda event, handler, item: bound.append(handler))
    monkeypatch.setitem(sys.modules, 'wx', SimpleNamespace(ID_ANY=-1, EVT_MENU=object()))
    monkeypatch.setattr(keyboard_settings, 'register_menu_command', lambda *args: None)

    def show(frame):
        # Execute the real close-settlement method with a synchronous dispatcher,
        # without requiring a physical audio device, wx event loop or NVDA.
        dialog = ui.MediaOverlayDialog.__new__(ui.MediaOverlayDialog)
        dialog.frame, dialog.root, dialog.session = frame, root, session
        dialog.closed = dialog.settling = False
        dialog.close_pending = dialog.stop_pending = True
        dialog.future = None
        dialog.warning = ''
        dialog.guard = lambda: None
        dialog._finish_close = lambda: setattr(dialog, 'closed', True)
        def work(action, done, *, control, failed):
            assert control is True
            done(action())
        dialog._work = work
        dialog._settle()
        assert dialog.closed and dialog.session is None
        return dialog.warning
    monkeypatch.setattr(ui, 'show_media_overlay', show)
    command = ui.install_media_overlay_actions(frame)
    assert bound == [command]
    result = command()
    if failure:
        assert store.path.read_bytes() == before
        assert store.load(document) == 1.0
        assert 'Synthetic no space before replacement' in result
        assert result.startswith(publication_text(language,
            'The reading position could not be saved: {error}', error=''))
        assert reports == [result]
    else:
        assert store.load(document) == 5.5
        assert result == '' and reports == []
    assert not list(root.glob('.checkpoint-*'))
