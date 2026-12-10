"""Exercise the actual callback body with controlled native/event-loop seams."""
import ast
from concurrent.futures import Future
from pathlib import Path
import sys
import threading
from types import ModuleType, SimpleNamespace

import pytest

from carr_library.assistant.studio_handoff import current_studio_result, studio_results
from carr_library.ui.assistant_dialog import _UK
from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.fixture
def harness(monkeypatch):
    path = Path(__file__).resolve().parents[1] / 'src/carr_library/ui/assistant_dialog.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    outer = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'show_assistant')
    names = ('offer_studio_results', 'open_studio_result')
    callbacks = [n for n in outer.body if isinstance(n, ast.FunctionDef) and n.name in names]
    source = '''def build(frame, service, submit_checked, post, report, review, buttons, library_current, cancel):
    alive, busy, busy_kind, studio_results = True, False, None, ()
    def stopped():
        return cancel.is_set() or not alive or not library_current()
    def change_busy(kind):
        nonlocal busy, busy_kind
        busy, busy_kind = kind is not None, kind
    def close():
        nonlocal alive
        alive = False
'''
    for node in callbacks:
        source += '\n'.join('    ' + line for line in ast.unparse(node).splitlines()) + '\n'
    source += '    return offer_studio_results, open_studio_result, close, lambda: busy\n'
    opened, messages, tasks, posts, reads = [], [], [], [], []
    plan = {'original_script': 'Привіт\r\nHello\fNext'}
    row = {'production_plan': plan, 'studio_defaults': {'voice': 'local:a', 'language': 'uk'}}
    result = SimpleNamespace(status='complete', id='job', completed=1, total=1, results=(row,))
    service = SimpleNamespace(value=result)
    def get(identity):
        reads.append(identity)
        return service.value
    service.get = get
    state = SimpleNamespace(current=True, focused=0, fail_admission=False,
                            modal_answer=1, selection=0, modal_hook=lambda: None)
    events, choices = [], []
    def picker(dialog, prompt, title, labels):
        choices.extend(labels)
        def show():
            events.append('show')
            state.modal_hook()
            return state.modal_answer
        return SimpleNamespace(ShowModal=show, GetSelection=lambda: state.selection,
                               Destroy=lambda: events.append('destroy'))
    wx = SimpleNamespace(ID_OK=1, SingleChoiceDialog=picker)
    def submit(action):
        if state.fail_admission:
            raise RuntimeError('worker unavailable')
        future = Future()
        tasks.append((action, future))
        return future
    def run_worker():
        action, future = tasks.pop(0)
        try:
            value = action()
        except Exception as exc:
            future.set_exception(exc)
        else:
            future.set_result(value)
    audio = ModuleType('carr_library.audio.models')
    audio.ProductionPlan = SimpleNamespace(from_dict=lambda value: value)
    studio = ModuleType('carr_library.ui.audio_studio')
    studio.AudioStudioActions = lambda frame: frame.audio_studio_actions
    monkeypatch.setitem(sys.modules, audio.__name__, audio)
    monkeypatch.setitem(sys.modules, studio.__name__, studio)
    frame = SimpleNamespace(audio_studio_actions=SimpleNamespace(
        open_plan=lambda plan, **kw: opened.append((plan, kw))))
    def focus():
        events.append('focus')
        state.focused += 1
    review = SimpleNamespace(SetFocus=focus)
    buttons = {'studio': SimpleNamespace(Enable=lambda enabled: None)}
    env = {'__name__': 'carr_library.ui.assistant_dialog', '__package__': 'carr_library.ui',
           'studio_result_snapshot': studio_results, 'current_studio_result': current_studio_result,
           'wx': wx, 'dialog': object(), '_': dialog_translator(frame, _UK)}
    exec(compile(source, str(path), 'exec'), env)
    cancel = threading.Event()
    offer, start, close, busy = env['build'](frame, service, submit, posts.append, messages.append,
        review, buttons, lambda: state.current, cancel)
    offer(result)
    return SimpleNamespace(**locals())


