"""Source regressions for a native failure; these are not Windows key evidence."""
import ast
from collections import deque
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from carr_library.ui.search_labels import search_accessible_name, search_caption


ROOT = Path(__file__).resolve().parents[2]


def parsed(path):
    return ast.parse((ROOT / path).read_text(encoding='utf-8'))


@pytest.mark.parametrize('language,expected', [
    ('en', 'Build advanced query'), ('uk', 'Створити розширений запит'),
])
def test_search_builder_keeps_name_tab_handler_and_shortcut_without_stealing_academic_alt_a(language, expected):
    tree = parsed('src/carr_library/ui/desktop_app.py')
    panel = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                 and node.name == 'DesktopSearchPanel')
    constructor = next(node for node in panel.body if isinstance(node, ast.FunctionDef)
                       and node.name == '__init__')
    # Execute the real button construction, binding and Tab-order statements.
    # The rest of the window is irrelevant to the conflicting native mnemonic.
    statements = [node for node in constructor.body if any(
        isinstance(child, ast.Attribute) and child.attr == 'advanced_builder'
        for child in ast.walk(node))]
    button = Mock()
    owner = NS(query=object(), retrieval=Mock(), on_build_query=object(), GetSizer=Mock())
    native = NS(Button=Mock(return_value=button), EVT_BUTTON=object(), ALL=4)
    environment = dict(self=owner, wx=native,
        caption=lambda message: search_caption(message, language),
        search_accessible_name=search_accessible_name)
    exec(compile(ast.Module(body=statements, type_ignores=[]), '<actual builder initialization>', 'exec'), environment)
    label = native.Button.call_args.kwargs['label']
    # In both locales the old caption bound Alt+A, which belongs to Academic.
    assert '&a' not in label.casefold()
    assert label == expected
    button.SetName.assert_called_once_with(expected)
    button.Bind.assert_called_once_with(native.EVT_BUTTON, owner.on_build_query)
    button.MoveAfterInTabOrder.assert_called_once_with(owner.query)
    owner.retrieval.MoveAfterInTabOrder.assert_called_once_with(button)
    assert sum(isinstance(node, ast.Constant)
               and node.value == 'Build advanced query\tCtrl+Alt+Q'
               for node in ast.walk(tree)) == 1


