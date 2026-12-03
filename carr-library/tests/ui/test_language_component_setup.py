"""Complete current reading-dialog setup flows; no downloaded engine executes."""
from pathlib import Path
from threading import Event, get_ident

import pytest

from carr_library.reader.narration import new_project
from carr_library import preferences
from carr_library.reader import language_setup, ukrainian_stress
from carr_library.ui import speech_preparation, spellcheck_dialog
from carr_library.ui.language_setup import LANGUAGE_UK
from tests.ui.test_speech_preparation import view as speech_view
from tests.spelling.test_handlers import view as spelling_view


@pytest.fixture(autouse=True)
def machine_preferences(tmp_path, monkeypatch):
    path = tmp_path / 'machine-preferences' / 'settings.json'
    monkeypatch.setattr(preferences, 'preference_file', lambda: path)
    return path


def stress_dialog(view):
    return speech_preparation.create_speech_preparation(view.parent, capture=view.capture,
        apply=view.apply, undo=view.undo, guard=view.guard, run=view.worker, cancel=view.cancel,
        library_root=view.root, wx_module=view.wx)


@pytest.mark.parametrize('speech_view', ['en', 'uk'], indirect=True)
def test_setup_uses_reader_worker_and_existing_stress_preview_apply_undo(speech_view, monkeypatch):
    view = speech_view
    source = 'Україна книга'
    view.state.document.project = new_project(source, title='Existing dictionary stress')
    view.state.document.pending_text = source
    destination = view.root / 'selected-local-runtime'
    calls, owner = [], get_ident()
    monkeypatch.setattr(speech_preparation, 'choose_language_component',
        lambda parent, wx, **kw: ({'component': 'uk-stress'}, destination))
    def install(root, output, approved_plan, *, approved, cancelled):
        assert get_ident() != owner and approved is True and not cancelled()
        assert root == view.root and output == destination and approved_plan == {'component': 'uk-stress'}
        preferences.remember_language_component('uk-stress', output)
        calls.append('install')
        return output
    monkeypatch.setattr(language_setup, 'install', install)
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation',
                        lambda *a: pytest.fail('The just-installed runtime is already selected.'))
    def suggest(root, text, *, cancelled, require_managed):
        assert root == destination and text == source and not cancelled() and require_managed is True
        calls.append('existing-stress-adapter')
        return 'Украї́на кни́га'
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', suggest)
    dialog = stress_dialog(view)
    try:
        expected = LANGUAGE_UK['Install Ukrainian stress...'] if view.language == 'uk' else 'Install Ukrainian stress...'
        assert dialog.buttons['stress_setup'].GetName() == expected
        assert dialog.buttons['stress_setup'].enabled
        dialog.on_stress_setup()
        assert dialog.busy and not dialog.buttons['apply'].enabled
        view.worker.drain()
        assert calls == ['install'] and dialog.stress_root == destination
        assert view.state.document.pending_text == source and not view.state.applied
        dialog.on_close()
        dialog.Destroy()
        dialog = stress_dialog(view)
        assert dialog.stress_root == destination and calls == ['install']
        assert dialog.proposal is None and not dialog.buttons['apply'].enabled
        assert view.state.document.pending_text == source
        dialog.on_stress()
        view.worker.drain()
        assert calls == ['install', 'existing-stress-adapter']
        assert dialog.after.GetValue() == 'Украї́на кни́га'
        assert view.state.document.pending_text == source
        dialog.on_apply()
        assert view.state.document.pending_text == 'Украї́на кни́га'
        assert view.state.document.project.original_text == source
        dialog.on_undo()
        assert view.state.document.pending_text == source
    finally:
        dialog.Destroy()


def test_cancelled_stress_setup_keeps_reading_copy_and_no_runtime_selection(speech_view, monkeypatch):
    view, started = speech_view, Event()
    source = view.state.document.pending_text
    monkeypatch.setattr(speech_preparation, 'choose_language_component',
        lambda parent, wx, **kw: ({'component': 'uk-stress'}, view.root / 'runtime'))
    def install(*args, cancelled, **kwargs):
        started.set()
        assert view.cancel.wait(3), 'The actual existing Cancel handler must reach the worker.'
        assert cancelled()
        raise InterruptedError('Language component setup was cancelled.')
    monkeypatch.setattr(language_setup, 'install', install)
    dialog = stress_dialog(view)
    try:
        dialog.on_stress_setup()
        assert started.wait(3) and dialog.busy
        dialog.on_cancel()
        view.worker.drain()
        assert not dialog.busy and dialog.stress_root is None
        assert view.state.document.pending_text == source and not view.state.applied
        assert not dialog.buttons['apply'].enabled
    finally:
        dialog.Destroy()


