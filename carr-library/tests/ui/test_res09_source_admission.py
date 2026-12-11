"""Exercise translation source-picker callback and cursor admission without wx."""
import ast
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from carr_library.ui.studio_dialog_language import dialog_translator


@pytest.fixture
def picker():
    path = Path(os.environ.get('RES09_SOURCE_PICKER', str(Path(__file__).resolve().parents[2] / 'src/carr_library/ui/translation_sources.py')))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'TranslationSourcesDialog')
    cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in {'guard', 'work', 'load', 'previous', 'next'}]
    namespace = {'Event': Event}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), 'exec'), namespace)
    view = namespace['TranslationSourcesDialog']()
    view.t = dialog_translator(None, {})
    view.library = Mock()
    view.scope = ('workspace', None)
    view.workspace = 'workspace'
    view.frame = SimpleNamespace(library=view.library, active=view.scope, cancel_event=Event())
    view.cancel = Event()
    view.alive, view.busy = True, False
    view.enable, view.say = Mock(), Mock()
    view.filter = Mock()
    view.filter.GetValue.return_value = 'Original'
    view.books = Mock()
    view.query_value = 'Original'
    view.rows, view.history, view.after, view.has_next = (), [], None, False
    captured = []
    def start(label, operation, **callbacks):
        captured.append((operation, callbacks))
        return True
    view.frame.run_job = Mock(side_effect=start)
    return view, captured


@pytest.mark.parametrize('first,second', [('done','done'), ('done','failed'), ('failed','done'), ('failed','failed')])
def test_terminal_callback_settles_once(picker, first, second):
    view, jobs = picker
    done = Mock()
    assert view.work('capture', Mock(), done)
    view.say.assert_called_once_with('capture…')
    callbacks = jobs[0][1]
    callbacks[first]('first')
    callbacks[second]('late')
    if first == 'done':
        done.assert_called_once_with('first')
        assert view.say.call_args_list == [call('capture…')]
    else:
        done.assert_not_called()
        assert view.say.call_args_list == [call('capture…'), call('first')]
    assert view.enable.call_count == 2
    assert not view.busy


@pytest.mark.parametrize('late', ['done','failed'])
def test_old_callback_does_not_release_next_selection(picker, late):
    view, jobs = picker
    first, second = Mock(), Mock()
    assert view.work('first', Mock(), first)
    jobs[0][1]['done']('first')
    assert view.work('second', Mock(), second)
    jobs[0][1][late]('late')
    assert view.busy
    first.assert_called_once_with('first')
    second.assert_not_called()
    # Both admissions announce their phase; an obsolete callback must not
    # replace the second operation's live status or report a stale failure.
    assert view.say.call_args_list == [call('first…'), call('second…')]


@pytest.mark.parametrize('reason', ['closed','cancel','shared-cancel','changed-library','settled','declined','exception'])
def test_deferred_worker_revalidates_authority(picker, reason):
    view, jobs = picker
    action, done = Mock(), Mock()
    if reason in ('declined','exception'):
        start = view.frame.run_job.side_effect
        def reject(*args, **kwargs):
            start(*args, **kwargs)
            if reason == 'exception':
                raise OSError('submission failed')
            return False
        view.frame.run_job.side_effect = reject
        assert view.work('capture', action, done) is False
    else:
        assert view.work('capture', action, done)
    if reason == 'closed': view.alive = False
    elif reason == 'cancel': view.cancel.set()
    elif reason == 'shared-cancel': view.frame.cancel_event.set()
    elif reason == 'changed-library': view.frame.library = object()
    elif reason == 'settled': jobs[0][1]['done']('first')
    with pytest.raises((InterruptedError, ValueError)):
        jobs[0][0]()
    action.assert_not_called()


@pytest.mark.parametrize('reason', ['cancel','shared-cancel','changed-library','closed'])
def test_worker_rechecks_before_return(picker, reason):
    view, jobs = picker
    def action():
        if reason == 'cancel': view.cancel.set()
        elif reason == 'shared-cancel': view.frame.cancel_event.set()
        elif reason == 'changed-library': view.frame.active = ('other', None)
        else: view.alive = False
        return 'stale source'
    done = Mock()
    assert view.work('capture', action, done)
    with pytest.raises((InterruptedError, ValueError)):
        jobs[0][0]()
    done.assert_not_called()


def test_previous_to_first_page_rejects_changed_filter(picker):
    view, jobs = picker
    view.history = [None]
    view.after = 'previous-last-id'
    view.filter.GetValue.return_value = 'Changed'
    view.previous()
    assert not jobs
    assert view.history == [None]
    assert 'changed title filter' in str(view.say.call_args.args[0])


def test_normal_worker_and_callback(picker):
    view, jobs = picker
    done = Mock()
    assert view.work('capture', lambda:'source', done)
    worker, callbacks = jobs[0]
    callbacks['done'](worker())
    done.assert_called_once_with('source')
    assert not view.busy


def test_fresh_search_can_change_filter(picker):
    view, jobs = picker
    view.filter.GetValue.return_value = 'Changed'
    view.library.browse.return_value = []
    view.load(None, [])
    worker, callbacks = jobs[0]
    callbacks['done'](worker())
    view.library.browse.assert_called_once_with('workspace', after=None, title='Changed', limit=51)
    assert view.query_value == 'Changed' and not view.history


def test_previous_to_first_page_with_same_filter(picker):
    view, jobs = picker
    view.history = [None]
    view.library.browse.return_value = []
    view.previous()
    worker, callbacks = jobs[0]
    callbacks['done'](worker())
    assert view.after is None and not view.history
    assert view.query_value == 'Original'
