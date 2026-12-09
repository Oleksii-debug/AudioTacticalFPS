"""Component tests: actual launcher source with synthetic wx controls, not NVDA."""
import ast
import os
from pathlib import Path
import sys
from types import SimpleNamespace as NS

import pytest


class Control:
    def __init__(self, *args, **kwargs):
        self.handlers = {}
        self.index = -1
        self.value = ''
        self.items = []
        self.enabled = True
        self.focused = False

    def SetName(self, value): self.name = value
    def SetFocus(self): self.focused = True
    def Bind(self, event, handler): self.handlers[event] = handler
    def GetValue(self): return self.value
    def ChangeValue(self, value): self.value = value
    def GetSelection(self): return self.index
    def SetSelection(self, index): self.index = index
    def Set(self, items): self.items, self.index = list(items), -1
    def Enable(self, value): self.enabled = bool(value)
    def Add(self, *args): pass
    def SetSizer(self, *args): pass
    def SetEscapeId(self, *args): pass
    def SetMinSize(self, size): self.min_size = size


@pytest.fixture
def run_launcher(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    path = Path(os.environ.get('RES13_LAUNCHER_SOURCE', str(root / 'src/carr_library/ui/keyboard_settings.py')))
    tree = ast.parse(path.read_text(encoding='utf-8'))
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in {'show_command_launcher', '_selection_index', '_launcher_selection_state'}]
    env = dict(interface_language=lambda manager: manager.language,
               dialog_text=lambda language, text: text,
               command_label=lambda language, cmd: cmd.labels[language],
               matches_command=lambda language, cmd, shortcut, query:
                   query in (cmd.labels[language] + ' ' + cmd.command_id + ' ' + shortcut).casefold())
    exec(compile(ast.Module(body=funcs, type_ignores=[]), str(path), 'exec'), env)

    def run(action, *, language='en', states=None, ids=('alpha', 'beta', 'gamma')):
        state = NS(destroyed=False, modal=False, accepted=False, calls=[], queries=[])
        state.states = dict.fromkeys(ids, True) if states is None else dict(states)
        state.focus = Control()
        widgets = {}
        wx = NS(VERTICAL=1, HORIZONTAL=2, ALL=4, EXPAND=8, ALIGN_RIGHT=16, TE_READONLY=32, TE_MULTILINE=64,
                ID_OK=1, ID_CANCEL=2, EVT_TEXT='text', EVT_LISTBOX='select',
                EVT_LISTBOX_DCLICK='double', EVT_BUTTON='button',
                Window=NS(FindFocus=lambda: state.focus), BoxSizer=Control, StaticText=Control)

        class Dialog(Control):
            def ShowModal(self):
                state.modal = True
                action(state, widgets)
                state.modal = False
                return wx.ID_OK if state.accepted else wx.ID_CANCEL
            def EndModal(self, value): state.accepted = value == wx.ID_OK
            def Destroy(self): state.destroyed = True

        def text_control(*args, **kwargs):
            obj = Control()
            widgets['status' if 'style' in kwargs else 'search'] = obj
            return obj
        def list_control(*args):
            widgets['results'] = Control()
            return widgets['results']
        def button(parent, identifier, label):
            obj = Control()
            if identifier == wx.ID_OK: widgets['run'] = obj
            return obj
        wx.Dialog, wx.TextCtrl, wx.ListBox, wx.Button = Dialog, text_control, list_control, button
        monkeypatch.setitem(sys.modules, 'wx', wx)
        commands = [NS(command_id=key, labels={'en': 'command ' + key, 'uk': 'команда ' + key}) for key in ids]
        state.commands = commands
        def available(key):
            state.queries.append((key, state.modal, state.destroyed))
            return not state.modal and state.states.get(key, False)
        def invoke(key):
            state.calls.append((key, state.destroyed, state.focus.focused))
            return True
        manager = NS(language=language, registry=NS(commands=lambda context: state.commands),
                     shortcut=lambda key: 'Ctrl+' + key[0].upper(), invoke=invoke, available=available)
        result = env['show_command_launcher'](None, manager, invoke=invoke, available=available)
        return result, state
    return run


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('index', [-1, -2, 3, 10**20, None, False, True, 0.0, 1.0, '0', [], {}])
@pytest.mark.parametrize('event', ['button', 'double'])
def test_invalid_selection_never_dispatches(run_launcher, language, index, event):
    def action(state, widgets):
        widgets['results'].index = index
        widgets['results'].handlers['select']()
        assert not widgets['run'].enabled
        target = widgets['run'] if event == 'button' else widgets['results']
        target.handlers[event]()
        assert not state.accepted
    result, state = run_launcher(action, language=language)
    assert result is False and not state.calls and state.destroyed


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('selected', [0, 1, 2])
@pytest.mark.parametrize('query', ['', '  ', 'COMMAND', 'команда', 'Ctrl+', 'a'])
@pytest.mark.parametrize('reverse', [False, True])
def test_rebuild_preserves_matching_command(run_launcher, language, selected, query, reverse):
    # Only use a language-specific word in the matching locale.
    if query == 'COMMAND' and language == 'uk': query = 'команда'
    if query == 'команда' and language == 'en': query = 'command'
    def action(state, widgets):
        results = widgets['results']
        results.SetSelection(selected)
        expected = state.commands[selected].command_id
        if reverse: state.commands.reverse()
        widgets['search'].value = query
        widgets['search'].handlers['text']()
        assert expected in results.items[results.index]
        widgets['run'].handlers['button']()
    result, state = run_launcher(action, language=language)
    assert result is True and state.calls == [(("alpha", "beta", "gamma")[selected], True, True)]


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('key', ['alpha', 'beta', 'gamma'])
@pytest.mark.parametrize('event', ['button', 'double'])
@pytest.mark.parametrize('transition', ['disabled', 'removed', 'still-enabled'])
def test_recheck_live_availability_after_modal(run_launcher, language, key, event, transition):
    def action(state, widgets):
        widgets['results'].SetSelection(('alpha', 'beta', 'gamma').index(key))
        target = widgets['run'] if event == 'button' else widgets['results']
        target.handlers[event]()
        assert state.accepted
        if transition == 'disabled': state.states[key] = False
        if transition == 'removed': state.states.pop(key)
    result, state = run_launcher(action, language=language)
    if transition == 'still-enabled':
        assert result is True and state.calls == [(key, True, True)]
    else:
        assert result is False and not state.calls
    assert state.queries[-1] == (key, False, True)


