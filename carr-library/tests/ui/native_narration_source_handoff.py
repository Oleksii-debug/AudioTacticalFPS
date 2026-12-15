"""Bounded Windows wx reading-copy handoff over synthetic CRLF source text.

Real native controls and a simulated Space key invoke Read aloud. Only the
show_live_reader boundary is observed: no speech engine, NVDA, installation,
physical keyboard or listening result is claimed by this probe.
"""
from argparse import ArgumentParser
from dataclasses import asdict
from hashlib import sha256
from importlib import import_module
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback
from unittest.mock import patch


NATIVE_TIMEOUT_SECONDS = 30


def bootstrap_module_proof(context, blob):
    """Bind the application's project-root bootstrap imports to this commit."""
    records = {}
    for name in sorted(sys.modules):
        if name != 'bootstrap' and not name.startswith('bootstrap.'):
            continue
        module = sys.modules[name]
        target = context['project'] / Path(*name.split('.'))
        expected = target / '__init__.py' if hasattr(module, '__path__') else target.with_suffix('.py')
        path = Path(module.__file__).resolve(strict=True)
        if path != expected.resolve(strict=True):
            raise AssertionError('Bootstrap module is outside the exact source checkout: ' + name)
        raw = path.read_bytes()
        relative = path.relative_to(context['repository']).as_posix()
        if blob(raw) != context['inventory'].get(relative):
            raise AssertionError('Imported bootstrap file differs from its committed bytes: ' + name)
        records[name] = {'kind': 'python-source', 'path': path.relative_to(context['project']).as_posix(),
                         'sha256': sha256(raw).hexdigest(), 'git_blob': blob(raw)}
    if 'bootstrap.vendor.cairn_extractors.hasher' not in records:
        raise AssertionError('The real application bootstrap import was not exercised.')
    return records


