"""Reader keyboard presentation and dispatch lifetime (synthetic wx boundary)."""
from itertools import count
import sys
from types import SimpleNamespace as NS
from weakref import WeakSet

import pytest
from carr_library.ui import reading_shortcuts as subject


class Button:
    def __init__(self, name):
        self.name = self.label = name
        self.query = lambda: True

    def GetName(self): return self.name
    def SetName(self, value): self.name = value
    def SetLabel(self, value): self.label = value
    def IsEnabled(self): return self.query()


class Window:
    def __init__(self):
        self.events = {}
        self.attempted = []
        self.fail_id = None

    def Bind(self, event, callback, *, id): self.events[id] = callback
    def Unbind(self, event, *, id):
        self.attempted.append(id)
        if id == self.fail_id:
            raise RuntimeError('deleted native binding')
        self.events.pop(id, None)
    def SetAcceleratorTable(self, table): self.table = table


@pytest.fixture
def make(monkeypatch):
    identifiers = count(100)
    monkeypatch.setitem(sys.modules, 'wx', NS(NewIdRef=lambda: next(identifiers),
        EVT_MENU=object(), AcceleratorTable=tuple))
    monkeypatch.setattr(subject, 'accelerator_tuple', lambda shortcut, ident: (shortcut, ident))

    def factory(language='en'):
        specs = (NS(command_id='reader.next', label='Next source location'),
                 NS(command_id='reader.goto', label='Go to reading position'),
                 NS(command_id='reader.where', label='Where am I?'),
                 NS(command_id='reader.future', label='Future command'))
        bindings = {'reader.next': 'Ctrl+PageDown', 'reader.goto': 'Ctrl+G',
                    'reader.where': '', 'reader.future': 'F8'}
        calls = []
        reader = NS(closed=False, busy=False, dialog=Window(), command_buttons={})
        for spec in specs:
            key = spec.command_id
            name = spec.label + ('...' if key == 'reader.goto' else '')
            reader.command_buttons[key] = (Button(name), lambda event, key=key: calls.append(key))
        manager = NS(store=object(), frame=NS(ui_language=language),
            registry=NS(commands=lambda context: specs), shortcut=bindings.__getitem__,
            _adapters=WeakSet())
        adapter = subject.ReaderKeyboardAdapter(reader, manager)
        return NS(reader=reader, manager=manager, adapter=adapter, calls=calls, bindings=bindings)
    return factory


def button(case, key='reader.next'):
    return case.reader.command_buttons[key][0]


@pytest.mark.parametrize('language, expected', [('en', 'Next source location'),
    ('uk', 'Наступна позиція джерела'), ('unknown', 'Next source location')])
def test_name_and_guide_match_locale(make, language, expected):
    case = make(language)
    assert button(case).name == expected
    assert button(case).label == expected + ' (Ctrl+PageDown)'
    assert 'Ctrl+PageDown: ' + expected + '.' in case.adapter.guide()


@pytest.mark.parametrize('language, expected', [('en', 'Not assigned: Where am I?'),
    ('uk', 'Не призначено: Де я?')])
def test_unassigned_guide_is_localized(make, language, expected):
    case = make(language)
    assert expected in case.adapter.guide()
    assert button(case, 'reader.where').label == button(case, 'reader.where').name


def test_english_roundtrip_and_remap_preserve_original_name(make):
    case = make()
    assert button(case, 'reader.goto').name == 'Go to reading position...'
    case.manager.frame.ui_language = 'uk'
    case.bindings['reader.goto'] = 'Ctrl+Shift+G'
    case.adapter.refresh()
    assert button(case, 'reader.goto').name == 'Перейти до позиції читання...'
    assert button(case, 'reader.goto').label.endswith(' (Ctrl+Shift+G)')
    case.manager.frame.ui_language = 'en'
    case.adapter.refresh()
    assert button(case, 'reader.goto').name == 'Go to reading position...'
    assert button(case, 'reader.goto').label == 'Go to reading position... (Ctrl+Shift+G)'
    assert 'Ctrl+Shift+G' in case.adapter.guide()
    assert 'Ctrl+G:' not in case.adapter.guide()


def test_unknown_command_keeps_original_name(make):
    case = make('uk')
    assert button(case, 'reader.future').name == 'Future command'
    assert 'F8: Future command.' in case.adapter.guide()


def test_removing_shortcut_keeps_uk_name(make):
    case = make('uk')
    case.bindings['reader.next'] = ''
    case.adapter.refresh()
    assert button(case).name == button(case).label == 'Наступна позиція джерела'
    assert 'Не призначено: Наступна позиція джерела.' in case.adapter.guide()
    assert all(key != 'Ctrl+PageDown' for key, _ in case.reader.dialog.table)


@pytest.mark.parametrize('change', ['busy', 'closed', 'disposed', 'removed', 'replaced'])
def test_availability_rechecks_exact_pair_after_native_query(make, change):
    case = make()
    def query():
        if change in ('busy', 'closed'):
            setattr(case.reader, change, True)
        elif change == 'disposed':
            case.adapter.close()
        elif change == 'removed':
            del case.reader.command_buttons['reader.next']
        else:
            case.reader.command_buttons['reader.next'] = (Button('Different'),
                lambda event: case.calls.append('wrong'))
        return True
    button(case).query = query
    assert case.adapter.invoke('reader.next') is False
    assert case.calls == []


@pytest.mark.parametrize('change', ['disabled', 'destroyed', 'normal'])
def test_ordinary_dispatch_contract(make, change):
    case = make()
    if change == 'disabled':
        button(case).query = lambda: False
    elif change == 'destroyed':
        def fail(): raise RuntimeError('deleted')
        button(case).query = fail
    assert case.adapter.invoke('reader.next') is (change == 'normal')
    assert case.calls == (['reader.next'] if change == 'normal' else [])


@pytest.mark.parametrize('method, target', [('commands', 'show_command_launcher'),
    ('settings', 'show_keyboard_settings')])
def test_disposed_adapter_cannot_reopen_modal(make, monkeypatch, method, target):
    case = make()
    case.adapter.close()
    monkeypatch.setattr(subject, target, lambda *args, **kwargs: case.calls.append('opened'))
    getattr(case.adapter, method)()
    assert case.calls == []


def test_close_continues_after_native_unbind_failure(make):
    case = make()
    window = case.reader.dialog
    ids = list(window.events)
    pending = tuple(window.events.values())
    window.fail_id = ids[0]
    case.adapter.close()
    assert window.attempted == ids
    assert list(window.events) == [ids[0]]
    assert case.adapter not in case.manager._adapters
    assert all(callback(None) is False for callback in pending)
    case.adapter.close()
    assert window.attempted == ids
