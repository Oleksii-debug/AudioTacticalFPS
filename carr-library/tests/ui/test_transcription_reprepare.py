"""Desktop retained-input recovery through the real service, without ASR inference."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from carr_library.ui.transcription_dialog import _CHOICES, settings_from_controls
from carr_library.ui.transcription_labels import transcription_translator
from tests.test_transcription_service import prepared_environment
from tests.ui.test_transcription_dialog import view_fixture


def retained_view(prepared_environment):
    service, manifest, source, settings = prepared_environment(settings={
        'language': 'uk', 'output_srt': True, 'output_mode': 'one_per_folder'})
    identity = service.prepare([source], manifest, settings, title='Збережена розмова ü')
    definition = service.definition(identity)
    view, finish = view_fixture(service.library_root)
    view.service = service
    view.manifest_path = str(manifest)
    view._selected_definition(identity, definition)
    service.run = Mock(side_effect=AssertionError('Preparing a draft must not run ASR.'))
    return view, finish, identity, definition, source


def snapshot(job):
    return {path.relative_to(job).as_posix(): path.read_bytes()
            for path in job.rglob('*') if path.is_file()}


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_desktop_reprepare_changes_settings_from_retained_copies_after_original_is_deleted(
        prepared_environment, language):
    view, finish, old, definition, source = retained_view(prepared_environment)
    view.frame.ui_language = language
    view.t = transcription_translator(view.frame)
    view.session.t = view.t
    original = snapshot(view.service._job(old))
    labels = list(view.source_list.items)
    source.unlink()
    view.summary = {'outputs': [{'path': 'previous.txt'}]}

    view.reprepare()

    assert view.current_job is None and view.retained_job_id == old
    assert view.definition is None and view.summary is None and view.outputs.items == []
    assert view.sources == () and view.media_batch is None
    assert view.source_list.items == labels and view.title.focused
    assert view.runtime_identity.GetValue() == ''
    assert settings_from_controls(view.fields) == definition['settings']
    assert all(field.enabled for field in view.fields.values())
    assert view.buttons['prepare'].enabled and not view.buttons['start'].enabled
    assert not any(view.buttons[name].enabled for name in ('files', 'folder', 'media_batch', 'remove', 'reprepare'))
    assert [row['id'] for row in view.service.jobs()] == [old]
    assert view.status.GetValue() == view.t(
        'Ready to create a new job from {count} retained inputs. Change settings or choose a runtime, then Prepare. The existing job stays available.',
        count=1)

    view.title.SetValue('Нова версія {title} & ü')
    view.fields['language'].SetSelection(tuple(code for code, _ in _CHOICES['language']).index('en'))
    view.fields['output_srt'].SetValue(False)
    view.fields['output_vtt'].SetValue(True)
    view.prepare()
    assert [row['id'] for row in view.service.jobs()] == [old]
    finish()

    new = view.current_job
    assert new is not None and new != old and view.retained_job_id is None
    assert view.definition['title'] == 'Нова версія {title} & ü'
    assert view.definition['settings']['language'] == 'en'
    assert not view.definition['settings']['output_srt'] and view.definition['settings']['output_vtt']
    assert view.definition['inputs'] == definition['inputs']
    assert view.definition['source_provenance'] == definition['source_provenance']
    assert snapshot(view.service._job(old)) == original and not source.exists()
    assert not any(field.enabled for field in view.fields.values())
    assert view.buttons['start'].enabled and view.buttons['reprepare'].enabled
    assert not view.buttons['prepare'].enabled
    assert not (view.service._job(new) / 'execution.json').exists()
    view.service.run.assert_not_called()


@pytest.mark.parametrize('damage', ['missing', 'changed-bytes'])
def test_failed_retained_verification_keeps_draft_for_repair_and_retry(
        prepared_environment, damage):
    view, finish, old, definition, source = retained_view(prepared_environment)
    path = view.service._job(old) / definition['inputs'][0]['path']
    original = path.read_bytes()
    view.reprepare()
    view.fields['beam_size'].SetValue(4)
    if damage == 'missing':
        path.unlink()
    else:
        path.write_bytes(bytes([original[0] ^ 1]) + original[1:])

    view.prepare()
    finish()

    assert view.current_job is None and view.retained_job_id == old
    assert not view.session.busy and view.buttons['prepare'].enabled
    assert view.fields['beam_size'].GetValue() == 4 and view.fields['beam_size'].enabled
    assert [row['id'] for row in view.service.jobs()] == [old]
    assert view.status.GetValue()
    view.service.run.assert_not_called()

    path.write_bytes(original)
    view.prepare()
    finish()
    assert view.current_job not in (None, old)
    assert view.definition['settings']['beam_size'] == 4
    assert view.service.definition(old) == definition


def test_retained_draft_cannot_mix_source_routes_and_new_clears_the_selection(prepared_environment):
    view, finish, old, definition, source = retained_view(prepared_environment)
    view.reprepare()
    labels = list(view.source_list.items)
    view.source_list.SetSelection(0)
    with pytest.raises(ValueError, match='New job'):
        view.add_paths((source,))
    view.remove_source()
    view.choose_media_batch()
    view._review_media_selection('f' * 32)
    assert view.source_list.items == labels and not view.frame.calls
    assert view.retained_job_id == old and view.sources == () and view.media_batch is None

    view.new()

    assert view.retained_job_id is None and view.source_list.items == []
    assert view.current_job is None and view.sources == ()
    assert all(view.buttons[name].enabled for name in ('files', 'folder', 'media_batch'))
    assert not view.buttons['prepare'].enabled and not view.buttons['reprepare'].enabled
    assert view.service.definition(old) == definition


def test_busy_or_unselected_reprepare_never_changes_the_current_job(prepared_environment):
    view, finish, old, definition, source = retained_view(prepared_environment)
    previous = deepcopy(view.definition)
    view.session.busy = True
    view.reprepare()
    assert view.current_job == old and view.definition == previous and view.retained_job_id is None
    view.session.busy = False
    view.new()
    view.reprepare()
    assert view.current_job is None and view.retained_job_id is None and not view.frame.calls
    assert 'Review a saved or prepared job' in view.status.GetValue()
    assert view.service.definition(old) == definition
