"""Native wx marker actions and ordinary Studio save/reopen on Windows."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic


def drive_editor(wx, frame, studio, action, selected_id):
    from carr_library.ui.audio_markers import show_marker_editor

    snapshot = studio.marker_snapshot()
    editor = studio.marker_editor(snapshot)
    controls = None
    errors = []
    deadline = monotonic() + 8
    timer = None

    def ready(dialog, fields, buttons, status):
        nonlocal controls
        controls = dialog, fields, buttons, status

    def press(button):
        assert isinstance(button, wx.Button) and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def poll():
        nonlocal timer
        dialog = controls[0] if controls is not None else None
        try:
            if monotonic() >= deadline:
                raise TimeoutError('Timed out opening the owned marker dialog.')
            if dialog is None or not dialog.IsModal() or not dialog.IsShown():
                timer = wx.CallLater(25, poll)
                return
            current, fields, buttons, status = controls
            assert current.GetParent() is frame and current.GetName() == 'Scene markers'
            assert fields['position'].GetName() == 'Position in scene, seconds'
            assert fields['marker'].GetName() == 'Existing scene marker'
            assert status.GetName() == 'Scene marker editing status'
            if selected_id is None:
                assert not buttons['edit'].IsEnabled() and not buttons['remove'].IsEnabled()
            else:
                assert fields['marker'].GetSelection() == 0
            if action == 'add':
                fields['label'].SetValue('Перевірити перехід')
                fields['position'].SetValue('-1')
                press(buttons['add'])
                assert dialog.IsShown() and 'marker position' in status.GetValue().lower()
                fields['position'].SetValue('.12501')
            elif action == 'edit':
                fields['label'].SetValue('Перевірений перехід')
                fields['position'].SetValue('.25')
            if action == 'cancel':
                button = dialog.FindWindowById(wx.ID_CANCEL, dialog)
            else:
                button = buttons[action]
            press(button)
            assert not dialog.IsShown()
        except BaseException as error:
            errors.append(error)
            if dialog is not None and dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)

    timer = wx.CallLater(25, poll)
    try:
        request = show_marker_editor(frame, editor.plan, selected_id=selected_id, on_ready=ready)
        if errors:
            raise errors[0]
        if action == 'cancel':
            assert request is None
        else:
            assert request['action'] == action
            prepared = studio.prepare_marker_edit(editor, request)
            assert studio.accept_marker_edit(prepared)
        return request
    finally:
        if timer is not None:
            timer.Stop()


def main():
    if sys.platform != 'win32':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Windows wx is required.'}))
        return 77

    import wx

    from carr_library.ui.audio_studio import StudioController

    application = wx.App(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    frame = wx.Frame(None, title='Resonance scene marker acceptance')
    application.SetTopWindow(frame)
    frame.Show()
    try:
        with TemporaryDirectory(prefix='resonance-markers-') as temporary:
            root = Path(temporary)
            library = root / 'library'
            library.mkdir()
            studio = StudioController(private_root=library)
            initial = '# Перша сцена\n[duration .5]\n# Друга сцена\n[duration .75]'
            studio.new(initial, title='Native marker proof', input_kind='script')
            project = studio.save_in_library()
            drive_editor(wx, frame, studio, 'add', None)
            first = studio.plan().markers[0]
            assert first.position == .125 and studio.draft.source_text == initial
            drive_editor(wx, frame, studio, 'edit', first.id)
            edited = studio.plan().markers[0]
            assert (edited.id, edited.position) == (first.id, .25)
            studio.save()
            saved = project.read_bytes()
            reopened = StudioController(private_root=library).open(project)
            assert reopened.plan().markers == (edited,)
            drive_editor(wx, frame, reopened, 'cancel', edited.id)
            assert project.read_bytes() == saved and reopened.plan().markers == (edited,)
            drive_editor(wx, frame, reopened, 'remove', edited.id)
            assert reopened.script == initial
            assert reopened.draft.undo() and reopened.plan().markers == (edited,)
            assert reopened.draft.source_text == initial
            print(json.dumps({
                'status': 'PASS', 'checks': ['named controls', 'invalid seconds', 'native add', 'native edit',
                    'save and reopen', 'cancel', 'native remove', 'undo', 'source bytes'],
                'physical_keyboard': 'NOT_RUN', 'manual_nvda': 'NOT_RUN',
            }), flush=True)
        return 0
    finally:
        frame.Destroy()
        application.ProcessPendingEvents()
        native_loop.ProcessIdle()
        del activation


if __name__ == '__main__':
    raise SystemExit(main())
