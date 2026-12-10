"""Qualification-only Windows native keyboard route for the received role stem choice.

The fixture places the cursor in a synthetic script. F6, Tab, selection,
cancel, save and close use OS keyboard simulation, never command dispatch.
This is not physical keyboard, UIA/MSAA, NVDA speech or signal acceptance.
"""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

from windows_audio_effects_smoke import verify_implementation_origin


def run(language):
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    import wx
    import carr_library
    from carr_library.audio.models import digest
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.studio_labels import studio_text

    assert wx.Platform == '__WXMSW__'
    checks, actions, failures, timers = [], [], [], []
    state = {'complete': False, 'active': True}
    tr = lambda message, **values: studio_text(language, message, **values)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    def dismiss():
        for window in reversed(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failures.append(traceback.format_exc())
            dismiss()
            return False

    gui = ProbeApp(False)
    frame = wx.Frame(None, title='Synthetic role-stem keyboard fixture')
    frame.ui_language = language
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    simulator = wx.UIActionSimulator()
    foreground = ctypes.windll.user32.GetForegroundWindow
    foreground.restype = ctypes.c_void_p

    def owned(dialog):
        focus = wx.Window.FindFocus()
        return (focus is not None and wx.GetTopLevelParent(focus) == dialog
                and foreground() == dialog.GetHandle())

    def focused(control):
        focus = wx.Window.FindFocus()
        while focus is not None:
            if focus == control:
                return True
            focus = focus.GetParent()
        return False

    def focus_name():
        focus = wx.Window.FindFocus()
        return None if focus is None else focus.GetName()

    def key(dialog, code, modifiers=wx.MOD_NONE):
        assert owned(dialog), 'Refuse input outside the owned foreground dialog.'
        assert simulator.Char(code, modifiers), 'Windows refused keyboard input.'
        actions.append({'key': code, 'modifiers': modifiers, 'before': focus_name()})

    def wait(predicate, label, timeout=8):
        yield predicate, label, timeout

    def seek(dialog, target, label, limit=80):
        for _ in range(limit):
            if focused(target) and owned(dialog):
                check(label, True)
                return
            prior = wx.Window.FindFocus()
            key(dialog, wx.WXK_TAB)
            yield from wait(lambda: owned(dialog) and wx.Window.FindFocus() != prior,
                            'Tab changes owned native focus')
            actions[-1]['after'] = focus_name()
        raise AssertionError('Tab traversal did not reach: ' + label)

    def descendants(window):
        pending, result = list(window.GetChildren()), []
        while pending:
            child = pending.pop()
            result.append(child)
            if len(result) > 512:
                raise AssertionError('Unexpected control inventory.')
            pending.extend(child.GetChildren())
        return result

    source = ('[role Ірина pan=left voice=sapi5:default]\n[role Guest pan=right]\n'
              'Ірина: Точний текст.\nGuest: Same words.')
    try:
        with TemporaryDirectory(prefix='res13-role-keys-') as folder:
            root = Path(folder) / 'library'
            root.mkdir()
            controller = StudioController(private_root=root)
            controller.new(source, input_kind='script')
            studio = AudioStudioDialog(frame, controller)
            name = ('Role stem channels at script cursor...' if language == 'en' else
                    'Канали доріжки ролі в позиції курсора сценарію...')
            buttons = [item for item in descendants(studio.dialog)
                       if isinstance(item, wx.Button) and item.GetName() == name]
            check('one exact localized role-stem button', len(buttons) == 1
                  and buttons[0].GetLabel() == name)
            button = buttons[0]

            def modals():
                return [window for window in wx.GetTopLevelWindows()
                        if isinstance(window, wx.Dialog) and window.IsModal()
                        and window.GetParent() is studio.dialog]

            def choose(cancel=False):
                current = next(role for role in controller.plan().roles if role.name == 'Ірина')
                modes = {'mono': ('Mono: one channel' if language == 'en' else 'Моно: один канал'),
                         'stereo': ('Stereo: two channels' if language == 'en' else 'Стерео: два канали')}
                other = 'stereo' if current.stem_layout == 'mono' else 'mono'
                # This is explicit fixture setup, not claimed keyboard navigation.
                studio.notebook.SetSelection(0)
                studio.script.SetInsertionPoint(controller.script.index('Ірина:') + 2)
                studio.script.SetFocus()
                yield from wait(lambda: owned(studio.dialog) and focused(studio.script),
                                'owned script cursor fixture')
                key(studio.dialog, wx.WXK_F6)
                yield from wait(lambda: owned(studio.dialog) and studio.notebook.GetSelection() == 2,
                                'F6 opens Production page')
                yield from seek(studio.dialog, button, 'Tab reaches exact named role-stem action')
                key(studio.dialog, wx.WXK_SPACE)
                yield from wait(lambda: len(modals()) == 1 and owned(modals()[0]),
                                'Space opens one owned modal')
                dialog = modals()[0]
                title = 'Channels for this role stem' if language == 'en' else 'Канали окремої доріжки ролі'
                check('exact localized choice title', isinstance(dialog, wx.SingleChoiceDialog)
                      and dialog.GetName() == title)
                lists = [item for item in descendants(dialog) if isinstance(item, wx.ListBox)]
                check('exact current and alternate native choices', len(lists) == 1
                      and tuple(lists[0].GetStrings()) == (modes[current.stem_layout], modes[other]))
                choice = lists[0]
                yield from seek(dialog, choice, 'Tab reaches the choice list', limit=12)
                key(dialog, wx.WXK_HOME)
                yield from wait(lambda: choice.GetSelection() == 0, 'Home selects current stem')
                key(dialog, wx.WXK_DOWN)
                yield from wait(lambda: choice.GetSelection() == 1, 'Down selects alternate stem')
                if cancel:
                    key(dialog, wx.WXK_ESCAPE)
                    yield from wait(lambda: not modals() and owned(studio.dialog) and focused(button),
                                    'Escape cancels and restores exact originating focus')
                else:
                    ok = dialog.FindWindow(wx.ID_OK)
                    check('enabled native OK action', isinstance(ok, wx.Button) and ok.IsEnabled())
                    yield from seek(dialog, ok, 'Tab reaches native OK', limit=12)
                    key(dialog, wx.WXK_SPACE)
                    expected = tr('Stem for {role} set to {mode}. Press Ctrl+S to save.',
                                  role='Ірина', mode=modes[other])
                    yield from wait(lambda: not modals() and owned(studio.dialog)
                                    and focused(studio.status) and studio.status.GetValue() == expected,
                                    'confirmation restores focus to exact localized status')

            def sequence():
                yield from wait(lambda: not studio.busy and owned(studio.dialog),
                                'Studio voice discovery settled', timeout=30)
                before = controller.script
                yield from choose(cancel=True)
                check('cancel preserves exact source and script', controller.script == before
                      and controller.draft.source_text == source)
                initial = controller.plan()
                for layout in ('mono', 'stereo'):
                    yield from choose()
                    plan = controller.plan()
                    role = next(item for item in plan.roles if item.name == 'Ірина')
                    check('only the selected role stem changes', role.stem_layout == layout
                          and role.pan == -1 and plan.scenes == initial.scenes
                          and next(item for item in plan.roles if item.name == 'Guest') ==
                              next(item for item in initial.roles if item.name == 'Guest')
                          and controller.draft.source_text == source)
                    key(studio.dialog, ord('S'), wx.MOD_CONTROL)
                    yield from wait(lambda: controller.project_path is not None
                                    and controller.project_path.is_file() and not controller.dirty,
                                    'Ctrl+S saves exact project durably')
                    child = """import hashlib, json, sys
from pathlib import Path
import carr_library
from carr_library.audio.models import digest
from carr_library.ui.audio_studio import StudioController
assert Path(carr_library.__file__).resolve().parent == Path(sys.argv[5]).resolve()
controller = StudioController(private_root=Path(sys.argv[1]))
controller.open(Path(sys.argv[2]))
assert hashlib.sha256(controller.draft.source_text.encode('utf-8')).hexdigest() == sys.argv[3]
assert digest(controller.plan().to_dict()) == sys.argv[4] and not controller.dirty
print(json.dumps({'status': 'PASS', 'layout': next(r.stem_layout for r in controller.plan().roles if r.name == 'Ірина')}))
"""
                    result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', child,
                        str(controller.private_root), str(controller.project_path),
                        hashlib.sha256(source.encode('utf-8')).hexdigest(), digest(plan.to_dict()),
                        str(Path(carr_library.__file__).resolve().parent)], check=False,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        encoding='utf-8', timeout=15)
                    if result.returncode:
                        print(result.stderr[-4000:], flush=True)
                    check('fresh process reopens exact source and chosen layout',
                          result.returncode == 0 and json.loads(result.stdout) ==
                          {'status': 'PASS', 'layout': layout})
                check('all imported application modules are from exact checkout',
                      verify_implementation_origin(source=True))
                key(studio.dialog, wx.WXK_ESCAPE)
                state['complete'] = True

            gen, current, deadline = sequence(), None, 0
            overall = monotonic() + 120
            def poll():
                nonlocal current, deadline
                if not state['active']:
                    return
                try:
                    if monotonic() > overall:
                        raise TimeoutError('Overall native role keyboard deadline.')
                    if current is None:
                        current = next(gen)
                        deadline = monotonic() + current[2]
                    if current[0]():
                        check(current[1], True)
                        current = None
                    elif monotonic() >= deadline:
                        raise TimeoutError(current[1] + '; current focus: ' + str(focus_name()))
                except StopIteration:
                    return
                except BaseException:
                    failures.append(traceback.format_exc())
                    dismiss()
                    return
                timers.append(wx.CallLater(40, poll))
            timers.append(wx.CallLater(40, poll))
            studio.show()
            check('ordinary Escape closes completed Studio', state['complete'] and studio.closed and not failures)
    except BaseException:
        failures.append(traceback.format_exc())
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()
        dismiss()
        frame.Destroy()
        gui.Yield()
    print(json.dumps({'status': 'FAIL' if failures else 'PASS', 'language': language,
                      'checks': checks, 'keyboard_events': actions, 'errors': failures,
                      'physical_keyboard': 'NOT_RUN', 'uia_msaa': 'NOT_RUN',
                      'nvda': 'NOT_RUN', 'signal_rendering': 'NOT_RUN'}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.language))
