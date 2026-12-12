"""Real Windows wx bookmark name/time dialogs, no device or manual NVDA claim."""
import json
import os
from pathlib import Path
import sys
from time import monotonic
from types import SimpleNamespace
import traceback

def main():
    if os.name != 'nt':
        raise RuntimeError('Windows native wx qualification is required.')
    import wx
    from carr_library.ui import playback_queue
    from carr_library.ui.studio_labels import studio_text

    expected = Path(__file__).resolve().parents[1] / 'src'
    assert Path(playback_queue.__file__).resolve().is_relative_to(expected), 'Wrong source origin'
    app = wx.App(False)
    frame = wx.Frame(None, title='Bookmark native dialog qualification')
    frame.Show()
    app.SetTopWindow(frame)
    checks = []

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    try:
        for language in ('en', 'uk'):
            owner = SimpleNamespace(wx=wx, dialog=frame,
                                    parent=SimpleNamespace(ui_language=language))
            queue = playback_queue.StudioQueue(owner)
            for title, message, original, typed, accept in (
                ('Audio bookmark name', 'Name this audio bookmark.', '', 'Повернення', True),
                ('Audio bookmark time', 'Time in seconds for {recording}, from 0 to {duration}.',
                 '0.5', '0,375', True),
                ('Audio bookmark name', 'Name this audio bookmark.', '', 'Ignored', False),
            ):
                prompt = studio_text(language, message, recording='Україна', duration='1')
                caption = studio_text(language, title)
                tag = language + '/' + title + '/' + str(accept)
                errors, timers, visited = [], [], []
                deadline = monotonic() + 10

                def drive():
                    dialog = next((w for w in wx.GetTopLevelWindows()
                                   if isinstance(w, wx.TextEntryDialog) and w.IsModal()
                                   and w.GetParent() is frame), None)
                    if dialog is None:
                        if monotonic() >= deadline:
                            errors.append('Native bookmark dialog did not appear.')
                            return
                        timers.append(wx.CallLater(25, drive))
                        return
                    try:
                        visited.append(dialog)
                        check(tag + ' localized native dialog identity',
                              dialog.GetName() == caption and dialog.GetTitle() == caption)
                        edits = [child for child in dialog.GetChildren()
                                 if isinstance(child, wx.TextCtrl)]
                        check(tag + ' one named native edit with exact initial value',
                              len(edits) == 1 and edits[0].GetName() == prompt
                              and edits[0].GetValue() == original)
                        edits[0].ChangeValue(typed)
                        button_id = wx.ID_OK if accept else wx.ID_CANCEL
                        button = dialog.FindWindow(button_id)
                        check(tag + ' native command button exists', isinstance(button, wx.Button))
                        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button_id)
                        event.SetEventObject(button)
                        wx.PostEvent(button, event)
                        # If the platform fails to route the real button event, fail
                        # rather than treating a harness-forced close as acceptance.
                        def watchdog():
                            if dialog.IsModal():
                                errors.append('Native button did not settle the modal.')
                                dialog.EndModal(wx.ID_CANCEL)
                        timers.append(wx.CallLater(3000, watchdog))
                    except BaseException:
                        errors.append(traceback.format_exc())
                        if dialog.IsModal():
                            dialog.EndModal(wx.ID_CANCEL)

                timers.append(wx.CallLater(25, drive))
                try:
                    value = queue._bookmark_text(title, prompt, original)
                finally:
                    for timer in timers:
                        timer.Stop()
                check(tag + ' native modal was exercised', len(visited) == 1 and not errors)
                check(tag + ' correct accepted or cancelled value',
                      value == (typed if accept else None))
                app.Yield()
                check(tag + ' modal ownership released', frame.IsEnabled() and not any(
                    isinstance(w, wx.TextEntryDialog) and w.IsModal()
                    for w in wx.GetTopLevelWindows()))
    finally:
        frame.Destroy()
    print(json.dumps({'status': 'PASS', 'source': str(Path(playback_queue.__file__).resolve()),
                      'wx_version': wx.version(), 'checks': checks,
                      'actual_wx_dialogs': 'EXECUTED', 'physical_keyboard': 'NOT_RUN',
                      'nvda': 'NOT_RUN', 'physical_playback': 'NOT_RUN'}, ensure_ascii=False))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
