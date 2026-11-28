"""Real Windows voice-dialog construction and native focus, without inference."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


def run_native():
    if sys.platform != 'win32':
        raise RuntimeError('The voice-dialog probe requires actual Windows.')
    from carr_library.native_runtime import activate_bundled_runtime
    handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    import carr_library.ui.voice_profiles as profiles_module
    import carr_library.audio.voice_references as references_module

    errors, checks = [], []
    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            errors.append(traceback.format_exc())
            return False
    app = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    simulator = wx.UIActionSimulator()
    deadline = monotonic() + 60

    def pump(predicate, seconds=10):
        stop = min(deadline, monotonic() + seconds)
        while monotonic() < stop:
            app.Yield()
            if errors:
                raise AssertionError('; '.join(errors))
            if predicate():
                return True
            wx.MilliSleep(10)
        return False

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)

    checkout = Path(__file__).resolve().parents[1]
    frame = view = None
    with TemporaryDirectory(prefix='resonance-native-voice-profiles-') as temporary:
        try:
            for module in (profiles_module, references_module):
                installed = Path(module.__file__).resolve()
                expected = checkout / 'src' / Path(*module.__name__.split('.')).with_suffix('.py')
                check('installed exact source: ' + module.__name__,
                      not installed.is_relative_to(checkout) and
                      sha256(installed.read_bytes()).digest() == sha256(expected.read_bytes()).digest())
            library = LibraryApp(Path(temporary) / 'library')
            workspace = library.create_workspace('Synthetic native voice-profile check')
            frame = DesktopFrame(library)
            app.SetTopWindow(frame)
            frame.Show()
            frame.Raise()
            check('canonical desktop opens', pump(lambda: frame.active == (workspace, None) and not frame.working))
            check('voice-profile menu uses the canonical desktop',
                  callable(getattr(frame, 'voice_profile_actions', None)))
            view = profiles_module.VoiceProfilesDialog(frame)
            view.dialog.Show()
            view.dialog.Raise()
            check('native voice dialog finishes its background reference list',
                  pump(lambda: not view.session.busy and not frame.working) and not view.session.closed
                  and view.status.GetValue().startswith('0 saved references.')
                  and view.profiles == ())
            check('native notebook exposes both complete workflows',
                  view.notebook.GetPageCount() == 2 and
                  view.notebook.GetPageText(0) == 'References and consent' and
                  view.notebook.GetPageText(1) == 'Prepared packages')
            check('opening has no reference or package side effects',
                  view.rows == () and view.source is None and view.inspected is None and
                  view.runtime_review is None and
                  not (library.root / references_module.DIRECTORY).exists())
            check('consent and protected-input choices start unasserted',
                  not view.attest.GetValue() and not view.no_expiry.GetValue() and
                  not view.protected.GetValue() and view.authority.GetSelection() == wx.NOT_FOUND)
            check('native editable controls and actions have accessible names',
                  all(bool(control.GetName()) for control in (*view.editors, *view.buttons.values())))
            check('unreviewed actions remain disabled',
                  all(not view.buttons[key].IsEnabled() for key in (
                      'prepare', 'preview', 'install', 'activate', 'export', 'readmit',
                      'delete_reference', 'delete_package')))
            view.name.SetFocus()
            check('reference name receives native focus', pump(lambda: wx.Window.FindFocus() == view.name))
            check('OS injects native Tab', simulator.KeyDown(wx.WXK_TAB) and simulator.KeyUp(wx.WXK_TAB))
            check('Tab reaches the speaker field', pump(lambda: wx.Window.FindFocus() == view.speaker))
            view.notebook.SetSelection(1)
            view.buttons['engines'].SetFocus()
            check('package workflow action receives native focus',
                  pump(lambda: wx.Window.FindFocus() == view.buttons['engines']))
            check('readmission remains a separate disabled native action',
                  not view.buttons['readmit'].IsEnabled() and
                  view.buttons['review_runtime'].GetName() != view.buttons['readmit'].GetName())
            view.close()
            check('idle close settles the owned dialog session', view.session.closed and not view.session.busy)
            return {'schema': 'carr.voice-profiles-native/1', 'status': 'PASS',
                'checks': checks, 'check_count': len(checks),
                'named_editable_controls': len(view.editors),
                'named_actions': len(view.buttons),
                'installed_package': True, 'actual_native_focus': True, 'actual_tab_key': True,
                'nvda': 'NOT_RUN', 'recording': 'NOT_RUN', 'playback': 'NOT_RUN',
                'inference': 'NOT_RUN', 'cloning_quality': 'NOT_QUALIFIED'}
        finally:
            if view is not None:
                view.session.cancel.set()
                if view.session.busy:
                    pump(lambda: not view.session.busy and not frame.working, seconds=15)
                view.dialog.Destroy()
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
            app.Yield()
            if handle is not None:
                handle.close()


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if arguments != ['--native']:
        raise ValueError('Run this explicit actual-Windows probe with --native.')
    print(json.dumps(run_native(), ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
