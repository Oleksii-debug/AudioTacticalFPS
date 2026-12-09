"""Owned Windows/NVDA keyboard journey through ordinary snapshot merge dialogs.

Only fixture creation and the initial Portable snapshots window use API setup.
All merge choices, checksums, folder navigation, default-No refusal, approval,
result reading and explicit existing-library opening use native keyboard input.
Human listening, physical input and application build/install remain NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


def load_support():
    path = Path(__file__).with_name('native_application_recovery_smoke.py')
    spec = importlib.util.spec_from_file_location('merge_recovery_support', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


recovery = load_support()
require, write_json = recovery.require, recovery.write_json
MODULES = ('bootstrap', 'carr_library.application', 'carr_library.snapshot_merge',
           'carr_library.ui.snapshot_merge', 'carr_library.ui.portable_sync',
           'carr_library.ui.desktop_app', 'carr_library.library_backup')
FIRST_NOTE = 'First native retained note.'
SECOND_NOTE = 'Second native reviewed note.'


def terminal_chord(simulator, keys, guard, window_exists, actions, wait):
    """Keep every key-down owned; release held keys after ordinary retirement.

    Alt+F4 can destroy the last owned HWND before F4's key-up. Once that exact
    HWND is gone, releasing this helper's attempted keys is cleanup, as on the
    existing ordinary chord's failure path. A live window with lost foreground
    still refuses the chord, and no new key-down is allowed after losing focus.
    """
    held = []
    try:
        for key in keys:
            guard()
            held.append(key)
            accepted = bool(simulator.KeyDown(key))
            actions.append(dict(event='key_down', key=key, wx_accepted=accepted, terminal=True))
            require(accepted, 'Native terminal key-down was rejected.')
            yield from wait(lambda: True, 'native terminal key-down delivery')
        for key in reversed(keys):
            try:
                guard()
            except AssertionError:
                require(not window_exists(), 'Foreground changed while the owned closing window is still alive.')
            accepted = bool(simulator.KeyUp(key))
            actions.append(dict(event='key_up', key=key, wx_accepted=accepted, terminal=True))
            require(accepted, 'Native terminal key-up was rejected.')
            held.remove(key)
            yield from wait(lambda: True, 'native terminal key-up delivery')
    finally:
        for key in reversed(held):
            accepted = bool(simulator.KeyUp(key))
            actions.append(dict(event='key_up', key=key, wx_accepted=accepted, terminal=True, cleanup=True))


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def fixture(root):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.library_backup import create_backup, restore_backup
    first = LibraryApp(root / 'first-library')
    workspace = first.create_workspace('Synthetic merge library')
    topic = first.create_topic(workspace, 'Exact retained quotation')
    imported = first.add_text(workspace, 'Merge source', 'Exact synthetic original. Українська незмінна цитата.')
    hit, = first.search(workspace, 'Exact')
    evidence = first.save_hit(workspace, topic, hit.ref, hit.revision, FIRST_NOTE)
    output = root / 'old-authorized-output'
    output.mkdir()
    assistant = AssistantService(first)
    identity = assistant.submit(Plan(Scope(workspace, output_root=output), (Step('library.search', {'query': 'Exact'}),)))
    require(assistant.run(identity).status == 'complete', 'Fixture assistant did not complete.')
    assistant.store.control(identity, 'pause')
    first_folder = root / 'first-snapshot'
    first_hash = create_backup(first, first_folder)
    second = LibraryApp(restore_backup(first_folder, root / 'second-library', first_hash))
    with second.write(workspace) as db:
        db.execute('UPDATE research_evidence SET note=? WHERE workspace=? AND topic=? AND id=?',
                   (SECOND_NOTE, workspace, topic, evidence))
    added = second.add_text(workspace, 'Independent addition', 'Second independent immutable original.')
    second_folder = root / 'second-snapshot'
    second_hash = create_backup(second, second_folder)
    (root / 'destinations').mkdir()
    return dict(workspace=workspace, topic=topic, evidence=evidence,
        anchor=asdict(first.evidence(workspace, topic)[0].anchor),
        first=dict(folder=str(first_folder), checksum=first_hash, files=inventory(first_folder)),
        second=dict(folder=str(second_folder), checksum=second_hash, files=inventory(second_folder)),
        source_asset=imported['asset'], added_asset=added['asset'],
        assistant_job=identity, assistant_sha256=sha256(assistant.store.path(identity).read_bytes()).hexdigest(),
        destination=str(root / 'destinations' / 'native-merged-library'))


def verify_result(root, data):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    app = LibraryApp(root)
    row, = app.evidence(data['workspace'], data['topic'])
    require(row.evidence_id == data['evidence'] and row.note == SECOND_NOTE, 'Merged evidence choice is wrong.')
    require(asdict(row.anchor) == data['anchor'], 'Merged immutable quotation changed.')
    for key in ('source_asset', 'added_asset'):
        require(sha256(app.assets.resolve(data[key]).read_bytes()).hexdigest() == data[key], 'An original changed.')
    service = AssistantService(app)
    require(sha256(service.store.path(data['assistant_job']).read_bytes()).hexdigest()
            == data['assistant_sha256'], 'Retained assistant bytes changed.')
    try:
        service.resume(data['assistant_job'])
    except PermissionError:
        pass
    else:
        raise AssertionError('The relocated assistant acquired old execution authority.')
    return dict(quotation_exact=True, chosen_note_exact=True, both_originals_exact=True,
                assistant_record_exact=True, old_permissions_refused=True)


def child(args):
    probe = recovery.research_support()
    support = probe.owned_source_support()
    require(args.source.resolve(strict=True) == support.CHECKOUT.resolve(strict=True), 'Wrong source checkout.')
    probe.bind_owned_imports(support, 'source')
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.snapshot_merge import translator
    data = json.loads(args.fixture.read_text(encoding='utf-8'))
    report = dict(status='FAIL', product_pid=os.getpid(), source_commit=args.source_commit,
        ui_language=args.ui_language, checks=[], keyboard_events=[], speech_assertions=[], failures=[],
        initial_anchor='Synthetic fixtures and initial ordinary Portable snapshots window; subsequent merge/open actions use native keyboard',
        physical_keyboard='NOT_RUN', manual_listening='NOT_RUN')
    native = recovery.Foreground()
    from ctypes import wintypes
    native.user.IsWindow.argtypes = [wintypes.HWND]
    native.user.IsWindow.restype = wintypes.BOOL
    timers, state = [], {}

    def boundary(label):
        report['last_boundary'] = label
        write_json(args.output / 'child-progress.json', report)
        print('MERGE', label, flush=True)

    def fail(reason):
        if state.get('failed'):
            return
        state['failed'] = True
        report['failures'].append(reason)
        try:
            hwnd, pid = native.owner()
            report['failure_foreground'] = dict(hwnd=hwnd, pid=pid, title=native.text(hwnd),
                children=native.children(hwnd) if pid == os.getpid() else [])
        except BaseException:
            report['failures'].append(traceback.format_exc())
        for window in list(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        if native.owner()[1] == os.getpid():
            simulator.Char(wx.WXK_ESCAPE)
        if gui.GetMainLoop() is not None:
            gui.GetMainLoop().ScheduleExit()

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    frame = DesktopFrame(LibraryApp(args.sandbox / 'current-library'), ui_language=args.ui_language)
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    frame.portable_sync_actions.open()
    portable = frame.portable_sync_actions.window
    tr = translator(frame)

    def wait(predicate, label, timeout=20):
        boundary(label)
        yield predicate, label, timeout

    def guard():
        require(native.owner()[1] == os.getpid(), 'Another application owns keyboard foreground input.')

    def chord(*keys):
        yield from recovery.native_chord(simulator, keys, guard, report['keyboard_events'], wait)

    def type_text(text):
        guard()
        require(simulator.Text(text.encode('ascii')), 'Native ASCII input was rejected.')
        report['keyboard_events'].append(dict(typed_ascii=text, pid=os.getpid()))

    def descendants(window):
        for control in window.GetChildren():
            yield control
            yield from descendants(control)

    def named(window, name):
        found = [control for control in descendants(window) if control.GetName() == name]
        require(len(found) == 1, 'Expected one native control named ' + name)
        return found[0]

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows() if isinstance(window, wx.Dialog)
                     and window.IsShown() and window.GetTitle() == title), None)

    def tab_to(control, limit=70):
        for _ in range(limit):
            if wx.Window.FindFocus() == control:
                return
            yield from chord(wx.WXK_TAB)
        raise AssertionError('Ordinary Tab navigation missed ' + control.GetName())

    def speech(mark, parts, label):
        def events():
            return [row for row in support.read_events(args.events)[mark:] if row['kind'] == 'synth_speech'
                    and row.get('focus', {}).get('process_id') == os.getpid()]
        yield from wait(lambda: all(part.casefold() in ' '.join(row['text'] for row in events()).casefold()
                                   for part in parts), 'NVDA: ' + label, 25)
        rows = events()
        report['speech_assertions'].append(dict(name=label, required_text=parts,
            sequences=[row['sequence'] for row in rows], actual_text=[row['text'] for row in rows]))

    def directory(title, destination):
        yield from wait(lambda: native.title(title), 'ordinary directory chooser: ' + title)
        hwnd = native.title(title)
        yield from chord(wx.WXK_ALT, ord('D'))
        yield from wait(lambda: native.text(native.focus(), class_name=True).casefold() == 'edit', 'address edit owns focus')
        yield from chord(wx.WXK_CONTROL, ord('A'))
        type_text(str(destination))
        yield from wait(lambda: native.text(native.focus()) == str(destination), 'exact directory address text settled')
        yield from chord(wx.WXK_RETURN)
        # Reopen the native address only after navigation, then verify the actual
        # selected folder. Never treat a generic Edit or sent keystroke as proof.
        yield from chord(wx.WXK_ALT, ord('D'))
        yield from wait(lambda: native.text(native.focus(), class_name=True).casefold() == 'edit'
                        and os.path.normcase(native.text(native.focus()).rstrip('\\/'))
                            == os.path.normcase(str(destination).rstrip('\\/')),
                        'actual chooser location matches the requested folder')
        for _ in range(60):
            buttons = [row for row in native.children(hwnd) if row['class_name'] == 'Button'
                       and row['visible'] and row['enabled']
                       and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
            require(len(buttons) == 1, 'The owned folder chooser has no unique confirmation button.')
            if native.focus() == buttons[0]['hwnd']:
                break
            yield from chord(wx.WXK_TAB)
        else:
            raise AssertionError('Directory confirmation was not reachable by Tab.')
        yield from chord(wx.WXK_RETURN)
        yield from wait(lambda: not native.title(title), 'actual folder choice completed')

    def entry(title, value):
        yield from wait(lambda: modal(title), 'ordinary entry: ' + title)
        dialog = modal(title)
        fields = [control for control in descendants(dialog) if isinstance(control, wx.TextCtrl)]
        require(len(fields) == 1, 'Expected one native text entry field.')
        field = fields[0]
        yield from tab_to(field)
        yield from chord(wx.WXK_CONTROL, ord('A'))
        type_text(value)
        yield from wait(lambda: field.GetValue() == value, 'exact entry text settled')
        yield from chord(wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is None, 'entry explicitly accepted')

    def merge_route(*, approve, read_speech):
        yield from wait(lambda: not frame.working, 'desktop idle before merge')
        mark = len(support.read_events(args.events))
        yield from tab_to(portable.merge_button)
        if read_speech:
            yield from speech(mark, [tr('Merge verified snapshots…').rstrip('…')], 'ordinary merge action')
        yield from chord(wx.WXK_SPACE)
        for key, folder_title, hash_title in (
            ('first', 'Select the first complete backup folder', 'First independently saved manifest SHA256'),
            ('second', 'Select the second complete backup folder', 'Second independently saved manifest SHA256')):
            yield from directory(tr(folder_title), Path(data[key]['folder']))
            yield from entry(tr(hash_title), data[key]['checksum'])
        yield from wait(lambda: modal(tr('Review snapshot merge')), 'verified conflict review displayed', 60)
        dialog = modal(tr('Review snapshot merge'))
        overview = named(dialog, tr('Snapshot merge summary'))
        require(all(data[key]['folder'] in overview.GetValue() and data[key]['checksum'] in overview.GetValue()
                    for key in ('first', 'second')), 'The real selected snapshot inputs differ from the fixture.')
        rows = named(dialog, tr('Snapshot merge conflicts'))
        decision = named(dialog, tr('Explicit choice for the selected conflict'))
        details = named(dialog, tr('Conflict details'))
        proceed = next(control for control in descendants(dialog) if isinstance(control, wx.Button) and control.GetId() == wx.ID_OK)
        require(not proceed.IsEnabled() and decision.GetSelection() == 0, 'A conflict acquired a default choice.')
        require(rows.GetCount() == 2, 'The real note and complete pending-journal conflicts were not both listed.')
        if read_speech:
            require(FIRST_NOTE in details.GetValue() and SECOND_NOTE in details.GetValue(), 'The real note conflict is not readable.')
            yield from tab_to(details)
            mark = len(support.read_events(args.events))
            reader = probe.NativeReadAll(wx, simulator, native.user.GetForegroundWindow,
                report['keyboard_events'], details, FIRST_NOTE)
            try:
                yield from wait(reader, 'ordinary native NVDA read-all of the unchanged comparison')
                yield from speech(mark, [FIRST_NOTE, SECOND_NOTE], 'both exact conflicting note values')
            finally:
                reader.close()
        for index in range(rows.GetCount()):
            yield from tab_to(rows)
            yield from chord(wx.WXK_HOME)
            for _ in range(index):
                yield from chord(wx.WXK_DOWN)
            yield from wait(lambda: rows.GetSelection() == index, 'exact conflict selected')
            yield from tab_to(decision)
            yield from chord(wx.WXK_HOME)
            yield from chord(wx.WXK_DOWN)
            yield from chord(wx.WXK_DOWN)
            yield from wait(lambda: decision.GetSelection() == 2, 'explicit second snapshot value chosen')
        require(proceed.IsEnabled(), 'Reviewed conflicts did not enable continuation.')
        yield from tab_to(proceed)
        yield from chord(wx.WXK_SPACE)
        yield from directory(tr('Choose a parent folder for the merged library'), Path(data['destination']).parent)
        yield from entry(tr('New merged library folder name'), Path(data['destination']).name)
        title = tr('Create the merged library?')
        yield from wait(lambda: native.title(title), 'ordinary default-No final confirmation')
        if approve:
            yield from chord(wx.WXK_LEFT)
        yield from chord(wx.WXK_RETURN)
        yield from wait(lambda: not native.title(title), 'final confirmation completed')
        if not approve:
            require(not Path(data['destination']).exists() and not frame.working, 'Default No published a merged library.')
            report['default_no_refused'] = True
            return
        yield from wait(lambda: modal(tr('Snapshot merge completed')), 'ordinary merge completion receipt', 60)
        dialog = modal(tr('Snapshot merge completed'))
        reader = named(dialog, tr('Snapshot merge completed'))
        receipt = json.loads(reader.GetValue().split(tr('Review and decision receipt') + '\n', 1)[1])
        require(receipt['path'] == data['destination'] and receipt['restored']
                and receipt['automatic_execution'] is False, 'Native result is not the selected complete library.')
        require(receipt['first_manifest_sha256'] == data['first']['checksum']
                and receipt['second_manifest_sha256'] == data['second']['checksum']
                and len(receipt['choices']) == 2 and set(receipt['choices'].values()) == {'second'},
                'The completed merge did not retain both authenticated inputs and explicit choices.')
        report['merge_receipt'] = receipt
        yield from tab_to(reader)
        mark = len(support.read_events(args.events))
        yield from chord(wx.WXK_CONTROL, wx.WXK_HOME)
        yield from chord(wx.WXK_SHIFT, wx.WXK_END)
        yield from speech(mark, [tr('Merged library: {path}', path='').rstrip(': ')], 'completed merge destination')
        yield from chord(wx.WXK_ESCAPE)
        yield from wait(lambda: modal(tr('Snapshot merge completed')) is None, 'completion receipt dismissed')

    def menu_action(canonical):
        matches = [(menu, item) for menu, _, rows in frame._canonical_menu_labels for item, _, label in rows if label == canonical]
        require(len(matches) == 1, 'Expected one ordinary library menu action.')
        menu, selected = matches[0]
        menu_index = next(i for i in range(frame.menu_bar.GetMenuCount()) if frame.menu_bar.GetMenu(i) == menu)
        index = [item for item in menu.GetMenuItems() if not item.IsSeparator()].index(selected)
        yield from chord(wx.WXK_F10)
        yield from chord(wx.WXK_HOME)
        for _ in range(menu_index):
            yield from chord(wx.WXK_RIGHT)
        yield from chord(wx.WXK_DOWN)
        yield from chord(wx.WXK_HOME)
        for _ in range(index):
            yield from chord(wx.WXK_DOWN)
        yield from chord(wx.WXK_RETURN)

    def scenario():
        yield from wait(lambda: native.owner()[1] == os.getpid(), 'owned foreground established')
        yield from merge_route(approve=False, read_speech=True)
        yield from merge_route(approve=True, read_speech=False)
        require(frame.library.root == args.sandbox / 'current-library', 'Merge switched the live library automatically.')
        report['durable'] = verify_result(Path(data['destination']), data)
        for key in ('first', 'second'):
            require(inventory(Path(data[key]['folder'])) == data[key]['files'], 'An input snapshot changed.')
        report['both_inputs_unchanged'] = True
        yield from tab_to(portable.close_button)
        yield from chord(wx.WXK_SPACE)
        yield from wait(lambda: not portable._window_alive, 'ordinary portable window closed')
        yield from menu_action('Open existing library folder')
        yield from directory(frame._library_text('Choose an existing research-library data folder'), Path(data['destination']))
        yield from wait(lambda: frame.library.root == Path(data['destination']) and not frame.working,
                        'ordinary merged-library reopen completed', 30)
        report['reopened'] = verify_result(frame.library.root, data)
        report['product_module_sha256'] = support.module_origins('source', required_modules=MODULES)
        saved_hwnd = frame.GetHandle()
        cancel_event, progress = frame.cancel_event, frame.operation_progress
        yield from terminal_chord(simulator, (wx.WXK_ALT, wx.WXK_F4), guard,
            lambda: bool(native.user.IsWindow(saved_hwnd)), report['keyboard_events'], wait)
        yield from wait(lambda: not native.user.IsWindow(saved_hwnd), 'owned DesktopFrame HWND retired')
        require(cancel_event.is_set() and progress.closed, 'Ordinary close did not finish application cleanup.')
        report.update(status='PASS', ordinary_close=True)
        gui.ExitMainLoop()

    driver, pending = scenario(), [None]

    def step():
        if state.get('failed'):
            return
        try:
            if pending[0] is not None:
                predicate, label, deadline = pending[0]
                if predicate():
                    report['checks'].append(label)
                    pending[0] = None
                elif monotonic() >= deadline:
                    raise TimeoutError(label)
            if pending[0] is None:
                predicate, label, seconds = next(driver)
                pending[0] = predicate, label, monotonic() + seconds
            timers.append(wx.CallLater(60, step))
        except StopIteration:
            if report['status'] != 'PASS':
                fail('Native merge scenario ended without its complete verdict.')
        except BaseException:
            fail(traceback.format_exc())

    try:
        timers.extend((wx.CallLater(350, step), wx.CallLater(240000, fail, 'Native merge exceeded 240 seconds.')))
        gui.MainLoop()
    except BaseException:
        report['failures'].append(traceback.format_exc())
    finally:
        driver.close()
        for timer in timers:
            timer.Stop()
        if frame:
            frame.cancel_event.set()
            frame.operation_progress.close()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            gui.Yield()
        if report['failures']:
            report['status'] = 'FAIL'
        write_json(args.output / 'child-result.json', report)
    return 0 if report['status'] == 'PASS' else 1


def run(args):
    require(sys.platform == 'win32', 'Actual Windows is required.')
    probe = recovery.research_support()
    support = probe.owned_source_support()
    receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
    require(args.source.resolve(strict=True) == support.CHECKOUT.resolve(strict=True), 'Wrong source checkout.')
    require(args.nvda_root.resolve(strict=True) == executable.parent, 'Wrong owned NVDA executable.')
    endpoint = support.selected_render_endpoint(receipt)
    require(endpoint is not None, 'The bound WASAPI capture endpoint is required.')
    probe.bind_owned_imports(support, 'source')
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(status='FAIL', source_commit=args.source_commit, ui_language=args.ui_language,
        failures=[], mode='source', owned_source_runtime=receipt, selected_render_endpoint=endpoint,
        input='native emulated foreground keyboard', physical_keyboard='NOT_RUN', manual_listening='NOT_RUN',
        application_build='NOT_RUN', application_install='NOT_RUN',
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    nvda = events_path = None
    native = support.native_functions()
    with ExitStack() as resources:
        private = Path(resources.enter_context(TemporaryDirectory(prefix='res12-snapshot-merge-', dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        args.sandbox = private / 'fixture'
        args.sandbox.mkdir()
        data = fixture(args.sandbox)
        args.fixture = args.sandbox / 'fixture.json'
        write_json(args.fixture, data)
        try:
            support.require_no_nvda(native)
            nvda, events_path, identity = probe.start_nvda(args.nvda_root, args.output / 'profile',
                args.output / 'nvda.log', 'espeak', event_reader=support.read_events,
                output_device=endpoint['endpoint_id'], ui_language=args.ui_language)
            report['nvda'] = identity
            capture = support.create_render_capture(receipt, args.output / 'merge.wav')
            process = None
            try:
                with capture, (args.output / 'child-console.txt').open('wb') as log:
                    support.record_capture_boundary(report, 'start')
                    command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                        '--child', '--source-commit', args.source_commit, '--source', str(args.source),
                        '--ui-language', args.ui_language, '--output', str(args.output),
                        '--sandbox', str(args.sandbox), '--fixture', str(args.fixture), '--events', str(events_path)]
                    process = start_owned_process(command, stdout=log, stderr=log)
                    deadline = monotonic() + 260
                    while process.poll() is None and monotonic() < deadline:
                        process._capture_members(deadline)
                        sleep(.1)
                    require(process.poll() is not None, 'Owned merge process exceeded its bound.')
                    row = json.loads((args.output / 'child-result.json').read_text(encoding='utf-8'))
                    report.update(recovery.owned_actor_result(process, row))
                    support.record_capture_boundary(report, 'end')
            finally:
                if process is not None:
                    stop_owned_process(process)
                report['render_audio'] = capture.evidence()
            require(row['status'] == 'PASS' and not row['failures'] and report['exit_code'] == 0,
                    'The actual product merge journey failed: ' + repr(row.get('failures')))
            require(row['default_no_refused'] and row['both_inputs_unchanged'] and row['ordinary_close'],
                    'A required native merge or cleanup condition is absent.')
            report['parent_durable_recheck'] = verify_result(Path(data['destination']), data)
            for key in ('first', 'second'):
                require(inventory(Path(data[key]['folder'])) == data[key]['files'], 'Parent found changed input bytes.')
            events = support.read_events(events_path)
            by_sequence = {event['sequence']: event for event in events}
            require(len(row['speech_assertions']) >= 3, 'Required native speech assertions are absent.')
            for assertion in row['speech_assertions']:
                actual = [by_sequence[number] for number in assertion['sequences']]
                require(all(event['pid'] == nvda.pid and event['kind'] == 'synth_speech'
                            and event.get('focus', {}).get('process_id') == row['product_pid'] for event in actual),
                        'Speech was not produced by the owned NVDA for the actual product.')
                require([event['text'] for event in actual] == assertion['actual_text'], 'Recorded speech text differs.')
                require(all(part.casefold() in ' '.join(assertion['actual_text']).casefold()
                            for part in assertion['required_text']), 'Required speech was not observed.')
            audio = report['render_audio']
            require(audio['status'] == audio['binding_status'] == 'PASS' and audio['capture_error'] is None
                    and not audio['capture_errors'] and audio['signal_packets'] >= 10 and audio['nonzero_samples'] > 0
                    and audio['selected_endpoint'] == audio['binding_before'] == audio['binding_after'] == endpoint
                    and audio['cleanup'] == 'OWNED_RESOURCES_CLOSED' and audio['ended_by'] == 'owner_stop',
                    'The native merge did not produce bounded endpoint-bound WASAPI speech.')
            report['child_receipt_sha256'] = sha256((args.output / 'child-result.json').read_bytes()).hexdigest()
            report['status'] = 'PASS'
        except BaseException:
            report['failures'].append(traceback.format_exc())
        finally:
            if nvda is not None:
                report['nvda_shutdown'] = {}
                try:
                    support.shutdown_owned_nvda(nvda, native, report['nvda_shutdown'])
                except BaseException:
                    report['failures'].append(traceback.format_exc())
                finally:
                    stop_owned_process(nvda)
            if events_path is not None:
                try:
                    events = support.read_events(events_path, complete=True)
                    require(events and events[-1]['kind'] == 'observer_stopped'
                            and all(event['pid'] == nvda.pid for event in events), 'Owned transcript did not finish.')
                    require(events[-1]['configured_output_device'] == endpoint['endpoint_id'], 'NVDA endpoint changed.')
                    support.validate_voice(events[-1], args.ui_language)
                    report['transcript_sha256'] = sha256(events_path.read_bytes()).hexdigest()
                except BaseException:
                    report['failures'].append(traceback.format_exc())
            support.application_identity('source', require_uninstalled=True)
            if report['failures']:
                report['status'] = 'FAIL'
            write_json(args.output / 'result.json', report)
    print(json.dumps(dict(status=report['status'], failures=report['failures']), ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true')
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    parser.add_argument('--owned-source-receipt', type=Path)
    parser.add_argument('--nvda-root', type=Path)
    parser.add_argument('--sandbox', type=Path)
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--events', type=Path)
    args = parser.parse_args()
    require(re.fullmatch('[0-9a-f]{40}', args.source_commit), 'An exact source SHA is required.')
    if args.child:
        require(all((args.sandbox, args.fixture, args.events)), 'Owned child paths are required.')
        return child(args)
    require(args.nvda_root is not None and args.owned_source_receipt is not None, 'The owned native runtime is required.')
    return run(args)


if __name__ == '__main__':
    import faulthandler
    faulthandler.enable(all_threads=False)
    raise SystemExit(main())
