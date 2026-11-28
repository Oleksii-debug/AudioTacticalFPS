"""Actual Windows dictionary review, cancellation, current preview and persistence."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


def main():
    if os.name != 'nt':
        raise RuntimeError('The actual native dictionary gate requires Windows.')
    from carr_library.native_runtime import activate_bundled_runtime
    runtime = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.library_backup import restore_backup
    from carr_library.reader.narration import NarrationStore, new_project
    from carr_library.reader import narration, pronunciation_formats
    from carr_library.ui import narration_editor

    checks, failures, timers = [], [], []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS: ' + label, flush=True)

    class App(wx.App):
        def OnExceptionInMainLoop(self):
            failures.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False
    gui = App(False)
    check('actual Windows wx runtime', wx.Platform == '__WXMSW__')
    origins = {module.__name__: str(Path(module.__file__).resolve())
               for module in (narration, pronunciation_formats, narration_editor)}
    check('current reader and editor imported from installed wheel',
          all('site-packages' in [part.casefold() for part in Path(value).parts]
              for value in origins.values()))

    def pump(predicate, timeout=35):
        deadline = monotonic() + timeout
        while not predicate():
            if failures:
                raise RuntimeError('\n'.join(failures))
            if monotonic() >= deadline:
                raise TimeoutError('Actual dictionary control did not settle.')
            gui.Yield()
            sleep(.01)

    def click(button):
        check('native button has an accessible label', bool(button.GetLabel()))
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        check('native button dispatch: ' + button.GetLabel(),
              button.GetEventHandler().ProcessEvent(event))

    with TemporaryDirectory(prefix='canonical-dictionary-native-') as temporary:
        base = Path(temporary)
        library = LibraryApp(base / 'library')
        workspace = library.create_workspace('Synthetic dictionary import')
        imported = library.add_text(workspace, 'Original', 'Keep the cat.')
        original_path = library.assets.resolve(imported['asset'])
        original_bytes = original_path.read_bytes()
        store = NarrationStore(library.root)
        project = new_project('Keep the cat.', title='Synthetic dictionary review')
        token = store.save(project)
        parent = wx.Frame(None, title='Current narration dictionary probe')
        parent.Show()
        gui.SetTopWindow(parent)
        selected = {'path': None}
        real_picker = wx.FileDialog

        class Picker:
            def __init__(self, *args, **kwargs):
                check('actual import handler selects all four formats',
                      all(suffix in kwargs['wildcard'] for suffix in ('.json', '.bxd', '.dic', '.rex')))
            def GetId(self):
                return 873621
            def Bind(self, event, handler):
                self.destroy_handler = handler
            def ShowModal(self):
                return wx.ID_OK
            def GetPath(self):
                return str(selected['path'])
            def Destroy(self):
                pass

        class Dialogs:
            def choose(self, parent, title, message, choices):
                if title == 'Pronunciation dictionary encoding':
                    check('encoding choice is explicit', len(choices) == 3)
                    return 0
                if title == 'Apply pronunciation dictionary':
                    check('actual worker preview discloses non-cascading execution',
                          'non-cascading' in message)
                    return 1
                if title == 'Unsaved reading copy':
                    return 0
                raise AssertionError('Unexpected delegated dialog: ' + title)
            def show(self, *args):
                raise AssertionError('Unexpected non-native review replacement')

        review_results = []
        def answer_review(accepted, *, mutate=None, until=None):
            until = monotonic() + 5 if until is None else until
            windows = [w for w in wx.GetTopLevelWindows()
                       if isinstance(w, wx.Dialog) and w.GetTitle() == 'Review imported pronunciation dictionary'
                       and w.IsModal()]
            if not windows:
                if monotonic() >= until:
                    failures.append('The real native dictionary review never opened.')
                    for window in wx.GetTopLevelWindows():
                        if isinstance(window, wx.Dialog) and window.IsModal():
                            window.EndModal(wx.ID_CANCEL)
                    return
                timers.append(wx.CallLater(20, answer_review, accepted, mutate=mutate, until=until))
                return
            dialog, = windows
            try:
                text, = [child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl)]
                check('complete native rule review is read-only',
                      bool(text.GetWindowStyleFlag() & wx.TE_READONLY))
                check('native review has named exact identity and converted rules',
                      bool(text.GetName()) and 'Source SHA256:' in text.GetValue()
                      and '"written"' in text.GetValue() and 'non-cascading' in text.GetValue())
                check('native review exposes independent accept and cancel',
                      dialog.FindWindow(wx.ID_OK).GetName() == 'Import reviewed pronunciation rules'
                      and dialog.FindWindow(wx.ID_CANCEL).GetName() == 'Cancel pronunciation dictionary import')
                text.SetFocus()
                check('review text receives native focus', wx.Window.FindFocus() is text)
                if mutate is not None:
                    mutate()
                review_results.append('accept' if accepted else 'cancel')
                click(dialog.FindWindow(wx.ID_OK if accepted else wx.ID_CANCEL))
            except BaseException:
                failures.append(traceback.format_exc())
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)

        def ready(dialog, controller, controls):
            def run():
                try:
                    selected['path'] = base / 'words.dic'
                    selected['path'].write_bytes(b'cat=kitten\n')
                    before = controller.project
                    timers.append(wx.CallLater(20, answer_review, False))
                    click(controls['import_dictionary'])
                    check('native cancel retains current rules and text',
                          controller.project == before and controller.pending_text == 'Keep the cat.')
                    check('cancel leaves saved project exact', store.load(project.id) == (project, token))
                    forms = {
                        'dic': b'cat=kitten\n',
                        'rex': b'cat=kitten\n',
                        'bxd': ('Version=1\nDelimiter=\x03\nAuthored\x03Test\x03Synthetic\n'
                                + '\x03'.join(['A' * 32, '1', '1', '0', '0', '0', '0',
                                              'cat', 'kitten', '']) + '\n').encode(),
                    }
                    for kind, raw in forms.items():
                        selected['path'] = base / ('words.' + kind)
                        selected['path'].write_bytes(raw)
                        timers.append(wx.CallLater(20, answer_review, True))
                        click(controls['import_dictionary'])
                        check('native ' + kind + ' acceptance changes rules only',
                              controller.project.rules and controller.pending_text == 'Keep the cat.'
                              and controller.project.original_text == 'Keep the cat.')
                        check('native import reports captured SHA',
                              'Source SHA256:' in controls['status'].GetValue())
                    previous = controller.project
                    selected['path'] = base / 'changed.dic'
                    selected['path'].write_bytes(b'cat=kitten\n')
                    timers.append(wx.CallLater(20, answer_review, True,
                        mutate=lambda: selected['path'].write_bytes(b'cat=broken\n')))
                    click(controls['import_dictionary'])
                    check('real post-review mutation is refused atomically',
                          controller.project == previous and 'changed' in controls['status'].GetValue())
                    click(controls['pronunciation'])
                    pump(lambda: 'Applied to reading copy' in controls['status'].GetValue())
                    check('actual isolated preview applies to current copy only',
                          controller.pending_text == 'Keep the kitten.'
                          and controls['editor'].GetValue() == 'Keep the kitten.'
                          and controls['original'].GetValue() == 'Keep the cat.')
                    undo_button, = [b for b in dialog.GetChildren()
                                    if isinstance(b, wx.Button) and b.GetLabel().replace('&', '').startswith('Undo revision')]
                    click(undo_button)
                    check('native undo restores reading text without losing imported rules',
                          controller.pending_text == 'Keep the cat.' and controller.project.rules)
                    redo_button, = [b for b in dialog.GetChildren()
                                    if isinstance(b, wx.Button) and b.GetLabel().replace('&', '').startswith('Redo revision')]
                    click(redo_button)
                    event = wx.CommandEvent(wx.EVT_MENU.typeId, controls['save'].GetId())
                    check('existing native Save accelerator dispatches', dialog.GetEventHandler().ProcessEvent(event))
                    saved, _ = store.load(project.id)
                    check('native save persists rules and previewed text',
                          saved.current_text == 'Keep the kitten.' and saved.original_text == 'Keep the cat.'
                          and saved.rules == controller.project.rules)
                    click(controls['close'])
                except BaseException:
                    failures.append(traceback.format_exc())
                    if dialog.IsModal():
                        dialog.EndModal(wx.ID_CANCEL)
            wx.CallAfter(run)

        try:
            wx.FileDialog = Picker
            narration_editor.open_narration_editor(parent, store, project, expected_digest=token,
                                                   dialogs=Dialogs(), on_ready=ready)
        finally:
            wx.FileDialog = real_picker
        if failures:
            raise RuntimeError('\n'.join(failures))
        check('five actual native reviews settled', review_results == ['cancel', 'accept', 'accept', 'accept', 'accept'])
        saved, saved_token = store.load(project.id)

        def reopen(dialog, controller, controls):
            def close():
                try:
                    check('reopened native editor has exact saved rules and text',
                          controller.project == saved and controls['editor'].GetValue() == 'Keep the kitten.')
                    click(controls['close'])
                except BaseException:
                    failures.append(traceback.format_exc())
                    if dialog.IsModal():
                        dialog.EndModal(wx.ID_CANCEL)
            wx.CallAfter(close)
        narration_editor.open_narration_editor(parent, store, saved, expected_digest=saved_token,
                                               dialogs=Dialogs(), on_ready=reopen)
        if failures:
            raise RuntimeError('\n'.join(failures))
        archive = base / 'backup'
        manifest = library.backup(archive)
        restored = base / 'restored'
        restore_backup(archive, restored, expected_manifest_sha256=manifest)
        check('actual complete backup restores exact current narration project',
              NarrationStore(restored).load(project.id) == (saved, saved_token))
        check('original source remains exact across import, edit and backup',
              original_path.read_bytes() == original_bytes
              and LibraryApp(restored).assets.resolve(imported['asset']).read_bytes() == original_bytes)
        # Destroy a real review peer while its native modal loop is active.
        captured = pronunciation_formats.read_dictionary(base / 'words.dic')
        for mode in ('review', 'parent'):
            doomed_parent = wx.Frame(None, title='Synthetic doomed dictionary owner')
            doomed_parent.Show()
            seen = []
            def kill_review():
                reviews = [w for w in wx.GetTopLevelWindows()
                           if isinstance(w, wx.Dialog)
                           and w.GetTitle() == 'Review imported pronunciation dictionary'
                           and w.IsModal()]
                if not reviews:
                    failures.append('Peer-death review did not open.')
                    doomed_parent.Destroy()
                    return
                review, = reviews
                seen.append(review.GetId())
                if mode == 'review':
                    review.Destroy()
                else:
                    doomed_parent.Destroy()
            timers.append(wx.CallLater(50, kill_review))
            result = narration_editor.review_dictionary_dialog(doomed_parent, captured)
            check('actual ' + mode + ' destruction cannot accept a dictionary',
                  seen and result is False)
            if doomed_parent:
                doomed_parent.Destroy()
            gui.Yield()
        if failures:
            raise RuntimeError('\n'.join(failures))
        parent.Destroy()
        gui.Yield()
        check('no native modal owner remains', not any(isinstance(w, wx.Dialog) and w.IsModal()
                                                       for w in wx.GetTopLevelWindows()))
    print(json.dumps(dict(result='PASS', checks=len(checks),
        native_dictionary_review='PASS', native_cancel='PASS', native_three_formats='PASS',
        actual_source_revalidation='PASS', actual_preview_undo_save_reopen='PASS',
        complete_backup='PASS', original_preserved='PASS', owner_settlement='PASS',
        actual_modal_peer_destruction='PASS',
        origins=origins, native_file_picker='NOT_RUN', NVDA='NOT_RUN', physical_keyboard='NOT_RUN',
        controlled_seams=['synthetic file picker', 'explicit encoding/apply choices'],
        external_engine='NOT_LOADED'), sort_keys=True), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