def test_open_waits_for_worker_and_keeps_exact_defaults(harness):
    h = harness
    h.start()
    assert h.busy() and not h.opened and not h.reads
    h.run_worker()
    assert h.reads == ['job', 'job'] and not h.opened
    h.posts.pop(0)()
    assert not h.busy() and h.opened == [(h.plan, {'studio_defaults': h.row['studio_defaults']})]
    assert h.state.focused == 1


@pytest.mark.parametrize('when', ['before-read', 'after-read', 'library', 'closed', 'changed-selection', 'changed-checkpoint'])
def test_stale_or_cancelled_callbacks_do_not_open(harness, when):
    h = harness
    h.start()
    if when == 'before-read':
        h.cancel.set()
    if when == 'changed-checkpoint':
        h.service.value = SimpleNamespace(status='attention', id='job', completed=1, total=1, results=(h.row,))
    h.run_worker()
    if when == 'after-read':
        h.cancel.set()
    elif when == 'library':
        h.state.current = False
    elif when == 'closed':
        h.close()
    elif when == 'changed-selection':
        h.offer(h.result)
    h.posts.pop(0)()
    assert not h.opened
    if when != 'closed':
        assert not h.busy() and h.messages


def test_checkpoint_changes_after_first_worker_read(harness):
    h = harness

    def get(identity):
        value = h.get(identity)
        if len(h.reads) == 1:
            h.service.value = SimpleNamespace(status='attention', id='job',
                completed=1, total=1, results=(h.row,))
        return value

    h.service.get = get
    h.start()
    h.run_worker()
    h.posts.pop(0)()
    assert h.reads == ['job', 'job']
    assert not h.opened and not h.busy() and h.messages


def test_stop_during_final_recheck_is_refused_by_ui(harness):
    h = harness

    def get(identity):
        value = h.get(identity)
        if len(h.reads) == 2:
            h.cancel.set()
        return value

    h.service.get = get
    h.start()
    h.run_worker()
    h.posts.pop(0)()
    assert h.cancel.is_set() and h.reads == ['job', 'job']
    assert not h.opened and not h.busy() and h.messages


def test_worker_admission_failure_does_not_open(harness):
    h = harness
    h.state.fail_admission = True
    h.start()
    assert not h.opened and not h.busy() and not h.tasks and h.messages


def offer_two(h):
    second = {'production_plan': {'original_script': 'Second'},
              'studio_defaults': {'voice': 'local:b', 'language': 'en'}}
    value = SimpleNamespace(status='complete', id='job', completed=3, total=3,
                            results=(h.row, {'voices': []}, second))
    h.service.value = value
    h.offer(value)
    return second


def test_multiple_results_keep_original_step_index_and_selected_plan(harness):
    h = harness
    second = offer_two(h)
    h.state.selection = 1
    h.start()
    assert h.choices == ['Plan from result 1', 'Plan from result 3']
    h.run_worker()
    h.posts.pop(0)()
    assert h.opened == [(second['production_plan'], {'studio_defaults': second['studio_defaults']})]


def test_declining_picker_destroys_modal_before_focus_and_does_not_read(harness):
    h = harness
    offer_two(h)
    h.state.modal_answer = 0
    h.start()
    assert h.events == ['show', 'destroy', 'focus']
    assert not h.tasks and not h.reads and not h.opened


@pytest.mark.parametrize('change', ['library', 'selection', 'closed', 'invalid-index'])
def test_modal_reentrancy_never_dispatches_stale_selection(harness, change):
    h = harness
    offer_two(h)
    if change == 'library':
        h.state.modal_hook = lambda: setattr(h.state, 'current', False)
    elif change == 'selection':
        h.state.modal_hook = lambda: h.offer(h.result)
    elif change == 'closed':
        h.state.modal_hook = h.close
    else:
        h.state.selection = 99
    h.start()
    assert h.events[:2] == ['show', 'destroy']
    assert not h.tasks and not h.reads and not h.opened


def test_legacy_plan_does_not_pass_new_optional_defaults(harness):
    h = harness
    h.row.pop('studio_defaults')
    h.offer(h.result)
    h.start()
    h.run_worker()
    h.posts.pop(0)()
    assert h.opened == [(h.plan, {})]
