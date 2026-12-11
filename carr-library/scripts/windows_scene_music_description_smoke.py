"""Exercise the saved scene-description feature with actual Windows controls.

This source probe opens the production Studio button and named native editor,
then saves and reopens its project in another process. It uses synthetic text
and profile references only. It never invokes a music model or claims listening,
physical keyboard, screen-reader or installed-artifact acceptance.
"""
from argparse import ArgumentParser
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import traceback

from windows_audio_effects_smoke import verify_implementation_origin


def run_native(*, language):
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    import wx
    import carr_library
    from carr_library.audio.models import digest
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.live_reading import native_offset
    from carr_library.ui.studio_labels import studio_text

    checks, errors, timers = [], [], []
    state = {'complete': False, 'active': True}
    deadline = monotonic() + 65
    tr = lambda message, **values: studio_text(language, message, **values)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    def dismiss():
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            print(errors[-1], flush=True)
            dismiss()
            return False

    gui = ProbeApp(False)
    check('actual Windows wx controls', wx.Platform == '__WXMSW__')
    frame = wx.Frame(None, title='Synthetic scene music description controls')
    frame.ui_language = language
    gui.SetTopWindow(frame)
    frame.Show()

    def descendants(window):
        pending, result = list(window.GetChildren()), []
        while pending:
            child = pending.pop()
            result.append(child)
            if len(result) > 512:
                raise AssertionError('Unexpected Studio control inventory.')
            pending.extend(child.GetChildren())
        return result

    def press(button):
        check('enabled native button', isinstance(button, wx.Button) and button.IsEnabled())
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        check('actual native handler dispatch', button.GetEventHandler().ProcessEvent(event))

    source = ('# Arrival\r\n'
              '[music engine=ace-step model_manifest=profiles/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.json mood=calm gain=0.1]\r\n'
              'Narrator: Незмінна репліка. 🎵\r\n# Departure\r\n'
              '[music engine=musicgen model_manifest=profiles/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.json description="Keep this music." seed=19]\r\n'
              'Narrator: Other unchanged words.')
    first_description = 'Тихе піаніно відповідає флейті; "світанок" 🎵'
    second_description = 'Cello answers the first scene; quiet, without vocals.'
    try:
        with TemporaryDirectory(prefix='scene-music-description-probe-') as folder:
            private_root = Path(folder) / 'library'
            private_root.mkdir()
            controller = StudioController(private_root=private_root)
            controller.new(source, input_kind='script')
            studio = AudioStudioDialog(frame, controller)

            def named_button(label):
                found = [item for item in descendants(studio.dialog)
                         if isinstance(item, wx.Button) and item.GetName() == tr(label)]
                check('one named Studio action ' + label,
                      len(found) == 1 and found[0].GetLabel() == tr(label))
                return found[0]

            button = named_button('Scene music description at script cursor...')

            def drive_description(scene_index, description, *, cancel=False):
                current = controller.plan().scenes[scene_index]
                choice_state = {'complete': False, 'error': None}
                marker = '# Arrival' if scene_index == 0 else '# Departure'
                position = native_offset(studio.script, controller.script, controller.script.index(marker))
                studio.script.SetSelection(position, position)
                studio.notebook.SetSelection(2)
                button.SetFocus()
                gui.Yield()
                check('music-description button receives native focus', wx.Window.FindFocus() is button)

                def poll():
                    try:
                        if monotonic() >= deadline:
                            raise TimeoutError('Native scene music editor exceeded its bounded deadline.')
                        dialogs = [window for window in wx.GetTopLevelWindows()
                                   if isinstance(window, wx.Dialog) and window.IsModal()
                                   and window.GetParent() is studio.dialog]
                        if not dialogs:
                            timers.append(wx.CallLater(20, poll))
                            return
                        check('one owned native music-description dialog', len(dialogs) == 1)
                        dialog = dialogs[0]
                        check('localized native editor title', dialog.GetTitle() == tr('Music description for this scene'))
                        fields = [item for item in descendants(dialog) if isinstance(item, wx.TextCtrl)]
                        label = tr('Instrumental description (one line, at most 8,000 characters; empty clears)')
                        check('one named single-line native music-description field', len(fields) == 1
                              and fields[0].GetName() == label and not fields[0].IsMultiLine())
                        field = fields[0]
                        check('native field exposes the current scene description', field.GetValue() == current.music.description)
                        check('native description field has initial focus', wx.Window.FindFocus() is field)
                        labels = [item.GetLabel() for item in descendants(dialog) if isinstance(item, wx.StaticText)]
                        check('native explanation identifies the selected scene and engine',
                              any(current.title in value and current.music.engine in value for value in labels))
                        field.SetValue(description)
                        check('native field retains the exact Unicode description', field.GetValue() == description)
                        choice_state['complete'] = True
                        press(dialog.FindWindow(wx.ID_CANCEL if cancel else wx.ID_OK))
                    except BaseException as error:
                        choice_state['error'] = error
                        dismiss()

                timers.append(wx.CallLater(20, poll))
                press(button)
                if choice_state['error']:
                    raise choice_state['error']
                check('native editor returned through production handler', choice_state['complete'])

            def save_and_reopen(plan):
                press(named_button('Save project'))
                saved = (controller.project_path is not None
                         and controller.project_path.is_file() and not controller.dirty)
                if not saved:
                    print('Studio save status:', studio.status.GetValue(), flush=True)
                check('actual Studio save completed durably', saved)
                child = """import hashlib, json, sys
from pathlib import Path
import carr_library
from carr_library.audio.models import digest
from carr_library.ui.audio_studio import StudioController
assert Path(carr_library.__file__).resolve().parent == Path(sys.argv[6]).resolve()
controller = StudioController(private_root=Path(sys.argv[1]))
controller.open(Path(sys.argv[2]))
assert hashlib.sha256(controller.draft.source_text.encode('utf-8')).hexdigest() == sys.argv[3]
assert digest(controller.plan().to_dict()) == sys.argv[4] and not controller.dirty
assert hashlib.sha256(controller.script.encode('utf-8')).hexdigest() == sys.argv[5]
print(json.dumps({'status': 'PASS', 'descriptions': [scene.music.description for scene in controller.plan().scenes]}))
"""
                result = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', child,
                    str(controller.private_root), str(controller.project_path),
                    hashlib.sha256(source.encode('utf-8')).hexdigest(), digest(plan.to_dict()),
                    hashlib.sha256(controller.script.encode('utf-8')).hexdigest(),
                    str(Path(carr_library.__file__).resolve().parent)], check=False,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', timeout=15)
                if result.returncode:
                    print('Project reopen error:', result.stderr[-4000:], flush=True)
                check('fresh process reopens exact original, edited script and typed descriptions',
                      result.returncode == 0 and json.loads(result.stdout) == {'status': 'PASS',
                      'descriptions': [scene.music.description for scene in plan.scenes]})

            def exercise():
                if not state['active']:
                    return
                try:
                    if monotonic() >= deadline:
                        raise TimeoutError('Native Studio did not finish the music-description scenario.')
                    if studio.busy:
                        timers.append(wx.CallLater(25, exercise))
                        return
                    before = controller.script
                    drive_description(0, first_description, cancel=True)
                    check('cancel preserves exact draft and immutable source', controller.script == before
                          and controller.draft.source_text == source)
                    for index, value in ((0, first_description), (1, second_description), (0, ''), (0, first_description)):
                        initial = controller.plan()
                        drive_description(index, value)
                        plan = controller.plan()
                        expected_cue = replace(initial.scenes[index].music, description=value)
                        expected_scene = replace(initial.scenes[index], music=expected_cue)
                        check('native edit changes only the selected scene music description',
                              plan.scenes[index] == expected_scene
                              and plan.scenes[1 - index] == initial.scenes[1 - index]
                              and plan.roles == initial.roles
                              and controller.draft.source_text == source)
                        check('saved-status message receives native focus', wx.Window.FindFocus() is studio.status
                              and studio.status.GetValue() == tr(
                                  'Music description for {scene} updated. Press Ctrl+S to save.', scene=expected_scene.title))
                        save_and_reopen(plan)
                    check('all imports retain the selected checkout origin', verify_implementation_origin(source=True))
                    state['complete'] = True
                    press(named_button('Close Audio Studio'))
                except BaseException:
                    errors.append(traceback.format_exc())
                    print(errors[-1], flush=True)
                    dismiss()

            timers.append(wx.CallLater(50, exercise))
            studio.show()
            check('native music-description sequence completed', state['complete'] and not errors)
        print(json.dumps(dict(status='PASS', checks=len(checks), language=language, wx=wx.version(),
            implementation='source', engines=['ace-step', 'musicgen'], localized_native_editor='PASS',
            cancellation='PASS', clearing='PASS', saved_project_reopen='PASS', fresh_process_reopen='PASS',
            native_event_dispatch='PASS', keyboard='NOT_RUN', nvda='NOT_RUN', model_inference='NOT_RUN',
            installed_artifact='NOT_RUN', listening='NOT_RUN'), sort_keys=True), flush=True)
    finally:
        state['active'] = False
        for timer in timers:
            timer.Stop()
        dismiss()
        frame.Destroy()
        gui.Yield()
    return 0


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source', action='store_true')
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    args = parser.parse_args()
    if not args.native or not args.source or os.name != 'nt':
        print(json.dumps(dict(status='NOT_RUN', reason='An explicit native Windows source run is required.')),
              flush=True)
        return 77
    finished = Event()

    def watchdog():
        if not finished.wait(90):
            print(json.dumps(dict(status='FAIL', reason='The native music-description probe exceeded 90 seconds.')),
                  flush=True)
            os._exit(1)

    Thread(target=watchdog, name='native-music-description-watchdog', daemon=True).start()
    try:
        return run_native(language=args.language)
    finally:
        finished.set()


if __name__ == '__main__':
    raise SystemExit(main())