@pytest.mark.parametrize('target_position', [0, 2])
def test_native_menu_observers_are_armed_before_reentrant_key_dispatch(target_position):
    tree = parsed('tests/ui/native_local_research_smoke.py')
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                 and node.name in {'invoke', 'await_menu', 'refresh_native_menu'}]
    assert len(functions) == 3
    queue, keys, accepted, entered = deque(), [], [], []
    menu_session, native_menus = {}, []
    identities = [-31944, -31943, -31942]
    native_ids = [identity & 0xffff for identity in identities]
    target = identities[target_position]
    menu = NS(GetMenuItems=lambda: [NS(GetId=lambda ident=ident: ident,
              IsSeparator=lambda: False, IsEnabled=lambda: True) for ident in identities])
    item = NS(GetItemLabelText=lambda: 'Answer...', GetId=lambda: target,
              GetMenu=lambda: menu, IsEnabled=lambda: True)
    frame = NS(GetHandle=lambda: 700, keyboard_commands=NS(bindings={'answer': NS(item=item)}),
               menu_bar=NS(GetMenuCount=lambda: 1, GetMenu=lambda index: menu,
                           GetMenuLabel=lambda index: '&Academic'))
    native = NS(ID_ANY=-1, ID_NONE=-3, ID_SEPARATOR=-2, MOD_ALT=1,
                WXK_HOME=300, WXK_DOWN=301, WXK_RETURN=13)
    question = object()
    native_state = dict(menu_bar=11, menu=12, in_menu=False, owner_hwnd=700,
        foreground_hwnd=700, menu_owner_hwnd=0, top_state=0,
        highlighted=[], traversable=native_ids)

    def snapshot(owner, top_index):
        assert owner == 700 and top_index == 0
        return dict(native_state)

    def check(name, condition):
        assert condition, name
        accepted.append(name)

    def wait_for(predicate, action, description):
        queue.append((predicate, action, description))

    def poll_once():
        predicate, action, description = queue.popleft()
        result = predicate()
        assert result, description
        action(result)

    def press(key, modifiers=0, *, owner):
        assert owner is frame
        # A native dispatch may deliver events and enter its nested loop before
        # returning. No observation scheduled after this call could progress it.
        assert queue, 'A native key was sent before arming its observation.'
        receipt = menu_session['receipt']
        keys.append((key, modifiers))
        if key == ord('A') and modifiers == native.MOD_ALT:
            native_state.update(in_menu=True, menu_owner_hwnd=700,
                top_state=0x80, highlighted=[native_ids[0]])
        elif key == native.WXK_HOME:
            native_state['highlighted'] = [native_ids[0]]
        elif key == native.WXK_DOWN:
            native_state['highlighted'] = [native_ids[
                native_ids.index(native_state['highlighted'][0]) + 1]]
        elif key == native.WXK_RETURN:
            assert receipt['highlighted'] == target
            native_state.update(in_menu=False, menu_owner_hwnd=0, top_state=0, highlighted=[])
        else:
            pytest.fail('Unexpected keyboard route')
        poll_once()

    environment = dict(frame=frame, research_answers=NS(COMMAND_ID='answer'),
        labels={'title': 'Answer'}, wx=native, menu_session=menu_session,
        menu_observer=NS(snapshot=snapshot),
        native_menus=native_menus, check=check, wait_for=wait_for, press=press,
        ready=lambda: True, owned_foreground=lambda owner: owner is frame,
        dialog=lambda *args: question if menu_session['receipt']['closed'] else None,
        question_dialog=entered.append)
    exec(compile(ast.Module(body=functions, type_ignores=[]), '<actual native menu route>', 'exec'), environment)
    environment['invoke']()
    poll_once()
    assert not queue
    assert keys == [(ord('A'), native.MOD_ALT), (native.WXK_HOME, 0)] + [
        (native.WXK_DOWN, 0)] * target_position + [(native.WXK_RETURN, 0)]
    assert entered == [question]
    assert menu_session['phase'] == 'done'
    assert native_menus[0]['opened'] and native_menus[0]['closed']
    assert native_menus[0]['selected'] == target
    assert 'Alt+A opened the actual Academic menu' in accepted
    assert 'native menu highlight identifies the exact research command' in accepted
    assert 'ordinary native research command handled' in accepted


def test_owned_research_job_titles_use_bilingual_progress_captions():
    from carr_library.ui.progress_labels import caption, progress_text
    tree = parsed('src/carr_library/ui/research_answers.py')
    titles = [node.args[0].value for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == 'run_job' and node.args
              and isinstance(node.args[0], ast.Constant)
              and isinstance(node.args[0].value, str)]
    expected = {
        'Preparing local research evidence': 'Підготовка доказів для локального дослідження',
        'Generating local research draft': 'Створення локальної дослідницької чернетки',
        'Saving generated research note': 'Збереження згенерованої дослідницької нотатки',
    }
    assert len(titles) == len(expected) and set(titles) == set(expected)
    for key, uk in expected.items():
        assert caption('en', key) == key
        assert caption('uk', key) == uk
        for state, uk_state in [('running', 'Робота триває'), ('complete', 'Завершено'),
                                ('failed', 'Помилка'), ('cancelled', 'Скасовано')]:
            raw = 'External {diagnostic} / Ω'
            receipt = NS(title=key, state=state, percent=None, completed=0, total=None,
                         unit='steps', phase='', message=raw, total_changed_reason='',
                         eta_seconds=None, text=key + ': ' + state + ': ' + raw)
            assert progress_text(receipt, 'en') == receipt.text
            assert progress_text(receipt, 'uk').startswith(uk + '; ' + uk_state + ';')
            assert raw in progress_text(receipt, 'uk')
            assert receipt.title == key and receipt.state == state