def test_declined_dictionary_setup_never_submits_a_worker(spelling_view, monkeypatch):
    view = spelling_view
    source, path = view.state.document.pending_text, view.dialog.dictionary.GetValue()
    monkeypatch.setattr(spellcheck_dialog, 'choose_language_component', lambda *a, **kw: None)
    monkeypatch.setattr(language_setup, 'install', lambda *a, **kw: pytest.fail('No setup after declined choice.'))
    view.dialog.on_dictionary_setup()
    assert not view.dialog.busy and not view.state.applied
    assert view.dialog.dictionary.GetValue() == path and view.state.document.pending_text == source


def test_installed_dictionary_is_selected_then_existing_review_is_explicit(spelling_view, monkeypatch):
    view = spelling_view
    source = view.state.document.pending_text
    destination = view.root / 'selected-dictionary'
    calls, owner = [], get_ident()
    monkeypatch.setattr(spellcheck_dialog, 'choose_language_component',
        lambda parent, wx, **kw: ({'component': 'en-dictionary'}, destination))
    def install(root, output, approved_plan, *, approved, cancelled):
        assert get_ident() != owner and approved and not cancelled() and root == view.root
        output.mkdir()
        for suffix in ('aff', 'dic'):
            (output / ('en_US.' + suffix)).write_bytes(view.selected.with_suffix('.' + suffix).read_bytes())
        preferences.remember_language_component('en-dictionary', output)
        calls.append('install')
        return output
    monkeypatch.setattr(language_setup, 'install', install)
    view.dialog.on_dictionary_setup()
    assert view.dialog.busy and not view.dialog.buttons['apply'].enabled
    view.worker.drain()
    assert calls == ['install'] and view.dialog.review is None
    assert Path(view.dialog.dictionary.GetValue()) == destination / 'en_US.aff'
    assert view.state.document.pending_text == source and not view.state.applied
    view.dialog.on_close()
    view.dialog.Destroy()
    reopened = spellcheck_dialog.create_spellcheck_dialog(None, library_root=view.root,
        capture=view.capture, apply=lambda *_: pytest.fail('Review never applies a correction.'),
        undo=lambda *_: pytest.fail('Review never undoes a correction.'), guard=lambda: view.capture(),
        run=view.worker, cancel=view.cancel, wx_module=view.wx)
    try:
        assert Path(reopened.dictionary.GetValue()) == destination / 'en_US.aff'
        assert reopened.review is None and calls == ['install'] and not reopened.buttons['apply'].enabled
        reopened.on_review()
        view.worker.drain()
        assert reopened.review is not None and reopened.review.complete
        assert view.state.document.pending_text == source and not view.state.applied
    finally:
        reopened.Destroy()


def test_reopened_missing_stress_choice_still_requires_real_adapter_admission(speech_view, monkeypatch):
    view = speech_view
    source = 'Україна книга'
    view.state.document.project = new_project(source, title='Remembered missing stress runtime')
    view.state.document.pending_text = source
    missing = view.root / 'missing-remembered-runtime'
    preferences.remember_language_component('uk-stress', missing)
    monkeypatch.setattr(ukrainian_stress, '_run',
        lambda *a, **k: pytest.fail('An unverified remembered path must never execute.'))
    dialog = stress_dialog(view)
    try:
        assert dialog.stress_root == missing and not view.worker.future
        assert dialog.proposal is None and view.state.document.pending_text == source
        dialog.on_stress()
        view.worker.drain()
        assert dialog.proposal is None and not dialog.buttons['apply'].enabled
        assert view.state.document.pending_text == source and not view.state.applied
    finally:
        dialog.Destroy()


def test_saved_stress_choice_keeps_explicit_manual_reselection_without_automatic_execution(speech_view, monkeypatch):
    view = speech_view
    source = 'Україна'
    view.state.document.project = new_project(source, title='Explicit local reselection')
    view.state.document.pending_text = source
    old, manual = view.root / 'missing-managed', view.root / 'user-selected-legacy'
    preferences.remember_language_component('uk-stress', old)
    calls = []
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation',
        lambda *a: (calls.append('explicit-chooser') or manual))
    def suggest(root, text, *, cancelled):
        assert root == manual and text == source and not cancelled()
        calls.append('explicit-legacy-adapter')
        return 'Украї́на'
    monkeypatch.setattr(ukrainian_stress, 'suggest_ukrainian_stress', suggest)
    dialog = stress_dialog(view)
    try:
        assert dialog.stress_root == old and dialog.stress_managed
        dialog.on_stress_choose()
        assert calls == ['explicit-chooser'] and not view.worker.future
        assert dialog.stress_root == manual and not dialog.stress_managed
        assert dialog.proposal is None and not dialog.buttons['apply'].enabled
        assert preferences.selected_ukrainian_stress_root() == old
        assert view.state.document.pending_text == source
        dialog.on_stress()
        view.worker.drain()
        assert calls == ['explicit-chooser', 'explicit-legacy-adapter']
        assert dialog.after.GetValue() == 'Украї́на' and view.state.document.pending_text == source
    finally:
        dialog.Destroy()