def run_native(language, result):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.narration import NarrationStore, encode_project, new_project
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.ui import live_reading
    from carr_library.ui.narration_editor import open_narration_editor

    live = {'dialog': None, 'alive': False, 'case': None}
    timers = []

    def end_owned_modal():
        dialog = live['dialog']
        if live['alive'] and dialog and not dialog.IsBeingDeleted() and dialog.IsModal():
            dialog.EndModal(wx.ID_CANCEL)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            result['failures'].append(traceback.format_exc())
            end_owned_modal()
            return False

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        if label in result['checks']:
            raise AssertionError('Duplicate native check: ' + label)
        result['checks'].append(label)
        print('PASS:', label, flush=True)

    gui = ProbeApp(False)
    loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(loop)
    parent = wx.Frame(None, title='Synthetic reading-copy source handoff')
    parent.ui_language = language
    gui.SetTopWindow(parent)
    parent.Show()
    deadline = monotonic() + NATIVE_TIMEOUT_SECONDS

    def failed():
        result['failures'].append(traceback.format_exc())
        end_owned_modal()

    def schedule(callback, milliseconds=25):
        owner_case = live['case']
        def invoke():
            if not live['alive'] or live['case'] is not owner_case:
                return
            try:
                if monotonic() >= deadline:
                    raise TimeoutError('Native reading-copy handoff exceeded its 30-second limit.')
                callback()
            except Exception:
                failed()
        timers.append(wx.CallLater(milliseconds, invoke))

    def timeout():
        result['failures'].append('Native reading-copy handoff exceeded its 30-second limit.')
        end_owned_modal()

    watchdog = wx.CallLater(NATIVE_TIMEOUT_SECONDS * 1000, timeout)
    try:
        check('real Windows wx controls', wx.Platform == '__WXMSW__')
        with TemporaryDirectory(prefix='res02-native-source-' + language + '-') as folder:
            library = LibraryApp(Path(folder) / 'library')
            workspace = library.create_workspace('Synthetic exact reading source')
            original = 'Exact 🙂 original.\r\nДругий рядок.\r\n'
            book = library.add_text(workspace, 'Exact bilingual source', original)
            page = ReadingDesk(library, workspace, book['edition']).page(1)
            source_asset = library.assets.resolve(book['asset'])
            original_asset = source_asset.read_bytes()
            check('imported source retains exact CRLF and supplementary character', page.raw_text == original)
            store = NarrationStore(library.root)
            for edited in (False, True):
                if monotonic() >= deadline:
                    raise TimeoutError('Native reading-copy handoff exceeded its 30-second limit.')
                case = 'edited' if edited else 'unchanged'
                project = new_project(original, title='Native ' + case, source_location=page.location)
                digest = store.save(project)
                before = encode_project(project)
                expected = original.replace('\r\n', '\n') + 'Explicit editor change.' if edited else original
                expected_start = expected.index('Другий')
                expected_end = expected_start + len('Другий')
                calls, events = [], []
                row = {'case': case, 'calls': calls, 'button_events': events}
                result['cases'].append(row)

                def observe_handoff(owner, root, text, **options):
                    check(case + ': handoff comes from the live native editor',
                          owner is live['dialog'] and live['alive'] and owner.IsModal())
                    live_reading.validate_input(text, options['cursor'], options['selection'],
                                                options['location'], None, 1, 1)
                    calls.append({'text_sha256': sha256(text.encode('utf-8')).hexdigest(),
                                  'text': text, 'cursor': options['cursor'],
                                  'selection': list(options['selection']),
                                  'location': None if options['location'] is None else asdict(options['location'])})
                    return None

                def ready(dialog, controller, controls):
                    live.update(dialog=dialog, alive=True, case=object())
                    try:
                        editor, button = controls['editor'], controls['live_reading']
                        check(case + ': actual visible modal and multiline control',
                              dialog.IsModal() and dialog.IsShown() and isinstance(editor, wx.TextCtrl)
                              and bool(editor.GetWindowStyleFlag() & wx.TE_MULTILINE))
                        expected_button = ('Читати поточну копію вголос...' if language == 'uk'
                                           else 'Read current copy aloud...')
                        expected_title = ('Копія для читання — ' if language == 'uk'
                                          else 'Reading copy — ') + project.title
                        check(case + ': native dialog and action use the requested language',
                              dialog.GetTitle() == expected_title and button.GetLabel() == expected_button)
                        row['native_labels'] = {'title': dialog.GetTitle(), 'button': button.GetLabel()}
                        check(case + ': native initial display normalizes CRLF only',
                              editor.GetValue() == original.replace('\r\n', '\n'))
                        if edited:
                            editor.SetValue(expected)
                        first = editor.XYToPosition(0, 1)
                        last = editor.XYToPosition(len('Другий'), 1)
                        check(case + ': native line positions are available', first >= 0 and last > first)
                        editor.SetSelection(first, last)
                        check(case + ': native selection is the intended Ukrainian phrase',
                              editor.GetStringSelection() == 'Другий')
                        row['native_positions'] = {'selection': list(editor.GetSelection()),
                                                   'cursor': editor.GetInsertionPoint(),
                                                   'last': editor.GetLastPosition(),
                                                   'prefix': editor.GetRange(0, first)}
                        # Windows reports the start of this selection as its
                        # insertion point. Bind the actual endpoint before the
                        # action instead of assuming SetSelection puts it last.
                        native_cursor = row['native_positions']['cursor']
                        if native_cursor not in (first, last):
                            raise AssertionError('Native insertion point is not a selected endpoint.')
                        expected_cursor = {first: expected_start, last: expected_end}[native_cursor]
                        row['expected_source_positions'] = {
                            'selection': [expected_start, expected_end], 'cursor': expected_cursor}

                        def button_event(event):
                            events.append({'owned': event.GetEventObject() is button,
                                           'id': event.GetId(), 'expected_id': button.GetId()})
                            event.Skip()

                        button.Bind(wx.EVT_BUTTON, button_event)
                        simulator = wx.UIActionSimulator()
                        dialog.Raise()
                        button.SetFocus()

                        def verify():
                            if not calls:
                                schedule(verify)
                                return
                            check(case + ': one owned native button event',
                                  len(events) == 1 and events[0]['owned']
                                  and events[0]['id'] == events[0]['expected_id'])
                            check(case + ': one exact source handoff', len(calls) == 1 and calls[0]['text'] == expected)
                            check(case + ': exact source selection and cursor',
                                  calls[0]['selection'] == [expected_start, expected_end]
                                  and calls[0]['cursor'] == expected_cursor)
                            check(case + ': source identity only for unchanged text',
                                  calls[0]['location'] == (None if edited else asdict(page.location)))
                            check(case + ': unsaved reading text stays in the editor',
                                  controller.pending_text == expected and controller.project == project)
                            saved, saved_digest = store.load(project.id)
                            check(case + ': handoff performs no ordinary project save',
                                  saved_digest == digest and encode_project(saved) == before)
                            check(case + ': library source and original asset stay unchanged',
                                  source_asset.read_bytes() == original_asset
                                  and ReadingDesk(library, workspace, book['edition']).page(1).raw_text == original)
                            row['saved_project_sha256'] = sha256(before).hexdigest()
                            row['source_asset_sha256'] = sha256(original_asset).hexdigest()
                            row['status'] = 'PASS'
                            # The probe ends its synthetic editor without asserting a
                            # user close/save decision or speaking any captured text.
                            end_owned_modal()

                        def activate():
                            if wx.Window.FindFocus() is not button:
                                button.SetFocus()
                                schedule(activate)
                                return
                            check(case + ': focused button belongs to the active editor',
                                  wx.GetTopLevelParent(button) is dialog and button.IsEnabled()
                                  and button.IsShown() and dialog.IsModal())
                            pressed = simulator.KeyDown(wx.WXK_SPACE)
                            released = simulator.KeyUp(wx.WXK_SPACE)
                            check(case + ': simulated native Space key accepted', pressed and released)
                            schedule(verify)

                        schedule(activate)
                    except Exception:
                        failed()

                try:
                    with patch.object(live_reading, 'show_live_reader', observe_handoff):
                        open_narration_editor(parent, store, project, expected_digest=digest, on_ready=ready)
                finally:
                    live['alive'] = False
                    live['dialog'] = None
                if result['failures']:
                    raise AssertionError('Native callback failure; retained failures contain the original exception.')
                check(case + ': handoff finished within the original deadline', row.get('status') == 'PASS' and monotonic() < deadline)
                gui.ProcessPendingEvents()
                gui.Yield()
                loop.ProcessIdle()
            check('both native cases completed', [row['status'] for row in result['cases']] == ['PASS', 'PASS'])
    finally:
        live['alive'] = False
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
        result['owned_top_level_windows_remaining'] = len(remaining)
        del activation
        gui.Destroy()
    check('native windows disposed', not remaining and monotonic() < deadline)


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    result = {'status': 'NOT_RUN', 'language': args.language, 'checks': [], 'cases': [], 'failures': [],
              'timeout_seconds': NATIVE_TIMEOUT_SECONDS, 'actual_native_wx': 'NOT_RUN',
              'speech_engine': 'NOT_RUN', 'nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN',
              'application_build': 'NOT_RUN', 'application_installation': 'NOT_RUN',
              'boundary': 'Only show_live_reader is observed; all editor controls and actions are native wx.'}
    exit_code, handle = 77, None
    if not args.native or os.name != 'nt':
        result['reason'] = 'Explicit Windows native execution is required.'
    else:
        try:
            project = Path(__file__).resolve().parents[2]
            sys.path.insert(0, str(project / 'scripts'))
            from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
            context = source_checkout(project / 'src', args.source_commit)
            script = Path(__file__).resolve(strict=True)
            relative = script.relative_to(context['repository']).as_posix()
            if _blob(script.read_bytes()) != context['inventory'].get(relative):
                raise AssertionError('Native handoff probe differs from its committed bytes.')
            if list(metadata.distributions(name='universal-research-library')):
                raise AssertionError('Native handoff requires uninstalled application source.')
            # Isolated Python deliberately omits the current directory. The
            # application has two declared source roots: src and bootstrap/.
            sys.path.insert(0, str(context['project']))
            sys.path.insert(0, str(context['source']))
            from carr_library.native_runtime import activate_bundled_runtime
            handle = activate_bundled_runtime()
            import_module('carr_library.application')
            names = lambda: [name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')]
            result['source_before'] = source_module_proof(context, names())
            result['bootstrap_before'] = bootstrap_module_proof(context, _blob)
            result.update(source_commit=context['commit'], source_tree=context['tree'],
                          probe_sha256=sha256(script.read_bytes()).hexdigest(), python=sys.version)
            run_native(args.language, result)
            repeated = source_checkout(context['source'], args.source_commit)
            if repeated['tree'] != context['tree'] or repeated['inventory'] != context['inventory']:
                raise AssertionError('Native execution changed the admitted source inventory.')
            result['source_after'] = source_module_proof(context, names())
            result['bootstrap_after'] = bootstrap_module_proof(context, _blob)
            result['source_unchanged'] = True
            result['actual_native_wx'] = 'PASS'
            result['status'], exit_code = 'PASS', 0
        except Exception:
            result['failures'].append(traceback.format_exc())
            result['status'], exit_code = 'FAIL', 1
        finally:
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    result['failures'].append(traceback.format_exc())
                    result['status'], exit_code = 'FAIL', 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    with args.output.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(payload)
    print(payload, end='', flush=True)
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
