"""Both interface languages use real current metadata review and export."""
import pytest

from tests.ui.test_media_metadata_actions import actual, viewer


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_current_locale_describes_real_review_and_verified_export(viewer, language):
    view, frame, actual, source = viewer
    frame.ui_language = language
    before = source.read_bytes()
    view.fields['title'].SetValue('Українська назва {exact} 😀')
    view.review()
    frame.finish()
    assert view.plan is not None and not view.buttons['export'].enabled
    text = view.review_text.GetValue()
    assert 'Українська назва {exact} 😀' in text and str(source) in text
    assert ('Оригінал:' if language == 'uk' else 'Original:') in text
    assert ('Обкладинка: замінити' if language == 'uk' else 'Cover: replace') in text
    assert 'original_sha256' not in text and not text.startswith('{')
    assert ('Перевірку завершено.' if language == 'uk' else 'Review complete.') in view.status.GetValue()
    view.ack.SetValue(True)
    view.controls()
    view.export()
    frame.finish()
    assert view.result is not None
    assert source.read_bytes() == before
    assert str(view.result.output) in view.review_text.GetValue()
    assert str(view.result.receipt_path) in view.review_text.GetValue()
    assert ('Оригінальний аудіофайл та обкладинка не змінені.' if language == 'uk'
            else 'Original audio and cover are unchanged.') in view.review_text.GetValue()
    assert ('Перевірений аудіофайл' if language == 'uk' else 'Verified audio') in view.status.GetValue()


def test_ukrainian_missing_input_error_does_not_dispatch_work(viewer):
    view, frame, actual, source = viewer
    frame.ui_language = 'uk'
    view.fields['source'].SetValue('')
    view.review()
    assert frame.future is None and not frame.calls and view.plan is None
    assert 'Виберіть оригінальний аудіофайл' in view.status.GetValue()
