"""Windows Save All, Ctrl+S and close boundaries with real wx controls/stores.

Only synthetic source text is used. This is native event/storage evidence;
screen-reader speech, power failure and device playback are not qualified here.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
import traceback


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source-only', action='store_true')
    parser.add_argument('--expected-source-commit')
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if bool(args.expected_source_commit) != args.source_only:
        parser.error('--source-only and --expected-source-commit must be supplied together.')
    if not args.native or os.name != 'nt':
        print(json.dumps({'status': 'NOT_RUN', 'reason': 'Explicit native Windows run required.',
                          'nvda': 'NOT_RUN'}), flush=True)
        return 77
    context = proof = None
    if args.source_only:
        # Reuse the incremental backup probe's exact clean-source admission.
        project = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(project / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(project / 'src', args.expected_source_commit)
        script = Path(__file__).resolve(strict=True)
        relative = script.relative_to(context['repository']).as_posix()
        if _blob(script.read_bytes()) != context['inventory'].get(relative):
            raise AssertionError('Save All probe differs from its committed bytes.')
        sys.path.insert(0, str(context['source']))
        proof = source_module_proof
        proof(context, [name for name in sys.modules
                        if name == 'carr_library' or name.startswith('carr_library.')])
    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime()
    try:
        result = run_native(args, context, proof)
        if context is not None:
            repeated = source_checkout(context['source'], args.expected_source_commit)
            assert repeated['tree'] == context['tree']
            result['source_commit'] = context['commit']
            result['source_tree'] = context['tree']
            result['source_modules'] = proof(context, [
                name for name in sys.modules
                if name == 'carr_library' or name.startswith('carr_library.')])
            result['installed_package'] = 'NOT_RUN'
    finally:
        if native_handle is not None:
            native_handle.close()
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True) + '\n'
    if args.output is not None:
        with args.output.open('x', encoding='utf-8', newline='\n') as stream:
            stream.write(payload)
    print(payload, end='', flush=True)
    return 0


def run_native(args, context, proof):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.reader.narration import NarrationStore, new_project
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.narration_editor import open_narration_editor
    from carr_library.ui import productivity, save_all as coordinator_module

    checks, failures = [], []
    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        checks.append(label)
        print('PASS:', label, flush=True)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failures.append(traceback.format_exc())
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            return False

    gui = ProbeApp(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    check('real Windows native controls', wx.Platform == '__WXMSW__')
    if context is None:
        check('save implementation loaded from installed package', all(
            'site-packages' in [part.casefold() for part in Path(module.__file__).parts]
            for module in (productivity, coordinator_module)))
    else:
        verified = proof(context, [productivity.__name__, coordinator_module.__name__])
        check('save implementation loaded from exact source', len(verified) == 2)

    def pump(predicate, seconds=12):
        deadline = monotonic() + seconds
        while not predicate():
            if failures:
                raise AssertionError('\n'.join(failures))
            if monotonic() >= deadline:
                raise TimeoutError('Native Save All boundary did not complete in time.')
            gui.Yield()
            wx.MilliSleep(10)

    def click(button):
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        check('native button handler: ' + button.GetLabel(),
              button.GetEventHandler().ProcessEvent(event))

    with TemporaryDirectory(prefix='carr-save-all-native-') as temporary:
        library = LibraryApp(Path(temporary) / 'library')
        workspace = library.create_workspace('Save All synthetic library')
        topic = library.create_topic(workspace, 'Synthetic notes')
        imported = library.add_text(workspace, 'Immutable source', 'Exact source — Україна.')
        hit, = library.search(workspace, 'Exact')
        library.save_hit(workspace, topic, hit.ref, hit.revision, 'Baseline note')
        source_bytes = library.assets.resolve(imported['asset']).read_bytes()
        frame = DesktopFrame(library, ui_language=args.language)
        gui.SetTopWindow(frame)
        frame.Show()
        releases, timers = [], []
        try:
            pump(lambda: not frame.working)
            frame._open_workspace(workspace, topic)
            pump(lambda: not frame.working and frame.evidence is not None
                 and frame.evidence.displayed is not None)
            panel, coordinator = frame.evidence, frame._save_coordinator
            real_transaction = panel.transaction
            store = NarrationStore(library.root)

            for fail_commit, cross_draft in ((False, False), (True, False),
                                             (False, 'forward'), (False, 'reverse'),
                                             (False, 'deferred-reverse')):
                entered, release = Event(), Event()
                releases.append(release)
                previous_note = library.evidence(workspace, topic)[0].note
                wanted_note = 'Failed note remains editable' if fail_commit else 'Committed native note — 🚂'
                if cross_draft:
                    wanted_note = 'Native baseline before cross-draft edit — Україна.'
                cross_note = 'Newer native note edit — збережи мене.'
                panel.note.SetValue(wanted_note)
                reading = new_project('Immutable reading original', title='Native Save All')
                state = {'alive': True, 'phase': 0, 'summaries': [], 'text_events': [],
                         'probe': None, 'text_handler': None, 'verification_reads': 0}
                deadline = monotonic() + 12

                @contextmanager
                def transaction():
                    entered.set()
                    if not release.wait(8):
                        raise TimeoutError('Synthetic write gate was not released.')
                    with real_transaction() as service:
                        yield service
                        if fail_commit:
                            raise OSError('Synthetic transaction commit failure')
                panel.transaction = transaction

                def ready(dialog, controller, controls, *, state=state, fail_commit=fail_commit,
                          entered=entered, release=release, previous_note=previous_note,
                          wanted_note=wanted_note, reading=reading, deadline=deadline,
                          cross_draft=cross_draft, cross_note=cross_note):
                    def fail():
                        release.set()
                        if state['alive'] and dialog.IsModal():
                            dialog.EndModal(wx.ID_CANCEL)

                    def poll():
                        if not state['alive']:
                            return
                        try:
                            if monotonic() >= deadline:
                                raise TimeoutError('Native modal save/close did not finish.')
                            if state['phase'] == 0 and entered.is_set():
                                check('Save All waits for the real note transaction', coordinator.busy)
                                check('note is uncommitted while the worker is held',
                                      library.evidence(workspace, topic)[0].note == previous_note)
                                click(controls['close'])
                                check('native Close keeps the editor open during save',
                                      dialog.IsModal() and getattr(dialog, '_save_close_pending', False))
                                release.set()
                                state['phase'] = 1
                            elif state['phase'] == 1 and not coordinator.busy and fail_commit:
                                check('failed note commit cancels the pending close',
                                      dialog.IsModal() and not getattr(dialog, '_save_close_pending', False))
                                check('failed note remains editable and baseline is preserved',
                                      panel.note.GetValue() == wanted_note and panel._dirty()
                                      and library.evidence(workspace, topic)[0].note == previous_note)
                                check('another valid reading draft still saves after the failure',
                                      store.load(reading.id)[0].current_text == 'Native reading derivative')
                                state['phase'] = 2
                                dialog.Close()
                                return
                            elif (state['phase'] == 1 and not coordinator.busy and cross_draft
                                  and state['text_events']):
                                check('cross-draft verification dispatches an actual native text event',
                                      bool(state['text_events']) and all(state['text_events']))
                                check('cross-draft edit retains the confirmed note baseline',
                                      panel.note.GetValue() == cross_note and panel._dirty()
                                      and library.evidence(workspace, topic)[0].note == wanted_note)
                                if cross_draft == 'deferred-reverse':
                                    check('new native edit invalidates deferred close after a confirmed save',
                                          len(state['summaries']) == 1 and state['summaries'][0].complete)
                                else:
                                    check('cross-draft Save All reports the actual unsaved note',
                                          len(state['summaries']) == 1 and not state['summaries'][0].complete
                                          and any(label == coordinator.participants['research.note'].label
                                                  for label, _ in state['summaries'][0].remaining))
                                check('cross-draft edit cancels the real pending native Close',
                                      dialog.IsModal() and not getattr(dialog, '_save_close_pending', False)
                                      and not frame._closing)
                                check('cross-draft edit preserves the other durable reading draft',
                                      store.load(reading.id)[0].current_text == 'Native reading derivative')
                                state['phase'] = 2
                                click(controls['save_all'])
                                check('explicit second native Save All owns the retained edit',
                                      coordinator.after_current(state['summaries'].append))
                            elif state['phase'] == 2 and not coordinator.busy and cross_draft:
                                check('explicit second save commits the newer native note',
                                      len(state['summaries']) == 2 and state['summaries'][1].complete
                                      and library.evidence(workspace, topic)[0].note == cross_note
                                      and panel.note.GetValue() == cross_note and not panel._dirty())
                                state['phase'] = 3
                                click(controls['close'])
                                return
                            timers.append(wx.CallLater(25, poll))
                        except Exception:
                            failures.append(traceback.format_exc())
                            fail()

                    try:
                        check('reading editor shares the main Save All coordinator',
                              dialog._save_coordinator is coordinator)
                        controls['editor'].SetValue('Native reading derivative')
                        if cross_draft:
                            # Inject only the reentry timing. Both participants,
                            # writes, controls, text event and Close are real.
                            participant = coordinator.participants[f'reading.{id(dialog)}']
                            check('native registered drafts expose pure revision snapshots',
                                  participant.revision is not None
                                  and coordinator.participants['research.note'].revision is not None)
                            if cross_draft != 'forward':
                                # Reading becomes first, research note second.
                                # Its final reverse predicate therefore runs
                                # after the note's last dirty observation.
                                note_participant = coordinator.participants.pop('research.note')
                                coordinator.participants['research.note'] = note_participant
                            original_dirty = participant.dirty
                            state['probe'] = (participant, original_dirty)

                            def text_changed(event):
                                if event.GetString() == cross_note:
                                    state['text_events'].append(event.GetEventObject() is panel.note)
                                event.Skip()

                            state['text_handler'] = text_changed
                            panel.note.Bind(wx.EVT_TEXT, text_changed)

                            def cross_dirty():
                                state['verification_reads'] += 1
                                trigger = {'forward': 2, 'reverse': 3,
                                           'deferred-reverse': 5}[cross_draft]
                                if state['verification_reads'] == trigger:
                                    # Either final verification or its posted
                                    # deferred-close retry already saw the note.
                                    panel.note.SetValue(cross_note)
                                return original_dirty()

                            participant.dirty = cross_dirty
                        click(controls['save_all'])
                        if cross_draft:
                            check('native cross-draft save exposes its real completion receipt',
                                  coordinator.after_current(state['summaries'].append))
                        timers.append(wx.CallLater(25, poll))
                    except Exception:
                        failures.append(traceback.format_exc())
                        fail()

                try:
                    result = open_narration_editor(frame, store, reading, on_ready=ready)
                finally:
                    state['alive'] = False
                    release.set()
                    if state['probe'] is not None:
                        participant, original_dirty = state['probe']
                        participant.dirty = original_dirty
                    if state['text_handler'] is not None:
                        panel.note.Unbind(wx.EVT_TEXT, handler=state['text_handler'])
                pump(lambda: not frame.working)
                if failures:
                    raise AssertionError('\n'.join(failures))
                if cross_draft:
                    check('native ' + cross_draft + ' edit requires an explicit newer save before close',
                          state['phase'] == 3 and bool(state['text_events']))
                check('reading draft survives the complete native event flow',
                      result.current_text == 'Native reading derivative'
                      and store.load(reading.id)[0].current_text == result.current_text)
                if not fail_commit:
                    check('explicit native close follows the retained-edit commit' if cross_draft else
                          'successful pending close follows both durable writes',
                          library.evidence(workspace, topic)[0].note == (cross_note if cross_draft else wanted_note)
                          and not coordinator.busy)
                check('closed reading editor unregisters its save participant',
                      set(coordinator.participants) == {'research.note'})
                panel.transaction = real_transaction

            # Dispatch the actual native menu IDs selected by their default
            # accelerators. This is native event delivery, not physical keys.
            file_menu = frame.menu_bar.GetMenu(0)
            def save_command(shortcut, flags):
                items = [item for item in file_menu.GetMenuItems()
                         if item.GetItemLabel().partition('\t')[2].casefold() == shortcut.casefold()]
                check('unique native menu shortcut: ' + shortcut, len(items) == 1)
                entry = wx.AcceleratorEntry()
                check('native wx accelerator parses: ' + shortcut,
                      entry.FromString(shortcut)
                      and entry.GetKeyCode() == ord('S') and entry.GetFlags() == flags)
                return items[0]

            current_item = save_command('Ctrl+S', wx.ACCEL_CTRL)
            all_item = save_command('Ctrl+Shift+S', wx.ACCEL_CTRL | wx.ACCEL_SHIFT)
            check('current and all commands have distinct native identities',
                  current_item.GetId() != all_item.GetId())
            current_note = 'Ctrl+S durable note — Україна.'
            panel.note.SetValue(current_note)
            event = wx.CommandEvent(wx.EVT_MENU.typeId, current_item.GetId())
            event.SetEventObject(frame)
            check('Ctrl+S menu event reaches the native handler',
                  frame.GetEventHandler().ProcessEvent(event))
            pump(lambda: not frame.working and not panel._dirty())
            check('Ctrl+S durably commits the current note',
                  library.evidence(workspace, topic)[0].note == current_note)
            check('Ctrl+S preserves the retained original',
                  library.assets.resolve(imported['asset']).read_bytes() == source_bytes)

            # The main Exit/Close path must also wait, without blocking its UI thread.
            entered, release = Event(), Event()
            releases.append(release)
            @contextmanager
            def final_transaction():
                entered.set()
                if not release.wait(8):
                    raise TimeoutError('Synthetic main-close write was not released.')
                with real_transaction() as service:
                    yield service
            panel.transaction = final_transaction
            panel.note.SetValue('Final note before native main-window close')
            event = wx.CommandEvent(wx.EVT_MENU.typeId, all_item.GetId())
            event.SetEventObject(frame)
            check('existing File Save All command reaches the native handler',
                  frame.GetEventHandler().ProcessEvent(event))
            pump(entered.is_set)
            frame.Close()
            check('native main close is deferred during the write',
                  not frame._closing and getattr(frame, '_save_close_pending', False))
            release.set()
            pump(lambda: frame._closing)
            check('main close occurs after the note is committed',
                  library.evidence(workspace, topic)[0].note == 'Final note before native main-window close')
            check('all save operations preserve immutable retained source bytes',
                  library.assets.resolve(imported['asset']).read_bytes() == source_bytes)
            check('no native callback failed', not failures)
            result = {'status': 'PASS', 'checks': len(checks), 'check_names': checks,
                      'wx': wx.version(), 'language': args.language,
                      'mode': 'source-only' if context is not None else 'installed',
                      'native_events': 'PASS', 'durable_stores': 'PASS',
                      'deferred_close': 'PASS', 'ctrl_s': 'PASS',
                      'physical_keyboard': 'NOT_RUN', 'nvda': 'NOT_RUN'}
        finally:
            for release in releases:
                release.set()
            for timer in timers:
                timer.Stop()
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
            if frame:
                frame.Destroy()
            gui.Yield()
    return result


if __name__ == '__main__':
    raise SystemExit(main())
