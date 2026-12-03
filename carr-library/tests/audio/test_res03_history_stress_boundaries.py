"""Keep completed audio on empty history operations; guard spoken stress spans."""
from types import SimpleNamespace
import wave
import hashlib
from threading import Event

import pytest
from carr_library.ui import audio_studio as studio
from carr_library.ui import live_reading, speech_preparation, research_actions


@pytest.mark.parametrize('action', ['undo', 'redo'])
@pytest.mark.parametrize('changed', [False, True])
@pytest.mark.parametrize('mode', ['script', 'narration'])
@pytest.mark.parametrize('extension', ['wav', 'mp3'])
def test_history_result_lifetime(tmp_path, action, changed, mode, extension):
    master = tmp_path / 'master.wav'
    with wave.open(str(master), 'wb') as output:
        output.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        output.writeframes(b'\x00\x00\x01\x00' * 40)
    # MP3 case checks the receipt path, not decoding.
    output_path = master if extension == 'wav' else tmp_path / 'master.mp3'
    receipt = {'status': 'complete', 'output': str(output_path)}
    before = hashlib.sha256(master.read_bytes()).digest()
    calls = []
    def history():
        calls.append(action)
        return changed
    controller = SimpleNamespace(result=receipt, input_kind=mode,
        draft=SimpleNamespace(**{action: history}))
    dialog = SimpleNamespace(controller=controller, _capture=lambda: calls.append('capture'),
        _refresh_text=lambda: calls.append('refresh'), _message=lambda *a, **k: calls.append('message'),
        _error=lambda exc: pytest.fail(str(exc)))
    getattr(studio.AudioStudioDialog, action)(dialog)
    assert calls == ['capture', action, 'refresh', 'message']
    assert controller.result is (None if changed else receipt)
    assert hashlib.sha256(master.read_bytes()).digest() == before


@pytest.mark.parametrize('action', ['undo', 'redo'])
@pytest.mark.parametrize('phase', ['capture', 'history'])
def test_history_failure_does_not_discard_result(action, phase):
    receipt = object()
    errors = []
    def fail():
        raise ValueError('controlled failure')
    dialog = SimpleNamespace(controller=SimpleNamespace(result=receipt,
        draft=SimpleNamespace(**{action: fail if phase == 'history' else lambda: False})),
        _capture=fail if phase == 'capture' else lambda: None,
        _refresh_text=lambda: pytest.fail('must not refresh'), _error=errors.append)
    getattr(studio.AudioStudioDialog, action)(dialog)
    assert dialog.controller.result is receipt
    assert len(errors) == 1 and str(errors[0]) == 'controlled failure'


