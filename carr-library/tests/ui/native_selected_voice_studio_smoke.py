"""Installed Windows Studio selected-text voice journey in real wx controls.

Uses the ordinary SAPI catalogue, source selection, voice chooser, save and
removal actions. Programmatic native button events are not physical keyboard,
NVDA or acoustic-quality acceptance. No synthesis or user files are involved.
"""
import argparse
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


CHECKOUT = Path(__file__).resolve().parents[2]
TIMEOUT_SECONDS = 60


def load_script(name):
    spec = importlib.util.spec_from_file_location(
        '_selected_voice_' + Path(name).stem, CHECKOUT / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_native(language, report):
    import wx
    from carr_library.audio.engines import SAPI5Engine, VoiceRegistry
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    from carr_library.ui.studio_labels import studio_text

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        if label in report['checks']:
            raise AssertionError('Repeated native check: ' + label)
        report['checks'].append(label)
        print('PASS:', label, flush=True)

    gui = wx.App(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    parent = wx.Frame(None, title='Selected-text voice qualification')
    parent.ui_language = language
    gui.SetTopWindow(parent)
    parent.Show()
    timers, view = [], None
    deadline = monotonic() + TIMEOUT_SECONDS
    caption = lambda value: studio_text(language, value)

    def stop_modals():
        # End only the innermost visible modal. A wxMSW EndModal can hide
        # a dialog before its nested loop has unwound; ending an outer loop
        # in that same callback can trigger an IsRunning assertion.
        windows = [window for window in wx.GetTopLevelWindows()
                   if isinstance(window, wx.Dialog) and not window.IsBeingDeleted()
                   and window.IsShown() and window.IsModal()]
        if not windows:
            return
        leaves = [window for window in windows
                  if not any(other.GetParent() is window for other in windows)]
        if len(leaves) != 1:
            report['failures'].append('Cannot identify the innermost owned modal for cleanup.')
            return
        leaves[0].EndModal(wx.ID_CANCEL)
        timers.append(wx.CallLater(25, stop_modals))

    def failure():
        report['failures'].append(traceback.format_exc())
        stop_modals()

    def timeout():
        report['failures'].append('The native selected-voice journey exceeded 60 seconds.')
        stop_modals()

    def schedule(action, delay=25):
        def guarded():
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('The native selected-voice journey exceeded 60 seconds.')
                action()
            except Exception:
                failure()
        timers.append(wx.CallLater(delay, guarded))

    def descendants(window):
        for child in window.GetChildren():
            yield child
            yield from descendants(child)

    def button(label):
        found = [item for item in descendants(view.dialog)
                 if isinstance(item, wx.Button) and item.GetName() == caption(label)]
        if len(found) != 1 or not found[0].IsEnabled() or not found[0].IsShown():
            raise AssertionError('The native localized button is unavailable: ' + label)
        return found[0]

    def press(control):
        control.SetFocus()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, control.GetId())
        event.SetEventObject(control)
        if not control.GetEventHandler().ProcessEvent(event):
            raise AssertionError('The ordinary native button event was not handled.')

    def choose(action_label, title, index, accept, tag, *, language_index=None):
        observed = []
        steps = [(title, index, accept, tag)]
        if language_index is not None:
            if not accept:
                raise AssertionError('A cancelled voice choice cannot have a language choice.')
            steps.append(('Language for selected text', language_index, True, tag + ' language'))

        def answer(step=0):
            expected_title, expected_index, approved, label = steps[step]
            matches = [item for item in wx.GetTopLevelWindows()
                       if isinstance(item, wx.SingleChoiceDialog)
                       and not item.IsBeingDeleted() and item.IsShown()
                       and item.GetParent() is view.dialog and item.IsModal()]
            if len(matches) != 1 or matches[0].GetTitle() != caption(expected_title):
                schedule(lambda: answer(step))
                return
            dialog = matches[0]
            check(label + ': localized native chooser',
                  dialog.GetTitle() == caption(expected_title) and dialog.GetName() == caption(expected_title))
            dialog.SetSelection(expected_index)
            selected = dialog.GetSelection()
            identity = wx.ID_OK if approved else wx.ID_CANCEL
            control = dialog.FindWindow(identity)
            expected = ('Гаразд' if approved else 'Скасувати') if language == 'uk' else ('OK' if approved else 'Cancel')
            check(label + ': localized confirmation name',
                  control is not None and control.GetName() == expected)
            observed.append(selected)
            if step + 1 < len(steps):
                schedule(lambda: answer(step + 1), 50)
            press(control)

        schedule(answer, 50)
        press(button(action_label))
        check(tag + ': completed native choices',
              observed == [step[1] for step in steps] and not report['failures'])

    watchdog = wx.CallLater(TIMEOUT_SECONDS * 1000, timeout)
    try:
        check('actual Windows wx controls', wx.Platform == '__WXMSW__')
        with TemporaryDirectory(prefix='resfinish-span-' + language + '-') as folder:
            root = Path(folder)
            private = root / 'library'
            private.mkdir()
            source = 'First 🙂 original.\r\nSelected English text.\r\nНезмінне джерело.\r\n'
            controller = StudioController(private_root=private,
                registry=VoiceRegistry((SAPI5Engine(),)))
            controller.new(source, title='Selected voice Ω', source_id='native-span-source')
            original_draft = controller.draft.to_dict()
            path = controller.save(root / 'studio.json')
            original_bytes = path.read_bytes()
            view = AudioStudioDialog(parent, controller)

            def journey():
                if view.busy:
                    schedule(journey)
                    return
                rows = [row for row in view.voice_rows if row.get('available', True)]
                candidates = [i for i, row in enumerate(rows)
                              if row['id'].startswith('sapi5:')
                              and any(value.split('-')[0] == 'en' for value in row['languages'])]
                check('ordinary local SAPI discovery completed', bool(candidates))
                index = candidates[0]
                selected_voice = rows[index]['id']
                languages = tuple(dict.fromkeys(rows[index]['languages']))
                chosen_language = next(value for value in languages if value.split('-')[0] == 'en')
                language_index = 1 + languages.index(chosen_language)
                report['selected_local_voice'] = {key: rows[index][key] for key in ('id', 'name', 'languages')}
                check('original CRLF and supplementary character retained', controller.script == source)
                first = view.script.XYToPosition(0, 1)
                last = view.script.XYToPosition(len('Selected'), 1)
                view.script.SetSelection(first, last)
                check('native selection is the intended text', view.script.GetStringSelection() == 'Selected')
                choose('Voice for selected text...', 'Voice for selected text', index, False, 'cancel assignment')
                check('cancel preserves source and saved bytes', controller.span_voices is None
                      and controller.draft.to_dict() == original_draft and path.read_bytes() == original_bytes)
                choose('Voice for selected text...', 'Voice for selected text', index, True, 'assign',
                       language_index=language_index)
                record = controller.span_voices
                first = source.index('Selected')
                check('native assignment uses exact original offsets', record is not None and len(record.selections) == 1
                      and (record.selections[0].start, record.selections[0].end,
                           record.selections[0].source_start, record.selections[0].source_end,
                           record.selections[0].voice) == (first, first + 8, first, first + 8, selected_voice))
                check('native assignment retains the explicitly selected voice language',
                      record.selections[0].language == chosen_language)
                check('assignment preserves original text and default voice',
                      controller.draft.to_dict() == original_draft and controller.voice == 'sapi5:default')
                planned = controller.plan()
                chosen_roles = {role.name for role in planned.roles if role.voice == selected_voice}
                check('ordinary production plan uses the chosen local voice',
                      any(event.text == 'Selected' and event.role in chosen_roles
                          for scene in planned.scenes for event in scene.events))
                press(button('Save project'))
                saved_bytes = path.read_bytes()
                check('native Save retains the versioned assignment',
                      json.loads(saved_bytes)['version'] == 5 and not controller.dirty and not view.editing_dirty)
                controller.open(path)
                view._refresh_text()
                check('ordinary reopen preserves the plan and source', controller.span_voices == record
                      and controller.plan() == planned and controller.draft.to_dict() == original_draft)
                choose('Manage selected-text voices...', 'Manage selected-text voices', 1, False, 'cancel removal')
                check('cancel removal preserves saved and live assignments',
                      controller.span_voices == record and path.read_bytes() == saved_bytes)
                choose('Manage selected-text voices...', 'Manage selected-text voices', 1, True, 'remove')
                check('native removal leaves source intact until explicit save', controller.span_voices is None
                      and controller.draft.to_dict() == original_draft and path.read_bytes() == saved_bytes)
                press(button('Save project'))
                check('native Save removes only the explicit assignment',
                      json.loads(path.read_bytes())['version'] == 2
                      and controller.draft.to_dict() == original_draft and not controller.dirty)
                controller.open(path)
                view._refresh_text()
                check('ordinary reopen retains the removal', controller.span_voices is None and controller.script == source)
                report['source_sha256'] = controller.draft.source_sha256
                report['saved_project_sha256'] = sha256(path.read_bytes()).hexdigest()
                press(button('Close Audio Studio'))
                check('ordinary native Studio close completed', view.closed and not view.dialog.IsShown())
                report['journey'] = 'PASS'

            try:
                schedule(journey)
                view.show()
            finally:
                # A cancelled catalogue request must settle before its owned
                # files or wx callbacks can outlive this temporary project.
                view.cancelled.set()
                view.executor.shutdown(wait=True, cancel_futures=True)
                gui.ProcessPendingEvents()
            check('complete native journey within original limit', report.get('journey') == 'PASS'
                  and not report['failures'] and monotonic() < deadline)
    finally:
        watchdog.Stop()
        for timer in timers:
            timer.Stop()
        parent.Destroy()
        while wx.GetTopLevelWindows() and monotonic() < deadline:
            gui.Yield()
            gui.ProcessPendingEvents()
            loop.ProcessIdle()
            wx.MilliSleep(10)
        remaining = list(wx.GetTopLevelWindows())
        report['owned_windows_remaining'] = len(remaining)
        del activation
        gui.Destroy()
    check('all owned native windows disposed', not remaining)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--language', required=True, choices=('en', 'uk'))
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    report = dict(status='NOT_RUN', language=args.language, checks=[], failures=[],
                  source_commit=args.source_commit, timeout_seconds=TIMEOUT_SECONDS,
                  native_input='programmatic wx button events', speech_synthesis='NOT_RUN',
                  NVDA='NOT_RUN', physical_keyboard='NOT_RUN', human_listening='NOT_RUN')
    handle, code = None, 77
    try:
        if os.name != 'nt':
            report['reason'] = 'Windows installed execution is required.'
            return code
        desktop = load_script('scripts/windows_installed_desktop_smoke.py')
        bundle, manifest_digest = desktop.admit(args)
        installer = desktop.load_script('packaging/install_windows.py')
        installer.verify(bundle)
        subprocess.run(['git', '--no-replace-objects', 'diff', '--exit-code', 'HEAD', '--',
                        'src', 'bootstrap', 'scripts', 'tests', 'pyproject.toml'],
                       cwd=CHECKOUT, check=True, timeout=30)
        selected = {}
        for name in ('carr_library', 'bootstrap'):
            module = importlib.import_module(name)
            directory = Path(module.__file__).resolve(strict=True).parent
            if directory != bundle / '.venv/Lib/site-packages' / name:
                raise AssertionError('The application package is not installed in the selected bundle: ' + name)
            selected[name] = directory
        namespace = {}
        exec(load_script('scripts/ci_check.py').INSTALLED_IDENTITY, namespace)
        verify = namespace['verify_packaged_python']
        checked = verify(CHECKOUT, selected)
        from carr_library.native_runtime import activate_bundled_runtime
        handle = activate_bundled_runtime()
        report.update(manifest_sha256=manifest_digest, installed_python_files=checked,
                      installed_interpreter=str(Path(sys.executable).resolve()),
                      probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        run_native(args.language, report)
        if verify(CHECKOUT, selected) != checked or desktop.admit(args) != (bundle, manifest_digest):
            raise AssertionError('The admitted installation changed during native execution.')
        installer.verify(bundle)
        report['status'], code = 'PASS', 0
    except (Exception, SystemExit):
        report['status'], code = 'FAIL', 1
        report['failures'].append(traceback.format_exc())
    finally:
        if handle is not None:
            try:
                handle.close()
            except Exception:
                report['status'], code = 'FAIL', 1
                report['failures'].append(traceback.format_exc())
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open('x', encoding='utf-8', newline='\n') as output:
            output.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
