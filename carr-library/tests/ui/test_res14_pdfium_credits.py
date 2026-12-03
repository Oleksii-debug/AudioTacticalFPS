"""Source tests for offline credits; no native wx or NVDA claims."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

UI = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
MODULE = runpy.run_path(str(UI / 'pdfium_credits.py'))


@pytest.mark.parametrize('language,title', [
    ('en', 'PDF renderer credits'),
    ('uk', 'Авторство компонентів PDF'),
    ('unknown', 'PDF renderer credits'),
    (None, 'PDF renderer credits'),
])
def test_credits_are_readable_offline_and_do_not_claim_clearance(language, title):
    actual_title, text = MODULE['pdfium_credits'](language)
    assert actual_title == title
    assert text.count('This software is based in part on the work of the FreeType Team.') == 1
    assert text.count('This software is based in part on the work of the Independent JPEG Group.') == 1
    assert 'pypdfium2' in text
    assert ('не є підтвердженням' if language == 'uk' else 'do not establish redistribution clearance') in text


@pytest.mark.parametrize('language', ['en', 'uk', None])
def test_current_interface_language_is_used_at_each_open(language):
    frame = SimpleNamespace() if language is None else SimpleNamespace(ui_language=language)
    calls = []
    MODULE['show_pdfium_credits'](frame, lambda *args: calls.append(args))
    assert calls == [(frame, *MODULE['pdfium_credits'](language or 'en'))]
    frame.ui_language = 'uk' if language != 'uk' else 'en'
    MODULE['show_pdfium_credits'](frame, lambda *args: calls.append(args))
    assert calls[-1] == (frame, *MODULE['pdfium_credits'](frame.ui_language))


@pytest.mark.parametrize('configured', [False, True])
@pytest.mark.parametrize('language', ['en', 'uk'])
def test_exact_help_installer_exposes_independent_credits(configured, language):
    """Execute the actual installer function against synthetic native wrappers."""
    import ast
    import builtins

    path = UI / 'trust_status.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
              and node.name == 'install_trust_actions')
    calls, registrations, bindings, items = [], [], {}, []

    def append(ident, caption):
        items.append(caption)
        return caption

    menu = SimpleNamespace(Append=append)
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabel=lambda index: '&Help',
                          GetMenu=lambda index: menu)
    frame = SimpleNamespace(GetMenuBar=lambda: bar, ui_language=language,
                            Bind=lambda event, callback, item: bindings.update({item: callback}))
    if configured:
        frame.trust_controller = SimpleNamespace(refresh=None)

    def unexpected(*args, **kwargs):
        pytest.fail('credits must not read trust status or construct a renewal host')

    def importer(name, globals=None, locals=None, fromlist=(), level=0):
        assert (name, tuple(fromlist), level) == ('desktop_app', ('show_text',), 1)
        return SimpleNamespace(show_text=lambda *args: calls.append(args))

    namespace = dict(__builtins__=dict(vars(builtins), __import__=importer),
                     wx=SimpleNamespace(ID_ANY=-1, EVT_MENU='menu'),
                     register_menu_command=lambda frame, spec, item: registrations.append((spec, item)),
                     CommandSpec=lambda *args: args, show_trust_status=unexpected,
                     IdleRenewalHost=unexpected, PDFIUM_CREDITS_CAPTION=MODULE['CAPTION'],
                     show_pdfium_credits=MODULE['show_pdfium_credits'])
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), namespace)
    install = namespace['install_trust_actions']
    install(frame)
    install(frame)
    assert items == ['License and signed updates', 'PDF renderer credits']
    assert registrations == [
        (('delivery.trust_status', 'License and signed updates', 'main', ''), items[0]),
        (('delivery.pdfium_credits', 'PDF renderer credits', 'main', ''), items[1]),
    ]
    bindings[items[1]](None)
    assert calls == [(frame, *MODULE['pdfium_credits'](language))]