@pytest.mark.parametrize('separator', ['\n', '\r', '\r\n', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('case', ['spoken', 'first_spoken', 'heading', 'directive', 'role_name',
                                  'crossing', 'separator_tail', 'empty', 'unlabelled', 'directive_tail'])
def test_stress_selection_respects_script_lines(monkeypatch, separator, case):
    first = 'Оповідач: перше слово'
    second, selection, accepted = {
        'spoken': ('Марія: друге слово', 'друге слово', True),
        'first_spoken': ('Марія: друге слово', 'перше слово', True),
        'heading': ('# Назва глави', 'Назва глави', False),
        'directive': ('[marker id=m scene=scene-000001 position=0 label=мітка]', 'мітка', False),
        'role_name': ('Марія: друге слово', 'Марія', False),
        'crossing': ('Марія: друге слово', 'слово' + separator + 'Марія', False),
        'separator_tail': ('Марія: друге слово', 'перше слово' + separator, False),
        'empty': ('Марія: друге слово', '', False),
        'unlabelled': ('звичайне речення', 'звичайне', False),
        'directive_tail': ('[role Марія voice=test:local]', 'local', False),
    }[case]
    source = first + separator + second
    start = source.index(selection) if selection else len(first)
    end = start + len(selection)
    monkeypatch.setattr(live_reading, 'selected_source_offsets', lambda *args: (start, end))
    choices, errors = [], []
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation', lambda *args: choices.append(True))
    dialog = SimpleNamespace(controller=SimpleNamespace(script=source, input_kind='script', draft=object()),
        script=object(), dialog=object(), wx=object(), _capture=lambda: None, _error=errors.append)
    studio.AudioStudioDialog.ukrainian_stress(dialog)
    assert choices == ([True] if accepted else [])
    assert bool(errors) is not accepted
    assert dialog.controller.script == source


@pytest.mark.parametrize('selection', [(0, 0), (0, 4), (0, 12)])
def test_literal_narration_still_allows_unlabelled_text(monkeypatch, selection):
    choices, errors = [], []
    monkeypatch.setattr(live_reading, 'selected_source_offsets', lambda *args: selection)
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation', lambda *args: choices.append(True))
    dialog = SimpleNamespace(controller=SimpleNamespace(script='текст без ролі', input_kind='narration', draft=object()),
        script=object(), dialog=object(), wx=object(), _capture=lambda: None, _error=errors.append)
    studio.AudioStudioDialog.ukrainian_stress(dialog)
    assert choices == [True] and not errors


@pytest.mark.parametrize('phase', ['worker_return', 'preview', 'confirmation'])
@pytest.mark.parametrize('change', ['cancel', 'draft', 'controller', 'script', 'mode', 'dirty', 'closed'])
def test_stress_proposal_cannot_cross_project_or_cancel_boundary(monkeypatch, phase, change):
    source = 'Марія: слово'
    proposal = SimpleNamespace(changed=True, text='сло́во')
    original_edits, replacement_edits, reviews, confirmations, callbacks = [], [], [], [], []
    controller = SimpleNamespace(script=source, input_kind='script', draft=object(),
                                 edit_script=original_edits.append)
    dialog = SimpleNamespace(controller=controller, script=object(), dialog=object(), wx=object(),
        cancelled=Event(), closed=False, _script_dirty=False, _capture=lambda: None,
        _error=lambda exc: pytest.fail(str(exc)), _refresh_text=lambda: None, _message=lambda *a, **k: None,
        _run=lambda label, action, done: callbacks.append(done))
    def mutate():
        if change == 'cancel':
            dialog.cancelled.set()
        elif change == 'draft':
            controller.draft = object()
        elif change == 'controller':
            dialog.controller = SimpleNamespace(script=source, input_kind='script', draft=object(),
                                                edit_script=replacement_edits.append)
        elif change == 'script':
            controller.script += '!'
        elif change == 'mode':
            controller.input_kind = 'narration'
        elif change == 'dirty':
            dialog._script_dirty = True
        else:
            dialog.closed = True
    def review(*args):
        reviews.append(True)
        if phase == 'preview':
            mutate()
    def confirm(*args):
        confirmations.append(True)
        if phase == 'confirmation':
            mutate()
        return 0
    dialog._show_text = review
    monkeypatch.setattr(live_reading, 'selected_source_offsets', lambda *args: (7, len(source)))
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation', lambda *args: object())
    monkeypatch.setattr(research_actions, 'NativeDialogs', lambda: SimpleNamespace(choose=confirm))
    studio.AudioStudioDialog.ukrainian_stress(dialog)
    assert len(callbacks) == 1
    if phase == 'worker_return':
        mutate()
    expected = InterruptedError if change == 'cancel' else ValueError
    with pytest.raises(expected):
        callbacks[0](proposal)
    assert not original_edits and not replacement_edits
    assert len(reviews) == (0 if phase == 'worker_return' else 1)
    assert len(confirmations) == (1 if phase == 'confirmation' else 0)


@pytest.mark.parametrize('approved', [True, False])
@pytest.mark.parametrize('changed', [True, False])
def test_stress_review_commits_only_current_approved_copy(monkeypatch, approved, changed):
    source = 'Марія: слово'
    edits, callbacks, reviews, confirmations = [], [], [], []
    controller = SimpleNamespace(script=source, input_kind='script', draft=object(), edit_script=edits.append)
    dialog = SimpleNamespace(controller=controller, script=object(), dialog=object(), wx=object(),
        cancelled=Event(), closed=False, _script_dirty=False, _capture=lambda: None,
        _error=lambda exc: pytest.fail(str(exc)), _refresh_text=lambda: None, _message=lambda *a, **k: None,
        _run=lambda label, action, done: callbacks.append(done), _show_text=lambda *args: reviews.append(True))
    def confirm(*args):
        confirmations.append(True)
        return 0 if approved else 1
    monkeypatch.setattr(live_reading, 'selected_source_offsets', lambda *args: (7, len(source)))
    monkeypatch.setattr(speech_preparation, 'choose_kx47_installation', lambda *args: object())
    monkeypatch.setattr(research_actions, 'NativeDialogs', lambda: SimpleNamespace(choose=confirm))
    studio.AudioStudioDialog.ukrainian_stress(dialog)
    callbacks[0](SimpleNamespace(changed=changed, text='сло́во' if changed else 'слово'))
    assert edits == (['Марія: сло́во'] if approved and changed else [])
    assert len(reviews) == len(confirmations) == int(changed)