@pytest.mark.parametrize('language', ['uk', 'en'])
@pytest.mark.parametrize('query', ['unmatched', '🦊', 'xyz'])
@pytest.mark.parametrize('event', ['button', 'double'])
def test_empty_search_cannot_dispatch(run_launcher, language, query, event):
    def action(state, widgets):
        widgets['search'].value = query
        widgets['search'].handlers['text']()
        assert widgets['results'].items == [] and not widgets['run'].enabled
        target = widgets['run'] if event == 'button' else widgets['results']
        target.handlers[event]()
    result, state = run_launcher(action, language=language)
    assert result is False and state.calls == [] and state.focus.focused


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_launcher_status_distinguishes_selection_states(run_launcher, language):
    def action(state, widgets):
        results, run, status = widgets['results'], widgets['run'], widgets['status']
        assert status.min_size == (-1, 55)
        assert status.value == 'This command is unavailable in the current view.'
        assert not run.enabled
        run.handlers['button']()
        assert not state.accepted
        results.SetSelection(-1)
        results.handlers['select']()
        assert status.value == 'Choose a command first.' and not run.enabled
        results.SetSelection(1)
        results.handlers['select']()
        assert status.value == 'Ready to run.' and run.enabled
        widgets['search'].value = 'unmatched'
        widgets['search'].handlers['text']()
        assert status.value == 'No matching commands.' and not run.enabled
    result, state = run_launcher(action, language=language,
                                 states={'alpha': False, 'beta': True, 'gamma': True})
    assert result is False and not state.calls and state.destroyed
    assert state.queries == [(key, False, False) for key in ('alpha', 'beta', 'gamma')]


@pytest.mark.parametrize('language', ['uk', 'en'])
def test_launcher_queued_events_cannot_replace_settled_choice(run_launcher, language):
    def action(state, widgets):
        results = widgets['results']
        results.SetSelection(1)
        widgets['run'].handlers['button']()
        assert state.accepted
        results.SetSelection(2)
        results.handlers['double']()
        widgets['search'].value = 'unmatched'
        widgets['search'].handlers['text']()
        results.handlers['select']()
    result, state = run_launcher(action, language=language)
    assert result is True and state.calls == [('beta', True, True)]
