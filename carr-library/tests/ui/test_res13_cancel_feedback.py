"""Global cancellation admission and localized feedback; no native execution."""
from threading import Event
from types import SimpleNamespace as NS

import pytest
from tests.ui.probe_paged_search_panel import load_class


# Exercise the selected package's complete class without loading native wx.
DesktopFrame = load_class('desktop_app.py', 'DesktopFrame', {
    'WorkspaceFrame': object, '__name__': __name__, '__package__': 'carr_library.ui',
})


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('working,closing', [(False, False), (True, False), (False, True), (True, True)])
@pytest.mark.parametrize('presenter', ['none', 'ok', 'failed'])
def test_cancel_reports_truthful_state_even_when_progress_observer_fails(language, working, closing, presenter):
    event, reports, calls = Event(), [], []
    owner = NS(ui_language=language, working=working, _closing=closing,
               cancel_event=event, report=reports.append)
    def notify():
        calls.append('cancel')
        assert event.is_set()
        if presenter == 'failed':
            raise RuntimeError('observer unavailable')
    if presenter != 'none':
        owner.operation_progress = NS(request_cancel=notify)
    DesktopFrame.cancel_current_operation(owner)
    if closing:
        assert not event.is_set() and not calls and not reports
        return
    if not working:
        assert not event.is_set() and not calls
        assert reports == ['Немає активної операції.' if language == 'uk' else 'No operation is running.']
        return
    assert event.is_set()
    assert calls == ([] if presenter == 'none' else ['cancel'])
    expected = ('Запит на скасування надіслано. Очікуємо зупинення операції або збереження її результату.'
                if language == 'uk' else 'Cancellation requested. Waiting for the operation to stop or save its result.')
    if presenter == 'failed':
        expected += ' ' + ('Повідомлення про перебіг недоступні.' if language == 'uk' else 'Progress reporting is unavailable.')
    assert reports == [expected]
